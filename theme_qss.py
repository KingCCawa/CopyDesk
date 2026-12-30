"""Qt 主题：全局 QSS + ThemeManager。

为什么不用 QPalette：部分控件在不同平台仍走系统绘制，不遵循调色板，
换主题时会漏掉。QSS 是 Qt 自己的样式引擎，`setStyleSheet()` 是整体替换，
Qt 在下一帧统一重绘所有控件，不存在「一部分先变、一部分后变」的撕裂。

色板只有这一份定义，改配色只改 `THEMES`。

几条写 QSS 时必须守的规矩：
- 只认 `background-color`，`background` 简写会被静默忽略。
- 底色别挂在通配 `QWidget` 上，否则每个布局格子都被刷色，卡片里露深色补丁。
- 圆角、描边宽度只在对应选择器里写一次，改的时候同组一起改。
"""
from __future__ import annotations

from string import Template

# 圆角刻度（写在下面对应选择器里，别再抽常量）：卡片 14 / 表格 12 /
# 按钮 9 / 输入框 8。改一处要连着改同组的描边宽度，否则边会发虚。

# Graphite and champagne. INK is the foreground variant on neutral surfaces.
BRAND = {
    "ACCENT": "#DFC08C", "ACCENT_HOVER": "#ECD2A6", "PRESS": "#C6A36D",
    "ON_ACCENT": "#17191D", "WIN_CLOSE": "#C53143",
}
DARK = {
    **BRAND,
    "BG": "#111215", "PANEL": "#1B1D21", "ROW_ALT": "#202227",
    "SIDE": "#17191D", "INK": BRAND["ACCENT"], "GOOD": "#53C8A1", "BAD": "#FF8593",
    "FIELD": "#26282D", "HOVER": "#34373D", "BORDER": "#32343A",
    "TEXT": "#F1F0ED", "MUTED": "#B7B9C0", "FAINT": "#9C9FA9",
    "SEL_BG": "#342E25", "POS": "#FF8593", "NEG": "#53C8A1", "WARN": "#F0AE65",
    "DANGER": "#B43B46", "DANGER_HOVER": "#C03949", "DANGER_PRESS": "#96303B",
    "ON_DANGER": "#FFFFFF", "DIM_BG": "#191B1F", "DIM_FG": "#737780",
    "DIM_BD": "#272A2F", "DIM_CAP": "#828690",
}
LIGHT = {
    **BRAND,
    "BG": "#F4F3F0", "PANEL": "#FFFFFF", "ROW_ALT": "#F7F6F3",
    "SIDE": "#FAF9F7", "INK": "#755322", "GOOD": "#096649", "BAD": "#AA2A42",
    "FIELD": "#F1F0ED", "HOVER": "#E7E5E0", "BORDER": "#DEDDD8",
    "TEXT": "#17191D", "MUTED": "#51545B", "FAINT": "#60626B",
    "SEL_BG": "#F3E9D6", "POS": "#AA2A42", "NEG": "#096649", "WARN": "#8B480B",
    "DANGER": "#B43B46", "DANGER_HOVER": "#C03949", "DANGER_PRESS": "#96303B",
    "ON_DANGER": "#FFFFFF", "DIM_BG": "#F4F3F0", "DIM_FG": "#94969C",
    "DIM_BD": "#E6E4DF", "DIM_CAP": "#85878E",
}
STARLIGHT = {
    **DARK,
    "BG": "#08111A", "SIDE": "#0B1621", "PANEL": "#0F1D2A", "ROW_ALT": "#122230",
    "FIELD": "#162A3B", "HOVER": "#223D50", "BORDER": "#213443",
    "TEXT": "#EDF5FB", "MUTED": "#B0C3D0", "FAINT": "#8CA5B7",
    "ACCENT": "#8AD6E9", "INK": "#9ADDEF", "ON_ACCENT": "#061925",
    "ACCENT_HOVER": "#B7E8F5", "PRESS": "#70BDD7", "SEL_BG": "#193A4C",
    "GOOD": "#58DEB0", "BAD": "#FF8690", "POS": "#FF8690", "NEG": "#58DEB0",
    "WARN": "#FFCF86", "DIM_BG": "#10202C", "DIM_FG": "#8196A4",
    "DIM_BD": "#1A303E", "DIM_CAP": "#91A8B6",
}
THEMES = {"dark": DARK, "light": LIGHT, "starlight": STARLIGHT}
# 当前生效的色板；自绘控件（如 ComboBox 的箭头）从这里取色
CURRENT: dict = dict(DARK)
_active_theme = "dark"


