"""CopyDesk（跟单台） · 桌面界面（PySide6）。

分层：`feed` / `api_feed` 取数，`copy_engine` 决策，`position_ledger` 重放，
`pnl_tracker` 记账，`state_store` 持久化；本文件只做界面与线程编排，
不含任何跟单判定。

线程模型：网络与引擎全部在后台线程跑，界面线程只消费 `self.events` 队列；
所有跨线程数据以「纯 dict 快照」传递，不共享 Qt 对象。

主题用 QSS 表达：`QApplication.setStyleSheet()` 一次整体替换，Qt 在同一绘制
周期内重建整棵控件树的样式，不存在「一部分先变、一部分后变」的中间态。

运行： py -3.12 gui.py
自测： py -3.12 gui.py --selftest
"""
from __future__ import annotations

import argparse
import ctypes
import json
import logging
import os
import queue
import re
import subprocess
import sys
import tempfile
import threading
import time
from collections import deque
from datetime import datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path

# GUI 进程（pythonw）拉起 powercfg / powershell 这类控制台程序时，Windows
# 会为子进程新建一个控制台窗口，一闪而过。统一隐藏，避免"弹黑框"错觉。
_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "vendor"))

# PySide6 是可选依赖：没装就退出码 3，让 run_all.py 标 SKIP 而不是 FAIL。
try:
    import PySide6  # noqa: F401
except ImportError:      # pragma: no cover
    print("未安装 PySide6，Qt 界面不可用；"
          "py -3.12 -m pip install PySide6 后可启用")
    raise SystemExit(3)

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import (QColor, QFont, QIcon, QLinearGradient, QPainter,
                           QPainterPath, QPen, QTextCharFormat, QTextCursor)
from PySide6.QtWidgets import (QAbstractItemView, QApplication,
                               QComboBox, QFrame, QGridLayout, QHBoxLayout,
                               QHeaderView, QLabel, QLineEdit,
                               QInputDialog, QMessageBox, QProgressBar,
                               QPushButton, QScrollArea,
                               QSizePolicy, QStatusBar, QTabWidget,
                               QTableWidget, QTableWidgetItem, QTextEdit,
                               QVBoxLayout, QWidget)

from core import desktop
from core.version import VERSION
from ui import sounds
from core.targets import binance_id

try:                       # 同上：非 Windows 上 ctypes.wintypes 会抛 ValueError
    import ctypes.wintypes
except (ImportError, ValueError):        # pragma: no cover
    ctypes.wintypes = None

from account import AccountProbe, load_env
from better_executor import BetterPriceExecutor
from copy_engine import CopyEngine, MemoryBroker, target_position
from feed import (EXAMPLE_PORTFOLIO_ID, WEB_SAMPLE, Fill, Rule,
                  entry_limit_price, parse)
from pnl_tracker import curve_stats
from pnl_tracker import snapshot as pnl_snapshot
from pnl_tracker import trades_from_actions
from sim_portfolio import SimPortfolio
from theme_qss import CURRENT, THEMES, ThemeManager
import i18n
from network import routes
from risk.monitor import Monitor
from risk.limits import Limits
from ui.network_panel import NetworkPanel
from ui.terminal import Terminal
from ui.navigation import Navigation, icon
from ui.table import DataTable
from ui.session import SessionMixin
from core.lead import LeadFeedMixin
from PySide6.QtGui import QKeySequence, QShortcut

CONFIG_FILE = desktop.DATA / "gui-config.json"
ENV_FILE = desktop.DATA / ".env"
STATE_FILE = desktop.DATA / "state.db"
# 界面日志同时落盘一份。只放内存的话，程序重启后「昨晚到底跑没跑、
# 有没有取数失败」就查不到了 —— 错过一次开仓只能靠猜。
LOG_DIR = desktop.DATA / "logs"
LOG_FILE = LOG_DIR / "gui.log"


# 自绘标题栏高度（逻辑像素）。WM_NCHITTEST 要用它判断「这一下是不是在拖窗口」
TITLEBAR_H = 56
# 无边框窗口的四边缩放热区
RESIZE_MARGIN = 5

# Win32 消息与命中测试码。窗口无边框后，这些部位由我们自己回答，
# 见 App.nativeEvent()。
WM_NCHITTEST = 0x0084
WM_GETMINMAXINFO = 0x0024
WM_NCLBUTTONDBLCLK = 0x00A3
WM_LBUTTONDBLCLK = 0x0203
HTCLIENT, HTCAPTION = 1, 2
HTLEFT, HTRIGHT, HTTOP, HTTOPLEFT = 10, 11, 12, 13
HTTOPRIGHT, HTBOTTOM, HTBOTTOMLEFT, HTBOTTOMRIGHT = 14, 15, 16, 17

# ---------------------------------------------------------------- 配置契约
# 新增配置项：加进 DEFAULTS、在 _build_* 里放控件、登记到 self._inputs /
# _checks / _combos、在 _load_config() 补合法性校验。少一步旧配置文件就会
# 静默缺键。
DEFAULTS = {
    "symbol_limit": "0", "total_limit": "0", "leverage_limit": "125",
    "route_mode": "auto", "route_address": "", "user_stream": False,
    # 跟单目标：币安带单本链接里的纯数字 portfolioId，可在「运行配置」里改。
    "portfolio_id": EXAMPLE_PORTFOLIO_ID,
    # 昵称是 detail 接口的自动缓存，附带它所属的 portfolioId 防止换人后串名。
    "lead_nickname": "",
    "lead_nickname_pid": "",
    "sound_enabled": True,
    "sound_tone": sounds.DEFAULT,
    "poll_interval_s": "30", "signal_max_age_s": "240",
    "log_max_rows": "500",
    "improve_pct": "0.3",
    "slippage_tol_pct": "0.3",
    "better_price_enabled": True,
    "mode": "watch",
    # 涨跌配色：binance = 涨绿跌红（币安习惯），cn = 涨红跌绿
    "color_scheme": "binance",
    # Copy size and order leverage are separate. Only copy size scales target quantities.
    "copy_multiplier": 1,
    "leverage": "20",
    "theme": "dark",
    # 界面语言：zh=中文，en=English。设置页可切换，即时生效。
    "language": "zh",
    # 程序启动后自动开始监控。关掉的话每次都要手点「开始监控」，
    # 忘了就是整夜不跟 —— 2026-11-14 凌晨那次漏单就是这么来的。
    "auto_poll": True,
    # 开机自启：由配置写/删启动文件夹里的快捷方式，不要去手工改那个目录
    "autostart": False,
    # 轮询期间阻止系统睡眠（允许息屏）。系统一睡 socket 全断，醒来信号已过期
    "keep_awake": True,
    # 每轮按账本对账补差：漏掉一条开仓后，仓位靠它自愈补回等比目标
    "rebalance": True,
    # 管理额度（USDT）。0 = 用账户全部权益；> 0 = 只按这个额度等比，
    # 相当于「可用余额 100 U 里只划 50 U 给本程序」。超出可用余额时
    # 实际按可用余额封顶 —— 不能凭空放大仓位。
    "managed_capital": "0",
    # 爆仓保护阈值（%，上限值）。距爆仓小于它就主动市价平掉本程序的份额，
    # 不等交易所强平（强平按整个 symbol 平，会连带别的份额）。0 = 关闭。
    # 实际阈值再被杠杆压一道：20x 下最多 2.5%（开仓距离 4.6% 的一半）。
    "liq_guard_pct": "90",
}

class LedgerOwnerError(ValueError):
    """The saved trader cannot safely be inferred from this ledger."""


def _profile_count(key, value):
    floor, ceiling = ((5, int(threading.TIMEOUT_MAX)) if key == "poll_interval_s"
                      else (100, sys.maxsize))
    count = max(floor, int(float(value)))
    if count > ceiling:
        raise ValueError(key)
    return count


# ---------------------------------------------------------------- 电源
# 需求只有一条：**系统别睡**。系统一睡 socket 全断、定时器全停，醒来时信号
# 已经过了 15 分钟有效期，等于整夜没跟。显示器则是另一回事 —— 挂一夜必须
# 能熄屏，否则整间屋子亮着没法睡觉。
#
# Windows 把这两件事拆成两个独立请求（PowerRequestSystemRequired /
# PowerRequestDisplayRequired），所以走 Power Request API 只申请「系统」，
# 显示器超时完全不受影响。原来的 SetThreadExecutionState(ES_SYSTEM_REQUIRED)
# 文档上也说不管显示器，但实测在部分机器上会连带把屏幕顶住；而且它是线程级
# 的，状态跟着线程生死，语义不如显式句柄干净。
# 验证方法（管理员命令行，轮询中执行）：`powercfg -requests`
#   SYSTEM 段应有本进程，DISPLAY 段必须为空。
POWER_REQUEST_CONTEXT_VERSION = 0
POWER_REQUEST_CONTEXT_SIMPLE_STRING = 0x1
POWER_REQUEST_SYSTEM_REQUIRED = 2

# 兜底用：Power Request 建不出来（极老的系统）才退回执行状态标志，
# 同样只申请系统、**不加** ES_DISPLAY_REQUIRED。
ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001


class _PRDetailed(ctypes.Structure):
    _fields_ = [("LocalizedReasonModule", ctypes.c_void_p),
                ("LocalizedReasonId", ctypes.c_ulong),
                ("ReasonStringCount", ctypes.c_ulong),
                ("ReasonStrings", ctypes.POINTER(ctypes.c_wchar_p))]


class _PRReason(ctypes.Union):
    _fields_ = [("Detailed", _PRDetailed),
                ("SimpleReasonString", ctypes.c_wchar_p)]


class _PowerReasonContext(ctypes.Structure):
    """REASON_CONTEXT。只在 SIMPLE_STRING 模式下用，字符串必须是活着的
    Python 对象 —— 所以下面把整个结构体挂进 _power_req 里一起持有。"""
    _fields_ = [("Version", ctypes.c_ulong),
                ("Flags", ctypes.c_ulong),
                ("Reason", _PRReason)]


_power_req: dict = {"handle": None, "ctx": None}


def _power_request(on: bool) -> bool:
    k32 = ctypes.windll.kernel32
    if on:
        if _power_req["handle"]:
            return True
        ctx = _PowerReasonContext()
        ctx.Version = POWER_REQUEST_CONTEXT_VERSION
        ctx.Flags = POWER_REQUEST_CONTEXT_SIMPLE_STRING
        ctx.Reason.SimpleReasonString = "CopyDesk：轮询期间保持系统唤醒"
        k32.PowerCreateRequest.restype = ctypes.c_void_p
        h = k32.PowerCreateRequest(ctypes.byref(ctx))
        if not h:
            return False
        if not k32.PowerSetRequest(ctypes.c_void_p(h),
                                   POWER_REQUEST_SYSTEM_REQUIRED):
            k32.CloseHandle(ctypes.c_void_p(h))
            return False
        _power_req["handle"], _power_req["ctx"] = h, ctx
        return True
    h = _power_req["handle"]
    if not h:
        return True
    k32.PowerClearRequest(ctypes.c_void_p(h), POWER_REQUEST_SYSTEM_REQUIRED)
    k32.CloseHandle(ctypes.c_void_p(h))
    _power_req["handle"] = _power_req["ctx"] = None
    return True


def sleep_already_disabled() -> bool:
    """电源方案里「睡眠」已经是「从不」时返回 True（交流/直流都算）。

    这种机器上申请唤醒请求是纯冗余：系统本来就不睡，却平白多一个
    「可能有副作用」的句柄。既然不需要，就一条请求都不申请。

    用 powercfg 而不是 powrprof 的 ctypes 绑定：输出里的十六进制和 GUID 都是
    ASCII，不受系统语言影响；为读一个整数写三四十行结构体不划算。
    `STANDBYIDLE` 输出里最后两个 `0x` 值就是当前交流 / 直流设置。
    """
    if sys.platform != "win32":
        return False
    try:
        r = subprocess.run(
            ["powercfg", "-query", "SCHEME_CURRENT", "SUB_SLEEP", "STANDBYIDLE"],
            capture_output=True, timeout=10, creationflags=_NO_WINDOW)
    except (OSError, subprocess.SubprocessError):
        return False
    if r.returncode != 0:
        return False
    vals = re.findall(r"0x([0-9a-fA-F]{8})\b",
                      r.stdout.decode("ascii", "replace"))
    return len(vals) >= 2 and all(int(v, 16) == 0 for v in vals[-2:])


def set_keep_awake(on: bool) -> str:
    """申请 / 释放「保持系统唤醒」。不碰显示器。

    Windows 电源方案无需申请时返回 skip。
    """
    if sys.platform != "win32":
        return desktop.inhibit(on)
    if on and sleep_already_disabled():
        return "skip"
    try:
        if _power_request(on):
            return "on" if on else "off"
    except (AttributeError, OSError):
        pass
    flags = ES_CONTINUOUS | (ES_SYSTEM_REQUIRED if on else 0)
    try:
        ctypes.windll.kernel32.SetThreadExecutionState(ctypes.c_uint(flags))
    except (AttributeError, OSError) as e:
        return f"fail {type(e).__name__}"
    return "on" if on else "off"


def app_icon(light=False):
    if light:
        return QIcon(str(ROOT / ("icon-light.svg" if desktop.FROZEN else "desktop/icon-light.svg")))
    # desktop/build.py renders the packaged icon from this same SVG.
    return QIcon(str(ROOT / ("icon.png" if desktop.FROZEN else "desktop/icon.svg")))


class QueueLogHandler(logging.Handler):
    def __init__(self, out: queue.Queue):
        super().__init__(level=logging.INFO)
        self.out = out
        # 级别在表格里是独立一列，正文里再带一次 "INFO " 就是重复
        self.setFormatter(logging.Formatter("%(message)s"))

    def emit(self, record):
        self.out.put(("log", record.levelname, self.format(record)))


from ui.events import EventChannel
from ui.window_frame import TerminalWindow
from core.timing import next_poll_wait
from core.entry_window import parse_age_limit
from core.sizing import parse_multiplier
from ui.widgets import (MONO_FAMILY, NUM_FONT, MODES, PCT_TEXT, MODE_TEXT, MODE_SHORT, as_bool, label, hline, card, scroll_host, repolish, ComboBox, WinButton, norm_capital, basis_of, _wall_of, EquityCurve, _price, _qty)
from ui.portfolio import PortfolioMixin
from ui.operations import OperationsMixin
from core.execution import ExecutionMixin
from ui.settings import SettingsMixin


