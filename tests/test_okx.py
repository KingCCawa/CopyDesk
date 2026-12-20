"""Offline only. Run python -m unittest tests.test_okx in the project root."""
import base64
import hmac
import json
import os
import unittest
from decimal import Decimal
from unittest.mock import MagicMock, patch

from network.okx import Credentials, OkxClient, OkxError
from core.okx import (LeadMonitor, Plan, account_status, change_copy, lead_code,
                      position, positions)

CODE = "AbC0123456789XYZ"
INST = "BTC-USDT-SWAP"
ROW = dict(uniqueCode=CODE, instType="SWAP", subPosId="100", instId=INST,
           subPos="-4", posSide="net", markPx="50000", openAvgPx="50100")
SPECS = {INST: dict(ctVal="0.01", ctMult="1", ctValCcy="BTC", ctType="linear")}
LIMITS = dict(minCopyAmt="10", maxCopyAmt="100", maxCopyTotalAmt="1000")
PLAN = Plan(CODE, INST, "10", "30", "5")


class OkxTests(unittest.TestCase):
    def test_code(self):
        self.assertEqual(lead_code(CODE), CODE)
        self.assertEqual(lead_code("1"*18), "1"*18)
        for raw in ("1"*17, "1"*19, "中文"*8, "", CODE + "?"):
            with self.assertRaises(ValueError):
                lead_code(raw)

    def test_units(self):
        p = position(ROW, SPECS)
        self.assertEqual((p.side, p.contracts, p.units, p.notional),
                         ("空", 4, Decimal("0.04"), 2000))
        short = position(dict(ROW, posSide="short", subPos="4", closeAvgPx="49900"), SPECS, True)
        self.assertEqual((short.side, short.notional), ("空", 1996))
        self.assertIsNone(position(ROW, {}).units)
        self.assertIsNone(position(ROW, {INST: dict(SPECS[INST], ctType="inverse")}).units)

    def test_hidden(self):
        p = position(dict(ROW, subPos="", instId="", markPx="", openAvgPx=""), SPECS)
        self.assertEqual((p.side, p.contracts, p.notional, p.opened), ("—", None, None, None))

    def test_page_ownership_and_duplicates(self):
        c = MagicMock()
        c.request.return_value = [dict(ROW, uniqueCode=CODE.lower())]
        with self.assertRaises(OkxError):
            positions(c, CODE)
        c.request.return_value = [ROW, ROW]
        with self.assertRaises(OkxError):
            positions(c, CODE)

    @patch("core.okx.time.sleep")
    def test_pagination(self, _sleep):
        c = MagicMock()
        c.request.side_effect = [[dict(ROW, subPosId=str(i)) for i in range(200, 100, -1)], [ROW]]
        self.assertEqual(len(positions(c, CODE)), 101)
        self.assertEqual(c.request.call_args.kwargs["after"], "101")

    def test_snapshot(self):
        c = MagicMock()
        c.request.side_effect = [[ROW], [], [{"winRatio":"0.6"}], [dict(SPECS[INST], instId=INST)]]
        code, current, closed, stats = LeadMonitor().snapshot(c, CODE)
        self.assertEqual((code, current[0].units, closed, stats["winRatio"]),
                         (CODE, Decimal(".04"), [], "0.6"))

    def test_limits(self):
        for amt, total, loss in (("9", "30", "5"), ("10", "9", "5"), ("10", "30", "31"),
                                 ("10", "30", "0"), ("10", "1001", "1"), ("NaN", "30", "1")):
            with self.assertRaises(ValueError):
                Plan(CODE, INST, amt, total, loss).payload(LIMITS)
        with self.assertRaises(ValueError):
            Plan(CODE, "BTC-USD-SWAP", "10", "30", "5").payload(LIMITS)

    def test_start_stop(self):
        c = MagicMock()
        c.request.side_effect = [[], [LIMITS], [{"result": True}]]
        self.assertTrue(change_copy(c, CODE, PLAN))
        self.assertEqual(c.request.call_args.args[0], "first-copy-settings")
        self.assertEqual(c.request.call_args.kwargs["copyMgnMode"], "isolated")
        self.assertEqual(c.request.call_args.kwargs["slTotalAmt"], "5")
        c.request.side_effect = [[{"uniqueCode": CODE}], [{"copyState": "1"}], [{"result": True}]]
        self.assertFalse(change_copy(c, CODE, None))
        c.request.assert_called_with("stop-copy-trading", uniqueCode=CODE, subPosCloseType="manual_close")

    def test_stale_and_unknown(self):
        c = MagicMock()
        c.request.side_effect = [[{"uniqueCode": CODE}], [{"copyState": "1"}]]
        with self.assertRaises(OkxError):
            change_copy(c, CODE, PLAN)
        self.assertEqual(c.request.call_count, 2)
        c.reset_mock()
        c.request.side_effect = [[], [LIMITS], [{"result":"false"}]]
        with self.assertRaisesRegex(OkxError, "核实"):
            change_copy(c, CODE, PLAN)
        self.assertEqual(c.request.call_count, 3)

    @patch("network.okx.routes.Route.resolve", return_value=None)
    @patch("network.okx.requests.Session")
    def test_transport(self, session, _proxy):
        credentials = Credentials("fake-key", "fake-secret", "fake-phrase")
        req = session.return_value.request
        resp = req.return_value.__enter__.return_value
        resp.status_code = 200
        resp.json.return_value = {"code":"0", "data":[]}
        with OkxClient(credentials) as client:
            client.request("public-config")
            self.assertNotIn("OK-ACCESS-KEY", req.call_args.kwargs["headers"])
            for endpoint in ("copy-settings", "first-copy-settings"):
                client.request(endpoint, uniqueCode=CODE)
                args, kw = req.call_args
                headers = kw["headers"]
                self.assertFalse(kw["allow_redirects"])
                self.assertEqual(headers["x-simulated-trading"], "1")
                signed = headers["OK-ACCESS-TIMESTAMP"] + args[0] + args[1].split(".com")[1] + (kw["data"] or "")
                signature = base64.b64encode(hmac.digest(b"fake-secret", signed.encode(), "sha256")).decode()
                self.assertEqual(headers["OK-ACCESS-SIGN"], signature)
            self.assertEqual(json.loads(kw["data"])["instType"], "SWAP")
            resp.json.return_value = {"code":"50101", "msg":"fake-secret"}
            with self.assertRaises(OkxError) as caught:
                account_status(client, CODE)
            self.assertNotIn("fake-secret", str(caught.exception))
        with OkxClient() as client, self.assertRaises(OkxError):
            client.request("current-lead-traders")


