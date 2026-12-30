from __future__ import annotations

from PySide6.QtCore import Qt
from ui.widgets import CheckBox
from ui.segments import PricePolicy
from PySide6.QtWidgets import QTabWidget
from PySide6.QtWidgets import QHBoxLayout
from PySide6.QtWidgets import QLineEdit
from PySide6.QtWidgets import QPushButton
from PySide6.QtWidgets import QVBoxLayout
from PySide6.QtWidgets import QWidget
from feed import EXAMPLE_PORTFOLIO_ID
import i18n
from core.sizing import exposure_preview
from ui.network_panel import NetworkPanel
from ui.widgets import ComboBox
from ui.adjust import MultiplierButton, SizeButton
from ui.widgets import MODES
from ui.widgets import MODE_SHORT
from ui.widgets import MODE_TEXT
from ui.widgets import NUM_FONT
from ui.widgets import as_bool
from ui.widgets import card, hline, repolish
from ui.widgets import label
from ui.widgets import scroll_host
import os


class SettingsMixin:
    def _build_left(self, host: QWidget):
        shell = QVBoxLayout(host)
        shell.setContentsMargins(0, 0, 0, 0)
        shell.setSpacing(0)
        area, fields = scroll_host()
        shell.addWidget(area, 1)
        bl = QVBoxLayout(fields)
        bl.setContentsMargins(19, 22, 19, 14)
        bl.setSpacing(0)
        bl.setSizeConstraint(QVBoxLayout.SizeConstraint.SetMinimumSize)
        title = QHBoxLayout()
        title.addWidget(label("币安跟单参数", "h2"))
        title.addStretch()
        save = QPushButton("保存配置")
        save.setObjectName("textAction")
        save.clicked.connect(self._save_config)
        title.addWidget(save)
        bl.addLayout(title)
        bl.addSpacing(18)

        self._checks, self._inputs, self._combos = {}, {}, {}
        bl.addWidget(label("执行模式", "caption"))
        bl.addSpacing(7)
        self.mode_box = ComboBox()
        self.mode_box.addItem(MODE_SHORT[self.cfg["mode"]], self.cfg["mode"])
        self.mode_box.currentIndexChanged.connect(lambda _: self._on_mode_change())
        self._combos["mode"] = self.mode_box
        bl.addWidget(self.mode_box)
        self._mode_help = label("", "help")
        self._mode_help.setWordWrap(True)
        bl.addSpacing(7)
        bl.addWidget(self._mode_help)
        self.paper_btn = QPushButton("打开模拟跟单")
        self.paper_btn.setObjectName("textAction")
        self.paper_btn.setCursor(Qt.PointingHandCursor)
        self.paper_btn.clicked.connect(self._open_paper_copy)
        bl.addWidget(self.paper_btn, 0, Qt.AlignLeft)
        self.archive_btn = QPushButton("归档旧模拟挂单")
        self.archive_btn.hide()
        self.archive_btn.clicked.connect(self._confirm_old_archive)
        bl.addWidget(self.archive_btn)
        bl.addSpacing(18)
        bl.addWidget(hline())
        bl.addSpacing(18)
        bl.addWidget(label("入场方式", "caption"))
        bl.addSpacing(7)
        self.cb_better = PricePolicy()
        self.cb_better.setChecked(bool(self.cfg["better_price_enabled"]))
        self.cb_better.toggled.connect(self._on_price_mode_change)
        self._checks["better_price_enabled"] = self.cb_better
        bl.addWidget(self.cb_better)
        bl.addSpacing(14)

        def numeric(key, unit):
            field = QLineEdit(str(self.cfg[key]))
            field.setObjectName("numeric")
            field.setAlignment(Qt.AlignLeft)
            field.setClearButtonEnabled(False)
            field.setTextMargins(0, 0, 28, 0)
            suffix = label(unit, "caption")
            suffix.setAttribute(Qt.WA_TransparentForMouseEvents)
            group = QHBoxLayout(field)
            group.setContentsMargins(0, 0, 12, 0)
            group.addStretch()
            group.addWidget(suffix)
            self._inputs[key] = field
            bl.addWidget(field)
            return field

        self._pct_cap = label("", "caption")
        bl.addWidget(self._pct_cap)
        bl.addSpacing(7)
        self.edit_improve = numeric("improve_pct", "%")
        self.edit_slip = numeric("slippage_tol_pct", "%")
        self._pct_help = label("", "help")
        self._pct_help.setWordWrap(True)
        bl.addSpacing(7)
        bl.addWidget(self._pct_help)
        bl.addSpacing(18)
        sizes = QHBoxLayout()
        sizes.setSpacing(10)
        self.multiplier_box = MultiplierButton(self.cfg["copy_multiplier"])
        self.edit_leverage = SizeButton(self.cfg["leverage"], "leverage")
        self._combos["copy_multiplier"] = self.multiplier_box
        self._inputs["leverage"] = self.edit_leverage
        for title, control in (("跟单倍数", self.multiplier_box), ("下单杠杆", self.edit_leverage)):
            column = QVBoxLayout()
            column.setSpacing(7)
            caption = label(title, "caption")
            caption.setBuddy(control)
            column.addWidget(caption)
            column.addWidget(control)
            sizes.addLayout(column, 1)
            control.clicked.connect(lambda _, c=control: c.edit(
                self.multiplier_box.currentData(), int(self.edit_leverage.text())))
            control.textChanged.connect(self._update_multiplier_hint)
        bl.addLayout(sizes)
        bl.addSpacing(7)
        explanation = label("1× 按双方资金比例跟单。\n跟单倍数调仓位，下单杠杆调保证金。", "help")
        explanation.setWordWrap(True)
        bl.addWidget(explanation)
        self.multiplier_hint = label("", "help")
        self.multiplier_hint.setWordWrap(True)
        bl.addSpacing(7)
        bl.addWidget(self.multiplier_hint)
        bl.addSpacing(18)
        bl.addWidget(label("止损线", "caption"))
        bl.addSpacing(7)
        self.edit_liq_guard = numeric("liq_guard_pct", "%")
        self.liq_guard_note = label("累计亏损达到管理额度的这一比例时触发保护。填 0 关闭。", "help")
        self.liq_guard_note.setWordWrap(True)
        bl.addSpacing(7)
        bl.addWidget(self.liq_guard_note)
        bl.addStretch()

        footer = QWidget()
        self.parameter_actions = controls = QVBoxLayout(footer)
        controls.setSpacing(9)
        controls.setContentsMargins(18, 0, 18, 18)
        controls.addWidget(hline())
        self.sync_age = label("尚未同步", "caption")

        quick = QHBoxLayout()
        quick.addWidget(self.sync_age)
        quick.addStretch()
        self.refresh_btn = refresh = QPushButton("同步一次")
        refresh.setToolTip("同步公开流水与账户数据，不会开启跟单（F5）")
        refresh.setObjectName("textAction")
        refresh.clicked.connect(self.force_refresh)
        quick.addWidget(refresh)
        controls.addLayout(quick)
        self.poll_btn = QPushButton("开始监控")
        self.poll_btn.setObjectName("poll")
        self.poll_btn.setProperty("role", "accent")
        self.poll_btn.setFixedHeight(39)
        self.poll_btn.clicked.connect(self.toggle_polling)
        controls.addWidget(self.poll_btn)
        self.follow_btn = QPushButton("检查并跟单")
        self.follow_btn.setObjectName("follow")
        self.follow_btn.setFixedHeight(40)
        self.follow_btn.clicked.connect(self.toggle_follow)
        self.follow_btn.setToolTip("启动前先核对参数。停止跟单不会撤销已有挂单。")
        self._set_follow(False, log=False)
        controls.addWidget(self.follow_btn)
        shell.addWidget(footer)

    def _update_multiplier_hint(self, *_):
        t = i18n.translate
        self.multiplier_box.setAccessibleName(t("跟单倍数"))
        self.edit_leverage.setAccessibleName(t("下单杠杆"))
        hint = t("实际仓位受保证金和交易对限额约束。")
        preview = None
        lev = 0
        try:
            lev = int(self.edit_leverage.text().strip())
            if self._comparison and self._account_matches() and 1 <= lev <= 125:
                preview = exposure_preview(self._comparison, self.rule.my_equity,
                                           self.multiplier_box.currentData(), lev)
        except (AttributeError, KeyError, TypeError, OverflowError, ValueError):
            pass
        warn = False
        if preview:
            gross, margin = preview
            hint = f"{t('目标总敞口')} {gross:.2f}×\n{t('预计保证金')} {margin:,.2f} USDT"
            hint += f"\n{t('各仓反向 1% 估亏')} {gross * self.rule.my_equity / 100:,.2f} USDT"
            warn = gross > lev
            if warn:
                capacity = self.multiplier_box.currentData() * lev / gross
                hint += f"\n{t('按资金基数最多约')} {capacity:.2f}×"
                hint += "\n" + t("保证金不足时缩量或跳过。")
        if self.multiplier_box.currentData() > 1:
            hint += "\n" + t("仓位放大，盈亏也会放大。")
        elif self.multiplier_box.currentData() < 1:
            hint += "\n" + t("缩小目标仓位。低于最小下单量时跳过。")
        if lev >= 50:
            warn = True
            hint += "\n" + t("高杠杆下，逐仓初始保证金缓冲更小。")
        self.multiplier_hint.setText(hint)
        self.multiplier_hint.setProperty("state", "danger" if warn else "")
        repolish(self.multiplier_hint)

    def _confirm_old_archive(self):
        from PySide6.QtWidgets import QMessageBox
        import sqlite3
        t = i18n.translate
        if self.running.is_set() or self.following or self.mode_box.currentData() != "watch":
            return
        if QMessageBox.question(self, t("归档旧模拟挂单"), t(
                "将旧版模拟持仓和挂单归档到本地账本，并从当前列表移除。保留历史盈亏，不会向交易所发送请求。继续吗？"),
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        success = False
        if self.monitor.lock.acquire(blocking=False):
            try:
                if not self.running.is_set() and not self.following and self.mode_box.currentData() == "watch":
                    success = self._archive_old_simulation()
            except (ValueError, TypeError, KeyError, OSError, sqlite3.Error):
                success = False
            finally:
                self.monitor.lock.release()
        if not success:
            self._explain("旧挂单暂时无法安全归档。请检查账本状态后重试。")
            return
        self.archive_btn.hide()
        self._sync_pending_rows()
        self.terminal.refresh(self)
        self.statusBar().showMessage(t("旧模拟挂单已归档，历史盈亏已保留。"), 6000)

    def _open_paper_copy(self):
        self.workspace.open_paper()

    def _mode_choices(self):
        return [(key, MODE_SHORT[key]) for key in (MODES if self._has_credentials() else ("watch",))]

    def _on_mode_change(self):
        choices = self._mode_choices()
        self.mode_box.blockSignals(True)
        current = self.mode_box.currentData()
        self.mode_box.clear()
        for key, title in choices:
            self.mode_box.addItem(title, key)
        self.mode_box.setCurrentIndex(max(0, self.mode_box.findData(current)))
        self.mode_box.blockSignals(False)
        mode = self.mode_box.currentData()
        i18n.set_text(self._mode_help, MODE_TEXT.get(mode, ""))
        if self.runtime.config and self.runtime.config.get("mode") != mode and not self.running.is_set():
            self.runtime.configure({})
            self._snapshot_time = 0
            self._sync_failed = False
            self._comparison = self._public_replay = None
            self._last_positions = []
            self._last_fills = []
            self._fills_rows = []
            self._render_latency({})
            self._render_fills()
            self._render_pnl({"mode": mode})
            self._render_lead_pos()
            self._sync_pending_rows()
        self.workspace.sync()
        if hasattr(self, "terminal") and hasattr(self, "engine"):
            self.archive_btn.setVisible(mode == "watch" and self._has_old_simulation())
            self.terminal.refresh(self)
            self._set_poll_button(self.running.is_set())
        if hasattr(self, "status") and not self.running.is_set():
            i18n.set_text(self.status, "未运行 · 公开监控" if mode == "watch" else
                          f"未运行 · {mode} {MODE_SHORT.get(mode, '')}".strip())
        if hasattr(self, "_sim_rows"):
            self._refresh_sim()
        if hasattr(self, "_manual_hint"):
            i18n.set_text(self._manual_hint, "全平操作包括表内手动仓位。")

    def _build_account_into(self, lay):
        """账户状态 + API 凭证。并进「运行配置」页，不再单独占一个 tab ——
        凭证本来就是配置的一部分，单开一页只会让人多切一次。"""

        # 只在盈亏页显示指标，这里不再重复一张「运行概览」：
        # 权益/带单员钱包/浮盈亏在跟单盈亏页都有，挂单数在未成交挂单页。
        # 这一页只留「凭证」这一件事。
        self.metrics: dict[str, QLabel] = {}

        form_box, fl = card(20)
        fl.addWidget(label("币安合约账户", "h2"))
        fl.addSpacing(10)
        env_row = QHBoxLayout()
        env_row.setSpacing(10)
        env_row.addWidget(label("验证环境", "caption"))
        self.probe_env = ComboBox()
        self.probe_env.addItem("币安测试网", "testnet")
        self.probe_env.addItem("币安实盘", "live")
        last_live = self.cfg["mode"] == "live" or (
            self.cfg["mode"] == "watch" and os.getenv("BINANCE_TESTNET", "").lower() == "false")
        self.probe_env.setCurrentIndex(1 if last_live else 0)
        env_row.addWidget(self.probe_env)
        env_row.addWidget(label("仅验证连接，不会启动跟单。", "help"), 1)
        fl.addLayout(env_row)
        fl.addSpacing(14)
        fl.addWidget(label("API Key", "caption"))
        fl.addSpacing(5)
        self.edit_key = QLineEdit(os.getenv("BINANCE_API_KEY", ""))
        self.edit_key.setEchoMode(QLineEdit.Password)
        self.edit_key.setFont(NUM_FONT)
        self._inputs["api_key"] = self.edit_key
        fl.addWidget(self.edit_key)
        fl.addSpacing(10)
        fl.addWidget(label("API Secret", "caption"))
        fl.addSpacing(5)
        self.edit_secret = QLineEdit(os.getenv("BINANCE_API_SECRET", ""))
        self.edit_secret.setEchoMode(QLineEdit.Password)
        self.edit_secret.setFont(NUM_FONT)
        self._inputs["api_secret"] = self.edit_secret
        fl.addWidget(self.edit_secret)
        fl.addSpacing(14)
        self.connect_btn = connect_btn = QPushButton("保存并连接")
        connect_btn.setProperty("role", "accent")
        connect_btn.setFixedWidth(146)
        connect_btn.setMinimumHeight(32)
        connect_btn.clicked.connect(self._connect_account)
        wrap = QHBoxLayout()
        wrap.addStretch(1)
        wrap.addWidget(connect_btn)
        fl.addLayout(wrap)
        fl.addSpacing(12)
        self.account_label = label("连接验证不会开启跟单。", "caption")
        self.account_label.setWordWrap(True)
        fl.addWidget(self.account_label)
        fl.addSpacing(12)
        tip = label("币安网页 → 头像 → 账户 → API 管理 → 创建 API Key。"
                    "启用代理时，请按实际出口 IP 核对访问白名单。"
                    "凭证只写入本机 .env。", "help")
        tip.setWordWrap(True)
        fl.addWidget(tip)
        self._account_revision = 0
        self.probe_env.currentIndexChanged.connect(self._probe_changed)
        self.edit_key.textChanged.connect(self._probe_changed)
        self.edit_secret.textChanged.connect(self._probe_changed)
        lay.addWidget(form_box)


    def _pick_lead(self):
        from ui.lead_picker import LeadPicker
        picker = LeadPicker(self)
        if picker.exec() == LeadPicker.Accepted:
            self.edit_pid.setText(picker.selected_id)
            i18n.set_text(self._lead_label, "已填入候选 ID，点击「应用带单员」后才会切换。")
        picker.deleteLater()

    def _probe_changed(self, *_):
        self._account_revision += 1
        self._set_account_state("idle", "账户或验证环境有变化，请重新连接。")

    def _build_config_tab(self):
        self.settings_pages = QTabWidget()
        self.settings_pages.tabBar().hide()

        def page(name):
            area, host = scroll_host()
            content = QVBoxLayout(host)
            content.setContentsMargins(0, 0, 4, 0)
            content.setSpacing(12)
            content.setSizeConstraint(QVBoxLayout.SetMinimumSize)
            self.settings_pages.addTab(area, name)
            return content

        account = page("交易接入")
        connection = page("网络代理")
        risk_page = page("风控限制")
        general = page("偏好设置")
        lay = connection

        def make_card(title: str, sub: str) -> QVBoxLayout:
            box, bl = card(20)
            bl.addWidget(label(title, "h2"))
            bl.addSpacing(6)
            help_lab = label(sub, "help")
            help_lab.setWordWrap(True)
            bl.addWidget(help_lab)
            bl.addSpacing(12)
            lay.addWidget(box)
            return bl

        net = make_card("代理连接", "测试仅访问公开接口，不会提交账户凭证。保存后对后续请求生效。")
        self.network_panel = NetworkPanel(self.cfg)
        net.addWidget(self.network_panel)
        self._combos["route_mode"] = self.network_panel.mode
        self._inputs["route_address"] = self.network_panel.address
        stream = CheckBox("实盘成交推送（WebSocket，断开时使用 REST）")
        stream.setChecked(as_bool(self.cfg.get("user_stream"), False))
        self._checks["user_stream"] = stream
        stream_box = make_card("成交同步", "只订阅本账户。收到推送即核对持仓，带单员的公开订单仍按间隔同步。")
        stream_box.addWidget(stream)
        apply_net = QPushButton("保存设置")
        apply_net.clicked.connect(self._save_config)
        apply_net.setProperty("role", "accent")
        connection.addWidget(apply_net, 0, Qt.AlignRight)
        connection.addStretch()
        lay = risk_page
        risk = make_card("新增仓位限制", "金额按 USDT 名义价值估算，包含已有仓位及挂单。金额填 0 表示不设此项限制。")
        for key, title in (("symbol_limit", "单品种金额上限"), ("total_limit", "总金额上限"),
                           ("leverage_limit", "允许的最高杠杆"),
                           ("signal_max_age_s", "开仓信号有效期（秒）")):
            row = QHBoxLayout()
            row.addWidget(label(title, "caption"), 1)
            field = QLineEdit(str(self.cfg[key]))
            field.setMaximumWidth(175)
            self._inputs[key] = field
            row.addWidget(field)
            risk.addLayout(row)
            risk.addSpacing(8)
        note = label("30–900 秒，从原始订单时间起算。过期后不再新开或自动补差。已有挂单、平仓不受此限制。", "caption")
        note.setWordWrap(True)
        risk.addWidget(note)
        save_limits = QPushButton("保存限制")
        save_limits.clicked.connect(self._save_config)
        save_limits.setProperty("role", "accent")
        risk.addWidget(save_limits, 0, Qt.AlignRight)
        safety = make_card("保护状态", "若委托回执丢失，程序会暂停新增委托。可在风控中心查看待核实的订单号。")
        inspect = QPushButton("查看风控中心")
        inspect.clicked.connect(lambda: self.nb.setCurrentIndex(5))
        safety.addWidget(inspect, 0, Qt.AlignLeft)
        risk_page.addStretch()
        lay = account
        self._config_lay = lay

        lead = make_card(
            "币安带单员",
            "从榜单按昵称搜索，或粘贴币安合约带单主页链接、数字 ID。公开监控无需绑定账户。")
        row = QHBoxLayout()
        row.setSpacing(10)
        pid = str(self.cfg["portfolio_id"])
        active = pid and pid != EXAMPLE_PORTFOLIO_ID
        self.edit_pid = QLineEdit(pid if active else "")
        self.pick_lead_btn = QPushButton("从榜单选择")
        self.pick_lead_btn.clicked.connect(self._pick_lead)
        row.addWidget(self.pick_lead_btn)
        self.edit_pid.setPlaceholderText("粘贴带单链接或数字 ID")
        self.edit_pid.setMinimumWidth(144)
        self.edit_pid.setClearButtonEnabled(True)
        self._inputs["portfolio_id"] = self.edit_pid
        row.addWidget(self.edit_pid, 1)
        self.apply_lead_btn = apply_btn = QPushButton("应用带单员")
        apply_btn.setProperty("role", "accent")
        apply_btn.setFixedWidth(146)
        apply_btn.clicked.connect(self._apply_lead)
        row.addWidget(apply_btn)
        lead.addLayout(row)
        lead.addSpacing(12)
        self._lead_label = label(f"当前：{pid}" if active else "尚未设置带单员", "caption")
        lead.addWidget(self._lead_label)
        lead.addSpacing(6)
        note = label("切换带单员会重建跟单记录。请先核对持仓，处理原账户的入场挂单。", "help")
        note.setWordWrap(True)
        lead.addWidget(note)

        self._build_account_into(account)
        account.addStretch()
        lay = general
        lay.addWidget(self.workspace.background)
        notices = make_card("消息通知", "接收带单员操作、账户操作、风控和跟单状态提醒。默认关闭。")
        notify_btn = QPushButton("配置消息通知")
        notify_btn.clicked.connect(self._open_notifications)
        notices.addWidget(notify_btn, 0, Qt.AlignLeft)
        freq = make_card(
            "轮询间隔",
            "间隔过短可能触发接口限流。请求失败时程序会延长重试间隔。")
        frow = QHBoxLayout()
        frow.setSpacing(8)
        self.edit_poll = QLineEdit(str(self.cfg["poll_interval_s"]))
        self.edit_poll.setFont(NUM_FONT)
        self.edit_poll.setFixedWidth(72)
        self._inputs["poll_interval_s"] = self.edit_poll
        frow.addWidget(self.edit_poll)
        frow.addWidget(label("秒 · 最短 5 秒，重新启动监控后生效", "caption"))
        frow.addStretch(1)
        save_freq = QPushButton("保存")
        save_freq.setFixedWidth(84)
        save_freq.clicked.connect(self._save_config)
        frow.addWidget(save_freq)
        freq.addLayout(frow)

        logc = make_card(
            "事件日志",
            "日志保留条数，改动在下次启动生效。")
        lrow = QHBoxLayout()
        lrow.setSpacing(8)
        self.edit_rows = QLineEdit(str(self.cfg["log_max_rows"]))
        self.edit_rows.setFont(NUM_FONT)
        self.edit_rows.setFixedWidth(72)
        self._inputs["log_max_rows"] = self.edit_rows
        lrow.addWidget(self.edit_rows)
        lrow.addWidget(label("条 · 最小 100", "caption"))
        lrow.addStretch(1)
        save_rows = QPushButton("保存")
        save_rows.setFixedWidth(84)
        save_rows.clicked.connect(self._save_config)
        lrow.addWidget(save_rows)
        logc.addLayout(lrow)

        run = make_card("运行方式", "开机自启只打开程序。启动后是否自动监控币安由下方选项决定。")
        self.cb_autostart = CheckBox("开机自启")
        self.cb_autostart.setChecked(bool(self.cfg["autostart"]))
        self._checks["autostart"] = self.cb_autostart
        run.addWidget(self.cb_autostart)
        run.addSpacing(6)
        self.cb_auto_poll = CheckBox("启动后自动开始监控")
        self.cb_auto_poll.setChecked(bool(self.cfg["auto_poll"]))
        self._checks["auto_poll"] = self.cb_auto_poll
        run.addWidget(self.cb_auto_poll)
        run.addSpacing(6)
        self.cb_keep_awake = CheckBox("轮询期间阻止系统睡眠（允许息屏）")
        self.cb_keep_awake.setChecked(bool(self.cfg["keep_awake"]))
        self._checks["keep_awake"] = self.cb_keep_awake
        run.addWidget(self.cb_keep_awake)
        run.addSpacing(6)
        self.cb_rebalance = CheckBox("每轮对账补差（漏单自愈）")
        self.cb_rebalance.setChecked(bool(self.cfg["rebalance"]))
        self._checks["rebalance"] = self.cb_rebalance
        run.addWidget(self.cb_rebalance)
        run.addSpacing(10)
        srow = QHBoxLayout()
        srow.setSpacing(8)
        srow.addWidget(label("涨跌配色", "caption"))
        self.scheme_box = ComboBox()
        self.scheme_box.setFixedWidth(176)
        # 显示用直观中文，内部仍存 binance/cn（兼容已有配置与自检）。
        # binance = 绿涨红跌，cn = 红涨绿跌（相反）。
        self.scheme_box.addItem("绿涨红跌", "binance")
        self.scheme_box.addItem("红涨绿跌", "cn")
        _cur_scheme = str(self.cfg.get("color_scheme", "binance"))
        self.scheme_box.setCurrentIndex(
            1 if _cur_scheme.lower() == "cn" else 0)
        self._combos["color_scheme"] = self.scheme_box
        srow.addWidget(self.scheme_box)
        srow.addStretch(1)
        run.addLayout(srow)
        run.addSpacing(10)
        # 界面语言：zh / en。内部值保持 zh/en（与配置契约一致）。
        lang_row = QHBoxLayout()
        lang_row.setSpacing(8)
        lang_row.addWidget(label("界面语言", "caption"))
        self.lang_box = ComboBox()
        self.lang_box.setFixedWidth(176)
        self.lang_box.addItem("中文", "zh")
        self.lang_box.addItem("English", "en")
        self.lang_box.setCurrentIndex(
            1 if str(self.cfg.get("language", "zh")).lower() == "en" else 0)
        self.lang_box.setProperty("keepNativeLanguage", True)
        self.lang_box.activated.connect(lambda index: self._switch_language(self.lang_box.itemData(index)))
        self._combos["language"] = self.lang_box
        lang_row.addWidget(self.lang_box)
        lang_row.addStretch(1)
        run.addLayout(lang_row)
        run.addSpacing(10)
        row2 = QHBoxLayout()
        row2.addStretch(1)
        save_run = QPushButton("保存")
        save_run.setFixedWidth(84)
        save_run.clicked.connect(self._save_config)
        row2.addWidget(save_run)
        run.addLayout(row2)

        lay.addStretch(1)
        self.nb.addTab(self.settings_pages, "运行配置")