class App(LeadFeedMixin, SessionMixin, PortfolioMixin, OperationsMixin, ExecutionMixin, SettingsMixin, TerminalWindow):
    def __init__(self, enable_store: bool = True):
        super().__init__()
        self.setWindowTitle("CopyDesk（跟单台）")
        area = self.screen().availableGeometry()
        self.resize(min(1380, area.width()-40), min(860, area.height()-48))
        self.setMinimumSize(980, 600)

        self.theme = ThemeManager(QApplication.instance())
        self.theme.apply("dark")

        self.events = EventChannel(self)
        self.events.ready.connect(self._drain_events, Qt.QueuedConnection)
        self._waiting_batch = None
        self._last_perf_fetch = None
        self.running = threading.Event()
        # 跟单开关：与 running（轮询）独立。默认只监控、不下单，必须用户
        # 手动点「检查并跟单」才跟。改这个标志不需要动轮询线程。
        self.following = False
        # running 是「是否轮询中」的标志，轮询期间一直 set；不能用它来 wait，
        # Event.wait() 在已 set 时会立刻返回。等待要用这个独立的唤醒事件。
        self._poll_wake = threading.Event()
        self._generation = 0
        self._snapshot_generation = -1
        self._snapshot_time = 0
        self._snapshot_pid = self._snapshot_config = None

        self.env_keys = load_env()
        self.cfg = self._load_config()
        routes.configure(routes.Route(self.cfg["route_mode"], self.cfg["route_address"]))
        self.monitor = Monitor(self)
        self.log_records: deque[tuple[str, str, str]] = deque(
            maxlen=int(self.cfg["log_max_rows"]))
        self.theme.set_scheme(self.cfg.get("color_scheme", "binance"))
        self.theme.apply(self.cfg["theme"])

        self.store = None
        # 只有「真正的用户实例」才允许写 gui-config.json。自检与离屏截图
        # 都跑 enable_store=False，以前它们会经 _toggle_theme → _save_config
        # 把控件里的临时值写回真实配置（实测把「更优幅度」写成了 3）。
        self._config_writable = bool(enable_store)
        if enable_store:
            from state_store import StateStore
            self.store = StateStore(STATE_FILE)
            try:
                self._recover_ledger_owner()
            except LedgerOwnerError:
                self.store.close()
                raise
        # 上一轮的快照。首轮之前也必须存在 —— 盈亏账本要拿它算「平仓前的
        # 开仓均价」，`_refresh_sim` 也直接取用，不能等到第一轮才赋值。
        self._last_positions: list = []
        self._last_fills: list = []
        self._last_pnl: dict = {}
        self._pnl_avail = 0.0          # 可用余额，只在非 dry-run 有值
        self._pnl_last_write = 0.0     # 快照写库节流
        self._pnl_last_prune = 0.0
        self._sim_equity_live = 0.0     # dry-run 下模拟账户权益（下单基准）
        self._wallet_equity = 0.0       # 账户钱包总额（未经额度裁剪）
        # 曲线缓存：只在写库后回读，不再每轮拉库
        self._pnl_curve: list = []
        self._pnl_hist: list = []
        # 本轮实时标记价快照：界面线程渲染「应开」时复用，和引擎下单价同口径
        self._last_marks: dict[str, float] = {}
        self._pnl_realized = 0.0
        self._pnl_last_equity = 0.0
        self.last_meta: dict = {}
        self._cfg: dict = {}
        # 真实模式下必须读到账户余额才允许开仓，见 _apply_runtime()。
        self._equity_verified = False
        self._sync_failed = self._fetch_busy = False
        self._engine_busy = False
        self._dropped_batches = 0
        # 手动操作后请求刷新：若引擎正忙就置位，engine_done 时补刷，
        # 避免「追单/平仓后没即时反馈，切页才更新」。
        self._pending_refresh = False
        self.api = None
        self._api_lock = threading.RLock()
        self._detail_cache: dict | None = None
        self._detail_ts = 0.0
        # 带单员区间表现（来自平台 performance 接口，不自己算）。
        self._lead_perf: dict = {}
        self._lead_perf_range = "30D"
        self._wallet_missing: set[str] = set()

        # 表格与播报的数据源：主题切换时要按新色板整份重涂，
        # 所以必须留原始数据，不能只依赖控件里已有的 item。
        self._fills_rows: list[tuple[tuple, str]] = []
        self._pending_rows: list[tuple[tuple, str]] = []
        # 每条操作 / 出入金是一组块。渲染时**组倒序**：最新的组画在最上面，
        # 组内保持原顺序（标题 → 明细 → 时间），否则一条播报会被拆散。
        self._announce_groups: list[list[tuple[str, str]]] = []
        self._announce_block_count = 0
        self._announced: deque[str] = deque(maxlen=200)
        self._last_sound = 0.0
        # (portfolioId, 昵称)：只有接口真的返回过昵称才填，标题据此显示
        self._lead_verified: tuple[str, str] = ("", "")
        self._lead_name_try = 0.0
        # 离屏实例（自检、截图）不发起任何网络请求
        self._net_allowed = bool(enable_store)
        # 自检会灌一整批样本事件，静音掉，免得跑一次回归响一串
        self._mute_sound = False
        # 自检 / 离屏实例打开它：不请求真实行情接口（首次 TLS 可能十几秒）
        self._offline = False

        self._build_widgets()
        for i, button in enumerate(self.navigation.items):
            key = f"Ctrl+{i+1}"
            button.setAccessibleName(button.text())
            QShortcut(QKeySequence(key), self, activated=lambda i=i: self._binance_tab(i))
        self.terminal.toggle.setShortcut(QKeySequence("Ctrl+B"))
        QShortcut(QKeySequence("F5"), self, activated=self._refresh_active)
        self._wire_logging()
        # 去重表要从库里恢复：只用内存 deque 的话，重启后会把历史事件
        # 重新当成新操作播一遍。
        self._load_announced()
        self._init_runtime()
        # 引擎已从库恢复未成交挂单：首轮快照前就显示出来，
        # 不必等一次轮询「重新对比」才出现。
        self._sync_pending_rows()
        self._on_price_mode_change()
        self._on_mode_change()
        self._refresh_cfg()
        self._redraw_log()
        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._refresh_clock)
        self._timer.start()
        self.terminal.refresh(self)
        if enable_store:
            self.monitor.worker.start()

        self._log("INFO", "就绪" + ("，已恢复上次运行状态"
                                  if not self.engine.needs_baseline
                                  else "，首轮建立基线，仅监控"))
        self._log("INFO", f"跟单目标 portfolioId={self.cfg['portfolio_id']}")
        # 启动目录可能拒绝写入。仅在用户切换开机自启时修改快捷方式。
        if enable_store and self.cfg.get("autostart") and not STARTUP_LNK.exists():
            self.statusBar().showMessage(i18n.translate("开机自启快捷方式缺失，请在设置中重新开启"), 10000)
        if self._profile_recovered:
            msg = "已暂停自动监控。配置缺失或异常，请核对带单员和交易参数后保存。"
            self._log("WARN", msg)
            self.statusBar().showMessage(i18n.translate(msg), 15000)
        else:
            self._refresh_lead_name()
        self._apply_language(i18n.get_language())

    # ---------- 配置 ----------
    def _has_credentials(self) -> bool:
        """界面里填了、或环境/.env 里存了密钥对，才算有凭证。"""
        key = self._inputs["api_key"].text().strip() if hasattr(self, "_inputs") else ""
        secret = self._inputs["api_secret"].text().strip() if hasattr(self, "_inputs") else ""
        if key and secret:
            return True
        if os.getenv("BINANCE_API_KEY") and os.getenv("BINANCE_API_SECRET"):
            return True
        if not ENV_FILE.exists():
            return False
        found = set()
        for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.strip().startswith("#"):
                k, v = line.split("=", 1)
                if v.strip():
                    found.add(k.strip())
        return {"BINANCE_API_KEY", "BINANCE_API_SECRET"} <= found

    def _setup_ready(self) -> tuple[bool, str]:
        """轮询前置门禁：公开监控只要求带单员 ID，交易账户另需绑定凭证。

        首次打开程序时 AE 的 portfolioId 还是示例值、也没有 Key，直接轮询
        只会一轮轮取数失败 / 空跑。这里给出明确原因，让界面把用户带到
        「运行配置」页先把两件事做好。用 cfg 里的值判断而不是输入框：
        main() 在控件建好后调用，配置已经 load 完毕。
        """
        pid = str(self.cfg.get("portfolio_id") or "").strip()
        if (not pid.isdigit() or len(pid) < 10
                or pid == EXAMPLE_PORTFOLIO_ID):
            return False, "在设置中选择币安带单员，或切换至 OKX"
        if self.cfg.get("mode") in ("testnet", "live") and not self._has_credentials():
            return False, ("请先在「运行配置 → 交易接入」绑定 "
                           "API Key / Secret 并点「保存并连接」")
        return True, ""

    def _prompt_setup(self, reason: str) -> None:
        """配置未就绪：切到「运行配置」页，状态栏和日志都给出指引。"""
        self._log("WARN", f"未开始监控：{reason}")
        if hasattr(self, "status"):
            i18n.set_text(self.status, f"未就绪 · {reason}")
        if hasattr(self, "nb"):
            self.nb.setCurrentWidget(self.settings_pages)
            self.settings_pages.setCurrentIndex(0)

    def _note_setup_ready(self) -> None:
        """配置刚变就绪时提示一次，告诉用户现在可以点「开始监控」。"""
        ready, _ = self._setup_ready()
        if ready and not self.running.is_set() and hasattr(self, "status"):
            i18n.set_text(self.status, "配置就绪 · 点「开始监控」获取数据")

    def _recover_ledger_owner(self):
        # A missing or mismatched profile is never an explicit trader switch.
        # The normal switch action already updates the ledger before saving.
        saved = self.store.get("lead_portfolio_id", "")
        if not saved or saved in (EXAMPLE_PORTFOLIO_ID, self.cfg["portfolio_id"]):
            return
        if not re.fullmatch(r"[0-9]{10,24}", str(saved)):
            raise LedgerOwnerError("无法确认账本的带单员 ID。请核对配置并恢复配套的账本备份。")
        self.cfg.update(portfolio_id=str(saved), mode="watch", auto_poll=False,
                        lead_nickname="", lead_nickname_pid="")
        self._profile_recovered = True

    def _should_auto_monitor(self, args):
        return (not self._profile_recovered and not args.no_auto_poll
                and (args.autostart or as_bool(self.cfg.get("auto_poll"), True)))

    def _load_config(self) -> dict:
        self._profile_recovered = False
        cfg = dict(DEFAULTS)
        if CONFIG_FILE.exists():
            try:
                saved = json.loads(CONFIG_FILE.read_text(encoding="utf-8-sig"))
                if not isinstance(saved, dict):
                    raise ValueError("invalid profile")
                for k in DEFAULTS:
                    if k in saved:
                        cfg[k] = saved[k]
            except (ValueError, OSError):
                self._profile_recovered = True
        for key, default in DEFAULTS.items():
            if isinstance(cfg[key], (list, dict)) or cfg[key] is None:
                cfg[key] = default
                self._profile_recovered = True
        for key, limit in (("improve_pct", 20), ("slippage_tol_pct", 20), ("liq_guard_pct", 100),
                           ("managed_capital", 1e9)):
            try:
                value = float(str(cfg[key]).strip() or ("0" if key == "managed_capital" else ""))
                if not 0 <= value <= limit:
                    raise ValueError
                cfg[key] = str(cfg[key]).strip()
            except (ValueError, OverflowError):
                cfg[key] = DEFAULTS[key]
                self._profile_recovered = True
        try:
            cfg["copy_multiplier"] = parse_multiplier(cfg["copy_multiplier"])
        except ValueError:
            cfg["copy_multiplier"] = 1
            self._profile_recovered = True
        if cfg["mode"] not in MODES:
            cfg["mode"] = DEFAULTS["mode"]
        if cfg["theme"] not in THEMES:
            cfg["theme"] = DEFAULTS["theme"]
        if str(cfg.get("language", "")).lower() not in ("zh", "en"):
            cfg["language"] = DEFAULTS["language"]
        i18n.set_language(cfg["language"])
        if cfg["mode"] in ("testnet", "live") and not self._has_credentials():
            cfg["mode"] = DEFAULTS["mode"]
        cfg["better_price_enabled"] = as_bool(cfg["better_price_enabled"], True)
        cfg["sound_enabled"] = as_bool(cfg["sound_enabled"], True)
        if str(cfg["sound_tone"]) not in sounds.TONES:
            cfg["sound_tone"] = sounds.DEFAULT
        for k in ("auto_poll", "autostart", "keep_awake", "rebalance"):
            cfg[k] = as_bool(cfg[k], DEFAULTS[k])
        if str(cfg.get("color_scheme")).lower() not in ("binance", "cn"):
            cfg["color_scheme"] = DEFAULTS["color_scheme"]
        try:
            cfg["leverage"] = str(min(125, max(1, int(float(cfg["leverage"])))))
        except (ValueError, TypeError, OverflowError):
            self._profile_recovered = True
            cfg["leverage"] = DEFAULTS["leverage"]
        cfg["managed_capital"] = norm_capital(cfg.get("managed_capital", "0"))
        cfg["portfolio_id"] = str(cfg["portfolio_id"]).strip()
        if not re.fullmatch(r"[0-9]{10,24}", cfg["portfolio_id"]):
            cfg["portfolio_id"] = DEFAULTS["portfolio_id"]
            self._profile_recovered = True
        for key in ("poll_interval_s", "log_max_rows"):
            try:
                cfg[key] = str(_profile_count(key, cfg[key]))
            except (ValueError, TypeError, OverflowError):
                self._profile_recovered = True
                cfg[key] = DEFAULTS[key]
        try:
            cfg["signal_max_age_s"] = str(parse_age_limit(cfg["signal_max_age_s"]))
        except ValueError:
            cfg["signal_max_age_s"] = DEFAULTS["signal_max_age_s"]
            self._profile_recovered = True
        if self._profile_recovered:
            cfg.update(mode="watch", auto_poll=False)
        return cfg

    def _save_config(self, *, lead_id=None):
        route = self.network_panel.route()
        try:
            route.resolve()
        except ValueError as exc:
            self.nb.setCurrentWidget(self.settings_pages)
            self.settings_pages.setCurrentIndex(1)
            self.network_panel.show_result(str(exc))
            self._log("ERROR", str(exc))
            return
        try:
            age_limit = parse_age_limit(self._inputs["signal_max_age_s"].text())
            Limits.parse({key: self._inputs[key].text() for key in ("symbol_limit", "total_limit", "leverage_limit")})
        except (ValueError, OverflowError) as exc:
            self.nb.setCurrentWidget(self.settings_pages)
            self.settings_pages.setCurrentIndex(2)
            self.statusBar().showMessage(i18n.translate(f"限制设置无效 · {exc}"), 5000)
            self._log("ERROR", str(exc))
            return
        data = {}
        for k in DEFAULTS:
            if k == "theme":
                data[k] = self.theme.current
            elif k in self._checks:
                data[k] = bool(self._checks[k].isChecked())
            elif k in self._combos:
                _combo = self._combos[k]
                # 显示文本可能是中文（配色/语言下拉），落盘必须用内部值，
                # 否则重启后合法性校验会把它重置成默认值。
                _data = _combo.currentData()
                data[k] = _data if _data is not None else _combo.currentText()
            elif k in self._inputs:
                data[k] = self._inputs[k].text().strip()
            elif k in ("lead_nickname", "lead_nickname_pid"):
                data[k] = self.cfg.get(k, "")
            else:
                data[k] = self.cfg.get(k, DEFAULTS.get(k, ""))
        data["copy_multiplier"] = parse_multiplier(data["copy_multiplier"])
        if self.following and data["copy_multiplier"] != self.rule.copy_multiplier:
            self._explain("请先停止跟单再修改跟单倍数")
            return
        if data.get("mode") not in MODES:
            data["mode"] = DEFAULTS["mode"]
        if data["mode"] in ("testnet", "live") and not self._has_credentials():
            data["mode"] = "watch"
        for key in ("poll_interval_s", "log_max_rows"):
            try:
                data[key] = str(_profile_count(key, data[key]))
            except (ValueError, TypeError, OverflowError):
                data[key] = DEFAULTS[key]
        # 额度写盘前必须规范化：`abc` / `-5` 原样落盘会在重启后
        # 变成「静默全额管理」或让轮询彻底起不来。
        data["managed_capital"] = norm_capital(data.get("managed_capital"))
        # 实盘不允许在运行中改金额：改额度会立刻改仓位基准与止损基准，
        # 还会让净值曲线 rebase，正在持仓时误改后果不可逆。金额只能在
        # 非实盘下设定好再切实盘；这里即使输入框被绕过也强制保留原值。
        if data["mode"] == "live":
            kept = norm_capital(self.cfg.get("managed_capital") or "0")
            if kept != data["managed_capital"]:
                self._log("WARN", "实盘模式禁止修改跟单金额，已保留原值 "
                                  f"{kept} U（如需调整请先切到公开监控）")
            data["managed_capital"] = kept
        # An unrelated save must never adopt a half-edited portfolio ID.
        if lead_id is not None and lead_id != self.cfg["portfolio_id"]:
            if not self._switch_lead(lead_id, self.cfg["portfolio_id"]):
                self.statusBar().showMessage(i18n.translate("带单员切换失败，请查看事件日志"), 5000)
                return
        for key in ("portfolio_id", "lead_nickname", "lead_nickname_pid"):
            data[key] = self.cfg.get(key, "")

        if self.running.is_set():
            set_keep_awake(as_bool(data.get("keep_awake"), True))
        startup_warning = self._save_autostart(data)
        if route.mode != "custom":
            data["route_address"] = self.cfg.get("route_address", "")
        routes.configure(route)
        if str(age_limit) != str(self.cfg["signal_max_age_s"]):
            self.rule.signal_max_age_s = age_limit
        data["signal_max_age_s"] = str(age_limit)
        self.cfg.update({k: v for k, v in data.items() if k in DEFAULTS})
        self.monitor.changed.set()
        # 配色是「立即生效」的东西：保存完还要等下一轮才变，用户会以为没生效。
        self.theme.set_scheme(self.cfg.get("color_scheme", "binance"))
        self._recolor()
        # 语言切换同样即时生效：先 set 再整棵树重贴文本。
        new_lang = str(self.cfg.get("language", "zh")).lower()
        if new_lang != i18n.get_language():
            self._apply_language(new_lang)
        # 杠杆要立刻进 rule：仓位对账页的保证金/可用额用的就是它，
        # 等下一轮才更新的话，用户会以为改了没生效。
        try:
            self.rule.leverage = min(
                125, max(1, int(float(self.cfg.get("leverage") or 20))))
        except (TypeError, ValueError):
            self.rule.leverage = 20
        # 管理额度也立刻生效：等下一轮才变的话，用户会以为没保存上。
        try:
            self.engine.liq_guard_pct = float(
                self.cfg.get("liq_guard_pct") or 0)
        except (TypeError, ValueError):
            self.engine.liq_guard_pct = 0.0
        # 份额改了要立刻进引擎（它是全仓下的止损基准），不必等下一轮。
        try:
            _cap = float(self.cfg.get("managed_capital") or 0)
        except (TypeError, ValueError):
            _cap = 0.0
        _wallet = float(getattr(self, "_wallet_equity", 0.0) or 0.0)
        if self.mode_box.currentData() in ("testnet", "live") and _wallet > 0:
            self.rule.my_equity = basis_of(_wallet, _cap)
        self.rule.copy_multiplier = data["copy_multiplier"]
        self.engine.limits = Limits.parse(data)
        self.engine.margin_budget = _cap if _cap > 0 else self.rule.my_equity
        self._refresh_sim()
        if not self._config_writable:
            return
        tmp = CONFIG_FILE.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2),
                       encoding="utf-8")
        tmp.replace(CONFIG_FILE)
        self._profile_recovered = False
        if self._refresh_cfg():
            draft = self.edit_pid.text().strip()
            message = ("设置已保存，带单员 ID 需单独应用"
                       if draft and draft != self.cfg["portfolio_id"] else "设置已保存")
            self.statusBar().showMessage(i18n.translate(startup_warning or i18n.translate(message)), 10000 if startup_warning else 3500)
            return True

    def _save_autostart(self, data):
        old = as_bool(self.cfg.get("autostart"), False)
        wanted = as_bool(data.get("autostart"), False)
        if not self._config_writable or wanted == old:
            return ""
        state = sync_autostart(wanted)
        if state in ("已开启", "已关闭"):
            self._log("INFO", f"开机自启：{state}")
            return ""
        data["autostart"] = old
        self.cb_autostart.setChecked(old)
        detail = state.removeprefix("fail ")
        warning = f"开机自启设置未更改 · {detail}"
        self._log("WARN", warning)
        return warning

    # ---------- 取值适配 ----------
    # ---------- 界面 ----------
    def _lead_display(self) -> str:
        """只显示**本次会话确认过**的带单员。

        配置文件里的 `lead_nickname` 是上次运行留下的缓存，可能是别人的、
        也可能早被改名；拿它填标题等于把旧数据当事实。确认的唯一来源是
        一次成功的接口返回（`_set_lead_nickname`），没确认就明确写「未连接」。
        """
        pid = str(self.cfg.get("portfolio_id") or "")
        v_pid, nick = self._lead_verified
        if nick and v_pid == pid:
            return f"{nick} · {pid[-6:]}"
        return "未连接"

    def _set_lead_nickname(self, nick: str) -> None:
        nick = str(nick or "").strip()
        if not nick or nick == "-":
            return
        pid = str(self.cfg.get("portfolio_id") or "")
        # 先记「本次会话已确认」，标题才有东西可显示
        self._lead_verified = (pid, nick)
        self.lead_title.setVisible(not self.okx_button.isChecked())
        self.lead_title.setProperty("keepNativeLanguage", True)
        self.lead_title.setText(self._lead_display())
        if (str(self.cfg.get("lead_nickname") or "") == nick
                and str(self.cfg.get("lead_nickname_pid") or "") == pid):
            return
        self.cfg["lead_nickname"] = nick
        self.cfg["lead_nickname_pid"] = pid
        if self._profile_recovered:
            return
        # 只写昵称两个键。绝不能调 _save_config()：它会把界面里的其它配置
        # （尤其 portfolio_id）一并写回，覆盖用户在文件里改过但当前实例还没
        # 重载的值 —— live 模式下会跟错交易员。
        try:
            data = (json.loads(CONFIG_FILE.read_text(encoding="utf-8-sig"))
                    if CONFIG_FILE.exists() else {})
            if not isinstance(data, dict):
                return
            data["lead_nickname"] = nick
            data["lead_nickname_pid"] = pid
            tmp = CONFIG_FILE.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2),
                           encoding="utf-8")
            tmp.replace(CONFIG_FILE)
        except (OSError, ValueError) as e:
            self._log("WARN", f"昵称缓存写入失败（不影响运行）：{e}")

    def _ensure_lead_name(self) -> None:
        """未确认时补拉昵称，节流 30 秒一次。"""
        # 自检 / 离屏渲染不许联网：那些路径用 enable_store=False 起界面
        if not self._net_allowed:
            return
        if self._lead_verified[0] == str(self.cfg.get("portfolio_id") or ""):
            return
        now = time.monotonic()
        if now - self._lead_name_try < 30:
            return
        self._lead_name_try = now
        self._refresh_lead_name()

    def _refresh_lead_name(self) -> None:
        """启动或换人后主动拉一次 detail，立刻显示名字，不等 30 秒轮询。"""
        self.lead_title.setText(self._lead_display())
        pid = str(self.cfg.get("portfolio_id") or "")
        if (not self._net_allowed or self._offline or pid == EXAMPLE_PORTFOLIO_ID
                or not pid.isdigit() or len(pid) < 10):
            return

        def worker():
            try:
                from api_feed import LeadApi
                d = LeadApi(pid).detail()
                nick = d.get("nickname")
                if nick and nick != "-":
                    self.events.put(("lead_name", pid, nick))
                else:
                    self.events.put(("lead_name_error", pid, "接口未返回昵称"))
            except Exception as e:
                self.events.put(("lead_name_error", pid,
                                 f"{type(e).__name__}: {e}"))

        threading.Thread(target=worker, daemon=True).start()

    # ---------- 搭界面 ----------
    def _build_widgets(self):
        central = QWidget()
        central.setObjectName("root")
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # 自绘标题栏：窗口无边框，这一条由 QSS 上色，跟着主题走。
        self.titlebar = QWidget()
        self.titlebar.setObjectName("titlebar")
        # 纯 QWidget 要靠这个属性才会画 QSS 里的 background-color
        self.titlebar.setAttribute(Qt.WA_StyledBackground, True)
        self.titlebar.setFixedHeight(TITLEBAR_H)
        head = QHBoxLayout(self.titlebar)
        head.setContentsMargins(18, 0, 10, 0)
        head.setSpacing(4)
        mark = self.brand_mark = QLabel()
        mark.setFixedSize(32, 32)
        mark.setToolTip(f"CopyDesk v{VERSION}\n{ROOT}")
        head.addWidget(mark)
        head.addSpacing(2)
        head.addWidget(label("CopyDesk", "h1"))
        from PySide6.QtWidgets import QStackedWidget
        from ui.okx_page import OkxPage
        markets = QFrame()
        markets.setFixedHeight(34)
        markets.setProperty("marketSwitch", True)
        markets.setObjectName("segments")
        switches = QHBoxLayout(markets)
        switches.setContentsMargins(3, 3, 3, 3)
        switches.setSpacing(2)
        self.binance_button = QPushButton("币安")
        self.binance_button.setToolTip("币安 · Ctrl+1 至 Ctrl+7")
        self.okx_button = QPushButton("OKX")
        self.okx_button.setToolTip("OKX · Ctrl+8")
        QShortcut(QKeySequence("Ctrl+8"), self, activated=lambda: self.okx_button.setChecked(True))
        for market in (self.binance_button, self.okx_button):
            market.setFocusPolicy(Qt.NoFocus)
            market.setCheckable(True)
            market.setAutoExclusive(True)
            market.setMinimumWidth(74 if market is self.binance_button else 52)
            market.setCursor(Qt.PointingHandCursor)
            switches.addWidget(market)
        self.binance_button.setChecked(True)
        head.addWidget(markets)
        head.addSpacing(6)
        sep = QFrame()
        sep.setObjectName("hline")
        sep.setFixedSize(1, 20)
        head.addWidget(sep)
        head.addSpacing(8)
        self.lead_caption = QPushButton("选择带单员")
        self.lead_caption.setObjectName("textAction")
        self.lead_caption.setCursor(Qt.PointingHandCursor)
        self.lead_caption.clicked.connect(self._lead_settings)
        head.addWidget(self.lead_caption)
        self.okx_header = label("", "section")
        self.okx_header.setTextFormat(Qt.PlainText)
        self.okx_header.setMinimumWidth(1)
        self.okx_header.setObjectName("environment")
        head.addWidget(self.okx_header, 0, Qt.AlignVCenter)
        self.lead_title = label(self._lead_display(), "section")
        self.lead_title.setTextFormat(Qt.PlainText)
        self.lead_title.setMinimumWidth(1)
        self.lead_title.setMaximumWidth(284)
        self.lead_title.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        head.addWidget(self.lead_title)
        head.addStretch(1)
        self.parameter_panel = QFrame()
        self.parameter_panel.setObjectName("params")
        self.terminal = Terminal(self, self.parameter_panel)
        head.addWidget(self.terminal.bar)
        head.addSpacing(8)
        self.guide = None
        self.jump_btn = QPushButton()
        self.jump_btn.setObjectName("textAction")
        self.jump_btn.setFixedWidth(32)
        self.jump_btn.setCursor(Qt.PointingHandCursor)
        self.jump_btn.clicked.connect(self._show_jump)
        self.jump_key = QKeySequence("Ctrl+K")
        QShortcut(self.jump_key, self, activated=self._show_jump)
        head.addWidget(self.jump_btn)
        self.help_btn = QPushButton("?")
        self.help_btn.setObjectName("textAction")
        self.help_btn.setFixedWidth(30)
        self.help_btn.setCursor(Qt.PointingHandCursor)
        self.help_btn.clicked.connect(self._show_guide)
        QShortcut(QKeySequence("F1"), self, activated=self._show_guide)
        head.addWidget(self.help_btn)
        self.language_btn = QPushButton()
        self.language_btn.setObjectName("textAction")
        self.language_btn.setProperty("keepNativeLanguage", True)
        self.language_btn.setFixedWidth(40)
        self.language_btn.setCursor(Qt.PointingHandCursor)
        self.language_btn.clicked.connect(
            lambda: self._switch_language("zh" if i18n.get_language() == "en" else "en"))
        head.addWidget(self.language_btn)
        self.theme_btn = QPushButton()
        self.theme_btn.setObjectName("themeButton")
        self.theme_btn.setFixedWidth(38)
        self.theme_btn.setFocusPolicy(Qt.NoFocus)
        self.theme_btn.clicked.connect(self._toggle_theme)
        head.addWidget(self.theme_btn)
        head.addSpacing(8)
        # 三个窗口按钮紧贴右上角，彼此之间不留缝
        wins = QHBoxLayout()
        wins.setContentsMargins(0, 0, 0, 0)
        wins.setSpacing(3)
        self.btn_min = WinButton("min")
        self.btn_max = WinButton("max")
        self.btn_close = WinButton("close")
        self.btn_min.clicked.connect(self.showMinimized)
        self.btn_max.clicked.connect(self._toggle_max)
        self.btn_close.clicked.connect(self.close)
        for btn in (self.btn_min, self.btn_max, self.btn_close):
            wins.addWidget(btn)
        head.addLayout(wins)
        root.addWidget(self.titlebar)

        self.market_stack = QStackedWidget()
        root.addWidget(self.market_stack, 1)
        self.binance_page = QWidget()
        self.market_stack.addWidget(self.binance_page)
        body = QHBoxLayout(self.binance_page)
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        self._build_left(self.parameter_panel)
        self.nb = QTabWidget()
        self.nb.setObjectName("workspace")
        self.nb.setDocumentMode(True)
        self.nb.tabBar().hide()
        self._build_pnl_tab()
        self._build_announce_tab()
        self._build_fills_tab()
        self._build_pending_tab()
        self._build_log_tab()
        self.nb.addTab(self.terminal.page, "风控中心")
        self._build_config_tab()
        self.nb.setCurrentIndex(0)
        self.navigation = Navigation(self.nb)
        body.addWidget(self.navigation)
        work = QWidget()
        columns = QVBoxLayout(work)
        columns.setContentsMargins(20, 16, 20, 14)
        columns.setSpacing(14)
        top = QHBoxLayout()
        self.page_heading = label("", "pageTitle")
        top.addWidget(self.page_heading)
        top.addSpacing(14)
        def switcher(pages):
            frame = QFrame()
            frame.setObjectName("segments")
            options = QHBoxLayout(frame)
            options.setContentsMargins(3, 3, 3, 3)
            options.setSpacing(2)
            buttons = []
            for index in range(pages.count()):
                button = QPushButton(pages.tabText(index))
                button.setCheckable(True)
                button.setAutoExclusive(True)
                button.setCursor(Qt.PointingHandCursor)
                button.clicked.connect(lambda checked=False, i=index: pages.setCurrentIndex(i))
                buttons.append(button)
                options.addWidget(button)
            buttons[0].setChecked(True)
            pages.currentChanged.connect(lambda i: buttons[i].setChecked(True))
            top.addWidget(frame)
            return frame, buttons

        self.view_switch, self.views = switcher(self.pnl_tabs)
        self.view_switch.setProperty("trialNavigation", True)
        self.pnl_tabs.currentChanged.connect(self.workspace.guard_route)
        self.settings_switch, self.settings_buttons = switcher(self.settings_pages)
        top.addStretch()
        top.addWidget(self.terminal.toggle)
        columns.addLayout(top)
        columns.addWidget(self.nb, 1)
        body.addWidget(work, 1)
        body.addWidget(self.parameter_panel)
        self.nb.currentChanged.connect(self._change_section)
        self._change_section(0)

        sb = QStatusBar()
        sb.setObjectName("terminalStatus")
        sb.setContentsMargins(14, 0, 14, 0)
        sb.setSizeGripEnabled(False)
        self.setStatusBar(sb)
        self.status = label("未运行 · 公开监控")
        sb.addWidget(self.status, 1)
        self.load_label = label("")
        sb.addPermanentWidget(self.load_label)
        sb.addPermanentWidget(self.terminal.footer)
        self.progress = QProgressBar()
        self.progress.setFixedWidth(110)
        self.progress.setRange(0, 0)          # 不确定进度 = 来回滚动
        self.progress.setTextVisible(False)
        self.progress.hide()
        sb.addPermanentWidget(self.progress)

        self.okx_page = OkxPage(self)
        self.market_stack.addWidget(self.okx_page)
        self.okx_page.pages.currentChanged.connect(self._market_header)
        self.okx_page.mode.currentIndexChanged.connect(self._market_header)
        self.okx_button.toggled.connect(self._switch_market)
        self.okx_header.hide()
        self._sync_theme_button()

    def _lead_settings(self):
        self._binance_tab(6)
        self.settings_pages.setCurrentIndex(0)
        self.edit_pid.setFocus()

    def _switch_market(self, okx):
        if okx:
            self.okx_page.header.addWidget(self.sound_controls)
        else:
            self.announcement_header.insertWidget(1, self.sound_controls)
        self.sound_controls.show()
        self.market_stack.setCurrentWidget(self.okx_page if okx else self.binance_page)
        for widget in (self.lead_caption, self.lead_title, self.terminal.bar, self.statusBar()):
            widget.setVisible(not okx)
        self.lead_title.setVisible(not okx and (self.width() >= 1040 or self._lead_display() != "未连接"))
        self.okx_header.setVisible(okx)
        self._market_header()

    def _market_header(self, *_):
        if not self.okx_button.isChecked():
            return
        page = self.okx_page
        mode = ("OKX 实盘 · 真实资金" if page.mode.currentData() == "live" else "OKX 模拟环境"
                ) if page.pages.currentIndex() in (2, 3, 5) else "公开查询"
        background = "币安跟单中" if self.following else "币安监控中" if self.running.is_set() else ""
        live = page.mode.currentData() == "live" and page.pages.currentIndex() in (2, 3, 5)
        state = "live" if live else "normal"
        if self.okx_header.property("state") != state:
            self.okx_header.setProperty("state", state)
            self.okx_header.style().unpolish(self.okx_header)
            self.okx_header.style().polish(self.okx_header)
        self.okx_header.setText("   ·   ".join(i18n.translate(t) for t in (mode, background) if t))

    def _binance_tab(self, index):
        self.binance_button.setChecked(True)
        self.nb.setCurrentIndex(index)

    def _refresh_active(self):
        if self.okx_button.isChecked():
            self.okx_page.refresh()
        else:
            self.force_refresh()

    def _change_section(self, index):
        titles = self.nb.property("_i18n_src_tab")
        self.page_heading.setText(titles[index] if titles else self.nb.tabText(index))
        if i18n.get_language() == "en":
            i18n.apply_widget(self.page_heading)
        self.view_switch.setVisible(index == 0)
        self.settings_switch.setVisible(index == 6)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "navigation"):
            self.navigation.adapt(self.width())
            self.lead_title.setVisible(not self.okx_button.isChecked() and (self.width() >= 1040 or self._lead_display() != "未连接"))
            self.parameter_panel.setFixedWidth(268 if self.width() < 1180 else 284)

    def _metric(self, key: str, text: str) -> None:
        """指标卡可能不存在（「运行概览」已并入盈亏页），一律走这里。"""
        lab = self.metrics.get(key)
        if lab is not None:
            lab.setText(text)

    def _table(self, heads, widths, aligns,
               stretch_last: bool = True) -> QTableWidget:
        t = DataTable(heads, widths, stretch_last)
        t.setHorizontalHeaderLabels(list(heads))
        t.verticalHeader().setVisible(False)
        t.verticalHeader().setDefaultSectionSize(36)
        t.setEditTriggers(QAbstractItemView.NoEditTriggers)
        t.setSelectionBehavior(QAbstractItemView.SelectRows)
        t.setSelectionMode(QAbstractItemView.SingleSelection)
        t.setAlternatingRowColors(False)
        t.setShowGrid(False)
        t.setWordWrap(False)
        # item:hover 要高亮整行就得开鼠标跟踪，否则只有按住才触发
        t.setMouseTracking(True)
        header = t.horizontalHeader()
        header.setHighlightSections(False)
        header.setFixedHeight(34)
        for i, w in enumerate(widths):
            # Stretch 的列宽由剩余空间决定，用户拖不动它；需要「每列都能拖」
            # 的表格（成交事件）传 stretch_last=False，全部走 Interactive。
            if stretch_last and i == len(widths) - 1:
                header.setSectionResizeMode(i, QHeaderView.Stretch)
            else:
                header.setSectionResizeMode(i, QHeaderView.Interactive)
                t.setColumnWidth(i, w)
        header.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        # 表头跟着列对齐走：数字列右对齐时表头还靠左，读起来会错位
        for i, align in enumerate(aligns):
            item = t.horizontalHeaderItem(i)
            if item is not None:
                item.setTextAlignment(align)
        t._aligns = aligns
        return t

    def _mk_item(self, text, align, mono=False, color=None,
                 tip=None) -> QTableWidgetItem:
        it = QTableWidgetItem(str(text))
        it.setTextAlignment(align)
        # 长文本在列宽内会被截成「…」，悬停给全文 —— 事件日志的动作行
        # 和信息量大的告警都属于这一类。
        if tip:
            it.setToolTip(tip)
        if mono:
            it.setFont(NUM_FONT)
        if color:
            it.setForeground(QColor(color))
        it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
        return it

    def _show_jump(self):
        from ui.jump import Jump
        search = Jump(self)
        search.setAttribute(Qt.WA_DeleteOnClose)
        search.open()

    def _show_guide(self):
        from ui.guide import Guide
        from core.guide_assets import guide_index
        market = guide_index(self.okx_page.pages.currentIndex() if self.okx_button.isChecked() else None,
                             paper=self.trial_page.isVisible(),
                             review=self.nb.currentIndex() == 2 and self.review_tabs.currentIndex() != 0)
        if self.guide is None:
            self.guide = Guide(self, i18n.get_language(), market)
        else:
            self.guide.tabs.setCurrentIndex(market)
        self.guide.showNormal()
        self.guide.raise_()
        self.guide.activateWindow()

    def _apply_language(self, language):
        i18n.set_language(language)
        english = i18n.get_language() == "en"
        self.lang_box.setCurrentIndex(self.lang_box.findData(i18n.get_language()))
        self.language_btn.setText("ZH" if english else "EN")
        self.theme_btn.setToolTip("深色模式" if self.theme.current == "light" else "浅色模式")
        self.theme_btn.setAccessibleName(self.theme_btn.toolTip())
        self.lang_box.setItemText(self.lang_box.findData("zh"), "Chinese" if english else "中文")
        self.language_btn.setToolTip("Switch to Chinese" if english else "切换到英文 · English")
        self.language_btn.setAccessibleName(self.language_btn.toolTip())
        self.setWindowTitle("CopyDesk" if english else "CopyDesk（跟单台）")
        i18n.apply_widget(self)
        self.okx_page.localize()
        self.trial_page.render()
        self._update_multiplier_hint()
        self._draw_checks()
        jump_hint = i18n.translate("快速导航") + " · " + self.jump_key.toString(QKeySequence.NativeText)
        self.jump_btn.setToolTip(jump_hint)
        self.jump_btn.setAccessibleName(jump_hint)
        self.help_btn.setToolTip("Offline guide · F1" if english else "离线使用指南 · F1")
        self.help_btn.setAccessibleName(self.help_btn.toolTip())
        if self.guide is not None:
            self.guide.localize(i18n.get_language())
        if getattr(self, "_chart_dialog", None) is not None:
            self._chart_dialog.localize()
        self._market_header()
        self.terminal.bar.layout().activate()
        self.pnl_curve.update()
        for button in self.navigation.items + self.okx_page.navigation.items:
            button.setAccessibleName(button.text())
            button.setToolTip(button.text())
        self._announce_render()
        self._redraw_log()
        self._sync_age()
        self._filter_events()
        i18n.apply_widget(self)

    def _switch_language(self, language):
        """Apply a preference without committing edits in other settings."""
        if language not in ("zh", "en") or language == i18n.get_language():
            return
        if self._config_writable:
            try:
                saved = json.loads(CONFIG_FILE.read_text(encoding="utf-8-sig")) if CONFIG_FILE.exists() else {}
                if not isinstance(saved, dict):
                    raise ValueError("invalid profile")
                saved["language"] = language
                tmp = CONFIG_FILE.with_suffix(".json.tmp")
                tmp.write_text(json.dumps(saved, ensure_ascii=False, indent=2), encoding="utf-8")
                tmp.replace(CONFIG_FILE)
            except (OSError, ValueError):
                self.lang_box.setCurrentIndex(self.lang_box.findData(i18n.get_language()))
                QMessageBox.warning(self, i18n.translate("CopyDesk"), i18n.translate("无法保存语言设置，请检查配置文件。"))
                return
        self.cfg["language"] = language
        self._apply_language(language)

    def _sync_theme_button(self):
        light = self.theme.current == "light"
        logo = app_icon(light)
        self.setWindowIcon(logo)
        QApplication.setWindowIcon(logo)
        self.brand_mark.setPixmap(logo.pixmap(self.brand_mark.size(), self.devicePixelRatioF()))
        self.jump_btn.setIcon(icon("search", CURRENT["MUTED"]))
        self.theme_btn.setIcon(icon("moon" if light else "sun", CURRENT["MUTED"]))
        self.theme_btn.setToolTip(i18n.translate("深色模式" if light else "浅色模式"))
        self.theme_btn.setAccessibleName(self.theme_btn.toolTip())
        self.terminal.toggle.setIcon(icon("panel", CURRENT["MUTED"]))
        self.navigation.update()

    def _toggle_theme(self):
        name = "light" if self.theme.current == "dark" else "dark"
        # 一次 setStyleSheet 换完整棵树。QSS 管不到的地方（表格 item 前景色、
        # 播报正文的字符格式）在同一函数里紧接着重涂，中间不让出事件循环，
        # 所以屏幕上不会出现「一半新一半旧」的中间帧。
        self.theme.apply(name)
        self._recolor()
        self._sync_theme_button()
        self.cfg["theme"] = name
        # 只落 theme 一个键：以前这里调 _save_config()，等于「换个主题
        # 就把所有输入框的当前值原样写盘」，任何临时值都会被固化。
        self._persist_theme(name)
        self._log("INFO", f"已切换到{'浅色' if name == 'light' else '深色'}模式")

    def _persist_theme(self, name: str) -> None:
        if not self._config_writable or not CONFIG_FILE.exists():
            return
        try:
            data = json.loads(CONFIG_FILE.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            return
        if not isinstance(data, dict):
            return
        data["theme"] = name
        tmp = CONFIG_FILE.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2),
                       encoding="utf-8")
        tmp.replace(CONFIG_FILE)

    # ---------- 无边框窗口 ----------
    def _sync_max_button(self):
        self.btn_max.set_kind("restore" if self.isMaximized() else "max")

    def _toggle_max(self):
        if self.isMaximized():
            self.showNormal()
        else:
            self.showMaximized()
        self._sync_max_button()

    def _hit_test(self, msg):
        """返回 Win32 命中码；None 表示不接管，交回 Qt 默认处理（= 客户区）。"""
        user32 = ctypes.windll.user32
        hwnd = ctypes.wintypes.HWND(int(self.winId()))
        dpr = self.devicePixelRatio() or 1.0
        # msg.pt 和 GetWindowRect 都是屏幕物理像素；先换成窗口内物理坐标，
        # 再除以 DPR 得到 Qt 的逻辑坐标（150% 缩放下两者差 1.5 倍）。
        rect = ctypes.wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        x = (msg.pt.x - rect.left) / dpr
        y = (msg.pt.y - rect.top) / dpr
        return self._local_hit(x, y)

    def _local_hit(self, x, y):
        w, h = self.width(), self.height()
        m = RESIZE_MARGIN

        # 四边四角：最大化时不留热区，否则边缘点不到任务栏
        if not self.square_frame():
            left, right = x < m, x >= w - m
            top, bottom = y < m, y >= h - m
            # 透明尖角收不到鼠标事件，沿弧线两侧扩大斜向缩放范围。
            corner = self.radius
            if (top or left) and x < corner and y < corner:
                return HTTOPLEFT
            if (top or right) and x >= w - corner and y < corner:
                return HTTOPRIGHT
            if (bottom or left) and x < corner and y >= h - corner:
                return HTBOTTOMLEFT
            if (bottom or right) and x >= w - corner and y >= h - corner:
                return HTBOTTOMRIGHT
            if left:
                return HTLEFT
            if right:
                return HTRIGHT
            if top:
                return HTTOP
            if bottom:
                return HTBOTTOM

        # 标题栏：空白处当标题栏用（拖动 / 双击最大化 / 右键系统菜单），
        # 按钮上必须还给 Qt，否则按下会变成拖窗口。
        if y < self.titlebar.y() + TITLEBAR_H:
            child = self.titlebar.childAt(int(x) - self.titlebar.x(), int(y) - self.titlebar.y())
            if isinstance(child, QPushButton):
                return HTCLIENT
            return HTCAPTION
        return None

    def eventFilter(self, widget, event):
        # Non-Windows compositors handle drag/resize with native system gestures.
        if (event.type() in (QEvent.MouseButtonPress, QEvent.MouseButtonDblClick)
                and event.button() == Qt.LeftButton and isinstance(widget, QWidget)
                and widget.window() is self and self.windowHandle()):
            p = self.mapFromGlobal(event.globalPosition().toPoint())
            hit = self._local_hit(p.x(), p.y())
            if hit == HTCAPTION:
                if event.type() == QEvent.MouseButtonDblClick:
                    self._toggle_max()
                    return True
                return self.windowHandle().startSystemMove()
            edges = {HTLEFT: Qt.LeftEdge, HTRIGHT: Qt.RightEdge,
                     HTTOP: Qt.TopEdge, HTBOTTOM: Qt.BottomEdge,
                     HTTOPLEFT: Qt.TopEdge | Qt.LeftEdge, HTTOPRIGHT: Qt.TopEdge | Qt.RightEdge,
                     HTBOTTOMLEFT: Qt.BottomEdge | Qt.LeftEdge, HTBOTTOMRIGHT: Qt.BottomEdge | Qt.RightEdge}
            if hit in edges:
                return self.windowHandle().startSystemResize(edges[hit])
        return super().eventFilter(widget, event)

    def _limit_max_size(self, msg):
        """最大化只铺满工作区，别盖住任务栏。

        无边框窗口没有 WS_MAXIMIZEBOX，Windows 会把它最大化到整块屏幕。
        在 WM_GETMINMAXINFO 里按显示器工作区给上限即可。
        """
        class MINMAXINFO(ctypes.Structure):
            _fields_ = [("ptReserved", ctypes.wintypes.POINT),
                        ("ptMaxSize", ctypes.wintypes.POINT),
                        ("ptMaxPosition", ctypes.wintypes.POINT),
                        ("ptMinTrackSize", ctypes.wintypes.POINT),
                        ("ptMaxTrackSize", ctypes.wintypes.POINT)]

        class MONITORINFO(ctypes.Structure):
            _fields_ = [("cbSize", ctypes.wintypes.DWORD),
                        ("rcMonitor", ctypes.wintypes.RECT),
                        ("rcWork", ctypes.wintypes.RECT),
                        ("dwFlags", ctypes.wintypes.DWORD)]

        user32 = ctypes.windll.user32
        hwnd = ctypes.wintypes.HWND(int(self.winId()))
        mon = user32.MonitorFromWindow(hwnd, 2)   # MONITOR_DEFAULTTONEAREST
        mi = MONITORINFO()
        mi.cbSize = ctypes.sizeof(MONITORINFO)
        if not mon or not user32.GetMonitorInfoW(mon, ctypes.byref(mi)):
            return False
        info = ctypes.cast(ctypes.c_void_p(msg.lParam),
                           ctypes.POINTER(MINMAXINFO)).contents
        work, screen = mi.rcWork, mi.rcMonitor
        info.ptMaxPosition.x = work.left - screen.left
        info.ptMaxPosition.y = work.top - screen.top
        info.ptMaxSize.x = work.right - work.left
        info.ptMaxSize.y = work.bottom - work.top
        # 接管了这条消息，Qt 自己的最小尺寸约束就不再生效，得自己写回去
        dpr = self.devicePixelRatio() or 1.0
        info.ptMinTrackSize.x = int(self.minimumWidth() * dpr)
        info.ptMinTrackSize.y = int(self.minimumHeight() * dpr)
        return True

    def nativeEvent(self, eventType, message):
        """把拖动、双击最大化、四边缩放交回 Windows。

        窗口是无边框的，DWM 不知道哪块是标题栏，所以得自己回答
        WM_NCHITTEST。返回 HTCAPTION 之后拖动、双击最大化、贴边吸附
        （Aero Snap）全部由系统实现，不需要手写鼠标追踪。
        """
        if sys.platform != "win32" or eventType != b"windows_generic_MSG":
            return super().nativeEvent(eventType, message)
        msg = ctypes.wintypes.MSG.from_address(int(message))
        if msg.message == WM_NCHITTEST:
            hit = self._hit_test(msg)
            if hit is not None:
                return True, hit
        elif msg.message in (WM_NCLBUTTONDBLCLK, WM_LBUTTONDBLCLK):
            # 双击标题栏最大化：DefWindowProc 会转成 SC_MAXIMIZE，但它要求
            # 窗口带 WS_MAXIMIZEBOX。无边框窗口没有这个位（加了会多出一圈
            # 原生边框，还得重算坐标），所以自己接。
            # 客户端版一起接：两次点击之间鼠标若有抖动，系统可能把第二下
            # 判成客户区双击，落点仍在标题栏就该按标题栏处理。
            # 状态切换排到消息处理完之后：在 nativeEvent 里直接 showMaximized
            # 会和 Qt 正在处理的窗口状态打架。
            if self._hit_test(msg) == HTCAPTION:
                QTimer.singleShot(0, self._toggle_max)
                return True, 0
        elif msg.message == WM_GETMINMAXINFO:
            if self._limit_max_size(msg):
                return True, 0
        return super().nativeEvent(eventType, message)

    def showEvent(self, event):
        super().showEvent(event)
        self._sync_max_button()

    def changeEvent(self, event):
        super().changeEvent(event)
        # 双击标题栏最大化、贴边吸附、Aero Snap 都由系统改状态，
        # 这里只负责把按钮符号跟上去
        if event.type() == QEvent.WindowStateChange:
            self._sync_max_button()

    def _recolor(self):
        self.trial_page.render()
        for report in (self.okx_page.pnl, self.okx_page.feed, self.okx_page.fills):
            report.render()
        self._render_fills()
        self._render_sim()
        self._draw_checks()
        self._render_lead_pos()
        self._render_pnl(getattr(self, "_last_pnl", {}))
        self._render_pending()
        self._redraw_log()
        self._announce_render()

    # ---------- 运行时 ----------
    def _wire_logging(self):
        handler = QueueLogHandler(self.events)
        logging.getLogger().addHandler(handler)
        logging.getLogger().setLevel(logging.INFO)
        self._handler = handler
        # 再挂一份落盘的。界面上那 500 行是内存里的，重启就没了；
        # 出问题要复盘「几点几分在干什么」只能靠文件。
        try:
            LOG_DIR.mkdir(exist_ok=True)
            fh = RotatingFileHandler(LOG_FILE, maxBytes=2_000_000,
                                     backupCount=5, encoding="utf-8")
            fh.setFormatter(logging.Formatter(
                "%(asctime)s %(levelname)-7s %(message)s"))
            logging.getLogger().addHandler(fh)
            self._file_handler = fh
            # 界面自己打的那条（_log）走独立 logger，只挂文件 handler：
            # 否则会经根 logger 再进一次 QueueLogHandler，表格里出现两份。
            # 加这个是因为「引擎执行失败」这类错误原来只进内存表格，
            # 落盘日志里看不到，复盘时等于瞎的。
            self._ui_logger = logging.getLogger("gui.ui")
            self._ui_logger.propagate = False
            self._ui_logger.setLevel(logging.INFO)
            self._ui_logger.addHandler(fh)
        except OSError as e:
            self._file_handler = None
            self._ui_logger = None
            logging.getLogger().warning("日志文件不可写（%s），只保留界面日志", e)

    def _init_runtime(self):
        self.rule = Rule(
            improve_pct=float(self.cfg["improve_pct"]) / 100.0,
            slippage_tol_pct=float(self.cfg["slippage_tol_pct"]) / 100.0,
            better_price_enabled=self.cfg["better_price_enabled"],
            copy_multiplier=self.cfg["copy_multiplier"],
            leverage=int(float(self.cfg.get("leverage") or 20)))
        # 超龄开仓信号不跟：避免拿几小时前的价格挂限价。
        self.rule.signal_max_age_s = parse_age_limit(self.cfg["signal_max_age_s"])
        # 入场限价单不自动撤：更优价本来就是「等他回到更好的位置」，
        # 撤了就等于主动放弃这一单。只有他平仓才会撤。
        self.rule.entry_timeout_s = 0
        # auto_fill=False：dry-run 也要按真实撮合语义走 ——
        # 限价单挂上去，只有标记价真的穿到限价才成交。
        self._broker_epoch = self._shown_epoch = 0
        self._broker_sig: tuple | None = ("dry-run", "", "")
        self.broker = MemoryBroker(unfilled=False, auto_fill=False)
        self._restore_sim_broker()
        self.executor = BetterPriceExecutor(
            self.broker, None, None, dry_run=False,
            improve_pct=self.rule.improve_pct,
            slippage_tol_pct=self.rule.slippage_tol_pct,
            better_price_enabled=self.rule.better_price_enabled,
            fill_timeout_s=300, poll_sec=5,
            tp_roe_pct=None, sl_roe_pct=None)
        # 单交易员：一个引擎、一个库，统一用 state.db。
        # 回归单交易员前，多交易员版本会把账本写进 state-<pid>.db。
        # 启动时把它并入 state.db（按主键去重，不丢历史），改名 *.merged
        # 标记已完成，之后不再切库；这样无论换不换带单员，库文件路径恒定。
        from state_store import StateStore, merge_state_db
        _pid = str(self.cfg.get("portfolio_id") or "").strip()
        _per = desktop.DATA / f"state-{_pid}.db"
        if (self._config_writable and _pid.isdigit() and len(_pid) >= 10
                and _per.exists() and _per.stat().st_size > 0):
            try:
                if self.store is not None:
                    self.store.close()
                    self.store = None          # 关键：close 后必须置空，否则
                    # 合并抛异常时下面的 except 会误以为连接还活着而不重建。
                merged = merge_state_db(_per, STATE_FILE)
                self.store = StateStore(STATE_FILE)
                self._load_announced()
                try:
                    _per.rename(desktop.DATA / f"state-{_pid}.db.merged")
                except OSError:
                    pass
                self._log("INFO", "已把旧交易员库 state-%s.db 并入 state.db "
                                  "（%s），以后统一用 state.db", _pid, merged)
            except Exception as e:
                self._log("WARN", f"合并旧交易员库失败（继续用 state.db）："
                                  f"{type(e).__name__}: {e}")
                if self.store is None:
                    self.store = StateStore(STATE_FILE)
        self.engine = CopyEngine(self.executor, self.rule,
                                 store=self.store,
                                 portfolio_id=self.cfg["portfolio_id"])
        # 引擎 _restore 已把跟单开关归到「只监控」：按钮同步显示「检查并跟单」，
        # 启动后轮询照跑但不下单，用户必须手动点才开始跟。log=False 避免
        # 在界面初始化阶段刷一条状态变更日志。
        try:
            self.engine.limits = Limits.parse(self.cfg)
        except (ValueError, TypeError, OverflowError):
            self.engine.limits = Limits(leverage=0)
            self._log("ERROR", "风险限制配置无效，禁止开仓。请在运行配置中更正并保存。")
        self._set_follow(False, log=False)
        self.engine.entry_permitted = lambda: self.following and not self.monitor.exit.is_set()

    def _on_price_mode_change(self, *_):
        on = bool(self.cb_better.isChecked())
        cap, help_text = PCT_TEXT[on]
        i18n.set_text(self._pct_cap, cap)
        i18n.set_text(self._pct_help, help_text)
        self.edit_improve.setVisible(on)
        self.edit_slip.setVisible(not on)
        if hasattr(self, "rule"):
            self._refresh_cfg()

    def _account_credentials(self) -> tuple[str, str]:
        return self.edit_key.text().strip(), self.edit_secret.text().strip()

    def _account_matches(self) -> bool:
        """The form may change before the next worker applies the selection."""
        mode = self.mode_box.currentData()
        if mode == "watch" or self._shown_epoch != self._broker_epoch:
            return False
        if not self._broker_sig or self.executor.binance is not self.broker:
            return False
        if mode == "dry-run":
            return self._broker_sig[0] == mode
        return self._broker_sig == (mode, *self._account_credentials())

    def _collect_config(self) -> dict | None:
        try:
            pct = float(self.edit_improve.text().strip())
            tol = float(self.edit_slip.text().strip())
            if not (0 <= pct <= 20 and 0 <= tol <= 20):
                raise ValueError("幅度需在 0 - 20 之间")
            multiple = parse_multiplier(self.multiplier_box.currentData())
            raw_leverage = self.edit_leverage.text().strip()
            if not raw_leverage.isascii() or not raw_leverage.isdecimal():
                raise ValueError("下单杠杆必须为 1 到 125 的整数")
            lev = int(raw_leverage)
            if not (1 <= lev <= 125):
                raise ValueError("杠杆需在 1 - 125 之间")
            g = float(self.edit_liq_guard.text().strip() or 0)
            if not (0 <= g <= 100):
                raise ValueError("止损线需在 0 - 100 之间（0 = 关闭）")
            raw_cap = self._current_capital()
            try:
                cap = float(raw_cap)
            except (TypeError, ValueError):
                raise ValueError("管理额度必须是数字（0 表示用全部权益）")
            if cap != cap or cap in (float("inf"), float("-inf")):
                raise ValueError("管理额度不是有效数字")
            if cap < 0:
                raise ValueError("管理额度不能为负数（0 表示用全部权益）")
        except ValueError as e:
            self._log("ERROR", f"参数错误: {e}")
            return None
        key, secret = "", ""
        if self.mode_box.currentData() in ("testnet", "live"):
            key, secret = self._account_credentials()
            if (not key or not secret or key != os.getenv("BINANCE_API_KEY")
                    or secret != os.getenv("BINANCE_API_SECRET")):
                self._explain("请先保存并验证币安凭证。")
                return None
            saved_env = os.getenv("BINANCE_TESTNET", "").lower()
            expected = "true" if self.mode_box.currentData() == "testnet" else "false"
            if (self.mode_box.currentData() != self.probe_env.currentData()
                    or saved_env != expected):
                self._explain("验证环境和执行模式不一致，请核对测试网与实盘。")
                return None
        return {
            "improve_pct": pct / 100.0,
            "slippage_tol_pct": tol / 100.0,
            "better_price_enabled": bool(self.cb_better.isChecked()),
            # 这两个键必须进运行态快照：_apply_runtime 从 cfg 读它们。
            # 漏掉 liq_guard_pct 会让 engine.liq_guard_pct 恒为 0，止损全程
            # 失效；漏掉 rebalance 会让「对账补差」勾选项永远无效。
            "liq_guard_pct": g,
            "rebalance": bool(self.cb_rebalance.isChecked()),
            "mode": self.mode_box.currentData(),
            "api_key": key,
            "api_secret": secret,
            "portfolio_id": self.cfg["portfolio_id"],
            "poll_interval_s": self.edit_poll.text().strip(),
            "log_max_rows": self.edit_rows.text().strip(),
            "copy_multiplier": multiple,
            "leverage": self.edit_leverage.text().strip(),
            "managed_capital": self._current_capital(),
            # currentData 是内部值 binance/cn，currentText 是中文显示文本。
            "color_scheme": self.scheme_box.currentData()
                            or self.scheme_box.currentText(),
        }

    def _refresh_cfg(self) -> bool:
        cfg = self._collect_config()
        if cfg is None:
            return False
        self._cfg = cfg
        mode = ("更优 %.2f%%" % (cfg["improve_pct"] * 100)
                if cfg["better_price_enabled"]
                else "容差 %.2f%%" % (cfg["slippage_tol_pct"] * 100))
        self.refresh_btn.setToolTip(f"同步一次（F5） · 当前参数 {mode}")
        return True

    def _set_account_state(self, kind: str, text: str):
        role = {"idle": "", "loading": "caption", "ok": "accent",
                "error": "warn"}[kind]
        self.account_label.setProperty("role", role)
        i18n.set_text(self.account_label, text)
        repolish(self.account_label)

    def _connect_account(self):
        if self.running.is_set() or self.following:
            self._explain("请先停止币安监控，再保存账户凭证。")
            return
        key, secret = self.edit_key.text().strip(), self.edit_secret.text().strip()
        if not key or not secret:
            self._set_account_state("error", "未填 API Key / Secret")
            self._metric("conn", "未连接")
            self._log("ERROR", "未填 API Key / Secret。扫码登录和 Cookie 都不能下单。")
            return

        if any(not value.isascii() or not value.isprintable() or " " in value for value in (key, secret)):
            self._set_account_state("error", "凭证含空格或无效字符，请重新检查")
            return
        mode = self.probe_env.currentData()
        self._account_revision += 1
        revision = self._account_revision
        self._set_account_state("loading", "连接中… 正在校准时钟并校验权限")

        def probe():
            try:
                result = AccountProbe(key=key, secret=secret,
                                      testnet=(mode == "testnet")).check()
            except Exception as e:
                result = {"account_ok": False, "error": type(e).__name__}
            self.events.put(("account", result, revision))

        threading.Thread(target=probe, daemon=True).start()

    def _store_verified_account(self):
        if not self._config_writable:
            return
        values = {"BINANCE_API_KEY": self.edit_key.text().strip(),
                  "BINANCE_API_SECRET": self.edit_secret.text().strip(),
                  "BINANCE_TESTNET": str(self.probe_env.currentData() == "testnet").lower()}
        lines = ENV_FILE.read_text(encoding="utf-8").splitlines() if ENV_FILE.exists() else []
        lines = [line for line in lines if line.partition("=")[0].strip() not in values]
        lines.extend(f"{name}={value}" for name, value in values.items())
        tmp = ENV_FILE.with_suffix(".tmp.env")
        tmp.write_text("\n".join(lines) + "\n", encoding="utf-8")
        tmp.replace(ENV_FILE)
        os.environ.update(values)

    def _render_account(self, result: dict):
        if result.get("account_ok"):
            if self.running.is_set() or self.following:
                self._set_account_state("error", "监控已启动，未保存新凭证。停止监控后请重试。")
                return
            try:
                self._store_verified_account()
            except (OSError, ValueError):
                self._set_account_state("error", "已验证，但无法保存凭证。请检查本地 .env。")
                return
            equity = float(result.get("total_wallet_balance")
                           or result.get("available_balance") or 0)
            line = (f"已连接 {result['fapi_host']} · 可用 "
                    f"{result['available_balance']:.2f} USDT · 持仓 "
                    f"{len(result.get('open_positions', []))} 笔 · 时钟差 "
                    f"{result.get('clock_offset_ms', 0)} ms")
            self._set_account_state("ok", line)
            self._metric("conn", "已连接")
            # 这里也要过 basis_of：直接写账户全额，会在「轮询 + 手动点保存并
            # 连接」并发时让引擎按全额算一次仓位，额度就白设了。
            if self.mode_box.currentData() == self.probe_env.currentData():
                self._wallet_equity = equity
                self.rule.my_equity = basis_of(equity, float(self.cfg["managed_capital"]))
                self._equity_verified = True
            self._metric("equity", f"{equity:.2f}")
            self._on_mode_change()
            self._refresh_cfg()
            self._log("INFO", line)
            r = result.get("restrictions")
            if isinstance(r, dict):
                self._log("INFO", f"权限 enableFutures={r.get('enableFutures')} "
                                  f"enableWithdrawals={r.get('enableWithdrawals')} "
                                  f"ipRestrict={r.get('ipRestrict')}")
            # Key 已验证可用；若带单员 ID 也已填好，提示可以开始监控了。
            self._note_setup_ready()
        else:
            msg = result.get("error") or "账户查询失败"
            if "-2015" in msg or "Invalid API-key" in msg:
                if result.get("testnet") or "demo-fapi" in str(result.get("fapi_host", "")):
                    msg = ("测试网拒绝了这把 Key（-2015）。请核对测试网专用 Key、"
                           "账户权限和 IP 白名单。")
                else:
                    msg = ("交易所拒绝了这把 Key（-2015）。检查是否已启用合约权限、"
                           "IP 白名单是否包含当前出口 IP。")
            self._set_account_state("error", f"连接失败：{msg}")
            self._metric("conn", "失败")
            self._log("ERROR", f"连接失败: {msg}")
        for w in result.get("warnings", []):
            self._log("WARN", w)

    # ---------- 取数 ----------
    def _on_lead_period(self, *_):
        """切换带单员表现周期（7D/30D/90D/365D）：后台取数，不卡界面。"""
        rng = str(self.lead_period.currentData() or "30D")
        if self._lead_perf_range != rng:
            self._lead_perf = {}
            self.pnl_span.setCurrentIndex(self.lead_period.currentIndex())
            self._render_pnl(self._last_pnl)
        self._lead_perf_range = rng
        self._last_perf_fetch = time.monotonic()
        if not self._net_allowed or self._offline or self.api is None:
            return
        pid = str(self.cfg.get("portfolio_id") or "")

        def _work():
            try:
                from api_feed import LeadApi
                data = LeadApi(pid).performance(rng)
            except Exception:
                data = {}
            # 换人后旧请求作废
            if pid == str(self.cfg.get("portfolio_id") or ""):
                self.events.put(("lead_perf", pid, rng, data))

        threading.Thread(target=_work, daemon=True).start()

    def _render_snapshot(self, snap: dict):
        if (snap.get("config_id", id(self._cfg)) != id(self._cfg)
                or snap.get("generation", self._generation) != self._generation
                or snap.get("pid") != self.cfg.get("portfolio_id")
                or snap.get("broker_epoch", 0) != self._broker_epoch):
            return
        # 止损触发后自动切「只监控」：LIQ_GUARD / 爆仓保护平仓一旦发生，
        # 说明这个交易员风险已失控，立刻停跟单、但保留轮询继续看他的操作。
        _acts = snap.get("actions") or []
        if self.following and self.engine.risk_locked:
            self._set_follow(False, "触发风险限制")
        if self.following and any(
                str(a.get("type", "")).upper() in ("LIQ_GUARD", "LIQ_STOP")
                for a in _acts if isinstance(a, dict)):
            self._set_follow(False, "触发爆仓/回撤止损")
        # 排序在 _fills_table_rows() 里按完整时间戳做过，这里只取用
        if self._net_allowed and not self._offline and (self._last_perf_fetch is None or
                                  time.monotonic() - self._last_perf_fetch >= 300):
            self._on_lead_period()
        previous = self._timing_rows
        self._render_latency(snap)
        self._update_reviews(snap)
        rows = [(row[:9], row[9]) for row in snap["rows"]]
        if previous != self._timing_rows or rows != self._fills_rows:
            self._fills_rows = rows
            self._render_fills()
        # 标题还停在「未连接」就补一次确认（30 秒最多一次）：
        # 开机那一刻本地代理常常还没就绪，首次拉昵称会失败，不重试就一直是
        # 「未连接」。确认只能来自接口返回，不能拿配置缓存顶。
        self._ensure_lead_name()
        self._public_replay = snap.get("public_replay")
        self._last_fills = snap.get("fills") or []
        self._last_positions = snap.get("positions") or []
        self._comparison = snap.get("comparison")
        self._snapshot_time = snap.get("captured", 0)
        self._snapshot_pid = snap.get("pid")
        self._snapshot_generation = snap.get("generation", self._generation)
        self._snapshot_config = self._cfg
        self._sync_failed = False
        self._shown_epoch = snap.get("broker_epoch", 0)
        self._last_pnl = snap.get("pnl") or {}
        self._refresh_sim()
        self._render_lead_pos()
        self._render_pnl(self._last_pnl)
        self._sync_pending_rows()
        m = snap["metrics"]
        # 展示的是「钱包余额」（已剔除未实现盈亏），敞口比例用的也是它；
        # marginBalance 只在拿不到标记价时兜底，两者相等时说明他空仓。
        wallet = m.get("wallet") or 0.0
        self._metric("balance",
            f"{wallet:.2f}" if wallet > 0 else f"{m['balance']:.2f}")
        self._metric("unreal", f"{(m.get('unrealized') or 0.0):+.2f}")
        # 我方权益每轮由 _apply_runtime() 从交易所重读（钱包总额，不含浮亏），
        # 这里只负责显示：以前只在变化 >0.01 时打一条日志，界面上看不到，
        # 加钱进去会以为没生效。
        self._metric("equity", f"{(m.get('my_equity') or 0.0):.2f}")
        self._metric("pending", str(m["pending"]))
        bal_txt = (f"余额 {wallet:.2f} USDT" if wallet > 0
                   else f"余额 {m['balance']:.2f} USDT")
        missing = m.get("wallet_missing") or []
        if missing and set(missing) != self._wallet_missing:
            self._wallet_missing = set(missing)
            self._log("WARN", "以下品种缺标记价，其浮亏未计入分母"
                              f"（本程序仓位偏保守）：{', '.join(missing[:8])}")
        meta = snap["meta"] or {}
        nick = meta.get("nickname") or "-"
        # 换人瞬间仍在飞行的旧批次不能把上一个人的名字绑到新 pid
        if (nick and nick != "-"
                and snap.get("pid") == self.cfg.get("portfolio_id")):
            self._set_lead_nickname(nick)
        age = meta.get("balance_age_s", 0)
        age_txt = f" · 余额缓存 {age:.0f}s" if age else ""

        if self._public_replay is not None:
            i18n.set_text(self.status, "公开监控 · 余额暂不可用，已同步公开成交" if meta.get("balance_unavailable")
                          else "公开监控 · 仅同步带单员数据")
            self._announce(snap["signals"], meta, [])
            return

        if snap["baseline"]:
            self._log("INFO", f"已建立基线：{snap['baseline_count']} 条历史事件，"
                              f"仅有效期内的未平批次可用于开仓")
            i18n.set_text(self.status, f"基线已建立 · 目标 {nick} · {bal_txt} · "
                                f"{m['mode']}{age_txt}")
            self._announce(snap.get("signals", []), meta, snap["actions"])
            return

        r = snap["result"]
        cancel_only = r.get("cancel_only", 0)
        self._log("INFO", f"跟进结果 events={r['events']} 开={r['opened']} "
                          f"平={r['closed']} 仅撤单={cancel_only} "
                          f"跳过={r['skipped']} · 目标 {nick} · {m['mode']}")
        for action in snap["actions"]:
            self._log("ACTION", format_action(action))
        i18n.set_text(self.status,
            f"上次运行 {datetime.now():%H:%M:%S} · 新事件 {r['events']} · "
            f"开 {r['opened']} · 平 {r['closed']} · 仅撤单 {cancel_only} · "
            f"挂单 {r['pending']} · {m['mode']}{age_txt}")
        self._announce(snap.get("signals", []), meta, snap["actions"])

    # ---------- 表格渲染（主题切换时整份重涂） ----------
    def _sync_pending_rows(self) -> None:
        """从引擎当前 pending 重建未成交挂单表数据并重绘。

        启动时也调用：engine 已从库恢复挂单，首轮快照前就能显示，
        不必等一轮轮询「重新对比」才出现。
        """
        pend = [] if self.mode_box.currentData() == "watch" else self.engine.state()["pending"]
        self._pending_rows = [(tuple([p["symbol"], p["side"], p["qty"],
                                      p["limit"], f"{p['leverage']}x",
                                      p["age_s"],
                                      self.executor.price_mode_text()]),
                               "WARN" if p["age_s"] >= 270 else "")
                              for p in pend]
        self._render_pending()

    def _render_pending(self):
        t = self.theme.tokens()
        self.tree_pending.setRowCount(len(self._pending_rows))
        aligns = self.tree_pending._aligns
        for r, (vals, role) in enumerate(self._pending_rows):
            color = t.get(role) if role else None
            for c, v in enumerate(vals):
                self.tree_pending.setItem(
                    r, c, self._mk_item(v, aligns[c], mono=c >= 2,
                                        color=color))
        if self._pending_rows:
            timeout = int(getattr(self.rule, "entry_timeout_s", 0))
            rule_txt = (f"{timeout} 秒自动撤单 · " if timeout > 0 else "不自动撤单 · ")
            i18n.set_text(self.pending_summary,
                f"挂单 {len(self._pending_rows)} 笔 · {rule_txt}"
                "带单员平仓即撤单")
            self.pending_summary.setProperty("role", "caption")
        else:
            i18n.set_text(self.pending_summary, "当前无未成交挂单")
            self.pending_summary.setProperty("role", "")
        repolish(self.pending_summary)

    # ---------- 动作 ----------
    def _do_refresh_fetch(self):
        if not self.following:
            self.run_once()

    def run_once(self, *_):
        if self.following or self._fetch_busy or self._engine_busy:
            return
        if not self._refresh_cfg():
            return
        self._fetch_busy = True
        self.refresh_btn.setEnabled(False)
        threading.Thread(target=self._fetch_worker, args=(self._cfg, self._generation),
                         daemon=True).start()

    def _process_sync(self, fills):
        """自检用的同步路径；与后台线程共用同一个 _run_engine。"""
        if not self._refresh_cfg():
            return
        snap = self._run_engine(fills, self._cfg, {})
        if snap and not snap.get("error"):
            self._render_snapshot(snap)

    def force_refresh(self, *_):
        if self.following:
            self._explain("正在自动跟单，暂停跟单后可以手动同步。")
            return
        ready, reason = self._setup_ready()
        if not ready:
            self._prompt_setup(reason)
            return
        if not self._api_lock.acquire(blocking=False):
            self._explain("正在同步，请稍候。")
            return
        try:
            self._invalidate_cache()
        finally:
            self._api_lock.release()
        self.run_once()

    def toggle_polling(self, *_):
        if self.running.is_set():
            self.stop_polling()
        else:
            self.start_polling()

    def start_polling(self):
        if self.running.is_set():
            return
        # 首次使用门禁：没绑 Key、带单员 ID 还是示例值就不让轮询，
        # 免得一轮轮空跑取数失败还要用户自己猜哪里没配好。
        ready, reason = self._setup_ready()
        if not ready:
            self._prompt_setup(reason)
            return
        if not self._refresh_cfg():
            return
        self._generation += 1
        generation = self._generation
        self._poll_wake.clear()
        self.running.set()
        self.monitor.changed.set()
        self._set_poll_button(True)
        try:
            interval = _profile_count("poll_interval_s", self.edit_poll.text())
        except (ValueError, TypeError, OverflowError):
            interval = int(DEFAULTS["poll_interval_s"])
        self._log("INFO", f"监控已启动，公开订单同步间隔 {interval} 秒 · "
                          f"{self.executor.price_mode_text()}")
        # 系统一睡 socket 全断，醒来时信号早过了有效期 —— 整夜白跑。
        # 但只申请「系统唤醒」，显示器该灭就灭；电源方案本来就不睡的话
        # （STANDBYIDLE=0）连请求都不申请，零副作用。
        state = set_keep_awake(as_bool(self.cfg.get("keep_awake"), True))
        if state.startswith("fail"):
            self._log("WARN", f"阻止系统睡眠失败（{state}），"
                              "息屏后若系统休眠，跟单会中断")
        elif state == "skip" and as_bool(self.cfg.get("keep_awake"), True):
            self._log("INFO", "电源方案里睡眠已是「从不」，不申请唤醒请求；"
                              "显示器按系统设置正常熄灭")

        def worker():
            fails = 0
            while self.running.is_set() and generation == self._generation:
                try:
                    started = time.monotonic()
                    cfg = self._cfg
                    fills, meta = self.fetch_events(cfg)
                    if not self.running.is_set() or generation != self._generation:
                        return
                    self.events.put(("batch", fills, cfg, dict(meta, _generation=generation)))
                    fails = 0
                    wait = next_poll_wait(interval, time.monotonic() - started, 0)
                except Exception as e:
                    fails += 1
                    wait = next_poll_wait(interval, 0, fails)
                    msg = str(e)
                    if "11012005" in msg or "当前系统正忙" in msg:
                        reason = "带单本接口限流"
                    else:
                        reason = "取数失败"
                    self.events.put(("sync_error", generation, id(cfg), f"{reason}，{wait} 秒后自动重连"
                                              f"（第 {fails} 次）: "
                                              f"{type(e).__name__}: {msg}"))
                self._poll_wake.wait(wait)

        threading.Thread(target=worker, daemon=True).start()

    def stop_polling(self):
        if self.following:
            self._set_follow(False)
        self._generation += 1
        self.running.clear()
        self._waiting_batch = None
        self.monitor.changed.set()
        self._poll_wake.set()          # 立刻唤醒等待，不用等满一个间隔
        self._set_poll_button(False)
        set_keep_awake(False)          # 不跟单了就别拦着系统睡觉
        self._log("INFO", "监控已停止")

    # ---------- 事件泵（只做 UI 更新，绝不在这里发网络请求） ----------
    def _set_loading(self, on: bool):
        if on:
            i18n.set_text(self.load_label, "取数 / 执行中")
            self.progress.show()
        else:
            self.progress.hide()
            i18n.set_text(self.load_label, "")

    def _refresh_clock(self):
        self._market_header()
        self.terminal.refresh(self)
        self._sync_age()
        i18n.apply_when_dirty(self)

    def _dispatch_batch(self, item):
        if (item[2] is not self._cfg or
                item[3].get("_generation", self._generation) != self._generation):
            return
        if self._engine_busy:
            # Each response is a rolling full history. Keep the newest one ready.
            if self._waiting_batch is not None:
                self._dropped_batches += 1
            self._waiting_batch = item
            return
        self._engine_busy = True
        self._set_loading(True)
        threading.Thread(target=self._engine_worker, args=item[1:], daemon=True).start()

    def _render_account_positions(self, session, rows, unreal, comparison):
        epoch, generation, cfg = session
        if (epoch != self._broker_epoch or generation != self._generation
                or cfg is not self._cfg or not self._account_matches()
                or not self.running.is_set() or not self.cfg.get("user_stream")):
            return
        self._comparison = comparison
        self._render_pnl(dict(self._last_pnl or {}, pos_rows=rows, unreal=unreal))
        self._sync_pending_rows()
        self._refresh_sim()

    def _drain_events(self):
        try:
            while True:
                item = self.events.get_nowait()
                kind = item[0]
                if kind == "risk_stop":
                    self._set_follow(False, "后台风控触发")
                elif kind == "log":
                    self._log(item[1], item[2])
                elif kind == "batch":
                    self._dispatch_batch(item)
                elif kind == "snapshot":
                    self._render_snapshot(item[1])
                elif kind == "sync_error":
                    if item[1:3] == (self._generation, id(self._cfg)):
                        self._sync_failed = True
                        self._log("ERROR", item[3])
                        i18n.set_text(self.status, "同步失败，请查看事件日志。当前显示上次成功的数据。")
                        self._sync_age()
                elif kind == "fetch_done":
                    self._fetch_busy = False
                    self.refresh_btn.setEnabled(True)
                elif kind == "engine_done":
                    self._engine_busy = False
                    self._set_loading(False)
                    # 手动操作期间若在忙，补一次刷新，保证即时反馈不丢。
                    if self._waiting_batch is not None:
                        pending, self._waiting_batch = self._waiting_batch, None
                        self._dispatch_batch(pending)
                    if self._pending_refresh and not self._engine_busy:
                        self._pending_refresh = False
                        self._do_refresh_fetch()
                elif kind == "account_positions":
                    self._render_account_positions(*item[1:])
                elif kind == "account":
                    if item[2] == self._account_revision:
                        self._render_account(item[1])
                elif kind == "lead_name":
                    # 请求时带上 pid，换人后旧请求返回不能盖掉新名字
                    if item[1] == str(self.cfg.get("portfolio_id") or ""):
                        self._set_lead_nickname(item[2])
                elif kind == "lead_name_error":
                    if item[1] == str(self.cfg.get("portfolio_id") or ""):
                        self.lead_title.setText(self._lead_display())
                        self._log("WARN", f"带单员昵称获取失败：{item[2]}")
                elif kind == "lead_perf":
                    # 周期切换取回的表现数据；只接受当前周期的结果，防止
                    # 快速连点时旧请求覆盖新选择。
                    if item[1] == self.cfg["portfolio_id"] and item[2] == self._lead_perf_range:
                        self._lead_perf = item[3] or {}
                        self._render_pnl(getattr(self, "_last_pnl", {}))
                elif kind == "refresh_ui":
                    # 手动操作（追单/平仓/撤单）后主动刷新：引擎正在跑就标记
                    # 待刷，engine_done 时补刷；空闲则立即取一次数重绘。
                    if self._engine_busy:
                        self._pending_refresh = True
                    else:
                        self._do_refresh_fetch()
                elif kind == "error":
                    self._log("ERROR", item[1])
        except queue.Empty:
            pass
        # 英文态下，动态表格刷新后重贴译文（内部节流，避免每轮全树遍历）。
        i18n.apply_when_dirty(self)

    # ---------- 播报 ----------
    def _announce_render(self):
        """按当前色板重画播报正文，最新的操作在最上面。

        QTextEdit 里字符的颜色是写进文档格式的，QSS 管不到，所以换主题时
        必须整份重画。

        倒序渲染意味着每来一条就要整份重画（增量追加只能往尾部加），
        600 块的上限下这点开销可以忽略；换来的是不用滚动就能看到最新操作。
        滚动位置按「新内容的实际高度」补偿，正在看旧内容时不会被顶走。
        """
        t = self.theme.tokens()
        colors = {"title": t["INK"], "open": t["POS"], "close": t["NEG"],
                  "na": t["FAINT"], "note": t["MUTED"], "rule": t["BORDER"]}
        bar = self.announce_text.verticalScrollBar()
        keep = bar.value()
        max_before = bar.maximum()
        self.announce_text.clear()
        # 用文档游标插入，不把它设成「可见游标」：可见游标停在文末会让
        # QTextEdit 自动滚到底部，把刚画好的最新一条顶出视野。
        cursor = QTextCursor(self.announce_text.document())
        cursor.movePosition(QTextCursor.Start)
        for group in reversed(self._announce_groups):
            for kind, text in group:
                fmt = QTextCharFormat()
                fmt.setForeground(QColor(colors.get(kind, t["TEXT"])))
                if kind == "title":
                    fmt.setFontWeight(QFont.Bold)
                cursor.insertText(i18n.translate(text), fmt)
        view = self.announce_text.textCursor()
        view.movePosition(QTextCursor.Start)
        self.announce_text.setTextCursor(view)
        # 新内容插在顶部会把旧内容整体下推，补上这段高度差才不会「跳段」
        grown = bar.maximum() - max_before
        bar.setValue(0 if keep <= 2 else max(0, keep + max(0, grown)))

    def _announce_append(self, blocks: list[tuple[str, str]]):
        if not blocks:
            return
        self._announce_groups.append(list(blocks))
        self._announce_block_count += len(blocks)
        # 长了就整组砍掉最旧的，避免文档无限增长拖慢重绘
        while (self._announce_block_count > 600
               and len(self._announce_groups) > 1):
            self._announce_block_count -= len(self._announce_groups.pop(0))
        self._announce_render()

    def announce_plain_text(self) -> str:
        return self.announce_text.toPlainText().strip()

    def clear_announce(self, *_):
        self._announce_groups.clear()
        self._announce_block_count = 0
        self.announce_text.clear()
        self._announced.clear()

    def _save_sound(self, *_):
        prefs = dict(sound_enabled=self.cb_sound.isChecked(), sound_tone=self.tone_box.currentData())
        self.cfg.update(prefs)
        if not self._config_writable:
            return
        try:
            data = json.loads(CONFIG_FILE.read_text(encoding="utf-8-sig")) if CONFIG_FILE.exists() else {}
            data.update(prefs)
            tmp = CONFIG_FILE.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
            tmp.replace(CONFIG_FILE)
        except (OSError, ValueError, AttributeError):
            self._explain("提示音偏好未能写入配置，本次运行仍然有效。")

    def _play_sound(self, *, preview=False):
        if self._mute_sound or (not preview and not self.cb_sound.isChecked()):
            return
        if not sounds.play(self.tone_box.currentData()) and preview:
            message = "当前无法播放，请等待上一段提示音结束或检查音频设备。"
            if self.okx_button.isChecked():
                self.okx_page.status.setText(message)
            else:
                self.statusBar().showMessage(i18n.translate(message), 3500)

    def _load_announced(self) -> None:
        raw = self.store.get("announce_keys", "") if self.store else ""
        if not raw:
            return
        try:
            for k in json.loads(raw):
                self._announced.append(str(k))
        except (ValueError, TypeError):
            self._log("WARN", "播报去重表解析失败，重启后可能重复播报一次")

    def _save_announced(self) -> None:
        if self.store is None:
            return
        try:
            self.store.set("announce_keys", json.dumps(list(self._announced)))
        except (TypeError, ValueError):
            pass

    def _announce(self, signals: list, meta: dict, actions: list) -> None:
        """把带单员本轮新操作渲染成播报卡片，并按节流发声。

        两条铁律，否则播报会变成噪音：
        1. **超龄的开仓信号不播** —— 它本来就被 `drain()` 跳过了，没有执行；
           播出来只会让人以为刚操作过（用户实测被 11-15 的历史信号误导）。
           平仓信号不按年龄过滤：它一定会被执行，晚到也必须让人看见。
        2. **去重表持久化** —— 只用内存 deque 的话，重启后一张空表会把
           历史事件重新当成新操作播一遍。
        """
        fresh = []
        stale = 0
        now = time.time()
        max_age = float(getattr(self.rule, "signal_max_age_s", 0) or 0)
        for s in signals or []:
            fp = f"{s['ts']}|{s['symbol']}|{s['side']}|{s['action']}"
            if fp in self._announced:
                continue
            if s.get("action") == "OPEN" and max_age > 0:
                stamp = _wall_of(s.get("ts") or "")
                if stamp and now - stamp > max_age:
                    self._announced.append(fp)      # 记下，别每轮重算
                    stale += 1
                    continue
            self._announced.append(fp)
            fresh.append(s)
        if stale:
            self._log("INFO", f"跳过 {stale} 条超龄历史信号，不播报"
                              "（它们本来就没有执行）")
        # 出入金播报已停用（引擎不再产生 FUND_CHANGE）。这里保留空的
        # 收集逻辑只为兼容老库里残留的记录，新记录不会再进来。
        funds = []
        for a in actions or []:
            if a.get("type") != "FUND_CHANGE":
                continue
            fp = (f"FUND|{a.get('wallet_before')}|{a.get('wallet_after')}|"
                  f"{a.get('wall')}")
            if fp in self._announced:
                continue
            self._announced.append(fp)
            funds.append(a)
        if not fresh and not funds:
            return
        # 组内也按时间倒序：播报是「最新在最上面」，同一轮进来多条时
        # 不能靠上游给的顺序（引擎给的是重放用的正序）。
        fresh.sort(key=lambda x: x["ts"], reverse=True)
        funds.sort(key=lambda x: float(x.get("wall") or 0), reverse=True)
        # 昵称只认本次会话确认过的那个；没确认就写「未确认」，
        # 不用配置缓存冒充（缓存可能是上一个带单员的）。
        nick = ((meta or {}).get("nickname")
                or (self._lead_verified[1]
                    if self._lead_verified[0] == str(
                        self.cfg.get("portfolio_id") or "") else "")
                or "未确认")
        # 同轮「开→平→再开」时同品种有多个动作，按动作类型配对，
        # 不能用 dict[symbol] 让后一个覆盖前一个。
        acts = list(actions or [])
        simulated = self.mode_box.currentData() == "dry-run"
        blocks: list[tuple[str, str]] = []

        for s in fresh:
            verb = ("开多" if s["side"] == "LONG" else "开空") \
                if s["action"] == "OPEN" else \
                ("平多" if s["side"] == "LONG" else "平空")
            tag = "open" if s["action"] == "OPEN" else "close"
            blocks.append(("rule", "─" * 46 + "\n"))
            blocks.append((tag, f"{s['symbol']} · {verb}\n"))
            blocks.append(("", f"带单员：{nick}\n"))
            blocks.append(("", f"成交数量：{s['qty']}\n"))
            blocks.append(("", f"成交金额：{s['notional']:.2f} USDT\n"))
            blocks.append(("", f"成交均价：{s['price']:.8g}\n"))
            if s.get("realized_pnl") is not None:
                blocks.append(("", f"已实现盈亏：{s['realized_pnl']:.2f} USDT\n"))
            # 公开 bapi 不给他的杠杆与保证金，这几行直接不写 —— 播报是用来
            # 照着操作的，塞「不可用」只是噪音。
            want = "ENTRY" if s["action"] == "OPEN" else "CLOSE_FOLLOW"
            a = next((x for x in acts
                      if x.get("type") == want
                      and x.get("symbol") == s["symbol"]
                      and (not s.get("key") or x.get("source_key") == s["key"])), None)
            if a and a.get("cancel_only"):
                note = "本程序动作：仅撤单（无仓位可平）"
            elif a and a.get("type") == "ENTRY":
                note = ("本程序动作：历史未平仓位挂更优价限价单"
                        if a.get("historical") else
                        f"本程序动作：挂限价单 {a['qty']} @ {a['limit']}")
            elif a and a.get("type") == "CLOSE_FOLLOW":
                note = f"本程序动作：按 {a['close_ratio'] * 100:.1f}% 比例平仓"
            else:
                note = "本程序动作：未关联直接委托"
            blocks.append(("note", note + ("（模拟）\n" if simulated else "\n")))
            blocks.append(("", f"时间：{s['ts']}\n"))

        for a in funds:
            amt = float(a.get("amount") or 0.0)
            inflow = amt > 0
            blocks.append(("rule", "─" * 46 + "\n"))
            blocks.append(("open" if inflow else "close",
                           f"余额{'+' if inflow else '-'}变化"
                           "（原因未公开，非出入金）\n"))
            blocks.append(("", f"带单员：{nick}\n"))
            blocks.append(("", f"变动金额：{amt:+.8f} USDT\n"))
            blocks.append(("", f"余额："
                               f"{float(a.get('wallet_before') or 0):.8f} → "
                               f"{float(a.get('wallet_after') or 0):.8f} USDT\n"))
            blocks.append(("", "保证金余额："
                               f"{float(a.get('margin_balance') or 0):.8f} USDT\n"))
            blocks.append(("", "未实现盈亏："
                               f"{float(a.get('unrealized') or 0):+.8f} USDT\n"))
            blocks.append(("na", "口径：" + ("空仓精确" if a.get("anchored")
                                            else "持仓推算（含浮亏估算）") + "\n"))
            blocks.append(("note", "影响：后续开仓的敞口比例按新余额计算\n"))
            if a.get("wall"):
                stamp = datetime.fromtimestamp(
                    float(a["wall"])).strftime("%Y-%m-%d %H:%M:%S")
                blocks.append(("", f"时间：{stamp}\n"))

        self._announce_append(blocks)
        self._save_announced()
        if (self.cb_sound.isChecked()
                and time.monotonic() - self._last_sound > 3.0):
            self._last_sound = time.monotonic()
            self._play_sound()

    def _switch_lead(self, new_id: str, old_id: str) -> bool:
        if self.following:
            self._explain("停止跟单后才能切换带单员。")
            return False
        if not self.monitor.lock.acquire(blocking=False):
            self._log("WARN", "订单处理中，暂时无法切换带单员")
            return False
        try:
            if not self._api_lock.acquire(blocking=False):
                self._explain("带单数据正在同步，请稍后再切换。")
                return False
            try:
                if self.engine.pending and not self._account_matches():
                    self._explain("请切到公开监控，停止监控后归档旧模拟挂单。" if self._has_old_simulation()
                                  else "仍有入场挂单，请在原账户处理后再切换带单员。")
                    return False
                self.engine.begin_following(new_id)
                self.engine.set_follow_enabled(False)
                self._finish_lead_switch(new_id, old_id)
            finally:
                self._api_lock.release()
        except Exception as exc:
            self._log("ERROR", f"切换带单员失败 {exc}")
            return False
        finally:
            self.monitor.lock.release()
        return True

    def _finish_lead_switch(self, new_id, old_id):
        """换带单员：重建数据源、清缓存、清去重水位；挂单状态保留。"""
        with self._api_lock:
            self.api = None
            self._api_pid = ""
            self._detail_cache = None
            self._detail_ts = 0.0
        self.cfg["portfolio_id"] = new_id
        self._snapshot_time = 0
        self._snapshot_config = self._comparison = None
        self._last_fills = []
        self._lead_perf = {}
        self._last_perf_fetch = None
        self._render_latency({})
        self._public_replay = None
        self._update_reviews({})
        self._fills_rows = []
        self.engine._replay = None
        self._render_fills()
        self._render_lead_pos()
        self._refresh_sim()
        self._render_pnl(self._last_pnl)
        self.cfg["lead_nickname"] = ""
        self.cfg["lead_nickname_pid"] = ""
        # 换人即作废：标题必须先回到「未连接」，等新带单员的接口返回再显示，
        # 否则旧名字会顶着新 portfolioId 显示一段时间。
        self._lead_verified = ("", "")
        self.lead_title.setProperty("keepNativeLanguage", False)
        self.lead_title.setText(self._lead_display())
        # 引擎负责清 seen / 账本、重置跟单起点、下轮重建基线。
        self._refresh_lead_name()
        i18n.set_text(self._lead_label, f"当前：{new_id}")
        self._log("INFO", f"跟单目标已切换 {old_id} -> {new_id}，"
                          "起点已重置，带单员原有仓位不跟随，下轮建立基线")

    def _apply_lead(self, *_):
        try:
            new_id = binance_id(self.edit_pid.text())
            if new_id == EXAMPLE_PORTFOLIO_ID:
                raise ValueError("请使用实际带单员，示例 ID 无法使用")
        except ValueError as exc:
            reason = str(exc)
            self.statusBar().showMessage(i18n.translate(reason), 5000)
            self._log("ERROR", reason)
            self.edit_pid.setFocus()
            return
        self.edit_pid.setText(new_id)
        if self._save_config(lead_id=new_id):
            self._note_setup_ready()

    def clear_log(self, *_):
        self.log_records.clear()
        self._redraw_log()

    @staticmethod
    def _log_role(level: str) -> str:
        return {"ACTION": "INK", "WARN": "WARN", "ERROR": "BAD"}.get(level, "")

    def _update_log_status(self, shown: int | None = None):
        if shown is None:
            shown = self.tree_log.rowCount()
        i18n.set_text(self.log_status,
            f"共 {len(self.log_records)} 条 · 当前显示 {shown} 条 · "
            f"上限 {self.log_records.maxlen}")

    def _redraw_log(self):
        level = self.log_level.currentText() if hasattr(self, "log_level") else "ALL"
        kw = (self.log_search.text().strip().lower()
              if hasattr(self, "log_search") else "")
        t = self.theme.tokens()
        rows = []
        for rec in self.log_records:
            if level != "ALL" and rec[1] != level:
                continue
            if kw and kw not in rec[2].lower() and kw not in i18n.translate(rec[2]).lower():
                continue
            rows.append(rec)
        aligns = self.tree_log._aligns
        self.tree_log.setRowCount(len(rows))
        for r, rec in enumerate(rows):
            role = self._log_role(rec[1])
            color = t.get(role) if role else None
            # 重画时也走译文（切语言、切主题后都正确）
            shown = (rec[0], rec[1], i18n.translate(rec[2]))
            for c, v in enumerate(shown):
                self.tree_log.setItem(r, c, self._mk_item(v, aligns[c],
                                                          mono=c == 0,
                                                          color=color,
                                                          tip=v))
        self._update_log_status(len(rows))
        if rows:
            self.tree_log.scrollToBottom()

    def _log(self, level: str, text: str):
        ui_log = getattr(self, "_ui_logger", None)
        if ui_log is not None:
            ui_log.log({"ACTION": logging.INFO, "WARN": logging.WARNING,
                        "ERROR": logging.ERROR}.get(level, logging.INFO), text)
        rec = (datetime.now().strftime("%H:%M:%S"), level, text)
        self.log_records.append(rec)          # deque(maxlen=N) 自动淘汰最旧
        # 显示用译文；log_records 里保留原文，中文关键字搜索仍有效。
        shown_rec = (rec[0], rec[1], i18n.translate(text))
        level_filter = self.log_level.currentText()
        kw = self.log_search.text().strip().lower()
        if (level_filter == "ALL" or level_filter == level) and (
                not kw or kw in text.lower() or kw in shown_rec[2].lower()):
            t = self.theme.tokens()
            role = self._log_role(level)
            color = t.get(role) if role else None
            aligns = self.tree_log._aligns
            r = self.tree_log.rowCount()
            self.tree_log.insertRow(r)
            for c, v in enumerate(shown_rec):
                self.tree_log.setItem(r, c, self._mk_item(v, aligns[c],
                                                          mono=c == 0,
                                                          color=color,
                                                          tip=v))
            if r + 1 > self.log_records.maxlen:
                self.tree_log.removeRow(0)
            self.tree_log.scrollToBottom()
        self._update_log_status()

    # ---------- 收尾 ----------
    def closeEvent(self, event):
        okx = self.okx_page
        if okx.busy == "write":
            event.ignore()
            self.okx_button.setChecked(True)
            okx.status.setText("请等待 OKX 跟单请求返回后再退出")
            return
        if self.guide is not None:
            self.guide.close()
        self.monitor.shutdown()
        if not self.monitor.lock.acquire(blocking=False):
            event.ignore()
            QTimer.singleShot(300, self.close)
            return
        self.monitor.lock.release()
        okx.shutdown()
        self.workspace.background.close_window()
        self.trial_page.stop()
        self.stop_polling()
        set_keep_awake(False)
        self._timer.stop()
        logging.getLogger().removeHandler(self._handler)
        if self.store:
            self.store.close()
        super().closeEvent(event)


