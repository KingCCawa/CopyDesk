"""Independent upper bound on managed inventory, reconstructed from account fills.

The strategy ledger contains reservations and manual offsets. This ledger only
credits actual fills of confirmed CopyDesk entry IDs. A reduction spends the
managed lot first. Unknown additions never restore it, even after a restart.
"""
from decimal import Decimal, InvalidOperation
from math import isfinite


class Unverified(ValueError):
    pass


def number(value):
    if type(value) is int and value >= 0:
        return value
    if isinstance(value, str) and value.isascii() and value.isdecimal():
        return int(value)
    raise Unverified("成交编号或时间无效")


def quantity(value):
    try:
        qty = Decimal(str(value))
    except InvalidOperation as exc:
        raise Unverified("成交数量无效") from exc
    if not qty.is_finite() or qty <= 0:
        raise Unverified("成交数量无效")
    return qty


def replay(symbol, side, state, rows, amount, updated=0):
    """Return a new checkpoint only after the entire overlapping page validates."""
    anchor = state.get("anchor")
    fills = {}
    if not isinstance(rows, list) or not rows:
        raise Unverified("未取得账户成交明细")
    for row in rows:
        if not isinstance(row, dict) or row.get("symbol") != symbol:
            raise Unverified("成交合约不匹配")
        tid, oid = number(row.get("id")), number(row.get("orderId"))
        direction, leg = row.get("side"), row.get("positionSide")
        if direction not in ("BUY", "SELL") or leg not in ("BOTH", "LONG", "SHORT"):
            raise Unverified("成交方向无法确认")
        event = [tid, oid, direction, leg, str(quantity(row.get("qty")).normalize()), number(row.get("time"))]
        if fills.setdefault(tid, event) != event:
            raise Unverified("同一成交编号内容冲突")
    if anchor and fills.get(anchor[0]) != anchor:
        raise Unverified("成交历史缺少上次核对的记录")

    credits = {int(k): quantity(v) for k, v in state.get("orders", {}).items()}
    if not anchor and not credits:
        raise Unverified("缺少已确认的入场单号")
    owned = Decimal(state.get("owned", "0"))
    last = state.get("last", 0)
    entry = "BUY" if side == "LONG" else "SELL"
    # Walk backwards from the same-side snapshot to recover the initial
    # signed position. In one-way mode a BUY may only have covered a short.
    def changes():
        for tid in sorted(fills):
            if not anchor or tid > anchor[0]:
                yield fills[tid]

    balance = Decimal(str(round(amount, 12)))
    for _, _, direction, leg, size, _ in changes():
        if leg in ("BOTH", side):
            balance -= Decimal(size) if direction == entry else -Decimal(size)
    if anchor and abs(balance - Decimal(state["balance"])) > Decimal("1e-12"):
        raise Unverified("成交净变化与持仓不符")
    for _, oid, direction, leg, amount_text, ts in changes():
        if leg not in ("BOTH", side):
            if oid in credits:
                raise Unverified("入场单持仓方向不匹配")
            continue
        if ts < last:
            raise Unverified("成交时间顺序异常")
        last = ts
        qty = Decimal(amount_text)
        balance += qty if direction == entry else -qty
        if oid in credits:
            if direction != entry or qty > credits[oid]:
                raise Unverified("入场成交与终态回执不符")
            credits[oid] -= qty
            owned += max(Decimal(0), min(qty, balance))
        elif direction != entry:
            owned = max(Decimal(0), owned - qty)
    if any(credits.values()):
        raise Unverified("入场成交尚未完整返回")
    if updated and updated != last:
        raise Unverified("账户成交与持仓更新时间不一致")
    if not isfinite(float(owned)):
        raise Unverified("累计数量无效")
    return dict(anchor=fills[max(fills)], owned=str(owned), last=last, orders={}, balance=str(balance))


class Ownership:
    def remember_entry(self, symbol, side, order_id, executed, prior):
        if not executed or not hasattr(self.executor.binance, "account_fills"):
            return
        key = f"{symbol}|{side}"
        # Start from zero on a new cycle. Old or imported lots have no implicit
        # authority. Repeated settlement before journal.finish is idempotent.
        state = self.journal.ownership.get(key, {}) if prior > 1e-12 else {}
        orders = state.get("orders", {}).copy()
        oid = str(number(order_id))
        orders[oid] = str(round(executed, 12))
        self.journal.update("ownership", key, dict(state, orders=orders))

    def verify_inventory(self, symbol, side, *, positions=None):
        """Fail closed before writing an order on a real or demo futures account."""
        broker = self.executor.binance
        key = f"{symbol}|{side}"
        if not hasattr(broker, "account_fills"):
            return True
        if symbol in self.pending or symbol in self.journal.active:
            return False
        managed = self.managed_book(symbol, side)
        if managed <= 1e-12:
            self.journal.update("proof_errors", key, None)
            return True
        state = self.journal.ownership.get(key, {})
        try:
            if positions is None:
                positions = broker.get_positions()
            amount = self._snapshot_qty(positions, symbol, side)
            if amount is None:
                raise Unverified("持仓方向或数量无法核实")
            if amount == 0:
                self.cap_managed(symbol, side, 0.0)
                self.journal.update("proof_errors", key, None)
                return True
            if not state:
                raise Unverified("旧仓缺少已确认的入场单号")
            updated = max((number(p.get("update_time", 0)) for p in positions
                           if p["symbol"] == symbol and p["side"] == side), default=0)
            anchor = state.get("anchor")
            rows = broker.account_fills(symbol, anchor[0] if anchor else None)
            checked = replay(symbol, side, state, rows, amount, updated)
            # The first signed balance is inferred from the final position.
            # Never combine a stale initial snapshot with newer trading history.
            if not anchor:
                after = broker.get_positions()
                latest = max((number(p.get("update_time", 0)) for p in after
                              if p["symbol"] == symbol and p["side"] == side), default=0)
                if self._snapshot_qty(after, symbol, side) != amount or latest != updated:
                    raise Unverified("首次核对期间持仓发生变化")
        except Exception as exc:
            reason = str(exc) if isinstance(exc, Unverified) else "账户成交查询失败或历史不完整"
            if self.journal.proof_errors.get(key) != reason:
                self.journal.update("proof_errors", key, reason)
                self.log.error("%s %s，暂停该方向委托，请在币安核实", symbol, reason)
            row = self.journal.residuals.get(symbol)
            if row and row["side"] == side and row["auto"]:
                self.journal.update("residuals", symbol, dict(row, auto=False))
            return False
        self.journal.update("ownership", key, checked)
        self.journal.update("proof_errors", key, None)
        # The separate proof never increases the strategy's permission to sell.
        limit = min(amount, float(checked["owned"]))
        if limit + 1e-12 < managed:
            self.cap_managed(symbol, side, limit)
            row = self.journal.residuals.get(symbol)
            if row and row["side"] == side and row["auto"]:
                self.journal.update("residuals", symbol, dict(row, auto=False))
            self.log.warning("%s %s 成交核对后托管上限 %g → %g，外部新增仓位不接管",
                             symbol, side, managed, limit)
        return True
