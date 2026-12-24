"""Deterministic, offline replay with gaps, repeated pages and SQLite restarts."""
from datetime import datetime
import json
from pathlib import Path
import tempfile
import time
from unittest.mock import patch

from copy_engine import _fill, _make
from simulation.broker import MemoryBroker
from state_store import StateStore


def exercise(path, side, polls=5000):
    wall, mono = time.time(), time.monotonic()
    def event(age, action, qty):
        stamp = datetime.fromtimestamp(wall - age).strftime("%Y-%m-%d %H:%M:%S")
        return _fill(action, stamp, qty=qty, side=side)

    entry = event(20, "OPEN", 1.5)
    first, second = event(10, "CLOSE", .375), event(5, "CLOSE", .375)
    pages = ([entry, first, second, first], [entry], [entry, second], [],
             [second, entry, first], [entry, first], [second], [entry, first, second])
    broker = MemoryBroker()
    trades = []
    restarts = 0

    def connect(db):
        engine, _ = _make(False, store=db, broker=broker, portfolio_id="9990001112223334447")
        engine.rule.signal_max_age_s = 240
        engine.rule.rebalance = True
        return engine

    def collect():
        trades.extend(c[0] for c in broker.calls if c[0] in {"LIMIT", "MARKET", "CLOSE"})
        broker.calls.clear()

    store = StateStore(path)
    try:
        engine = connect(store)
        engine.process([entry])
        # Drop the opening event and then the first exit in consecutive responses.
        engine.process([first])
        engine.process([entry, second])
        with (patch("copy_engine.time.time", new=lambda: wall),
              patch("copy_engine.time.monotonic", new=lambda: mono)):
            for i in range(polls):
                if i and i % 200 == 0:
                    collect()
                    store.set("sim_broker_json", json.dumps(broker.snapshot()))
                    store.close()
                    store = StateStore(path)
                    broker = MemoryBroker()
                    broker.restore(json.loads(store.get("sim_broker_json")))
                    engine = connect(store)
                    restarts += 1
                engine.process(pages[i % len(pages)])
                expected = .026 if side == "LONG" else -.026
                actual = broker.positions.get(entry.symbol, 0)
                book = engine.managed_book(entry.symbol, side)
                if (abs(actual - expected) > 1e-10 or abs(book - abs(expected)) > 1e-10
                        or engine.journal.active or engine.journal.deferred or engine.pending):
                    raise AssertionError((side, i, actual, book, engine.pending))
                wall += 5
                mono += 5
        collect()
        if trades != ["LIMIT", "CLOSE", "CLOSE"]:
            raise AssertionError((side, trades[:10], len(trades)))
        return restarts
    finally:
        store.close()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        total = sum(exercise(Path(folder) / f"{side}.db", side) for side in ("LONG", "SHORT"))
    print(f"replay selftest: 10000 polls, {total} restarts, LONG + SHORT PASS")
