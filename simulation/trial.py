"""Public-fill replay. No broker, credentials, execution engine or exchange writes."""
from dataclasses import dataclass, field
import json
from datetime import datetime
import math

from core.targets import binance_id
from feed import Fill

MAX_EVENTS = 5000


def timestamp(f):
    return (f.order_ms / 1000 if f.order_ms else
            datetime.strptime(f.ts[:19], "%Y-%m-%d %H:%M:%S").timestamp())


def _positive(x):
    if not isinstance(x, (int, float)) or isinstance(x, bool) or not math.isfinite(x) or x <= 0:
        raise ValueError("Invalid trial number")
    return x


def event_key(f):
    if (f.action not in ("OPEN", "CLOSE") or f.side not in ("LONG", "SHORT")
            or not isinstance(f.symbol, str) or not f.symbol):
        raise ValueError("Invalid direction or symbol")
    _positive(f.price)
    _positive(f.qty)
    if f.updated_ms is not None:
        _positive(f.updated_ms)
    stamp = _positive(timestamp(f))
    datetime.fromtimestamp(stamp)
    return stamp, f.action != "OPEN", f.symbol, f.side


@dataclass(frozen=True)
class Trade:
    time: float
    symbol: str
    side: str
    action: str
    quantity: float
    price: float
    pnl: float | None


@dataclass
class Attribution:
    symbol: str
    side: str
    closes: int = 0
    wins: int = 0
    profit: float = 0.
    loss: float = 0.

    @property
    def realized(self):
        return self.profit + self.loss


def weekly_attribution(trades, now):
    """Group matched exit fills, including exits from lots opened before the window."""
    groups = {}
    for trade in trades:
        if trade.pnl is None or not now - 7*86400 <= trade.time <= now:
            continue
        key = trade.symbol, trade.side
        row = groups.setdefault(key, Attribution(*key))
        row.closes += 1
        row.wins += int(trade.pnl > 0)
        row.profit += max(0., trade.pnl)
        row.loss += min(0., trade.pnl)
    return sorted(groups.values(), key=lambda r: (-abs(r.realized), r.symbol, r.side))


@dataclass
class Result:
    trades: list = field(default_factory=list)
    positions: list = field(default_factory=list)
    realized: float = 0.
    floating: float | None = 0.
    drawdown: float = 0.
    unmatched: int = 0

    def balance_points(self, trial):
        """Realized balance at matched exits, bounded by actual observation times."""
        if not self.trades or not trial.last:
            return []
        start = min(trial.start, self.trades[0].time)
        points = [(start, trial.capital)]
        pnl = 0.
        for trade in self.trades:
            if trade.pnl is not None:
                pnl += trade.pnl
                points.append((trade.time, trial.capital + pnl))
        if len(points) == 1:
            return []
        if trial.last > points[-1][0]:
            points.append((trial.last, points[-1][1]))
        return points

    @property
    def total(self):
        return None if self.floating is None else self.realized + self.floating