class WindowTests(unittest.TestCase):
    def test_confirmation_and_expiry(self):
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
        from PySide6.QtWidgets import QApplication
        from ui.okx_page import OkxPage
        app = QApplication.instance() or QApplication([])
        page = OkxPage(None)
        page.code.setText(CODE)
        for field in page.tokens:
            field.setText("example")
        page.instruments.setText(INST)
        for field, amount in zip(page.amounts, ("10", "30", "5")):
            field.setText(amount)
        page._finish("check", (None, LIMITS), "")
        with (patch.object(page, "_run") as run,
              patch("ui.okx_page.QInputDialog.getText", return_value=(CODE.lower(), True)) as confirm):
            page.submit(True)
            confirm.assert_called_once()
            run.assert_not_called()
            page.verified = (page.verified[0] - 61, None, LIMITS)
            page.submit(True)
            confirm.assert_called_once()
            run.assert_not_called()
            self.assertFalse(page.start.isEnabled())
        page.mode.setCurrentIndex(1)
        self.assertTrue(all(not f.text() for f in page.tokens + page.amounts))
        page.shutdown()
        app.processEvents()

    def test_isolation(self):
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
        from PySide6.QtWidgets import QApplication
        from ui.okx_page import OkxPage
        app = QApplication.instance() or QApplication([])
        w = OkxPage(None)
        self.assertFalse(w.start.isEnabled())
        self.assertEqual(w.mode.currentData(), "demo")
        w.code.setText(CODE)
        w._finish("snapshot", (CODE, [position(ROW, SPECS)], [], {}), "")
        self.assertEqual(w.current.rowCount(), 1)
        w._finish("check", (None, LIMITS), "")
        self.assertTrue(w.start.isEnabled())
        w.tokens[0].setText("placeholder")
        self.assertFalse(w.start.isEnabled())
        w.code.setText(CODE.lower())
        self.assertEqual(w.current.rowCount(), 0)
        w.shutdown()
        self.assertFalse(w.tokens[0].text())
        app.processEvents()


if __name__ == "__main__":
    unittest.main()
