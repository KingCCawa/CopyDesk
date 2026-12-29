"""Offline tests for monitoring, stale data and position comparisons."""
from queue import Queue
from time import monotonic
from unittest import TestCase
from unittest.mock import Mock, patch

from copy_engine import _make
from core.lead import LeadFeed
from core.reconciliation import compare_positions
from feed import Fill, Rule


class PositionComparison(TestCase):
    def setUp(self):
        self.key = ("BTCUSDT", "LONG")
        self.args = dict(totals={self.key: {"qty": 2, "notional": 2000}},
                         positions=[], book={}, pending=set(), unconfirmed=set(),
                         wallet=20000, equity=1000, steps={"BTCUSDT": (.1, .001)}, rule=Rule())

    def test_two_sides_stay_separate(self):
        self.args["positions"] = [
            {"symbol": "BTCUSDT", "side": "LONG", "quantity": .1},
            {"symbol": "BTCUSDT", "side": "SHORT", "quantity": -.3}]
        self.args["book"][self.key] = .1
        rows = {r.side: r for r in compare_positions(**self.args)}
        self.assertTrue(rows["LONG"].aligned)
        self.assertEqual(rows["SHORT"].actual, .3)
        self.assertEqual(rows["SHORT"].status, "账本外持仓")

    def test_reservations_are_not_counted_twice(self):
        self.args["book"][self.key] = .1
        self.args["pending"].add(self.key)
        row, = compare_positions(**self.args)
        self.assertEqual((row.gap, row.status), (0, "挂单中"))
        self.args["unconfirmed"].add(self.key)
        self.assertEqual(compare_positions(**self.args)[0].status, "待核实")

    def test_no_target_without_precision_or_wallet(self):
        for patch_args in ({"steps": {}}, {"wallet": 0}, {"equity": float("nan")}):
            row, = compare_positions(**(self.args | patch_args))
            self.assertIsNone(row.target)
            self.assertIsNone(row.gap)

    def test_manual_reduction_not_a_missing_entry(self):
        self.args["book"][self.key] = .1
        row, = compare_positions(**self.args)
        self.assertEqual((row.gap, row.status), (0, "持仓有差异"))

    def test_guard_checks_again_before_write(self):
        engine, broker = _make(True)
        fill = Fill(ts="2026-01-01 10:01:00", action="OPEN", side="LONG",
                    symbol="BTCUSDT", price=68000, qty=1, notional=68000)
        engine.entry_permitted = Mock(side_effect=[True, False])
        self.assertFalse(engine._open(fill))
        self.assertEqual(engine.entry_permitted.call_count, 2)
        self.assertFalse(engine.journal.active)
        self.assertFalse(engine.pending)
        self.assertFalse(broker.get_open_orders("BTCUSDT"))

    def test_opposite_side_blocks_an_entry(self):
        engine, broker = _make(True)
        fill = Fill(ts="2026-01-01 10:00:00", action="OPEN", side="LONG",
                    symbol="BTCUSDT", price=68000, qty=1, notional=68000)
        with patch.object(broker, "get_positions", return_value=[
                {"symbol": "BTCUSDT", "side": "LONG", "quantity": .001},
                {"symbol": "BTCUSDT", "side": "SHORT", "quantity": .01}]):
            self.assertFalse(engine._open(fill))
            self.assertFalse(engine.pending)


