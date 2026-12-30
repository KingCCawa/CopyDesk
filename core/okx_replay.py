"""Local replay of public closed positions and independent read-only account checks."""
from collections import deque
from dataclasses import dataclass, replace
from decimal import Decimal
import time

from core.okx import Position
from core.okx_account import Holding
from core.okx_activity import millis


@dataclass(frozen=True)
class Leg:
    record: Position
    status: str
    change: Decimal | None
    balance: Decimal | None


def _change(entry, price, ticket):
    delta = (price - entry.opened) * ticket / entry.opened
    return -delta if entry.side == "空" else delta


@dataclass(frozen=True)
class EquitySample:
    stamp: int
    equity: Decimal
    balance: Decimal
    floating: Decimal
    available: Decimal
    segment: int


class PaperWatch:
    """One lead per session. Only observed entries and explicit matching exits count."""
    LIMIT = 2000

    def __init__(self, code, started, capital, ticket, current, history):
        self.code = code
        self.started = started
        self.accept_from = started
        self.balance = self.capital = Decimal(capital)
        self.ticket = Decimal(ticket)
        if not 0 < self.ticket <= self.capital:
            raise ValueError("Invalid paper budget")
        self.baseline = {str(r.ref) for r in (*current, *history)}
        self.legs = {}
        self.active = set()
        self.missing = set()
        self.marks = {}
        self.samples = deque(maxlen=5760)
        self.segment = 1
        self._sample(started)

    def interrupt(self):
        """Keep earlier samples for export, but never chart across unknown prices."""
        self.marks.clear()
        self._break_segment()

    def _break_segment(self):
        if self.samples and self.samples[-1].segment == self.segment:
            self.segment += 1

    def _sample(self, stamp):
        floating = self.unrealized
        if floating is None:
            # Known marks remain useful even when the total is unavailable.
            self._break_segment()
            return
        if self.samples:
            previous = self.samples[-1]
            if stamp < previous.stamp or stamp - previous.stamp > 45000:
                self._break_segment()
            elif stamp == previous.stamp and previous.segment == self.segment:
                self.samples.pop()
        self.samples.append(EquitySample(stamp, self.balance + floating, self.balance,
                                         floating, self.available, self.segment))

    def trend(self):
        points = []
        for sample in reversed(self.samples):
            if sample.segment != self.segment:
                break
            points.append((sample.stamp / 1000, sample.equity))
        points.reverse()
        if len(points) < 2 or points[0][1] <= 0:
            return points, None
        high = points[0][1]
        decline = Decimal(0)
        for _, value in points:
            high = max(high, value)
            decline = max(decline, (high - value) / high)
        return points, decline

    @property
    def available(self):
        return self.balance - self.ticket * len(self.active)

    def floating(self, key):
        price = self.marks.get(key)
        return _change(self.legs[key].record, price, self.ticket) if price is not None else None

    @property
    def unrealized(self):
        if self.active != self.marks.keys():
            return None
        return sum((self.floating(k) for k in self.active), Decimal(0))

    @property
    def equity(self):
        floating = self.unrealized
        return self.balance + floating if floating is not None else None

    def update(self, code, current, history, *, now=None, resume=False):
        if code != self.code:
            return
        stamp = time.time_ns() // 1000000 if now is None else now
        if resume:
            # Keep prior reservations, but never retroactively copy entries opened while away.
            self.accept_from = max(self.accept_from, stamp)
            self.baseline = {str(r.ref) for r in (*current, *history)}
        # Never backfill an entry from an exit. Late reports cannot change a past decision.
        exits = {str(r.ref): r for r in history}
        # History can arrive before a stale open snapshot and later roll off
        # the history page. An observed exit must never become a new entry.
        self.baseline.update(key for key in exits if key not in self.legs)
        self.missing = self.active.difference(str(r.ref) for r in current)
        events = []
        for key in self.active.intersection(exits):
            r = exits[key]
            entry = self.legs[key].record
            if (r.instrument == entry.instrument and r.side == entry.side
                    and millis(r.timestamp) > millis(entry.open_time)
                    and r.price and r.price > 0):
                events.append((millis(r.timestamp), 0, key, r))
        for r in current:
            key = str(r.ref)
            if (key not in self.baseline and key not in self.legs and key not in exits
                    and millis(r.open_time) >= self.accept_from):
                events.append((millis(r.open_time), 1, key, r))
        for _, opening, key, r in sorted(events, key=lambda e: e[:3]):
            if opening:
                if len(self.legs) >= self.LIMIT or key in self.legs:
                    continue
                if (not r.instrument.endswith("-USDT-SWAP") or r.side not in ("多", "空")
                        or not r.opened or r.opened <= 0):
                    status = "不支持或资料不全"
                elif self.available < self.ticket:
                    status = "可用本金不足"
                else:
                    self.active.add(key)
                    status = "模拟持仓中"
                self.legs[key] = Leg(r, status, None, None)
            else:
                entry = self.legs[key].record
                change = _change(entry, r.price, self.ticket)
                self.balance += change
                self.active.remove(key)
                self.missing.discard(key)
                record = replace(entry, price=r.price, timestamp=r.timestamp)
                self.legs[key] = Leg(record, "模拟平仓", change, self.balance)

        # Replace marks on each successful poll. Never reuse a vanished position's price.
        self.marks.clear()
        for r in current:
            key = str(r.ref)
            if key in self.active and r.price and r.price > 0:
                entry = self.legs[key].record
                if (r.instrument, r.side) == (entry.instrument, entry.side):
                    self.marks[key] = r.price
        self._sample(stamp)


