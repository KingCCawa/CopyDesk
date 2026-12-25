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
        app = gui.QApplication([])
        app.setStyle("Fusion")
        gui.ensure_local_files()
        with desktop.lock(desktop.DATA / "gui.lock"):
            ui = gui.App(enable_store=False)
            ui._offline = True
            ui.show()
            for button, page in ((ui.okx_button, ui.okx_page), (ui.binance_button, ui.binance_page)):
                button.click()
                app.processEvents()
                if ui.market_stack.currentWidget() is not page or ui.following:
                    raise RuntimeError("exchange switch failed")
            for expected in ("en", "zh"):
                ui.language_btn.click()
                app.processEvents()
                if ui.lang_box.currentData() != expected or ui.following:
                    raise RuntimeError("language switch failed")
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