def is_starlight() -> bool:
    return _active_theme == "starlight"

# 用 $VAR 而不是 {}：QSS 里全是花括号，str.format 会打架
_QSS = Template("""
* { outline: none; }

QWidget {
    color: $TEXT;
    font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif;
    font-size: 13px;
}

/* 底色只给顶层容器。若把 background-color 挂在通配的 QWidget 上，
   每个普通容器（布局格子、滚动视口）都会被刷成窗口底色，放进卡片里
   就是一块块深色补丁。留空则由父级透上来，才是想要的效果。 */
QMainWindow, QDialog { background-color: $BG; }
QMainWindow#terminalWindow, QWidget#root { background-color: transparent; }

QFrame#card {
    background-color: $PANEL;
    border: 1px solid $BORDER;
    border-radius: 13px;
}
QFrame#hline { background-color: $BORDER; border: none; }

/* ---------- 文字 ---------- */
QLabel { background-color: transparent; color: $TEXT; }
QLabel[role="h1"] { font-size: 18px; font-weight: 600; letter-spacing: 0.5px; }
QLabel[role="section"] { font-weight: 600; letter-spacing: 0.2px; }
QLabel[role="caption"] { color: $MUTED; font-size: 12px; }
QLabel[role="help"] { color: $FAINT; font-size: 12px; }
QLabel[role="metric"] {
    font-family: Consolas, "Courier New", monospace;
    font-size: 19px; font-weight: 600;
}
QLabel[role="accent"] { color: $INK; font-weight: 600; }
QLabel[role="pos"] { color: $POS; }
QLabel[role="neg"] { color: $NEG; }
QLabel[role="warn"] { color: $WARN; }

/* ---------- 按钮 ----------
   :pressed 靠上下内边距互换模拟「按下去」，QSS 没有 transform。 */
QPushButton {
    background-color: $FIELD;
    color: $TEXT;
    border: 1px solid $BORDER;
    border-radius: 8px;
    padding: 6px 12px;
    min-height: 20px;
}
QPushButton:hover {
    background-color: $HOVER;
    border-color: $HOVER;
}
QPushButton:pressed {
    background-color: $HOVER;
    border-color: $INK;
    padding-top: 7px;
    padding-bottom: 5px;
}
QPushButton:disabled {
    background-color: $DIM_BG; color: $DIM_FG; border-color: $DIM_BD;
}

QPushButton[role="accent"] {
    background-color: $ACCENT; color: $ON_ACCENT;
    border: 1px solid $ACCENT; font-weight: 600;
}
QPushButton[role="accent"]:hover {
    background-color: $ACCENT_HOVER; border-color: $ACCENT_HOVER;
}
QPushButton[role="accent"]:pressed {
    background-color: $PRESS; border-color: $PRESS;
}
QPushButton[role="accent"]:disabled {
    background-color: $DIM_BD; color: $DIM_CAP; border-color: $DIM_BD;
}

/* 停止类动作：实心红。和香槟金色的「开始」形成一对明确的状态色，
   灰底会看起来像禁用。 */
QPushButton[role="danger"] {
    background-color: $DANGER; color: $ON_DANGER;
    border: 1px solid $DANGER; font-weight: 600;
}
QPushButton[role="danger"]:hover {
    background-color: $DANGER_HOVER; border-color: $DANGER_HOVER;
}
QPushButton[role="danger"]:pressed {
    background-color: $DANGER_PRESS; border-color: $DANGER_PRESS;
}

/* ---------- 自绘标题栏 ----------
   窗口是 Qt.FramelessWindowHint 无边框的，这一条就是原来的系统标题栏。
   底色跟窗口同色，只用一条下边框和内容区分。拖动 / 双击最大化 / 四边缩放
   由 gui.App.nativeEvent() 的 WM_NCHITTEST 交回系统。 */
QWidget#titlebar {
    background-color: transparent;
    border-bottom: 1px solid $BORDER;
}
/* 最小化 / 最大化 / 关闭：无底无边，符号由 WinButton.paintEvent 画。
   属性选择器比类型选择器更具体，所以能盖掉上面那条通用 QPushButton。 */
QPushButton[role="winbtn"], QPushButton[role="winclose"] {
    background-color: transparent;
    border: none;
    border-radius: 9px;
    padding: 0;
    min-height: 0;
}
QPushButton[role="winbtn"]:hover { background-color: $HOVER; }
QPushButton[role="winbtn"]:pressed { background-color: $BORDER; padding: 0; }
QPushButton[role="winclose"]:hover { background-color: $WIN_CLOSE; }
QPushButton[role="winclose"]:pressed { background-color: $WIN_CLOSE; padding: 0; }

/* ---------- 输入 ---------- */
QFrame#dialogShade { background-color: rgba(5, 8, 12, 92); border-radius: 15px; }
QFrame#sheet { background-color: $PANEL; border: 1px solid $BORDER; border-radius: 18px; }
QFrame#starInvite { background-color: $FIELD; border-radius: 13px; }
QPushButton#starButton { background-color: $SEL_BG; color: $INK; font-weight: 600; border-color: $SEL_BG; }
QPushButton#starButton:hover, QPushButton#starButton:focus { border-color: $INK; }
QListWidget#jumpResults { background-color: $PANEL; border: none; }
QListWidget#jumpResults::item { height: 40px; padding-left: 10px; border-radius: 8px; }
QListWidget#jumpResults::item:hover { background-color: $FIELD; }
QListWidget#jumpResults::item:selected { background-color: $SEL_BG; color: $INK; }
QPushButton#issueFilter {
    background-color: $PANEL; color: $MUTED; border: 1px solid $BORDER;
    border-radius: 10px; font-size: 12px; padding: 0; min-height: 48px;
}
QPushButton#issueFilter:hover { background-color: $FIELD; color: $TEXT; }
QPushButton#issueFilter:checked { color: $INK; background-color: $SEL_BG; font-weight: 600; }
QPushButton#issueFilter:focus { border-color: $INK; }
QFrame#sizeExample { background-color: $FIELD; border-radius: 11px; }
QPushButton#sizeControl { font-size: 15px; font-weight: 600; padding: 4px 24px; }
QPushButton#factorStep { font-size: 21px; padding: 0; border-radius: 11px; }
QPushButton#factorPreset { font-size: 12px; padding: 4px 2px; border-radius: 7px; }
QPushButton#factorPreset:checked { background-color: $SEL_BG; color: $INK; border-color: $INK; }
QPushButton#sizeControl:hover, QPushButton#sizeControl:focus,
QFrame#sheet QPushButton:focus { border-color: $INK; }
QFrame#sheet QPushButton:pressed, QPushButton#sizeControl:pressed {
    border-color: $INK; background-color: $SEL_BG; color: $INK;
}
QLineEdit#factorInput { font-size: 22px; font-weight: 600; border-radius: 11px; padding: 3px; }
QSlider#factorTrack::groove:horizontal { height: 5px; background-color: $BORDER; border-radius: 2px; }
QSlider#factorTrack::sub-page:horizontal { background-color: $ACCENT; border-radius: 2px; }
QSlider#factorTrack::handle:horizontal {
    background-color: $PANEL; border: 3px solid $INK; width: 12px; margin: -7px 0; border-radius: 9px;
}
QSlider#factorTrack::handle:horizontal:hover, QSlider#factorTrack::handle:horizontal:focus {
    background-color: $ACCENT;
}
QLineEdit, QComboBox, QSpinBox {
    background-color: $FIELD;
    color: $TEXT;
    border: 1px solid $BORDER;
    border-radius: 8px;
    padding: 6px 10px;
    min-height: 18px;
    selection-background-color: $ACCENT;
    selection-color: $ON_ACCENT;
}
QLineEdit:hover, QComboBox:hover { border-color: $HOVER; }
QLineEdit:focus, QComboBox:focus, QSpinBox:focus {
    border-color: $INK;
    background-color: $FIELD;
}
QLineEdit:disabled, QComboBox:disabled {
    background-color: $DIM_BG; color: $DIM_FG; border-color: $DIM_BD;
}
QComboBox { padding-right: 26px; }
QComboBox::drop-down {
    subcontrol-origin: padding;
    subcontrol-position: center right;
    width: 22px;
    border: none;
    background-color: transparent;
}
/* 箭头不走 QSS：Qt 不支持 CSS 的 border 三角，写出来会塌成一个实心方块；
   给 image 塞 SVG 又依赖 qsvg 插件。改由 gui.ComboBox.paintEvent 自绘。 */
QComboBox QAbstractItemView {
    background-color: $PANEL;
    color: $TEXT;
    border: 1px solid $HOVER;
    border-radius: 8px;
    padding: 4px;
    selection-background-color: $SEL_BG;
    selection-color: $TEXT;
    outline: none;
}

/* ---------- 复选 ---------- */
QCheckBox { background-color: transparent; spacing: 8px; }
QCheckBox::indicator {
    width: 15px; height: 15px;
    border: 1px solid $BORDER; border-radius: 4px;
    background-color: $FIELD;
}
QCheckBox::indicator:hover { border-color: $INK; }
QCheckBox::indicator:checked {
    background-color: $ACCENT; border-color: $INK;
}
QCheckBox::indicator:disabled {
    background-color: $DIM_BG; border-color: $DIM_BD;
}

/* ---------- tab ---------- */
QTabWidget::pane {
    border: none;
    border-top: none;
    background-color: transparent;
}
QTabBar { background-color: transparent; }
QTabBar::tab {
    background-color: transparent;
    color: $MUTED;
    padding: 9px 9px;
    margin-right: 2px;
    border: none;
    border-bottom: 2px solid transparent;
    min-width: 58px;
}
QTabBar::tab:hover { color: $TEXT; }
QTabBar::tab:selected {
    color: $INK;
    border-bottom: 2px solid $INK;
    font-weight: 600;
}

/* ---------- 表格 ---------- */
QTableWidget {
    background-color: $PANEL;
    alternate-background-color: $ROW_ALT;
    color: $TEXT;
    border: 1px solid $BORDER;
    border-radius: 8px;
    gridline-color: $BORDER;
    selection-background-color: $SEL_BG;
    selection-color: $TEXT;
}
QTableWidget::item { padding: 4px 5px; border: none; }
QTableWidget::item:hover { background-color: $HOVER; }
QTableWidget::item:selected { background-color: $SEL_BG; color: $TEXT; }
QHeaderView { background-color: transparent; }
QHeaderView::section {
    background-color: $ROW_ALT;
    color: $MUTED;
    border: none;
    border-bottom: 1px solid $BORDER;
    padding: 6px 6px;
    font-weight: 600;
    font-size: 12px;
}
QHeaderView::section:first { border-top-left-radius: 7px; }
QHeaderView::section:last { border-top-right-radius: 7px; }
QTableCornerButton::section { background-color: $BG; border: none; }
QFrame#tableFind { background-color: $PANEL; border: 1px solid $BORDER; border-radius: 8px; }
QFrame#tableFind QLineEdit { border-radius: 5px; min-height: 18px; padding: 2px 6px; }
QFrame#tableFind QLabel { color: $MUTED; font-size: 12px; }
QFrame#tableFind QPushButton { padding: 0; min-height: 25px; min-width: 25px; border: none;
    border-radius: 5px; background-color: transparent; font-size: 16px; }
QFrame#tableFind QPushButton:hover { background-color: $HOVER; }
QMenu { background-color: $PANEL; color: $TEXT; border: 1px solid $BORDER; padding: 5px; }
QMenu::item { padding: 7px 16px; border-radius: 5px; }
QMenu::item:selected { background-color: $SEL_BG; color: $INK; }
QMenu::item:disabled { color: $FAINT; }
QMenu::separator { height: 1px; background-color: $BORDER; margin: 4px; }

/* ---------- 文本区 ---------- */
QTextEdit, QPlainTextEdit {
    background-color: $PANEL;
    color: $TEXT;
    border: 1px solid $BORDER;
    border-radius: 8px;
    padding: 8px;
    selection-background-color: $SEL_BG;
    selection-color: $TEXT;
}

/* ---------- 滚动 ---------- */
QScrollArea { background-color: transparent; border: none; }
QScrollArea > QWidget > QWidget { background-color: transparent; }

QScrollBar:vertical { background: transparent; width: 6px; margin: 0; }
QScrollBar::handle:vertical {
    background: $HOVER; border-radius: 3px; min-height: 32px;
}
QScrollBar::handle:vertical:hover { background: $FAINT; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {
    background-color: transparent;
}
QScrollBar:horizontal { background: transparent; height: 6px; margin: 0; }
QScrollBar::handle:horizontal {
    background: $HOVER; border-radius: 3px; min-width: 32px;
}
QScrollBar::handle:horizontal:hover { background: $FAINT; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {
    background-color: transparent;
}

/* ---------- 状态栏 ---------- */
QStatusBar { background-color: $BG; border-top: 1px solid $BORDER; }
QStatusBar::item { border: none; }
QStatusBar QLabel { color: $MUTED; font-size: 12px; }

QProgressBar {
    background-color: $FIELD;
    border: none;
    border-radius: 3px;
    max-height: 6px;
    text-align: center;
    color: transparent;
}
QFrame#navigation, QFrame#params {
    background-color: $SIDE;
}
QFrame#navigation { border-right: 1px solid $BORDER; }
QFrame#params { border-left: 1px solid $BORDER; }
QPushButton#navItem { background-color: transparent; border: none; padding: 0; min-height: 43px; }
QFrame#segments { background-color: $PANEL; border-radius: 7px; }
QFrame#segments QPushButton {
    background-color: transparent; border: none; color: $MUTED; padding: 4px 13px;
    min-height: 19px; font-size: 12px; border-radius: 5px;
}
QFrame#segments QPushButton:hover { background-color: $FIELD; color: $INK; }
QFrame#segments QPushButton:pressed { background-color: $SEL_BG; color: $INK; }
QFrame#segments QPushButton:checked { background-color: $HOVER; color: $TEXT; font-weight: 600; }
QFrame#segments[trialNavigation="true"] QPushButton { padding: 4px 7px; }
QFrame#segments[marketSwitch="true"] QPushButton { padding: 4px 7px; }
QFrame#segments[marketSwitch="true"] QPushButton:checked {
    background-color: $SEL_BG; color: $INK; font-weight: 600;
}
QFrame#segments[marketSwitch="true"] QPushButton:pressed {
    background-color: $PRESS; color: $ON_ACCENT;
}
QLabel[role="groupTitle"] { color: $FAINT; font-size: 12px; padding: 4px 12px 7px; }
QLabel[role="pageTitle"] { font-weight: 600; font-size: 21px; }
QLabel[role="h2"] { font-size: 16px; font-weight: 600; }
QLabel[role="section"] { font-size: 13px; }
QLabel#environment { background-color: $SEL_BG; color: $INK; padding: 4px 10px; border-radius: 5px; font-weight: 600; }
QLabel#environment[state="live"] { background-color: $DANGER; color: $ON_DANGER; }
QLabel[state="danger"] { color: $BAD; }
QLabel[state="ok"] { color: $GOOD; }
QLabel[role="help"] { font-size: 12px; }
QPushButton#themeButton, QPushButton#panelToggle, QPushButton#textAction {
    background-color: transparent; color: $MUTED; border: none;
    padding: 4px 8px; font-size: 12px;
}
QPushButton#themeButton:hover, QPushButton#panelToggle:hover, QPushButton#textAction:hover {
    background-color: $FIELD; color: $TEXT;
}
QPushButton#themeButton:pressed, QPushButton#panelToggle:pressed, QPushButton#textAction:pressed {
    background-color: $SEL_BG; color: $INK;
}
QPushButton#closeAll { color: $BAD; background-color: transparent; border-color: $BORDER; }
QPushButton#closeAll:hover { color: $ON_DANGER; background-color: $DANGER; }
QPushButton#poll[role="secondary"] { background-color: $FIELD; color: $TEXT; border: 1px solid $HOVER; }
QPushButton#poll[role="secondary"]:hover { background-color: $HOVER; }
QPushButton#follow, QPushButton#poll { font-weight: 600; font-size: 14px; }
QLineEdit#numeric { font-family: Consolas, monospace; font-size: 15px; padding: 7px 12px; }
QComboBox#small { font-size: 12px; padding: 3px 26px 3px 10px; min-height: 18px; }
QLabel[metric="true"] { font-family: Consolas, monospace; font-size: 17px; font-weight: 600; }
QLabel[metric="true"][role="pos"] { color: $POS; }
QLabel[metric="true"][role="neg"] { color: $NEG; }
QLabel#equity { font-family: Consolas, monospace; font-size: 34px; font-weight: 600; }
QLabel[metric="true"][sizeClass="small"] { font-size: 15px; }
QFrame#positions { background-color: $PANEL; border: 1px solid $BORDER; border-radius: 13px; }
QTableWidget#embedded { border: none; border-radius: 0px; }
QTabWidget#workspace::pane { border: none; padding: 0; }
QTabBar::tab { font-size: 13px; padding: 7px 14px; }
QStatusBar#terminalStatus { background-color: transparent; min-height: 31px; }
QStatusBar QLabel { font-size: 11px; }
QFrame#rangePicker { border-radius: 8px; background-color: $SIDE; }
QFrame#rangePicker QPushButton {
    background-color: transparent; color: $MUTED; border: 1px solid transparent;
    border-radius: 8px; min-width: 32px; padding: 3px 8px; font-size: 12px;
}
QFrame#rangePicker[paperTabs="true"] QPushButton { padding: 4px 6px; }
QFrame#rangePicker[welcomeLanguage="true"] { background-color: $FIELD; border-radius: 11px; }
QFrame#rangePicker[welcomeLanguage="true"] QPushButton { padding: 6px 10px; font-size: 13px; }
QFrame#rangePicker[welcomeLanguage="true"] QPushButton:checked {
    background-color: $PANEL; color: $INK; border-color: $BORDER; font-weight: 600;
}
QFrame#rangePicker QPushButton:hover { color: $INK; }
QFrame#rangePicker QPushButton:checked { color: $TEXT; background-color: $HOVER; font-weight: 600; }
QPushButton:focus, QComboBox:focus, QLineEdit:focus, QTableWidget:focus,
QPushButton#textAction:focus, QPushButton#panelToggle:focus, QPushButton#themeButton:focus,
QFrame#segments QPushButton:focus, QFrame#rangePicker QPushButton:focus {
    border: 1px solid $INK;
}
QCheckBox:focus { color: $INK; }
QPushButton#closeAll:disabled { color: $FAINT; }
QProgressBar::chunk { background-color: $ACCENT; border-radius: 3px; }

QToolTip {
    background-color: $PANEL;
    color: $TEXT;
    border: 1px solid $HOVER;
    border-radius: 8px;
    padding: 5px 8px;
}
""")


