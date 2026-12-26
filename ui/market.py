"""On-demand read-only Binance chart. No account client or execution callbacks."""
from datetime import datetime
from math import isfinite
import threading

from PySide6.QtCore import Qt, QRectF, QPointF, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QDialog, QHBoxLayout, QPushButton, QVBoxLayout, QWidget
import i18n
from theme_qss import CURRENT
from ui.widgets import label
from ui.segments import Segments


def parse_candles(data):
    result = []
    for item in data:
        stamp = int(item[0])
        o, h, low, close = map(float, item[1:5])
        if (not all(isfinite(v) and v > 0 for v in (o, h, low, close))
                or not low <= min(o, close) <= max(o, close) <= h
                or stamp <= 0 or (result and stamp <= result[-1][0])):
            raise ValueError("Invalid candle")
        result.append((stamp, o, h, low, close))
    return result


def public_candles(symbol, interval):
    from net import BinanceHttp
    client = BinanceHttp(mode="auto")
    try:
        with client.request("GET", "https://fapi.binance.com/fapi/v1/klines",
                            params={"symbol": symbol, "interval": interval, "limit": 100},
                            timeout=(3, 7), attempts=2) as response:
            response.raise_for_status()
            return parse_candles(response.json())
    finally:
        client.direct.close()
        client.proxied.close()


