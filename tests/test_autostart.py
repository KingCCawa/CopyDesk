"""Exercise shortcut handling in an isolated folder without starting PowerShell."""
from importlib.util import find_spec
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import Mock, patch


@skipUnless(find_spec("PySide6"), "desktop dependencies not installed")
class ShortcutTests(TestCase):
    def setUp(self):
        import gui
        self.gui = gui
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        base = Path(directory.name)
        self.root = base / "O'Brien 的项目" / "CopyDesk"
        self.root.mkdir(parents=True)
        self.script = self.root / "gui.py"
        self.script.touch()
        self.link = base / "Startup" / "CopyDesk.lnk"
        self.enterContext(patch.multiple(gui, ROOT=self.root, STARTUP_LNK=self.link,
                                          sys=Mock(platform="win32"), _pythonw=Mock(return_value="pythonw.exe")))
        self.enterContext(patch.dict(os.environ, APPDATA=str(base), BINANCE_API_KEY="example"))
        self.run = self.enterContext(patch.object(gui.subprocess, "run"))

    def test_enable_verify_and_disable(self):
        def simulate(args, **kwargs):
            env = kwargs["env"]
            self.assertNotIn("BINANCE_API_KEY", env)
            self.assertNotIn(str(self.root), " ".join(args))
            self.assertEqual(env["COPYDESK_ARGS"], f'"{self.script}"')
            self.assertEqual(env["COPYDESK_DIR"], str(self.root))
            Path(env["COPYDESK_LINK"]).write_bytes(env["COPYDESK_ARGS"].encode("utf-16-le"))
            return subprocess.CompletedProcess(args, 0)

        self.run.side_effect = simulate
        self.assertEqual(self.gui.sync_autostart(True), "已开启")
        self.assertEqual(self.gui.ensure_autostart(), "")
        self.run.assert_called_once()
        self.assertEqual(self.gui.sync_autostart(False), "已关闭")
        self.assertFalse(self.link.exists())

    def test_preserve_unrelated_shortcut(self):
        self.link.parent.mkdir()
        self.link.write_bytes(b"unrelated")
        self.assertIn("已保留", self.gui.sync_autostart(True))
        self.gui.sync_autostart(False)
        self.assertEqual(self.link.read_bytes(), b"unrelated")
        self.run.assert_not_called()

    def test_failure_keeps_original_link_and_setting(self):
        self.link.parent.mkdir()
        original = str(self.script).encode("utf-16-le")
        self.link.write_bytes(original)
        self.run.return_value = subprocess.CompletedProcess([], 1, stderr="无法保存".encode())
        app = Mock(_config_writable=True, cfg={"autostart": False})
        data = {"autostart": True}
        self.assertIn("无法保存", self.gui.App._save_autostart(app, data))
        self.assertFalse(data["autostart"])
        app.cb_autostart.setChecked.assert_called_once_with(False)
        self.run.return_value = subprocess.CompletedProcess([], 0)
        self.assertIn("fail", self.gui.sync_autostart(True))
        self.run.side_effect = subprocess.TimeoutExpired("mock", 30)
        self.assertIn("超时", self.gui.sync_autostart(True))
        self.assertEqual(self.link.read_bytes(), original)

    def test_preview_does_not_change_startup_settings(self):
        app = Mock(_config_writable=False, cfg={"autostart": False})
        self.gui.App._save_autostart(app, {"autostart": True})
        self.run.assert_not_called()
        self.assertFalse(self.link.parent.exists())
