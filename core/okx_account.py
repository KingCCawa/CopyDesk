"""Read-only account snapshots. A SWAP position or order has no reliable lead identity."""
from dataclasses import dataclass
from decimal import Decimal

from core.okx import number
from core.okx_activity import millis
from network.okx import OkxError


@dataclass(frozen=True)
class Holding:
    key: str
    instrument: str
    side: str
    mode: str
    size: Decimal
    entry: Decimal | None
    mark: Decimal | None
    leverage: Decimal | None
    notional: Decimal | None
    pnl: Decimal | None
    currency: str
    liquidation: Decimal | None
    updated: int


@dataclass(frozen=True)
class Pending:
    key: str
    instrument: str
    side: str
    position: str
    state: str
    kind: str
    price: Decimal | None
    size: Decimal
    filled: Decimal
    reduce_only: str
    created: int
    updated: int

    @property
    def remaining(self):
        return self.size - self.filled

    def age_seconds(self, snapshot_ms):
        if not 0 < self.created <= snapshot_ms:
            return None
        return (snapshot_ms - self.created) // 1000

    @property
    def progress(self):
        return self.filled * 100 / self.size


def _swap(row, field):
    inst, key = row.get("instId"), row.get(field)
    if (row.get("instType") != "SWAP" or not isinstance(inst, str)
            or not inst.endswith("-SWAP") or not isinstance(key, str) or not key.strip()):
        raise OkxError("账户记录异常，请在 OKX 核实")
    return inst, key


def _price(row, key):
    value = number(row.get(key))
    return value if value and value > 0 else None


def holdings(client):
    result = {}
    for row in client.request("positions"):
        inst, key = _swap(row, "posId")
        quantity = number(row.get("pos"))
        side = row.get("posSide")
        if quantity is None or side not in ("long", "short", "net"):
            raise OkxError("账户记录异常，请在 OKX 核实")
        if not quantity:  # Funded isolated positions can have zero contracts.
            continue
        if side == "net":
            side = "long" if quantity > 0 else "short"
        value = number(row.get("notionalUsd"))
        item = Holding(key, inst, "多" if side == "long" else "空",
                       {"isolated": "逐仓", "cross": "全仓"}.get(row.get("mgnMode"), "—"),
                       abs(quantity), _price(row, "avgPx"), _price(row, "markPx"),
                       _price(row, "lever"), abs(value) if value is not None else None,
                       number(row.get("upl")), str(row.get("ccy") or ""),
                       _price(row, "liqPx"), millis(row.get("uTime")))
        if result.setdefault(key, item) != item:
            raise OkxError("账户记录异常，请在 OKX 核实")
    return sorted(result.values(), key=lambda item: item.updated, reverse=True)


def exposure(rows):
    """Gross USD notional and unconverted P&L. Unknown values stay unknown."""
    gross = pnl = None
    if rows and all(r.notional is not None for r in rows):
        gross = sum(r.notional for r in rows)
    currencies = {r.currency for r in rows}
    currency = currencies.pop() if len(currencies) == 1 else ""
    if currency and all(r.pnl is not None for r in rows):
        pnl = sum(r.pnl for r in rows)
    return gross, pnl, currency


def compare(leader, account):
    """Compare observed sides only. Missing quantities are never treated as zero."""
    public, own = {}, {}
    hidden = 0
    for item in leader:
        if not item.instrument or item.side not in ("多", "空"):
            hidden += 1
            continue
        key = item.instrument, item.side
        previous = public.get(key, Decimal(0))
        public[key] = (previous + item.contracts
                       if previous is not None and item.contracts is not None else None)
    for item in account:
        key = item.instrument, item.side
        own[key] = own.get(key, Decimal(0)) + item.size
    rows = []
    for key in sorted(public.keys() | own.keys()):
        status = "双方可见" if key in public and key in own else "仅公开可见" if key in public else "仅账户可见"
        rows.append((*key, public.get(key), own.get(key), status))
    return rows, hidden


def pending(client):
    result = {}
    for row in client.request("orders-pending", limit=100):
        inst, key = _swap(row, "ordId")
        size, filled = number(row.get("sz")), number(row.get("accFillSz"))
        side, state = row.get("side"), row.get("state")
        if (size is None or filled is None or not 0 <= filled <= size or size <= 0
                or state not in ("live", "partially_filled") or side not in ("buy", "sell")):
            raise OkxError("账户记录异常，请在 OKX 核实")
        kind = row.get("ordType") or "—"
        item = Pending(key, inst, "买入" if side == "buy" else "卖出",
                       {"long": "多", "short": "空", "net": "净持仓"}.get(row.get("posSide"), "—"),
                       "部分成交" if state == "partially_filled" else "等待成交",
                       {"limit": "限价", "market": "市价", "post_only": "只挂单"}.get(kind, kind),
                       _price(row, "px"), size, filled,
                       {"true": "是", "false": "否"}.get(str(row.get("reduceOnly")).lower(), "—"),
                       millis(row.get("cTime")), millis(row.get("uTime")))
        if result.setdefault(key, item) != item:
            raise OkxError("账户记录异常，请在 OKX 核实")
    return sorted(result.values(), key=lambda item: item.updated, reverse=True)
