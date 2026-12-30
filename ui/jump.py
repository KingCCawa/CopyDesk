"""Search a fixed set of navigation targets. Never dispatch account actions."""
from functools import partial

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLineEdit, QListWidget, QListWidgetItem

import i18n
from theme_qss import CURRENT
from ui.navigation import icon
from ui.sheet import Sheet
from ui.widgets import label


def destinations(app):
    """Reuse the translated page titles and keep the canonical labels searchable."""
    def page(tabs, index):
        title = tabs.tabText(index)
        originals = tabs.property("_i18n_src_tab")
        source = originals[index] if originals else title
        return title, f"{source} {i18n.TEXT.get(source, '')}"

    def binance(index, tabs=None, child=0):
        if tabs is app.pnl_tabs and not tabs.isTabVisible(child):
            return
        app._binance_tab(index)
        if tabs is not None:
            tabs.setCurrentIndex(child)

    def okx(index):
        app.okx_button.setChecked(True)
        app.okx_page.pages.setCurrentIndex(index)

    def sizing(control):
        app.binance_button.setChecked(True)
        if app.studio.focused:
            app.studio.toggle_focus()
        if app.parameter_panel.isHidden():
            app.terminal.toggle.click()
        control.setFocus(Qt.ShortcutFocusReason)

    def market_pages(is_okx):
        market = "OKX" if is_okx else i18n.translate("币安")
        if is_okx:
            tabs = app.okx_page.pages
            aliases = {
                app.okx_page.current: "仓位 持仓 positions holdings",
                app.okx_page.history: "平仓 退出 closed exits",
                app.okx_page.pnl: "盈亏曲线 趋势 分享盈亏 海报 pnl trend share poster csv export",
                app.okx_page.feed: "交易员 信号 平仓分析 胜率 模拟跟单 回放 paper replay signals activity close analysis win rate",
                app.okx_page.fills: "订单 成交分组 fills group orders csv export",
                app.okx_page.holdings: "我的仓位 我的持仓 仓位对照 对账 强平价 敞口 风控中心 集中度 risk account holdings positions compare liquidation csv",
                app.okx_page.pending: "订单 挂单 部分成交 只减仓 pending open orders reduce only csv",
                tabs.widget(2): "账户 api key 接入 setup",
            }
            for index in range(tabs.count()):
                text, words = page(tabs, index)
                glyph = app.okx_page.navigation.items[index].symbol
                extra = aliases.get(tabs.widget(index), "")
                yield market, text, glyph, f"{words} {extra}", partial(okx, index)
            return
        for index in range(app.nb.count()):
            text, words = page(app.nb, index)
            glyph = app.navigation.items[index].symbol
            if index in (0, 6):
                tabs = app.pnl_tabs if index == 0 else app.settings_pages
                for child in range(tabs.count()):
                    if not tabs.isTabVisible(child):
                        continue
                    name, keys = page(tabs, child)
                    extra = {(6, 0): "API key 选择带单员 trader", (6, 3): "语言 language 后台任务 background tasks",
                             (0, app.workspace.account): "跟单状态 同步 运行检查 copy status diagnostics",
                             (0, app.workspace.paper): "零滑点 模拟跟单 交易员对比 体检 海报 paper copy trading zero slippage insights poster",
                             (0, 2): "账户对账 reconciliation"}.get((index, child), "")
                    yield market, f"{text}  /  {name}", glyph, f"{words} {keys} {extra}", partial(binance, index, tabs, child)
            elif index == 2:
                yield market, text, glyph, words, partial(binance, index, app.review_tabs, 0)
                yield market, i18n.translate("跟单质量"), glyph, "跟单质量 copy quality 复盘 review", partial(binance, index, app.review_tabs, 1)
                yield market, i18n.translate("漏单分析"), glyph, "漏单分析 缩量 时间线 missed entries timeline", partial(binance, index, app.review_tabs, 2)
            else:
                yield market, text, glyph, words, partial(binance, index)
        for name, control in (("跟单倍数", app.multiplier_box), ("下单杠杆", app.edit_leverage)):
            yield market, i18n.translate(name), "settings", name + " " + i18n.TEXT[name], partial(sizing, control)

    on_okx = app.okx_button.isChecked()
    yield from market_pages(on_okx)
    yield from market_pages(not on_okx)
    if not app.pnl_tabs.isTabVisible(app.workspace.paper):
        yield ("CopyDesk", i18n.translate("后台模拟跟单"), "equity",
               "模拟跟单 后台模拟 交易员对比 体检 海报 background paper copy insights poster",
               app.workspace.background.show_session)
    yield ("CopyDesk", i18n.translate("消息通知"), "pulse",
           "消息通知 机器人 推送 微信 企业微信 钉钉 邮箱 邮件 qq wechat wecom dingtalk pushplus "
           "smtp mail email alerts webhook bot notifications",
           app._open_notifications)
    yield "CopyDesk", i18n.translate("离线使用指南"), "orders", "help F1 帮助 指南 offline guide", app._show_guide
    yield ("CopyDesk", app.studio.button.toolTip(), "waves",
           "星海 星夜 主题 专注 看盘 分享卡 star sea starlight studio focus theme star F11", app.studio.open)


class Jump(Sheet):
    def __init__(self, parent):
        super().__init__(parent, 538)
        self.setWindowTitle(i18n.translate("快速导航"))
        self.routes = list(destinations(parent))
        self.search = QLineEdit()
        self.search.setClearButtonEnabled(True)
        self.search.setAccessibleName(self.windowTitle())
        self.search.setPlaceholderText(i18n.translate("查找页面或设置"))
        self.search.addAction(icon("search", CURRENT["MUTED"]), QLineEdit.LeadingPosition)
        self.body.addWidget(self.search)
        self.results = QListWidget()
        self.results.setObjectName("jumpResults")
        self.results.setFixedHeight(287)
        self.results.setFocusPolicy(Qt.NoFocus)
        self.results.setCursor(Qt.PointingHandCursor)
        self.results.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.body.addWidget(self.results)
        self.help = label("", "caption")
        self.body.addWidget(self.help)
        self.search.textChanged.connect(self.filter)
        self.search.returnPressed.connect(self.choose)
        self.results.itemClicked.connect(self.choose)
        self.search.setFocus()
        self.filter("")

    def filter(self, text):
        self.results.clear()
        terms = text.casefold().split()
        for index, (market, name, glyph, keywords, _) in enumerate(self.routes):
            aliases = "binance 币安" if market in ("Binance", "币安") else market
            haystack = f"{aliases} {name} {keywords}".casefold()
            if all(term in haystack for term in terms):
                item = QListWidgetItem(icon(glyph, CURRENT["INK"]), f"  {market}    ·    {name}")
                item.setData(Qt.UserRole, index)
                self.results.addItem(item)
        if self.results.count():
            self.results.setCurrentRow(0)
            self.help.setText(i18n.translate("↑ ↓ 选择     Enter 打开     Esc 取消"))
        else:
            self.help.setText(i18n.translate("没有匹配的页面，试试其他关键词。"))

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Down, Qt.Key_Up) and self.results.count():
            delta = 1 if event.key() == Qt.Key_Down else -1
            self.results.setCurrentRow((self.results.currentRow() + delta) % self.results.count())
        else:
            super().keyPressEvent(event)

    def choose(self):
        item = self.results.currentItem()
        if item is not None:
            open_page = self.routes[item.data(Qt.UserRole)][-1]
            self.accept()
            open_page()
