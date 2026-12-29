"""Descriptive statistics for a single public snapshot. Never combine settlement units."""
from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal
from statistics import median

from core.okx_activity import millis

DAY = 86_400_000


def duration(row):
    start, end = millis(row.open_time), millis(row.timestamp)
    return end - start if 0 < start <= end else None


def previous_days(candles):
    """Key by the following UTC day. Never fill missing candles forward."""
    result = {}
    for stamp, opening, _, _, close in candles:
        if stamp % DAY == 0 and opening > 0 and close > 0:
            move = Decimal(str(close)) / Decimal(str(opening)) - 1
            result[stamp + DAY] = "up" if move >= Decimal(".01") else "down" if move <= Decimal("-.01") else "flat"
    return result


def regime(row, days):
    opened = millis(row.open_time)
    return days.get(opened - opened % DAY, "unknown") if duration(row) is not None else "unknown"


@dataclass(frozen=True)
class Summary:
    count: int
    known: int
    wins: int
    total: Decimal | None
    dependency: Decimal | None
    without_best: Decimal | None
    streak: int | None
    median_ms: float | None


def summarize(rows):
    rows = tuple(rows)
    if len({r.currency for r in rows}) > 1:
        raise ValueError("Mixed currencies")
    results = [r.pnl for r in rows if r.currency and r.pnl is not None]
    positive = [v for v in results if v > 0]
    total = sum(results) if results else None
    times = [t for r in rows if (t := duration(r)) is not None]
    # Timestamp ties have no reliable execution order. Count consecutive
    # all-loss timestamps, broken by an unknown, flat or winning record.
    groups = defaultdict(list)
    for r in rows:
        if r.currency and millis(r.timestamp):
            groups[millis(r.timestamp)].append(r.pnl)
    longest = run = 0
    for stamp in sorted(groups):
        run = run + 1 if all(x is not None and x < 0 for x in groups[stamp]) else 0
        longest = max(longest, run)
    return Summary(len(rows), len(results), len(positive), total,
                   max(positive) / sum(positive) if positive else None,
                   total - max(positive) if positive else None,
                   longest if any(x is not None for group in groups.values() for x in group) else None,
                   median(times) if times else None)


@dataclass(frozen=True)
class Increase:
    stamp: int
    instrument: str
    side: str
    before: Decimal
    after: Decimal
    old_price: Decimal
    new_price: Decimal

    @property
    def adverse(self):
        return self.new_price < self.old_price if self.side == "多" else self.new_price > self.old_price


def observed_increases(previous, current, stamp):
    """Compare public position sizes, never infer individual fills between polls."""
    def key(r):
        return (r.ref, r.instrument, r.side, millis(r.open_time))
    prior = {key(r): r for r in previous}
    for r in current:
        old = prior.pop(key(r), None)
        if (old and r.ref and r.instrument and millis(r.open_time) and r.side in ("多", "空")
                and old.contracts and r.contracts and 0 < old.contracts < r.contracts
                and old.opened and r.opened and min(old.opened, r.opened) > 0):
            yield Increase(stamp, r.instrument, r.side, old.contracts, r.contracts, old.opened, r.opened)
