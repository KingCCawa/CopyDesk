"""Local replay of public closed positions and independent read-only account checks."""
from dataclasses import dataclass
from decimal import Decimal

from core.okx import Position
from core.okx_account import Holding
from core.okx_activity import millis


@dataclass(frozen=True)
class Leg:
    record: Position
    status: str
    change: Decimal | None
    balance: Decimal | None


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
            change = (r.price - r.opened) * ticket / r.opened
            if r.side == "空":
                change = -change
            balance += change
            legs[i] = Leg(r, "模拟平仓", change, balance)
            curve[stamp] = balance
    for value in curve.values():
        high = max(high, value)
        drop = max(drop, (high - value) / high)
    ordered = sorted(legs.values(), key=lambda leg: millis(leg.record.timestamp), reverse=True)
    return Replay(tuple(ordered), tuple(curve.items()), balance, drop, peak)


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
