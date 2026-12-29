"""Offline regressions for repeated histories, partial exits and delayed cancellations."""
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
import time
from unittest import TestCase
from unittest.mock import patch

from copy_engine import _fill, _make
from state_store import StateStore


class CloseReplayTests(TestCase):
    def setUp(self):
        now = time.time()
        opened = datetime.fromtimestamp(now - 15).strftime("%Y-%m-%d %H:%M:%S")
        closed = datetime.fromtimestamp(now - 5).strftime("%Y-%m-%d %H:%M:%S")
        self.entry = _fill("OPEN", opened, qty=1.5)
        self.half = _fill("CLOSE", closed, qty=.75)
        self.exit = _fill("CLOSE", closed, qty=1.5)
        self.symbol = self.entry.symbol
        self.history = [self.entry, self.half]

    def engine(self, *, store=None, broker=None, rebalance=True):
        engine, broker = _make(False, store=store, broker=broker, portfolio_id="9990001112223334447")
        engine.rule.signal_max_age_s = 240
        engine.rule.rebalance = rebalance
        return engine, broker

    def assert_position(self, engine, broker, quantity):
        self.assertAlmostEqual(broker.positions.get(self.symbol, 0), quantity)
        self.assertAlmostEqual(engine.filled_of(self.symbol, "LONG"), quantity)

    def trade_types(self, broker):
        return [c[0] for c in broker.calls if c[0] in {"LIMIT", "CLOSE", "MARKET"}]

    def reduce_once(self, engine, broker):
        engine.process([self.entry])
        self.assert_position(engine, broker, .05)
        engine.process(self.history)
        self.assert_position(engine, broker, .025)

    def test_partial_exit_not_replayed_after_ttl(self):
        engine, broker = self.engine()
        self.reduce_once(engine, broker)
        with (patch("copy_engine.time.time", return_value=time.time() + 1801),
              patch("copy_engine.time.monotonic", return_value=time.monotonic() + 1801)):
            engine.process(self.history)
        self.assert_position(engine, broker, .025)
        self.assertEqual(len(self.trade_types(broker)), 2)

    def test_balance_only_change_never_resizes_old_entries_even_after_restart(self):
        from dataclasses import replace
        from core.reconciliation import capture_positions, compare_positions
        with TemporaryDirectory() as directory:
            path = Path(directory) / "state.db"
            store = StateStore(path)
            try:
                engine, broker = self.engine(store=store)
                engine.process([self.entry], lead_balance=300000)
                for wallet in (150000, 150000, 600000):
                    result = engine.process([self.entry], lead_balance=wallet)
                    self.assertFalse(result["signals"])
                    self.assert_position(engine, broker, .05)
                    snapshot = capture_positions(engine, broker.get_positions(), {self.symbol: (.1, .001)})
                    check, = compare_positions(**snapshot, equity=10000, rule=engine.rule)
                    self.assertEqual((check.target, check.top_up), (.05, 0))
            finally:
                store.close()
            store = StateStore(path)
            try:
                restored, broker = self.engine(store=store, broker=broker)
                restored.process([self.entry], lead_balance=150000)
                self.assert_position(restored, broker, .05)
                self.assertEqual(len(self.trade_types(broker)), 1)
                addition = replace(self.entry, ts=self.half.ts)
                restored.process([self.entry, addition], lead_balance=150000)
                self.assert_position(restored, broker, .15)
                restored.process([self.entry, addition], lead_balance=75000)
                self.assert_position(restored, broker, .15)
                self.assertEqual(len(self.trade_types(broker)), 2)
                close = replace(self.half, ts=datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
                for balance in (150000, 75000):
                    restored.process([self.entry, addition, close], lead_balance=balance)
                    self.assertEqual(self.trade_types(broker), ["LIMIT", "LIMIT", "CLOSE"])
                    self.assertEqual(restored._replay.totals[self.symbol, "LONG"]["entry_wallet"], 200000)
            finally:
                store.close()

    def test_partial_exit_not_replayed_after_restart(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "state.db"
            store = StateStore(path)
            try:
                engine, broker = self.engine(store=store)
                self.reduce_once(engine, broker)
            finally:
                store.close()
            with patch("copy_engine.time.time", return_value=time.time() + 1801):
                store = StateStore(path)
                try:
                    restored, broker = self.engine(store=store, broker=broker)
                    restored.process(self.history)
                    self.assert_position(restored, broker, .025)
                    self.assertEqual(len(self.trade_types(broker)), 2)
                finally:
                    store.close()

    def test_first_batch_opens_only_the_remaining_amount(self):
        for rebalance in (False, True):
            with self.subTest(rebalance=rebalance):
                engine, broker = self.engine(rebalance=rebalance)
                engine.process(self.history)
                self.assert_position(engine, broker, .025)
                # Reopening after an unnecessary exit could hide the error in net quantity.
                self.assertEqual(self.trade_types(broker), ["LIMIT"])

    def test_duplicate_partial_exit_in_same_batch(self):
        engine, broker = self.engine()
        engine.process([self.entry])
        engine.process([self.entry, self.half, self.half])
        self.assert_position(engine, broker, .025)
        self.assertEqual(len(self.trade_types(broker)), 2)
        self.assertAlmostEqual(engine.ledger[(self.symbol, "LONG")], .75)

    def failed_cancel(self, manual=0):
        engine, broker = self.engine()
        broker.auto_fill = False
        if manual:
            broker.positions[self.symbol] = manual
        engine.process([self.entry])
        self.assertEqual(len(broker.open_orders), 1)
        with patch.object(broker, "cancel_order", return_value=False):
            engine.process([self.entry, self.exit])
        self.assertEqual(len(broker.open_orders), 1)
        return engine, broker

    def test_fill_between_failed_cancel_and_retry_is_closed(self):
        engine, broker = self.failed_cancel()
        self.assertEqual(broker.match_orders({self.symbol: 67000}), [self.symbol])
        self.assertAlmostEqual(broker.positions[self.symbol], .05)
        engine.process([self.entry, self.exit])
        self.assert_position(engine, broker, 0)
        self.assertFalse(broker.open_orders)
        self.assertFalse(engine.pending)

    def test_unfilled_reservation_never_closes_manual_position(self):
        engine, broker = self.failed_cancel(manual=.025)
        engine.process([self.entry, self.exit])
        self.assertEqual(self.trade_types(broker), ["LIMIT"])
        self.assertAlmostEqual(broker.positions[self.symbol], .025)
        self.assertAlmostEqual(engine.filled_of(self.symbol, "LONG"), 0)
        self.assertFalse(broker.open_orders)
        self.assertFalse(engine.pending)