def selftest(app: QApplication) -> dict:
    # 自检会点「切主题」，而 _toggle_theme() 末尾要存盘。不把配置路径挪走的话，
    # 每跑一次回归就把用户的真实 gui-config.json 覆盖一遍（曾把
    # better_price_enabled 写成 false、theme 写成 dark）。指向临时文件，
    # 顺带保证自检从 DEFAULTS 起步、不受本机配置影响。
    global CONFIG_FILE, LOG_FILE
    real_cfg = CONFIG_FILE
    real_log = LOG_FILE
    tmp_cfg = Path(tempfile.gettempdir()) / "leadcopy-selftest-config.json"
    tmp_log = Path(tempfile.gettempdir()) / "leadcopy-selftest.log"
    CONFIG_FILE = tmp_cfg
    # 日志同理：自检会跑一批假的带单员成交，写进真实日志就成了
    # 「11:13 开了 BTCUSDT」这种根本不存在的历史，复盘时误导人。
    LOG_FILE = tmp_log
    try:
        return _selftest_body(app)
    finally:
        CONFIG_FILE = real_cfg
        LOG_FILE = real_log
        for p in (tmp_cfg, tmp_log):
            try:
                p.unlink(missing_ok=True)
            except OSError:
                pass


def format_action(a: dict) -> str:
    """把引擎的动作字典写成一行可读的中文。

    原来直接 `json.dumps` 整条 dict，事件日志里是
    `{"type": "ENTRY", "symbol": "ZECUSDT", "side": "SHORT", ...}` 这种被
    列宽截断的原始串 —— 复盘时既看不懂也读不全。动作是给人看的，
    字段名和布尔值都该翻成人话；原始 dict 仍完整保留在 `engine.actions` 里，
    需要程序化处理时取那个。
    """
    kind = a.get("type") or "?"
    sym = a.get("symbol") or ""
    if kind == "ENTRY":
        side = "多" if a.get("side") == "LONG" else "空"
        bits = [f"挂单 {sym} {side} {a.get('qty')} 张 @ {a.get('limit')}",
                f"带单员名义 {a.get('lead_notional')} U"]
        ratio = a.get("notional_ratio")
        if isinstance(ratio, (int, float)):
            bits.append(f"占带单员总仓位 {ratio * 100:.2f}%")
        bits.append(f"跟单 {a.get('copy_multiplier', 1)}× · 杠杆 {a.get('leverage')}× · {a.get('price_mode')}")
        if a.get("historical"):
            bits.append("历史未平仓位")
        return "开仓跟随：" + " · ".join(bits)
    if kind == "CLOSE_FOLLOW":
        if a.get("cancel_only"):
            return (f"平仓跟随 {sym}：本程序无仓位，仅撤单"
                    f"（撤挂单={'是' if a.get('cancelled_pending') else '否'}）")
        pct = a.get("close_ratio")
        pct_txt = f"{pct * 100:.2f}%" if isinstance(pct, (int, float)) else "?"
        return (f"平仓跟随 {sym}：按 {pct_txt} 平 {a.get('close_qty')} 张"
                f"（撤挂单={'是' if a.get('cancelled_pending') else '否'}）")
    if kind in ("ENTRY_SETTLED", "ENTRY_TIMEOUT") and "executed" in a:
        result = "超时撤单" if kind == "ENTRY_TIMEOUT" else "挂单结算"
        return f"{sym} {result} · 已成交 {a['executed']:.10g} · 撤销量 {a['remaining']:.10g}"
    if kind == "ENTRY_SETTLED":
        return (f"挂单结果 {sym}：" +
                ("已成交" if a.get("filled") else "未成交（已撤单）"))
    if kind == "ENTRY_TIMEOUT":
        return f"{sym} 超时撤单"
    if kind == "RECONCILE_ADOPT":
        syms = a.get("symbols") or []
        return f"挂单对账：接管 {len(syms)} 笔本程序遗留挂单（{', '.join(syms)}）"
    if kind == "FUND_CHANGE":
        # 已停用：公开接口没有出入金流水，钱包余额变化的原因无法确定
        # （手续费/资金费/没跟到的平仓/结算都可能）。老的库里如果还有
        # 这类记录，只写「余额变化」，绝不再说成「转入/转出」。
        amt = float(a.get("amount") or 0.0)
        return (f"带单员余额变化 {amt:+.4f} USDT"
                f"（{float(a.get('wallet_before') or 0):.4f} → "
                f"{float(a.get('wallet_after') or 0):.4f}；"
                "原因未公开，不作为出入金）")
    return f"{kind} {json.dumps(a, ensure_ascii=False)}"


