"""Mode visibility and account diagnostics without Qt or exchange access."""
from dataclasses import replace
from types import SimpleNamespace
import unittest

from core.workspace import Observation, Sync, Workspace, order_summary
from simulation import paper_sync
from simulation.trial import Trial


class WorkspaceTests(unittest.TestCase):
    def test_account_and_paper_are_exclusive(self):
        for following in (True, False):
            for mode in ("watch", "live", "testnet", "dry-run", None):
                state = Workspace(mode, following)
                self.assertFalse(state.paper and state.account)
                self.assertEqual(state.paper, mode == "watch" and not following)
                self.assertEqual(state.account, mode in {"live", "testnet"})

    def test_account_data_is_hidden_without_current_snapshot(self):
        sample = Observation(True, True, False, 100, 130, 30)
        self.assertEqual(sample.sync, Sync.CURRENT)
        for changes, expected in (
                ({"bound": False}, Sync.UNBOUND), ({"matches": False}, Sync.WAITING),
                ({"captured": 0}, Sync.WAITING), ({"failed": True}, Sync.FAILED),
                ({"now": 130.001}, Sync.STALE)):
            obs = replace(sample, **changes)
            self.assertEqual(obs.sync, expected)
            self.assertIsNone(order_summary(None, obs))
            if expected in (Sync.UNBOUND, Sync.WAITING):
                self.assertIsNone(obs.age)

    def test_summary_does_not_retain_order_details(self):
        engine = SimpleNamespace(
            journal=SimpleNamespace(active={"symbol": "order"}, proof_errors={}, deferred={}, residuals={}),
            pending=[1, 2], _cancel_retry=set(), risk_locked=False, _liq_blocked=set(),
            orders_ready=True, protective_stops={"symbol": {"status": "已挂单", "inactive": True}})
        obs = Observation(True, True, False, 100, 102, 30)
        stats = order_summary(engine, obs)
        self.assertEqual((stats.pending, stats.unsettled, stats.stop_issues), (2, 1, 1))
        self.assertTrue(stats.needs_review)
        self.assertNotIn("symbol", repr(stats))
        engine.journal.active.clear()
        engine.protective_stops.clear()
        self.assertFalse(order_summary(engine, obs).needs_review)
        self.assertTrue(stats.needs_review)
        engine._liq_blocked.add("symbol")
        self.assertTrue(order_summary(engine, obs).locked)


class BackgroundBatchTests(unittest.TestCase):
    def test_cursor_is_bounded_by_current_access(self):
        trials = [Trial(str(1234567890123456+i), 500, 100) for i in range(5)]
        trials[0].basis = 300
        first = paper_sync.plan(trials, False, 3)
        self.assertEqual(first.ids, tuple(t.pid for t in trials[:3]))
        self.assertEqual(first.established, {trials[0].pid})
        self.assertEqual(first.next_cursor, 0)
        tail = paper_sync.plan(trials, True, 3)
        self.assertEqual(tail.ids, tuple(t.pid for t in trials[3:]))
        self.assertEqual(tail.next_cursor, 0)
        self.assertFalse(paper_sync.plan([], True, 0).ids)

    def test_missing_receipt_keeps_previous_record_and_skips_other_traders(self):
        a, b = [Trial(str(1234567890123456+i), 500, 100) for i in range(2)]
        quotes, errors = {b.pid: {"BTCUSDT": 10}}, {}
        data = {a.pid: ([], 1000, "First"), b.pid: ([], 2000, "Second")}
        paper_sync.apply_batch([a, b], (a.pid,), data, {}, 105, quotes, errors)
        self.assertEqual((a.last, b.last), (105, 0))
        paper_sync.apply_batch([a, b], (a.pid,), {}, {}, 110, quotes, errors)
        self.assertEqual(errors, {a.pid: paper_sync.FAILED})
        self.assertEqual((a.last, a.name), (105, "First"))
        self.assertEqual(quotes[b.pid], {"BTCUSDT": 10})
