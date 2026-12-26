"""Bounded, in-memory observations. Never submit orders or rebuild from positions."""
from collections import OrderedDict
from dataclasses import dataclass, replace
from math import isfinite
import time


@dataclass(frozen=True)
class EntryReview:
    key: str
    symbol: str
    side: str
    price: float
    status: str
    decided: float
    order_id: str = ""
    quantity: float = 0.
    limit: float = 0.
    executed: float | None = None
    settled: float | None = None
    average: float | None = None
    leverage: int | None = None


class ReviewBook:
    """Track direct OPEN decisions. Synthetic top-ups have no one-to-one signal."""
    def __init__(self):
        self.rows = OrderedDict()

    def note(self, fill, status, pending=None):
        row = EntryReview(fill.key, fill.symbol, fill.side, fill.price, status, time.time())
        if pending is not None:
            row = replace(row, order_id=str(pending.order_id), quantity=pending.qty,
                          limit=pending.limit, leverage=getattr(pending, "leverage", None))
        self.rows[fill.key] = row
        self.rows.move_to_end(fill.key)
        if len(self.rows) > 500:
            self.rows.popitem(last=False)

    def settle(self, pending, executed, average=None):
        row = self.rows.get(pending.source_key)
        if row is None or not row.order_id or row.order_id != str(pending.order_id):
            return
        if executed is None:
            status = "成交量待核实"
        elif executed >= row.quantity:
            status = "全部成交"
        elif executed > 0:
            status = "部分成交"
        else:
            status = "终态未成交"
        try:
            price = float(average)
        except (ValueError, TypeError, OverflowError):
            price = 0
        self.rows[row.key] = replace(
            row, executed=executed, status=status, settled=time.time(),
            average=price if executed and isfinite(price) and price > 0 else None)


OFFSETS = (0, .1, .3, .5)


class PriceStudy:
    """First observed mark touch per signal and offset, with no fill assumptions."""
    def __init__(self):
        self.samples = OrderedDict()

    def observe(self, fills, points, marks, lifetime, now):
        for f in fills:
            point = points.get(f.key)
            if (f.action != "OPEN" or f.key in self.samples or not point or point.baseline
                    or point.order_age is None or point.order_age > lifetime
                    or not isfinite(f.price) or f.price <= 0):
                continue
            expiry = point.seen_at - point.order_age + lifetime
            self.samples[f.key] = (f, expiry, None)
            if len(self.samples) > 500:
                self.samples.popitem(last=False)
        for key, (f, expiry, best) in self.samples.items():
            if now > expiry:
                continue
            mark = marks.get(f.symbol)
            if mark and isfinite(mark) and mark > 0:
                edge = (1 - mark / f.price) * (100 if f.side == "LONG" else -100)
                self.samples[key] = (f, expiry, edge if best is None else max(edge, best))

    def counts(self, now, symbol=""):
        edges = [best for f, end, best in self.samples.values()
                 if now >= end and best is not None and (not symbol or symbol in f.symbol)]
        return len(edges), [sum(e + 1e-9 >= off for e in edges) for off in OFFSETS]
