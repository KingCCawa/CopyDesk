"""Read-only analysis of observed paper fills. No account or order dependencies."""
from collections import Counter
from dataclasses import dataclass

from simulation.trial import Trade


@dataclass(frozen=True)
class Sample:
    name: str
    capital: float
    start: float
    end: float
    incomplete: bool
    trades: tuple[Trade, ...]

    @classmethod
    def capture(cls, trial, result, failed=False):
        first = min(trial.start, result.trades[0].time) if result.trades else trial.start
        return cls(trial.name or trial.pid, trial.capital, first, trial.last,
                   bool(failed or trial.gap or result.unmatched), tuple(result.trades))


@dataclass(frozen=True)
class Metrics:
    points: tuple[tuple[float, float], ...]
    drawdown: float
    exits: int
    wins: int
    streak: int
    factor: float | None
    long_share: float | None
    largest: str
    concentration: float | None
    adds: int
    adverse: int
    average_seconds: float | None
    fills: int

    @property
    def gain(self):
        return self.points[-1][1]

    @property
    def win_rate(self):
        return self.wins / self.exits if self.exits else None


def compare(samples, days=0):
    """Common observation window. Returns are P&L / original virtual capital."""
    if not samples:
        return []
    end = min(s.end for s in samples)
    start = max(s.start for s in samples)
    if days:
        start = max(start, end - days * 86400)
    if end <= start:
        return []
    return [analyze(s, start, end) for s in samples]


def analyze(sample, start, end):
    inventory = {}
    opened = Counter()
    points = [(start, 0.)]
    peak = sample.capital
    drawdown = pnl = profit = loss = long_value = duration = 0.
    wins = exits = run = streak = adds = adverse = fills = 0
    for trade in sample.trades:
        if trade.time > end:
            break
        key = trade.symbol, trade.side
        held, entry, since = inventory.get(key, (0., 0., 0.))
        qty = trade.quantity
        inside = trade.time >= start
        if inside:
            fills += 1
        if trade.pnl is None:
            if inside:
                value = qty * trade.price
                opened[trade.symbol] += value
                if trade.side == "LONG":
                    long_value += value
                if held:
                    adds += 1
                    sign = 1 if trade.side == "LONG" else -1
                    if (trade.price - entry) * sign < 0:
                        adverse += 1
            inventory[key] = (held + qty, (entry * held + trade.price * qty) / (held + qty),
                              (since * held + trade.time * qty) / (held + qty))
            continue
        # Replay already clipped each exit to the observed inventory. Carry its
        # weighted basis and entry time across the left edge of the window.
        if held - qty <= held * 1e-10:
            inventory.pop(key, None)
        else:
            inventory[key] = held - qty, entry, since
        if not inside:
            continue
        duration += max(0., trade.time - since)
        exits += 1
        wins += trade.pnl > 0
        run = run + 1 if trade.pnl < 0 else 0
        streak = max(run, streak)
        profit += max(0., trade.pnl)
        loss += max(0., -trade.pnl)
        pnl += trade.pnl
        wallet = sample.capital + pnl
        peak = max(peak, wallet)
        drawdown = max(drawdown, (peak - wallet) / peak)
        points.append((trade.time, pnl / sample.capital))
    if points[-1][0] < end:
        points.append((end, pnl / sample.capital))
    total = sum(opened.values())
    largest = max(opened, key=opened.get, default="")
    return Metrics(tuple(points), drawdown, exits, wins, streak, profit / loss if loss else None,
                   long_value / total if total else None, largest,
                   opened[largest] / total if total else None, adds, adverse,
                   duration / exits if exits else None, fills)
