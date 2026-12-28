"""Only records proven to belong to the retired memory broker may be archived."""
import json
from pathlib import Path
from queue import Queue
import sqlite3
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from copy_engine import PendingOrder, _make
from core.execution import ExecutionMixin
from state_store import StateStore


class ArchiveTests(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.app = app = ExecutionMixin()
        self.store = app.store = StateStore(Path(folder.name) / "state.db")
        self.addCleanup(self.store.close)
        app.engine, app.broker = _make(False)
        app.executor = app.engine.executor
        app.events = Queue()
        app._broker_sig = ("dry-run", "", "")
        order = PendingOrder("BTCUSDT", 1, "LONG", 1, 100, 2, 0, "synthetic")
        app.engine.pending[order.symbol] = order
        app.broker.open_orders = [dict(symbol=order.symbol, order_id=1)]
        app.broker.positions["ETHUSDT"] = 2
        app.engine.filled[("ETHUSDT", "LONG")] = 2
        self.store.upsert_pending(order)
        self.store.set_many({"broker_scope": "dry-run:", "filled_json": '{"ETHUSDT|LONG": 2}',
                             "sim_principal": "2000"})
        app._save_sim_broker()
        self.saved = self.store.get("sim_broker_json")
        self.pending = self.store.load_pending()

    def unchanged(self):
        self.assertEqual(self.store.load_pending(), self.pending)
        self.assertEqual(self.store.get("sim_broker_json"), self.saved)
        self.assertIsNone(self.store.get("archived_dry_run_v1"))
        self.assertTrue(self.app.engine.pending)
        self.assertEqual(self.app.broker.positions["ETHUSDT"], 2)

    def test_explicit_archive_only_and_history_intact(self):
        with patch.object(self.app.broker, "cancel_order", side_effect=AssertionError), \
                patch("chatdsn.binance.BinanceService", side_effect=AssertionError):
            self.assertFalse(self.app._switch_broker("testnet", dict(api_key="demo", api_secret="demo"),
                                                    ("testnet", "demo", "demo")))
            self.unchanged()
            self.assertTrue(self.app._archive_old_simulation())
            self.assertFalse(self.app._archive_old_simulation())
        archived = json.loads(self.store.get("archived_dry_run_v1"))
        self.assertEqual(archived["pending"], self.pending)
        self.assertEqual(archived["meta"]["sim_broker_json"], self.saved)
        self.assertEqual(self.store.get("sim_principal"), "2000")
        self.assertEqual(self.store.load_pending(), [])
        self.assertFalse(self.app.engine.pending or self.app.engine.filled or self.app.broker.positions)

    def test_account_or_unknown_scope_never_archived(self):
        for scope in ("", "live:sample", "testnet:sample", "dry-run:foreign"):
            self.store.set("broker_scope", scope)
            self.assertFalse(self.app._archive_old_simulation())
            self.assertFalse(self.store.archive_old_simulation({("BTCUSDT", "1")}))
            self.unchanged()
        self.store.set("broker_scope", "dry-run:")
        self.app.executor.binance = Mock()
        self.assertFalse(self.app._archive_old_simulation())
        self.unchanged()

    def test_reject_mismatched_local_orders_and_protected_entries(self):
        self.app.engine.journal.active["BTCUSDT"] = {"cid": "demo"}
        self.assertFalse(self.app._archive_old_simulation())
        self.app.engine.journal.active.clear()
        self.app.broker.open_orders[0]["order_id"] = 2
        self.assertFalse(self.app._archive_old_simulation())
        self.unchanged()
        self.app.broker.open_orders[0]["order_id"] = 1
        self.store.set("sim_broker_json", "{}")
        self.assertFalse(self.app._archive_old_simulation())
        self.assertEqual(self.store.load_pending(), self.pending)

    def test_duplicate_or_unidentified_local_orders_block_archive(self):
        order = self.app.broker.open_orders[0]
        self.app.broker.open_orders.append(dict(order))
        self.assertFalse(self.app._archive_old_simulation())
        self.unchanged()
        for bad in (0, -1, None, ""):
            self.assertFalse(self.store.archive_old_simulation({("BTCUSDT", str(bad))}))
        for bad in (None, {}, {"symbol": [], "order_id": 1}):
            self.store.set("sim_broker_json", json.dumps({"open_orders": [bad]}))
            self.assertFalse(self.store.archive_old_simulation({("BTCUSDT", "1")}))
        self.store.set("sim_broker_json", self.saved)
        self.unchanged()

    def test_rollback_preserves_database_and_runtime(self):
        self.store.db.execute("CREATE TRIGGER fail_meta BEFORE DELETE ON meta "
                              "BEGIN SELECT RAISE(ABORT,'mock failure'); END")
        with self.assertRaises(sqlite3.IntegrityError):
            self.app._archive_old_simulation()
        self.unchanged()

    def test_invalid_account_request_does_not_clear_orders(self):
        self.store.set("broker_scope", "")
        self.assertFalse(self.app._switch_broker("testnet", {}, ("testnet", "", "")))
        self.unchanged()
