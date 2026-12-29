"""Small, bounded, outbound-only notification workers, isolated from order execution."""
from collections import deque
from dataclasses import dataclass, replace
import queue
import re
import smtplib
from threading import Thread
import time

from network.notifications import CHANNELS, Settings, Rejected, deliver


# Only these local labels and sanitized contract codes may leave the app.
LABELS = {
    "lead": ("带单员操作 · 非账户成交", "Lead activity · not an account fill"),
    "orders": ("账户操作", "Account activity"),
    "risk": ("风控提醒", "Risk alert"),
    "status": ("跟单状态", "Copy status"),
    "test": ("测试消息 · 未执行交易", "Test message · no trade executed"),
    "watch": ("公开监控", "Public"), "live": ("实盘", "Live"),
    "demo": ("模拟环境", "Demo"), "testnet": ("测试网", "Testnet"),
    "OPEN": ("开仓", "Open"), "CLOSE": ("平仓", "Close"),
    "LONG": ("多", "Long"), "SHORT": ("空", "Short"),
    "BUY": ("买入成交", "Buy fill"), "SELL": ("卖出成交", "Sell fill"),
    "FILL": ("账户成交", "Account fill"),
    "ENTRY": ("入场委托", "Entry order"), "ENTRY_CANCELLED": ("入场撤单", "Entry cancellation"),
    "ENTRY_CHASE": ("入场追单", "Entry repriced"), "ENTRY_TIMEOUT": ("入场超时", "Entry timeout"),
    "ENTRY_FILLED": ("入场委托全部成交", "Entry fully filled"),
    "ENTRY_PARTIAL": ("入场委托结束 · 部分成交", "Entry ended · partial fill"),
    "ENTRY_UNFILLED": ("入场委托结束 · 未成交", "Entry ended · no fill"),
    "ENTRY_UNVERIFIED": ("入场成交量待核实", "Entry fill unverified"),
    "CLOSE_FOLLOW": ("跟随平仓操作", "Copy exit action"), "MANUAL_CLOSE": ("手动平仓操作", "Manual exit action"),
    "LIQ_GUARD": ("触发风险保护", "Risk protection triggered"),
    "RISK_STOP": ("风控停止跟单，请核对持仓", "Risk stop · check positions"),
    "START": ("已启动跟单", "Copying started"), "STOP": ("已停止跟单", "Copying stopped"),
    "AMEND": ("跟单设置已修改", "Copy settings changed"),
}

ACTIONS = frozenset(("ENTRY", "ENTRY_CANCELLED", "ENTRY_CHASE", "ENTRY_TIMEOUT",
                     "ENTRY_FILLED", "ENTRY_PARTIAL", "ENTRY_UNFILLED", "ENTRY_UNVERIFIED",
                     "CLOSE_FOLLOW", "MANUAL_CLOSE", "LIQ_GUARD"))


def message(platform, mode, topic, entries, english=False):
    if platform not in ("OKX", "Binance") or mode not in ("watch", "live", "testnet", "demo"):
        return ""
    def t(key):
        return LABELS[key][int(english)]
    lines = []
    for action, symbol, side in entries:
        if not isinstance(action, str) or action not in LABELS:
            continue
        symbol = symbol if isinstance(symbol, str) and re.fullmatch(r"[A-Z0-9_-]{2,32}", symbol) else ""
        direction = t(side) if side in ("LONG", "SHORT") else ""
        lines.append(" · ".join(filter(None, (symbol, t(action), direction))))
    if not lines:
        return ""
    if len(lines) > 10:
        lines = lines[:10] + [f"+{len(lines)-10} …"]
    return "\n".join([f"CopyDesk · {platform} · {t(mode)} · {t(topic)}",
                      time.strftime("%Y-%m-%d %H:%M:%S %z"), *lines])


@dataclass(frozen=True)
class Receipt:
    channel: str
    result: str
    generation: int
    test_id: int = 0
    platform: str = ""
    topic: str = "test"


class Notifications:
    """The UI owns configuration and queues. Each worker handles a single channel."""
    def __init__(self, publish, settings=Settings(), send=deliver, clock=time.monotonic):
        self.settings = settings
        self.publish = publish
        self.send = send
        self.clock = clock
        self.generation = 0
        self.closed = False
        self.queues = {}
        self.last = {}
        self.history = deque(maxlen=50)

    def remember(self, receipt):
        """Called on the UI thread. Retain only delivery metadata for this session."""
        if self.closed or receipt.generation != self.generation:
            return False
        self.history.appendleft((time.strftime("%m-%d %H:%M:%S"), receipt.channel,
                                 receipt.platform, receipt.topic, receipt.result))
        return True

    def configure(self, settings):
        self.generation += 1
        self.settings = settings
        self.last.clear()
        self._discard()

    def close(self):
        self.closed = True
        self.generation += 1
        self._discard()
        for inbox in self.queues.values():
            inbox.put_nowait(None)

    def _discard(self):
        for inbox in self.queues.values():
            while True:
                try:
                    inbox.get_nowait()
                except queue.Empty:
                    break

    def notify(self, platform, mode, topic, entries, english=False):
        cfg = self.settings
        if self.closed or not cfg.enabled:
            return
        targets = [ch for ch in cfg.enabled if topic in cfg.topics_for(ch)]
        if not targets:
            return
        text = message(platform, mode, topic, entries, english)
        if text:
            for channel in targets:
                self._queue(channel, cfg, text, 0, platform, topic)

    def test(self, channel, draft, request_id, english=False):
        self._queue(channel, draft, "CopyDesk · " + LABELS["test"][int(english)], request_id)

    def _queue(self, channel, cfg, text, test_id, platform="", topic="test"):
        if self.closed or channel not in CHANNELS:
            return
        receipt = Receipt(channel, "accepted", self.generation, test_id, platform, topic)
        try:
            if channel not in self.queues:
                inbox = queue.Queue(maxsize=32)
                Thread(target=self._worker, name="notify-"+channel,
                       args=(channel, inbox), daemon=True).start()
                self.queues[channel] = inbox
            self.queues[channel].put_nowait((receipt, self.clock(), cfg, text))
        except (queue.Full, RuntimeError):
            self.publish(replace(receipt, result="busy"))

    def _worker(self, channel, inbox):
        while True:
            job = inbox.get()
            if job is None or self.closed:
                return
            receipt, created, cfg, text = job
            if receipt.generation != self.generation:
                del job, cfg, text
                continue
            result = "accepted"
            if self.clock() - created > 120:
                result = "expired"
            else:
                try:
                    self.send(cfg, channel, text)
                except smtplib.SMTPAuthenticationError:
                    result = "auth"
                except Rejected:
                    result = "rejected"
                except Exception:
                    # Transport exceptions can contain webhook tokens or credentials.
                    result = "failed"
            if receipt.generation == self.generation and not self.closed:
                self.publish(replace(receipt, result=result))
            del job, cfg, text
