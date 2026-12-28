"""Boundary between public price I/O and the serialized account writer."""
from dataclasses import dataclass
from time import monotonic
from typing import Callable, ContextManager, Mapping

from core.messages import ExecutionDone, LeadBatch, SessionKey, Snapshot, SyncFailure


@dataclass(frozen=True)
class ExecutionRunner:
    lock: ContextManager
    read_marks: Callable[[], dict]
    execute: Callable
    clock: Callable[[], float] = monotonic

    def run(self, job: int, batch: LeadBatch, config: Mapping,
            current: Callable[[SessionKey], bool], publish: Callable):
        key = batch.key
        try:
            if not current(key):
                return
            started = self.clock()
            marks = self.read_marks()
            ready = self.clock()
            with self.lock:
                if not current(key):
                    return
                locked = self.clock()
                timing = batch.meta.get("timing")
                if timing:
                    timing.update(marks_ms=round((ready - started) * 1000),
                                  lock_ms=round((locked - ready) * 1000))
                if locked - ready > 5:
                    marks = {}
                result = self.execute(batch.fills, config, batch.meta, marks=marks)
                if not current(key):
                    return
                # Publish in lock order with the account stream. The UI will
                # check the session again when it eventually consumes the item.
                if result is not None and not result.get("error"):
                    publish(Snapshot(key, result))
                    return
            reason = "执行配置无效，本轮跳过" if result is None else result["error"]
            publish(SyncFailure(key, reason))
        except Exception as exc:
            publish(SyncFailure(key, f"引擎执行失败: {type(exc).__name__}: {exc}"))
        finally:
            # A superseded job still has to release its own scheduler slot.
            publish(ExecutionDone(job))
