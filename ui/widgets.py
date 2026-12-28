from __future__ import annotations

from PySide6.QtCore import QPointF
from PySide6.QtCore import QRectF
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtGui import QFont
from PySide6.QtGui import QPainter
from PySide6.QtGui import QPainterPath
from PySide6.QtGui import QPen
from PySide6.QtWidgets import QComboBox
from PySide6.QtWidgets import QFrame
from PySide6.QtWidgets import QLabel
from PySide6.QtWidgets import QPushButton
from PySide6.QtWidgets import QScrollArea
from PySide6.QtWidgets import QCheckBox, QStyle, QStyleOptionButton
from PySide6.QtWidgets import QVBoxLayout
from PySide6.QtWidgets import QWidget
from theme_qss import CURRENT
from core.sizing import basis_of
from ui.chart import EquityCurve
import time


MONO_FAMILY = "Consolas"
NUM_FONT = QFont(MONO_FAMILY, 10)

MODES = ("watch", "testnet", "live")
PCT_TEXT = {
    True: ("更优幅度", "仅当价格优于带单员成交价时挂单。"),
    False: ("可接受滑点", "允许更差的进场价，超出容差则漏单。"),
}
MODE_TEXT = {
    "watch": "只读公开信号，不下单。",
    "testnet": "测试网 Key 与实盘不通用，实盘 Key 会报 -2015。",
    "live": "走币安合约实盘，真实下单。",
}
# 状态栏用的短标签：不能直接拿 MODE_TEXT，那是整句说明
MODE_SHORT = {"dry-run": "本地模拟", "watch": "公开监控", "testnet": "测试网", "live": "实盘"}


def as_bool(value, default: bool = True) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return default
    return str(value).strip().lower() in ("1", "true", "yes", "on")


# ---------------------------------------------------------------- 小工具
def label(text: str = "", role: str = "") -> QLabel:
    lab = QLabel(text)
    if role:
        lab.setProperty("role", role)
    return lab


def hline() -> QFrame:
    f = QFrame()
    f.setObjectName("hline")
    f.setFixedHeight(1)
    return f


def card(pad: int = 18) -> tuple[QFrame, QVBoxLayout]:
    """圆角卡片：QSS 只认 #card 这个 objectName。"""
    box = QFrame()
    box.setObjectName("card")
    lay = QVBoxLayout(box)
    lay.setContentsMargins(pad, pad, pad, pad)
    lay.setSpacing(0)
    return box, lay


def scroll_host() -> tuple[QScrollArea, QWidget]:
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setFrameShape(QFrame.NoFrame)
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    inner = QWidget()
    area.setWidget(inner)
    return area, inner


def repolish(widget: QWidget) -> None:
    """动态属性改完必须重新 polish，否则 QSS 不会重新求值。"""
    style = widget.style()
    style.unpolish(widget)
    style.polish(widget)


