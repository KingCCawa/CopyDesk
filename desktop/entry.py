"""Frozen application entry point, including a network-free package check."""
import logging
import os
from pathlib import Path
import sys
import tempfile

from core import desktop


def smoke():
    import socket

    def blocked(*args, **kwargs):
        raise OSError("network disabled in smoke test")

    socket.socket.connect = socket.getaddrinfo = blocked
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    with tempfile.TemporaryDirectory(prefix="copydesk-smoke-") as tmp:
        desktop.DATA = Path(tmp)
        import gui
        from ui.seascape import _panorama
        app = gui.QApplication([])
        if _panorama().isNull():
            raise RuntimeError("Missing or unreadable Star Sea artwork")
        app.setStyle("Fusion")
        gui.ensure_local_files()
        with desktop.lock(desktop.DATA / "gui.lock"):
            ui = gui.App(enable_store=False)
            ui._offline = True
            if ui.windowIcon().isNull() or ui.brand_mark.pixmap().isNull():
                raise RuntimeError("CopyDesk icon missing")
            ui.show()
            for button, page in ((ui.okx_button, ui.okx_page), (ui.binance_button, ui.binance_page)):
                button.click()
                app.processEvents()
                if ui.market_stack.currentWidget() is not page or ui.following:
                    raise RuntimeError("exchange switch failed")
            for index in (3, 4, 5, 0):
                ui.okx_page.navigation.items[index].click()
                if ui.okx_page.pages.currentIndex() != index or ui.okx_page.busy:
                    raise RuntimeError("report navigation triggered a request or failed")
            form = ui.okx_page.form
            form.mode.setCurrentIndex(1)
            if form.presets.isHidden() or not form.fixed.isHidden() or ui.okx_page.start.isEnabled():
                raise RuntimeError("OKX setup did not switch safely")
            if ui.multiplier_box.currentData() != 1 or form.presets.count() != 100:
                raise RuntimeError("copy multiplier defaults or presets unavailable")
            ui.multiplier_box.setCurrentIndex(0)
            form.presets.setCurrentIndex(0)
            if ui.multiplier_box.currentData() != 0.1 or form.ratio.text() != "0.1":
                raise RuntimeError("fractional copy sizing unavailable")
            ui.help_btn.click()
            app.processEvents()
            for expected in ("en", "zh"):
                ui.language_btn.click()
                app.processEvents()
                if ui.lang_box.currentData() != expected or ui.following:
                    raise RuntimeError("language switch failed")
                for index in range(ui.guide.tabs.count()):
                    ui.guide.tabs.setCurrentIndex(index)
                    app.processEvents()
                    if ui.guide.preview.image.isNull() or ui.guide.english != (expected == "en"):
                        raise RuntimeError("packaged guide unavailable")
            ui.guide.close()
            if not ui.close():
                raise RuntimeError("window failed to close")
            logging.shutdown()


if __name__ == "__main__":
    if os.name == "posix":
        os.umask(0o077)
    if sys.argv[1:] == ["--smoke-test"]:
        smoke()
    else:
        import gui
        gui.main()
