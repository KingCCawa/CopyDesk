"""Read-only views of responses already fetched by the OKX reports."""
from collections import deque
from dataclasses import dataclass
from decimal import Decimal
import csv
import io
import time

from core.okx_activity import Fill


@dataclass(frozen=True)
class PnlWindow:
    points: tuple
    currency: str
    decline: Decimal


def pnl_window(points, currency):
    """Only differences leave the account view. Allocation is not an equity baseline."""
    if len(points) < 2 or not currency or points[-1][0] <= points[0][0]:
        return None
    start = high = points[0][1]
    drop = Decimal(0)
    relative = []
    for stamp, value in points:
        high = max(high, value)
        drop = max(drop, high - value)
        relative.append((stamp, value - start))
    return PnlWindow(tuple(relative), currency, drop)


@dataclass(frozen=True)
class CloseStats:
    instrument: str
    side: str
    currency: str
    count: int
    wins: int
    losses: int
    flat: int
    missing: int
    total: Decimal | None

    @property
    def win_rate(self):
        known = self.count - self.missing
        return self.wins / known if known else None


def close_stats(events):
    groups = {}
    for event in events:
        if event.key[0] == "closed":
            key = (event.instrument, event.side, event.currency)
            groups.setdefault(key, []).append(event.pnl)
    results = []
    for key, values in groups.items():
        known = [x for x in values if x is not None]
        missing = len(values) - len(known)
        results.append(CloseStats(*key, len(values), sum(x > 0 for x in known),
                                  sum(x < 0 for x in known), known.count(0), missing,
                                  sum(known) if key[2] and not missing else None))
    return sorted(results, key=lambda r: (-r.count, r.instrument, r.side, r.currency))


class PnlHistory:
    """Keep observations only while the same current copy relationship exists."""

    def __init__(self):
        self.clear()

    def clear(self):
        self._series = {}

    @staticmethod
    def key(row):
        return row.code, row.currency, row.since

    def update(self, rows, now=None):
        stamp = time.time() if now is None else now
        current = {}
        for row in rows:
            if row.total is None or not row.currency:
                continue
            key = self.key(row)
            samples = self._series.get(key)
            if not samples or stamp < samples[-1][0]:
                samples = deque(maxlen=5760)
            elif stamp == samples[-1][0]:
                samples.pop()
            samples.append((stamp, row.total))
            current[key] = samples
        self._series = current

    def points(self, row):
        return tuple(self._series.get(self.key(row), ()))


@dataclass(frozen=True)
class OrderReview:
    fill: Fill
    count: int


def orders(fills):
    """Summarize only the observed portion of an order, never infer a final fill."""
    groups = {}
    for fill in fills:
        identity = ("order", fill.order) if fill.order else ("fill", fill.key)
        key = (identity, fill.instrument, fill.side, fill.position, fill.currency)
        groups.setdefault(key, []).append(fill)

    def total(group, field):
        values = [getattr(f, field) for f in group]
        return None if None in values else sum(values, Decimal(0))

    results = []
    for key, group in groups.items():
        row = group[0]
        size = total(group, "size") if all(f.size and f.size > 0 for f in group) else None
        price = None
        if size and all(f.price and f.price > 0 for f in group):
            price = sum(f.size * f.price for f in group) / size
        # Missing currency cannot establish like units for aggregation.
        can_sum = bool(row.currency) or len(group) == 1
        summary = Fill(key, max(f.time for f in group), row.instrument, row.side, row.position,
                       size, price, total(group, "pnl") if can_sum else None,
                       total(group, "fee") if can_sum else None, row.currency, row.order)
        results.append(OrderReview(summary, len(group)))
    return sorted(results, key=lambda r: r.fill.time, reverse=True)


def csv_bytes(headers, records):
    """Only explicit report columns may be passed in. Keep external text inert."""
    def cell(value):
        if value is None:
            return ""
        if isinstance(value, Decimal):
            return format(value, "f")
        if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
            return "'" + value
        return value

    out = io.StringIO(newline="")
    writer = csv.writer(out)
    writer.writerow(headers)
    writer.writerows([cell(v) for v in record] for record in records)
    return out.getvalue().encode("utf-8-sig")
