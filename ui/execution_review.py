"""Read-only review of a signal and its associated direct limit order."""
from collections import Counter
from datetime import datetime

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QButtonGroup, QGridLayout, QHBoxLayout, QPushButton,
                               QSizePolicy, QVBoxLayout, QWidget)

import i18n
from ui.review_export import ExportButton
from ui.sheet import Sheet
from ui.widgets import card, label, scroll_host


def number(value):
    return "—" if value is None else f"{value:.10g}"


def stamp(value):
    try:
        return datetime.fromtimestamp(value).strftime("%m-%d %H:%M:%S.%f")[:-3]
    except (TypeError, OSError, ValueError, OverflowError):
        return "—"


def duration(start, end):
    if start is None or end is None or end < start:
        return "—"
    return f"{(end-start)*1000:,.0f} ms"


def selected_key(table, rows):
    i = table.currentRow()
    return rows[i].key if 0 <= i < len(rows) else None


def restore_selection(table, rows, key):
    if key is not None:
        index = next((i for i, row in enumerate(rows) if row.key == key), -1)
        if index != table.currentRow():
            table.setCurrentCell(index, max(0, table.currentColumn()) if index >= 0 else -1)


class IssuePanel(QWidget):
    categories = ("全部", "未提交", "提交失败", "零成交", "部分成交", "缩量", "待核实")

    def __init__(self, app):
        super().__init__()
        self.app = app
        self.rows = []
        self._cache = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        strip = QHBoxLayout()
        strip.setSpacing(6)
        self.filters = QButtonGroup(self)
        for index, category in enumerate(self.categories):
            button = QPushButton()
            button.setObjectName("issueFilter")
            button.setProperty("keepNativeLanguage", True)
            button.setCheckable(True)
            button.setCursor(Qt.PointingHandCursor)
            button.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            self.filters.addButton(button, index)
            strip.addWidget(button, 1)
        self.filters.button(0).setChecked(True)
        self.filters.idClicked.connect(app._filter_events)
        layout.addLayout(strip)
        self.summary = label("", "caption")
        self.summary.setWordWrap(True)
        self.summary.setProperty("keepNativeLanguage", True)
        actions = QHBoxLayout()
        actions.addWidget(self.summary, 1)
        self.export = ExportButton()
        actions.addWidget(self.export)
        layout.addLayout(actions)
        self.table = app._table(
            ("本机处理时间", "品种", "方向", "分类", "主要原因", "待补量", "委托量", "本笔成交量"),
            (130, 108, 62, 167, 169, 90, 82, 86),
            (Qt.AlignLeft, Qt.AlignLeft, Qt.AlignCenter, Qt.AlignLeft, Qt.AlignLeft,
             Qt.AlignRight, Qt.AlignRight, Qt.AlignRight), stretch_last=False)
        self.table.cellActivated.connect(lambda r, c: app._open_review(self.rows[r]))
        layout.addWidget(self.table, 1)
        hint = label("最近 500 条直接开仓判断 · 分类可重叠 · 待核实不计为零成交 · 双击查看时间线", "help")
        hint.setWordWrap(True)
        layout.addWidget(hint)

    def refresh(self, rows, query):
        index = self.filters.checkedId()
        state = (rows, query, index, i18n.get_language())
        if self._cache == state:
            return
        t = i18n.translate
        candidates = [r for r in rows if query in r.symbol.upper() and r.issues]
        counts = Counter(flag for r in candidates for flag in r.issues)
        short = ("All", "Skipped", "Failed", "Unfilled", "Partial", "Reduced", "Verify")
        for i, category in enumerate(self.categories):
            name = short[i] if i18n.get_language() == "en" else category
            count = counts[category] if i else len(candidates)
            button = self.filters.button(i)
            button.setText(f"{count}\n{name}")
            button.setToolTip(t(category))
        category = self.categories[index]
        key = selected_key(self.table, self.rows)
        self.rows = [r for r in candidates if not index or category in r.issues]

        self.export.set_rows(self.rows, category)
        common = Counter(r.reason_for(category) for r in self.rows).most_common(2)
        self.summary.setText(t("常见原因") + "     " + "      ".join(
            f"{t(cause)}  × {n}" for cause, n in common) if common else t("当前筛选无匹配记录"))
        self.table.setEmptyHint("当前筛选无匹配记录" if rows else "尚无直接开仓记录")
        self.table.setUpdatesEnabled(False)
        try:
            self.table.setRowCount(len(self.rows))
            for i, row in enumerate(self.rows):
                cells = (stamp(row.decided)[:-4], row.symbol, t("多" if row.side == "LONG" else "空"),
                         " · ".join(t(flag) for flag in row.issues), t(row.reason_for(category)),
                         number(row.requested), number(row.quantity) if row.order_id else "—",
                         number(row.executed))
                for col, value in enumerate(cells):
                    item = self.app._mk_item(value, self.table._aligns[col], mono=col >= 5)
                    item.setToolTip(value)
                    self.table.setItem(i, col, item)
            restore_selection(self.table, self.rows, key)
            self._cache = state
        finally:
            self.table.setUpdatesEnabled(True)


