"""Check the GUI's authorization boundaries using the offline broker."""
from importlib.util import find_spec
from unittest import TestCase, skipUnless
from unittest.mock import Mock, patch

from copy_engine import _fill, _make


@skipUnless(find_spec("PySide6"), "desktop dependencies not installed")
class ManualScopeTests(TestCase):
    def setUp(self):
        from ui.operations import OperationsMixin, QMessageBox
        self.dialog = QMessageBox
        self.confirm = self.enterContext(patch.object(QMessageBox, "question", return_value=QMessageBox.No))
        self.amount = self.enterContext(patch("ui.operations.QInputDialog.getDouble", return_value=(.01, True)))
        self.engine, self.broker = _make(False)
        self.entry = _fill("OPEN", "2026-12-21 14:30:00")
        self.symbol = self.entry.symbol
        self.broker.positions[self.symbol] = .025
        self.ui = OperationsMixin()
        self.ui.engine = self.engine
        self.ui._shown_epoch = 1
        self.ui.tree_pnl_pos = None
        self.ui._selected_symbol = lambda _: self.symbol
        self.ui._manual_async = Mock()
        self.ui._log = Mock()
        self.refresh()

    def refresh(self):
        self.ui._last_pnl = {"pos_rows": [
            dict(symbol=p["symbol"], side=p["side"], qty=p["quantity"])
            for p in self.broker.get_positions()
        ]}

    def execute(self):
        self.ui._manual_async.assert_called_once()
        return self.ui._manual_async.call_args.args[0]()

    def enter(self):
        self.engine.process([self.entry])
        self.engine.reconcile()
        self.refresh()

    def test_previously_closed_managed_lot_prompts_for_remaining_manual_position(self):
        self.enter()
        self.assertTrue(self.engine.close_manual(self.symbol)[0])
        self.refresh()
        for action in (self.ui._close_selected, self.ui._close_custom):
            self.confirm.reset_mock()
            action()
            self.confirm.assert_called_once()
            self.ui._manual_async.assert_not_called()
            self.assertAlmostEqual(self.broker.positions[self.symbol], .025)

    def test_unfilled_reservation_does_not_authorize_manual_sale(self):
        self.broker.auto_fill = False
        self.enter()
        self.ui._close_selected()
        self.confirm.assert_called_once()
        self.ui._manual_async.assert_not_called()
        self.assertIn(self.symbol, self.engine.pending)
        self.assertAlmostEqual(self.broker.positions[self.symbol], .025)

    def test_confirmed_partial_exit_shows_direction_and_both_quantities(self):
        self.broker.positions[self.symbol] = -.025
        self.refresh()
        self.confirm.return_value = self.dialog.Yes
        self.ui._close_custom()
        message = self.confirm.call_args.args[2]
        for detail in (self.symbol, "空仓", "0.025", "0.01"):
            self.assertIn(detail, message)
        self.assertTrue(self.execute()[0])
        self.assertAlmostEqual(self.broker.positions[self.symbol], -.015)

    def test_managed_click_cannot_become_permission_after_manual_exit(self):
        self.enter()
        self.ui._close_selected()
        self.confirm.assert_not_called()
        self.assertTrue(self.engine.close_manual(self.symbol)[0])
        self.assertFalse(self.execute()[0])
        self.assertAlmostEqual(self.broker.positions[self.symbol], .025)

    def test_reverse_at_exchange_after_confirmation_blocks_exit(self):
        self.confirm.return_value = self.dialog.Yes
        self.ui._close_selected()
        self.broker.positions[self.symbol] = -.025
        self.assertFalse(self.execute()[0])
        self.assertAlmostEqual(self.broker.positions[self.symbol], -.025)

    def test_cannot_exceed_amount_user_confirmed(self):
        self.confirm.return_value = self.dialog.Yes
        self.ui._close_selected()
        self.broker.positions[self.symbol] = .1
        self.assertTrue(self.execute()[0])
        self.assertAlmostEqual(self.broker.positions[self.symbol], .075)

    def test_mixed_batch_closes_managed_portion_only_and_deduplicates(self):
        self.enter()
        rows = self.ui._last_pnl["pos_rows"]
        rows.append(rows[0].copy())
        self.confirm.return_value = self.dialog.Yes
        self.ui._close_all_positions()
        self.assertIn("1 个品种", self.confirm.call_args.args[2])
        ok, message = self.execute()
        self.assertTrue(ok)
        self.assertNotIn("已全平", message)
        self.assertAlmostEqual(self.broker.positions[self.symbol], .025)
        self.assertEqual(sum(c[0] == "CLOSE" for c in self.broker.calls), 1)
