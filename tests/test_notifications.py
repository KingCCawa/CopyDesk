"""All destinations are synthetic. No network or user profile is used."""
from dataclasses import replace
import os
from pathlib import Path
import queue
import smtplib
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit

from core.notification_store import read_settings, save_settings
from core.notifications import Notifications, Receipt, message
from network.notifications import Settings, Rejected, deliver, hook_url, validate

CFG = Settings(enabled=("qq", "mail"), qq="mock-token", wechat="test-wechat",
               ding="https://oapi.dingtalk.com/robot/send?access_token=test-token",
               secret="mock-signing-secret",
               wecom="https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=test-key",
               host="smtp.example.org", user="copy@example.org", password="mock-password")


class Transports(unittest.TestCase):
    def test_store_and_remove(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "notifications.dat"
            self.assertEqual(read_settings(path), Settings())
            save_settings(path, CFG, True)
            if os.name == "nt":
                self.assertNotIn(CFG.password.encode(), path.read_bytes())
            else:
                self.assertEqual(path.stat().st_mode & 0o077, 0)
                path.chmod(0o644)
                with self.assertRaises(PermissionError):
                    read_settings(path)
                path.chmod(0o600)
            self.assertEqual(read_settings(path), CFG)
            with patch("core.notification_store.os.replace", side_effect=PermissionError):
                with self.assertRaises(PermissionError):
                    save_settings(path, Settings(), True)
            self.assertEqual(read_settings(path), CFG)
            self.assertEqual(list(path.parent.iterdir()), [path])
            path.write_bytes(b"{}")
            with self.assertRaises((OSError, ValueError)):
                read_settings(path)
            save_settings(path, CFG, False)
            self.assertFalse(path.exists())

    def test_invalid_fields(self):
        for ch, changes in [
            ("qq", dict(qq="")), ("wechat", dict(wechat="not a valid token")),
            ("ding", dict(ding=CFG.ding.replace("com/", "com.example.org/"))),
            ("ding", dict(ding=CFG.ding.replace("https:", "http:"))),
            ("wecom", dict(wecom=CFG.wecom + "&key=other")),
            ("mail", dict(user="a@example.org\nCc: secret@example.org")),
            ("mail", dict(host="smtp.example.org:465")), ("mail", dict(security="plain")),
            ("mail", dict(port="65536")), ("mail", dict(password="")),
        ]:
            with self.subTest(channel=ch), self.assertRaises(ValueError):
                validate(replace(CFG, **changes), ch)

    @patch("network.notifications.requests.Session")
    def test_http_channels_and_ack(self, session):
        http = session.return_value.__enter__.return_value
        response = http.post.return_value.__enter__.return_value
        response.status_code = 200
        for ch in ("qq", "wechat", "ding", "wecom"):
            relay = ch in ("qq", "wechat")
            response.json.return_value = {"code": 200} if relay else {"errcode": 0}
            deliver(CFG, ch, "CopyDesk\nTest")
            args, kw = http.post.call_args
            self.assertFalse(http.trust_env or kw["allow_redirects"])
            self.assertNotIn(CFG.password, repr(kw))
            if relay:
                self.assertEqual(args[0], "https://www.pushplus.plus/send")
                self.assertEqual(kw["json"]["channel"], ch)
                self.assertEqual(kw["json"]["token"], getattr(CFG, ch))
            else:
                self.assertEqual(kw["json"]["text"]["content"], "CopyDesk\nTest")
        for value in ({}, {"errcode": 123}, {"errcode": False}, None):
            response.json.return_value = value
            with self.assertRaises(Rejected):
                deliver(CFG, "wecom", "CopyDesk")
        response.status_code = 302
        with self.assertRaises(Rejected):
            deliver(CFG, "qq", "CopyDesk")

    @patch("network.notifications.time.time", return_value=123.456)
    def test_signature(self, _):
        url = hook_url(CFG, "ding")
        parsed = parse_qs(urlsplit(url).query)
        self.assertEqual(parsed["timestamp"], ["123456"])
        self.assertNotIn(CFG.secret, url)
        self.assertTrue(parsed["sign"][0])
        self.assertEqual(hook_url(replace(CFG, secret=""), "ding"), CFG.ding)

    @patch("network.notifications.smtplib.SMTP")
    @patch("network.notifications.smtplib.SMTP_SSL")
    def test_smtp_tls_before_login(self, secure, plain):
        for cls, cfg in ((secure, CFG), (plain, replace(CFG, security="STARTTLS", port="587",
                                                      recipient="alerts@example.org"))):
            smtp = cls.return_value.__enter__.return_value
            smtp.send_message.return_value = {}
            deliver(cfg, "mail", "CopyDesk\n操作")
            smtp.login.assert_called_once_with(cfg.user, cfg.password)
            msg = smtp.send_message.call_args.args[0]
            self.assertEqual(msg["To"], cfg.recipient or cfg.user)
            self.assertIn("操作", msg.get_content())
            self.assertNotIn(cfg.password, str(msg))
            if cls is plain:
                self.assertEqual(smtp.method_calls[0][0], "starttls")
            else:
                self.assertTrue(cls.call_args.kwargs["context"].check_hostname)
        smtp.reset_mock()
        smtp.starttls.side_effect = smtplib.SMTPNotSupportedError()
        with self.assertRaises(smtplib.SMTPNotSupportedError):
            deliver(cfg, "mail", "Test")
        smtp.login.assert_not_called()


class Routing(unittest.TestCase):
    def test_content(self):
        body = message("OKX", "watch", "lead", [("OPEN", "ETH-USDT-SWAP", "LONG"),
                       ("unknown", "TEST", ""), ("CLOSE", "private\nnote", "secret")], True)
        self.assertIn("ETH-USDT-SWAP · Open · Long", body)
        self.assertIn("not an account fill", body)
        for text in ("private", "TEST", "secret"):
            self.assertNotIn(text, body)
        self.assertFalse(message("Binance", "dry-run", "orders", [("ENTRY", "BTCUSDT", "")]))

    def test_isolated_channels_and_disable(self):
        out = queue.Queue()
        waiting = threading.Event()
        release = threading.Event()
        calls = []

        def send(cfg, ch, text):
            if ch == "qq":
                calls.append(text)
                waiting.set()
                release.wait(4)
            else:
                raise RuntimeError("secret response")

        service = Notifications(out.put, send=send)
        self.addCleanup(service.close)
        self.addCleanup(release.set)
        entries = [("OPEN", "BTCUSDT", "SHORT")]
        service.notify("Binance", "live", "lead", entries)
        service.configure(replace(CFG, topics=("lead",)))
        service.notify("Binance", "live", "orders", entries)
        self.assertFalse(service.queues)
        service.notify("Binance", "watch", "lead", entries)
        self.assertTrue(waiting.wait(2))
        failure = out.get(timeout=2)
        self.assertEqual(failure, Receipt("mail", "failed", 1, 0, "Binance", "lead"))
        self.assertTrue(service.remember(failure))
        self.assertEqual(service.history[0][1:], ("mail", "Binance", "lead", "failed"))
        service.test("qq", CFG, 42)
        service.configure(Settings())
        self.assertFalse(service.remember(failure))
        release.set()
        service.test("qq", CFG, 43)
        self.assertEqual(out.get(timeout=2), Receipt("qq", "accepted", 2, 43))
        self.assertEqual(len(calls), 2)
        self.assertNotIn("BTCUSDT", calls[1])

    def test_expiry_and_auth(self):
        out = queue.Queue()
        send = Mock(side_effect=smtplib.SMTPAuthenticationError(535, b"secret"))
        service = Notifications(out.put, send=send, clock=Mock(side_effect=[0, 121, 122, 123]))
        self.addCleanup(service.close)
        service.test("mail", CFG, 1)
        self.assertEqual(out.get(timeout=2), Receipt("mail", "expired", 0, 1))
        send.assert_not_called()
        service.test("mail", CFG, 2)
        self.assertEqual(out.get(timeout=2), Receipt("mail", "auth", 0, 2))

    def test_binance_signals_only_once_and_independent_of_sound(self):
        from gui import App
        ui = Mock()
        ui._announced = []
        ui.rule.signal_max_age_s = 0
        ui.cb_sound.isChecked.return_value = False
        meta = {"nickname": "private"}
        old = dict(ts="1", symbol="BTCUSDT", side="LONG", action="OPEN",
                   qty=10, notional=300, price=30)
        new = dict(old, ts="2", action="CLOSE")
        App._announce(ui, [old], meta, [], push=False)
        ui._notify.assert_not_called()
        App._announce(ui, [old, new, new], meta, [])
        App._announce(ui, [new], meta, [])
        ui._notify.assert_called_once_with("Binance", "watch", "lead",
                                           [("CLOSE", "BTCUSDT", "LONG")])
        ui._play_sound.assert_not_called()

    def test_engine_observer(self):
        from copy_engine import CopyEngine
        from ui.notifications import NotificationsMixin

        events = queue.Queue()
        app = NotificationsMixin()
        app.events = events
        app.notifications = Notifications(events.put, CFG, send=Mock())
        app._broker_sig = ("live", "account", "credential")
        engine = CopyEngine.__new__(CopyEngine)
        engine.actions = []
        engine._action_seq = 0
        engine.action_sink = app._queue_notice_action
        action = dict(type="CLOSE_FOLLOW", cancel_only=True, symbol="BTCUSDT", side="LONG", qty=987)
        engine._record(action)
        self.assertEqual(events.get_nowait(), ("notice_action", 0, "live", "orders",
                                              ("ENTRY_CANCELLED", "BTCUSDT", "LONG")))
        engine._record(dict(action, type="LIQ_GUARD"))
        self.assertEqual(events.get_nowait()[3], "risk")
        app._broker_sig = ("dry-run", "", "")
        engine._record(action)
        self.assertTrue(events.empty())
        engine.action_sink = Mock(side_effect=RuntimeError)
        self.assertIs(engine._record(action), action)
        self.assertEqual(len(engine.actions), 4)


class Preferences(unittest.TestCase):
    def test_upgrade_and_route_channels_independently(self):
        from PySide6.QtWidgets import QApplication, QPushButton
        from ui.notifications import NotificationDialog

        app = QApplication.instance() or QApplication([])
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "settings.dat"
            save_settings(path, replace(CFG, topics=("lead",)), True)
            service = Notifications(Mock(), read_settings(path), send=Mock())
            service._queue = Mock()
            dialog = NotificationDialog(None, service, path, True)
            self.addCleanup(dialog.close)
            dialog.tabs.setCurrentIndex(4)
            page = dialog.stack.currentWidget()
            next(b for b in page.findChildren(QPushButton) if b.text() in ("仅风控", "Risk only")).click()
            dialog.save_btn.click()
            service.configure(read_settings(path))
            self.assertEqual(service.settings.topics_for("mail"), ("risk",))
            self.assertEqual(service.settings.topics_for("qq"), ("lead",))
            for topic, action in (("lead", "OPEN"), ("orders", "ENTRY"), ("risk", "LIQ_GUARD")):
                service.notify("Binance", "live", topic, [(action, "BTCUSDT", "LONG")])
            self.assertEqual([c.args[0] for c in service._queue.call_args_list], ["qq", "mail"])

    def test_draft_switch_validation_test_and_save(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication, QLineEdit
        from ui.notifications import NotificationDialog

        app = QApplication.instance() or QApplication([])
        sent = Mock()
        out = queue.Queue()
        service = Notifications(out.put, send=sent)
        self.addCleanup(service.close)
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "settings.dat"
            dialog = NotificationDialog(None, service, path, True)
            self.addCleanup(dialog.close)
            dialog.enabled["qq"].click()
            dialog.tabs.setCurrentIndex(4)
            dialog.security.setCurrentIndex(1)
            self.assertEqual(dialog.fields["port"].text(), "587")
            dialog.save_btn.click()
            self.assertEqual(dialog.tabs.currentData(), "qq")
            self.assertFalse(path.exists())
            self.assertEqual(dialog.fields["qq"].echoMode(), QLineEdit.Password)
            dialog.fields["qq"].setText(CFG.qq)
            dialog.test_btn.click()
            receipt = out.get(timeout=2)
            dialog.receive(receipt)
            self.assertEqual(receipt.result, "accepted")
            self.assertFalse(service.settings.enabled or path.exists())
            self.assertEqual(sent.call_args.args[1], "qq")
            dialog.save_btn.click()
            self.assertEqual(read_settings(path).enabled, ("qq",))
            again = NotificationDialog(None, service, path, True)
            again.enabled["qq"].click()
            again.reject()
            self.assertEqual(service.settings.enabled, ("qq",))
            app.processEvents()