def switch_broker_check(app: QApplication) -> dict:
    """模拟仓切换隔离：dry-run→dry-run 不丢持仓，dry-run→live 必须清空。"""
    import tempfile
    from pathlib import Path
    from state_store import StateStore
    global CONFIG_FILE, LOG_FILE
    d = Path(tempfile.mkdtemp())
    cfile, lfile = d / "cfg.json", d / "log.log"
    cfile.write_text("{}", encoding="utf-8")
    old_cfg, old_log = CONFIG_FILE, LOG_FILE
    CONFIG_FILE, LOG_FILE = cfile, lfile
    global STATE_FILE
    old_db = STATE_FILE
    STATE_FILE = d / "isolated.db"
    try:
        ui = App(enable_store=True)
    finally:
        STATE_FILE = old_db
        CONFIG_FILE, LOG_FILE = old_cfg, old_log
    ui._offline = True
    ui._mute_sound = True
    cfg = {"mode": "dry-run", "api_key": "FAKE", "api_secret": "FAKE",
           "leverage": 20, "improve_pct": 0.3, "slippage_tol_pct": 0.3,
           "better_price_enabled": True, "margin_type": "CROSSED",
           "rebalance": True}
    # 模拟盘已有持仓与账本
    ui.broker.positions["BTCUSDT"] = 0.082
    ui.broker.entry["BTCUSDT"] = 64000.0
    ui.engine._add_filled("BTCUSDT", "SHORT", 0.082)
    ui._save_sim_broker()
    # dry-run → dry-run（sig 带 key）：持仓与账本必须保留
    ui._switch_broker("dry-run", cfg, ("dry-run", "FAKE", "FAKE"))
    same_sim_ok = (ui.broker.positions.get("BTCUSDT", 0) == 0.082
                   and ui.engine.filled_of("BTCUSDT", "SHORT") == 0.082)
    # dry-run → live：必须清空隔离（用假 key 让流程走完）
    live_cfg = dict(cfg, mode="live", api_key="k", api_secret="s")
    from unittest.mock import patch
    with patch("chatdsn.binance.BinanceService._sync_server_time"):
        ui._switch_broker("live", live_cfg, ("live", "k", "s"))
    to_live_ok = (ui.engine.filled_of("BTCUSDT", "SHORT") == 0
                  and not isinstance(ui.broker, MemoryBroker))
    ui.close()
    return {"same_sim_ok": same_sim_ok, "to_live_ok": to_live_ok}


