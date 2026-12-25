"""Read-only testnet checks with a fake clock and a fake HTTP transport."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import MagicMock, patch

import requests

import testnet_watch as monitor


class Clock:
    elapsed = 0.0

    def monotonic(self):
        return self.elapsed

    def time(self):
        return self.elapsed + 1700000000

    def sleep(self, seconds):
        self.elapsed += seconds


def response(body=None, status=200, headers=None):
    result = MagicMock()
    result.__enter__.return_value = result
    result.status_code = status
    result.headers = headers or {}
    result.json.return_value = body if body is not None else {"serverTime": 1700000000123}
    return result


class TestnetWatchTests(TestCase):
    def setUp(self):
        self.session = MagicMock()
        self.clock = Clock()
        self.stream = StringIO()

    def run_watch(self, **kwargs):
        code = monitor.watch(self.session, self.stream, clock=self.clock, **kwargs)
        return code, [json.loads(line) for line in self.stream.getvalue().splitlines()]

    def test_simulated_day_public_only(self):
        fresh = response()
        fresh.json.side_effect = lambda: {"serverTime": round(self.clock.time() * 1000)}
        self.session.get.return_value = fresh
        code, rows = self.run_watch()
        self.assertEqual((code, self.clock.elapsed, self.session.get.call_count), (0, 86400, 2880))
        self.assertEqual(rows[0]["mode"], "public_only")
        self.assertEqual(rows[-1]["successes"], 2880)
        self.assertTrue(rows[-1]["healthy"])
        for call in self.session.get.call_args_list:
            self.assertEqual(call.args, ("https://demo-fapi.binance.com/fapi/v1/time",))
            self.assertEqual(call.kwargs["headers"], {"Cache-Control": "no-cache, no-store"})
            self.assertIsNone(call.kwargs["params"])
            self.assertFalse(call.kwargs["allow_redirects"])
            self.assertTrue(call.kwargs["verify"])

    def test_account_reads_only_and_redacts_everything(self):
        self.session.get.side_effect = [response(), response(dict(
            positions=[{"symbol": "PRIVATE"}], assets=[], totalWalletBalance="1234.56"))]
        code, rows = self.run_watch(duration=1, credentials=("fake-key", "fake-secret"))
        self.assertEqual((code, rows[0]["mode"]), (0, "account_read"))
        public, private = self.session.get.call_args_list
        self.assertNotIn("X-MBX-APIKEY", public.kwargs["headers"])
        self.assertEqual(private.args, ("https://demo-fapi.binance.com/fapi/v3/account",))
        self.assertFalse(private.kwargs["allow_redirects"])
        self.assertEqual(private.kwargs["headers"], {"X-MBX-APIKEY": "fake-key"})
        self.assertEqual(private.kwargs["params"]["timestamp"], 1700000000123)
        for private_value in ("fake-key", "fake-secret", "1234.56", "PRIVATE",
                              private.kwargs["params"]["signature"]):
            self.assertNotIn(private_value, self.stream.getvalue())

    def test_connection_loss_retries_and_recovery_retains_failure(self):
        self.session.get.side_effect = [
            requests.Timeout("disclose-nothing"), requests.ConnectionError("fake-signature"),
            response({"serverTime": 1700000015000}), response({"serverTime": 1700000020000})]
        code, rows = self.run_watch(duration=25, interval=5)
        self.assertEqual(code, 1)
        self.assertEqual([r["status"] for r in rows[1:-1]], ["timeout", "network", "recovered", "ok"])
        self.assertEqual((rows[-1]["recoveries"], rows[-1]["missed"]), (1, 1))
        self.assertEqual(rows[-1]["longest_failure_streak"], 2)
        self.assertNotIn("disclose-nothing", self.stream.getvalue())
        self.assertNotIn("fake-signature", self.stream.getvalue())

    def test_rate_limit_respected(self):
        self.session.get.side_effect = [response(status=429, headers={"Retry-After": "90"}),
                                        response({"serverTime": 1700000090000})]
        code, rows = self.run_watch(duration=91, interval=10)
        self.assertEqual((code, len(rows), rows[-1]["recoveries"]), (1, 4, 1))
        self.assertEqual(rows[2]["utc"], "2023-11-14T22:14:50+00:00")

    def test_redirect_stops_without_account_call(self):
        self.session.get.return_value = response(status=302, headers={"Location": "https://example.org"})
        code, rows = self.run_watch(credentials=("unused", "unused"))
        self.assertEqual((code, self.session.get.call_count, rows[-1]["reason"]), (1, 1, "blocked"))

    def test_repeated_clock_does_not_count_as_a_healthy_sample(self):
        self.session.get.side_effect = [response(), response(), response({"serverTime": 1700000010000})]
        code, rows = self.run_watch(duration=15, interval=5)
        self.assertEqual(code, 1)
        self.assertEqual([r["status"] for r in rows[1:-1]], ["ok", "clock_stalled", "recovered"])
        self.assertFalse(rows[-1]["healthy"])

    def test_skewed_clock_blocks_private_read(self):
        self.session.get.side_effect = [response({"serverTime": 1699999000000}),
                                        response({"serverTime": 1700001000000})]
        code, rows = self.run_watch(duration=10, interval=5, credentials=("unused", "unused"))
        self.assertEqual(code, 1)
        self.assertEqual([r["status"] for r in rows[1:-1]], ["clock_skew", "clock_skew"])
        for call in self.session.get.call_args_list:
            self.assertTrue(call.args[0].endswith("/time"))

    def test_private_and_proxy_modes_are_mutually_exclusive(self):
        with (redirect_stderr(StringIO()), patch("testnet_watch.requests.Session") as make,
              patch("testnet_watch.requests.utils.get_environ_proxies", return_value={}) as proxies):
            with self.assertRaises(SystemExit):
                monitor.main(["--env-proxy", "--account"])
            proxies.assert_not_called()
            with self.assertRaises(SystemExit):
                monitor.main(["--env-proxy"])
            make.assert_not_called()

    def test_explicit_proxy_does_not_enable_netrc_or_report_proxy_url(self):
        with (TemporaryDirectory() as directory, patch("testnet_watch.requests.Session") as make,
              patch("testnet_watch.requests.utils.get_environ_proxies",
                    return_value={"https": "http://private-proxy.invalid:8888"}),
              patch.dict(os.environ, {"REQUESTS_CA_BUNDLE": __file__}, clear=True),
              redirect_stdout(StringIO())):
            report = Path(directory) / "example.jsonl"
            session = make.return_value.__enter__.return_value
            session.get.return_value = response(status=403)
            self.assertEqual(monitor.main(["--env-proxy", "--report", str(report)]), 1)
            self.assertFalse(session.trust_env)
            self.assertEqual(session.proxies, {"https": "http://private-proxy.invalid:8888"})
            self.assertEqual(session.get.call_args.kwargs["verify"], __file__)
            self.assertNotIn("private-proxy", report.read_text())
            self.assertNotIn(__file__, report.read_text())

    def test_ssl_failure_stays_a_failure(self):
        self.session.get.side_effect = requests.exceptions.SSLError("sensitive")
        code, rows = self.run_watch(duration=1)
        self.assertEqual((code, rows[1]["status"]), (1, "tls"))
        self.assertNotIn("sensitive", self.stream.getvalue())

    def test_no_silent_auth_downgrade_or_response_dump(self):
        self.session.get.side_effect = [response(), response({"msg": "sensitive"}, status=401)]
        code, rows = self.run_watch(credentials=("fake", "fake"))
        self.assertEqual((code, rows[-1]["attempts"], rows[-1]["successes"]), (1, 1, 0))
        self.assertNotIn("sensitive", self.stream.getvalue())

    def test_bad_success_payload_cannot_pass(self):
        self.session.get.side_effect = [response({"serverTime": False}),
                                        response(), response({"assets": [], "positions": [],
                                                              "totalWalletBalance": "NaN"})]
        code, rows = self.run_watch(duration=10, interval=5, credentials=("fake", "fake"))
        self.assertEqual((code, rows[-1]["failures"]), (1, 2))

    def test_interrupted_report_is_incomplete(self):
        self.session.get.side_effect = KeyboardInterrupt
        code, rows = self.run_watch()
        self.assertEqual((code, rows[-1]["reason"], rows[-1]["healthy"]), (130, "interrupted", False))

    def test_only_allowed_paths(self):
        for path in ("/fapi/v1/order", "/fapi/v3/account", "https://example.org/"):
            with self.assertRaises(ValueError):
                monitor._get(self.session, path)
        self.session.get.assert_not_called()

    def test_cli_ignores_production_keys_and_cannot_overwrite_report(self):
        with (TemporaryDirectory() as directory, patch("testnet_watch.requests.Session") as make,
              patch.dict(os.environ, {"BINANCE_API_KEY": "prod", "BINANCE_API_SECRET": "prod"}, clear=True),
              redirect_stdout(StringIO()), redirect_stderr(StringIO())):
            report = Path(directory) / "example.jsonl"
            args = ["--report", str(report), "--duration", "1"]
            with self.assertRaises(SystemExit):
                monitor.main(args + ["--account"])
            make.assert_not_called()
            session = make.return_value.__enter__.return_value
            session.get.return_value = response(status=403)
            self.assertEqual(monitor.main(args), 1)
            self.assertFalse(session.trust_env)
            before = report.read_bytes()
            self.assertEqual(monitor.main(args), 2)
            self.assertEqual(report.read_bytes(), before)
            self.assertNotIn(b"prod", before)
            session.get.assert_called_once()
