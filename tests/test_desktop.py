"""Offline regressions for trader selection and generated notification tones."""
from io import BytesIO
import os
from pathlib import Path
import plistlib
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import wave

from core import desktop
from core.targets import binance_id, okx_code
from ui import sounds


class DesktopTests(unittest.TestCase):
    def test_first_run_only_when_creating_a_fresh_profile(self):
        import gui
        with TemporaryDirectory() as folder:
            root = Path(folder)
            config = root / "gui-config.json"
            with patch.object(gui, "CONFIG_FILE", config), patch.object(gui, "ENV_FILE", root / ".env"):
                self.assertTrue(gui.ensure_local_files())
                data = config.read_bytes()
                self.assertFalse(gui.ensure_local_files())
                self.assertEqual(config.read_bytes(), data)
                config.unlink()
                (root / "state-old.db").touch()
                self.assertFalse(gui.ensure_local_files())
                self.assertTrue(config.exists())

    def test_binance_link_or_id(self):
        pid = "9990001112223334447"
        base = "https://www.binance.com/zh-CN/copy-trading/lead-details"
        for value in (pid, base + "/" + pid + "?ref=test", base + "?portfolioId=" + pid):
            self.assertEqual(binance_id(value), pid)
        for value in ("123", base + "/" + pid + "?portfolioId=12345678901",
                      base.replace("binance.com", "example.org") + "/" + pid):
            with self.assertRaises(ValueError):
                binance_id(value)

    def test_okx_link_or_code(self):
        base = "https://www.okx.com/zh-hans/copy-trading/account/"
        for code in ("aB12345678901234", "aB1234567890123456"):
            self.assertEqual(okx_code(" " + code + " "), code)
            self.assertEqual(okx_code(base + code + "?ref=test"), code)
        for url in (base + "short", base.replace("okx.com", "okx.com.example") + code,
                    base.replace("account", "news") + code):
            with self.assertRaises(ValueError):
                okx_code(url)

    @patch("api_feed.BinanceHttp")
    def test_public_directory(self, http):
        from api_feed import public_portfolios
        row = dict(leadPortfolioId="9990001112223334447", nickname="测试",
                   currentCopyCount=3, maxCopyCount=10)
        request = http.return_value.request
        response = request.return_value.__enter__.return_value
        response.json.return_value = {"code": "000000", "data": {"total": 25, "list": [row]}}
        self.assertEqual(public_portfolios(" 测试 ", 2), ([("测试", "3/10", row["leadPortfolioId"])], 25))
        query = request.call_args.kwargs["json"]
        self.assertEqual((query["nickname"], query["pageNumber"], query["pageSize"]), ("测试", 2, 20))
        response.json.return_value = {"code": "error"}
        with self.assertRaises(RuntimeError):
            public_portfolios()

    def test_distinct_wav_tones(self):
        samples = {sounds.render(name) for name in sounds.TONES}
        self.assertGreaterEqual(len(samples), 6)
        self.assertEqual(len(samples), len(sounds.TONES))
        for content in samples:
            with wave.open(BytesIO(content)) as stream:
                self.assertEqual(stream.getparams()[:3], (1, 2, 24000))
                self.assertGreater(stream.getnframes(), 2400)
                self.assertTrue(any(stream.readframes(stream.getnframes())))


class InstallerTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.enterContext(patch.object(Path, "home", return_value=self.home))
        self.enterContext(patch.object(desktop, "FROZEN", True))
        self.enterContext(patch.dict(os.environ, LOCALAPPDATA=str(self.home),
                                     XDG_CONFIG_HOME=str(self.home / "config"),
                                     XDG_DATA_HOME=str(self.home / "data")))

    def test_data_profiles(self):
        for name, folder in [("linux", "data/copydesk"), ("darwin", "Library/Application Support/CopyDesk"),
                             ("win32", "CopyDesk")]:
            with patch.object(desktop.sys, "platform", name):
                self.assertEqual(desktop.profile(), self.home / folder)
        with patch.object(desktop, "FROZEN", False):
            self.assertEqual(desktop.profile(), desktop.PROJECT)

    def test_exclusive_and_released(self):
        path = self.home / "gui.lock"
        with desktop.lock(path):
            with self.assertRaises(OSError):
                with desktop.lock(path):
                    self.fail("duplicate lock")
        with desktop.lock(path):
            pass

    @unittest.skipIf(os.name == "nt", "POSIX integration")
    def test_linux_login_toggle_and_foreign_entry(self):
        with patch.object(desktop.sys, "platform", "linux"), patch.object(
                desktop.sys, "executable", '/opt/Desk 50%/CopyDesk'):
            path, content = desktop.login_entry()
            self.assertIn(b'Exec="/opt/Desk 50%%/CopyDesk"', content)
            self.assertEqual(desktop.sync_login(True), "已开启")
            self.assertEqual(desktop.sync_login(True, check=True), "")
            self.assertEqual(desktop.sync_login(False), "已关闭")
            self.assertFalse(path.exists())
            path.write_bytes(b"foreign")
            for enabled in (True, False):
                self.assertIn("fail", desktop.sync_login(enabled))
                self.assertEqual(path.read_bytes(), b"foreign")

    def test_launch_agent(self):
        with patch.object(desktop.sys, "platform", "darwin"):
            path, content = desktop.login_entry()
            self.assertEqual(path.parent, self.home / "Library/LaunchAgents")
            self.assertEqual(plistlib.loads(content)["ProgramArguments"], [desktop.sys.executable])

    def test_external_players_do_not_inherit_account_keys(self):
        with patch.dict(os.environ, BINANCE_API_KEY="mock", OKX_SECRET="mock"):
            self.assertFalse({"BINANCE_API_KEY", "OKX_SECRET"} & desktop.system_env().keys())

    def test_windows_installed_target(self):
        import gui
        target = self.home / "CopyDesk.exe"
        target.touch()
        link = self.home / "CopyDesk.lnk"

        def shortcut(*args, env, **kwargs):
            self.assertEqual(env["COPYDESK_PYTHON"], str(target))
            self.assertEqual(env["COPYDESK_ARGS"], "")
            Path(env["COPYDESK_LINK"]).write_bytes(str(target).encode("utf-16-le"))
            return gui.subprocess.CompletedProcess(args, 0)

        with patch.object(gui.sys, "platform", "win32"), patch.object(gui.sys, "executable", str(target)), \
                patch.object(gui, "STARTUP_LNK", link), patch.dict(os.environ, APPDATA=str(self.home)), \
                patch.object(gui.subprocess, "run", side_effect=shortcut):
            self.assertEqual(gui.sync_autostart(True), "已开启")
            self.assertEqual(gui.ensure_autostart(), "")
            self.assertEqual(gui.sync_autostart(False), "已关闭")
