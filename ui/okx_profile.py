"""Snapshot-only trader review with an optional public BTC benchmark."""
from collections import defaultdict
import threading

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QDialog, QHBoxLayout, QPushButton, QVBoxLayout

import i18n
from core.okx_profile import duration, previous_days, regime, summarize
from core.okx_review import csv_bytes
from ui.market import public_candles
from ui.okx_activity import fmt, local_time, save_csv, report_table, fill_report
from ui.widgets import ComboBox, card, label


class TraderProfile(QDialog):
    loaded = Signal(object)

    def __init__(self, parent, code, observed, rows, increases):
        super().__init__(parent)
        self.rows, self.increases = tuple(rows), tuple(increases)
        self.stamp = observed.strftime("%Y-%m-%d %H:%M:%S")
        self.days = None
        self.loading = self.failed = False
        self.en = i18n.get_language() == "en"
        t = self.word
        self.setWindowTitle(t("OKX 交易员画像", "OKX trader profile"))
        screen = self.screen().availableGeometry()
        self.resize(min(1100, screen.width()-48), min(690, screen.height()-70))
        body = QVBoxLayout(self)
        body.setContentsMargins(20, 16, 20, 16)
        body.setSpacing(12)
        header = QHBoxLayout()
        body.addLayout(header)
        header.addWidget(label(self.windowTitle(), "h2"))
        header.addStretch()
        source = label(f"{code}  ·  {self.stamp}", "caption")
        source.setTextFormat(Qt.PlainText)
        header.addWidget(source)
        tools = QHBoxLayout()
        body.addLayout(tools)
        self.view = ComboBox()
        self.view.setAccessibleName(t("分析维度", "Breakdown"))
        for text in (t("合约与方向", "Contract and side"), t("持仓周期", "Holding time"),
                     t("开仓前 BTC 行情", "BTC before entry"), t("观察到的加仓", "Observed increases")):
            self.view.addItem(text)
        tools.addWidget(self.view)
        self.currency = ComboBox()
        self.currency.setAccessibleName(t("盈亏币种", "P&L currency"))
        for unit in sorted({r.currency for r in rows}, key=lambda x: (x != "USDT", not x, x)):
            self.currency.addItem(unit or t("币种未知", "Unknown currency"), unit)
        tools.addWidget(self.currency)
        self.fetch = QPushButton(t("读取 BTC 日线", "Load BTC candles"))
        self.fetch.clicked.connect(self.request)
        self.loaded.connect(self.receive)
        tools.addWidget(self.fetch)
        tools.addStretch()
        self.export = QPushButton(t("导出当前表格", "Export current table"))
        self.export.clicked.connect(self.save)
        tools.addWidget(self.export)
        for b in (self.fetch, self.export):
            b.setAutoDefault(False)
        self.strip = QHBoxLayout()
        body.addLayout(self.strip)
        self.metrics = []
        for name in (t("已知盈亏 / 平仓", "Known P&L / exits"), t("最大单笔盈利占比", "Top win / gross wins"),
                     t("剔除最大盈利后", "P&L ex top win"), t("最长连亏时点", "Max loss streak"),
                     t("持仓中位数", "Median hold")):
            box, column = card(12)
            column.addWidget(label(name, "caption"))
            value = label("—", "h1")
            column.addWidget(value)
            self.strip.addWidget(box, 1)
            self.metrics.append((box, value))
        self.status = label("", "caption")
        self.status.setTextFormat(Qt.PlainText)
        self.status.setWordWrap(True)
        body.addWidget(self.status)
        self.grid = report_table(self.heads(False), [200, 80, 90, 97, 120, 142, 140, 122])
        self.add_grid = report_table(self.heads(True), [172, 154, 74, 95, 95, 120, 120, 122])
        for table in (self.grid, self.add_grid):
            body.addWidget(table, 1)
        self.note = label("", "caption")
        self.note.setWordWrap(True)
        body.addWidget(self.note)
        self.view.setCurrentIndex(0 if rows else 3)
        self.view.currentIndexChanged.connect(self.render)
        self.currency.currentIndexChanged.connect(self.render)
        self.render()

    def word(self, zh, en):
        return en if self.en else zh

    def heads(self, adds):
        t = self.word
        if adds:
            return [t("观察时间", "Observed at"), t("合约", "Contract"), t("方向", "Side"),
                    t("原张数", "Before"), t("新张数", "After"), t("原均价", "Old avg"),
                    t("新均价", "New avg"), t("逆势特征", "Adverse shift")]
        return [t("分组", "Group"), t("平仓", "Exits"), t("已知盈亏", "Known"),
                t("胜率", "Win rate"), t("盈亏", "P&L"), t("最大盈利占比", "Top win share"),
                t("剔除最大盈利", "Ex top win"), t("中位时长 (分)", "Median min")]

    def request(self):
        self.loading = True
        self.render()

        def run():
            try:
                days = previous_days(public_candles("BTCUSDT", "1d"))
            except Exception:
                days = None
            try:
                self.loaded.emit(days)
            except RuntimeError:
                pass

        threading.Thread(target=run, daemon=True).start()

    def receive(self, days):
        self.days = days or None
        self.failed = not days
        self.loading = False
        self.render()

    def group(self, r, mode):
        t = self.word
        if mode == 0:
            return f"{r.instrument or '—'} · {i18n.translate(r.side)}"
        if mode == 1:
            ms = duration(r)
            return (t("时长未知", "Unknown") if ms is None else
                    t("不足 1 小时", "< 1 h") if ms < 3600000 else
                    t("1 至不足 24 小时", "1 to < 24 h") if ms < 86400000 else
                    t("至少 24 小时", "≥ 24 h"))
        return {"up": t("上涨 ≥ 1%", "Up ≥ 1%"), "down": t("下跌 ≥ 1%", "Down ≥ 1%"),
                "flat": t("涨跌不足 1%", "Move < 1%"), "unknown": t("无匹配行情", "Unmatched")
                }[regime(r, self.days or {})]

    def render(self):
        t = self.word
        mode = self.view.currentIndex()
        adds = mode == 3
        self.currency.setVisible(not adds)
        self.fetch.setVisible(mode == 2)
        self.fetch.setEnabled(not self.loading)
        self.grid.setVisible(not adds)
        self.add_grid.setVisible(adds)
        for box, _ in self.metrics:
            box.setVisible(not adds)
        if adds:
            n = sum(x.adverse for x in self.increases)
            self.status.setText(t(f"逆势特征 {n} / 观察到的净加仓 {len(self.increases)} 次 · 全部币种",
                                  f"Adverse shifts {n} / {len(self.increases)} net increases · All currencies"))
            self.note.setText(t("仅比较本次会话内相隔不超过 60 秒的相邻公开仓位快照，最多保留 200 次。"
                                "净增仓时多头均价下降或空头均价上升记为逆势特征。刷新间可能有多次操作，无法还原逐笔成交。",
                                "Up to 200 net increases across adjacent public snapshots within 60 s in this session. "
                                "A falling long average or rising short average suggests adverse scaling. "
                                "Several fills may occur between snapshots."))
            self.records = [(local_time(x.stamp), x.instrument, i18n.translate(x.side), x.before, x.after,
                             x.old_price, x.new_price, t("是", "Yes") if x.adverse else t("否", "No"))
                            for x in reversed(self.increases)]
            self.add_grid.setEmptyHint(t("连续刷新公开仓位后，净加仓记录将显示在这里", "Refresh public positions to observe net increases"))
            fill_report(self.add_grid, self.records)
        else:
            rows = [r for r in self.rows if r.currency == self.currency.currentData()]
            summary = summarize(rows)
            minutes = summary.median_ms
            hold = "—" if minutes is None else (f"{minutes/60000:.1f} min" if minutes < 3600000
                                                 else f"{minutes/3600000:.1f} h")
            values = [f"{summary.known} / {summary.count}", self.share(summary),
                      fmt(summary.without_best), fmt(summary.streak), hold]
            for (_, field), value in zip(self.metrics, values):
                field.setText(value)
                field.setToolTip(value)
            self.status.setText(t("公开平仓 · 盈亏合计 ", "Public closes · Total P&L ") +
                                fmt(summary.total) + " " + self.currency.currentText() +
                                t("  ·  有效时长 ", "  ·  Timed exits ") +
                                str(sum(duration(r) is not None for r in rows)))
            self.note.setText(t("最多 100 笔公开平仓。最大盈利占比按全部正收益计算。连亏按连续全部亏损的平仓时点统计，"
                                "同毫秒合并，盈亏缺失中断。未知币种不合计。",
                                "Up to 100 public closes. Top win share uses gross wins. Streaks count consecutive "
                                "all-loss timestamps. Millisecond ties are grouped and missing P&L breaks a streak. "
                                "Unknown currency is excluded from P&L."))
            if mode == 2:
                self.note.setText(t("按开仓前一个 UTC 自然日的币安 BTCUSDT 合约涨跌分组，仅作行情参照。"
                                    "手动加载最近 100 根公开日线，不发送带单员或账户信息。",
                                    "Groups use the previous UTC day's Binance BTCUSDT futures move as a proxy. "
                                    "Load up to 100 public daily candles on demand. No trader or account data is sent."))
            groups = defaultdict(list)
            if mode != 2 or self.days:
                for r in rows:
                    groups[self.group(r, mode)].append(r)
            self.records = []
            for name, group in sorted(groups.items(), key=lambda pair: -len(pair[1])):
                s = summarize(group)
                self.records.append((name, s.count, s.known, f"{s.wins/s.known:.1%}" if s.known else "—",
                                     s.total, self.share(s), s.without_best,
                                     round(s.median_ms / 60000, 2) if s.median_ms is not None else None))
            hint = t("暂无公开平仓", "No public closes")
            if mode == 2 and not self.days:
                hint = (t("正在读取…", "Loading…") if self.loading else
                        t("日线不可用，请重试", "Candles unavailable. Retry.") if self.failed else
                        t("点击上方按钮加载公开行情", "Load public candles above"))
            self.grid.setEmptyHint(hint)
            fill_report(self.grid, self.records, (4, 6))
        self.export.setEnabled(bool(self.records))

    @staticmethod
    def share(summary):
        return f"{summary.dependency:.1%}" if summary.dependency is not None else "—"

    def save(self):
        adds = self.view.currentIndex() == 3
        t = self.word
        heads = self.heads(adds) + [t("维度", "View"), t("币种", "Currency"), t("查询时间", "Snapshot")]
        unit = t("全部", "All") if adds else self.currency.currentText()
        records = ((*r, self.view.currentText(), unit, self.stamp) for r in self.records)
        save_csv(self, self.export.text(), "trader-profile", csv_bytes(heads, records))
