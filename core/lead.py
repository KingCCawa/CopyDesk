"""Read-only lead data. A failed request never renews the balance cache."""
from math import isfinite
from core.timing import SignalClock
import time


class LeadFeedMixin:
    def fetch_events(self, cfg):
        pid = str(cfg["portfolio_id"])
        with self._api_lock:
            if self.api is None or getattr(self, "_api_pid", "") != pid:
                from api_feed import LeadApi
                self.api = LeadApi(pid)
                self._api_pid = pid
                self._invalidate_cache()
            session = (pid, getattr(self, "_generation", 0))
            if getattr(self, "_measured_session", None) != session:
                self._measured_session = session
                self._signal_clock = SignalClock()
            start = time.monotonic()
            fills = self.api.fills(rows=500)
            received = time.monotonic()
            wall = time.time()
            try:
                if self._detail_cache is None or received - self._detail_ts >= 60:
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

    def _fetch_worker(self, cfg, generation):
        try:
            fills, meta = self.fetch_events(cfg)
            self.events.put(("batch", fills, cfg, dict(meta, _generation=generation)))
        except Exception as exc:
            self.events.put(("sync_error", generation, id(cfg), f"同步失败 · {type(exc).__name__}: {exc}"))
        finally:
            self.events.put(("fetch_done",))
