"""Regenerate the README and Binance guide views in an isolated Qt session."""
import os
from pathlib import Path
import random
import socket
import tempfile
import time
from unittest.mock import patch


def overview(window):
    rng = random.Random(86)
    values = [1000.]
    for target in (1006, 1003, 1010, 998, 1003, 1000, 1016, 1012, 1022, 1014, 1018, 1016, 1026.4):
        for remaining in range(18, 0, -1):
            noise = rng.uniform(-2.3, 2.3) if remaining > 1 else 0
            values.append(values[-1] + (target - values[-1]) / remaining + noise)
    now = time.time()
    curve = [dict(ts=now-(len(values)-1-i)*1800, equity=v, unreal=0, lead_wallet=51200)
             for i, v in enumerate(values)]
    curve[-1].update(equity=1022.4, unreal=4)
    window._lead_perf = dict(pnl=1200, roi=2.4)
    rows = [dict(symbol="BTCUSDT", side="LONG", qty=.01, entry=96500, mark=97100,
                 notional=971, unreal=6),
            dict(symbol="ETHUSDT", side="SHORT", qty=.2, entry=3420, mark=3430,
                 notional=686, unreal=-2)]
    window._render_pnl(dict(mode="dry-run", curve=curve, pos_rows=rows, trades=[],
                            realized=22.4, unreal=4))


def capture():
    import gui
    from core.sizing import COPY_MULTIPLIERS
    app = gui.QApplication([])
    app.setStyle("Fusion")
    window = gui.App(enable_store=False)
    window._offline = True
    window.show()

    def save(stem, width, height):
        window.resize(width, height)
        for _ in range(4):
            app.processEvents()
        assert not window.edit_key.text() and not window.edit_secret.text() and not window.following
        path = Path(gui.ROOT) / "docs" / f"{stem}{suffix}.png"
        if not window.grab().save(str(path)):
            raise OSError(path)
        print(path.name, window.size())

    for language, suffix in (("zh", ""), ("en", "-en")):
        window._apply_language(language)
        window._binance_tab(6)
        window.settings_pages.setCurrentIndex(0)
        save("binance-setup", 1360, 820)
    window._binance_tab(0)
    window.lead_title.setText("Demo · Atlas")
    window.rule.my_equity = 1000
    overview(window)
    for language, suffix in (("en", "-en"), ("zh", "")):
        window._apply_language(language)
        save("copydesk", 1440, 880)
    window.pnl_tabs.setCurrentIndex(2)
    window.rule.my_equity = 100
    window._preview_equity = 100
    window.rule.copy_multiplier = 5
    window.rule.leverage = 2
    window._comparison = dict(wallet=100000, positions=[], book={}, pending={}, unconfirmed=set(),
                              totals={("BTCUSDT", "LONG"): dict(qty=1, notional=90000)},
                              steps={"BTCUSDT": (.1, .001)})
    window.multiplier_box.setCurrentIndex(COPY_MULTIPLIERS.index(5))
    window.edit_leverage.setText("2")
    with patch.object(window, "_account_matches", return_value=True):
        for language, suffix in (("zh", ""), ("en", "-en")):
            window._apply_language(language)
            window._refresh_sim()
            assert "225.00" in window.multiplier_hint.text()
            save("binance-multiplier", 1360, 940)
    window.close()


if __name__ == "__main__":
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    from core import desktop
    with tempfile.TemporaryDirectory() as folder, patch.object(desktop, "DATA", Path(folder)), \
            patch.object(socket.socket, "connect", side_effect=OSError("offline")), \
            patch.object(socket, "getaddrinfo", side_effect=OSError("offline")):
        capture()
