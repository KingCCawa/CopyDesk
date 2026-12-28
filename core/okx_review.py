"""Read-only views of responses already fetched by the OKX reports."""
from collections import deque
from dataclasses import dataclass
from decimal import Decimal
import csv
import io
import time

from core.okx_activity import Fill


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
