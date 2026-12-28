from dataclasses import replace
import json
from unittest import TestCase
from unittest.mock import Mock, patch

from copy_engine import _fill
from simulation.trial import Trade, Trial, snapshot, weekly_attribution


class TrialTests(TestCase):
    def setUp(self):
        self.start = 1800000000
        self.t = Trial("88888888888888888", 1000, self.start)
        self.f = replace(_fill("OPEN", "2027-01-15 16:00:01", 100, 10),
                         order_ms=(self.start+1)*1000)
        self.close = replace(self.f, action="CLOSE", price=110, qty=4,
                             order_ms=(self.start+2)*1000)

    def update(self, *events, balance=10000):
        self.t.update(events, balance, "Demo", self.start+100)
        return self.t.replay({"BTCUSDT": 120})

    def test_weekly_attribution_by_side_and_time(self):
        now = self.start
        edge = now - 7 * 86400
        close = Trade(edge, "BTCUSDT", "LONG", "CLOSE", 1, 100, 6.)
        trades = [close, replace(close, time=edge - 1), replace(close, time=now + 1),
                  replace(close, time=now, pnl=-2.), replace(close, pnl=0.),
                  replace(close, action="OPEN", pnl=None),
                  replace(close, side="SHORT", pnl=-9.), replace(close, symbol="ETHUSDT", pnl=1.)]
        short, long, other = weekly_attribution(trades, now)
        self.assertEqual((short.side, short.realized, short.wins), ("SHORT", -9., 0))
        self.assertEqual((long.closes, long.wins, long.profit, long.loss, long.realized), (3, 1, 6., -2., 4.))
        self.assertEqual((other.symbol, other.realized), ("ETHUSDT", 1.))

    def test_unsynced_restore_keeps_gap(self):
        self.t.gap = True
        self.assertTrue(Trial.restore(self.t.dump()).gap)

    def test_same_prices_partial_exit_and_mark(self):
        r = self.update(self.close, self.f)
        self.assertEqual([x.price for x in r.trades], [100, 110])
        self.assertEqual([x.quantity for x in r.trades], [1, .4])
        self.assertAlmostEqual(r.realized, 4)
        self.assertAlmostEqual(r.floating, 12)
        self.assertAlmostEqual(r.total, 16)
        self.assertIsNone(self.t.replay({}).total)
        self.assertIsNone(self.t.replay({"BTCUSDT": float("nan")}).total)

    def test_realized_balance_is_independent_of_unrealized_and_unmatched_exits(self):
        self.assertEqual(self.update(self.f).balance_points(self.t), [])
        result = self.update(self.close)
        self.assertEqual(result.balance_points(self.t), [(self.start, 1000), (self.start+2, 1004),
                                                          (self.start+100, 1004)])
        self.assertEqual(self.t.replay({}).balance_points(self.t), result.balance_points(self.t))
        loss = replace(self.close, order_ms=(self.start+10)*1000, price=90, qty=7)
        result = self.update(loss)
        self.assertEqual(result.unmatched, 1)
        self.assertEqual(result.balance_points(self.t)[-2:], [(self.start+10, 998), (self.start+100, 998)])

    def test_partial_updates_and_rolling_window(self):
        self.update(self.f, self.close)
        r = self.update(self.close, balance=5000)
        self.assertEqual(self.t.basis, 10000)
        self.assertEqual(len(r.trades), 2)
        self.assertAlmostEqual(self.update(replace(self.close, qty=8, price=112)).realized, 9.6)
        self.assertEqual(self.update(self.close).trades[-1].quantity, .8)
        self.assertTrue(self.t.gap)

    def test_late_revision_cannot_reverse_realized_pnl_even_after_restart(self):
        newer = replace(self.close, updated_ms=(self.start+10)*1000, price=112)
        stale = replace(self.close, updated_ms=(self.start+3)*1000, price=91)
        self.assertAlmostEqual(self.update(self.f, newer).realized, 4.8)
        self.t = Trial.restore(json.loads(self.t.encoded()))
        self.assertAlmostEqual(self.update(stale).realized, 4.8)
        self.assertTrue(self.t.gap)
        latest = replace(newer, updated_ms=(self.start+20)*1000, price=119)
        self.assertAlmostEqual(self.update(latest).realized, 7.6)

    def test_same_millisecond_bucket_retains_most_recent_revision_time(self):
        early = replace(self.close, updated_ms=(self.start+4)*1000)
        late = replace(self.close, updated_ms=(self.start+8)*1000, price=120)
        self.assertAlmostEqual(self.update(self.f, late, early).realized, 12.)
        self.assertAlmostEqual(self.update(replace(early, qty=8, price=80)).realized, 12.)

    def test_separate_directions_and_oversize_exit(self):
        r = self.update(self.f, replace(self.f, side="SHORT"),
                        replace(self.close, side="SHORT", qty=12))
        self.assertEqual(r.unmatched, 1)
        self.assertAlmostEqual(r.realized, -10)
        self.assertAlmostEqual(r.drawdown, .01)
        self.assertEqual(len(r.positions), 1)
        self.assertEqual(r.positions[0][1], "LONG")
        self.assertEqual(r.total, 10)

    def test_start_cutoff_and_recent_mode(self):
        historical = replace(self.f, order_ms=(self.start-1)*1000)
        r = self.update(historical, self.close)
        self.assertFalse(r.trades)
        self.assertEqual(r.unmatched, 1)
        self.assertFalse(self.t.gap)
        self.t = Trial(self.t.pid, 1000, self.start, recent=True)
        self.assertEqual(self.update(historical, self.close).realized, 4)

    def test_average_entry_and_exact_flat(self):
        extra = replace(self.f, price=120, order_ms=self.f.order_ms+1)
        r = self.update(self.f, extra, replace(self.close, price=113, qty=20))
        self.assertFalse(r.positions)
        self.assertEqual(r.total, 6)
        self.assertEqual(self.t.replay({}).total, 6)

    def test_roundtrip_and_limits(self):
        r = self.update(self.f, self.close)
        restored = Trial.restore(json.loads(json.dumps(self.t.dump())))
        self.assertEqual(restored.replay({"BTCUSDT": 120}), r)
        with patch("simulation.trial.MAX_EVENTS", 2), self.assertRaises(OverflowError):
            self.update(replace(self.f, symbol="ETHUSDT"))
        self.assertEqual(self.t.history, restored.history)

    def test_invalid_batch_leaves_previous_state(self):
        with self.assertRaises(ValueError):
            self.update(self.f, balance=0)
        self.update(self.f)
        before = self.t.dump()
        with self.assertRaises(ValueError):
            self.update(self.close, replace(self.f, price=float("nan")))
        self.assertEqual(before, self.t.dump())

    def test_encoded_history_changes_only_after_accepted_update(self):
        self.update(self.f)
        cached = self.t.encoded()
        self.assertIs(self.t.encoded(), cached)
        with self.assertRaises(ValueError):
            self.update(replace(self.f, price=0))
        self.assertIs(self.t.encoded(), cached)
        self.update(self.close)
        self.assertNotEqual(self.t.encoded(), cached)
        self.assertEqual(Trial.restore(json.loads(self.t.encoded())).dump(), self.t.dump())
        self.assertNotIn("_encoded", self.t.dump())

    def test_inconsistent_history_never_silently_drops_rows(self):
        self.update(self.f)
        data = self.t.dump()
        for changes in (dict(last=0), dict(events=data["events"] * 2), dict(gap="false"),
                        dict(events=None), dict(events=[dict(data["events"][0], order_ms=self.start*1000-1)])):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                Trial.restore(dict(data, **changes))

    def test_restarted_trader_uses_fixed_basis_during_detail_outage(self):
        self.update(self.f)
        restored = Trial.restore(self.t.dump())
        known, fresh = Mock(), Mock()
        known.fills.return_value = [self.f, self.close]
        fresh.detail.side_effect = TimeoutError()
        with patch("api_feed.LeadApi", side_effect=[known, fresh]), \
                patch("api_feed.mark_prices", return_value={"BTCUSDT": 120}) as mark:
            data, prices = snapshot([restored.pid, "999999999999"], {restored.pid})
        known.detail.assert_not_called()
        fresh.fills.assert_not_called()
        mark.assert_called_once_with(ttl=0)
        self.assertEqual(list(data), [restored.pid])
        restored.update(*data[restored.pid], self.start+200)
        self.assertEqual((restored.basis, restored.name), (10000, "Demo"))
        self.assertAlmostEqual(restored.replay(prices).total, 16)

    def test_public_failure_isolated(self):
        api = Mock()
        api.detail.return_value = dict(marginBalance="10000", nickname="Demo")
        api.fills.return_value = [self.f]
        with patch("api_feed.LeadApi", side_effect=[OSError(), api]), \
                patch("api_feed.mark_prices", side_effect=TimeoutError()):
            records, marks = snapshot(("999999999999", self.t.pid))
        self.assertEqual(records, {self.t.pid: ([self.f], 10000, "Demo")})
        self.assertFalse(marks)
        api.fills.assert_called_once_with(rows=500, aggregate=False)
