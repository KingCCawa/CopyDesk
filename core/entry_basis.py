"""Keep a lead wallet observation with each OPEN, independent of later balance changes."""
from decimal import Decimal
import json
from math import isfinite


def grouped_wallet(lots, fallback):
    """Quantity-weighted harmonic mean: Q / base = sum(q_i / base_i)."""
    parts = [(lot.left, getattr(lot, "entry_wallet", fallback)) for lot in lots if lot.left > 0]
    return _effective(parts, fallback)


def _effective(parts, fallback):
    if not parts or any(not isfinite(w) or w <= 0 for _, w in parts):
        return fallback
    if all(w == parts[0][1] for _, w in parts):
        return parts[0][1]
    amounts = [(Decimal(str(q)), Decimal(str(w))) for q, w in parts]
    return float(sum(q for q, _ in amounts) / sum(q / w for q, w in amounts))


class EntryBasis:
    KEY = "entry_wallets_v1"

    def __init__(self, store, owner):
        self.store, self.owner = store, owner
        raw = store.get(self.KEY, "") if store else ""
        data = json.loads(raw) if raw else {}
        self.values = data.get("values", {}) if data.get("owner") == owner else {}
        if not isinstance(self.values, dict) or any(
                type(n) not in (float, int) or not isfinite(n) or n <= 0 for n in self.values.values()):
            raise ValueError("Invalid entry wallet snapshot")

    def bind(self, replay, wallet, prior, ledger):
        if not isfinite(wallet) or wallet <= 0:
            return
        values = self.values.copy()
        # An exit reduces the copied book proportionally. Preserve the blended
        # ratio across reductions even though the price ledger consumes FIFO.
        for side, lots in replay.lots.items():
            initial = wallet
            if not self.values and ledger.get(side) and isfinite(prior):
                initial = max(wallet, prior)  # pre-upgrade ledger
            blended = initial
            for lot in lots:
                lot.entry_wallet = values.setdefault(lot.key, initial)
                ctx = replay.open_context[lot.key]
                before = max(0., ctx["qty"] - lot.qty)
                blended = (_effective([(before, blended), (lot.qty, lot.entry_wallet)], initial)
                           if before > 1e-12 else lot.entry_wallet)
                ctx["entry_wallet"] = blended
            if side in replay.totals:
                replay.totals[side]["entry_wallet"] = blended
        # Keep recently absent batches too. Public history can briefly omit a symbol.
        if len(values) > 4096:
            live = {lot.key for lot in replay.surviving}
            for key in tuple(values):
                if len(values) <= 4096:
                    break
                if key not in live:
                    del values[key]
        if values != self.values:
            if self.store:
                self.store.set(self.KEY, json.dumps({"owner": self.owner, "values": values}))
            self.values = values
