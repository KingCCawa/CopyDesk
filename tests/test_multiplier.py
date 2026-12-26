"""Size scaling and margin checks. No exchange connections."""
from dataclasses import replace
from unittest import TestCase
from unittest.mock import Mock

from copy_engine import _fill, _make
from core.okx import Plan
from core.sizing import exposure_preview, parse_multiplier, target_position
from feed import Rule
from risk.limits import Limits
from vendor.chatdsn.binance import BinanceService


class MultiplierTests(TestCase):
    def test_range_and_legacy_default(self):
        self.assertEqual(Rule().copy_multiplier, 1)
        for i in range(1, 101):
            value = i / 10
            self.assertEqual(parse_multiplier(str(value)), value)
            self.assertEqual(parse_multiplier(value), value)
        for value in (None, False, True, -1, 0, 0.09, 1.55, "1e1", "nan", 10.1, 11):
            with self.assertRaises(ValueError):
                parse_multiplier(value)

    def test_multiply_before_lot_floor_with_no_leverage_factor(self):
        for lev in (1, 2, 20):
            for side in ("LONG", "SHORT"):
                rule = Rule(leverage=lev, copy_multiplier=3)
                result = target_position(150, 1.5, side, 1000, 1, .01, .001, rule)
                self.assertEqual(result["target_qty"], .004)
                self.assertEqual(result["ratio"], .15)

    def test_tenths_are_exact_before_lot_rounding(self):
        snapshot = dict(wallet=1000, totals={"BTCUSDT": dict(qty=.2, notional=10000)})
        for i in range(1, 101):
            for lev in (10, 100):
                rule = Rule(leverage=lev, copy_multiplier=i/10)
                result = target_position(10000, .2, "LONG", 1000, 100, .1, .001, rule)
                self.assertEqual(result["target_qty"], i * 2 / 1000)
                gross, margin = exposure_preview(snapshot, 100, i/10, lev)
                self.assertAlmostEqual(gross, i)
                self.assertAlmostEqual(margin, i * 100 / lev)
        rule = Rule(copy_multiplier=0.1)
        self.assertEqual(target_position(500, .01, "LONG", 1000, 100, .1, .001, rule)["target_qty"], 0)

    def test_fractional_rebalance_and_close(self):
        engine, broker = _make(False)
        engine.rule.copy_multiplier = 0.4
        engine.rule.rebalance = True
        first = _fill("OPEN", "2026-12-01 12:00:00")
        half = _fill("CLOSE", "2026-12-01 12:00:01", qty=.75)
        engine.process([first])
        engine.process([first])
        self.assertAlmostEqual(broker.positions[first.symbol], .02)
        engine.process([first, half])
        self.assertAlmostEqual(broker.positions[first.symbol], .01)

    def test_preview_is_gross_not_net(self):
        data = dict(wallet=1000, totals={("BTCUSDT", "LONG"): dict(qty=2, notional=600),
                                        ("ETHUSDT", "SHORT"): dict(qty=3, notional=300)})
        self.assertEqual(exposure_preview(data, 100, 5, 2), (4.5, 225))
        self.assertIsNone(exposure_preview(dict(data, wallet=0), 100, 5, 2))

    def test_low_leverage_scales_down_and_preserves_margin_basis(self):
        for margin in ("CROSSED", "ISOLATED"):
            engine, broker = _make(True)
            engine.rule.margin_type = margin
            engine.rule.copy_multiplier = 10
            engine.rule.leverage = 1
            engine.margin_budget = 10000
            engine.process([_fill("OPEN", "2026-12-01 12:00:00")], marks={"BTCUSDT": 68000})
            order, = broker.open_orders
            self.assertEqual(order["quantity"], .147)
            self.assertEqual(engine.rule.my_equity, 10000)
            self.assertEqual(engine.margin_budget, 10000)
            self.assertEqual([c[2] for c in broker.calls if c[0] == "set_leverage"], [1])

    def test_two_entries_do_not_share_the_same_margin_twice(self):
        engine, broker = _make(True)
        engine.rule.copy_multiplier = 2
        engine.rule.leverage = 1
        engine.process([_fill("OPEN", "2026-12-01 12:00:00"),
                        _fill("OPEN", "2026-12-01 12:00:01", symbol="ETHUSDT")])
        self.assertEqual(len(broker.open_orders), 2)
        self.assertLessEqual(sum(o["quantity"] * o["price"] for o in broker.open_orders), 10000)
        self.assertLess(broker.open_orders[1]["quantity"], broker.open_orders[0]["quantity"])

    def test_partial_entry_reserves_only_remaining_quantity(self):
        engine, broker = _make(True)
        engine.rule.copy_multiplier = 2
        engine.rule.leverage = 1
        engine.process([_fill("OPEN", "2026-12-01 12:00:00")])
        order, = broker.open_orders
        order["executed"] = .03
        broker.positions["BTCUSDT"] = .03
        broker.entry["BTCUSDT"] = order["price"]
        fit = engine._fit_to_budget("ETHUSDT", "LONG", 100, 100)
        self.assertAlmostEqual(fit, (10000 - order["price"] * .1) / 100, delta=.001)

    def test_rebalance_does_not_repeat_or_scale_exit(self):
        engine, broker = _make(False)
        engine.rule.copy_multiplier = 4
        engine.rule.rebalance = True
        first = _fill("OPEN", "2026-12-01 12:00:00")
        half = _fill("CLOSE", "2026-12-01 12:00:01", qty=.75)
        engine.process([first])
        engine.process([first])
        self.assertAlmostEqual(broker.positions[first.symbol], .2)
        engine.process([first, half])
        self.assertAlmostEqual(broker.positions[first.symbol], .1)
        engine.process([first, half])
        self.assertAlmostEqual(broker.positions[first.symbol], .1)

    def test_chase_respects_current_capacity(self):
        engine, broker = _make(True)
        engine.rule.copy_multiplier = 10
        first = _fill("OPEN", "2026-12-01 12:00:00")
        engine.process([first])
        engine.rule.leverage = 1
        engine._live_marks = {first.symbol: 100000}
        self.assertTrue(engine.chase_entry(first.symbol)[0])
        self.assertLessEqual(broker.positions[first.symbol], .1)

    def test_live_balance_minimum_order_and_leverage_cap(self):
        engine, _ = _make(True)
        engine.rule.copy_multiplier = 10
        engine.rule.leverage = 2
        broker = engine.executor.binance = Mock(spec=BinanceService)
        broker.get_open_orders.return_value = []
        broker.get_mark_price.return_value = 120
        broker.entry_filters.return_value = (.05, .05, 200, 10)
        def fit(available):
            broker.get_balance.return_value = dict(available_balance=available)
            return engine._fit_to_budget("TESTUSDT", "LONG", 2, 100, [])
        self.assertEqual(fit(10), .15)
        for invalid in (0, 3, -1, None, float("nan"), float("inf")):
            self.assertEqual(fit(invalid), 0)
        engine.rule.margin_type = "ISOLATED"
        engine.margin_budget = 100
        engine.realized_loss = 97
        self.assertEqual(fit(100), 0)  # After losses the remainder is below min notional.
        engine.realized_loss = 0
        engine.limits = Limits(leverage=1)
        self.assertEqual(fit(100), 0)
        broker.set_leverage.assert_not_called()

    def test_real_lot_size_and_leverage_receipt(self):
        service = object.__new__(BinanceService)
        service._exchange_info = {"symbols": [dict(symbol="TEST", status="TRADING",
            quantityPrecision=5, filters=[
                dict(filterType="LOT_SIZE", minQty="0.05", stepSize="0.05", maxQty="1000"),
                dict(filterType="MARKET_LOT_SIZE", minQty="0.1", stepSize="0.1", maxQty="50"),
                dict(filterType="MIN_NOTIONAL", notional="5")])]}
        self.assertEqual(service.entry_filters("TEST"), (.05, .05, 1000, 5))
        self.assertEqual(service.entry_filters("TEST", market=True), (.1, .1, 50, 5))
        service._request = Mock(return_value=dict(symbol="TEST", leverage=5))
        self.assertFalse(service.set_leverage("TEST", 10))
        self.assertTrue(service.set_leverage("TEST", 5))

    def test_okx_caps_ratio_without_changing_fractional_values(self):
        limits = dict(minCopyAmt="10", maxCopyTotalAmt="1000", minCopyRatio="0.01", maxCopyRatio="100")
        plan = Plan("AbC0123456789XYZ", "BTC-USDT-SWAP", "10", "100", "20", mode="ratio_copy")
        self.assertEqual(plan.payload(limits)["copyRatio"], "10")
        self.assertEqual(replace(plan, amount="0.5").payload(limits)["copyRatio"], "0.5")
        self.assertEqual(replace(plan, amount="0.1").payload(limits)["copyRatio"], "0.1")
        legacy = replace(plan, amount="0.05")
        self.assertEqual(legacy.payload(limits, existing=True)["copyRatio"], "0.05")
        with self.assertRaises(ValueError):
            legacy.payload(limits)
        with self.assertRaises(ValueError):
            replace(plan, amount="0.1").payload(dict(limits, minCopyRatio="0.2"))
        with self.assertRaises(ValueError):
            replace(plan, amount="10.1").payload(limits)
        with self.assertRaises(ValueError):
            plan.payload(dict(limits, maxCopyRatio="5"))