@dataclass(frozen=True)
class Replay:
    legs: tuple
    curve: tuple
    balance: Decimal
    drawdown: Decimal
    peak_used: Decimal


def replay(history, capital, ticket):
    """Reserve a fixed USDT notional per entry. Same-time exits release funds first."""
    capital, ticket = Decimal(capital), Decimal(ticket)
    if not 0 < ticket <= capital:
        raise ValueError("Invalid replay budget")
    events = []
    legs = {}
    for i, r in enumerate(history):
        start, end = millis(r.open_time), millis(r.timestamp)
        if (not r.instrument.endswith("-USDT-SWAP") or r.side not in ("多", "空")
                or not r.opened or r.opened <= 0 or not r.price or r.price <= 0
                or not 0 < start < end):
            legs[i] = Leg(r, "不支持或资料不全", None, None)
            continue
        events.extend(((start, 1, str(r.ref), i), (end, 0, str(r.ref), i)))
    balance = high = capital
    used = peak = drop = Decimal(0)
    curve = {}
    active = set()
    for stamp, opening, _, i in sorted(events):
        r = history[i]
        if opening:
            if balance - used < ticket:
                legs[i] = Leg(r, "可用本金不足", None, None)
                continue
            curve.setdefault(stamp, balance)
            active.add(i)
            used += ticket
            peak = max(peak, used)
        elif i in active:
            active.remove(i)
            used -= ticket
            change = _change(r, r.price, ticket)
            balance += change
            legs[i] = Leg(r, "模拟平仓", change, balance)
            curve[stamp] = balance
    for value in curve.values():
        high = max(high, value)
        drop = max(drop, (high - value) / high)
    # A skip is recorded at entry, a fill at exit. Break ties by input row
    # so comparing two budgets aligns even identical timestamps and refs.
    ordered = [legs[i] for i in sorted(legs, key=lambda i: (-millis(history[i].timestamp), i))]
    return Replay(tuple(ordered), tuple(curve.items()), balance, drop, peak)


@dataclass(frozen=True)
class SizeScenario:
    ticket: int
    result: Replay
    filled: int
    insufficient: int
    differences: tuple

    @property
    def added(self):
        return sum(new.change is not None for _, new in self.differences)

    @property
    def missed(self):
        return len(self.differences) - self.added

    @property
    def participation_delta(self):
        return sum(((new.change or 0) - (old.change or 0) for old, new in self.differences), Decimal(0))


def compare_sizes(history, capital, baseline, custom):
    """Replay the same entire snapshot for each whole-USDT amount, baseline first."""
    history = tuple(history)
    amounts = {max(1, capital * pct // 100) for pct in (5, 10, 25, 50, 100)}
    amounts.add(custom)
    cases = []
    for ticket in (baseline, *sorted(amounts - {baseline})):
        result = replay(history, capital, ticket)
        reference = cases[0].result if cases else result
        changes = tuple((a, b) for a, b in zip(reference.legs, result.legs, strict=True)
                        if (a.change is None) != (b.change is None))
        cases.append(SizeScenario(ticket, result,
                                  sum(leg.change is not None for leg in result.legs),
                                  sum(leg.status == "可用本金不足" for leg in result.legs),
                                  changes))
    return tuple(cases)


@dataclass(frozen=True)
class RiskRow:
    holding: Holding
    distance: Decimal | None
    weight: Decimal | None
    near: bool
    concentrated: bool


def assess(rows, distance_limit, weight_limit):
    """Distance is a directional price gap; concentration combines both sides."""
    totals = {}
    complete = all(r.notional is not None for r in rows)
    if complete:
        for r in rows:
            totals[r.instrument] = totals.get(r.instrument, 0) + abs(r.notional)
    gross = sum(totals.values())
    results = []
    for r in rows:
        distance = None
        if r.mark and r.mark > 0 and r.liquidation and r.liquidation > 0:
            distance = (r.mark - r.liquidation) / r.mark * 100
            if r.side == "空":
                distance = -distance
        weight = totals[r.instrument] / gross * 100 if gross else None
        results.append(RiskRow(r, distance, weight,
                               distance is not None and distance <= distance_limit,
                               weight is not None and weight >= weight_limit))
    return sorted(results, key=lambda item: (not item.near, not item.concentrated,
                                             item.distance is None, item.distance or 0))
