"""Read-only lead data. A failed request never renews the balance cache."""
from math import isfinite
from threading import RLock
from core.timing import SignalClock
import time


class LeadFeed:
    """One public feed, with its own lock, cache and observation baseline."""
    def __init__(self, factory=None):
        self.lock = RLock()
        self._factory = factory
        self.api = None
        self._api_pid = ""
        self._measured_session = None
        self._invalidate_cache()

    def reset(self):
        with self.lock:
            self.api = None
            self._api_pid = ""
            self._measured_session = None
            self._invalidate_cache()

    def try_invalidate(self):
        if not self.lock.acquire(blocking=False):
            return False
        try:
            self._invalidate_cache()
            return True
        finally:
            self.lock.release()

    def fetch_events(self, cfg, *, generation=0):
        pid = str(cfg["portfolio_id"])
        with self.lock:
            if self.api is None or getattr(self, "_api_pid", "") != pid:
                factory = self._factory
                if factory is None:
                    from api_feed import LeadApi
                    factory = LeadApi
                self.api = factory(pid)
                self._api_pid = pid
                self._invalidate_cache()
            session = (pid, generation)
            if self._measured_session != session:
                self._measured_session = session
                self._signal_clock = SignalClock()
            start = time.monotonic()
            fills = self.api.fills(rows=500)
            received = time.monotonic()
            wall = time.time()
            try:
                new_entry = any(f.action == "OPEN" and f.key not in self._signal_clock.observations
                                for f in fills)
                if self._detail_cache is None or received - self._detail_ts >= 60 or new_entry:
                    data = self.api.detail()
                    balance = float(data.get("marginBalance") or 0)
                    if not isfinite(balance) or balance <= 0:
                        raise ValueError("带单员余额无效，已跳过本轮")
                    self._detail_cache = {
                        "balance": balance, "nickname": data.get("nickname"),
                        "copiers": f"{data.get('currentCopyCount')}/{data.get('maxCopyCount')}",
                    }
                    self._detail_ts = time.monotonic()
                detail = dict(self._detail_cache)
                age = time.monotonic() - self._detail_ts
            except (OSError, RuntimeError, ValueError, TypeError, AttributeError, OverflowError):
                if cfg.get("mode") != "watch":
                    raise
                # Public fills remain useful without a wallet. Never renew the old
                # balance or use this degraded snapshot as a trading baseline.
                detail = {"balance": 0., "balance_unavailable": True}
                age = 0.
            if age >= 60 or time.monotonic() - received >= 60:
                raise ValueError("带单员余额已过期，等待重新同步")
            # Rejected snapshots must not consume the next successful alert.
            timing = self._signal_clock.observe(fills, wall)
            timing.update(received=received, request_ms=round((received-start)*1000))
            timing["entry_deadline"] = (received if detail.get("balance_unavailable")
                                        else min(received, self._detail_ts) + 60)
            return fills, dict(detail, balance_age_s=round(age, 1), timing=timing)

    def _invalidate_cache(self):
        self._detail_cache = None
        self._detail_ts = 0.0
