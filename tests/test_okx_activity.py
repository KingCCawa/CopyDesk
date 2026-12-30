"""Synthetic exchange responses only."""
from decimal import Decimal
import os
from threading import Thread
import unittest
from unittest.mock import Mock, patch

from core.okx import position
from core.okx_account import compare, exposure, holdings, pending
from core.okx_activity import activity, fills, relationships, totals
from network.okx import OkxClient, OkxError, Credentials

LEAD = dict(uniqueCode="AbC0123456789XYZ", nickName="多", ccy="USDT",
            copyTotalPnl="5.2", todayPnl="2", upl="-1", margin="10")
TRADE = dict(billId="100", instType="SWAP", instId="ETH-USDT-SWAP", ordId="77",
             fillTime="1700000000123", ts="1800000000456", fee="-0.025", feeCcy="USDT",
             fillSz="3", fillPx="1600", side="sell", posSide="long", fillPnl="0.5")
SECOND = dict(TRADE, billId="101", fillTime="1700000000124", ts="1610000000123")


def client(*rows):
    c = Mock()
    c.request.return_value = list(rows)
    return c


class Reports(unittest.TestCase):
    def test_profile_keeps_currencies_and_days_separate(self):
        from dataclasses import replace
        from core.okx_profile import DAY, previous_days, regime, summarize, observed_increases
        first = position(dict(subPosId="1", instId="ETH-USDT-SWAP", posSide="long",
                              openTime=str(2*DAY), closeTime=str(3*DAY), openAvgPx="100",
                              ccy="USDT", pnl="10", subPos="1"), {}, True)
        loss = replace(first, pnl=Decimal(-3), timestamp=str(4*DAY))
        result = summarize([loss, first, loss, replace(loss, timestamp=str(5*DAY))])
        self.assertEqual((result.total, result.streak, result.without_best), (1, 2, -9))
        self.assertEqual(summarize([replace(first, currency="")]).total, None)
        with self.assertRaises(ValueError):
            summarize([first, replace(loss, currency="BTC")])
        days = previous_days([(DAY, 100, 102, 99, 101), (2*DAY, 100, 100, 90, 90)])
        self.assertEqual(regime(first, days), "up")
        self.assertFalse(list(observed_increases([first], [replace(first, pnl=None)], 1)))
        change, = observed_increases([first], [replace(first, contracts=2, opened=99)], 1)
        self.assertTrue(change.adverse)

    def test_size_changes_align_simultaneous_exits_and_reuse_released_funds(self):
        from dataclasses import replace
        from core.okx_replay import compare_sizes
        first = position(dict(subPosId="1", instId="ETH-USDT-SWAP", posSide="long",
                              openTime="10", closeTime="20", openAvgPx="100", closeAvgPx="110"), {}, True)
        second = replace(first, open_time="11", side="空")
        later = replace(first, open_time="20", timestamp="30")
        cases = compare_sizes([first, second, later, replace(first, opened=None)], 100, 50, 60)
        self.assertEqual([c.ticket for c in cases], [50, 5, 10, 25, 60, 100])
        base, custom = cases[0], cases[-2]
        self.assertEqual((base.filled, base.result.balance, base.result.peak_used), (3, 105, 100))
        self.assertEqual((custom.filled, custom.insufficient, custom.result.balance), (2, 1, 112))
        (old, new), = custom.differences
        self.assertIs(old.record, second)
        self.assertIs(new.record, second)
        self.assertEqual((old.change, new.change), (-5, None))
        self.assertEqual((custom.added, custom.missed, custom.participation_delta), (0, 1, 5))

    def test_watch_chart_breaks_without_erasing_the_ledger(self):
        from dataclasses import replace
        from core.okx_replay import PaperWatch
        r = position(dict(subPosId="1", instId="ETH-USDT-SWAP", posSide="long",
                          openTime="110", openAvgPx="100", markPx="125"), {})
        session = PaperWatch("a", 100, 100, 100, [], [])
        session.update("a", [r], [], now=200)
        session.update("a", [replace(r, price=Decimal(100))], [], now=300)
        self.assertEqual(session.trend()[1], Decimal("0.2"))
        session.update("a", [], [], now=400)
        session.interrupt()
        self.assertEqual(session.trend(), ([], None))
        self.assertEqual((session.segment, session.available, len(session.samples)), (2, 0, 3))
        session.update("a", [r], [], now=500)
        session.update("a", [r], [], now=500)
        self.assertEqual(len(session.samples), 4)
        session.update("a", [r], [], now=50000)
        self.assertEqual((session.segment, len(session.trend()[0])), (3, 1))

    def test_paper_watch_never_infers_exits_or_double_settles(self):
        from dataclasses import replace
        from core.okx_replay import PaperWatch
        r = position(dict(subPosId="1", instId="ETH-USDT-SWAP", posSide="short",
                          openTime="120", openAvgPx="100"), {})
        new = replace(r, ref="2")
        session = PaperWatch("a", 100, 100, 100, [r], [])
        session.update("a", [r, new, replace(r, ref="3", open_time="90")], [])
        self.assertEqual(set(session.legs), {"2"})
        self.assertIsNone(session.equity)
        session.update("a", [replace(new, price=Decimal(95), opened=Decimal(98))], [])
        self.assertEqual((session.unrealized, session.equity, session.available), (5, 105, 0))
        session.update("a", [], [])
        self.assertIsNone(session.unrealized)
        self.assertEqual((session.available, session.missing), (0, {"2"}))
        close = replace(new, price=Decimal(90), timestamp="150")
        session.update("b", [], [close])
        session.update("a", [], [replace(close, side="多")])
        self.assertEqual(session.balance, 100)
        for _ in range(2):
            session.update("a", [], [close])
        self.assertEqual((session.balance, session.available), (110, 110))
        self.assertEqual((session.equity, session.unrealized), (110, 0))

    def test_watch_remembers_exits_after_history_rolls_off(self):
        from core.okx_replay import PaperWatch
        raw = dict(subPosId="5", instId="ETH-USDT-SWAP", posSide="long",
                   openTime="110", closeTime="120", openAvgPx="100", closeAvgPx="105")
        watch = PaperWatch("a", 100, 100, 100, [], [])
        watch.update("a", [], [position(raw, {}, True)], now=140)
        watch.update("a", [position(raw, {})], [], now=155)
        self.assertFalse(watch.legs)
        self.assertEqual(watch.available, 100)
        watch.update("a", [position(dict(raw, subPosId="6", openTime="160"), {})], [], now=170)
        self.assertEqual(watch.active, {"6"})

    def test_paper_reserves_capital_and_risk_combines_sides(self):
        from dataclasses import replace
        from core.okx_replay import replay, assess
        first = position(dict(subPosId="1", instId="ETH-USDT-SWAP", posSide="long",
                              openTime="10", closeTime="20", openAvgPx="100", closeAvgPx="110"), {}, True)
        overlap = replace(first, ref="2", open_time="11")
        short = replace(first, ref="3", open_time="20", timestamp="30", side="空")
        result = replay([short, overlap, first], 100, 100)
        self.assertEqual((result.balance, result.drawdown), (100, Decimal(10) / 110))
        self.assertEqual(sum(leg.change is None for leg in result.legs), 1)
        row, = holdings(client(dict(TRADE, posId="7", pos="1", markPx="100",
                                    liqPx="90", notionalUsd="50")))
        checks = assess([row, replace(row, side="空", liquidation=Decimal(110))], 10, 75)
        self.assertTrue(all(x.near and x.concentrated and x.weight == 100 for x in checks))
        self.assertIsNone(assess([row, replace(row, notional=None)], 10, 75)[0].weight)

    def test_totals_preserve_pnl_fields_currency_and_unknown_values(self):
        other = dict(LEAD, uniqueCode="abC0123456789XYZ", margin="", todayPnl="NaN")
        rows = relationships(client(LEAD, other))
        self.assertEqual(totals(rows), ("USDT", (Decimal("10.4"), None, -2, None)))
        self.assertEqual(totals(relationships(client(LEAD, dict(other, ccy="BTC")))),
                         ("", (None,) * 4))
        self.assertEqual(totals([]), ("", (None,) * 4))
        for bad in (LEAD, {}, dict(other, instType="SPOT")):
            with self.assertRaises(OkxError):
                relationships(client(LEAD, bad))

    def test_real_fill_time_order_and_partial_fills(self):
        c = client(TRADE, SECOND, SECOND, dict(TRADE, billId="102", fillTime=""))
        result = fills(c)
        c.request.assert_called_once_with("fills", limit=100)
        self.assertEqual([r.time for r in result], [1700000000124, 1700000000123, 0])
        self.assertEqual(result[0].fee, Decimal("-0.025"))
        for bad in (dict(TRADE, billId=""), dict(TRADE, instType="SPOT"), dict(TRADE, fillSz="4")):
            with self.assertRaises(OkxError):
                fills(client(TRADE, bad))

    def test_no_cross_currency_or_missing_order_merge(self):
        from core.okx_review import orders, csv_bytes
        rows = fills(client(TRADE, dict(SECOND, feeCcy="EUR"),
                            dict(SECOND, billId="103", ordId=""),
                            dict(SECOND, billId="104", ordId="")))
        self.assertEqual(len(orders(rows)), 4)
        item = orders(fills(client(TRADE, dict(SECOND, fee="", fillPnl="", fillPx=""))))[0]
        self.assertEqual((item.fill.pnl, item.fill.fee, item.fill.price), (None, None, None))
        self.assertIn("'=1+1,-0.5", csv_bytes(["a","b"], [["=1+1", Decimal("-0.5")]]).decode())

    def test_trend_does_not_bridge_changed_or_unknown_relationships(self):
        from dataclasses import replace
        from core.okx_review import PnlHistory
        history = PnlHistory()
        row = relationships(client(LEAD))[0]
        for other in (replace(row, since=42), replace(row, currency="JPY"), replace(row, total=None)):
            history.update([row], 10)
            history.update([other], 12)
            history.update([row], 15)
            self.assertEqual(history.points(row), ((15, row.total),))
        history.update([], 18)
        self.assertFalse(history.points(row))

    def test_only_confirmed_events(self):
        row = dict(subPosId="123", posSide="long", openTime="1700000000123", lever="100",
                   openAvgPx="114", closeTime="1700001000123", closeAvgPx="120", pnl="2")
        current = position(row, {})
        closed = position(row, {}, True)
        events = activity([current], [closed])
        self.assertEqual([e.key for e in events], [("closed", "123"), ("open", "123")])
        self.assertEqual([e.price for e in events], [120, 114])
        self.assertEqual(events[1].leverage, 100)
        self.assertIsNone(events[1].pnl)
        self.assertEqual(activity([], [closed]), events)
        self.assertEqual(activity([], []), [])

    @patch("network.okx.routes.Route.resolve", return_value=None)
    @patch("network.okx.requests.Session")
    def test_read_only_routes(self, session, _):
        req = session.return_value.request
        response = req.return_value.__enter__.return_value
        response.status_code = 200
        response.json.return_value = dict(code="0", data=[])
        with OkxClient() as c, self.assertRaises(OkxError):
            fills(c)
        req.assert_not_called()
        creds = Credentials("one", "two", "three")
        with OkxClient(creds) as c:
            relationships(c)
            fills(c)
            holdings(c)
            pending(c)
        for call, path in zip(req.call_args_list, ("copytrading/current-lead-traders?instType=SWAP",
                                                   "trade/fills?limit=100&instType=SWAP",
                                                   "account/positions?instType=SWAP",
                                                   "trade/orders-pending?limit=100&instType=SWAP"), strict=True):
            self.assertEqual(call.args, ("GET", OkxClient.BASE + path))
            self.assertIn("OK-ACCESS-SIGN", call.kwargs["headers"])
            self.assertIsNone(call.kwargs["data"])
            self.assertFalse(call.kwargs["allow_redirects"])