def sim_live_check(ui) -> dict:
    """点「按账户权益」之后，这一页就是实盘对账，文案不能还写着「模拟」。

    实测过的坑：资金对齐了，摘要还是「模拟资金 92.63 U」，用户以为按钮没反应。
    """
    saved = ui.edit_sim_equity.text()
    saved_eq = ui.rule.my_equity
    ui._sim_use_real_equity()
    out = {"title": ui.sim_title.text(), "summary": ui.sim_summary.text()}
    # 权益每轮都在变（浮盈），口径不能因为波动 5% 就切回「模拟」
    ui.rule.my_equity = saved_eq * 1.05
    ui._refresh_sim()
    out["after_move_title"] = ui.sim_title.text()
    out["after_move_summary"] = ui.sim_summary.text()
    ui.rule.my_equity = saved_eq
    ui._sim_pin_real = False
    ui.edit_sim_equity.setText(saved or "1000")
    ui._refresh_sim()
    out["unpinned_title"] = ui.sim_title.text()
    return out


def lead_title_check(ui) -> dict:
    """标题里的带单员标识必须「确认后才显示」，不能靠配置缓存。

    未确认时写「未连接」；确认后写成「昵称 · portfolioId 尾 6 位」。
    """
    saved = ui._lead_verified
    # 先清掉确认状态：不管之前跑过什么，未确认就必须是「未连接」
    ui._lead_verified = ("", "")
    ui.lead_title.setText(ui._lead_display())
    before = ui.lead_title.text()
    try:
        ui._set_lead_nickname("自检带单员")
        after = ui.lead_title.text()
        pid = str(ui.cfg.get("portfolio_id") or "")
        tail_ok = pid[-6:] in after if pid else True
    finally:
        ui._lead_verified = saved
        ui.lead_title.setText(ui._lead_display())
    return {"before": before, "after": after,
            "unconfirmed_blank": before == "未连接",
            "tail_ok": tail_ok}


