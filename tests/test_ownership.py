"""Trade-order and real lifecycle tests. Fixtures never call Binance."""
from unittest import TestCase
from unittest.mock import Mock, patch

from core.ownership import Unverified, replay
from tests.test_exit_recovery import RecoveryFixture
from vendor.chatdsn.binance import BinanceService


SYMBOL = "BTCUSDT"
KEY = SYMBOL + "|LONG"


def trade(tid, oid, direction="BUY", qty=".05", leg="BOTH", ts=100):
    return dict(symbol=SYMBOL, id=tid, orderId=oid, side=direction,
                positionSide=leg, qty=qty, time=ts)


class ReplayTests(TestCase):
    def test_out_of_order_duplicate_and_partial_fills(self):
        first = trade(50, 1, qty=".02")
        rows = [trade(55, 1, qty=".03"), trade(54, 77, "SELL", ".02"), first, first]
        result = replay(SYMBOL, "LONG", {"orders": {"1": ".05"}}, rows, .03)
        self.assertAlmostEqual(float(result["owned"]), .03)
        self.assertEqual(result["anchor"][0], 55)
        self.assertEqual(replay(SYMBOL, "LONG", result, rows, .03), result)

    def test_reversal_only_credits_the_new_lot(self):
        for side, opening, closing in (("LONG", "BUY", "SELL"), ("SHORT", "SELL", "BUY")):
            with self.subTest(side=side):
                rows = [trade(1, 101, closing, ".03"), trade(2, 1, opening),
                        trade(3, 102, opening, ".03")]
                proof = replay(SYMBOL, side, {"orders": {"1": ".05"}}, rows, .05)
                self.assertAlmostEqual(float(proof["owned"]), .02)

    def test_hedge_legs_and_personal_lots_are_separate(self):
        rows = [trade(1, 1, "SELL", leg="SHORT"), trade(2, 9, leg="LONG"),
                trade(3, 3, "BUY", ".03", "SHORT"), trade(4, 8, "SELL", ".03", "SHORT")]
        proof = replay(SYMBOL, "SHORT", {"orders": {"1": ".05"}}, rows, .05)
        self.assertAlmostEqual(float(proof["owned"]), .02)

    def test_corrupt_and_incomplete_pages_cannot_advance_proof(self):
        entry = trade(10, 1)
        for rows in ([], None, [trade(10, 2)], [entry, trade(10, 3)],
                     [trade(10, 1, "SELL")], [trade(10, 1, qty=".01")],
                     [dict(entry, id=True)], [dict(entry, symbol="ETHUSDT")],
                     [dict(entry, qty="nan")], [dict(entry, positionSide="SHORT")]):
            with self.subTest(rows=rows), self.assertRaises(Unverified):
                replay(SYMBOL, "LONG", {"orders": {"1": ".05"}}, rows, .05)

    def test_checkpoint_requires_overlap_matching_balance_and_fresh_history(self):
        rows = [trade(10, 1)]
        state = replay(SYMBOL, "LONG", {"orders": {"1": ".05"}}, rows, .05)
        for page, amount, updated in (([trade(11, 2)], .1, 0), (rows, .04, 0), (rows, .05, 101),
                                      ([trade(10, 1, qty=".04")], .05, 0)):
            with self.assertRaises(Unverified):
                replay(SYMBOL, "LONG", state, page, amount, updated)

    def test_first_page_newer_than_snapshot_is_not_proof(self):
        rows = [trade(1, 7, "SELL", ".03", ts=1), trade(2, 1, ts=2),
                trade(3, 9, "BUY", ".03", ts=3), trade(4, 10, "SELL", ".02", ts=4)]
        with self.assertRaises(Unverified):
            replay(SYMBOL, "LONG", {"orders": {"1": ".05"}}, rows, .05, 3)
        self.assertEqual(float(replay(SYMBOL, "LONG", {"orders": {"1": ".05"}},
                                      rows, .03, 4)["owned"]), 0)

    def test_transport_requires_continuous_pagination(self):
        service = BinanceService.__new__(BinanceService)
        page = [trade(i, 7) for i in range(1, 1001)]
        service._request = Mock(side_effect=[page, [page[-1], trade(1001, 8)]])
        self.assertEqual(service.account_fills(SYMBOL, 1)[-1]["id"], 1001)
        service._request.assert_called_with("GET", "/fapi/v1/userTrades",
                                            {"symbol": SYMBOL, "limit": 1000, "fromId": 1000},
                                            signed=True)
        for tail in ([], None, [trade(1001, 8)]):
            service._request.side_effect = [page, tail]
            with self.assertRaises((ValueError, ConnectionError)):
                service.account_fills(SYMBOL, 1)


