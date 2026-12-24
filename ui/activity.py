"""Display the first local observation separately from order and exchange times."""
from datetime import datetime

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QGridLayout, QVBoxLayout, QWidget

from core.timing import describe_observation
from ui.widgets import card, label, repolish


def seconds(value):
    return "—" if value is None else f"{value:.1f} 秒"


class ActivityMixin:
    def _build_fills_tab(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 2, 0, 2)
        layout.setSpacing(10)
        panel, body = card(16)
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(6)
        self._timing_values = []
        for col, title in enumerate(("创建到首见", "更新到首见", "中位数", "P95", "本轮取数", "收到至引擎")):
            grid.addWidget(label(title, "caption"), 0, col)
            value = label("—", "h2")
            grid.addWidget(value, 1, col)
            grid.setColumnStretch(col, 1)
            self._timing_values.append(value)
        body.addLayout(grid)
        body.addSpacing(12)
        self._lag_panel = label("", "caption")
        self._lag_panel.setWordWrap(True)
        self._lag_panel.setToolTip(
            "首见是本机第一次收到该记录的时间，受本机时钟影响。中位数和 P95 按最近 100 笔创建到首见计算。"
            "取数和收到至引擎按本轮计算，不含下单与成交。")
        body.addWidget(self._lag_panel)
        layout.addWidget(panel)
        self._render_latency({})
        self.fills_summary = label("暂无成交事件 · 点击「同步一次」取数", "caption")
        layout.addWidget(self.fills_summary)
        self.tree_fills = self._table(
            ("时间", "开/平", "方向", "品种", "均价", "数量", "名义 USDT",
             "应开 USDT", "实开 USDT", "首见延迟"),
            (124, 52, 46, 96, 92, 84, 92, 88, 88, 88),
            (Qt.AlignLeft, Qt.AlignHCenter, Qt.AlignHCenter, Qt.AlignLeft,
             Qt.AlignRight, Qt.AlignRight, Qt.AlignRight,
             Qt.AlignRight, Qt.AlignRight, Qt.AlignRight), stretch_last=False)
        self.tree_fills.horizontalHeader().moveSection(9, 1)
        self.tree_fills.horizontalHeaderItem(9).setToolTip("从订单创建到本机首见，悬停查看详情。")
        layout.addWidget(self.tree_fills, 1)
        self.nb.addTab(page, "成交事件")

    def _render_latency(self, snap):
        info = (snap.get("meta") or {}).get("timing") or {}
        points = info.get("points", {})
        ordered = sorted(snap.get("fills") or [], key=lambda f: f.ts, reverse=True)
        self._timing_rows = [describe_observation(points.get(f.key)) for f in ordered]
        current = [v for v in points.values() if not v.baseline]
        latest = max(current, key=lambda v: (v.seen_at, v.order_age is not None,
                                              -(v.order_age or 0)), default=None)
        request = f"{info['request_ms']} ms" if "request_ms" in info else "—"
        dispatch = f"{info['dispatch_ms']} ms" if "dispatch_ms" in info else "—"
        values = (seconds(latest.order_age if latest else None),
                  seconds(latest.update_age if latest else None),
                  seconds(info.get("median")), seconds(info.get("p95")), request, dispatch)
        for widget, value in zip(self._timing_values, values):
            widget.setText(value)
        detail = ""
        if "marks_ms" in info and "lock_ms" in info:
            detail = (f"其中标记价查询 {info['marks_ms']} ms，等待账户操作 {info['lock_ms']} ms。"
                      "其余时间包括排队、余额核对和引擎准备。")
        self._timing_values[-1].setToolTip(detail)
        note = "等待新订单  ·  首次同步的历史记录不计入统计"
        if latest is not None:
            seen = datetime.fromtimestamp(latest.seen_at).strftime("%H:%M:%S")
            note = f"最近首见 {seen}  ·  创建到首见统计 {info['count']} 笔  ·  首批历史已排除"
        self._lag_panel.setText(note + "  ·  订单时间不等于成交时间")
        for point in info.get("new", []):
            seen = datetime.fromtimestamp(point.seen_at).strftime("%H:%M:%S.%f")[:-3]
            self._log("INFO", f"公开订单首见 {seen} · 创建后 {seconds(point.order_age)}"
                      f" · 更新后 {seconds(point.update_age)} · 取数 {request} · 收到至引擎 {dispatch}")

    def _render_fills(self):
        palette = self.theme.tokens()
        table = self.tree_fills
        table.setUpdatesEnabled(False)
        try:
            table.setRowCount(len(self._fills_rows))
            for r, (values, role) in enumerate(self._fills_rows):
                color = palette.get(role) if role else None
                latency, tip = self._timing_rows[r] if r < len(self._timing_rows) else ("—", "")
                for c, value in enumerate((*values, latency)):
                    item = self._mk_item(value, table._aligns[c], mono=c >= 4,
                                         color=color if c != 9 else None)
                    if c in (0, 9):
                        item.setToolTip(tip)
                    table.setItem(r, c, item)
        finally:
            table.setUpdatesEnabled(True)
        n = len(self._fills_rows)
        self.fills_summary.setText(f"共 {n} 条成交事件  ·  悬停首见延迟查看详情" if n
                                   else "暂无成交事件 · 点击「同步一次」取数")
        repolish(self.fills_summary)