@dataclass
class Trial:
    pid: str
    capital: float
    start: float
    recent: bool = False
    name: str = ""
    basis: float = 0.
    last: float = 0.
    gap: bool = False
    history: dict = field(default_factory=dict)
    _encoded: bytes | None = field(default=None, init=False, repr=False, compare=False)

    def __post_init__(self):
        if binance_id(self.pid) != self.pid or not 1 <= _positive(self.capital) <= 1e9:
            raise ValueError("Invalid trial")
        datetime.fromtimestamp(_positive(self.start))
        if type(self.recent) is not bool:
            raise ValueError("Invalid trial mode")

    def update(self, fills, balance, name, now):
        """Replace revised cumulative orders and rebuild, never add the same receipt twice."""
        basis = self.basis or _positive(balance)
        datetime.fromtimestamp(_positive(now))
        if now < max(self.start, self.last):
            raise ValueError("Clock moved backwards")
        batch = {}
        oldest = None
        gap = self.gap
        for f in fills:
            key = event_key(f)
            oldest = key[0] if oldest is None else min(oldest, key[0])
            if key[0] > now:
                gap = True
                continue
            if not self.recent and key[0] < self.start:
                continue
            # Public API has no stable order id. Coalesce orders sharing a millisecond.
            if key in batch:
                prev = batch[key]
                value = prev.price * prev.qty + f.price * f.qty
                qty = prev.qty + f.qty
                updated = max(prev.updated_ms or 0, f.updated_ms or 0) or None
                f = Fill(f.ts, f.action, f.side, f.symbol, value/qty, qty, value,
                         order_ms=f.order_ms, updated_ms=updated)
            batch[key] = f
        if len(self.history.keys() | batch.keys()) > MAX_EVENTS:
            raise OverflowError("Trial capacity reached")
        if oldest is not None and oldest > (self.last or self.start):
            gap = True
        for key, fill in list(batch.items()):
            known = self.history.get(key)
            if known and (fill.qty < known.qty or
                          (known.updated_ms and fill.updated_ms and fill.updated_ms < known.updated_ms)):
                # A sliding window can lose part of a bucket. Cached responses can
                # also contain an earlier revision at exactly the same quantity.
                del batch[key]
                gap = True
                continue
            _positive(fill.price * fill.qty * (self.capital / basis))
        self._encoded = None
        self.gap = gap
        self.history.update(batch)
        self.name = str(name or self.name or self.pid)[0:64]
        self.basis = basis
        self.last = now

    def replay(self, marks):
        result = Result()
        positions = {}
        peak = self.capital
        for key, f in sorted(self.history.items()):
            side = f.symbol, f.side
            sign = 1 if f.side == "LONG" else -1
            held, entry = positions.get(side, (0., 0.))
            qty = f.qty * (self.capital / self.basis)
            pnl = None
            if f.action == "OPEN":
                positions[side] = held + qty, (entry * held + f.price * qty) / (held + qty)
            else:
                if qty > held * (1 + 1e-10):
                    result.unmatched += 1
                if not held:
                    continue
                qty = min(qty, held)
                pnl = (f.price - entry) * qty * sign
                result.realized += pnl
                wallet = self.capital + result.realized
                peak = max(peak, wallet)
                result.drawdown = max(result.drawdown, (peak - wallet) / peak)
                if held - qty <= held * 1e-10:
                    del positions[side]
                else:
                    positions[side] = held - qty, entry
            result.trades.append(Trade(key[0], f.symbol, f.side, f.action, qty, f.price, pnl))
        for (symbol, side), (qty, entry) in positions.items():
            mark = marks.get(symbol)
            if not isinstance(mark, (float, int)) or not math.isfinite(mark) or mark <= 0:
                mark = floating = result.floating = None
            else:
                floating = (mark - entry) * qty * (1 if side == "LONG" else -1)
                if result.floating is not None:
                    result.floating += floating
            result.positions.append((symbol, side, qty, entry, mark, floating))
        return result

    def dump(self):
        return dict(pid=self.pid, capital=self.capital, start=self.start, recent=self.recent,
                    name=self.name, basis=self.basis, last=self.last, gap=self.gap,
                    events=[vars(f).copy() for f in self.history.values()])

    def encoded(self):
        """One JSON array element. Only an accepted update changes a trader's saved state."""
        if self._encoded is None:
            self._encoded = json.dumps(self.dump(), ensure_ascii=False, separators=(",", ":"),
                                       allow_nan=False).encode("utf-8")
        return self._encoded

    @classmethod
    def restore(cls, data):
        events = data["events"]
        if (not isinstance(events, list) or len(events) > MAX_EVENTS
                or type(data["gap"]) is not bool
                or (not data["last"] and (events or data["basis"]))):
            raise ValueError("Inconsistent trial history")
        trial = cls(data["pid"], data["capital"], data["start"], data["recent"])
        if data["last"]:
            trial.update([Fill(**f) for f in events], data["basis"], data["name"], data["last"])
            if len(trial.history) != len(events):
                raise ValueError("Incomplete trial history")
        trial.gap = data["gap"]
        return trial


def snapshot(ids, established=frozenset()):
    """An established trial uses its immutable starting equity, even after restart."""
    from api_feed import LeadApi, mark_prices
    results = {}
    for pid in ids:
        try:
            api = LeadApi(pid)
            balance = name = None
            if pid not in established:
                detail = api.detail()
                balance = _positive(float(detail.get("marginBalance") or 0))
                name = detail.get("nickname")
            results[pid] = (api.fills(rows=500, aggregate=False), balance, name)
        except Exception:
            continue
    try:
        marks = mark_prices(ttl=0) if results else {}
    except Exception:
        marks = {}
    return results, marks