class CheckBox(QCheckBox):
    """Add the tick that the flat Qt stylesheet would otherwise hide."""

    def paintEvent(self, event):
        super().paintEvent(event)
        if not self.isChecked():
            return
        opt = QStyleOptionButton()
        self.initStyleOption(opt)
        rect = self.style().subElementRect(QStyle.SE_CheckBoxIndicator, opt, self)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.translate(QRectF(rect).center())
        painter.setPen(QPen(QColor(CURRENT["ON_ACCENT"]), 1.9,
                            Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        tick = QPainterPath(QPointF(-4, 0))
        tick.lineTo(-1, 3)
        tick.lineTo(4.5, -3)
        painter.drawPath(tick)
        painter.end()


class ComboBox(QComboBox):
    """带自绘箭头的下拉框。

    QSS 画不出箭头：CSS 那套 border 三角在 Qt 里会塌成一个实心方块，
    塞 SVG 又依赖 qsvg 插件。这里在 super().paintEvent() 之后补一笔折线，
    颜色取自当前色板，所以切主题时箭头跟着变（setStyleSheet 会触发重绘）。
    """

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        color = QColor(CURRENT.get("MUTED", "#B7BDC6"))
        if not self.isEnabled():
            color = QColor(CURRENT.get("DIM_FG", "#555C66"))
        pen = QPen(color, 1.6)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        painter.setPen(pen)
        cx = self.width() - 15.0
        cy = self.height() / 2.0 - 1.5
        path = QPainterPath()
        path.moveTo(cx - 3.5, cy)
        path.lineTo(cx, cy + 3.5)
        path.lineTo(cx + 3.5, cy)
        painter.drawPath(path)
        painter.end()


class MultiplierBox(ComboBox):
    """Scroll the surrounding settings page without accidentally changing size."""
    def __init__(self):
        super().__init__()
        self.setProperty("keepNativeLanguage", True)

    def showPopup(self):
        from ui.adjust import Adjustment
        dialog = Adjustment(self.window(), "okx", self.currentText().strip() or "1", None)
        if dialog.exec() and self.isEnabled():
            self.setEditText(dialog.value())
        dialog.deleteLater()
        self.hidePopup()

    def wheelEvent(self, event):
        event.ignore()


class WinButton(QPushButton):
    """标题栏的最小化 / 最大化 / 关闭。

    背景和 hover 交给 QSS（它本来就是 QPushButton），只把符号用 QPainter 画：
    「□」「✕」这类字符在中文字体里字宽和基线都不稳，画线更可控。
    """

    def __init__(self, kind: str, parent=None):
        super().__init__(parent)
        self.set_kind(kind)
        self.setFixedSize(36, 32)
        self.setFocusPolicy(Qt.NoFocus)
        # hover 交给 QSS 上色；WA_Hover 让 underMouse() 在重绘时是准的
        self.setAttribute(Qt.WA_Hover, True)
        self.setProperty("role", "winclose" if kind == "close" else "winbtn")

    def set_kind(self, kind: str) -> None:
        self.kind = kind
        name = {"min": "最小化", "max": "最大化", "restore": "还原", "close": "关闭"}[kind]
        self.setAccessibleName(name)
        self.setToolTip(name)
        self.update()

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        color = QColor(CURRENT.get("TEXT", "#EAECEF"))
        if self.kind == "close" and self.underMouse():
            # 关闭按钮 hover 是红底，深色符号在上面看不清
            color = QColor("#FFFFFF")
        pen = QPen(color, 1.2)
        pen.setCapStyle(Qt.FlatCap)
        painter.setPen(pen)
        cx, cy = self.width() / 2.0, self.height() / 2.0
        s = 4.5
        if self.kind == "min":
            painter.drawLine(QPointF(cx - s, cy + 0.5),
                             QPointF(cx + s, cy + 0.5))
        elif self.kind == "max":
            painter.drawRect(QRectF(cx - s, cy - s, s * 2, s * 2))
        elif self.kind == "restore":
            painter.drawRect(QRectF(cx - s + 1.5, cy - s, s * 1.8, s * 1.8))
            painter.drawRect(QRectF(cx - s, cy - s + 1.5, s * 1.8, s * 1.8))
        else:  # close
            painter.drawLine(QPointF(cx - s, cy - s), QPointF(cx + s, cy + s))
            painter.drawLine(QPointF(cx - s, cy + s), QPointF(cx + s, cy - s))
        painter.end()



def norm_capital(raw) -> str:
    """把管理额度输入规范成合法字符串。

    `abc` / `nan` / 负数 / 空串一律当 0（= 用全部权益）。**不能**让 `nan`
    透到 `rule.my_equity`：`floor(nan)` 会抛异常，引擎每轮都失败，
    而界面上看不出任何异常。上限 1e9 只是防手滑打出天文数字。
    """
    try:
        v = float(str(raw if raw is not None else "0").strip() or 0)
    except (TypeError, ValueError):
        return "0"
    if v != v or v in (float("inf"), float("-inf")):   # nan / inf
        return "0"
    if v < 0:
        return "0"
    if v > 1e9:
        return "1e9"
    return f"{v:g}"


def _wall_of(ts: str) -> float:
    """流水时间戳 → 挂钟秒。两种格式都要认：带年份和不带年份。"""
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"):
        try:
            return time.mktime(time.strptime(ts.strip(), fmt))
        except (ValueError, TypeError):
            continue
    return 0.0




def _price(v: float) -> str:
    """按量级给价格位数：68120.40 / 902.3100 / 0.000123。

    固定 5 位小数会让 6 位数价格占 11 个字符，列宽一紧张就被省略号截掉 ——
    爆仓价被截成 `64986.86...` 等于没显示。
    """
    try:
        v = float(v or 0.0)
    except (TypeError, ValueError):
        return "—"
    if v <= 0:
        return "—"
    if v >= 1000:
        return f"{v:.2f}"
    if v >= 1:
        return f"{v:.4f}"
    return f"{v:.6f}"


def _qty(v: float) -> str:
    """数量去掉尾随零：10.812000 -> 10.812，0.568000 -> 0.568。

    6 位小数在列宽里会把「应开数量」挤成省略号，而多数品种的尾随零没有信息量。
    """
    txt = f"{v:.10f}".rstrip("0").rstrip(".")
    return txt or "0"
