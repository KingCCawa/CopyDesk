"""No-network tests of the USD-M protective stop transport."""
from unittest import TestCase
from unittest.mock import Mock, call, patch

import requests

from vendor.chatdsn.binance import BinanceService

SYMBOL = "BTCUSDT"
CID = "stop_123456789012345678901234"
ALGO = "/fapi/v1/algoOrder"
DEMO = "https://demo-fapi.binance.com"


def filters():
    return {"symbols": [dict(symbol=SYMBOL, status="TRADING", filters=[
        dict(filterType="PRICE_FILTER", minPrice="0.1", maxPrice="500000", tickSize="0.1"),
        dict(filterType="LOT_SIZE", minQty=".001", maxQty="50", stepSize=".001"),
        dict(filterType="MARKET_LOT_SIZE", minQty=".002", maxQty="20", stepSize=".002")
    ])]}


def receipt(**changes):
    return dict(symbol=SYMBOL, clientAlgoId=CID, algoId=1234, algoStatus="NEW",
                orderType="STOP_MARKET", algoType="CONDITIONAL", workingType="MARK_PRICE",
                positionSide="BOTH", side="SELL", quantity="0.040", triggerPrice="61000.0",
                closePosition=False, reduceOnly=True) | changes


class ProtectiveTransportTests(TestCase):
    def setUp(self):
        with (patch("vendor.chatdsn.binance.BinanceHttp"),
              patch.object(BinanceService, "_sync_server_time")):
            self.api = BinanceService("example", "example")
        self.request = self.api._request = Mock()

    def submit(self, side="LONG", quantity=.04, price=61000):
        return self.api.place_protective_stop(SYMBOL, side, quantity, price, CID)

    def test_quantity_bounded_in_both_modes_and_directions(self):
        for dual in (False, True):
            for position, side in (("LONG", "SELL"), ("SHORT", "BUY")):
                with self.subTest(dual=dual, position=position):
                    self.request.reset_mock()
                    result = receipt(positionSide=position if dual else "BOTH", side=side,
                                     reduceOnly=not dual)
                    self.request.side_effect = [dict(dualSidePosition=dual), filters(), result]
                    self.assertIs(self.submit(position), result)
                    self.assertEqual(self.request.call_count, 3)
                    self.assertEqual(self.request.call_args_list[0],
                                     call("GET", "/fapi/v1/positionSide/dual", signed=True))
                    params = dict(algoType="CONDITIONAL", type="STOP_MARKET",
                                  workingType="MARK_PRICE", symbol=SYMBOL, side=side,
                                  quantity="0.04", triggerPrice="61000", clientAlgoId=CID)
                    if dual:
                        params["positionSide"] = position
                    else:
                        params["reduceOnly"] = "true"
                    self.request.assert_called_with("POST", ALGO, params, signed=True)

    def test_bad_market_data_never_falls_back_to_entry_price(self):
        for row in (None, dict(symbol=SYMBOL, markPrice="nan"), dict(symbol=SYMBOL, markPrice="0"),
                    dict(symbol=SYMBOL, markPrice="inf"), dict(symbol="ETHUSDT", markPrice="2")):
            self.request.return_value = row
            with self.assertRaises(ValueError):
                self.api.get_mark_price(SYMBOL)
        self.request.return_value = dict(symbol=SYMBOL, markPrice="67000.25")
        self.assertEqual(self.api.get_mark_price(SYMBOL), 67000.25)
        self.request.assert_called_with("GET", "/fapi/v1/premiumIndex", {"symbol": SYMBOL})

    def test_foreign_order_ids_cannot_be_used(self):
        for cid in ("", "copy_entry", "exit_123", "stop_", "stop_ a", "stop_" + "x" * 32):
            with self.assertRaises(ValueError):
                self.api.query_protective_stop(SYMBOL, cid)
            with self.assertRaises(ValueError):
                self.api.cancel_protective_stop(SYMBOL, cid)
            with self.assertRaises(ValueError):
                self.api.place_protective_stop(SYMBOL, "LONG", .04, 61000, cid)
        self.request.assert_not_called()

    def test_no_write_on_ambiguous_mode_or_missing_limits(self):
        self.api._dual_side = False
        for args in ([None], [{"dualSidePosition": "false"}], [TimeoutError()],
                     [{"dualSidePosition": False}, None],
                     [{"dualSidePosition": True}, {"symbols": []}]):
            self.request.side_effect = args
            with self.assertRaises(ValueError):
                self.submit()
        self.assertTrue(all(c.args[0] == "GET" for c in self.request.call_args_list))

    def test_no_rounding_or_unbounded_quantities(self):
        for kwargs in ({"quantity": .001}, {"quantity": .003}, {"quantity": 21},
                       {"quantity": float("nan")}, {"price": 61000.01}, {"price": 0},
                       {"side": "BOTH"}, {"quantity": -1}, {"price": float("inf")}):
            self.request.side_effect = [{"dualSidePosition": False}, filters()]
            with self.assertRaises(ValueError):
                self.submit(**kwargs)
        self.assertTrue(all(c.args[0] == "GET" for c in self.request.call_args_list))

    def test_unconfirmed_response_never_resubmitted(self):
        for result in (None, TimeoutError(), ValueError(), {"code": -1007},
                       receipt(clientAlgoId="stop_other"), receipt(symbol="OTHER"),
                       receipt(reduceOnly=False), receipt(side="BUY"), receipt(closePosition=True),
                       receipt(workingType="CONTRACT_PRICE"), receipt(quantity=".042"),
                       receipt(triggerPrice="60000"), receipt(orderType="TAKE_PROFIT")):
            self.request.reset_mock()
            self.request.side_effect = [dict(dualSidePosition=False), filters(), result]
            self.assertIsNone(self.submit())
            self.assertEqual(sum(c.args[0] == "POST" for c in self.request.call_args_list), 1)

    def test_cancel_only_a_matching_untriggered_stop(self):
        for result in (None, receipt(symbol="OTHER"), receipt(clientAlgoId="stop_other"),
                       receipt(actualOrderId=732), receipt(algoStatus="FINISHED"),
                       receipt(reduceOnly=False), receipt(closePosition=True),
                       receipt(orderType="TAKE_PROFIT"), receipt(quantity="nan")):
            self.request.reset_mock()
            self.request.return_value = result
            self.assertIsNone(self.api.cancel_protective_stop(SYMBOL, CID))
            self.request.assert_called_once_with("GET", ALGO, {"clientAlgoId": CID}, signed=True)
        result = dict(code="200", clientAlgoId=CID, algoId=1234)
        self.request.side_effect = [receipt(), result]
        self.assertIs(self.api.cancel_protective_stop(SYMBOL, CID), result)
        self.request.assert_called_with("DELETE", ALGO, {"clientAlgoId": CID}, signed=True)

    def test_demo_host_http_attempts_and_rejection_status(self):
        self.assertEqual(self.api.base_url, DEMO)
        self.assertIsNone(self.api.get_api_restrictions())
        self.api.http.request.assert_not_called()
        self.assertEqual(self.api._retry_attempts("POST", ALGO, {}), 1)
        self.assertEqual(self.api._retry_attempts("DELETE", ALGO, {}), 1)
        del self.api._request
        for status, code, definitive in ((400, -2021, True), (500, -2021, False), (400, -1007, False)):
            response = Mock(status_code=status)
            response.raise_for_status.side_effect = requests.HTTPError(response=response)
            response.json.return_value = {"code": code}
            self.api.http.request.return_value = response
            with self.assertLogs("vendor.chatdsn.binance", level="ERROR"):
                result = self.api._request("POST", ALGO, {}, signed=True)
            self.assertEqual(result, {"code": code} if definitive else None)
            args, kwargs = self.api.http.request.call_args
            self.assertEqual(args, ("POST", DEMO + ALGO))
            self.assertFalse(kwargs["allow_redirects"])
            self.assertEqual(kwargs["attempts"], 1)

    def test_orphan_needs_two_explicit_misses_and_empty_open_orders(self):
        missing = dict(code=-2013)
        for results in ([None], [dict(code=-2015)], [missing, None], [missing, [receipt()]],
                        [missing, [], receipt()], [missing, [], None]):
            self.request.side_effect = results
            self.assertFalse(self.api.confirm_stop_absent(SYMBOL, CID))
        self.request.side_effect = [missing, [], missing]
        self.assertTrue(self.api.confirm_stop_absent(SYMBOL, CID))
        self.request.assert_any_call("GET", "/fapi/v1/openAlgoOrders", {"symbol": SYMBOL}, signed=True)
        self.assertTrue(all(c.args[0] == "GET" for c in self.request.call_args_list))
