"""Write-ahead intents and terminal execution checks for managed entries."""
import json
import time
from math import isfinite


class EntryJournal:
    def __init__(self, store):
        self.store = store
        self.active = json.loads(store.get("entry_intents_v1", "{}")) if store else {}

    def save(self):
        if self.store:
            self.store.set("entry_intents_v1", json.dumps(self.active))

    def begin(self, symbol, side, cid, qty, book, price, historical):
        self.active[symbol] = dict(side=side, cid=cid, qty=qty, book=book,
                                   price=price, historical=historical, wall=time.time())
        self.save()

    def finish(self, symbol):
        self.active.pop(symbol, None)
        self.save()


def terminal_qty(order, requested):
    if not order or order.get("status") not in {
        "FILLED", "CANCELED", "EXPIRED", "EXPIRED_IN_MATCH", "REJECTED"
    }:
        return None
    try:
        qty = float(order["executedQty"])
    except (ValueError, TypeError, KeyError):
        return None
    if not isfinite(qty) or not 0 <= qty <= requested + 1e-10:
        return None
    return qty


class OrderLifecycle:
    def recover_entries(self):
        broker = self.executor.binance
        for symbol, intent in list(self.journal.active.items()):
            if not hasattr(broker, "query_order"):
                continue
            try:
                result = broker.query_order(symbol, client_id=intent["cid"])
                if not result or result.get("clientOrderId") != intent["cid"]:
                    continue
                qty = terminal_qty(result, intent["qty"])
                side = intent["side"]
                if qty is None:
                    if result.get("status") not in ("NEW", "PARTIALLY_FILLED"):
                        continue
                    from copy_engine import PendingOrder
                    p = PendingOrder(symbol, result["orderId"], self._entry_side(side),
                                     intent["qty"], intent["price"], self.rule.leverage,
                                     time.monotonic() - max(0, time.time()-intent["wall"]),
                                     "recovered", intent["historical"])
                    self.pending[symbol] = p
                    if self.store:
                        self.store.upsert_pending(p)
                    qty = intent["qty"]
                self._set_filled(symbol, side, intent["book"] + qty)
                self.journal.finish(symbol)
            except Exception as exc:
                self.log.warning("%s 委托状态待核对 %s", symbol, type(exc).__name__)

    def settle_entry(self, p):
        """Return unexecuted quantity. None means the order remains locked."""
        broker = self.executor.binance
        symbol = p.symbol
        side = self._sym_side(p.side)
        try:
            if hasattr(broker, "query_order"):
                executed = terminal_qty(broker.query_order(symbol, order_id=p.order_id), p.qty)
                if executed is None:
                    return None
            elif str(p.order_id) in getattr(broker, "executions", {}):
                executed = broker.executions.pop(str(p.order_id))
            else:
                current = next((abs(float(x["quantity"])) for x in broker.get_positions()
                                if x["symbol"] == symbol and x["side"] == side), 0.0)
                executed = min(p.qty, max(0, current - self._pos_seen.get(symbol, 0)))
        except Exception as exc:
            self.log.warning("%s 成交量未确认 %s", symbol, type(exc).__name__)
            return None
        remaining = max(0, p.qty - executed)
        value = max(0, self._filled_of(symbol, side) - remaining)
        if self.store:
            self.store.settle_pending(symbol, side, value)
        self.pending.pop(symbol, None)
        self._set_filled(symbol, side, value)
        return remaining
