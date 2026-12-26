"""Synthetic exchange responses only."""
from decimal import Decimal
import os
from threading import Thread
import unittest
from unittest.mock import Mock, patch

from core.okx import position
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
        for call, path in zip(req.call_args_list, ("copytrading/current-lead-traders?instType=SWAP",
                                                   "trade/fills?limit=100&instType=SWAP"), strict=True):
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

    def test_sound_only_on_new_fills_and_stop_on_navigation(self):
        page = self.page
        page.app = Mock()
        page.pages.setCurrentIndex(5)
        with patch.object(page, "_run"):
            page.fills.auto.click()
            self.assertTrue(page.account_timer.isActive())
            for dataset in ([TRADE], [TRADE], [TRADE, SECOND], [SECOND]):
                page._finish("fills", fills(client(*dataset)), "")
            page.app._play_sound.assert_called_once_with()
            page.pages.setCurrentIndex(4)
            self.assertFalse(page.account_timer.isActive())
            page._finish("fills", None, "error")
            self.assertFalse(page.fills.rows)