class InventoryTests(RecoveryFixture, TestCase):
    def setUp(self):
        super().setUp()
        self.rows = [trade(10, 1)]
        self.broker.account_fills = Mock(return_value=self.rows)
        self.enter()
        self.assertIn("1", self.engine.journal.ownership[KEY]["orders"])

    def replace(self):
        self.rows.extend([trade(11, 2, "SELL"), trade(12, 3)])

    def test_position_change_during_first_read_is_not_committed(self):
        def mutate(*args):
            self.broker.positions[self.sym] = .03
            return self.rows
        self.broker.account_fills.side_effect = mutate
        self.assertFalse(self.engine.close_manual(self.sym, qty=.01)[0])
        self.assertNotIn("anchor", self.engine.journal.ownership[KEY])
        self.assertIn(KEY, self.engine.journal.proof_errors)
        self.check(.03, .05, 0)

    def test_unchanged_snapshot_after_reopen_never_authorizes_exit(self):
        self.replace()
        self.assertFalse(self.engine.close_manual(self.sym, allow_unmanaged=False)[0])
        self.check(.05, 0, 0)
        self.connect()
        self.engine.process(self.history)
        self.check(.05, 0, 0)

    def test_guard_does_not_sell_personal_reentry(self):
        self.replace()
        self.engine.margin_budget = 10
        self.engine.liq_guard_pct = 90
        self.engine.realized_loss = 11
        self.assertEqual(self.engine.guard_loss(), [])
        self.check(.05, 0, 0)

    def test_valid_exit_still_works_and_no_double_debit(self):
        self.engine.process(self.history)
        self.check(.025, .025, 1)
        self.rows.append(trade(11, 42, "SELL", ".025"))
        self.connect()
        for _ in range(2):
            self.assertTrue(self.engine.verify_inventory(self.sym, "LONG"))
        self.check(.025, .025, 1)
        self.broker.account_fills.assert_called_with(self.sym, 11)

    def test_late_receipt_cannot_repair_against_reopened_inventory(self):
        def partial(s, side, qty, cid):
            self.broker.close_position(s, quantity=.02)
            raise TimeoutError()
        from copy_engine import _fill
        full = [self.open, _fill("CLOSE", self.stamp(5))]
        with patch.object(self.broker, "place_reduction", partial, create=True):
            self.engine.process(full)
        cid = self.engine.journal.active[self.sym]["cid"]
        self.rows.extend([trade(11, 2, "SELL", ".02"), trade(12, 3, "SELL", ".03"),
                          trade(13, 4, "BUY", ".03")])
        self.connect()
        self.broker.query_order = Mock(return_value=dict(clientOrderId=cid, status="EXPIRED",
                                                        executedQty=".02"))
        self.engine.process(full)
        self.check(.03, 0, 1)
        row = self.engine.journal.residuals[self.sym]
        self.assertFalse(row["auto"])
        self.assertFalse(self.engine.resolve_residual(self.sym, row["cid"])[0])
        self.check(.03, 0, 1)

    def test_history_outage_blocks_and_recovery_keeps_previous_cursor(self):
        self.assertTrue(self.engine.verify_inventory(self.sym, "LONG"))
        before = self.engine.journal.ownership[KEY].copy()
        self.broker.account_fills.side_effect = TimeoutError()
        self.assertFalse(self.engine.close_manual(self.sym)[0])
        self.connect()
        self.assertIn(KEY, self.engine.journal.proof_errors)
        self.assertEqual(self.engine.journal.ownership[KEY], before)
        self.broker.account_fills.side_effect = None
        self.assertTrue(self.engine.close_manual(self.sym)[0])
        self.assertNotIn(KEY, self.engine.journal.proof_errors)
        self.check(0, 0, 1)

    def test_no_stop_submission_on_replaced_lot(self):
        self.replace()
        self.broker.get_mark_price = Mock(return_value=68000)
        self.broker.place_protective_stop = Mock()
        self.assertFalse(self.engine.arm_stop(self.sym, "LONG", .05, 62000)[0])
        self.broker.place_protective_stop.assert_not_called()

    def arm(self):
        def place(s, side, qty, price, cid):
            self.stop = dict(symbol=s, side="SELL", positionSide="BOTH", triggerTime=0,
                             quantity=str(qty), triggerPrice=str(price), clientAlgoId=cid, algoStatus="NEW")
            return self.stop
        self.broker.get_mark_price = Mock(return_value=68000)
        self.broker.place_protective_stop = place
        self.broker.query_protective_stop = Mock(side_effect=lambda *_: self.stop)
        self.broker.cancel_protective_stop = Mock(side_effect=lambda *_: self.stop.update(algoStatus="CANCELED"))
        self.assertTrue(self.engine.arm_stop(self.sym, "LONG", .05, 62000)[0])

    def test_only_verified_drift_retires_existing_stop(self):
        self.arm()
        self.broker.account_fills.side_effect = TimeoutError()
        self.assertFalse(self.engine.audit_ownership(self.sym, "LONG")[0])
        self.broker.cancel_protective_stop.assert_not_called()
        self.broker.account_fills.side_effect = None
        self.replace()
        self.assertFalse(self.engine.audit_ownership(self.sym, "LONG")[0])
        self.broker.cancel_protective_stop.assert_called_once()
        self.assertTrue(self.engine.protective_stops[self.sym]["inactive"])
        self.check(.05, 0, 0)

    def test_recheck_after_cancel(self):
        self.arm()
        def cancel(*args):
            self.replace()
            self.stop.update(algoStatus="CANCELED")
        self.broker.cancel_protective_stop.side_effect = cancel
        self.assertFalse(self.engine.close_manual(self.sym)[0])
        self.check(.05, 0, 0)

    def test_scope_change_discards_previous_proof(self):
        self.engine.verify_inventory(self.sym, "LONG")
        self.engine.journal.clear_manual()
        self.connect()
        self.assertFalse(self.engine.journal.ownership)
        self.assertFalse(self.engine.close_manual(self.sym)[0])
        self.assertIn(KEY, self.engine.journal.proof_errors)
        self.check(.05, .05, 0)

    def test_follow_ratio_uses_replayed_amount_not_old_book(self):
        self.rows.extend([trade(11, 2, "SELL", ".02"), trade(12, 3, "BUY", ".02")])
        self.engine.process(self.history)
        self.check(.035, .015, 1)

    def test_uncertain_history_defers_follow_then_executes_once(self):
        self.broker.account_fills.side_effect = TimeoutError()
        self.engine.process(self.history)
        self.assertIn(self.half.key, self.engine.journal.deferred)
        self.check(.05, .05, 0)
        self.broker.account_fills.side_effect = None
        self.connect()
        self.engine.process(self.history)
        self.rows.append(trade(11, 2, "SELL", ".025"))
        self.engine.process(self.history)
        self.check(.025, .025, 1)

    def test_zero_owned_stop_remains_in_audit_rotation(self):
        from risk.monitor import Monitor
        from types import SimpleNamespace
        self.arm()
        self.replace()
        self.assertFalse(self.engine.close_manual(self.sym)[0])
        self.check(.05, 0, 0)
        self.connect()
        owner = SimpleNamespace(engine=self.engine, broker=self.broker, executor=self.engine.executor,
                                _broker_sig=("testnet",), following=False, events=Mock())
        Monitor(owner).check(False)
        self.broker.cancel_protective_stop.assert_called_once()
        self.assertTrue(self.engine.protective_stops[self.sym]["inactive"])