class Candles(QWidget):
    def __init__(self, fills):
        super().__init__()
        self.data = []
        self.hover = None
        self.setMinimumSize(520, 260)
        self.setMouseTracking(True)
        self.set_signals(fills)

    def set_signals(self, fills):
        self.markers = {}
        for fill in fills:
            try:
                timestamp = fill.order_ms or int(datetime.fromisoformat(fill.ts).timestamp()*1000)
                self.markers.setdefault(timestamp, []).append(fill)
            except (ValueError, OverflowError, OSError):
                continue
        self.update()

    def mouseMoveEvent(self, event):
        self.hover = event.position().x()
        self.update()

    def leaveEvent(self, event):
        self.hover = None
        self.update()

    def paintEvent(self, event):
        if not self.data:
            return
        p = QPainter(self)
        try:
            self.draw(p)
        finally:
            p.end()

    def draw(self, p):
        chart = QRectF(self.rect()).adjusted(10, 45, -105, -36)
        high = max(row[2] for row in self.data)
        low = min(row[3] for row in self.data)
        span = max(high-low, high*.00001)
        step = chart.width()/len(self.data)
        def y(price):
            return chart.top() + (high-price)*chart.height()/span
        for i in range(5):
            value = high-i*span/4
            py = y(value)
            p.setPen(QColor(CURRENT["BORDER"]))
            p.drawLine(QPointF(chart.left(), py), QPointF(chart.right(), py))
            p.setPen(QColor(CURRENT["MUTED"]))
            p.drawText(QPointF(chart.right()+9, py+5), f"{value:.8g}")
        selected = len(self.data)-1
        if self.hover is not None:
            selected = min(selected, max(0, int((self.hover-chart.left())/step)))
        events = {}
        for stamp, signals in self.markers.items():
            events.setdefault(stamp//self.period, []).extend(signals)
        for i, (stamp, o, h, lo, close) in enumerate(self.data):
            x = chart.left() + (i+.5)*step
            color = QColor(CURRENT["POS" if close >= o else "NEG"])
            p.setPen(color)
            p.drawLine(QPointF(x, y(h)), QPointF(x, y(lo)))
            p.fillRect(QRectF(x-step*.31, y(max(o, close)), step*.62,
                              max(1, abs(y(o)-y(close)))), color)
            if i % max(1, len(self.data)//5) == 0:
                p.setPen(QColor(CURRENT["MUTED"]))
                p.drawText(QPointF(max(2, x-32), chart.bottom()+30),
                           datetime.fromtimestamp(stamp/1000).strftime("%m-%d %H:%M"))
            if i == selected:
                p.setPen(QPen(QColor(CURRENT["FAINT"]), 1, Qt.DashLine))
                p.drawLine(QPointF(x, chart.top()), QPointF(x, chart.bottom()))
            kinds = {f.action for f in events.get(stamp//self.period, [])}
            if "OPEN" in kinds:
                p.setPen(QColor("#d9ab59"))
                p.drawText(QPointF(x-5, y(lo)+14), "▲")
            if "CLOSE" in kinds:
                p.setPen(QColor("#639af5"))
                p.drawText(QPointF(x-5, y(h)-4), "▼")
        stamp, o, h, lo, close = self.data[selected]
        p.setPen(QColor(CURRENT["INK"]))
        summary = datetime.fromtimestamp(stamp/1000).strftime("%m-%d %H:%M")
        summary += f"    O {o:g}    H {h:g}    L {lo:g}    C {close:g}"
        signals = events.get(stamp//self.period, [])
        if signals:
            summary += "    " + "  ".join(f"{f.action} {f.side} @ {f.price:g}" for f in signals[:2])
        p.drawText(QPointF(10, 18), summary)


class MarketDialog(QDialog):
    loaded = Signal(int, object)

    def __init__(self, parent, symbol, fills):
        super().__init__(parent)
        t = i18n.translate
        self.setWindowTitle(symbol + " · " + t("行情与信号"))
        self.resize(930, 500)
        self.symbol = symbol
        self.serial = 0
        self.finished.connect(self.deleteLater)
        self.online = parent._net_allowed and not parent._offline
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 16)
        head = QHBoxLayout()
        head.addWidget(label(symbol + "  ·  Binance", "pageTitle"))
        head.addStretch()
        self.interval = Segments([("1m", 1), ("5m", 5), ("15m", 15), ("1h", 60)], selected=1)
        head.addWidget(self.interval)
        self.reload = QPushButton("刷新行情")
        head.addWidget(self.reload)
        layout.addLayout(head)
        self.chart = Candles([f for f in fills if f.symbol == symbol])
        self.note = label("", "caption")
        layout.addWidget(self.chart, 1)
        layout.addWidget(self.note)
        foot = QHBoxLayout()
        self.legend = label("", "section")
        foot.addWidget(self.legend)
        foot.addStretch()
        events = QPushButton("查看成交事件")
        events.clicked.connect(self.accept)
        self.accepted.connect(lambda: self.jump(parent))
        foot.addWidget(events)
        layout.addLayout(foot)
        self.interval.currentIndexChanged.connect(self.refresh)
        self.reload.clicked.connect(self.refresh)
        self.loaded.connect(self.finish, Qt.QueuedConnection)
        self.refresh()
        self.localize()

    def localize(self):
        t = i18n.translate
        self.setWindowTitle(self.symbol + " · " + t("行情与信号"))
        self.legend.setText("▲ " + t("交易员开仓") + "    ▼ " + t("交易员平仓"))
        i18n.apply_widget(self)

    def update_signals(self, fills):
        self.chart.set_signals([f for f in fills if f.symbol == self.symbol])

    def jump(self, parent):
        parent.binance_button.click()
        parent.trade_search.setText(self.symbol)
        parent.review_tabs.setCurrentIndex(0)
        parent.nb.setCurrentIndex(2)

    def refresh(self, *_):
        if not self.online:
            self.note.setText("当前为离线模式")
            self.reload.setEnabled(False)
            return
        self.serial += 1
        serial, symbol = self.serial, self.symbol
        minutes = self.interval.currentData()
        interval = "1h" if minutes == 60 else f"{minutes}m"
        self.chart.period = minutes*60000
        self.chart.data = []
        self.chart.update()
        self.reload.setEnabled(False)
        self.note.setText("正在读取公开行情…")
        i18n.apply_widget(self.note)

        def fetch():
            try:
                rows = public_candles(symbol, interval)
            except Exception:
                rows = None
            try:
                self.loaded.emit(serial, rows)
            except RuntimeError:
                pass
        threading.Thread(target=fetch, daemon=True).start()

    def finish(self, serial, rows):
        if serial != self.serial:
            return
        self.reload.setEnabled(True)
        self.chart.data = rows or []
        self.chart.update()
        self.note.setText("仅显示带单员公开信号，时间为本机时区。" if rows
                          else "暂无可用行情" if rows == [] else "无法获取公开行情，请稍后刷新。")
        i18n.apply_widget(self.note)
