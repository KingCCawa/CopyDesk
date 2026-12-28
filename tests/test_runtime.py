"""Deterministic scheduler tests: no Qt loop, network, sleeping or exchange keys."""
from collections import deque
from queue import Queue
from threading import Event, Lock
import unittest
from unittest.mock import Mock

from core.dispatch import ExecutionRunner
from core.messages import (AccountPositions, FetchDone, LeadBatch, RefreshRequested,
                           Snapshot, SyncFailure)
from core.runtime import TradingRuntime


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        self.jobs = deque()
        self.output = Queue()
        self.lock = Lock()
        self.shutdown = Event()
        self.fetch = Mock(return_value=(["fill"], {}))
        self.marks = Mock(return_value={"ETHUSDT": 2300})
        self.execute = Mock(return_value={"pid": "lead"})
        self.clock = Mock(return_value=100.)
        runner = ExecutionRunner(self.lock, self.marks, self.execute, self.clock)
        self.rt = TradingRuntime(fetch=self.fetch, runner=runner, publish=self.output.put,
                                 shutdown=self.shutdown, spawn=self.spawn, clock=self.clock)
        self.cfg = {"mode": "watch", "portfolio_id": "lead", "api_key": "private-example"}
        self.rt.configure(self.cfg)

    def spawn(self, name, target, *args):
        self.jobs.append((target, args))

    def run_job(self):
        target, args = self.jobs.popleft()
        target(*args)

    def batch(self, value):
        self.rt.accept(LeadBatch(self.rt.key, [value], {}))

    def drain(self):
        returned = []
        while not self.output.empty():
            result = self.rt.accept(self.output.get_nowait())
            if result is not None:
                returned.append(result)
        return returned

    def test_headless_cycle_is_scoped_and_public_read_gets_no_keys(self):
        self.assertTrue(self.rt.fetch_once())
        self.assertFalse(self.rt.fetch_once())
        self.cfg["portfolio_id"] = "changed"
        with self.assertRaises(TypeError):
            self.rt.config["mode"] = "live"
        self.run_job()
        self.fetch.assert_called_once_with({"mode": "watch", "portfolio_id": "lead"}, generation=0)
        self.assertNotIn("private-example", repr(self.output.queue))
        self.assertEqual(self.drain(), [])
        self.assertTrue(self.rt.engine_busy)
        self.assertFalse(self.rt.fetch_busy)
        self.run_job()
        self.assertEqual(self.drain(), [Snapshot(self.rt.key, {"pid": "lead"})])
        self.assertFalse(self.rt.engine_busy)
        self.assertFalse(self.lock.locked())

    def test_rebind_even_equal_config_rejects_all_old_payloads(self):
        key = self.rt.key
        self.rt.configure(dict(self.cfg))
        self.assertNotEqual(key, self.rt.key)
        for msg in (LeadBatch(key, [], {}), AccountPositions(key, 1, [], 0, {}),
                    Snapshot(key, {}), SyncFailure(key, "late")):
            self.assertIsNone(self.rt.accept(msg))
        self.assertFalse(self.jobs)

    def test_busy_coalesces_histories_but_preserves_account_events_and_refresh(self):
        for seq in (1, 2, 3):
            self.batch(seq)
        self.assertEqual(self.rt.dropped_batches, 1)
        for n in (2, 3):
            msg = AccountPositions(self.rt.key, n, [], 0, {})
            self.assertIs(self.rt.accept(msg), msg)
            self.assertIsNone(self.rt.accept(RefreshRequested()))
        self.run_job()
        first, done = self.output.get_nowait(), self.output.get_nowait()
        self.assertIs(self.rt.accept(first), first)
        self.assertIsNone(self.rt.accept(done))
        self.assertIsNone(self.rt.accept(done))  # duplicate completion cannot release the newer job
        self.assertTrue(self.rt.engine_busy)
        self.run_job()
        self.assertEqual([type(e) for e in self.drain()], [Snapshot, RefreshRequested])
        self.assertEqual([c.args[0] for c in self.execute.call_args_list], [[1], [3]])

    def test_old_result_waiting_in_queue_cannot_replace_new_session(self):
        self.batch(1)
        self.run_job()
        self.rt.stop()
        self.batch(2)
        self.assertEqual(self.drain(), [])
        self.assertTrue(self.rt.engine_busy)
        self.run_job()
        self.assertEqual(len(self.drain()), 1)

    def test_stop_while_waiting_for_lock_blocks_execution(self):
        self.marks.side_effect = lambda: self.rt.stop()
        self.batch(1)
        self.run_job()
        self.assertEqual(self.drain(), [])
        self.execute.assert_not_called()
        self.assertFalse(self.rt.engine_busy)

    def test_late_marks_are_discarded(self):
        self.clock.side_effect = [1., 1.1, 6.2]
        self.batch(1)
        self.run_job()
        self.assertEqual(self.execute.call_args.kwargs["marks"], {})

    def test_execution_error_releases_slot_and_refresh_is_deferred(self):
        self.execute.side_effect = ValueError("fixture")
        self.batch(1)
        self.rt.accept(RefreshRequested())
        self.run_job()
        self.assertEqual([type(event) for event in self.drain()], [SyncFailure, RefreshRequested])
        self.assertFalse(self.rt.engine_busy)

    def test_old_fetch_completion_cannot_release_another_job(self):
        self.fetch.side_effect = TimeoutError("offline")
        self.rt.fetch_once()
        self.run_job()
        failure, done = self.output.get_nowait(), self.output.get_nowait()
        self.assertIsInstance(failure, SyncFailure)
        self.assertIsInstance(done, FetchDone)
        self.rt.accept(done)
        self.assertTrue(self.rt.fetch_once())
        self.rt.accept(done)
        self.assertTrue(self.rt.fetch_busy)

    def test_rapid_restart_does_not_revive_old_poller(self):
        self.rt.start(5)
        _, (_, old_wake, _) = self.jobs[0]
        self.rt.stop()
        self.rt.start(5)
        self.assertTrue(old_wake.is_set())
        self.run_job()
        self.fetch.assert_not_called()
        self.fetch.side_effect = lambda *a, **kw: (self.rt.stop(), {})
        self.run_job()
        self.assertTrue(self.output.empty())

    def test_backoff_resets_after_success(self):
        self.rt.start(5)
        _, (_, wake, _) = self.jobs[0]
        wake.wait = Mock(side_effect=[False, False, True])
        self.fetch.side_effect = [TimeoutError(), TimeoutError(), ([], {})]
        self.run_job()
        self.assertEqual([c.args[0] for c in wake.wait.call_args_list], [5, 10, 5])
        self.assertEqual([type(e) for e in self.output.queue], [SyncFailure, SyncFailure, LeadBatch])
        self.rt.stop()

    def test_shutdown_discards_results_and_blocks_new_work(self):
        self.batch(1)
        self.shutdown.set()
        self.run_job()
        self.marks.assert_not_called()
        self.assertEqual(self.drain(), [])
        self.assertFalse(self.rt.start(5))
        self.assertFalse(self.rt.fetch_once())
        self.assertFalse(self.rt.engine_busy)
