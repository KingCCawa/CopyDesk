"""Restart, ambiguous receipts and races. No exchange or account required."""
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from copy_engine import _fill
from risk.monitor import Monitor
from tests import test_exit_recovery as fixtures


class ProtectionTests(fixtures.RecoveryFixture, TestCase):
    def setUp(self):
        super().setUp()
        self.enter()
        self.full = [self.open, _fill("CLOSE", self.stamp(5))]
        self.broker.get_mark_price = Mock(return_value=68000.)
        self.broker.place_protective_stop = Mock(side_effect=self.post)
        self.broker.query_protective_stop = Mock(side_effect=lambda s, cid: self.stop)
        self.broker.cancel_protective_stop = Mock()

    def post(self, symbol, side, qty, price, cid):
        self.stop = dict(symbol=symbol, side="SELL", positionSide="BOTH", triggerTime=0,
                         quantity=str(qty), triggerPrice=str(price), clientAlgoId=cid, algoStatus="NEW")
        return self.stop

    def arm(self):
        return self.engine.arm_stop(self.sym, "LONG", .05, 65000.)

    def partial(self, symbol, side, qty, cid):
        self.broker.close_position(symbol, quantity=.01)
        return dict(clientOrderId=cid, status="CANCELED", executedQty=".01")

    def trigger(self, qty):
        self.stop.update(actualOrderId=42, algoStatus="FINISHED", triggerTime=123)
        self.broker.close_position(self.sym, quantity=qty)
        self.broker.query_order = Mock(return_value=dict(
            orderId=42, symbol=self.sym, side="SELL", positionSide="BOTH",
            status="FILLED" if qty == .05 else "EXPIRED", executedQty=str(qty)))

    def test_full_exit_repaired_once_after_restart(self):
        self.broker.positions[self.sym] += .025
        with patch.object(self.broker, "place_reduction", self.partial, create=True):
            result = self.engine.process(self.full)
            self.assertEqual(result["closed"], 0)
            self.assertEqual(result["remaining_exits"], 1)
        self.connect()
        self.engine.process(self.full, follow=False)
        self.check(.065, .04, 1)
        self.engine.process(self.full)
        self.engine.process(self.full)
        self.check(.025, 0, 2)
        self.assertFalse(self.engine.journal.residuals)

    def test_lost_repair_receipt_after_fill_only_queries_same_id(self):
        def lost(s, side, qty, cid):
            self.broker.close_position(s, quantity=qty)
            raise TimeoutError()
        self.broker.place_reduction = Mock(side_effect=self.partial)
        self.engine.process(self.full)
        self.broker.place_reduction.side_effect = lost
        self.engine.process(self.full)
        cid = self.engine.journal.active[self.sym]["cid"]
        self.connect()
        self.broker.query_order = Mock(return_value=None)
        self.engine.process(self.full)
        self.broker.query_order.return_value = dict(clientOrderId=cid, status="FILLED", executedQty=".04")
        self.engine.process(self.full)
        self.engine.process(self.full)
        self.assertFalse(self.engine.journal.residuals or self.engine.journal.active)
        self.assertEqual(self.broker.place_reduction.call_count, 2)
        self.check(0, 0, 2)

    def test_second_shortfall_needs_manual_action(self):
        self.broker.place_reduction = Mock(side_effect=self.partial)
        self.engine.process(self.full)
        original = self.engine.journal.residuals[self.sym]
        for _ in range(4):
            self.engine.process(self.full)
        self.check(.03, .03, 2)
        row = self.engine.journal.residuals[self.sym]
        self.assertFalse(row["auto"])
        self.assertFalse(self.engine.resolve_residual(self.sym, original["cid"])[0])
        self.assertTrue(self.engine.resolve_residual(self.sym, row["cid"], keep=True)[0])
        self.assertFalse(self.engine.journal.residuals)
        self.check(.03, .03, 2)

    def test_partial_reduction_requires_manual_and_matching_inventory(self):
        with patch.object(self.broker, "place_reduction", self.partial, create=True):
            self.engine.process(self.history)
        self.engine.process(self.history)
        row = self.engine.journal.residuals[self.sym]
        self.assertFalse(row["auto"])
        self.assertAlmostEqual(row["qty"], .015)
        for qty in (-.04, .01):
            self.broker.positions[self.sym] = qty
            self.assertFalse(self.engine.resolve_residual(self.sym, row["cid"])[0])
        self.broker.positions[self.sym] = .04
        self.assertTrue(self.engine.resolve_residual(self.sym, row["cid"])[0])
        self.check(.025, .025, 2)

    def test_guard_can_repair_without_leader_but_cannot_unlock(self):
        self.engine.lock_risk()
        with patch.object(self.broker, "place_reduction", self.partial, create=True):
            self.engine.submit_exit(self.sym, "LONG", .05, "guard")
        with self.assertRaises(RuntimeError):
            self.engine.resume_follow()
        self.monitor().check(False)
        self.check(0, 0, 2)
        self.assertTrue(self.engine.risk_locked)

    def monitor(self):
        owner = SimpleNamespace(engine=self.engine, broker=self.broker, executor=self.engine.executor,
                                _broker_sig=("testnet",), following=False, events=Mock())
        return Monitor(owner)

    def test_invalid_stop_never_posted(self):
        for qty, price in ((.05, 68000), (.05, 68001), (.06, 65000), (.05, float("nan"))):
            self.assertFalse(self.engine.arm_stop(self.sym, "LONG", qty, price)[0])
        self.broker.place_protective_stop.assert_not_called()

    def test_ambiguous_post_survives_restart_without_duplicate(self):
        def lost(*args):
            self.post(*args)
            raise TimeoutError()
        self.broker.place_protective_stop.side_effect = lost
        self.assertFalse(self.arm()[0])
        self.connect()
        self.assertFalse(self.arm()[0])
        self.assertEqual(self.engine.protective_stops[self.sym]["status"], "待核实")
        with self.assertRaises(RuntimeError):
            self.engine.begin_following("other")
        self.monitor().check(False)
        self.assertEqual(self.engine.protective_stops[self.sym]["status"], "已挂单")
        self.broker.place_protective_stop.assert_called_once()

    def test_stop_cancel_races_trigger(self):
        self.assertTrue(self.arm()[0])
        self.broker.cancel_protective_stop.side_effect = lambda *_: self.trigger(.05)
        self.assertFalse(self.engine.close_manual(self.sym)[0])
        self.connect()
        self.assertTrue(self.engine.risk_locked)
        self.engine.process([self.open])
        self.assertFalse(self.engine.protective_stops)
        self.check(0, 0, 1)

    def test_unverified_child_blocks_competing_exit(self):
        self.assertTrue(self.arm()[0])
        self.trigger(.02)
        self.broker.query_order.return_value["side"] = "BUY"
        self.assertFalse(self.engine.close_manual(self.sym)[0])
        self.check(.03, .05, 1)
        self.broker.query_order.return_value["side"] = "SELL"
        self.engine.sync_stops()
        self.connect()
        self.engine.sync_stops()
        self.check(.03, .03, 1)
        self.assertTrue(self.engine.risk_locked)
        self.assertFalse(self.engine.journal.residuals[self.sym]["auto"])

    def test_no_competing_exit_without_confirmed_cancellation(self):
        self.assertTrue(self.arm()[0])
        self.assertFalse(self.engine.close_manual(self.sym)[0])
        self.check(.05, .05, 0)
        self.stop.update(algoStatus="CANCELED", triggerTime=22)
        self.assertFalse(self.engine.close_manual(self.sym)[0])
        self.check(.05, .05, 0)

    def test_confirmed_cancel_allows_one_exit(self):
        self.assertTrue(self.arm()[0])
        self.broker.cancel_protective_stop.side_effect = lambda *_: self.stop.update(
            algoStatus="CANCELED", triggerTime="0")
        self.assertTrue(self.engine.close_manual(self.sym)[0])
        self.assertFalse(self.engine.protective_stops)
        self.check(0, 0, 1)

    def test_account_mismatch_disarms_automatic_repair_permanently(self):
        with patch.object(self.broker, "place_reduction", self.partial, create=True):
            self.engine.process(self.full)
        self.broker.positions[self.sym] = .01
        self.engine.process(self.full)
        self.broker.positions[self.sym] = .05
        self.connect()
        self.engine.process(self.full)
        self.assertFalse(self.engine.journal.residuals[self.sym]["auto"])
        self.check(.05, .04, 1)

    def test_trigger_recovery_after_interrupted_write_does_not_double_debit(self):
        self.assertTrue(self.arm()[0])
        self.trigger(.02)
        with patch.object(self.engine, "_save_stop", side_effect=OSError("interrupted")):
            with self.assertRaises(OSError):
                self.engine.sync_stops()
        self.connect()
        self.engine.sync_stops()
        self.check(.03, .03, 1)
        self.assertFalse(self.engine.protective_stops)

    def test_unconfirmed_guard_exit_is_never_repeated(self):
        self.engine.lock_risk()
        self.broker.place_reduction = Mock(return_value=None)
        self.engine.submit_exit(self.sym, "LONG", .05, "guard")
        self.connect()
        for _ in range(3):
            self.monitor().check(False)
        self.broker.place_reduction.assert_called_once()
        self.check(.05, .05, 0)

    def test_zero_fill_rejection_needs_explicit_review(self):
        def rejected(s, side, qty, cid):
            return dict(status="REJECTED", clientOrderId=cid, executedQty=0)
        self.broker.place_reduction = Mock(side_effect=rejected)
        self.engine.process(self.full)
        self.engine.process(self.full)
        self.broker.place_reduction.assert_called_once()
        self.assertFalse(self.engine.journal.residuals[self.sym]["auto"])
        self.check(.05, .05, 0)
