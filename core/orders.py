"""Write-ahead intents for entries and exits, including recovery by client order ID."""
from dataclasses import asdict
import uuid
from core.protection import Protection
import json
import time
from math import floor, isfinite


class EntryJournal:
    def __init__(self, store):
        self.store = store
        self.active = json.loads(store.get("entry_intents_v1", "{}")) if store else {}
        self.manual = json.loads(store.get("manual_exits_v1", "{}")) if store else {}
        self.deferred = json.loads(store.get("deferred_closes_v1", "{}")) if store else {}

        self.residuals = json.loads(store.get("residuals_v1", "{}")) if store else {}
        self.ownership = json.loads(store.get("ownership_v1", "{}")) if store else {}
        self.proof_errors = json.loads(store.get("proof_errors_v1", "{}")) if store else {}
        self.stops = json.loads(store.get("stops_v1", "{}")) if store else {}

    def update(self, name, symbol, row):
        records = getattr(self, name)
        if records.get(symbol) == row:
            return
        revised = records.copy()
        if row is None:
            revised.pop(symbol, None)
        else:
            revised[symbol] = row
        if self.store:
            key = "entry_intents_v1" if name == "active" else name + "_v1"
            self.store.set(key, json.dumps(revised, ensure_ascii=False))
        setattr(self, name, revised)

    @property
    def protected(self):
        return bool(self.stops or self.residuals)

    def defer(self, fill, ratio):
        # The public history may have rolled past this event when the entry settles.
        if fill.key in self.deferred:
            return
        self.deferred[fill.key] = dict(fill=asdict(fill), ratio=ratio)
        self._save_deferred()

    def discard_deferred(self, key):
        if self.deferred.pop(key, None) is not None:
            self._save_deferred()

    def _save_deferred(self):
        if self.store:
            self.store.set("deferred_closes_v1", json.dumps(self.deferred))

    def awaiting_close(self, symbol):
        return symbol in self.residuals or any(row["fill"]["symbol"] == symbol for row in self.deferred.values())

    def restrict_residual(self, symbol, row, retired):
        """Never let a later manual deposit increase this symbol's owned lot."""
        key = f"{symbol}|{row['side']}"
        manual = self.manual.copy()
        if retired > manual.get(key, 0.0):
            manual[key] = round(retired, 12)
        remaining = dict(self.residuals)
        remaining[symbol] = dict(row, auto=False)
        if manual == self.manual and remaining == self.residuals:
            return
        if self.store:
            self.store.set_many({"manual_exits_v1": json.dumps(manual),
                                 "residuals_v1": json.dumps(remaining)})
        self.manual, self.residuals = manual, remaining

    def save_manual(self):
        if self.store:
            self.store.set("manual_exits_v1", json.dumps(self.manual))

    def clear_manual(self):
        if self.store:
            self.store.set_many({"manual_exits_v1": "{}", "ownership_v1": "{}", "proof_errors_v1": "{}"})
        self.manual.clear()
        self.ownership.clear()
        self.proof_errors.clear()

    def set_manual(self, symbol, side, qty):
        key = f"{symbol}|{side}"
        if qty > 1e-12:
            self.manual[key] = round(qty, 12)
        else:
            self.manual.pop(key, None)
        self.save_manual()

    def begin_exit(self, symbol, side, qty, book, kind, source, ratio, retry=None, outside=0.0):
        intent = dict(kind=kind, side=side, cid="exit_" + uuid.uuid4().hex[:24],
                      qty=qty, book=book, source=source, wall=time.time(), retry=retry, outside=outside,
                      manual=self.manual.get(f"{symbol}|{side}", 0.0), ratio=ratio)
        intent["full_follow"] = (kind == "follow" and
                                 (ratio >= 1 or self.residuals.get(symbol, {}).get("full_follow", False)))
        self.active[symbol] = intent
        self.save()
        self.discard_deferred(source)
        return intent

    def save(self):
        if self.store:
            self.store.set("entry_intents_v1", json.dumps(self.active))

    def begin(self, symbol, side, cid, qty, book, price, historical, *, leverage=None):
        self.active[symbol] = dict(side=side, cid=cid, qty=qty, book=book,
                                   price=price, historical=historical, wall=time.time(), leverage=leverage)
        self.save()

    def finish(self, symbol):
        self.active.pop(symbol, None)
        self.save()


