"""Only mock public market reads. No external connection or order write."""
from queue import Queue
from threading import Event, Lock
from time import monotonic
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from copy_engine import _fill, _make
from core.execution import ExecutionMixin
from core.dispatch import ExecutionRunner
from core.messages import ExecutionDone, LeadBatch, SessionKey, Snapshot, SyncFailure


class FeedValidationTests(TestCase):
    def test_ambiguous_side_and_non_finite_values_never_become_signals(self):
        from api_feed import LeadApi
        record = dict(symbol="BTCUSDT", executedQty="1", avgPrice="60000",
                      orderTime=1700000000000, positionSide="LONG", side="SELL")
        for invalid in (dict(side=""), dict(positionSide="BOTH"), dict(positionSide=None),
                        dict(executedQty="nan"), dict(avgPrice="inf"), dict(totalPnl="nan")):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                LeadApi.order_fills({"list": [dict(record, **invalid)]})
        self.assertEqual(LeadApi.order_fills({"list": [{"executedQty": "0"}]}), [])

    def test_direction_mapping_and_public_fill_formats_agree(self):
        from api_feed import LeadApi
        for side, trade, expected in (("LONG", "BUY", "OPEN"), ("LONG", "SELL", "CLOSE"),
                                      ("SHORT", "SELL", "OPEN"), ("SHORT", "BUY", "CLOSE")):
            record = dict(symbol="BTCUSDT", executedQty="1", avgPrice="60000", price=60000,
                          qty=1, orderTime=1700000000000, time=1700000000000,
                          positionSide=side, side=trade)
            for parse in (LeadApi.order_fills, LeadApi.fills_from):
                fill, = parse({"list": [record]})
                self.assertEqual((fill.side, fill.action), (side, expected))


class DispatchTests(TestCase):
    def setUp(self):
        self.app = app = ExecutionMixin()
        app.monitor = SimpleNamespace(lock=Lock(), exit=Event())
        app._cfg = {"mode": "dry-run"}
        app._generation = 2
        app.events = Queue()
        app.engine, app.broker = _make(False)
        app.rule = app.engine.rule
        app.store = None
        app._apply_runtime = Mock(return_value=True)
        app.following = True
        self.meta = {"timing": {"received": monotonic()}}

    def run_batch(self):
        app = self.app
        runner = ExecutionRunner(app.monitor.lock, app._read_marks, app._run_engine)
        batch = LeadBatch(SessionKey(2, 1), [], self.meta)
        runner.run(1, batch, app._cfg, lambda key: key.generation == app._generation, app.events.put)

    def test_public_read_does_not_hold_risk_lock(self):
        held = []
        def read():
            held.append(self.app.monitor.lock.locked())
            raise TimeoutError("offline")
        self.app._run_engine = Mock(return_value={"ok": True})
        with patch("api_feed.mark_prices", side_effect=read):
            self.run_batch()
        self.assertEqual(held, [False])
        self.app._run_engine.assert_called_once_with([], self.app._cfg, self.meta, marks={})
        self.assertFalse(any(isinstance(e, SyncFailure) for e in self.app.events.queue))
        self.assertTrue(any(isinstance(e, tuple) and e[0] == "log" and "标记价" in e[2] for e in self.app.events.queue))

    def test_stop_during_public_read_discards_batch(self):
        def read():
            self.app._generation += 1
            return {}
        with patch("api_feed.mark_prices", side_effect=read):
            self.run_batch()
        self.app._apply_runtime.assert_not_called()
        self.assertEqual(list(self.app.events.queue), [ExecutionDone(1)])

    def test_dispatch_reports_market_and_lock_times(self):
        def execute(fills, cfg, meta, *, marks):
            self.assertTrue(self.app.monitor.lock.locked())
            self.assertEqual(marks, {"BTCUSDT": 67000})
            return {"ok": True}
        self.app._run_engine = execute
        with patch("api_feed.mark_prices", return_value={"BTCUSDT": 67000}):
            self.run_batch()
        self.assertEqual([type(event) for event in self.app.events.queue], [Snapshot, ExecutionDone])
        self.assertGreaterEqual(self.meta["timing"]["marks_ms"], 0)
        self.assertGreaterEqual(self.meta["timing"]["lock_ms"], 0)

    def test_stale_balance_blocks_entries_but_allows_exit(self):
        engine, broker = self.app.engine, self.app.broker
        opened = _fill("OPEN", "2026-11-13 14:00:00")
        closed = _fill("CLOSE", "2026-11-13 14:01:00")
        other = _fill("OPEN", "2026-11-13 14:02:00", symbol="ETHUSDT")
        engine.process([opened])
        engine.process([opened, closed, other], entry_deadline=monotonic()-1)
        self.assertFalse(broker.positions)
        self.assertNotIn(other.key, engine.seen)
        engine.process([opened, closed, other], entry_deadline=monotonic()+60)
        self.assertIn("ETHUSDT", broker.positions)

    def test_entry_deadline_checked_again_at_submit(self):
        engine, broker = self.app.engine, self.app.broker
        opened = _fill("OPEN", "2026-11-13 14:00:00")
        def delay(*args, **kwargs):
            clock.return_value += 61
            return True
        with (patch("copy_engine.time.monotonic", return_value=100) as clock,
              patch.object(broker, "set_leverage", side_effect=delay)):
            engine.process([opened], entry_deadline=160)
        self.assertNotIn(opened.key, engine.seen)
        self.assertFalse(broker.positions)
        self.assertFalse(engine.journal.active)