class FeedTests(TestCase):
    def setUp(self):
        lead = self.lead = LeadFeed()
        lead._api_pid = "123456789123"
        self.cfg = {"portfolio_id": lead._api_pid}
        lead.api = Mock()
        lead.api.detail.return_value = {"marginBalance": "1234"}
        lead.api.fills.return_value = []
        lead.events = Queue()
        lead._lead_perf_range = "30D"
        lead._invalidate_cache()

    def test_failure_does_not_renew_cache(self):
        self.lead._detail_cache = {"balance": 123}
        previous = self.lead._detail_ts = monotonic() - 90
        self.lead.api.detail.side_effect = TimeoutError()
        with self.assertRaises(TimeoutError):
            self.lead.fetch_events(self.cfg)
        self.assertEqual(self.lead._detail_ts, previous)
        self.lead.api.fills.assert_called_once()

    def test_new_entry_refreshes_recent_wallet_without_turning_balance_into_a_fill(self):
        self.lead.fetch_events(self.cfg)
        self.lead.api.detail.return_value = {"marginBalance": "600"}
        self.assertEqual(self.lead.fetch_events(self.cfg)[0], [])
        self.lead.api.fills.return_value = [Fill("2026-01-01 00:00:00", "OPEN", "LONG", "ETHUSDT", 3000, 1, 3000)]
        self.assertEqual(self.lead.fetch_events(self.cfg)[1]["balance"], 600)
        self.lead.fetch_events(self.cfg)
        self.assertEqual(self.lead.api.detail.call_count, 2)

    def test_non_finite_balance_rejected(self):
        for invalid in ["nan", "inf", "-12", "0", None]:
            self.lead.api.detail.return_value = {"marginBalance": invalid}
            with self.assertRaises(ValueError):
                self.lead.fetch_events(self.cfg)
        self.assertEqual(self.lead.api.fills.call_count, 5)

    def test_stats_failure_is_nonfatal(self):
        self.lead.api.performance.side_effect = TimeoutError()
        _, info = self.lead.fetch_events(self.cfg)
        self.assertEqual(info["balance"], 1234)
        self.lead.fetch_events(self.cfg)
        self.lead.api.detail.assert_called_once()
        self.assertEqual(self.lead.api.fills.call_count, 2)

    def test_public_monitor_retains_fills_on_detail_failure(self):
        cfg = dict(self.cfg, mode="watch")
        self.lead.fetch_events(cfg)
        old = self.lead._detail_ts = monotonic() - 90
        first = Fill("2026-01-01 00:00:00", "OPEN", "LONG", "ETHUSDT", 3000, 1, 3000)
        self.lead.api.fills.return_value = [first]
        self.lead.api.detail.side_effect = TimeoutError()
        fills, meta = self.lead.fetch_events(cfg)
        self.assertEqual(fills, [first])
        self.assertTrue(meta["balance_unavailable"])
        self.assertEqual(meta["balance"], 0.)
        self.assertEqual(len(meta["timing"]["new"]), 1)
        self.assertEqual(self.lead._detail_ts, old)
        for mode in ("live", "testnet"):
            with self.assertRaises(TimeoutError):
                self.lead.fetch_events(dict(cfg, mode=mode))
        self.lead.api.detail.side_effect = None
        _, meta = self.lead.fetch_events(cfg)
        self.assertFalse(meta["timing"]["new"])
        self.assertEqual(meta["balance"], 1234)

    def test_rejected_detail_does_not_consume_observation(self):
        self.lead.fetch_events(self.cfg)
        self.lead._invalidate_cache()
        self.lead.api.fills.return_value = [Fill("2026-01-01 00:00:00", "OPEN", "LONG", "ETHUSDT", 3000, 1, 3000)]
        self.lead.api.detail.return_value = {"marginBalance": "NaN"}
        with self.assertRaises(ValueError):
            self.lead.fetch_events(self.cfg)
        self.lead.api.detail.return_value = {"marginBalance": 500}
        self.assertEqual(len(self.lead.fetch_events(self.cfg)[1]["timing"]["new"]), 1)

    def test_slow_response_is_discarded(self):
        with patch("core.lead.time.monotonic", side_effect=[1, 2, 65, 66, 67]):
            with self.assertRaises(ValueError):
                self.lead.fetch_events(self.cfg)


class TimingTests(TestCase):
    def test_public_order_clocks_are_distinct_and_not_recounted(self):
        from api_feed import LeadApi
        from core.timing import SignalClock, describe_observation
        record = dict(symbol="BTCUSDT", positionSide="LONG", side="BUY",
                      executedQty="1", avgPrice="60000", orderTime=1700000000000,
                      orderUpdateTime=1700000178000)
        records = [record, dict(record, orderTime=1700000000100, orderUpdateTime=1700000100000)]
        orders = LeadApi.aggregate(LeadApi.order_fills({"list": records}))
        self.assertEqual(len(orders), 1)
        clock = SignalClock()
        self.assertEqual(clock.observe([], 1700000170)["count"], 0)
        timing = clock.observe(orders, 1700000180)
        point = timing["points"][orders[0].key]
        self.assertEqual((point.order_age, point.update_age), (180, 2))
        self.assertIn("2.0 秒", describe_observation(point)[1])
        self.assertEqual(clock.observe(orders, 1700000190)["median"], 180)
        self.assertEqual(clock.observe(orders, 1700000195)["new"], [])
        self.assertEqual(SignalClock().observe(orders, 1700000180)["count"], 0)

    def test_monitor_restart_resets_first_seen_baseline(self):
        feed = LeadFeed()
        feed._api_pid = "123456789"
        generation = 1
        feed.api = Mock()
        feed.api.fills.return_value = []
        feed.api.detail.return_value = {"marginBalance": 10000}
        feed._invalidate_cache()
        cfg = {"portfolio_id": feed._api_pid}
        feed.fetch_events(cfg, generation=generation)
        feed.api.fills.return_value = [
            Fill("2026-01-01 00:00:00", "OPEN", "LONG", "ETHUSDT", 3000, 1, 3000,
                 order_ms=1700000000000)]
        self.assertEqual(feed.fetch_events(cfg, generation=generation)[1]["timing"]["count"], 1)
        generation += 1
        self.assertEqual(feed.fetch_events(cfg, generation=generation)[1]["timing"]["count"], 0)

    def test_next_poll_and_backoff(self):
        from core.timing import next_poll_wait
        self.assertEqual(next_poll_wait(5, 1, 0), 4)
        self.assertEqual(next_poll_wait(5, 8, 0), 5)
        self.assertEqual([next_poll_wait(5, 0, x) for x in (1, 2, 3, 8)], [5, 10, 20, 90])

    def test_account_stream_only_reads_own_positions_while_monitoring(self):
        from risk.monitor import Monitor
        from core.messages import AccountPositions, SessionKey
        from types import SimpleNamespace
        engine, broker = _make(False)
        owner = SimpleNamespace(engine=engine, broker=broker, executor=engine.executor,
                                _broker_sig=("live", "", ""), cfg={"user_stream": True},
                                following=False, running=Mock(), events=Queue(), runtime=Mock(),
                                _broker_epoch=4, _last_marks={}, rule=engine.rule,
                                _sim_ticks={})
        key = SessionKey(3, 1)
        owner.runtime.account_context.return_value = (key, "live")
        owner.running.is_set.return_value = True
        monitor = Monitor(owner)
        with patch.object(monitor, "update_stream") as update, patch.object(
                engine, "process") as process, patch.object(engine, "reconcile") as reconcile:
            monitor.check(True)
            update.assert_called_with(broker)
            event = owner.events.get_nowait()
            self.assertIsInstance(event, AccountPositions)
            self.assertEqual((event.key, event.broker_epoch), (key, 4))
            self.assertEqual(event.rows, [])
            process.assert_not_called()
            reconcile.assert_not_called()
            owner.runtime.account_context.return_value = (key, "watch")
            monitor.check(True)
            update.assert_called_with(None)
            self.assertTrue(owner.events.empty())
            owner.runtime.account_context.return_value = (key, "live")
            owner.running.is_set.return_value = False
            monitor.check(True)
            update.assert_called_with(None)
            self.assertTrue(owner.events.empty())


