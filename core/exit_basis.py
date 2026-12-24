"""Remember observed quantities solely to size reductions across partial responses."""
import json
from math import isfinite


def _order(key):
    symbol, side, action, stamp = key.split("|", 3)
    return stamp, action != "OPEN", symbol, side


class ExitBasis:
    """A bounded quantity-only history. Never emits signals or supplies entry lots."""

    def __init__(self, store, portfolio, capacity=2048):
        self.store = store
        self.portfolio = portfolio
        self.capacity = capacity
        data = json.loads(store.get("exit_basis_v1", "{}")) if store else {}
        if data.get("portfolio") != portfolio:
            data = {}
        self.tail = data.get("tail", {})
        self.carry = data.get("carry", {})
        self.cutoff = tuple(data.get("cutoff", ()))
        self.before = {}
        self._replay()

    def _replay(self):
        held = self.carry.copy()
        self.before.clear()
        trim = len(self.tail) - self.capacity
        for i, key in enumerate(sorted(self.tail, key=_order)):
            qty = self.tail[key]
            stamp, closing, symbol, side = _order(key)
            leg = f"{symbol}|{side}"
            if closing:
                self.before[key] = held.get(leg, 0.0)
                left = self.before[key] - qty
                if left > 1e-9:
                    held[leg] = left
                else:
                    held.pop(leg, None)
            else:
                held[leg] = held.get(leg, 0.0) + qty
            if i < trim:
                self.tail.pop(key)
                self.before.pop(key, None)
                if i == trim - 1:
                    self.carry = held.copy()
                    self.cutoff = (stamp, closing, symbol, side)

    def observe(self, fills):
        changed = False
        for f in fills:
            qty = float(f.qty)
            # A later partial page may contain fewer fills for the same second.
            if (not isfinite(qty) or qty <= self.tail.get(f.key, 0.0)
                    or (self.cutoff and _order(f.key) <= self.cutoff)):
                continue
            self.tail[f.key] = qty
            changed = True
        if changed:
            self._replay()
            if self.store:
                self.store.set("exit_basis_v1", json.dumps(dict(
                    portfolio=self.portfolio, tail=self.tail, carry=self.carry,
                    cutoff=self.cutoff), separators=(",", ":")))