def self_drag_check(ui) -> dict:
    """成交表的列宽必须能手动拖：Stretch 模式的列拖不动。

    直接改列宽，改不动就说明这一列还是 Stretch。
    """
    hdr = ui.tree_fills.horizontalHeader()
    before = ui.tree_fills.columnWidth(0)
    hdr.resizeSection(0, before + 60)
    after = ui.tree_fills.columnWidth(0)
    hdr.resizeSection(0, before)
    return {"before": before, "after": after, "draggable": after == before + 60}


def _selftest_body(app: QApplication) -> dict:
    ui = App(enable_store=False)
    ui._offline = True
    # The offscreen Qt backend already isolates the desktop. Keep keyboard focus for QTest.
    ui.setAttribute(Qt.WA_DontShowOnScreen, app.platformName() != "offscreen")
    ui.resize(1360, 860)
    ui.show()
    app.processEvents()
    # Inject the regression broker only into this isolated test window.
    from tests.ui_check import verify_public_mode
    verify_public_mode(ui, app)
    ui._mode_choices = lambda: [("dry-run", "Test broker"), ("testnet", "测试网"), ("live", "实盘")]
    ui._on_mode_change()
    # 全仓锁定：即使切到 live 再保存，managed_capital 也不变（没有可改的入口）。
    _cfg_saved = dict(ui.cfg)
    _has_saved = ui._has_credentials
    ui._has_credentials = lambda: True
    ui._on_mode_change()
    ui.mode_box.setCurrentIndex(ui.mode_box.findData("live"))
    ui._save_config()
    live_cap_kept = ui.cfg["managed_capital"] == _cfg_saved["managed_capital"]
    ui.mode_box.setCurrentIndex(0)
    ui._has_credentials = _has_saved
    ui.cfg.clear()
    ui.cfg.update(_cfg_saved)

    ui._set_follow(True, log=False)  # 演练开启后的模拟交易
    ui._mute_sound = True
    # 自检不依赖磁盘上的用户配置：固定 dry-run + 默认幅度
    ui.mode_box.setCurrentIndex(0)
    ui.cb_better.setChecked(True)
    ui.edit_improve.setText("0.3")
    ui.edit_slip.setText("0.3")
    ui._on_price_mode_change()
    fills = parse(WEB_SAMPLE)
    ui.engine.needs_baseline = False        # 跳过基线，直接跑事件链路
    # 自检用固定历史时间戳做样本，关掉运行时的超龄信号检查
    ui.rule.signal_max_age_s = 0
    ui._process_sync(fills)
    app.processEvents()

    # 轮询间隔的回归保护：running 在轮询期间恒为 set，用 running.wait(N)
    # 会立刻返回，实际间隔只剩一次网络请求。等待必须用独立的 _poll_wake。
    ui._poll_wake.clear()
    t0 = time.monotonic()
    ui._poll_wake.wait(0.2)
    wake_ms = (time.monotonic() - t0) * 1000
    ui.running.set()
    t1 = time.monotonic()
    ui.running.wait(0.2)
    running_ms = (time.monotonic() - t1) * 1000
    ui.running.clear()
    wait_separated = wake_ms >= 150 and running_ms < 50

    # 开关按钮只切显示，不启动后台线程；自检不联网。
    ui._set_poll_button(True)
    running_text = ui.poll_btn.text()
    ui._set_poll_button(False)
    idle_text = ui.poll_btn.text()

    # 跟单开关与轮询独立：切跟单不动 running，按钮文字随之切换。
    ui.running.clear()
    _follow0 = ui.following
    ui.toggle_follow()
    off_text = ui.follow_btn.text(); off_running = ui.running.is_set()
    off_role = ui.follow_btn.property("role")
    ui._set_follow(True, log=False)
    on_text = ui.follow_btn.text(); on_role = ui.follow_btn.property("role")
    ui.following = _follow0; ui._set_follow(_follow0)
    follow_probe = {
        "off_text": off_text, "on_text": on_text,
        "off_role": off_role, "on_role": on_role,
        "independent": not off_running,
    }

    # 主题：一次 setStyleSheet 换整棵树，QSS 文本必须真的变了；
    # 且表格/播报里手写的颜色要被重涂成新色板。
    ann_before = ui.announce_plain_text()
    start_theme = ui.theme.current
    dark_qss = app.styleSheet()
    ui._toggle_theme()
    app.processEvents()
    light_qss = app.styleSheet()
    fills_color = (ui.tree_fills.item(0, 0).foreground().color().name()
                   if ui.tree_fills.rowCount() else None)
    ui._toggle_theme()
    app.processEvents()
    dark_color = (ui.tree_fills.item(0, 0).foreground().color().name()
                  if ui.tree_fills.rowCount() else None)

    # 盈亏页：喂一份构造好的快照，验证「净值 = 钱包 + 浮盈」这条口径真的
    # 走到了控件上。不联网，也不写库。
    ui._render_pnl({
        "mode": "live",
        "curve": [{"ts": time.time()-1, "equity": 100.0, "unreal": 0.0},
                  {"ts": time.time(), "equity": 100.0, "unreal": 5.0}],
        "pos_rows": [{"symbol": "BTCUSDT", "side": "LONG", "qty": 0.01,
                      "entry": 68000.0, "mark": 68500.0, "unreal": 5.0,
                      "notional": 685.0}],
        "trades": [{"ts": 2.0, "kind": "CLOSE", "symbol": "BTCUSDT",
                    "side": "LONG", "qty": 0.01, "price": 68500.0,
                    "notional": 685.0, "realized": 5.0, "note": "带单员平仓"}],
        "unreal": 5.0, "realized": 5.0})
    # 交易员仓位页：喂一份重放结果，验证能画出仓位、且不掺我方数据。
    class _FakeRep:
        totals = {("BTCUSDT", "LONG"): {
            "qty": 2.0, "notional": 136000.0, "avg_price": 68000.0}}
    ui.engine._replay = _FakeRep()
    ui.engine.lead_wallet = 300000.0
    ui._render_lead_pos()
    lead_pos_probe = {
        "tab_exists": any(ui.pnl_tabs.tabText(i) == "交易员仓位"
                          for i in range(ui.pnl_tabs.count())),
        "rows": ui.tree_lead_pos.rowCount(),
        "cols": ui.tree_lead_pos.columnCount(),
        "first": [ui.tree_lead_pos.item(0, c).text()
                  for c in range(ui.tree_lead_pos.columnCount())]
                 if ui.tree_lead_pos.rowCount() else None,
    }
    pnl_probe = {
        "cols_pos": ui.tree_pnl_pos.columnCount(),
        # 概览不再重复展示平仓/撤单明细（独立成交事件页负责）。
        "no_trade_table": not hasattr(ui, "tree_pnl_trade"),
        "lead_pos": lead_pos_probe,
        "net": ui.pnl_metrics["net"].text(),
        "total": ui.pnl_metrics["total"].text(),
        "mode": ui.pnl_mode.text(),
        "curve_pts": len(ui.pnl_curve._pts),
        "pos_rows": ui.tree_pnl_pos.rowCount(),
        "span_count": ui.pnl_span.count(),
        "span_default": ui.pnl_span.currentData(),
    }
    # 让历史开单表基于同一份 pnl 数据渲染（含上面喂的 trades）。
    ui._set_sim_trade_rows()

    # 配色方案：两套方案必须真的把 POS / NEG 换位，
    # 否则「开多绿、开空红」这个开关就是个摆设。
    tok_b = dict(ui.theme.tokens())
    ui.theme.set_scheme("cn")
    tok_c = dict(ui.theme.tokens())
    ui.theme.set_scheme("binance")
    scheme_probe = {"binance_pos": tok_b["POS"], "cn_pos": tok_c["POS"],
                    "swapped": tok_b["POS"] == tok_c["NEG"]}
    # 语言切换：英文下关键文案必须翻译、切回中文恢复，且不留全局副作用。
    _zh_tab = ui.nb.tabText(0)
    i18n.set_language("en")
    i18n.apply_widget(ui)
    _en_tab = ui.nb.tabText(0)
    _en_btn = ui.btn_close_all.text()
    i18n.set_language("zh")
    i18n.apply_widget(ui)
    lang_probe = {
        "zh": _zh_tab, "en": _en_tab, "en_btn": _en_btn,
        "restored": ui.nb.tabText(0),
    }
    # 杠杆：改输入框后必须进配置并写进 rule
    ui.edit_leverage.setText("50")
    lev_cfg = ui._collect_config() or {}
    ui.edit_leverage.setText(str(ui.cfg["leverage"]))
    # 运行态快照必须带止损线与补差开关，否则 _apply_runtime 读 cfg 时
    # 恒为 0/True：爆仓止损全程失效、对账补差勾选无效（审查发现的 bug）。
    cfg_keys_probe = {
        "has_liq_guard": "liq_guard_pct" in lev_cfg,
        "liq_guard_val": lev_cfg.get("liq_guard_pct"),
        "has_rebalance": "rebalance" in lev_cfg,
    }

    # 超龄开仓信号不许进播报：用户被 11-15 的历史信号误导过，
    # 那条信号本来就被 drain() 跳过、并没有执行。
    ui._announced.clear()
    ui.rule.signal_max_age_s = 900
    ui._announce([{"ts": "2026-11-15 07:21:39", "action": "OPEN",
                   "side": "LONG", "symbol": "OLDUSDT", "qty": 1.0,
                   "notional": 100.0, "price": 100.0,
                   "realized_pnl": None}], {}, [])
    stale_skipped = "OLDUSDT" not in ui.announce_plain_text()
    ui.rule.signal_max_age_s = 0
    ui._announced.clear()

    # 管理额度：可用 100 U 只划 50 U 给程序时，仓位必须按 50 算；
    # 额度填 0 = 用全部；额度超过权益 = 按权益封顶（不能凭空放大）。
    cap_probe = {
        "nan": norm_capital("nan"),
        "neg": norm_capital("-5"),
        "text": norm_capital("abc"),
        "half_text": norm_capital("50"),
        "half": basis_of(100.0, 50.0),
        "all": basis_of(100.0, 0.0),
        "over": basis_of(100.0, 200.0),
        "zero_wallet": basis_of(0.0, 50.0),
        # 资金分配卡已删：金额恒为配置值（全仓），从 _current_capital 读。
        "entry": ui._current_capital(),
    }

    # 带单员平完后，仓位对账不得再显示「应开/待补」残值。
    # 构造：开多 1 张 @68000，随后全额平掉；replay 后这一腿的目标字段
    # 必须全为 0，GUI 才会跳过这一行（否则就是截图里「名义0、应开3375」）。
    _rp = SimPortfolio(1000.0, 20)
    _op = Fill(ts="2026-11-15 07:00:00", action="OPEN", side="LONG",
               symbol="BTCUSDT", price=68000.0, qty=1.0, notional=68000.0)
    _cl = Fill(ts="2026-11-16 13:00:00", action="CLOSE", side="LONG",
               symbol="BTCUSDT", price=68500.0, qty=1.0, notional=68500.0,
               realized_pnl=500.0)
    _res = _rp.replay([_op, _cl], 300000.0, lambda s: 0.01, lambda s: 0.001,
                      Rule(), marks={})
    _leg = _res.legs[0] if _res.legs else None
    # 价格暴涨后部分平仓：平 0.5 张，但用翻倍的平仓价（名义 68000 已等于
    # 开仓全额）。名义必须按**数量比例**扣到约一半，不能被平仓价减到 0，
    # 否则「平一半」会被误判成「全平」（agent 审查发现的口径 bug）。
    _cl2 = Fill(ts="2026-11-16 14:00:00", action="CLOSE", side="LONG",
                symbol="BTCUSDT", price=136000.0, qty=0.5, notional=68000.0,
                realized_pnl=499.0)
    _res2 = _rp.replay([_op, _cl2], 300000.0, lambda s: 0.01, lambda s: 0.001,
                       Rule(), marks={})
    _leg2 = _res2.legs[0] if _res2.legs else None
    closed_leg_probe = {
        "has_leg": _leg is not None,
        "clean": bool(_leg) and (
            _leg.lead_notional == 0 and _leg.target_qty == 0
            and _leg.target_notional == 0 and _leg.ratio == 0),
        # 部分平仓：数量剩 0.5、名义约 34000（开仓名义的一半）、仍有应开目标。
        "partial_kept": bool(_leg2) and (
            abs(_leg2.lead_qty - 0.5) < 1e-9
            and abs(_leg2.lead_notional - 34000.0) < 1e-6
            and _leg2.target_qty > 0),
    }

    lead_probe = {
        "liq_guard_box": ui.edit_liq_guard.text(),
        "liq_guard_in_inputs": ui._inputs.get("liq_guard_pct") is ui.edit_liq_guard,
        "title_visible": not ui.lead_title.isHidden(),
        "title_text": ui.lead_title.text(),
        "engines": 1,
    }

    # 资金分配卡已删除：全仓交给程序管理，金额恒为配置值（默认 0）。
    # 验证 _current_capital 不再依赖任何输入框、爆仓保护框仍在。
    capital_value = ui._current_capital()
    capital_locked = capital_value == norm_capital(
        ui.cfg.get("managed_capital") or "0")
    liq_guard_ok = ui.edit_liq_guard.text().strip() != ""

    # 首次使用门禁：示例 ID 或无 Key 都不许轮询，配好两者才放行。
    # 只算判定、不启线程、不联网。_has_credentials 会回退到 env/.env，
    # 本机可能真有 Key，所以临时替换成可控函数，测完还原。
    _pid_saved = ui.cfg["portfolio_id"]
    _has_saved = ui._has_credentials
    ui._has_credentials = lambda: False
    gate_no_key = not ui._setup_ready()[0]
    ui._has_credentials = lambda: True
    ui.cfg["portfolio_id"] = EXAMPLE_PORTFOLIO_ID
    gate_placeholder = not ui._setup_ready()[0]
    ui.cfg["portfolio_id"] = "1234567890987654321"      # 合法的非示例 ID
    gate_ok = ui._setup_ready()[0]
    ui._has_credentials = _has_saved
    ui.cfg["portfolio_id"] = _pid_saved

    manual_probe = {
        "capital_locked": capital_locked,
        "liq_guard_ok": liq_guard_ok,
        "gate_placeholder": gate_placeholder,
        "gate_ok": gate_ok,
        "live_cap_kept": live_cap_kept,
        "stale_skipped": stale_skipped,
        "cancel": ui.btn_cancel_pending.text(),
        "close": ui.btn_close_sel.text(),
        "all": ui.btn_close_all.text(),
        "custom": ui.btn_close_custom.text(),
        "page_h": ui.nb.widget(0).height(),
        "pos_bottom": (ui.tree_pnl_pos.mapTo(
            ui, ui.tree_pnl_pos.rect().bottomLeft()).y()),
        # 概览页现在整体可滚动，内容可以比视口高。真正要守的是
        # 「按钮不被持仓表压住」，而不是「所有东西都塞进一屏」。
        "btn_top": ui.btn_close_sel.mapTo(
            ui, ui.btn_close_sel.rect().topLeft()).y(),
    }

    result = {
        "leads": lead_probe,
        "capital": cap_probe,
        "switch": switch_broker_check(app),
        "closed_leg": closed_leg_probe,
        "manual": manual_probe,
        "scheme": scheme_probe,
        "lang": lang_probe,
        "leverage": {"cfg": lev_cfg.get("leverage"),
                     "rule": ui.rule.leverage},
        "cfg_keys": cfg_keys_probe,
        "poll_wait": {"wake_ms": round(wake_ms),
                      "running_ms": round(running_ms),
                      "separated": wait_separated},
        "default_tab": {"current": ui.nb.currentIndex(),
                        "title": ui.nb.tabText(ui.nb.currentIndex()),
                        "pages": ui.nb.count()},
        "poll_toggle": {"running": running_text, "idle": idle_text},
        "follow_toggle": follow_probe,
        "lead_header": ui.lead_title.text(),
        "lead_title_check": lead_title_check(ui),
        "titlebar": {
            "height": ui.titlebar.height(),
            "expected": TITLEBAR_H,
            "frameless": bool(ui.windowFlags() & Qt.FramelessWindowHint),
            "qss_themed": "QWidget#titlebar" in app.styleSheet(),
            "win_roles": [ui.btn_min.property("role"),
                          ui.btn_max.property("role"),
                          ui.btn_close.property("role")],
        },
        "tabs": [ui.nb.tabText(i) for i in range(ui.nb.count())],
        "events_rows": ui.tree_fills.rowCount(),
        "pnl": pnl_probe,
        "fills_drag": self_drag_check(ui),
        "fills_table": {
            "cols": ui.tree_fills.columnCount(),
            "heads": [ui.tree_fills.horizontalHeaderItem(i).text()
                      for i in range(ui.tree_fills.columnCount())],
            "first_open": next(
                ([ui.tree_fills.item(r, c).text()
                  for c in range(ui.tree_fills.columnCount())]
                 for r in range(ui.tree_fills.rowCount())
                 if ui.tree_fills.item(r, 1).text() == "开"), None),
        },
        "actions": list(ui.engine.actions)[-4:],
        "pending": ui.engine.state()["pending"],
        "calls": [c for c in ui.broker.calls if c[0] in ("LIMIT", "CANCEL_ALL")],
        "announce_text": ui.announce_plain_text(),
        "sim": {
            "cols": ui.tree_sim.columnCount(),
            "rows": ui.tree_sim.rowCount(),
            "equity": ui.edit_sim_equity.text(),
            "first": ([ui.tree_sim.item(0, c).text()
                       for c in range(ui.tree_sim.columnCount())]
                      if ui.tree_sim.rowCount() else None),
            "summary": ui.sim_summary.text(),
            "live": sim_live_check(ui),
        },
        "order": {
            # 成交事件：最新一条必须在第一行
            "fills_desc": (
                [ui.tree_fills.item(r, 0).text()
                 for r in range(ui.tree_fills.rowCount())]
                == sorted([ui.tree_fills.item(r, 0).text()
                           for r in range(ui.tree_fills.rowCount())],
                          reverse=True)),
            # 动作日志必须是中文人话，不是 json.dumps 出来的原始 dict
            "action_log": [r[2] for r in ui.log_records if r[1] == "ACTION"][:4],
            # 操作播报：最新一条必须画在最上面
            "announce_stamps": re.findall(
                r"时间：(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})",
                ui.announce_plain_text()),
        },
        "price_mode": ui.executor.price_mode_text(),
        "theme": {"start": start_theme, "dark_len": len(dark_qss),
                  "light_len": len(light_qss),
                  "changed": dark_qss != light_qss,
                  "fills_color_light": fills_color,
                  "fills_color_dark": dark_color,
                  "back_to_start": ui.theme.current,
                  "announce_len_before": len(ann_before),
                  "announce_len_after": len(ui.announce_plain_text())},
        "entry_price_compare": {
            "better": entry_limit_price(68000.0, "LONG", 0.00001,
                                        0.003, 0.003, True),
            "tolerance": entry_limit_price(68000.0, "LONG", 0.00001,
                                           0.003, 0.003, False),
            # 实时价更优（做多已跌破信号）：挂单价应跟随实时价，不再死守 67796。
            "live_better_long": entry_limit_price(
                68000.0, "LONG", 0.01, 0.003, 0.003, True, live_price=67000.0),
            # 实时价更差（做多涨过信号）：维持固定更优价等回调。
            "live_worse_long": entry_limit_price(
                68000.0, "LONG", 0.01, 0.003, 0.003, True, live_price=69000.0),
            # 做空：实时价更高才更优，应跟随；更低则维持固定价。
            "live_better_short": entry_limit_price(
                68000.0, "SHORT", 0.01, 0.003, 0.003, True, live_price=69000.0),
            # 脏数据（偏离 > 20%）应被忽略，退回固定更优价。
            "live_dirty": entry_limit_price(
                68000.0, "LONG", 0.01, 0.003, 0.003, True, live_price=1000.0),
            # 容差模式不受实时价影响。
            "tolerance_live": entry_limit_price(
                68000.0, "LONG", 0.01, 0.003, 0.003, False, live_price=67000.0),
        },
        "cfg": ui._cfg,
    }

    # 异步链路：取数批次 -> 后台引擎 -> 快照回主线程渲染。
    # 同时验证关掉更优开关后，挂单价确实变成容差价（多单高于信号价）。
    fresh = Fill(ts=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                 action="OPEN", side="LONG", symbol="BTCUSDT",
                 price=68000.0, qty=1.0, notional=68000.0)
    ui.cb_better.setChecked(False)
    ui._on_price_mode_change()
    ui.events.put(("batch", [fresh], ui._cfg, {}))
    ui._drain_events()
    # 等的是「挂单真的进了 broker.calls」，不是「线程忙完了」——
    # `_engine_busy` 会在 worker 收尾时先变 False，而主线程还没把
    # 快照 drain 出来，只看 busy 会偶发读到空列表（这条断言以前就偶发挂）。
    # 同时引擎里有一次真实行情请求（mark_prices），网络慢时 1.2 秒不够。
    for _ in range(300):
        app.processEvents()
        ui._drain_events()
        if not ui._engine_busy and any(
                c[0] == "LIMIT" and c[1] == "BTCUSDT"
                for c in ui.broker.calls):
            break
        time.sleep(0.02)
    btc_limits = [c[4] for c in ui.broker.calls
                  if c[0] == "LIMIT" and c[1] == "BTCUSDT"]
    result["async_chain"] = {
        "busy": ui._engine_busy,
        "dropped_batches": ui._dropped_batches,
        "tolerance_limit": btc_limits[-1] if btc_limits else None,
        "price_mode": ui.executor.price_mode_text(),
        "log_rows": ui.tree_log.rowCount(),
        "tree_fills_rows": ui.tree_fills.rowCount(),
    }
    # 换带单员：清 seen 水位、重建数据源、重置基线，且不写盘污染用户配置。
    # 用占位 ID，仓库里不能出现任何真实 portfolioId。
    old_pid = ui.cfg["portfolio_id"]
    seen_before = len(ui.engine.seen)
    ui._set_follow(False, log=False)
    ui._switch_lead("9990001112223334446", old_pid)
    result["lead_switch"] = {
        "pid": ui.cfg["portfolio_id"],
        "seen_before": seen_before,
        "seen_after": len(ui.engine.seen),
        "needs_baseline": ui.engine.needs_baseline,
        "api_reset": ui.api is None,
    }
    from tests.ui_check import verify_ui
    verify_ui(ui, app)
    ui.close()
    return result