class EntryWindowTests(TestCase):
    def setUp(self):
        self.engine, self.broker = _make(False)
        self.engine.rule.signal_max_age_s = 240
        self.engine.rule.rebalance = True

    @staticmethod
    def fill(age, qty=1., action="OPEN"):
        from datetime import datetime, timedelta
        stamp = datetime.now() - timedelta(seconds=age)
        return Fill(stamp.strftime("%Y-%m-%d %H:%M:%S"), action, "LONG",
                    "BTCUSDT", 68000., qty, qty * 68000.)

    def test_historical_and_rebalance_reject_stale_open(self):
        self.engine.begin_following("12345")
        self.engine.process([self.fill(300)])
        self.engine.process([self.fill(300)])
        self.assertFalse(any(c[0] == "LIMIT" for c in self.broker.calls))
        self.assertTrue(self.engine.ledger)

    def test_fresh_addition_cannot_include_stale_size(self):
        old, new = self.fill(600, 10.), self.fill(180, .5)
        self.engine.process([old, new])
        reference, broker = _make(False)
        reference.process([new])
        self.assertTrue(broker.positions)
        self.assertEqual(self.broker.positions, broker.positions)

    def test_several_fresh_lots_in_one_response_place_one_order(self):
        self.engine, self.broker = _make(True)
        self.engine.rule.signal_max_age_s = 240
        self.engine.rule.rebalance = True
        fills = [self.fill(160), self.fill(120), self.fill(90)]
        self.engine.process(fills)
        self.engine.process(fills)
        self.assertEqual(len([c for c in self.broker.calls if c[0] == "LIMIT"]), 1)

    def test_fresh_gap_can_still_rebalance(self):
        order = self.fill(120)
        self.engine.process([order], follow=False)
        self.assertFalse(self.broker.positions)
        self.engine.process([order], follow=True)
        self.assertTrue(self.broker.positions)
        self.engine.process([order], follow=True)
        self.assertEqual(len([c for c in self.broker.calls if c[0] == "LIMIT"]), 1)

    def test_stale_close_still_exits(self):
        from datetime import datetime
        order = self.fill(180)
        self.engine.process([order])
        self.assertTrue(self.broker.positions)
        close = self.fill(90, action="CLOSE")
        with patch("copy_engine.time.time", return_value=datetime.now().timestamp()+300):
            self.engine.process([order, close])
        self.assertFalse(self.broker.positions)

    def test_expired_during_account_checks_is_not_submitted(self):
        order = self.fill(180)
        with patch("copy_engine.fresh", side_effect=(True, False)):
            self.assertFalse(self.engine._open(order))
        self.assertFalse(self.engine.journal.active)
        self.assertFalse(any(c[0] == "LIMIT" for c in self.broker.calls))

    def test_limit_range(self):
        from core.entry_window import parse_age_limit
        self.assertEqual(parse_age_limit("240"), 240)
        for value in ("1", "nan", None, "901", "2.5"):
            with self.assertRaises(ValueError):
                parse_age_limit(value)
