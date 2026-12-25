"""Per-symbol protective orders and bounded repairs, called under the account lock."""
from math import isfinite
import uuid


class Protection:
    @property
    def protective_stops(self):
        return self.journal.stops

    def _save_stop(self, symbol, row):
        self.journal.update("stops", symbol, row)

    def _position_qty(self, symbol, side):
        """None means ambiguous/unknown, zero means confirmed flat."""
        try:
            rows = [p for p in self.executor.binance.get_positions() if p["symbol"] == symbol]
            if not rows:
                return 0.0
            if len(rows) != 1 or rows[0]["side"] != side:
                return None
            qty = abs(float(rows[0]["quantity"]))
            return qty if isfinite(qty) else None
        except Exception:
            return None

    def arm_stop(self, symbol, side, quantity, stop_price):
        broker = self.executor.binance
        if not hasattr(broker, "place_protective_stop"):
            return False, "当前执行环境不支持交易所止损"
        if (self.risk_locked or not self.orders_ready or symbol in self.protective_stops
                or symbol in self.journal.active or self.journal.awaiting_close(symbol)
                or symbol in self.pending or symbol in self._cancel_retry):
            return False, f"{symbol} 已有止损、风控锁或未结算委托，请先核对"
        if side not in ("LONG", "SHORT") or not all(
                isfinite(v) and v > 0 for v in (quantity, stop_price)):
            return False, "止损方向、数量或触发价无效"
        try:
            mark = broker.get_mark_price(symbol)
        except Exception:
            return False, "无法核对当前标记价，未提交止损"
        if (not isfinite(mark) or mark <= 0 or
                (stop_price >= mark if side == "LONG" else stop_price <= mark)):
            return False, "触发价不在标记价的止损方向，未提交"
        acct = self._position_qty(symbol, side)
        owned = self.managed_book(symbol, side)
        if not acct or abs(min(acct, owned) - quantity) > 1e-12:
            return False, "已成交托管数量发生变化，请刷新后重试"
        row = dict(side=side, qty=quantity, price=stop_price, cid="stop_" + uuid.uuid4().hex[:24],
                   book=self._filled_of(symbol, side), status="待核实")
        # Persist before POST. Never issue a second stop just because the first timed out.
        self._save_stop(symbol, row)
        try:
            result = broker.place_protective_stop(symbol, side, quantity, stop_price, row["cid"])
        except ValueError as exc:  # broker only raises this before submitting
            self._save_stop(symbol, None)
            return False, str(exc)
        except Exception:
            result = None
        if isinstance(result, dict) and str(result.get("code", "")).startswith("-"):
            self._save_stop(symbol, None)
            return False, f"止损被交易所拒绝（{result['code']}），当前没有该止损保护"
        return self._apply_stop(symbol, row, result)

    def _apply_stop(self, symbol, row, result, *, cancelling=False):
        from core.orders import terminal_qty
        side = row["side"]
        direction = "SELL" if side == "LONG" else "BUY"
        def unknown():
            self._save_stop(symbol, dict(row, status="待核实"))
            return False, f"{symbol} 止损状态未确认，暂停该品种操作。请核对 {row['cid']}"
        try:
            if (not result or result["clientAlgoId"] != row["cid"] or result["symbol"] != symbol
                    or result["side"] != direction or result["positionSide"] not in (side, "BOTH")
                    or float(result["quantity"]) != row["qty"] or float(result["triggerPrice"]) != row["price"]):
                return unknown()
            status = result["algoStatus"]
            child = str(result.get("actualOrderId") or "")
        except (ValueError, KeyError, TypeError):
            return unknown()
        if child and child != "0":
            try:
                order = self.executor.binance.query_order(symbol, order_id=child)
                if (not order or str(order["orderId"]) != child or order["symbol"] != symbol
                        or order["side"] != direction or order["positionSide"] != result["positionSide"]):
                    return unknown()
                qty = terminal_qty(order, row["qty"])
            except Exception:
                return unknown()
            if qty is None:
                return unknown()
            # An exchange-triggered stop must never be bought back on the next poll.
            # Use absolute balances so recovery after an interrupted write is idempotent.
            self.risk_locked = True
            if self.store:
                self.store.set("risk_locked", "1")
            self.set_follow_enabled(False)
            self._liq_blocked.add((symbol, side))
            self._save_liq_blocked()
            self._set_filled(symbol, side, row["book"] - qty)
            if qty < row["qty"] - 1e-10:
                self.journal.update("residuals", symbol, dict(
                    cid=row["cid"], side=side, qty=round(row["qty"] - qty, 12),
                    kind="guard", auto=False, managed=True))
            self._save_stop(symbol, None)
            msg = f"{symbol} 交易所止损已触发，成交 {qty:g}/{row['qty']:g} 张，已锁定，请核对仓位"
            self.log.warning(msg)
            return False, msg
        if result.get("triggerTime") not in (0, "0", None, ""):
            return unknown()
        if status == "NEW":
            if cancelling:
                return False, f"{symbol} 止损仍在交易所挂单，撤销未确认"
            self._save_stop(symbol, dict(row, status="已挂单"))
            return True, f"{symbol} 交易所止损已挂单，标记价触发价 {row['price']:g}"
        if status in ("CANCELED", "EXPIRED", "REJECTED"):
            self._save_stop(symbol, None)
            msg = f"{symbol} 交易所止损已结束（{status}），剩余仓位需重新设置保护"
            self.log.warning(msg)
            return cancelling, msg
        return unknown()

    def inspect_stop(self, symbol, *, cancelling=False):
        row = self.protective_stops.get(symbol)
        if not row:
            return False, "没有登记的交易所止损"
        try:
            result = self.executor.binance.query_protective_stop(symbol, row["cid"])
        except Exception:
            result = None
        return self._apply_stop(symbol, row, result, cancelling=cancelling)

    def sync_stops(self):
        for symbol in list(self.protective_stops):
            old = self.protective_stops[symbol]["status"]
            ok, message = self.inspect_stop(symbol)
            if not ok and old != "待核实":
                self.log.warning(message)

    def remove_stop(self, symbol):
        row = self.protective_stops.get(symbol)
        if not row:
            return False, "没有登记的交易所止损"
        # Only an untriggered terminal receipt authorizes a competing exit.
        ok, msg = self.inspect_stop(symbol)
        if ok:
            self._save_stop(symbol, dict(row, status="撤销待核实"))
            try:
                self.executor.binance.cancel_protective_stop(symbol, row["cid"])
            except Exception:
                pass
            # DELETE acceptance is not a terminal receipt. A trigger may have won the race.
            return self.inspect_stop(symbol, cancelling=True)
        # A missing row can also mean a trigger. Never infer cancellation from absence.
        return False, msg

    def resolve_residual(self, symbol, cid, *, keep=False, automatic=False):
        row = self.journal.residuals.get(symbol)
        if (not row or row["cid"] != cid or symbol in self.journal.active or symbol in self.pending
                or symbol in self.protective_stops or symbol in self._cancel_retry):
            return False, "委托状态已改变，请先重新核实"
        side = row["side"]
        acct = self._position_qty(symbol, side)
        # A later deposit or manual entry must not revive a stale automatic sale.
        if automatic and (acct is None or acct + 1e-12 < row["qty"]
                          or abs(self.managed_book(symbol, side) - row["qty"]) > 1e-10):
            self.journal.update("residuals", symbol, dict(row, auto=False))
            return False, "仓位无法匹配，已转为手动处理"
        if acct is None:
            return False, "持仓方向不符或数量未确认，未补平"
        owned = self.managed_book(symbol, side)
        if keep:
            if acct == 0 and row["managed"]:
                self.journal.set_manual(symbol, side, self._filled_of(symbol, side))
            self.journal.update("residuals", symbol, None)
            return True, f"{symbol} 已结束余量处理，未发单，当前同向持仓 {acct:g} 张"
        if automatic and (not row["auto"] or not row["managed"] or
                          (row["kind"] != "guard" and (self.risk_locked or not self.entry_permitted()))):
            return False, "本次余量需要手动确认"
        target = row["qty"]
        if acct + 1e-12 < target or (row["managed"] and owned + 1e-12 < target):
            return False, "持仓少于原委托剩余量，请人工核对"
        qty = self.submit_exit(symbol, side, target, row["kind"], ratio=0.0, retry=cid)
        if not qty:
            return False, f"{symbol} 补平未确认，请核对原单和新回执"
        action = {"manual": "MANUAL_CLOSE", "guard": "LIQ_GUARD", "follow": "CLOSE_FOLLOW"}
        self._record(dict(type=action[row["kind"]], symbol=symbol, side=side,
                          qty=qty, close_qty=qty, our_position=row["managed"],
                          close_ratio=qty / target, residual=True, cancel_only=False))
        if symbol in self.journal.residuals:
            return False, f"{symbol} 补平只成交 {qty:g}/{target:g} 张，剩余需手动处理"
        return True, f"{symbol} 补平成交 {qty:g}/{target:g} 张"

    def repair_exits(self, follow):
        for symbol, row in list(self.journal.residuals.items()):
            if not row["auto"] or symbol in self.journal.active or (row["kind"] == "follow" and not follow):
                continue
            ok, msg = self.resolve_residual(symbol, row["cid"], automatic=True)
            (self.log.info if ok else self.log.warning)("%s %s", symbol, msg)
