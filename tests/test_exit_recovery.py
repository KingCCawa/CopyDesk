"""Order recovery with synthetic fills, temporary SQLite files and no network."""
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from time import time
from unittest import TestCase
from unittest.mock import Mock, patch

from copy_engine import _fill, _make
from state_store import StateStore
from vendor.chatdsn.binance import BinanceService


class ExitRecoveryTests(TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.db = Path(directory.name) / "state.db"
        self.broker = None
        self.connect()
        now = time()
        self.stamp = lambda age: datetime.fromtimestamp(now - age).strftime("%Y-%m-%d %H:%M:%S")
        self.open = _fill("OPEN", self.stamp(20))
        self.half = _fill("CLOSE", self.stamp(5), qty=.75)
        self.history = [self.open, self.half]
        self.sym = self.open.symbol

    def connect(self):
        if self.broker is not None:
            self.store.close()
        self.store = StateStore(self.db)
        self.engine, self.broker = _make(False, broker=self.broker, store=self.store,
                                          portfolio_id="9990001112223334447")
        self.engine.rule.signal_max_age_s = 240
        self.engine.rule.rebalance = True

    def tearDown(self):
        self.store.close()

    def enter(self):
        self.engine.process([self.open])
        self.engine.reconcile()
        self.assertAlmostEqual(self.broker.positions[self.sym], .05)

    def check(self, actual, managed, closes):
        self.assertAlmostEqual(self.broker.positions.get(self.sym, 0), actual)
        self.assertAlmostEqual(self.engine.managed_book(self.sym, "LONG"), managed)
        self.assertEqual(sum(c[0] == "CLOSE" for c in self.broker.calls), closes)

    def lose_receipt(self):
        close = self.broker.close_position

        def dropped(*args, **kwargs):
            close(*args, **kwargs)
            raise TimeoutError("simulated lost receipt")

        self.broker.close_position = Mock(side_effect=dropped)

    def test_exit_timeout_then_restart_and_reconcile(self):
        self.enter()
        self.lose_receipt()
        self.engine.process(self.history)
        cid = self.engine.journal.active[self.sym]["cid"]
        self.connect()
        order = dict(symbol=self.sym, side="SELL", clientOrderId=cid,
                     status="FILLED", executedQty="0.025")
        for invalid in (None, dict(order, clientOrderId="other"), dict(order, side="BUY"),
                        dict(order, status="NEW"), dict(order, executedQty="nan"),
                        dict(order, executedQty=".1"), dict(order, positionSide="SHORT"),
                        dict(order, symbol="ETHUSDT")):
            self.broker.query_order = Mock(return_value=invalid)
            self.engine.process(self.history)
            self.assertIn(self.sym, self.engine.journal.active)
            self.check(.025, .05, 1)
        self.broker.query_order = Mock(return_value=order)
        self.engine.process(self.history)
        self.broker.query_order.assert_called_once_with(self.sym, client_id=cid)
        self.assertFalse(self.engine.journal.active)
        self.connect()
        self.engine.process(self.history)
        self.check(.025, .025, 1)

    def test_risk_exit_lost_reply_cannot_sell_rest(self):
        self.enter()
        self.broker.positions[self.sym] += .03
        self.lose_receipt()
        self.engine.margin_budget = 100
        self.engine.realized_loss = 91
        self.engine.liq_guard_pct = 90
        self.engine.guard_loss()
        self.engine.guard_loss()
        self.assertTrue(self.engine.risk_locked)
        self.check(.03, .05, 1)
        cid = self.engine.journal.active[self.sym]["cid"]
        self.broker.query_order = Mock(return_value=dict(clientOrderId=cid, status="FILLED",
                                                         executedQty=".05"))
        self.engine.recover_entries()
        self.engine.guard_loss()
        self.check(.03, 0, 1)

    def test_manual_reduction_keeps_own_holdings_after_restart(self):
        self.enter()
        self.broker.positions[self.sym] += .025
        self.assertTrue(self.engine.close_manual(self.sym)[0])
        self.connect()
        self.engine.process([self.open])
        self.check(.025, 0, 1)
        self.engine.process(self.history)
        self.engine.process(self.history + [_fill("CLOSE", self.stamp(2), qty=.75)])
        self.check(.025, 0, 1)
        self.assertFalse(self.engine.journal.manual)

    def test_cancel_before_manual_close(self):
        self.broker.auto_fill = False
        self.broker.positions[self.sym] = .025
        self.engine.process([self.open])
        self.assertIn(self.sym, self.engine.pending)
        self.assertFalse(self.engine.close_manual(self.sym)[0])
        self.check(.025, 0, 0)

    def test_preflight_timeout_and_incomplete_history_after_restart(self):
        self.enter()
        with patch.object(self.broker, "get_positions", side_effect=TimeoutError()):
            self.engine.process(self.history)
        self.assertIn(self.half.key, self.engine.journal.deferred)
        self.connect()
        self.engine.process([self.open])
        self.check(.025, .025, 1)
        self.engine.process(self.history)
        self.check(.025, .025, 1)

    def test_missing_middle_exit_must_not_reopen(self):
        self.enter()
        first = _fill("CLOSE", self.stamp(10), qty=.375)
        second = _fill("CLOSE", self.stamp(5), qty=.375)
        self.engine.process([self.open, first, second])
        remaining = self.broker.positions[self.sym]
        self.connect()
        self.engine.process([self.open, second])
        self.check(remaining, remaining, 2)
        self.engine.process([self.open, first, second])
        self.check(remaining, remaining, 2)

    def test_delayed_fill_waits_for_resume_even_if_history_has_rolled_off(self):
        self.broker.auto_fill = False
        self.engine.process([self.open])
        with patch.object(self.broker, "cancel_order", return_value=False):
            self.engine.process(self.history)
        self.broker.match_orders({self.sym: 67000})
        self.connect()
        self.engine.process([], follow=False)
        self.check(.05, .05, 0)
        self.engine.process([], follow=True)
        self.engine.process(self.history)
        self.check(.025, .025, 1)
        self.assertFalse(self.engine.journal.deferred)

    def test_crash_before_saving_seen_resumes_once(self):
        self.enter()
        with patch.object(self.store, "mark_seen", side_effect=OSError("interrupted")):
            with self.assertRaises(OSError):
                self.engine.process(self.history)
        self.connect()
        self.engine.process([], follow=False)
        self.check(.05, .05, 0)
        self.engine.process([self.open])
        self.engine.process(self.history)
        self.check(.025, .025, 1)

    def test_crash_after_balance_write_is_idempotent(self):
        self.enter()
        with patch.object(self.engine.journal, "finish", side_effect=OSError("interrupted")):
            self.engine.process(self.history)
        self.check(.025, .025, 1)
        self.connect()
        cid = self.engine.journal.active[self.sym]["cid"]
        self.broker.query_order = Mock(return_value=dict(clientOrderId=cid, status="FILLED",
                                                         executedQty=".025"))
        self.engine.process(self.history)
        self.check(.025, .025, 1)
        self.assertFalse(self.engine.journal.active)

    def test_monitoring_does_not_queue_new_reductions(self):
        self.enter()
        self.engine.process(self.history, follow=False)
        self.assertFalse(self.engine.journal.deferred)
        self.connect()
        self.engine.process(self.history)
        self.check(.05, .05, 0)

    def test_exit_not_rounded_up_to_manual_inventory(self):
        self.enter()
        self.engine._set_filled(self.sym, "LONG", .0249)
        self.assertTrue(self.engine.close_manual(self.sym)[0])
        self.check(.026, .0009, 1)
        self.assertFalse(self.engine.close_manual(self.sym)[0])
        self.check(.026, .0009, 1)

    def test_unseen_close_does_not_expire_with_entry(self):
        self.enter()
        with patch("copy_engine.time.time", return_value=time() + 7200):
            self.engine.process(self.history)
            self.engine.process(self.history)
        self.check(.025, .025, 1)

    def test_partial_terminal_receipt_debits_only_executed_quantity(self):
        self.enter()
        def partial(symbol, side, quantity, cid):
            self.broker.close_position(symbol, quantity=.01)
            return dict(clientOrderId=cid, status="CANCELED", executedQty=".01")
        self.broker.place_reduction = partial
        self.engine.process(self.history)
        self.engine.process(self.history)
        self.check(.04, .04, 1)
        self.assertFalse(self.engine.journal.active)

    def test_binance_exit_request_is_bounded_and_single_attempt(self):
        api = BinanceService.__new__(BinanceService)
        api.get_symbol_precision = Mock(return_value=(2, 3))
        for dual, side, direction in [(True, "LONG", "SELL"), (False, "SHORT", "BUY")]:
            api.is_dual_side = Mock(return_value=dual)
            api._request = Mock(return_value=None)
            api.place_reduction(self.sym, side, .025, "exit_123")
            api._request.assert_called_once()
            method, path, params = api._request.call_args.args
            self.assertEqual((method, path), ("POST", "/fapi/v1/order"))
            self.assertEqual(api._retry_attempts(method, path, params), 1)
            self.assertEqual(params["side"], direction)
            self.assertEqual(params["quantity"], .025)
            self.assertEqual(params["newClientOrderId"], "exit_123")
            self.assertEqual(params.get("positionSide"), side if dual else None)
            self.assertEqual(params.get("reduceOnly"), None if dual else "true")
