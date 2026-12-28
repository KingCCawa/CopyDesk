from unittest import TestCase
from unittest.mock import Mock, patch
from network import github_star as github


class StarTests(TestCase):
    def setUp(self):
        self.http = Mock()
        self.http.get.return_value.headers = {}
        self.cancel = Mock()
        self.cancel.is_set.return_value = False
        self.cancel.wait.return_value = False
        self.notify = Mock()
        self.begin = dict(verification_uri=github.DEVICE_URL, user_code="DEMO-CODE",
                          device_code="sample", expires_in=300, interval=6)

    def verify(self, *responses):
        def response(data):
            r = Mock(status_code=200, headers={})
            r.json.return_value = data
            return r
        self.http.post.side_effect = [response(self.begin), *map(response, responses)]
        return github._authorize(self.http, "public-id", self.notify, self.cancel)

    def test_pending_and_rate_limit_then_verified(self):
        self.http.get.return_value.status_code = 204
        status = self.verify(dict(error="authorization_pending"), dict(error="slow_down", interval=14),
                             dict(access_token="fake"))
        self.assertEqual(status, "verified")
        self.assertEqual([c.args[0] for c in self.cancel.wait.call_args_list], [6, 6, 14])
        self.notify.assert_called_once_with("DEMO-CODE")
        self.http.get.assert_called_once()
        check = self.http.get.call_args
        self.assertEqual(check.args[0], "https://api.github.com/user/starred/KingCCawa/CopyDesk")
        self.assertEqual(check.kwargs["headers"]["Authorization"], "Bearer fake")
        self.assertFalse(check.kwargs["allow_redirects"])
        self.assertFalse(self.http.put.called or self.http.delete.called)

    def test_decline_cancel_and_expiry(self):
        self.assertEqual(self.verify(dict(error="access_denied")), "denied")
        self.assertEqual(self.verify(dict(error="expired_token")), "expired")
        self.cancel.wait.return_value = True
        self.assertEqual(self.verify(), "cancelled")
        self.http.get.assert_not_called()

    def test_only_204_grants_access(self):
        for code, status in ((404, "missing"), (403, "permission"), (200, "error"), (302, "error")):
            self.http.get.return_value.status_code = code
            self.assertEqual(self.verify(dict(access_token="fake")), status)
        self.assertEqual(self.verify({}), "error")

    def test_cancel_before_device_and_before_star_check(self):
        self.cancel.is_set.return_value = True
        self.assertEqual(self.verify(), "cancelled")
        self.http.post.assert_not_called()
        self.notify.assert_not_called()
        self.cancel.is_set.return_value = False

        def token():
            self.cancel.is_set.return_value = True
            return {"access_token": "demo"}
        response = Mock(status_code=200)
        response.json.side_effect = [self.begin, token()]
        self.http.post.side_effect = [response, response]
        self.assertEqual(github._authorize(self.http, "id", self.notify, self.cancel), "cancelled")
        self.http.get.assert_not_called()

    def test_expired_token_denied_permission_and_throttling_are_distinct(self):
        self.http.get.return_value.status_code = 401
        self.assertEqual(self.verify(dict(access_token="demo")), "invalid_token")
        self.http.get.return_value.status_code = 403
        self.http.get.return_value.headers = {"X-RateLimit-Remaining": "0"}
        self.assertEqual(self.verify(dict(access_token="demo")), "rate_limit")
        self.http.get.return_value.status_code = 429
        self.assertEqual(self.verify(dict(access_token="demo")), "rate_limit")
        self.assertEqual(self.http.get.call_count, 3)
        self.assertEqual(self.verify(dict(error="device_flow_disabled")), "disabled")
        self.begin["expires_in"] = 0
        self.notify.reset_mock()
        self.assertEqual(self.verify(), "expired")
        self.notify.assert_not_called()

    def test_no_success_when_cancelled_during_check(self):
        def cancel(*args, **kwargs):
            self.cancel.is_set.return_value = True
            return Mock(status_code=204, headers={})
        self.http.get.side_effect = cancel
        self.assertEqual(self.verify(dict(access_token="demo")), "cancelled")

    def test_transient_retries_never_repeat_authorization(self):
        self.http.get.side_effect = [github.requests.Timeout(), Mock(status_code=503, headers={}),
                                     Mock(status_code=204, headers={})]
        self.assertEqual(self.verify(dict(access_token="demo")), "verified")
        self.assertEqual(self.http.post.call_count, 2)
        self.assertEqual(self.http.get.call_count, 3)
        self.assertEqual([c.args[0] for c in self.cancel.wait.call_args_list], [6, 1, 2])
        self.notify.assert_called_once_with("DEMO-CODE")

    def test_retry_limits_and_cancellation(self):
        self.http.get.side_effect = github.requests.ConnectionError()
        self.assertEqual(self.verify(dict(access_token="demo")), "network")
        self.assertEqual(self.http.get.call_count, 3)
        self.cancel.wait.side_effect = [False, True]
        self.assertEqual(self.verify(dict(access_token="demo")), "cancelled")
        self.assertEqual(self.http.get.call_count, 4)
        self.http.post.side_effect = github.requests.exceptions.SSLError()
        self.assertEqual(github._authorize(self.http, "id", self.notify, self.cancel), "error")

    def test_poll_backoff_and_expiry_with_mock_clock(self):
        def response(data):
            r = Mock(status_code=200, headers={})
            r.json.return_value = data
            return r
        now = [0.]
        def wait(seconds):
            now[0] += seconds
            return False
        self.cancel.wait.side_effect = wait
        with patch.object(github.time, "monotonic", side_effect=lambda: now[0]):
            self.http.post.side_effect = [response(self.begin), github.requests.Timeout(),
                                         response({"error": "slow_down"}), response({"access_token": "demo"})]
            self.http.get.return_value.status_code = 204
            self.assertEqual(github._authorize(self.http, "id", self.notify, self.cancel), "verified")
            self.assertEqual(now[0], 6 + 6 + 11)
            self.begin["expires_in"] = 7
            self.http.post.side_effect = [response(self.begin), github.requests.Timeout()]
            self.assertEqual(github._authorize(self.http, "id", self.notify, self.cancel), "expired")
            self.http.get.assert_called_once()

    def test_disabled_at_device_request_and_non_success_bodies(self):
        for code, body, expected in (
                (200, {"error": "device_flow_disabled"}, "disabled"),
                (400, {"error": "device_flow_disabled"}, "disabled"),
                (403, {"error": "access_denied"}, "denied"),
                (400, self.begin, "error"), (200, [], "error")):
            response = Mock(status_code=code)
            response.json.return_value = body
            self.http.post.return_value = response
            self.assertEqual(github._authorize(self.http, "id", self.notify, self.cancel), expected)
        self.http.get.assert_not_called()
        self.notify.assert_not_called()

    def test_no_redirect_or_missing_client(self):
        self.begin["verification_uri"] = "https://example.org"
        self.assertEqual(self.verify(), "error")
        self.notify.assert_not_called()
        with patch.object(github, "client_id", return_value=""), patch.object(github.requests, "Session") as session:
            self.assertEqual(github.verify(self.notify, self.cancel), "unconfigured")
            session.assert_not_called()

    @patch.object(github, "cli_path", return_value="/example/gh")
    @patch.object(github.subprocess, "run")
    def test_cli_uses_read_only_endpoint(self, run, path):
        for code, output, expected in (
                (0, b"HTTP/2.0 204 No Content\r\n", "verified"),
                (1, b"HTTP/2.0 404 Not Found\n", "missing"),
                (1, b"HTTP/2.0 204 No Content\n", "cli_error"),
                (0, b"HTTP/2.0 200 OK\n", "cli_error"),
                (1, b"HTTP/2.0 401 Unauthorized\n", "invalid_token"),
                (1, b"HTTP/2.0 403 Forbidden\r\nX-RateLimit-Remaining: 0\r\n", "rate_limit"),
                (1, b"HTTP/2.0 403 Forbidden\n", "permission"),
                (1, b"HTTP/2.0 429 Slow down\n", "rate_limit"),
                (1, b"", "cli_error")):
            run.return_value = Mock(returncode=code, stdout=output)
            self.assertEqual(github.cli_verify(), expected)
            self.assertEqual(run.call_args.args[0][1:], [
                "api", "--hostname", "github.com", "--method", "GET", "--include",
                "/user/starred/KingCCawa/CopyDesk"])


