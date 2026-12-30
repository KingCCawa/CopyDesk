"""Exercise source updates on disposable folders, including lock and rollback paths."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from core import desktop, source_update
from theme_qss import DARK, LIGHT


class SourceUpdate(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / "跟单 CopyDesk"
        self.root.mkdir()
        self.zip = self.root.parent / "source.zip"
        with ZipFile(self.zip, "w") as z:
            z.comment = b"a" * 40
            z.writestr("core/version.py", 'VERSION = "1.0.0"')
            for name in ("gui.py", "theme_qss.py", "copy_engine.py", "start-gui.bat"):
                z.writestr(name, "new")
                (self.root / name).write_bytes(b"old")
            z.writestr("desktop/icon.svg", "mark")

    def run_update(self):
        source_update.update(self.root, self.zip)

    def test_theme_artwork_is_installed_without_copying_arbitrary_photos(self):
        with ZipFile(self.zip, "a") as archive:
            archive.writestr("desktop/star-sea.jpg", b"panorama")
            archive.writestr("desktop/extra.jpg", b"unrelated")
        self.run_update()
        self.assertEqual((self.root / "desktop/star-sea.jpg").read_bytes(), b"panorama")
        self.assertFalse((self.root / "desktop/extra.jpg").exists())

    def test_website_content_cannot_be_installed_as_desktop_source(self):
        with ZipFile(self.zip, "a") as archive:
            archive.writestr("site/README.md", "Web project only")
        with self.assertRaisesRegex(ValueError, "Unexpected distribution path site/README.md"):
            self.run_update()
        self.assertFalse((self.root / "site").exists())
        self.assertEqual((self.root / "gui.py").read_bytes(), b"old")
        self.assertFalse(list(self.root.parent.glob("CopyDesk-backup-*")))

    def test_keeps_state_and_backs_up_only_replaced_files(self):
        kept = [".env", "state.db", "state-x.db-wal", "gui-config.json", "notifications.dat", "paper-trials.json",
                "paper-trials.json.sample.bak", "logs/app.log"]
        for name in kept:
            dest = self.root / name
            dest.parent.mkdir(exist_ok=True)
            dest.write_bytes(b"private")
        self.run_update()
        self.run_update()
        backups = list(self.root.parent.glob("CopyDesk-backup-*"))
        self.assertEqual(len(backups), 1)
        self.assertEqual((backups[0] / "gui.py").read_bytes(), b"old")
        self.assertEqual((self.root / "start-gui.bat").read_bytes(), b"new")
        for name in kept:
            self.assertEqual((self.root / name).read_bytes(), b"private")
            self.assertFalse((backups[0] / name).exists())

    def test_lock_and_newer_versions(self):
        with desktop.lock(self.root / "gui.lock"), self.assertRaises(OSError):
            self.run_update()
        (self.root / "core").mkdir()
        (self.root / "core/version.py").write_bytes(b'VERSION = "1.0.1"')
        with self.assertRaises(ValueError):
            self.run_update()
        self.assertEqual((self.root / "gui.py").read_bytes(), b"old")

    def test_rollback(self):
        replace = Path.replace

        def fail(src, dest):
            if dest.name == "theme_qss.py":
                raise PermissionError("simulated busy file")
            return replace(src, dest)

        with patch.object(Path, "replace", fail), self.assertRaises(PermissionError):
            self.run_update()
        self.assertEqual((self.root / "gui.py").read_bytes(), b"old")
        self.assertFalse((self.root / "core/version.py").exists())

    def test_git_does_not_overlay(self):
        (self.root / ".git").mkdir()
        with patch.object(source_update, "fast_forward") as advance:
            self.run_update()
            advance.assert_called_once_with(self.root, "a"*40)
        self.assertEqual((self.root / "gui.py").read_bytes(), b"old")

    def test_traversal(self):
        with ZipFile(self.zip, "a") as z:
            z.writestr("core/../../oops.py", "bad")
        with self.assertRaises(ValueError):
            self.run_update()
        self.assertFalse((self.root.parent / "oops.py").exists())


class Palette(unittest.TestCase):
    def test_readability(self):
        def lum(rgb):
            def convert(v):
                return v/12.92 if v <= .04045 else ((v+.055)/1.055)**2.4
            return sum(w*convert(v/255) for w, v in zip((.2126, .7152, .0722), bytes.fromhex(rgb[1:])))
        self.assertEqual(DARK["ACCENT"], LIGHT["ACCENT"])
        for palette in (DARK, LIGHT):
            for fg, bg in [(k, "PANEL") for k in ("INK", "WARN", "BAD", "MUTED", "FAINT")] + [
                ("INK", "SEL_BG"), ("ON_DANGER", "DANGER"), ("ON_ACCENT", "ACCENT")]:
                low, high = sorted((lum(palette[fg]), lum(palette[bg])))
                self.assertGreaterEqual((high+.05)/(low+.05), 4.5, (fg, bg))
