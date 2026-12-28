"""Offline, synthetic fixtures for execution attribution and English messages."""
from unittest import TestCase, skipUnless
from importlib.util import find_spec
from unittest.mock import Mock, patch
from dataclasses import replace

from core.reconciliation import compare_positions
from core.review import PriceStudy, venue_time
from risk.limits import Limits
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

    def test_notify_terminal_fill_only_once_and_never_infer_a_fill(self):
        for ratio, outcome in [(None, "ENTRY_UNVERIFIED"), (0, "ENTRY_UNFILLED"),
                               (.5, "ENTRY_PARTIAL"), (1, "ENTRY_FILLED")]:
            with self.subTest(outcome=outcome):
                engine, broker = _make(True)
                engine.needs_baseline = False
                engine.process([self.fill])
                p = engine.pending[self.fill.symbol]
                engine.action_sink = Mock()
                if ratio is None:
                    broker.positions[p.symbol] = p.qty
                else:
                    broker.query_order = Mock(return_value={"orderId": p.order_id,
                        "status": "FILLED" if ratio == 1 else "CANCELED", "executedQty": p.qty * ratio})
                engine.settle_entry(p)
                engine._record(dict(type="ENTRY_SETTLED", symbol=p.symbol))
                engine.action_sink.assert_called_once_with(
                    dict(type=outcome, symbol=p.symbol, side=self.fill.side))

    def test_no_notification_on_uncertain_receipt(self):
        self.engine.process([self.fill])
        p = self.engine.pending[self.fill.symbol]
        self.engine.action_sink = Mock()
        self.broker.query_order = Mock(return_value={"status": "NEW"})
        self.assertIsNone(self.engine.settle_entry(p))
        self.engine.action_sink.assert_not_called()

    def test_monitoring_is_not_a_submission(self):
        self.engine.process([self.fill], follow=False)
        self.assertEqual(self.engine.review.rows[self.fill.key].status, "仅监控")
        self.assertFalse(self.broker.calls)
        self.assertFalse(self.engine.review.rows[self.fill.key].issues)

    def test_quantity_gap_excludes_prior_reservations(self):
        f = self.fill
        self.engine._set_filled(f.symbol, f.side, .3)
        self.engine.process([f])
        row = self.engine.review.rows[f.key]
        self.assertEqual((row.target, row.booked), (1, .3))
        self.assertAlmostEqual(row.requested, .7)
        self.assertAlmostEqual(row.quantity, .7)
        self.assertFalse(row.issues)
        self.assertLessEqual(row.started, row.sent)
        self.assertLessEqual(row.sent, row.returned)
        self.assertLessEqual(row.returned, row.decided)

    def test_reduced_and_partial_are_independent(self):
        f = self.fill
        self.engine.limits = Limits(per_symbol=50)
        self.engine.process([f], marks={f.symbol: 100})
        pending = self.engine.pending[f.symbol]
        row = self.engine.review.rows[f.key]
        self.assertEqual((row.requested, row.quantity, row.reason), (1, .5, "单品种上限"))
        self.assertEqual(row.issues, ("缩量",))
        self.broker.query_order = Mock(return_value=dict(status="CANCELED", executedQty=".25",
                                                         updateTime=1800000000123))
        self.engine.settle_entry(pending, cause="入场超时撤单")
        row = self.engine.review.rows[f.key]
        self.assertEqual(row.issues, ("部分成交", "缩量"))
        self.assertEqual(row.venue_updated, 1800000000.123)
        self.assertEqual(row.reason, "入场超时撤单")
        self.assertEqual(row.constraints, ("单品种上限",))

    def test_margin_and_blocked_entry(self):
        f = self.fill
        self.engine.margin_budget = 1
        self.engine.process([f], marks={f.symbol: 100})
        row = self.engine.review.rows[f.key]
        self.assertEqual((row.quantity, row.reason), (.2, "可用保证金不足"))
        self.engine.entry_permitted = lambda: False
        other = replace(f, symbol="ETHUSDT")
        self.engine.process([f, other])
        blocked = self.engine.review.rows[other.key]
        self.assertEqual((blocked.issues, blocked.reason), (("未提交",), "入场暂停"))
        self.assertIsNone(blocked.sent)

    def test_timeout_requires_terminal_receipt(self):
        f = self.fill
        self.engine.rule.entry_timeout_s = 1
        self.engine.process([f])
        self.engine.pending[f.symbol].created_at -= 1000
        self.engine.reconcile()
        row = self.engine.review.rows[f.key]
        self.assertEqual(row.issues, ("零成交",))
        self.assertEqual(row.reason, "入场超时撤单")
        self.assertIsNone(row.venue_updated)

    def test_lost_ack_can_recover_without_false_miss(self):
        f = self.fill
        self.broker.place_limit_order = Mock(return_value=None)
        self.engine.process([f])
        book = self.engine.review
        row = book.rows[f.key]
        self.assertEqual(row.issues, ("待核实",))
        self.assertIsNone(row.executed)
        result = dict(clientOrderId="wrong", orderId=55, symbol=f.symbol, side="BUY",
                      status="FILLED", executedQty="1", avgPrice="99.5")
        self.broker.query_order = Mock(return_value=result)
        self.engine.recover_entries()
        self.assertEqual(book.rows[f.key], row)
        result["clientOrderId"] = row.client_id
        self.engine.recover_entries()
        recovered = book.rows[f.key]
        self.assertEqual((recovered.order_id, recovered.executed, recovered.average), ("55", 1, 99.5))
        self.assertFalse(recovered.issues)
        self.assertEqual(recovered.sent, row.sent)
        self.broker.place_limit_order.assert_called_once()

    def test_recovered_pending_then_bad_receipt_then_settled(self):
        f = self.fill
        self.broker.place_limit_order = Mock(return_value=None)
        self.engine.process([f])
        book = self.engine.review
        result = dict(clientOrderId=book.rows[f.key].client_id, orderId=55, status="NEW")
        self.broker.query_order = Mock(return_value=result)
        self.engine.recover_entries()
        self.assertFalse(book.rows[f.key].issues)
        p = self.engine.pending[f.symbol]
        result.update(status="CANCELED", executedQty="NaN")
        self.engine.settle_entry(p)
        self.assertEqual(book.rows[f.key].issues, ("待核实",))
        result.update(executedQty="0")
        self.engine.settle_entry(p)
        self.assertEqual(book.rows[f.key].issues, ("零成交",))

    def test_first_observation_survives_retry(self):
        f = self.fill
        book = self.engine.review
        book.note(f, "信号过期", monitoring=True)
        self.assertFalse(book.rows[f.key].issues)
        book.attach_observations({f.key: Observation(15, 3, 1, True)})
        self.assertIsNone(book.rows[f.key].seen_at)
        book.attach_observations({f.key: Observation(17, 3, 1, False)})
        book.note(f, "提交失败")
        book.attach_observations({f.key: Observation(20, 3, 1, False)})
        row = book.rows[f.key]
        self.assertEqual((row.attempts, row.seen_at, row.issues), (2, 17, ("提交失败",)))
        for status in ("目标已覆盖", "批次已合并或已平"):
            self.assertFalse(replace(row, status=status).issues)
        for stamp in (None, "not a date", 1, float("inf"), -500):
            self.assertIsNone(venue_time(dict(updateTime=stamp)))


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

    def test_paper_csv_retains_full_history_and_literal_symbols(self):
        import csv
        from simulation.trial import Trade
        from ui.review_export import paper_csv
        opened = Trade(1800000000, "  =1+2", "LONG", "OPEN", .5, 100, None)
        closed = replace(opened, action="CLOSE", pnl=-1, price=98)
        rows = [opened, closed] * 2500
        text = paper_csv(rows, 10000).decode("utf-8-sig")
        self.assertNotRegex(text, "[一-龥]")
        data = list(csv.reader(text.splitlines()))
        self.assertEqual(len(data), 5001)
        self.assertEqual(data[1][1], "'  =1+2")
        self.assertEqual(list(map(float, data[-1][7:])), [-1., 7500., -.25])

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