class DesktopClientTests(TestCase):
    def setUp(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from core import github_app
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.meta = github_app
        self.enterContext(patch.dict(github_app.os.environ, {github_app.CLIENT_ENV: ""}))
        self.enterContext(patch.object(github_app.sys, "_MEIPASS", str(self.root), create=True))
        self.enterContext(patch.object(github_app.sys, "frozen", True, create=True))

    def test_uses_bundled_public_id_or_explicit_override(self):
        args = []
        demo = "Iv1.0000000000000000"
        with patch.dict(self.meta.os.environ, {self.meta.CLIENT_ENV: demo}):
            self.meta.add_client_metadata(args, self.root)
        path = self.root / self.meta.CLIENT_FILE
        self.assertEqual(args, ["--add-data", f"{path}:."])
        self.assertEqual(path.read_bytes(), demo.encode())
        self.assertEqual(github.client_id(), demo)
        with patch.dict(self.meta.os.environ, {self.meta.CLIENT_ENV: "Iv1.1111111111111111"}):
            self.assertEqual(github.client_id(), "Iv1.1111111111111111")
        with patch.object(self.meta.sys, "frozen", False):
            self.assertEqual(github.client_id(), "")

    def test_no_device_setup_does_not_write_metadata(self):
        args = []
        self.meta.add_client_metadata(args, self.root)
        self.assertFalse(args)
        self.assertFalse(list(self.root.iterdir()))
        self.assertEqual(github.client_id(), "")

    def test_bad_build_values_fail_without_echoing_input(self):
        for bad in ("12345678", "x" * 40, "mock_token_only", "firstline\\nsecondline"):
            with patch.dict(self.meta.os.environ, {self.meta.CLIENT_ENV: bad}):
                with self.assertRaises(ValueError) as exc:
                    self.meta.add_client_metadata([], self.root)
                self.assertNotIn(bad, str(exc.exception))
                self.assertEqual(github.client_id(), "")
        self.assertFalse(list(self.root.iterdir()))
