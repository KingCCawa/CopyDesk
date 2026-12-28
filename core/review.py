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
    event_time: str = ""
    order_ms: int | None = None
    seen_at: float | None = None
    started: float | None = None
    sent: float | None = None
    returned: float | None = None
    venue_updated: float | None = None
    terminal: str = ""
    client_id: str = ""
    requested: float | None = None
    target: float | None = None
    booked: float | None = None
    requested_leverage: int | None = None
    constraints: tuple[str, ...] = ()
    monitoring: bool = False
    attempts: int = 1
    error_code: int | None = None

    @property
    def reduced(self):
        return bool(self.order_id and self.requested is not None and self.quantity > 0
                    and self.requested - self.quantity > max(1e-12, self.requested * 1e-10))

    @property
    def issues(self):
        """Independent flags. A reduced order can also be partially filled."""
        if self.monitoring or self.status in ("仅监控", "目标已覆盖", "批次已合并或已平"):
            return ()
        flags = []
        if self.status == "回执待核实" or (self.status == "成交量待核实" and self.order_id):
            flags.append("待核实")
        elif self.executed == 0:
            flags.append("零成交")
        elif self.executed is not None and self.executed < self.quantity:
            flags.append("部分成交")
        elif self.status == "提交失败":
            flags.append("提交失败")
        elif self.sent is None and not self.order_id:
            flags.append("未提交")
        if self.reduced:
            flags.append("缩量")
        return tuple(flags)

    def reason_for(self, category):
        if category == "缩量" and self.constraints:
            return self.constraints[0]
        return self.reason

    @property
    def reason(self):
        if self.terminal and self.executed is not None and self.executed < self.quantity:
            return self.terminal
        if self.constraints and (self.status in ("低于限额或步进", "保护或委托限制")
                                 or self.reduced and self.status in ("已提交", "全部成交")):
            return self.constraints[0]
        return self.status


def venue_time(order):
    """Last order update in the terminal receipt. Never infer an actual fill timestamp."""
    try:
        raw = order.get("updateTime")
        if isinstance(raw, bool):
            return None
        value = float(raw) / 1000
        return value if 946684800 <= value < 4102444800 else None
    except (AttributeError, TypeError, ValueError, OverflowError):
        return None


class ReviewBook:
    """Track direct OPEN decisions. Synthetic top-ups have no one-to-one signal."""
    def __init__(self):
        self.rows = OrderedDict()

    def note(self, fill, status, pending=None, **facts):
        previous = self.rows.get(fill.key)
        if pending is not None:
            facts.update(order_id=str(pending.order_id), quantity=pending.qty, limit=pending.limit,
                         leverage=getattr(pending, "leverage", None))
        row = EntryReview(fill.key, fill.symbol, fill.side, fill.price, status, time.time(),
                          event_time=fill.ts, order_ms=getattr(fill, "order_ms", None),
                          seen_at=previous.seen_at if previous else None,
                          attempts=previous.attempts + 1 if previous else 1, **facts)
        self.rows[fill.key] = row
        self.rows.move_to_end(fill.key)
        if len(self.rows) > 500:
            self.rows.popitem(last=False)

    def attach_observations(self, points):
        for key, point in points.items():
            row = self.rows.get(key)
            if row and row.seen_at is None and not point.baseline and point.seen_at <= row.decided:
                self.rows[key] = replace(row, seen_at=point.seen_at)

    def _matching(self, pending):
        row = self.rows.get(pending.source_key)
        if pending.source_key == "recovered":
            row = next((r for r in reversed(self.rows.values()) if r.symbol == pending.symbol
                        and r.order_id == str(pending.order_id) and r.client_id), None)
        if (row and row.symbol == pending.symbol and row.order_id
                and row.order_id == str(pending.order_id)):
            return row
        return None

    def unverified(self, pending):
        row = self._matching(pending)
        if row and row.executed is None:
            self.rows[row.key] = replace(row, status="成交量待核实")

    def recover(self, symbol, client_id, order, executed):
        """Link a lost submission response by the original client id, within this session only."""
        if not client_id or order.get("clientOrderId") != client_id or order.get("orderId") is None:
            return
        row = next((r for r in reversed(self.rows.values())
                    if r.client_id == client_id and r.symbol == symbol), None)
        if not row or row.order_id and row.order_id != str(order["orderId"]):
            return
        row = replace(row, order_id=str(order["orderId"]), status="已提交")
        if executed is None:
            self.rows[row.key] = row
        else:
            self._finish(row, executed, order.get("avgPrice"), order, "")

    def settle(self, pending, executed, average=None, *, order=None, cause=""):
        row = self._matching(pending)
        if row is not None:
            self._finish(row, executed, average, order, cause)

    def _finish(self, row, executed, average, order, cause):
        if executed is None:
            self.rows[row.key] = replace(row, status="成交量待核实")
            return
        if executed >= row.quantity:
            status = "全部成交"
        elif executed > 0:
            status = "部分成交"
        else:
            status = "终态未成交"
        try:
            price = float(average)
        except (ValueError, TypeError, OverflowError):
            price = 0
        terminal = (order or {}).get("status")
        reason = {"REJECTED": "交易所拒单", "EXPIRED": "委托已过期",
                  "EXPIRED_IN_MATCH": "撮合时过期"}.get(terminal, cause)
        if not reason and terminal == "CANCELED":
            reason = "委托已撤销"
        self.rows[row.key] = replace(
            row, executed=executed, status=status, settled=time.time(),
            venue_updated=venue_time(order), terminal=reason,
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
