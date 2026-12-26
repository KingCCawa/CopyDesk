"""Read-only OKX reports. Public positions and account fills have no shared trader ID."""
from dataclasses import dataclass
from decimal import Decimal

from core.okx import lead_code, number
from network.okx import OkxError


def millis(value):
    raw = str(value)
    if raw.isascii() and raw.isdecimal() and len(raw) <= 14:
        return int(raw)
    return 0


@dataclass(frozen=True)
class Relationship:
    code: str
    name: str
    currency: str
    total: Decimal | None
    today: Decimal | None
    unrealized: Decimal | None
    margin: Decimal | None
    allocation: Decimal | None
    since: int


def relationships(client):
    result = {}
    for row in client.request("current-lead-traders"):
        raw = row.get("uniqueCode")
        try:
            code = lead_code(raw) if isinstance(raw, str) else None
        except ValueError:
            code = None
        if not code or code != raw or code in result or row.get("instType", "SWAP") != "SWAP":
            raise OkxError("跟单关系异常，请在 OKX 核实")
        result[code] = Relationship(
            code, str(row.get("nickName") or code), str(row.get("ccy") or ""),
            number(row.get("copyTotalPnl")), number(row.get("todayPnl")),
            number(row.get("upl")), number(row.get("margin")),
            number(row.get("copyTotalAmt")), millis(row.get("beginCopyTime")))
    return sorted(result.values(), key=lambda r: r.since, reverse=True)


def totals(rows):
    """Never add different currencies or treat unknown components as zero."""
    currencies = {row.currency for row in rows}
    if len(currencies) != 1 or "" in currencies:
        return "", (None,) * 4
    def complete(field):
        values = [getattr(row, field) for row in rows]
        return sum(values) if None not in values else None
    return currencies.pop(), tuple(complete(f) for f in ("total", "today", "unrealized", "margin"))


@dataclass(frozen=True)
class Fill:
    key: tuple
    time: int
    instrument: str
    side: str
    position: str
    size: Decimal | None
    price: Decimal | None
    pnl: Decimal | None
    fee: Decimal | None
    currency: str
    order: str


def fills(client):
    result = {}
    for row in client.request("fills", limit=100):
        inst = row.get("instId")
        bill, trade, order = (str(row.get(k) or "") for k in ("billId", "tradeId", "ordId"))
        if (row.get("instType") != "SWAP" or not isinstance(inst, str)
                or not inst.endswith("-SWAP") or not (bill or (trade and order))):
            raise OkxError("成交记录异常，请在 OKX 核实")
        key = (bill,) if bill else (inst, trade, order)
        fill = Fill(key, millis(row.get("fillTime")), inst,
                    {"buy": "买入", "sell": "卖出"}.get(row.get("side"), "—"),
                    {"long": "多", "short": "空", "net": "净持仓"}.get(row.get("posSide"), "—"),
                    number(row.get("fillSz")), number(row.get("fillPx")),
                    number(row.get("fillPnl")), number(row.get("fee")),
                    str(row.get("feeCcy") or ""), order)
        if result.setdefault(key, fill) != fill:
            raise OkxError("成交记录异常，请在 OKX 核实")
    return sorted(result.values(), key=lambda r: r.time, reverse=True)


@dataclass(frozen=True)
class Event:
    key: tuple
    time: int
    instrument: str
    side: str
    price: Decimal | None
    leverage: Decimal | None
    pnl: Decimal | None = None
    currency: str = ""


def activity(current, history):
    """A missing position is not proof of a close. Only report explicit records."""
    events = {}
    for row in history:
        key = ("closed", row.ref)
        events[key] = Event(key, millis(row.timestamp), row.instrument, row.side,
                            row.price, row.leverage, row.pnl, row.currency)
    for row in [*current, *history]:
        key = ("open", row.ref)
        if key not in events and (millis(row.open_time) or ("closed", row.ref) not in events):
            events[key] = Event(key, millis(row.open_time), row.instrument, row.side,
                                row.opened, row.leverage)
    return sorted(events.values(), key=lambda e: e.time, reverse=True)
