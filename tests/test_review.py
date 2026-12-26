"""Offline, synthetic fixtures for execution attribution and English messages."""
from unittest import TestCase, skipUnless
from importlib.util import find_spec
from unittest.mock import Mock, patch
from dataclasses import replace

from core.reconciliation import compare_positions
from core.review import PriceStudy
from core.timing import Observation
from copy_engine import _fill, _make
from feed import Rule


class ReviewTests(TestCase):
    def setUp(self):
        self.fill = _fill("OPEN", "2026-11-01 12:00:00", price=100, qty=30)
        self.engine, self.broker = _make(True)
        self.engine.needs_baseline = False

    def test_partial_fill_matches_order_id_and_survives_later_position_change(self):
        f = self.fill
        self.engine.process([f])
        pending = self.engine.pending[f.symbol]
        self.assertIsNone(self.engine.review.rows[f.key].executed)
        self.engine.review.settle(replace(pending, order_id="other"), .01)
        self.assertIsNone(self.engine.review.rows[f.key].executed)
        self.broker.query_order = Mock(return_value={
            "orderId": pending.order_id, "symbol": f.symbol, "side": "BUY",
            "status": "CANCELED", "executedQty": "0.2", "avgPrice": "99.7"})
        self.engine.settle_entry(pending)
        self.broker.positions[f.symbol] = 10
        row = self.engine.review.rows[f.key]
        self.assertEqual((row.status, row.executed, row.average), ("部分成交", .2, 99.7))
        self.engine.begin_following("1111111111111111")
        self.assertFalse(self.engine.review.rows)

    def test_no_receipt_never_credits_position_delta(self):
        f = self.fill
        self.engine.process([f])
        pending = self.engine.pending[f.symbol]
        self.broker.positions[f.symbol] = .5
        self.engine.settle_entry(pending)
        self.assertIsNone(self.engine.review.rows[f.key].executed)

    def test_monitoring_is_not_a_submission(self):
        self.engine.process([self.fill], follow=False)
        self.assertEqual(self.engine.review.rows[self.fill.key].status, "仅监控")
        self.assertFalse(self.broker.calls)

    def test_price_study_excludes_baseline_and_missing_quotes(self):
        study = PriceStudy()
        f = self.fill
        g = replace(f, side="SHORT")
        missed = replace(f, symbol="NOQUOTE")
        base = replace(f, symbol="BASE")
        points = {row.key: Observation(100, 10, None, row is base)
                  for row in (f, g, missed, base)}
        study.observe([f, g, missed, base], points, {"BASE": 10, f.symbol: 99.7}, 60, 101)
        study.observe([f, g], points, {f.symbol: 100.5}, 60, 120)
        self.assertEqual(study.counts(140)[0], 0)
        study.observe([], points, {f.symbol: 50}, 60, 152)
        self.assertEqual(study.counts(152), (2, [2, 2, 2, 1]))

    def test_full_target_is_not_the_top_up(self):
        key = ("BTCUSDT", "LONG")
        args = dict(totals={key: dict(qty=2, notional=2000)}, positions=[], book={},
                    wallet=20000, equity=1000, steps={"BTCUSDT": (.1, .001)},
                    pending=set(), unconfirmed=set(), rule=Rule())
        args["rule"].rebalance = True
        row, = compare_positions(**args, eligible={})
        self.assertEqual((row.gap, row.top_up, row.reason), (.1, 0, "无有效批次"))
        fresh = {key: dict(qty=1, notional=1000)}
        row, = compare_positions(**args, eligible=fresh)
        self.assertEqual(row.top_up, .05)
        row, = compare_positions(**args, eligible=fresh, locked=True)
        self.assertEqual(row.top_up, 0)


@skipUnless(find_spec("PySide6"), "Qt required")
class EnglishTests(TestCase):
    def setUp(self):
        import i18n
        self.addCleanup(i18n.set_language, i18n.get_language())
        i18n.set_language("en")
        self.translate = i18n.translate

    def test_catalog_keeps_parameters(self):
        from ui.english import TEMPLATES
        for source, target in TEMPLATES.items():
            with self.subTest(source=source):
                self.assertEqual(source.count("#"), target.count("#"))
                output = self.translate(source.replace("#", "1234"))
                self.assertEqual(output.count("1234"), source.count("#"))
                self.assertNotRegex(output, "[一-龥]")

    def test_user_content_and_live_prompts(self):
        self.assertEqual(self.translate("带单员：交易员风控"), "Trader: 交易员风控")
        self.assertEqual(self.translate("开多"), "Open long")
        for s in ("即将在实盘账户平掉 BTCUSDT 多仓，最多 0.1 张。\n操作会更改真实交易委托，确定吗？",
                  "●   止损失效 · 暂停加仓",
                  "币安实盘 · BTCUSDT 多仓\n标记价触及 60000 时，按市价减仓，最多 0.01 张。实际成交价可能不同。\n"
                  "设置后暂停该品种加仓。退出软件后，交易所止损仍可能生效。\n",
                  "共 101 条 · 当前显示 10 条 · 上限 500"):
            self.assertNotRegex(self.translate(s), "[一-龥]")

    def test_keep_position_action_uses_localized_choice(self):
        from ui.operations import OperationsMixin, QMessageBox
        ui = OperationsMixin()
        ui._shown_epoch = 1
        ui.engine = Mock()
        ui.engine.journal.active = {}
        ui.engine.journal.residuals = {"BTCUSDT": dict(
            side="LONG", cid="sample", qty=.1, managed=True)}
        ui._manual_async = Mock()
        with patch("ui.operations.QInputDialog.getItem", side_effect=[
                ("BTCUSDT", True), (self.translate("结束本次处理，保留仓位"), True)]), patch.object(
                QMessageBox, "question", return_value=QMessageBox.Yes) as confirm:
            ui._manage_residual()
        self.assertNotRegex(confirm.call_args.args[2], "[一-龥]")
        self.assertTrue(ui._manual_async.call_args.kwargs["read_only"])
        ui._manual_async.call_args.args[0]()
        ui.engine.resolve_residual.assert_called_once_with("BTCUSDT", "sample", keep=True)

    def test_candle_validation(self):
        from ui.market import parse_candles
        self.assertEqual(parse_candles([[100, "20", "21", "18", "19"]]),
                         [(100, 20., 21., 18., 19.)])
        with self.assertRaises(ValueError):
            parse_candles([[100, "20", "19", "18", "19"]])
