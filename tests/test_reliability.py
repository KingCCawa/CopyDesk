"""Run with python -m unittest discover. No external API access."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from copy_engine import _fill, _make
from network import routes
from network.stream import UserStream, connect_stream
from risk.limits import Limits
from state_store import StateStore
from net import BinanceHttp
import better_executor
from chatdsn.binance import BinanceService


class Trading(unittest.TestCase):
    def setUp(self):
        self.first = _fill("OPEN", "2026-11-13 14:00:00")
        self.second = _fill("OPEN", "2026-11-13 14:02:00")
        self.close = _fill("CLOSE", "2026-11-13 14:03:00")
        self.sym = self.first.symbol

    def test_lost_response_and_restart(self):
        with tempfile.TemporaryDirectory() as temp:
            store = StateStore(Path(temp) / "tmp.db")
            try:
                e, m = _make(False, store=store)
                e.needs_baseline = False
                e.rule.rebalance = True
                place = m.place_limit_order
                def lost(*a, **kw):
                    place(*a, **kw)
                    return None
                m.place_limit_order = lost
                e.process([self.first])
                self.assertAlmostEqual(m.positions[self.sym], .05)
                cid = e.journal.active[self.sym]["cid"]
                recovered, _ = _make(False, store=store, broker=m)
                self.assertIn(self.sym, recovered.journal.active)
                m.query_order = Mock(return_value={"clientOrderId": cid, "status": "FILLED",
                                                   "executedQty": "0.05"})
                recovered.recover_entries()
                self.assertAlmostEqual(recovered.filled_of(self.sym, "LONG"), .05)
                self.assertFalse(recovered.journal.active)
                self.assertEqual(len([c for c in m.calls if c[0] == "LIMIT"]), 1)
            finally:
                store.close()

    def test_pretrade_loss_freeze(self):
        e, m = _make(True)
        e.margin_budget, e.liq_guard_pct, e.realized_loss = 100, 90, 91
        e.process([self.first])
        self.assertTrue(e.risk_locked)
        self.assertFalse(m.open_orders)

    def test_cancel_retry_survives_restart(self):
        with tempfile.TemporaryDirectory() as temp:
            store = StateStore(Path(temp) / "tmp.db")
            try:
                e, m = _make(True, store=store)
                e.needs_baseline = False
                e.process([self.first])
                with patch.object(m, "cancel_order", return_value=False):
                    e.process([self.first, self.close])
                e2, _ = _make(True, store=store, broker=m)
                self.assertIn(self.sym, e2._cancel_retry)
                e2.process([])
                self.assertFalse(m.open_orders)
                self.assertFalse(e2._cancel_retry)
            finally:
                store.close()

    def test_false_cancel_never_replaces(self):
        e, m = _make(True)
        e.process([self.first])
        m.cancel_order = Mock(return_value=False)
        e.process([self.first, self.second])
        self.assertEqual(len(m.open_orders), 1)
        self.assertEqual(e.pending[self.sym].order_id, m.open_orders[0]["order_id"])

    def test_failure_not_flat(self):
        e, m = _make(False)
        e.process([self.first])
        get = m.get_positions
        service = BinanceService.__new__(BinanceService)
        service._request = Mock(return_value=None)
        m.get_positions = service.get_positions
        e.process([self.first, self.close])
        self.assertAlmostEqual(e.filled_of(self.sym, "LONG"), .05)
        self.assertNotIn(self.close.key, e.seen)
        m.get_positions = get
        e.process([self.first, self.close])
        self.assertFalse(m.positions)

    def test_partial_fill_timeout(self):
        e, m = _make(True)
        e.rule.rebalance = True
        e.process([self.first])
        m.positions[self.sym] = .02
        m.query_order = Mock(return_value={"status":"CANCELED","executedQty":".02"})
        e.pending[self.sym].created_at -= 50000
        e.process([self.first])
        self.assertAlmostEqual(m.open_orders[0]["quantity"], .03)

    def test_cancel_unknown_stays_pending(self):
        e, m = _make(True)
        e.process([self.first])
        m.query_order = Mock(return_value=None)
        self.assertFalse(e.cancel_entry(self.sym)[0])
        self.assertIn(self.sym, e.pending)

    def test_guard_does_not_cancel_manual_orders(self):
        e, m = _make(False)
        e.process([self.first])
        m.auto_fill = False
        e.process([self.first, self.second])
        m.place_limit_order(self.sym, "BUY", .01, 100, client_order_id="manual")
        m.close_position = BinanceService.close_position.__get__(m)
        e.margin_budget, e.liq_guard_pct, e.realized_loss = 100, 90, 91
        self.assertEqual(e.guard_loss(), [self.sym])
        self.assertTrue(e.risk_locked)
        self.assertEqual([o["client_order_id"] for o in m.open_orders], ["manual"])
        m.match_orders({self.sym:67000})
        self.assertFalse(m.positions)
        self.assertFalse(e._open(self.second))

    def test_independent_monitor(self):
        from risk.monitor import Monitor
        e, m = _make(False)
        e.process([self.first])
        e.margin_budget, e.liq_guard_pct, e.realized_loss = 100, 90, 91
        owner = Mock(engine=e, broker=m, executor=e.executor, following=True,
                     _broker_sig=("testnet", "", ""), cfg={})
        monitor = Monitor(owner)
        monitor.check(False)
        self.assertFalse(m.positions)
        self.assertTrue(e.risk_locked)
        owner.events.put.assert_called_with(("risk_stop",))

    def test_no_new_entry_if_open_orders_unknown(self):
        e, m = _make(True)
        m.get_open_orders = Mock(return_value=None)
        e.process([self.first])
        self.assertFalse(m.open_orders)

    def test_ambiguous_live_position_is_not_closed(self):
        service = BinanceService.__new__(BinanceService)
        service.get_positions = Mock(return_value=[
            {"symbol": self.sym, "quantity": 1, "side": side} for side in ("LONG", "SHORT")])
        service.place_market_order = Mock()
        self.assertFalse(service.close_position(self.sym))
        service.place_market_order.assert_not_called()

    def test_limits(self):
        e, m = _make(True)
        e.limits = Limits(700, 2000, 20)
        e.process([self.first])
        self.assertLessEqual(sum(o["price"]*o["quantity"] for o in m.open_orders), 700)
        self.assertTrue(m.open_orders)
        self.assertEqual(e.limits.fit(e, self.sym, 10, 68000, []), 0)
        e.limits = Limits(leverage=5)
        self.assertEqual(e.limits.fit(e, self.sym, 10, 1, []), 0)


class Network(unittest.TestCase):
    def setUp(self):
        self.addCleanup(routes.configure, routes.current)

    def test_strict(self):
        routes.configure(routes.Route("custom", "socks5://127.0.0.1:20122"))
        http = BinanceHttp(mode="proxy_first")
        http._sync_route()
        self.assertEqual(http.proxied.proxies["https"], "socks5h://127.0.0.1:20122")
        self.assertEqual([http._pick(i)[1] for i in range(3)], ["proxy"]*3)
        routes.configure(routes.Route("direct"))
        http._sync_route()
        self.assertEqual([http._pick(i)[1] for i in range(3)], ["direct"]*3)

    def test_proxy_error_does_not_retry_directly(self):
        import requests
        routes.configure(routes.Route("custom", "http://127.0.0.1:20122"))
        http = BinanceHttp(mode="auto")
        http.proxied.request = Mock(side_effect=requests.ConnectionError("offline"))
        http.direct.request = Mock()
        with patch("net.time.sleep"), self.assertRaises(requests.ConnectionError):
            http.request("GET", "https://example.invalid", attempts=3)
        self.assertEqual(http.proxied.request.call_count, 3)
        http.direct.request.assert_not_called()

    def test_missing_system(self):
        with patch("network.routes.getproxies", return_value={}):
            with self.assertRaises(ValueError):
                routes.Route("system").resolve()

    def test_ws_uses_same_proxy(self):
        routes.configure(routes.Route("custom", "socks5://127.0.0.1:20122"))
        with patch("websocket.create_connection") as connect:
            connect_stream("wss://example.invalid")
            self.assertEqual(connect.call_args.kwargs["proxy_type"], "socks5h")
            self.assertEqual(connect.call_args.kwargs["http_proxy_port"], 20122)

    def test_ws_notify(self):
        notify = Mock()
        stream = UserStream(None, notify, Mock())
        stream.receive(json.dumps({"e": "ORDER_TRADE_UPDATE"}))
        notify.assert_called_once()
