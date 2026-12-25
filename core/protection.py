"""Per-symbol protective orders and bounded repairs, called under the account lock."""
from math import isfinite
import uuid
import time

from core.ownership import Ownership


class Protection(Ownership):
    @property
    def protective_stops(self):
        return self.journal.stops

    def _save_stop(self, symbol, row):
        self.journal.update("stops", symbol, row)

    @staticmethod
    def _snapshot_qty(positions, symbol, side):
        """Only a complete, unambiguous position snapshot can reduce ownership."""
        if not isinstance(positions, (list, tuple)):
            return None
        try:
            rows = [p for p in positions if p["symbol"] == symbol]
            if not rows:
                return 0.0
            if len(rows) != 1 or rows[0]["side"] not in ("LONG", "SHORT"):
                return None
            qty = abs(float(rows[0]["quantity"]))
            if not isfinite(qty):
                return None
            return qty if rows[0]["side"] == side else 0.0
        except (TypeError, ValueError, KeyError):
            return None

    def _position_qty(self, symbol, side):
        try:
            positions = self.executor.binance.get_positions()
        except Exception:
            return None
        return self._snapshot_qty(positions, symbol, side)

    def _check_residual(self, symbol, row, acct):
        owned = self.managed_book(symbol, row["side"])
        if acct is not None and row["managed"]:
            acct = max(0.0, acct - row.get("outside", 0.0))
        if (acct is None or acct + 1e-12 < row["qty"] or
                (row["managed"] and acct + 1e-12 < owned) or
                (row["auto"] and abs(owned - row["qty"]) > 1e-10)):
            retired = 0.0
            if row["managed"] and acct is not None:
                retired = self._filled_of(symbol, row["side"]) - acct
            self.journal.restrict_residual(symbol, row, retired)
            return False
        return True

    def cap_managed(self, symbol, side, available):
        """Keep the logical entry target but retire any confirmed missing inventory."""
        if available is not None and available + 1e-12 < self.managed_book(symbol, side):
            self.journal.set_manual(symbol, side, self._filled_of(symbol, side) - available)

    def read_inventory(self):
        try:
            positions = self.executor.binance.get_positions()
            if not isinstance(positions, (list, tuple)):
                raise ValueError("持仓快照格式不正确")
        except Exception:
            self.observe_inventory(None)
            raise
        self.observe_inventory(positions)
        return positions

    def observe_inventory(self, positions):
        # A pending exit cannot be debited yet. Persist the lowest inventory seen
        # so its late receipt cannot reclaim a subsequent personal position.
        for symbol, intent in list(self.journal.active.items()):
            if intent.get("kind") not in ("manual", "follow", "guard"):
                continue
            acct = self._snapshot_qty(positions, symbol, intent["side"])
            updated = dict(intent)
            if acct is None:
                updated["uncertain_inventory"] = True
            elif acct < intent.get("low", float("inf")):
                updated["low"] = acct
            if updated != intent:
                self.journal.update("active", symbol, updated)
        for symbol, side in list(self.filled):
            if (symbol in self.journal.active or symbol in self.pending or
                    symbol in self.journal.residuals or self.stop_outstanding(symbol)):
                continue
            self.cap_managed(symbol, side, self._snapshot_qty(positions, symbol, side))
        for symbol, row in list(self.journal.residuals.items()):
            if symbol in self.journal.active or symbol in self.pending:
                continue
            acct = self._snapshot_qty(positions, symbol, row["side"])
            self._check_residual(symbol, row, acct)

    def guard_exit(self, symbol, side, positions):
        """A terminal voluntary reduction can be superseded by a full risk exit."""
        if symbol in self.pending or symbol in self.journal.active or symbol in self._cancel_retry:
            return None
        row = self.journal.residuals.get(symbol)
        if row and (not row["managed"] or row["side"] != side or row["kind"] == "guard"):
            return None
        acct = self._snapshot_qty(positions, symbol, side)
        if not acct:
            return None
        if not self.verify_inventory(symbol, side, positions=positions):
            return None
        target = min(acct, self.managed_book(symbol, side))
        if target <= 0:
            return None
        # Keep the previous row until the new intent has a terminal receipt.
        # Recovery clears it on success or replaces it with a guard-only residual.
        return self.submit_exit(symbol, side, target, "guard", account_qty=acct,
                                retry=row["cid"] if row else None)

    def stop_outstanding(self, symbol):
        row = self.protective_stops.get(symbol)
        return bool(row and not row.get("inactive"))

    def _stop_lost(self, symbol, row, reason):
        # Retain the symbol's entry block. A confirmed dead order cannot compete
        # with a reduction, and may be replaced without first enabling entries.
        self._save_stop(symbol, dict(row, inactive=True, status=f"保护失效（{reason}）"))
        message = f"{symbol} 止损保护失效，暂停加仓。请重新设置止损或人工确认。"
        self.log.error(message)
        return False, message

    def review_stop(self, symbol, cid, *, acknowledge=False):
        """An operator may resolve an orphan, never an active or triggered order."""
        row = self.protective_stops.get(symbol)
        if (not row or row["cid"] != cid or symbol in self.journal.active
                or symbol in self.pending or symbol in self._cancel_retry):
            return False, "委托状态已变化，请重新核对"
        if acknowledge:
            if not row.get("inactive"):
                return False, "止损仍未核清，不能解除限制"
        else:
            if row.get("observed") or row["status"] != "待核实":
                return False, "已有交易所回执，请通过查询核实"
            if time.time() - row.get("created", 0) < 60:
                return False, "提交后至少等待 60 秒再核对，期间请勿重复下单"
            try:
                absent = self.executor.binance.confirm_stop_absent(symbol, cid)
            except Exception:
                absent = False
            if absent is not True:
                return False, "未确认止损不存在，请检查交易所订单、历史和网络"
        acct = self._position_qty(symbol, row["side"])
        if acct is None:
            return False, "无法确认当前持仓，保留限制"
        if acct < self.managed_book(symbol, row["side"]):
            self.journal.set_manual(symbol, row["side"], self._filled_of(symbol, row["side"]) - acct)
        if acknowledge:
            self._save_stop(symbol, None)
            return True, f"{symbol} 已确认无止损，解除该止损的加仓限制"
        self._stop_lost(symbol, row, "未找到委托")
        return True, f"{symbol} 已核实无挂单，可重新设置止损或减仓，加仓仍暂停"

    def arm_stop(self, symbol, side, quantity, stop_price):
        broker = self.executor.binance
        if not hasattr(broker, "place_protective_stop"):
            return False, "当前执行环境不支持交易所止损"
        if (self.risk_locked or not self.orders_ready or self.stop_outstanding(symbol)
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
        if not self.verify_inventory(symbol, side):
            return False, "账户成交未核实，未提交止损，请检查风控中心"
        acct = self._position_qty(symbol, side)
        owned = self.managed_book(symbol, side)
        if not acct or abs(min(acct, owned) - quantity) > 1e-12:
            return False, "已成交托管数量发生变化，请刷新后重试"
        cid = "stop_" + uuid.uuid4().hex[:24]
        args = (symbol, side, quantity, stop_price, cid)
        try:
            prepare = getattr(broker, "prepare_protective_stop", None)
            send = prepare(*args) if prepare else lambda: broker.place_protective_stop(*args)
        except ValueError as exc:
            return False, str(exc)
        row = dict(side=side, qty=quantity, price=stop_price, cid=cid, created=time.time(),
                   book=self._filled_of(symbol, side), status="待核实", outside=max(0.0, acct - owned))
        self._save_stop(symbol, row)
        try:
            result = send()
        except Exception:
            result = None
        if isinstance(result, dict) and str(result.get("code", "")).startswith("-"):
            return self._stop_lost(symbol, row, result["code"])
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
        row = dict(row, observed=True)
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
                    kind="guard", auto=False, managed=True, outside=row.get("outside", 0.0)))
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
            if not cancelling or status != "CANCELED":
                _, msg = self._stop_lost(symbol, row, status)
                return cancelling and row.get("for_exit", False), msg
            if row.get("for_exit"):
                self._save_stop(symbol, dict(row, inactive=True, status="减仓已撤止损，余仓待保护"))
            else:
                self._save_stop(symbol, None)
            msg = f"{symbol} 交易所止损已结束（{status}），剩余仓位需重新设置保护"
            self.log.warning(msg)
            return cancelling, msg
        return unknown()

    def inspect_stop(self, symbol, *, cancelling=False):
        row = self.protective_stops.get(symbol)
        if not row:
            return False, "没有登记的交易所止损"
        if row.get("inactive"):
            return False, f"{symbol} {row['status']}，请重新设置止损或人工确认"
        try:
            result = self.executor.binance.query_protective_stop(symbol, row["cid"])
        except Exception:
            result = None
        return self._apply_stop(symbol, row, result, cancelling=cancelling)

    def audit_ownership(self, symbol, side, positions=None):
        """Reconcile one leg. A stale stop must not cover a new personal position."""
        if not self.verify_inventory(symbol, side, positions=positions):
            return False, "账户成交未核清，请在风控中心查看原因，并到币安核实仓位与止损"
        stop = self.protective_stops.get(symbol)
        owned = self.managed_book(symbol, side)
        if (stop and not stop.get("inactive") and stop["side"] == side
                and owned + 1e-12 < stop["qty"]):
            ok, msg = self.remove_stop(symbol, for_exit=True)
            if not ok:
                return False, msg
            return False, f"{symbol} 托管量不足，已撤销原止损。请检查余仓并重新设置保护"
        return True, f"{symbol} {side} 成交核对完成，当前托管 {owned:g} 张"

    def sync_stops(self):
        for symbol in list(self.protective_stops):
            if not self.stop_outstanding(symbol):
                continue
            old = self.protective_stops[symbol]["status"]
            ok, message = self.inspect_stop(symbol)
            if not ok and old != "待核实":
                self.log.warning(message)

    def remove_stop(self, symbol, *, for_exit=False):
        row = self.protective_stops.get(symbol)
        if not row:
            return False, "没有登记的交易所止损"
        # Only an untriggered terminal receipt authorizes a competing exit.
        ok, msg = self.inspect_stop(symbol)
        if ok:
            self._save_stop(symbol, dict(self.protective_stops[symbol], status="撤销待核实", for_exit=for_exit))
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
                or self.stop_outstanding(symbol) or symbol in self._cancel_retry):
            return False, "委托状态已改变，请先重新核实"
        side = row["side"]
        acct = self._position_qty(symbol, side)
        matches = self._check_residual(symbol, row, acct)
        if automatic and not matches:
            return False, "仓位无法匹配，已转为手动处理"
        if acct is None:
            return False, "持仓方向不符或数量未确认，未补平"
        owned = self.managed_book(symbol, side)
        if keep:
            if row.get("full_follow") and owned <= 1e-12:
                self._set_filled(symbol, side, 0)
                self.journal.set_manual(symbol, side, 0)
            self.journal.update("residuals", symbol, None)
            return True, f"{symbol} 已结束余量处理，未发单，当前同向持仓 {acct:g} 张"
        if automatic and (not row["auto"] or not row["managed"] or
                          (row["kind"] != "guard" and (self.risk_locked or not self.entry_permitted()))):
            return False, "本次余量需要手动确认"
        target = row["qty"]
        if acct + 1e-12 < target or (row["managed"] and owned + 1e-12 < target):
            return False, "持仓少于原委托剩余量，请人工核对"
        qty = self.submit_exit(symbol, side, target, row["kind"],
                               ratio=row.get("retire_ratio", 0.0), retry=cid, account_qty=acct)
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