STARTUP_LNK = (Path(os.getenv("APPDATA") or str(Path.home()))
               / "Microsoft/Windows/Start Menu/Programs/Startup/CopyDesk.lnk")


def _is_our_link(link: Path) -> bool:
    if desktop.FROZEN:
        return _lnk_mentions(link, sys.executable)
    if _lnk_mentions(link, str(ROOT / "gui.py")):
        return True
    # Only migrate the known prior location while it no longer hosts a separate copy.
    old = ROOT.with_name("binance-copy-trade")
    return (ROOT.name.casefold() == "copydesk" and not old.exists()
            and _lnk_mentions(link, str(old / "gui.py")))


def _lnk_mentions(path: Path, needle: str) -> bool:
    """快捷方式里是否指向某个路径片段。

    不走 WScript.Shell：那要起 COM / PowerShell，只为判断「这个 .lnk 是不是
    本项目的」不值得。.lnk 把目标路径按 ASCII 和 UTF-16LE 各存一份，直接扫
    字节就够准。
    """
    try:
        raw = path.read_bytes()
    except OSError:
        return False
    return ((needle.isascii() and needle.encode("ascii") in raw)
            or needle.encode("utf-16-le") in raw)


def _pythonw() -> str:
    """优先用 pythonw.exe：没有控制台窗口。

    用 python.exe 的话登录时会先弹一个黑框（WindowStyle=7 只是把它最小化），
    而且那个控制台是父进程，用户顺手关掉黑框会把跟单一起带走。
    """
    exe = Path(sys.executable)
    pw = exe.with_name("pythonw.exe")
    return str(pw) if pw.exists() else str(exe)


# Paths are data, never part of the PowerShell source. Use plain UTF-8 stderr
# instead of the encoded-command CLIXML envelope, and check the saved fields.
_SAVE_LINK = """
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
try {
    $shell = New-Object -ComObject WScript.Shell
    $link = $shell.CreateShortcut($env:COPYDESK_LINK)
    $link.TargetPath = $env:COPYDESK_PYTHON
    $link.Arguments = [string]$env:COPYDESK_ARGS
    $link.WorkingDirectory = $env:COPYDESK_DIR
    $link.Description = 'CopyDesk（跟单台）'
    $link.WindowStyle = 7
    $link.Save()
    $check = $shell.CreateShortcut($env:COPYDESK_LINK)
    if ($check.TargetPath -ne $env:COPYDESK_PYTHON -or
        [string]$check.Arguments -ne [string]$env:COPYDESK_ARGS -or
        $check.WorkingDirectory -ne $env:COPYDESK_DIR) {
        throw '快捷方式回读不一致'
    }
} catch {
    [Console]::Error.WriteLine($_.Exception.Message)
    exit 1
}
"""


