"""Regenerate public layout examples offline with python site/sample_poster.py."""
from datetime import datetime
from pathlib import Path
from random import Random
import sys

from PySide6.QtGui import QFont, QFontMetrics
from PySide6.QtWidgets import QApplication

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from core.live_report import LiveSeries
from ui.live_poster import render_live


def sample():
    series = LiveSeries()
    rng = Random(171)
    start = datetime(2026, 1, 1, 9).timestamp()
    # Artificial anchor points with small intra-day deviations for the layout.
    anchors = [0, -.8, 1.6, 1.1, 3.8, 3.4, 4.9, 3.8, 6.2, 7.1, 6.5, 4.2, 4.8,
               6.9, 6.6, 7.8, 10.5, 10.2, 9.2, 9.9, 8.1, 7.4, 8.3, 11.1, 10.6,
               12.4, 11.2, 12.9, 14.7, 13.2, 13.86]
    for hour in range(721):
        i, t = divmod(hour, 24)
        delta = (anchors[i+1]-anchors[i])*t/24+rng.uniform(-.5, .5) if t else 0
        series.append("example", {"mode": "live", "live_sample":
                      (start+hour*3600, 100+anchors[i]+delta)})
    return series.report("example")


if __name__ == "__main__":
    app = QApplication([])
    if sys.platform == "win32":
        app.setFont(QFont("Microsoft YaHei UI"))
    metrics = QFontMetrics(app.font())
    if not all(metrics.inFont(ch) for ch in "CopyDesk实盘跟单"):
        raise RuntimeError("Use a Qt platform with Latin and Chinese fonts available")
    report = sample()
    for en, suffix in ((False, ""), (True, "-en")):
        for skin, stem in (("classic", "live-poster"), ("starlight", "star-night"), ("aurora", "star-aurora")):
            path = ROOT / "docs" / f"{stem}{suffix}.png"
            if not render_live(report, en, example=True, skin=skin).save(str(path)):
                raise OSError(path)
