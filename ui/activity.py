"""Display the first local observation separately from order and exchange times."""
from datetime import datetime
import time
import i18n
from core.review import PriceStudy, OFFSETS

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QGridLayout, QVBoxLayout, QWidget, QHBoxLayout, QLineEdit,
                               QPushButton, QStackedWidget, QDialog)
from ui.segments import Segments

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
        controls = QHBoxLayout()
        self.review_tabs = Segments([("成交事件", 0), ("跟单质量", 1)])
        controls.addWidget(self.review_tabs)
        controls.addStretch()
        self.trade_search = QLineEdit()
        self.trade_search.setMaximumWidth(180)
        self.trade_search.setClearButtonEnabled(True)
        self.trade_search.setPlaceholderText("筛选合约")
        self.trade_search.textChanged.connect(self._filter_events)
        controls.addWidget(self.trade_search)
        self.chart_btn = QPushButton("行情与信号")
        self.chart_btn.clicked.connect(self._open_market_chart)
        controls.addWidget(self.chart_btn)
        layout.addLayout(controls)
        self.fills_summary = label("暂无成交事件 · 点击「同步一次」取数", "caption")
        layout.addWidget(self.fills_summary)
        self.tree_fills = self._table(
            ("时间", "开/平", "方向", "品种", "均价", "数量", "名义 USDT",
             "累计目标 U", "当前持仓 U", "首见延迟"),
            (124, 66, 64, 108, 92, 86, 98, 94, 100, 90),
            (Qt.AlignLeft, Qt.AlignHCenter, Qt.AlignHCenter, Qt.AlignLeft,
             Qt.AlignRight, Qt.AlignRight, Qt.AlignRight,
             Qt.AlignRight, Qt.AlignRight, Qt.AlignRight), stretch_last=False)
        self.tree_fills.horizontalHeader().moveSection(9, 1)
        self.tree_fills.horizontalHeaderItem(9).setToolTip("从订单创建到本机首见，悬停查看详情。")
        self.tree_fills.horizontalHeaderItem(7).setToolTip("按当前资金与参数重算的累计开仓目标，单位 USDT。")
        self.tree_fills.horizontalHeaderItem(8).setToolTip("当前同方向持仓按开仓均价折算，含手动仓。单笔结果见跟单质量。")
        self.tree_fills.cellDoubleClicked.connect(lambda r, c: self._show_review(r, False))
        self.review_stack = QStackedWidget()
        self.review_stack.addWidget(self.tree_fills)
        self.tree_quality = self._table(
            ("本机处理时间", "品种", "方向", "执行结果", "委托量", "本笔成交量", "委托限价"),
            (118, 112, 68, 186, 96, 108, 106),
            (Qt.AlignLeft, Qt.AlignLeft, Qt.AlignCenter, Qt.AlignLeft,
             Qt.AlignRight, Qt.AlignRight, Qt.AlignRight), stretch_last=False)
        self.tree_quality.setEmptyHint("尚无直接开仓记录")
        self.tree_quality.cellDoubleClicked.connect(lambda r, c: self._show_review(r, True))
        self.review_stack.addWidget(self.tree_quality)
        layout.addWidget(self.review_stack, 1)
        self.study_hint = label("", "help")
        self.study_hint.setWordWrap(True)
        self.study_hint.setToolTip("首次收到后至信号过期，统计标记价达到各改善幅度的样本。排除基线和缺价样本，不代表成交或收益。")
        layout.addWidget(self.study_hint)
        self.review_tabs.currentIndexChanged.connect(self._filter_events)
        self._update_reviews({})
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
        i18n.apply_widget(table)
        self._filter_events()
        repolish(self.fills_summary)

    def _update_reviews(self, snap):
        self._event_fills = sorted(snap.get("fills") or [], key=lambda f: f.ts, reverse=True)
        self._points = ((snap.get("meta") or {}).get("timing") or {}).get("points", {})
        scope = (snap.get("pid"), snap.get("broker_epoch"), snap.get("generation"))
        if scope != getattr(self, "_study_scope", None):
            if getattr(self, "_chart_dialog", None) is not None:
                self._chart_dialog.close()
            self._study_scope = scope
            self._study = PriceStudy()
            self.trade_search.clear()
        if getattr(self, "_chart_dialog", None) is not None:
            self._chart_dialog.update_signals(self._event_fills)
        if self._points:
            self._study.observe(self._event_fills, self._points, snap.get("marks", {}),
                                self.rule.signal_max_age_s, time.time())
        reviews = snap.get("reviews", {})
        if reviews != getattr(self, "_reviews", None):
            self._reviews = reviews
            self._quality_rows = list(reversed(reviews.values()))
            table = self.tree_quality
            table.setRowCount(len(reviews))
            for r, row in enumerate(self._quality_rows):
                cells = (datetime.fromtimestamp(row.decided).strftime("%m-%d %H:%M:%S"),
                         row.symbol, "多" if row.side == "LONG" else "空", row.status,
                         f"{row.quantity:g}" if row.order_id else "—",
                         f"{row.executed:g}" if row.executed is not None else "—",
                         f"{row.limit:g}" if row.order_id else "—")
                for c, text in enumerate(cells):
                    table.setItem(r, c, self._mk_item(text, table._aligns[c], mono=c >= 4))
            i18n.apply_widget(table)
        self._filter_events()

    def _filter_events(self, *_):
        query = self.trade_search.text().strip().upper()
        index = self.review_tabs.currentIndex()
        self.review_stack.setCurrentIndex(index)
        table = self.review_stack.currentWidget()
        visible = []
        for r in range(table.rowCount()):
            cell = table.item(r, 1 if index else 3)
            match = cell is not None and query in cell.text().upper()
            table.setRowHidden(r, not match)
            if match:
                visible.append(r)
        self.chart_btn.setEnabled(bool(visible))
        self.study_hint.setVisible(bool(index))
        if index:
            rows = [self._quality_rows[r] for r in visible]
            done = [r for r in rows if r.executed is not None]
            count = sum(r.executed > 0 for r in done)
            self.fills_summary.setText(
                f"直接开仓 {len(rows)} · 已核实 {len(done)} · 有成交 {count} · 双击查看详情")
            n, hits = self._study.counts(time.time(), query)
            stats = "    ".join(f"{v:g}% → {h}/{n}" for v, h in zip(OFFSETS, hits))
            self.study_hint.setText(("影子对比 · 标记价触及次数" + "    " + stats)
                                    if n else "影子对比 · 等待有效期结束且有标记价的样本")
        else:
            self.fills_summary.setText(f"共 {len(visible)} 条成交事件  ·  双击查看详情"
                                       if table.rowCount() else "暂无成交事件 · 点击「同步一次」取数")
        for widget in (self.study_hint, self.fills_summary):
            i18n.apply_widget(widget)

    def _show_review(self, index, quality):
        t = i18n.translate
        row = self._quality_rows[index] if quality else self._event_fills[index]
        review = self._reviews.get(row.key)
        point = self._points.get(row.key)
        dialog = QDialog(self)
        dialog.setWindowTitle(t("信号详情"))
        dialog.setMinimumWidth(435)
        body = QVBoxLayout(dialog)
        body.addWidget(label(row.symbol + "  ·  " + row.side, "pageTitle"))
        def add(name, value):
            line = QHBoxLayout()
            line.addWidget(label(t(name), "caption"))
            line.addStretch()
            line.addWidget(label(str(value), "section"))
            body.addLayout(line)
        def stamp(ts):
            return datetime.fromtimestamp(ts).strftime("%m-%d %H:%M:%S.%f")[:-3]
        add("公开事件时间", row.key.split("|")[-1])
        add("带单员均价", f"{row.price:g}")
        add("本机首见", stamp(point.seen_at) if point else "—")
        if review:
            add("本机处理时间", stamp(review.decided))
            add("执行结果", t(review.status))
            if review.order_id:
                add("订单号", review.order_id)
                add("委托限价", f"{review.limit:g}")
                add("委托量", f"{review.quantity:g}")
                if review.leverage:
                    add("实际下单杠杆", f"{review.leverage}×")
                add("本笔成交量", f"{review.executed:g}" if review.executed is not None else "—")
                add("本笔成交均价", f"{review.average:.10g}" if review.average else "—")
                if review.average and review.price > 0:
                    edge = (1 - review.average/review.price) * (1 if review.side == "LONG" else -1)
                    add("相对带单员改善", f"{edge:+.3%}")
                add("本机核实时间", stamp(review.settled) if review.settled else "—")
        else:
            add("执行结果", t("无直接开仓记录"))
        note = label(t("仅记录当前账户和带单员最近 500 条直接开仓判断。历史补仓与自动补差不归入单笔。核实时间为本机时间。"), "help")
        note.setWordWrap(True)
        body.addWidget(note)
        close = QPushButton(t("关闭"))
        close.clicked.connect(dialog.accept)
        body.addWidget(close)
        dialog.exec()

    def _open_market_chart(self, *_):
        table = self.review_stack.currentWidget()
        row = table.currentRow()
        if row < 0 or table.isRowHidden(row):
            row = next((i for i in range(table.rowCount()) if not table.isRowHidden(i)), -1)
        if row >= 0:
            self._view_symbol(table.item(row, 1 if table is self.tree_quality else 3).text())

    def _view_symbol(self, symbol):
        from ui.market import MarketDialog
        if getattr(self, "_chart_dialog", None) is not None:
            self._chart_dialog.close()
        dialog = self._chart_dialog = MarketDialog(self, symbol, self._event_fills)
        dialog.finished.connect(self._chart_closed)
        dialog.show()

    def _chart_closed(self):
        self._chart_dialog = None