class ReviewDialog(Sheet):
    def __init__(self, parent, row, review, point):
        super().__init__(parent, 604)
        t = i18n.translate
        self.setWindowTitle(t("执行时间线"))
        title = QHBoxLayout()
        title.addWidget(label(row.symbol + "   ·   " + t("多" if row.side == "LONG" else "空"), "pageTitle"))
        title.addStretch()
        title.addWidget(label(t(review.status if review else "无直接开仓记录"), "accent"))
        self.body.addLayout(title)
        area, inner = scroll_host()
        self.body.addWidget(area, 1)
        content = QVBoxLayout(inner)
        content.setContentsMargins(0, 0, 6, 0)
        content.setSpacing(12)

        def text(value, role="caption"):
            widget = label(value, role)
            widget.setWordWrap(True)
            widget.setTextInteractionFlags(Qt.TextSelectableByMouse)
            content.addWidget(widget)

        def metrics(entries, cols):
            box, layout = card(12)
            box.setObjectName("sizeExample")
            grid = QGridLayout()
            grid.setVerticalSpacing(4)
            grid.setHorizontalSpacing(8)
            for i, (key, value) in enumerate(entries):
                y, x = divmod(i, cols)
                grid.setColumnStretch(x, 1)
                grid.addWidget(label(t(key), "caption"), y * 3, x)
                field = label(value, "section")
                field.setTextInteractionFlags(Qt.TextSelectableByMouse)
                grid.addWidget(field, y * 3 + 1, x)
                if y:
                    grid.setRowMinimumHeight(y * 3 - 1, 5)
            layout.addLayout(grid)
            content.addWidget(box)

        r = review
        if r:
            row = r  # Later feed updates can change the average for the same event bucket.
        seen = r.seen_at if r else None
        if seen is None and point:
            seen = point.seen_at
        if r:
            reasons = list(dict.fromkeys([r.terminal, *r.constraints]))
            if r.error_code is not None:
                reasons.append(f"Code {r.error_code}")
            if any(reasons):
                text("  ·  ".join(t(s) for s in reasons if s), "section")
            if "待核实" in r.issues:
                text(t("回执尚未核实，请先核对交易所订单，避免重复下单。"))
            if r.attempts > 1:
                text(f"{t('判断次数')}  {r.attempts}  ·  {t('仅展示最近一次判断')}")
            metrics([("目标数量", number(r.target)), ("账本已覆盖", number(r.booked)),
                     ("待补量", number(r.requested)),
                     ("委托量" if r.order_id else "尝试提交量", number(r.quantity) if r.sent or r.order_id else "—"),
                     ("本笔成交量", number(r.executed)),
                     ("相对带单员改善", f"{(1-r.average/r.price)*(1 if r.side == 'LONG' else -1):+.3%}"
                      if r.average and r.price > 0 else "—")], 3)
        else:
            text(t("仅记录当前账户和带单员最近 500 条直接开仓判断。历史补仓与自动补差不归入单笔。核实时间为本机时间。"))
        text(t("执行时间线"), "h2")
        grid = QGridLayout()
        grid.setVerticalSpacing(7)
        grid.setColumnStretch(1, 1)
        content.addLayout(grid)

        def step(name, value, elapsed=""):
            i = grid.rowCount()
            grid.addWidget(label("●" if value != "—" else "○", "accent" if value != "—" else "help"), i, 0)
            grid.addWidget(label(t(name)), i, 1)
            grid.addWidget(label(elapsed, "caption"), i, 2, Qt.AlignRight)
            field = label(value, "section")
            field.setTextInteractionFlags(Qt.TextSelectableByMouse)
            grid.addWidget(field, i, 3, Qt.AlignRight)
        ms = getattr(row, "order_ms", None)
        if isinstance(ms, (int, float)) and 946684800000 <= ms < 4102444800000:
            step("带单员订单创建", stamp(ms / 1000))
        event_time = r.event_time if r else row.ts
        if event_time or not ms:
            step("公开事件时间", event_time or row.key.split("|")[-1])
        step("首次同步基线" if point and point.baseline else "本机首见", stamp(seen))
        if r:
            if r.started:
                step("开始判断", stamp(r.started))
            if r.sent or r.order_id:
                step("发起下单", stamp(r.sent), t("首见后") + " " + duration(seen, r.sent))
                step("下单调用返回", stamp(r.returned), t("耗时") + " " + duration(r.sent, r.returned))
                step("交易所订单更新", stamp(r.venue_updated))
                step("本机核实终态", stamp(r.settled))
            else:
                step("本机处理时间", stamp(r.decided))
        text(t("时间为本地显示。调用返回不代表接单，订单更新时间不代表成交时间。缺失数据以 — 显示。"), "help")
        prices = [("带单员均价", number(row.price))]
        if r:
            prices.extend([("委托限价", number(r.limit or None) if r.sent or r.order_id else "—"), ("本笔成交均价", number(r.average))])
        metrics(prices, len(prices))
        if r and r.requested_leverage:
            text(f"{t('设置杠杆')}  {r.requested_leverage}×     ·     {t('提交杠杆')}  "
                 + (f"{r.leverage}×" if r.leverage else "—"))
        if r and r.order_id:
            text(f"{t('订单号')}   {r.order_id}")
        content.addStretch()
        footer = QHBoxLayout()
        footer.addWidget(label(t("本次快照 · 重新打开查看更新"), "help"))
        footer.addStretch()
        close = QPushButton(t("关闭详情"))
        close.setMinimumWidth(90)
        close.clicked.connect(self.accept)
        footer.addWidget(close)
        self.body.addLayout(footer)
        self.ensurePolished()
        height = inner.sizeHint().height() + 174
        self.resize(self.width(), min(height, parent.screen().availableGeometry().height()-28, parent.height()))
