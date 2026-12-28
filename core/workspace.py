"""Read-only workspace policy and status. No Qt, account keys or broker calls."""
from dataclasses import dataclass
from enum import Enum


@dataclass(frozen=True)
class Workspace:
    mode: str
    following: bool

    @property
    def paper(self):
        return self.mode == "watch" and not self.following

    @property
    def account(self):
        return self.mode in ("testnet", "live")


class Sync(Enum):
    UNBOUND = "unbound"
    WAITING = "waiting"
    FAILED = "failed"
    STALE = "stale"
    CURRENT = "current"


@dataclass(frozen=True)
class Observation:
    """A diagnostic snapshot, never an authorization to place an order."""
    bound: bool
    matches: bool
    failed: bool
    captured: float
    now: float
    max_age: float

    @property
    def age(self):
        if not self.bound or not self.matches or not self.captured:
            return None
        return max(0., self.now - self.captured)

    @property
    def sync(self):
        if self.failed:
            return Sync.FAILED
        if not self.bound:
            return Sync.UNBOUND
        if self.age is None:
            return Sync.WAITING
        if self.age > self.max_age:
            return Sync.STALE
        return Sync.CURRENT


@dataclass(frozen=True)
class OrderSummary:
    pending: int
    unsettled: int
    cancel_retries: int
    deferred: int
    residuals: int
    locked: bool
    ready: bool
    stop_issues: int

    @property
    def needs_review(self):
        return bool(self.unsettled or self.cancel_retries or self.deferred or self.residuals
                    or self.locked or not self.ready or self.stop_issues)


def order_summary(engine, observation):
    """Do not attribute cached orders to a different or outdated account."""
    if observation.sync is not Sync.CURRENT:
        return None
    journal = engine.journal
    stops = engine.protective_stops.copy()
    return OrderSummary(
        pending=len(engine.pending),
        unsettled=len(journal.active) + len(journal.proof_errors),
        cancel_retries=len(engine._cancel_retry),
        deferred=len(journal.deferred),
        residuals=len(journal.residuals),
        locked=bool(engine.risk_locked or engine._liq_blocked),
        ready=bool(engine.orders_ready and not journal.active and not engine._cancel_retry),
        stop_issues=sum(bool(s.get("inactive") or s.get("status") != "已挂单")
                        for s in stops.values()),
    )