_NIGHT_QSS = Template("""
QFrame#card, QFrame#seaSummary {
    background-color: $PANEL; border: 1px solid #1B3040; border-radius: 11px;
}
QFrame#seaSummary QFrame#card {
    background-color: transparent; border: none; border-radius: 0;
}
QFrame#seaSummary QLabel[role="h1"] { font-size: 19px; letter-spacing: 0; }
QLabel[pnlTone="pos"] { color: $POS; }
QLabel[pnlTone="neg"] { color: $NEG; }
QHeaderView::section { background-color: #162937; color: $MUTED; }
QTableWidget { border-color: #1B3040; }
QTableWidget:focus { border-color: $INK; }
QPushButton#reportToggle:checked:enabled {
    background-color: $SEL_BG; color: $INK; border-color: #31586C;
}
QPushButton#reportToggle:checked:hover:enabled { background-color: $HOVER; }
QPushButton#reportToggle:checked:focus:enabled { border-color: $INK; }
""")


class ThemeManager:
    """全局 QSS 管理器：一次 setStyleSheet，整棵树在同一帧换完。"""

    def __init__(self, app):
        self.app = app
        self.current = "dark"
        # 涨跌/多空配色：binance = 涨绿跌红（币安习惯），cn = 涨红跌绿。
        # 两套色板本身不改，只在 tokens() 里把 POS / NEG 换位 ——
        # 代码里所有「正面/负面」的判断都写的是 POS / NEG，不该感知这个开关。
        self.scheme = "binance"
        # 自绘控件（ComboBox 的箭头）取色用，必须跟着 apply() 一起换
        global _active_theme
        _active_theme = self.current
        CURRENT.update(self._palette("dark"))

    def _palette(self, name: str) -> dict:
        """按配色方案取色板。返回副本，绝不改 THEMES 本身。"""
        tok = dict(THEMES.get(name) or THEMES["dark"])
        if self.scheme != "cn":
            tok["POS"], tok["NEG"] = tok["NEG"], tok["POS"]
        return tok

    def set_scheme(self, scheme: str) -> str:
        self.scheme = "cn" if str(scheme).strip().lower() == "cn" else "binance"
        self.apply(self.current)
        return self.scheme

    def apply(self, name: str) -> str:
        if name not in THEMES:
            name = "dark"
        global _active_theme
        self.current = _active_theme = name
        tok = self._palette(name)
        CURRENT.update(tok)
        style = _QSS.safe_substitute(tok)
        if is_starlight():
            style += _NIGHT_QSS.substitute(tok)
        self.app.setStyleSheet(style)
        return name

    def tokens(self) -> dict:
        return self._palette(self.current)