def sync_autostart(enabled: bool) -> str:
    """Only replace links belonging to this installation, after verification."""
    if sys.platform != "win32":
        return desktop.sync_login(enabled)
    if not os.environ.get("APPDATA"):
        return "fail 无法定位当前用户的启动目录"
    script = Path(sys.executable) if desktop.FROZEN else ROOT / "gui.py"
    try:
        if not enabled:
            for link in (STARTUP_LNK, STARTUP_LNK.with_name("币安跟单.lnk")):
                if _is_our_link(link):
                    link.unlink(missing_ok=True)
            return "已关闭"
        if not script.is_file():
            return f"fail 找不到 {script}"
        STARTUP_LNK.parent.mkdir(parents=True, exist_ok=True)
        if STARTUP_LNK.exists() and not _is_our_link(STARTUP_LNK):
            return "fail 同名快捷方式不属于当前项目，已保留原文件"
        # Windows 下 tempfile 在权限不足时可能持续重试。只尝试一次。
        from uuid import uuid4
        folder = STARTUP_LNK.parent / ("CopyDesk-" + uuid4().hex)
        folder.mkdir(mode=0o700)
        try:
            link = Path(folder) / STARTUP_LNK.name
            env = {key: value for key, value in os.environ.items()
                   if not key.upper().startswith(("BINANCE_", "OKX_"))}
            env.update(COPYDESK_LINK=str(link), COPYDESK_DIR=str(script.parent),
                       COPYDESK_ARGS="" if desktop.FROZEN else f'"{script}"',
                       COPYDESK_PYTHON=str(script) if desktop.FROZEN else _pythonw())
            r = subprocess.run(
                ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", _SAVE_LINK],
                env=env, capture_output=True, timeout=30, creationflags=_NO_WINDOW)
            if r.returncode:
                error = (r.stderr or b"").decode("utf-8-sig", "replace").strip()
                return f"fail rc={r.returncode} {' '.join(error.split())[:240]}"
            if not _lnk_mentions(link, str(script)):
                return "fail 保存后未找到正确的启动脚本路径"
            link.replace(STARTUP_LNK)
        finally:
            link.unlink(missing_ok=True)
            folder.rmdir()
        return "已开启"
    except subprocess.TimeoutExpired:
        return "fail 创建快捷方式超时"
    except (OSError, subprocess.SubprocessError) as exc:
        return f"fail {type(exc).__name__} {exc}"


def ensure_autostart() -> str:
    """启动时对账：配置说「开」，启动文件夹里就必须有一条指向本项目的
    快捷方式，且没有别的残留。

    原来只在配置值变化时才写快捷方式 —— 快捷方式被手工删掉、被安全软件
    清掉、或者指到了别的解释器，界面还照样显示「已勾选」，看起来就是
    「开机自启没用」。现在每次启动都查一遍，正常情况只是读几个文件。

    残留判定按「.lnk 里是否提到当前项目 gui.py 的完整路径」，能连历史上编码坏掉的
    `澶栧満璺熷崟.lnk` 一起清掉 —— 它同样会在登录时拉起一个实例，
    只是被单实例锁挡回去了。
    """
    if sys.platform != "win32":
        return desktop.sync_login(True, check=True)
    try:
        stale = [p for p in STARTUP_LNK.parent.glob("*.lnk")
                 if p != STARTUP_LNK and _is_our_link(p)]
    except OSError:
        stale = []
    healthy = (STARTUP_LNK.exists()
               and _lnk_mentions(STARTUP_LNK, sys.executable if desktop.FROZEN else str(ROOT / "gui.py")))
    if healthy and not stale:
        return ""
    state = sync_autostart(True)
    if state != "已开启":
        return state
    for p in stale:
        try:
            p.unlink()
        except OSError:
            pass
    note = f"，清理残留 {len(stale)} 个" if stale else ""
    return ("已重建" if state == "已开启" else state) + note



def acquire_single_instance():
    """同一时间只允许一个实例。

    开机自启 + 手动双击是很容易叠在一起的两条路：两个实例各自轮询、
    各自下单，等于仓位翻倍，而且彼此不知道对方挂过什么。
    用文件锁，进程退出自动释放，不会留死锁。
    """
    try:
        return desktop.lock(desktop.DATA / "gui.lock")
    except (BlockingIOError, PermissionError):
        return None


def _focus_existing_window(title: str = "CopyDesk（跟单台）") -> bool:
    """已有实例时把它的窗口调到前台，替代"打印一行就退出"的哑巴行为。"""
    if sys.platform != "win32":
        return False
    try:
        u = ctypes.windll.user32
        hwnd = u.FindWindowW(None, title) or u.FindWindowW(None, "CopyDesk") or u.FindWindowW(None, "币安跟单 · 等比复刻")
        if not hwnd:
            return False
        if u.IsIconic(hwnd):
            u.ShowWindow(hwnd, 9)          # SW_RESTORE
        u.SetForegroundWindow(hwnd)
        return True
    except Exception:
        return False


def ensure_local_files() -> bool:
    """仅在新建个人配置且没有旧账本时返回 True。已有文件保持原样。

    这两个文件都在 .gitignore 里，git pull 永远不会覆盖它们 —— 真正会
    「丢数据」的只有两种误操作：手动删除、或重新 clone 到一个空目录。
    本函数只在前一种情况下（文件不存在）从模板补一份空白配置，用户填
    一次即可；之后无论重启还是更新代码都不会被重置。
    只写缺失的文件，绝不以 DEFAULTS 覆盖已有内容。
    """
    # 1) .env：从 .env.example 复制，保留里面的填写说明
    example = ROOT / ".env.example"
    if not ENV_FILE.exists() and example.exists():
        try:
            ENV_FILE.write_text(example.read_text(encoding="utf-8"),
                                encoding="utf-8")
        except OSError as e:
            print(f"生成 .env 失败（不影响启动）：{e}")
    # 2) gui-config.json：用默认配置生成
    if not CONFIG_FILE.exists():
        try:
            tmp = CONFIG_FILE.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(DEFAULTS, ensure_ascii=False, indent=2),
                           encoding="utf-8")
            tmp.replace(CONFIG_FILE)
        except OSError as e:
            print(f"生成 gui-config.json 失败（不影响启动）：{e}")
        else:
            return not any(CONFIG_FILE.parent.glob("state*.db"))
    return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--no-auto-poll", action="store_true", help="本次仅打开窗口，不自动开始监控")
    ap.add_argument("--offscreen", action="store_true",
                    help="无窗口运行（自检默认开启）")
    ap.add_argument("--autostart", action="store_true",
                    help="强制自动开始监控（兼容旧快捷方式；现在由配置 "
                         "auto_poll 决定）")
    args = ap.parse_args()
    if args.selftest or args.offscreen:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    app = QApplication(sys.argv[:1])
    app.setApplicationName("CopyDesk")
    app.setWindowIcon(app_icon())
    # Fusion 让 QSS 完全接管绘制；Windows 原生风格会忽略一部分 QSS 规则
    # （尤其 QComboBox 下拉和 QTabBar），换主题时看起来像没换干净。
    app.setStyle("Fusion")

    if args.selftest:
        # 自检绝不允许碰真实配置：跑一次回归就把用户的实盘参数改掉，
        # 下次启动会静默用错口径。这里守一道，改坏了立刻红。
        cfg_before = CONFIG_FILE.read_bytes() if CONFIG_FILE.exists() else None
        out = selftest(app)
        cfg_after = CONFIG_FILE.read_bytes() if CONFIG_FILE.exists() else None
        assert cfg_before == cfg_after, "自检改写了真实的 gui-config.json"
        # 显式断言：失败必须让 run_all.py 变红，不能「不崩就算过」
        assert out["default_tab"]["current"] == 0, "启动默认 tab 应为跟单盈亏"
        assert out["default_tab"]["title"] == "跟单盈亏", "默认 tab 标题不对"
        assert out["default_tab"]["pages"] == 7, "tab 数量变化后需同步检查"
        assert out["tabs"] == ["跟单盈亏", "操作播报", "成交事件",
                               "未成交挂单", "事件日志", "风控中心", "运行配置"], \
            "tab 顺序变了：结果在前、设置在最后"
        assert out["capital"]["half"] == 50.0, "管理额度没有生效（应只按 50 算）"
        assert out["capital"]["all"] == 100.0, "额度 0 应等于全部权益"
        assert out["capital"]["over"] == 100.0, "额度超权益应按权益封顶"
        assert out["capital"]["zero_wallet"] == 0.0, "无权益时不该算出额度"
        cl = out["closed_leg"]
        assert not cl["has_leg"] or cl["clean"], \
            "带单员平仓后，仓位对账仍残留应开/名义（截图里的假待补差额）"
        assert cl["partial_kept"], \
            "部分平仓（价格变动）应按数量比例扣名义，不能误判全平"
        ld = out["leads"]
        assert ld["liq_guard_box"] != "" and ld["liq_guard_in_inputs"], \
            "左栏主控面板缺「爆仓保护」输入或未接入配置"
        assert ld["title_visible"] and ld["title_text"], \
            "标题栏没显示交易员名字"
        mn0 = out["manual"]
        assert mn0["capital_locked"] and mn0["liq_guard_ok"], \
            "资金分配卡应已删除：金额恒为全仓配置值，爆仓保护框仍在"
        assert mn0["gate_placeholder"] and mn0["gate_ok"], \
            "首次配置门禁失效：未配好应拦、配好应放行"
        assert mn0["live_cap_kept"], \
            "全仓锁定时切 live 保存不应改变 managed_capital"
        assert out["capital"]["nan"] == "0", "nan 额度必须被拦掉（否则 floor(nan) 会让引擎每轮失败）"
        assert out["capital"]["neg"] == "0", "负额度必须归零，不能变成「全额管理」"
        assert out["capital"]["text"] == "0", "非数字额度必须归零"
        assert out["capital"]["half_text"] == "50", "正常额度不该被改写"
        assert out["capital"]["entry"] == "0", \
            "全仓管理：管理额度应恒为 0（用全部权益），且不再需要输入框"
        assert out["manual"]["stale_skipped"], \
            "超龄开仓信号仍被播报（会让人以为刚操作过）"
        mn = out["manual"]
        assert mn["cancel"] and mn["close"] and mn["all"] and mn["custom"], \
            "手动干预按钮缺失"
        assert mn["pos_bottom"] <= mn["btn_top"] + 2, \
            "平仓按钮被持仓表压住（概览页可滚动，不应重叠）"
        assert out["scheme"]["swapped"], "配色方案没有真的对调 POS/NEG"
        lg = out["lang"]
        assert lg["zh"] == "跟单盈亏" and lg["en"] == "Copy P&L", \
            "语言切换没有翻译主导航，或切回中文未恢复"
        assert lg["en_btn"] == "Close All", "语言切换未覆盖按钮文案"
        assert lg["restored"] == "跟单盈亏", "切回中文后文案未还原"
        sw = out["switch"]
        assert sw["same_sim_ok"], \
            "dry-run→dry-run（带 key）清空了模拟仓，重启会重新挂单"
        assert sw["to_live_ok"], \
            "dry-run→live 未清空模拟仓账本/持仓，账户上下文没隔离"
        assert out["leverage"]["cfg"] == "50", "杠杆输入没有进配置"
        ck = out["cfg_keys"]
        assert ck["has_liq_guard"] and ck["liq_guard_val"] is not None, \
            "运行态配置缺 liq_guard_pct，爆仓止损会失效"
        assert ck["has_rebalance"], "运行态配置缺 rebalance，补差开关无效"
        pn = out["pnl"]
        assert pn["cols_pos"] == 9, \
            "盈亏页持仓表列数不对（应含爆仓价/距爆仓/爆仓亏损）"
        assert pn["no_trade_table"], \
            "概览仍有平仓/撤单明细表，应只在独立的成交事件页展示"
        lp = pn["lead_pos"]
        assert lp["tab_exists"] and lp["cols"] == 6 and lp["rows"] == 1, \
            "交易员仓位子页缺失或没画出重放出来的仓位"
        assert lp["first"][0] == "BTCUSDT" and lp["first"][1] == "多", \
            "交易员仓位表没正确显示品种/方向"
        assert pn["span_count"] == 5 and pn["span_default"] == 30, \
            "盈亏页缺少时间周期选择（7/30/90/365/全部），或默认不是「30天」"
        assert pn["net"] == "105.00", "净值必须等于余额 + 浮动盈亏"
        # 净值（钱包 + 浮盈）已经含了已实现，累计盈亏就是区间净值变化，
        # 不能再叠加 realized（那会双算）。这里 100 → 105 应为 +5.00。
        assert pn["total"] == "+5.00", "累计盈亏 = 区间净值变化（不得叠加已实现）"
        assert pn["curve_pts"] == 2 and pn["pos_rows"] == 1, \
            "盈亏页没有把快照画到控件上"
        assert out["poll_wait"]["separated"], "轮询等待被 running.wait 短路"
        assert out["poll_toggle"]["running"] == "停止监控", "开关按钮文字未切换"
        fp = out["follow_toggle"]
        assert fp["off_text"] == "检查并跟单" and fp["on_text"] == "停止跟单", \
            "跟单开关按钮文字未切换"
        assert fp["independent"], "切跟单不应影响轮询状态"
        assert fp["off_role"] == "accent" and fp["on_role"] == "danger", \
            "跟单按钮两态配色错：开始应黄(accent)、停止应红(danger)"
        assert out["entry_price_compare"]["better"] < 68000, "更优价计算错误"
        assert out["entry_price_compare"]["tolerance"] > 68000, "容差价计算错误"
        _epc = out["entry_price_compare"]
        assert _epc["live_better_long"] == 67000.0, \
            "实时价已更优（做多跌破）时挂单价未跟随实时价"
        assert _epc["live_worse_long"] == _epc["better"] or \
            abs(_epc["live_worse_long"] - 67796.0) < 0.01, \
            "实时价更差时应维持固定更优价等回调"
        assert abs(_epc["live_better_short"] - 69000.0) < 0.01, \
            "做空实时价更高（更优）时挂单价未跟随"
        assert abs(_epc["live_dirty"] - 67796.0) < 0.01, \
            "偏离过大的脏数据实时价应被忽略"
        assert abs(_epc["tolerance_live"] - 68204.0) < 0.01, \
            "容差模式不应受实时价影响"
        tol = out["async_chain"]["tolerance_limit"]
        assert tol is not None and tol > 68000, "异步链路未产出容差挂单价"
        assert out["async_chain"]["dropped_batches"] == 0, "异步链路丢了批次"
        assert out["lead_switch"]["needs_baseline"], "换人后未重建基线"
        assert out["lead_switch"]["seen_after"] == 0, "换人后 seen 未清空"
        th = out["theme"]
        assert th["changed"], "切主题后 QSS 文本未变化"
        assert th["back_to_start"] == th["start"], "二次切主题未回到原主题"
        assert th["fills_color_light"] and th["fills_color_dark"], "表格行颜色未重涂"
        assert th["fills_color_light"] != th["fills_color_dark"], \
            "表格行颜色没跟着主题变"
        assert th["announce_len_before"] == th["announce_len_after"], \
            "切主题后播报正文被重复追加"
        dr = out["fills_drag"]
        assert dr["draggable"], "成交表的列宽拖不动（被设成了 Stretch）"
        ft = out["fills_table"]
        assert ft["cols"] == 10, "成交事件表应有 10 列"
        assert ft["heads"][7:] == ["累计目标 U", "当前持仓 U", "首见延迟"],             "成交事件表列名不对"
        assert ft["first_open"] and ft["first_open"][7] not in ("", "—"),             "开仓行没算出「应开」数量"
        tb = out["titlebar"]
        assert tb["frameless"], "窗口应为无边框 + 自绘标题栏"
        assert tb["height"] == tb["expected"], "自绘标题栏高度不对"
        assert tb["qss_themed"], "标题栏没有走 QSS，切主题时不会跟着变"
        assert tb["win_roles"] == ["winbtn", "winbtn", "winclose"], \
            "窗口按钮的 role 不对，hover 配色会失效"
        lt = out["lead_title_check"]
        assert lt["unconfirmed_blank"], \
            "未连接时标题应为「未连接」，不能显示配置缓存里的昵称"
        assert "自检带单员" in lt["after"] and lt["tail_ok"], \
            "确认后标题应显示「昵称 · portfolioId 尾号」"
        lv = out["sim"]["live"]
        assert "账户权益" in lv["title"], \
            "按账户权益后标题仍写着「模拟资金」"
        assert "本程序权益" in lv["summary"] and "模拟" not in lv["summary"], \
            "按账户权益后摘要仍在说「模拟」"
        assert "账户权益" in lv["after_move_title"] \
            and "模拟" not in lv["after_move_summary"], \
            "权益波动后口径被切回「模拟」—— 应按锁定状态判断，不靠数值接近"
        assert "模拟资金" in lv["unpinned_title"], \
            "手动改资金后应切回模拟口径"
        sm = out["sim"]
        assert sm["cols"] == 7, "历史开单表应有 7 列（时间/动作/品种/方向/数量/价格/盈亏）"
        assert sm["equity"] == "1000", "模拟资金默认值应为 1000"
        assert sm["rows"] >= 1 and sm["first"], "历史开单表没有画出本地操作记录"
        assert sm["first"][1] in ("开仓", "平仓", "撤单"), \
            "历史开单的「动作」列没显示中文动作"
        assert "缩放" in sm["summary"], "摘要仍应显示缩放系数"
        od = out["order"]
        assert od["fills_desc"], "成交事件没有按「最新在最上面」排序"
        acts = od["action_log"]
        assert acts and not any(t.lstrip().startswith("{") for t in acts),             "事件日志的动作行还是原始 dict，没翻成中文"
        stamps = od["announce_stamps"]
        assert stamps and stamps[0] == max(stamps),             "操作播报没有按「最新在最上面」排序"
        ann = out["announce_text"]
        assert "不可用" not in ann, "播报里不许出现拿不到的字段（杠杆/保证金）"
        assert "带单员：" in ann and "本程序动作：" in ann, "播报字段不完整"
        assert "（模拟）" in ann, "dry-run 播报未标注模拟"
        print("Qt GUI selftest OK (all asserts passed)")
        print(f"  tabs={out['tabs']} events_rows={out['events_rows']}")
        print(f"  poll_wait={out['poll_wait']}")
        print(f"  default_tab={out['default_tab']}")
        print(f"  poll_toggle={out['poll_toggle']} lead_header={out['lead_header']}")
        print(f"  titlebar={out['titlebar']}")
        print(f"  lead_switch={out['lead_switch']}")
        print(f"  price_mode={out['price_mode']}")
        print(f"  theme={out['theme']}")
        print(f"  entry_price_compare={out['entry_price_compare']}")
        print(f"  actions={out['actions']}")
        print(f"  calls={out['calls']}")
        print(f"  fills_drag={out['fills_drag']}")
        print(f"  order={out['order']}")
        print(f"  sim={out['sim']}")
        print(f"  lead_title={out['lead_title_check']}")
        print(f"  sim_live={out['sim']['live']}")
        print(f"  fills_table={out['fills_table']['heads']} "
              f"first_open={out['fills_table']['first_open']}")
        print(f"  async_chain={out['async_chain']}")
        return

    # 真实启动前补一份本地配置（仅当文件缺失）；已存在的 key / 带单员 ID /
    # 盈亏数据一律不动。自检分支上面已 return，不会走到这里。
    try:
        desktop.DATA.mkdir(mode=0o700, parents=True, exist_ok=True)
        lock = acquire_single_instance()
    except OSError as exc:
        QMessageBox.critical(None, i18n.translate("CopyDesk"), i18n.translate(str(exc)))
        raise SystemExit(5)
    if lock is None:
        if not _focus_existing_window():
            QMessageBox.warning(None, i18n.translate("CopyDesk"), i18n.translate(f"请检查是否已启动，或数据目录是否可写。\n{desktop.DATA}"))
        print("已有一个实例在运行（gui.lock 被占用），已切到已有窗口。"
              "两个实例会各自下一遍单，仓位会翻倍。")
        raise SystemExit(4)

    first_run = ensure_local_files()
    try:
        ui = App()
    except LedgerOwnerError as exc:
        QMessageBox.critical(None, i18n.translate("CopyDesk"), i18n.translate(str(exc)))
        raise SystemExit(6)
    if sys.platform != "win32":
        app.installEventFilter(ui)
    ui.show()
    # 首次使用门禁：没绑 Key、带单员 ID 还是示例值时不自动轮询，
    # 否则一上来就是一轮轮取数失败，用户还得自己猜哪里没配。先把人
    # 带到「运行配置」页把这两件事做好，之后点「开始监控」即可。
    ready, reason = ui._setup_ready()
    if not ready:
        ui._prompt_setup(reason)
        ui._log("INFO", "币安支持榜单、昵称搜索、链接和 ID。公开查询无需 API Key。")
        if (first_run and not args.autostart and not args.offscreen
                and app.platformName() not in ("offscreen", "minimal")):
            from ui.welcome import Welcome
            welcome = Welcome(ui)
            welcome.setAttribute(Qt.WA_DeleteOnClose)
            welcome.open()
    elif ui._should_auto_monitor(args):
        # 开机那一刻网络和本地代理可能还没起来，_refresh_cfg() 会失败并
        # 直接返回，不重试就整夜不跟单。所以这里退避重试，最多 20 次。
        tries = {"n": 0}

        def _auto_start():
            tries["n"] += 1
            try:
                ui.start_polling()
            except Exception as e:                  # 配置还没读出来之类
                ui._log("WARN", f"自动开始监控失败（第 {tries['n']} 次）：{e}")
            if not ui.running.is_set() and tries["n"] < 20:
                QTimer.singleShot(15000, _auto_start)

        QTimer.singleShot(1500, _auto_start)
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
