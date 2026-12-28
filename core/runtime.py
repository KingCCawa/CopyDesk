"""Single-owner scheduler for the Binance workspace. No Qt or broker imports.

The owner serializes configure/start/stop/accept. Worker threads can only read
the current binding and enqueue messages. publish must enqueue, never call
accept inline. A Qt wake-up and a plain Python Queue both satisfy this contract.
"""
from dataclasses import dataclass, field
from itertools import count
from threading import Event, Thread
from time import monotonic
from typing import Callable, Mapping
from types import MappingProxyType

from core.dispatch import ExecutionRunner
from core.messages import (AccountPositions, ExecutionDone, FetchDone, LeadBatch,
                           RefreshRequested, RuntimeEvent, SessionKey, Snapshot, SyncFailure)
from core.timing import next_poll_wait


@dataclass(frozen=True, slots=True)
class Binding:
    key: SessionKey
    config: Mapping = field(repr=False)


def start_thread(name, target, *args):
    Thread(name=name, target=target, args=args, daemon=True).start()


class TradingRuntime:
    def __init__(self, *, fetch: Callable, runner: ExecutionRunner, publish: Callable,
                 shutdown: Event, spawn=start_thread, clock=monotonic):
        self._fetch = fetch
        self._runner = runner
        self._publish = publish
        self._shutdown = shutdown
        self._spawn = spawn
        self._clock = clock
        self.running = Event()
        self._wake = Event()
        self._binding = Binding(SessionKey(0, 0), MappingProxyType({}))
        self._jobs = count(1)
        self._fetch_job = self._execution_job = None
        self._waiting = None
        self._refresh_due = False
        self.dropped_batches = 0

    @property
    def key(self):
        return self._binding.key

    @property
    def config(self):
        return self._binding.config

    def account_context(self):
        binding = self._binding
        return binding.key, binding.config.get("mode")

    @property
    def fetch_busy(self):
        return self._fetch_job is not None

    @property
    def engine_busy(self):
        return self._execution_job is not None

    def configure(self, config):
        # Key and config are published together. Never re-use a revision after
        # the operator confirms copying, even if all field values are identical.
        key = SessionKey(self.key.generation, self.key.revision + 1)
        self._binding = Binding(key, MappingProxyType(dict(config)))
        self._waiting = None

    def current(self, key):
        return not self._shutdown.is_set() and key == self.key

    def _advance(self):
        self._binding = Binding(SessionKey(self.key.generation + 1, self.key.revision), self.config)
        self._waiting = None

    def start(self, interval):
        if self.running.is_set() or self._shutdown.is_set():
            return False
        self._advance()
        # A rapid restart must never clear the previous poller's wake-up.
        self._wake = Event()
        self.running.set()
        try:
            self._spawn("lead-poll", self._poll, self.key.generation, self._wake, interval)
        except Exception:
            self.stop()
            raise
        return True

    def stop(self):
        self.running.clear()
        self._wake.set()
        self._advance()
        self._refresh_due = False

    def fetch_once(self):
        if self.fetch_busy or self.engine_busy or self._shutdown.is_set():
            return False
        self._fetch_job = next(self._jobs)
        try:
            self._spawn("lead-once", self._once, self._fetch_job, self._binding)
        except Exception:
            self._fetch_job = None
            raise
        return True

    def _read(self, binding):
        cfg = binding.config
        # The public feed never receives the trading-account configuration.
        request = {"portfolio_id": cfg["portfolio_id"], "mode": cfg["mode"]}
        fills, meta = self._fetch(request, generation=binding.key.generation)
        if self.current(binding.key):
            self._publish(LeadBatch(binding.key, fills, meta))

    def _once(self, job, binding):
        try:
            if self.current(binding.key):
                self._read(binding)
        except Exception as exc:
            self._publish(SyncFailure(binding.key, f"同步失败 · {type(exc).__name__}: {exc}"))
        finally:
            self._publish(FetchDone(job))

    def _poll(self, generation, wake, interval):
        failures = 0
        while self.running.is_set() and not self._shutdown.is_set():
            binding = self._binding
            if generation != binding.key.generation:
                return
            try:
                started = self._clock()
                self._read(binding)
                failures = 0
                wait = next_poll_wait(interval, self._clock() - started, 0)
            except Exception as exc:
                failures += 1
                wait = next_poll_wait(interval, 0, failures)
                limited = "11012005" in str(exc) or "当前系统正忙" in str(exc)
                reason = "带单本接口限流" if limited else "取数失败"
                self._publish(SyncFailure(binding.key, f"{reason}，{wait} 秒后自动重连"
                                          f"（第 {failures} 次）: {type(exc).__name__}: {exc}"))
            if wake.wait(wait):
                return

    def _dispatch(self, batch):
        if not self.current(batch.key):
            return
        if self.engine_busy:
            # Only public rolling histories can be superseded. Never coalesce
            # account updates, broker receipts or risk notifications here.
            if self._waiting is not None:
                self.dropped_batches += 1
            self._waiting = batch
            return
        self._execution_job = next(self._jobs)
        try:
            self._spawn("copy-execution", self._runner.run, self._execution_job,
                        batch, self.config, self.current, self._publish)
        except Exception:
            self._execution_job = None
            raise

    def accept(self, event: RuntimeEvent) -> Snapshot | SyncFailure | AccountPositions | RefreshRequested | None:
        """Consume on the owner thread. Return only events ready for presentation."""
        if isinstance(event, LeadBatch):
            self._dispatch(event)
        elif isinstance(event, FetchDone):
            if event.job == self._fetch_job:
                self._fetch_job = None
        elif isinstance(event, ExecutionDone):
            if event.job != self._execution_job:
                return None
            self._execution_job = None
            if self._waiting is not None:
                batch, self._waiting = self._waiting, None
                self._dispatch(batch)
        elif isinstance(event, RefreshRequested):
            self._refresh_due = True
        elif isinstance(event, (Snapshot, SyncFailure, AccountPositions)):
            if self.current(event.key):
                return event
        else:
            raise TypeError(f"Unknown runtime event: {type(event).__name__}")
        if self._refresh_due and not (self.engine_busy or self.fetch_busy or self._shutdown.is_set()):
            self._refresh_due = False
            return RefreshRequested()
        return None