def terminal_qty(order, requested):
    if not order or order.get("status") not in {
        "FILLED", "CANCELED", "EXPIRED", "EXPIRED_IN_MATCH", "REJECTED"
    }:
        return None
    if isinstance(order.get("executedQty"), bool):
        return None
    try:
        qty = float(order["executedQty"])
    except (ValueError, TypeError, KeyError):
        return None
    if not isfinite(qty) or not 0 <= qty <= requested + 1e-10:
        return None
    if (order["status"] == "FILLED" and qty == 0
            or order["status"] == "REJECTED" and qty != 0):
        return None
    return qty


class OrderLifecycle(Protection):
    def managed_book(self, symbol, side):
        # A user reduction stays in the logical entry target to prevent buyback.
        # It no longer belongs to the software for the purpose of future exits.
        manual = self.journal.manual.get(f"{symbol}|{side}", 0.0)
        return max(0.0, self._filled_of(symbol, side) - manual)

    def _settle_exit(self, symbol, intent, order):
        """Apply an absolute balance so a crash between writes cannot double-debit."""
        if not isinstance(order, dict) or order.get("clientOrderId") != intent["cid"]:
            return None
        side = intent["side"]
        expected = "SELL" if side == "LONG" else "BUY"
        if (order.get("symbol", symbol) != symbol or order.get("side", expected) != expected
                or order.get("positionSide", "BOTH") not in ("BOTH", side)):
            return None
        qty = terminal_qty(order, intent["qty"])
        if qty is None:
            return None
        self.journal.discard_deferred(intent["source"])
        manual = intent["manual"]
        if intent["kind"] == "manual":
            self.journal.set_manual(symbol, side, min(intent["book"], manual + qty))
        elif qty > 0:
            retire = manual * intent["ratio"] if intent["kind"] == "follow" else 0.0
            self._set_filled(symbol, side, intent["book"] - qty - retire)
            if retire:
                self.journal.set_manual(symbol, side, manual - retire)
        if "low" in intent:
            self.cap_managed(symbol, side, max(0.0, intent["low"] - intent.get("outside", 0.0)))
        if intent["kind"] == "guard" and qty > 0:
            self._liq_blocked.add((symbol, side))
            self._save_liq_blocked()
        if qty < intent["qty"] - 1e-10:
            # Only an initially confirmed partial full exit may get one automatic
            # correction. A new client ID is persisted before the correction.
            auto = (not intent.get("retry") and not intent.get("uncertain_inventory")
                    and self.managed_book(symbol, side) + 1e-12 >= intent["qty"] - qty
                    and qty > 0 and intent["kind"] in ("guard", "follow")
                    and intent["ratio"] >= 1 and order["status"] in ("CANCELED", "EXPIRED", "EXPIRED_IN_MATCH"))
            self.journal.update("residuals", symbol, dict(
                cid=intent["cid"], side=side, kind=intent["kind"], auto=auto,
                qty=round(intent["qty"] - qty, 12), outside=intent.get("outside", 0.0),
                # The first positive fill retires the proportional manual offset once.
                full_follow=intent.get("full_follow", False),
                retire_ratio=intent["ratio"] if not qty and intent["kind"] == "follow" else 0.0,
                managed=intent["book"] > intent["manual"] + 1e-12))
            self.log.error("%s 平仓终态 %s，实际成交 %g / %g，请核对剩余仓位",
                           symbol, order["status"], qty, intent["qty"])
        elif intent.get("retry"):
            self.journal.update("residuals", symbol, None)
        stop = self.protective_stops.get(symbol)
        if (stop and stop.get("inactive") and stop["side"] == side and qty > 0
                and self.managed_book(symbol, side) <= 1e-12):
            self._save_stop(symbol, None)
        self.journal.finish(symbol)
        return qty

    def submit_exit(self, symbol, side, quantity, kind, source="", ratio=1.0, *, retry=None, account_qty=None):
        """After submission, an absent receipt is never permission to submit again."""
        if symbol in self.journal.active or quantity <= 0 or not isfinite(quantity):
            return None
        residual = self.journal.residuals.get(symbol)
        if residual and residual["cid"] != retry:
            return None
        broker = self.executor.binance
        # Precision rounding must never increase the exit beyond the owned lot.
        try:
            precision = broker.get_symbol_precision(symbol)[1]
            scale = 10 ** precision
            bounded = floor(quantity * scale + 1e-10) / scale
            formatted = broker.format_quantity(symbol, bounded)
            if (not isfinite(formatted) or formatted <= 0 or formatted > quantity + 1e-12
                    or (retry and formatted < quantity - 1e-12)):
                self.log.error("%s 平仓数量不符合交易步进，未发送委托", symbol)
                return None
            quantity = formatted
        except Exception as exc:
            self.log.error("%s 平仓精度无法确认 %s", symbol, type(exc).__name__)
            return None
        owned = self.managed_book(symbol, side)
        if owned > 0 and (not self.verify_inventory(symbol, side)
                          or abs(owned - self.managed_book(symbol, side)) > 1e-12
                          or quantity > owned + 1e-12):
            if residual and residual["auto"]:
                self.journal.update("residuals", symbol, dict(residual, auto=False))
            self.log.warning("%s 账户成交或托管量变化，未平仓，请重新核实", symbol)
            return None
        outside = max(0.0, account_qty - owned) if account_qty is not None and owned > 0 else 0.0
        if self.stop_outstanding(symbol):
            if side != self.protective_stops[symbol]["side"] or not self.remove_stop(symbol, for_exit=True)[0]:
                self.log.error("%s 止损撤销未确认或已经触发，停止重复平仓", symbol)
                return None
            acct = self._position_qty(symbol, side)
            if (not acct or acct - outside + 1e-12 < quantity or
                    not self.verify_inventory(symbol, side) or
                    abs(self.managed_book(symbol, side) - owned) > 1e-12 or owned + 1e-12 < quantity):
                self.log.error("%s 止损撤销后数量变化，未继续平仓，请核对", symbol)
                return None
        intent = self.journal.begin_exit(symbol, side, quantity,
                                         self._filled_of(symbol, side), kind, source, ratio, retry, outside)
        try:
            if hasattr(broker, "place_reduction"):
                receipt = broker.place_reduction(symbol, side, quantity, intent["cid"])
            else:
                # In-memory broker has synchronous execution and no exchange order id.
                ok = broker.close_position(symbol, quantity=quantity)
                receipt = (dict(clientOrderId=intent["cid"], status="FILLED", executedQty=quantity)
                           if ok is True else None)
            qty = self._settle_exit(symbol, intent, receipt)
            if qty is not None:
                return qty
        except Exception as exc:
            self.log.error("%s 平仓请求异常 %s", symbol, type(exc).__name__)
        self.log.error("%s 平仓回执未知，等待核实 %s，禁止重复平仓", symbol, intent["cid"])
        return None

    def recover_entries(self):
        broker = self.executor.binance
        for symbol, intent in list(self.journal.active.items()):
            if not hasattr(broker, "query_order"):
                continue
            try:
                result = broker.query_order(symbol, client_id=intent["cid"])
                if not result or result.get("clientOrderId") != intent["cid"]:
                    continue
                if intent.get("kind") in ("follow", "guard", "manual"):
                    executed = self._settle_exit(symbol, intent, result)
                    if executed is not None:
                        self.log.info("%s 已核实平仓 %s，成交量 %g", symbol, intent["cid"], executed)
                    continue
                side = intent["side"]
                pending = self.pending.get(symbol)
                if (result.get("symbol", symbol) != symbol
                        or result.get("side", self._entry_side(side)) != self._entry_side(side)
                        or result.get("positionSide", "BOTH") not in ("BOTH", side)
                        or (pending and str(result.get("orderId")) != str(pending.order_id))):
                    continue
                qty = terminal_qty(result, intent["qty"])
                confirmed = qty
                if qty:
                    prior = intent["book"] - self.journal.manual.get(f"{symbol}|{side}", 0.0)
                    self.remember_entry(symbol, side, result.get("orderId"), qty, prior)
                if qty is None:
                    if result.get("status") not in ("NEW", "PARTIALLY_FILLED"):
                        continue
                    from copy_engine import PendingOrder
                    p = PendingOrder(symbol, result["orderId"], self._entry_side(side),
                                     intent["qty"], intent["price"], intent.get("leverage") or self.rule.leverage,
                                     time.monotonic() - max(0, time.time()-intent["wall"]),
                                     "recovered", intent["historical"])
                    self.pending[symbol] = p
                    if self.store:
                        self.store.upsert_pending(p)
                    qty = intent["qty"]
                elif pending:
                    # The intent survived a crash after the pending order was saved.
                    # Set the absolute quantity and retire that reservation together.
                    if self.store:
                        self.store.settle_pending(symbol, side, intent["book"] + qty)
                    self.pending.pop(symbol, None)
                self._set_filled(symbol, side, intent["book"] + qty)
                self.journal.finish(symbol)
                self.review.recover(symbol, intent["cid"], result, confirmed)
            except Exception as exc:
                self.log.warning("%s 委托状态待核对 %s", symbol, type(exc).__name__)

    def settle_entry(self, p, *, cause=""):
        """Return unexecuted quantity. None means the order remains locked."""
        broker = self.executor.binance
        symbol = p.symbol
        side = self._sym_side(p.side)
        if symbol in self.journal.active:
            return None  # recovery by client ID owns this reservation
        try:
            receipt = True
            order = None
            average = None
            if hasattr(broker, "query_order"):
                order = broker.query_order(symbol, order_id=p.order_id)
                if (not order or str(order.get("orderId", p.order_id)) != str(p.order_id)
                        or order.get("symbol", symbol) != symbol or order.get("side", p.side) != p.side
                        or order.get("positionSide", "BOTH") not in ("BOTH", side)):
                    self.review.unverified(p)
                    return None
                executed = terminal_qty(order, p.qty)
                average = order.get("avgPrice")
                if executed is None:
                    if order.get("status") not in ("NEW", "PARTIALLY_FILLED"):
                        self.review.unverified(p)
                    return None
            elif str(p.order_id) in getattr(broker, "executions", {}):
                executed = broker.executions.pop(str(p.order_id))
            else:
                receipt = False
                current = next((abs(float(x["quantity"])) for x in broker.get_positions()
                                if x["symbol"] == symbol and x["side"] == side), 0.0)
                executed = min(p.qty, max(0, current - self._pos_seen.get(symbol, 0)))
        except Exception as exc:
            self.review.unverified(p)
            self.log.warning("%s 成交量未确认 %s", symbol, type(exc).__name__)
            return None
        if p.source_key and not p.source_key.endswith("rebuilt"):
            self.remember_entry(symbol, side, p.order_id, executed, self.managed_book(symbol, side) - p.qty)
        remaining = max(0, p.qty - executed)
        value = max(0, self._filled_of(symbol, side) - remaining)
        if self.store:
            self.store.settle_pending(symbol, side, value)
        self.pending.pop(symbol, None)
        self._set_filled(symbol, side, value)
        # Do not attribute a net position delta to a particular order.
        self.review.settle(p, executed if receipt else None, average, order=order, cause=cause)
        # A net change in position is insufficient evidence of an individual fill.
        # A cancellation with no fills already has its own action notification.
        if not receipt:
            outcome = "ENTRY_UNVERIFIED"
        elif executed >= p.qty:
            outcome = "ENTRY_FILLED"
        elif executed > 0:
            outcome = "ENTRY_PARTIAL"
        else:
            outcome = "ENTRY_UNFILLED"
        if not cause or outcome != "ENTRY_UNFILLED":
            self._observe_action({"type": outcome, "symbol": symbol, "side": side})
        return remaining