class ReportWindow(unittest.TestCase):
    def setUp(self):
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
        from PySide6.QtWidgets import QApplication
        from ui.okx_page import OkxPage
        self.app = QApplication.instance() or QApplication([])
        self.page = OkxPage(None)
        self.addCleanup(self.page.shutdown)
        for token in self.page.tokens:
            token.setText("example")

    def test_watch_retained_on_edit_and_resumes_only_for_original_trader(self):
        from dataclasses import replace
        from core.okx_replay import PaperWatch
        page = self.page
        code, other = "AAAA000000000001", "BBBB000000000002"
        page.pages.setCurrentWidget(page.feed)
        page.code.setText(code)
        page.watch = watch = PaperWatch(code, 100, 100, 100, [], [])
        page.watch_timer.start()
        row = position(dict(subPosId="1", instId="ETH-USDT-SWAP", posSide="long",
                            openTime="110", openAvgPx="100", markPx="110"), {})
        watch.update(code, [row], [], now=120)
        page.code.clear()
        self.assertFalse(page.watch_timer.isActive())
        self.assertIsNone(watch.equity)
        page.code.setText(other)
        exit_row = replace(row, price=Decimal(125), timestamp="180")
        page._finish("snapshot", (other, [], [exit_row], {}), "")
        self.assertIs(page.watch, watch)
        self.assertFalse(page.watch_timer.isActive())
        self.assertEqual(watch.available, 0)
        page.code.setText(code)
        page._finish("snapshot", (code, [replace(row, ref="2")], [exit_row], {}), "")
        self.assertTrue(page.watch_timer.isActive())
        self.assertEqual((watch.balance, set(watch.legs)), (125, {"1"}))
        watch.update(code, [replace(row, ref="3", open_time="190")], [])
        self.assertFalse(watch.active)

    def test_manual_pause_survives_public_refresh_and_account_navigation(self):
        from dataclasses import replace
        from core.okx_replay import PaperWatch
        page = self.page
        code = "AAAA000000000001"
        page.code.setText(code)
        page.pages.setCurrentWidget(page.feed)
        page.watch = watch = PaperWatch(code, 100, 100, 100, [], [])
        page.watch_timer.start()
        row = position(dict(subPosId="1", instId="ETH-USDT-SWAP", posSide="long",
                            openTime="110", openAvgPx="100", markPx="110"), {})
        watch.update(code, [row], [], now=120)
        page.toggle_watch_pause()
        closed = replace(row, price=Decimal(125), timestamp="180")
        page.pages.setCurrentWidget(page.holdings)
        page.pages.setCurrentWidget(page.feed)
        page._finish("snapshot", (code, [], [closed], {}), "")
        self.assertTrue(page.watch_paused)
        self.assertFalse(page.watch_timer.isActive())
        self.assertEqual(watch.available, 0)
        with patch.object(page, "refresh") as refresh:
            page.toggle_watch_pause()
            refresh.assert_called_once()
        page._finish("snapshot", (code, [replace(row, ref="2")], [closed], {}), "")
        self.assertEqual((watch.balance, set(watch.legs)), (125, {"1"}))
        self.assertFalse(page.watch_rebase)
        page.pages.setCurrentWidget(page.holdings)
        page.pages.setCurrentWidget(page.feed)
        paused_entry = replace(row, ref="3", open_time=str(watch.accept_from + 1))
        page._finish("snapshot", (code, [paused_entry], [], {}), "")
        self.assertFalse(watch.active)

    def test_account_books_and_exact_fill_lookup(self):
        page = self.page
        base = dict(instType="SWAP", instId="ETH-USDT-SWAP", posSide="net", posId="1",
                    pos="-2", notionalUsd="-100", ccy="USDT", upl="2")
        rows = holdings(client(base, dict(base, posId="2", pos="0"),
                               dict(base, posId="3", instId="BTC-USD-SWAP", pos="1", ccy="BTC")))
        self.assertEqual(exposure(rows), (200, None, ""))
        self.assertEqual((rows[0].side, rows[0].size), ("空", 2))
        lead = position(dict(instId=base["instId"], subPosId="11", posSide="short", subPos="1"), {})
        compared, hidden = compare([lead, position(dict(subPosId="12"), {})], rows)
        self.assertEqual((compared[-1][2:], hidden), ((1, 2, "双方可见"), 1))
        page.holdings.show_rows(rows)
        page.holdings.filter.setCurrentIndex(2)
        self.assertEqual(page.holdings.metrics[-1].text(), "2 USDT")
        order = dict(TRADE, sz="5", accFillSz="3", state="partially_filled")
        page.pending.show_rows(pending(client(order)))
        self.assertEqual(page.pending.visible_rows[0].remaining, 2)
        self.assertNotIn(",77", page.pending._csv().decode("utf-8-sig"))
        page.fills.show_rows(fills(client(TRADE, dict(SECOND, ordId="177"))))
        page.pages.setCurrentWidget(page.pending)
        page.pending.grid.selectRow(0)
        page.pending.related.click()
        self.assertIs(page.pages.currentWidget(), page.fills)
        self.assertEqual([r.order for r in page.fills.visible_rows], ["77"])
        page.mode.setCurrentIndex(1)
        self.assertFalse(any(r.rows or r.export.isEnabled() for r in page.reports.values()))
        self.assertIsNone(page.holdings.observed)

    def test_trend_retains_selection_and_resets_on_environment_change(self):
        page = self.page
        report = page.pnl
        a = dict(LEAD, nickName="PrivateAlias")
        b = dict(LEAD, uniqueCode="AbC0123456789XY2", nickName="Second", ccy="EUR")
        with patch("core.okx_review.time.time", return_value=1700000000):
            report.show_rows(relationships(client(a, b)))
        report.detail.click()
        report.trader.setCurrentIndex(1)
        report.show_rows(relationships(client(dict(b, copyTotalPnl="4.2"), a)))
        self.assertEqual(report.trader.currentData(), b["uniqueCode"])
        self.assertEqual(report.chart.unit, "EUR")
        self.assertEqual([v for _, v in report.chart._pts], [5.2, 4.2])
        report.search.setText("Private")
        self.assertEqual(report.chart.unit, "USDT")
        csv = report._csv().decode("utf-8-sig")
        self.assertNotIn("PrivateAlias", csv)
        self.assertNotIn(LEAD["uniqueCode"], csv)
        self.assertNotIn("EUR", csv)
        page.mode.setCurrentIndex(1)
        self.assertFalse(report.chart._pts or report.export.isEnabled())
        report.show_rows(relationships(client(a)))
        self.assertEqual(len(report.chart._pts), 1)

    def test_order_review_filter_and_csv(self):
        report = self.page.fills
        report.show_rows(fills(client(TRADE, dict(SECOND, fillSz="1", fillPx="1604"),
                                      dict(TRADE, billId="105", ordId="99"))))
        report.detail.click()
        self.assertEqual(report.grid.rowCount(), 2)
        report.search.setText("77")
        self.assertEqual(report.grid.rowCount(), 1)
        self.assertEqual(report.grid.item(0, 9).text(), "2")
        self.assertEqual(report.grid.item(0, 5).text(), "1,601")
        csv = report._csv().decode("utf-8-sig")
        self.assertIn(",4,1601,1.0,-0.050,USDT,2", csv)
        self.assertNotIn(",77,", csv)
        report.detail.click()
        self.assertEqual(report.grid.rowCount(), 2)
        report.reset(failed=True)
        self.assertFalse(report.export.isEnabled() or report.rows or report.groups)

    def test_no_implicit_query_and_no_old_account_results(self):
        page = self.page
        with patch.object(Thread, "start", Thread.run), patch("ui.okx_page.OkxClient") as factory:
            c = factory.return_value.__enter__.return_value
            c.request.return_value = [LEAD]
            page.pages.setCurrentIndex(3)
            factory.assert_not_called()
            page.pnl.refresh.click()
            self.app.processEvents()
            c.request.assert_called_once_with("current-lead-traders")
            self.assertEqual(page.pnl.metrics[0].text(), "5.2 USDT")
            page.pnl.search.setText("other")
            self.assertEqual(page.pnl.grid.rowCount(), 0)
            page.pnl.search.clear()
            page.pages.setCurrentIndex(5)
            c.request.return_value = [TRADE]
            page.refresh()
            page.tokens[0].setText("another")
            page.tokens[0].setText("example")
            self.app.processEvents()
            self.assertFalse(page.pnl.rows or page.fills.rows)
            page.refresh()
            self.app.processEvents()
            self.assertTrue(page.fills.grid.item(0, 0).text().endswith(".123"))
            page.mode.setCurrentIndex(1)
            self.assertFalse(page.fills.rows or any(t.text() for t in page.tokens))

    def test_public_notifications_exclude_baseline_and_failed_writes(self):
        page = self.page
        page.app = Mock()
        row = dict(subPosId="123", instId="BTC-USDT-SWAP", posSide="long",
                   openTime="1700000000123", closeTime="1700001000123")
        current = position(row, {})
        closed = position(row, {}, True)
        page.timer.start()
        page._finish("snapshot", ("abc", [current], [], {}), "")
        page._finish("snapshot", ("abc", [], [], {}), "")
        page.app._notify.assert_not_called()
        page._finish("snapshot", ("abc", [], [closed], {}), "")
        page._finish("snapshot", ("abc", [], [closed], {}), "")
        page._finish("write", None, "failed")
        page.app._notify.assert_called_once_with("OKX", "watch", "lead",
                                                  [("CLOSE", "BTC-USDT-SWAP", "LONG")])
        page._finish("write", True, "")
        page.app._notify.assert_called_with("OKX", "demo", "status", [("START", "", "")])

    def test_sound_only_on_new_fills_and_stop_on_navigation(self):
        page = self.page
        page.app = Mock()
        page.pages.setCurrentIndex(5)
        with patch.object(page, "_run"):
            page.fills.auto.click()
            self.assertTrue(page.account_timer.isActive())
            for dataset in ([TRADE], [], [TRADE], [TRADE, SECOND], [SECOND], [TRADE, SECOND]):
                page._finish("fills", fills(client(*dataset)), "")
            page.app._play_sound.assert_called_once_with()
            page.app._notify.assert_called_once_with("OKX", "demo", "orders",
                                                      [("SELL", "ETH-USDT-SWAP", "")])
            page.pages.setCurrentIndex(4)
            self.assertFalse(page.account_timer.isActive())
            page._finish("fills", None, "error")
            self.assertFalse(page.fills.rows)
