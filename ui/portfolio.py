from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QSizePolicy
from PySide6.QtWidgets import QFrame
from PySide6.QtWidgets import QGridLayout
from PySide6.QtWidgets import QHBoxLayout
from PySide6.QtWidgets import QLineEdit
from PySide6.QtWidgets import QPushButton
from PySide6.QtWidgets import QScrollArea
from PySide6.QtWidgets import QTabWidget
from PySide6.QtWidgets import QVBoxLayout
from PySide6.QtWidgets import QWidget
from datetime import datetime
import i18n
from pnl_tracker import curve_stats
from core.live_report import LiveSeries
from ui.activity import ActivityMixin
from ui.reconciliation import ReconciliationMixin
from ui.segments import Segments
from ui.seascape import SeaPanel
from ui.widgets import EquityCurve, ComboBox, scroll_host
from ui.widgets import _price
from ui.widgets import _qty
from ui.widgets import card
from ui.widgets import hline
from ui.widgets import label
from ui.widgets import norm_capital
from ui.widgets import repolish
import time


class PortfolioMixin(ActivityMixin, ReconciliationMixin):
    def _build_lead_pos_page(self) -> QWidget:
        """交易员当前仓位：由成交历史重放得出（他公开接口不显示仓位）。"""
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 2, 0, 2)
        lay.setSpacing(8)

        box, bl = card(14)
        bl.addWidget(label("交易员当前仓位", "h2"))
        bl.addSpacing(4)
        self.lead_pos_note = label(
            "按成交历史重放得出（该交易员未公开实时持仓接口）。",
            "help")
        self.lead_pos_note.setWordWrap(True)
        bl.addWidget(self.lead_pos_note)
        lay.addWidget(box)

        self.tree_lead_pos = self._table(
            ("品种", "方向", "数量", "开仓均价", "持仓名义", "占余额"),
            (116, 56, 104, 112, 124, 88),
            (Qt.AlignLeft, Qt.AlignHCenter, Qt.AlignRight,
             Qt.AlignRight, Qt.AlignRight, Qt.AlignRight),
            stretch_last=True)
        self.tree_lead_pos.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        lay.addWidget(self.tree_lead_pos, 1)
        self.lead_pos_summary = label("", "caption")
        self.lead_pos_summary.setWordWrap(True)
        lay.addWidget(self.lead_pos_summary)
        return page

    def _render_lead_pos(self) -> None:
        """用引擎本轮重放结果刷新交易员仓位表。"""
        if not hasattr(self, "tree_lead_pos"):
            return
        public = getattr(self, "_public_replay", None)
        rep = public if self.mode_box.currentData() == "watch" else getattr(self.engine, "_replay", None)
        totals = getattr(rep, "totals", {}) or {} if rep is not None else {}
        rows = []
        for (symbol, side), t in totals.items():
            qty = float(t.get("qty") or 0.0)
            notional = float(t.get("notional") or 0.0)
            if qty <= 0 or notional <= 0:
                continue
            avg = float(t.get("avg_price") or 0.0)
            rows.append((symbol, "多" if side == "LONG" else "空",
                         _qty(qty), _price(avg), f"{notional:,.2f}", symbol))
        # 名义大的排前面
        rows.sort(key=lambda r: -float(r[4].replace(",", "")))
        wallet = ((self._last_pnl or {}).get("lead_wallet", 0) if public is not None else
                  self.engine.lead_wallet or self.rule.lead_balance or 0.0)
        self.tree_lead_pos.setRowCount(len(rows))
        aligns = self.tree_lead_pos._aligns
        for r, row in enumerate(rows):
            symbol = row[5]
            notional = float(row[4].replace(",", ""))
            pct = f"{notional / wallet * 100:.1f}%" if wallet > 0 else "—"
            cells = (row[0], row[1], row[2], row[3], row[4], pct)
            for c, text in enumerate(cells):
                self.tree_lead_pos.setItem(
                    r, c, self._mk_item(text, aligns[c], mono=c >= 2))
        total = sum(float(r[4].replace(",", "")) for r in rows)
        lev = f"{total / wallet:.2f}×" if wallet > 0 else "—"
        amount = f"{wallet:,.2f}" if wallet > 0 else "—"
        summary = i18n.translate("{count} 个在持仓位 · 总名义 {total} U · 余额 {balance} U · 总敞口 {lev}")
        self.lead_pos_summary.setText(summary.format(count=len(rows), total=f"{total:,.2f}",
                                                      balance=amount, lev=lev))

    # ---------- 模拟仓 ----------
    def _note_capital_change(self, cap: float) -> None:
        """额度变了就给净值曲线打一个水位。

        **只认配置值变化，不认权益波动**：权益本身每轮都在动，按它
        rebase 的话曲线永远只有一个点。第一次运行只记基准、不打水位。
        """
        if self.store is None:
            return
        try:
            seen = self.store.get("pnl_cap", "")
            if seen == "":
                self.store.set("pnl_cap", f"{float(cap):g}")
                return
            if abs(float(seen) - float(cap)) > 1e-9:
                self.store.set("pnl_cap", f"{float(cap):g}")
                self.store.set("live_rebased_at", time.time())
                self._pnl_curve = []
                self.events.put(("log", "INFO",
                                 "管理额度已变更，净值曲线从此刻重新起算"
                                 "（历史快照保留在库里，不再混画一条线）"))
        except (TypeError, ValueError, OSError):
            pass

    def _current_capital(self) -> str:
        """当前跟单金额。全仓交给程序管理，恒为配置值（默认 0 = 全部权益）。"""
        return norm_capital(self.cfg.get("managed_capital") or "0")

    def _set_sim_trade_rows(self) -> None:
        """把本账号的历史开单（实盘/模拟仓，按 mode 隔离）画进表格。"""
        trades = (self._last_pnl or {}).get("trades") or []
        rows: list[tuple[tuple, str]] = []
        for t in trades:
            rz = t.get("realized")
            col = ""
            if rz is not None:
                col = "pos" if rz > 0 else ("neg" if rz < 0 else "")
            rows.append(((
                datetime.fromtimestamp(t["ts"]).strftime("%m-%d %H:%M:%S")
                if t.get("ts") else "",
                {"OPEN": "开仓", "CLOSE": "平仓",
                 "CANCEL": "撤单"}.get(t.get("kind"), t.get("kind") or ""),
                t.get("symbol") or "",
                "多" if t.get("side") == "LONG" else "空",
                "—" if not (t.get("qty") or 0) else _qty(t.get("qty")),
                _price(t.get("price")),
                "—" if rz is None else f"{rz:+.2f}"), col))
        self._sim_rows = rows
        self._render_sim()

    def _render_sim(self):
        t = self.theme.tokens()
        self.tree_sim.setRowCount(len(self._sim_rows))
        aligns = self.tree_sim._aligns
        for r, (vals, role) in enumerate(self._sim_rows):
            color = t.get(role.upper()) if role else None
            for c, v in enumerate(vals):
                self.tree_sim.setItem(
                    r, c, self._mk_item(v, aligns[c], mono=c >= 2,
                                        color=color))
        # 列宽**固定**，不做自适应，也不按视口压缩：
        # 压缩会把「带单员占比」「待补差额」这些表头和 9 位数字挤成「…」，
        # 而按内容重排又会让点「重算」时整张表横向抖。
        # 窗口放不下就横向滚动（ScrollBarAsNeeded），比截断更好读。

    # ---------- 跟单盈亏 ----------
    def _build_pnl_tab(self):
        """盈亏页：净值曲线 + 持仓浮盈 + 平仓明细。

        数据全部来自 state.db 的 `pnl_*` 三张表，按 `mode` 隔离 ——
        dry-run 的持仓是 MemoryBroker 模拟出来的，和实盘混在一条曲线上
        就是假数据，切模式时曲线必须重画而不是接上。
        """
        overview, page = scroll_host()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)
        lay.setSizeConstraint(QVBoxLayout.SetMinimumSize)
        box = SeaPanel()
        bl = QVBoxLayout(box)
        bl.setContentsMargins(20, 17, 20, 16)
        bl.setSpacing(12)
        self.pnl_metrics = {}

        def metric(key, caption):
            group = QVBoxLayout()
            group.setSpacing(5)
            group.addWidget(label(caption, "caption"))
            value = label("—", "metric")
            value.setProperty("metric", "true")
            value.setMinimumWidth(0)
            value.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            self.pnl_metrics[key] = value
            group.addWidget(value)
            return group

        head = QHBoxLayout()
        head.setSpacing(10)
        head.addLayout(metric("net", "账户净值  (USDT)"), 3)
        self.pnl_metrics["net"].setObjectName("equity")
        periods = QVBoxLayout()
        periods.setSpacing(3)
        self.pnl_span = Segments([("7天", 7), ("30天", 30), ("90天", 90),
                                  ("1年", 365), ("全部", 0)], selected=1, compact=True, name="净值区间")
        self.pnl_span.currentIndexChanged.connect(self._sync_pnl_period)
        periods.addWidget(self.pnl_span)
        self.pnl_mode = label("", "help")
        self.pnl_mode.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.live_series = LiveSeries()
        self.share_live = QPushButton("分享实盘曲线")
        self.share_live.setObjectName("small")
        self.share_live.hide()
        self.share_live.clicked.connect(self._share_live)
        actions = QHBoxLayout()
        actions.addWidget(self.pnl_mode, 1)
        actions.addWidget(self.share_live)
        periods.addLayout(actions)
        head.addLayout(periods)
        box.anchor(self.pnl_metrics["net"], periods)
        bl.addLayout(head)
        self.pnl_curve = EquityCurve()
        bl.addWidget(self.pnl_curve, 1)
        bl.addWidget(hline())
        stats = QHBoxLayout()
        stats.setSpacing(10)
        for key, cap in (("total", "区间盈亏"), ("rate", "收益率"), ("unreal", "浮动盈亏"),
                         ("realized", "已实现盈亏"), ("mdd", "最大回撤")):
            stats.addLayout(metric(key, cap), 3 if key == "mdd" else 2)
        bl.addLayout(stats)
        self.pnl_note = label("", "help")
        self.pnl_note.hide()
        bl.addWidget(self.pnl_note)
        lay.addWidget(box, 3)

        lead_box, lead_content = card(16)
        lead_content.setContentsMargins(20, 13, 20, 13)
        lead_row = QHBoxLayout()
        lead_row.setSpacing(10)
        for key, cap in (("lead_bal", "带单员余额  (USDT)"), ("lead_pnl", "带单员盈亏"),
                         ("lead_rate", "带单员收益率")):
            lead_row.addLayout(metric(key, cap), 1)
            self.pnl_metrics[key].setProperty("sizeClass", "small")
        self.lead_period = ComboBox()
        self.lead_period.setObjectName("small")
        self.lead_period.addItems(["近 7 天", "近 30 天", "近 90 天", "近 1 年"])
        self.lead_period.setItemData(0, "7D")
        self.lead_period.setItemData(1, "30D")
        self.lead_period.setItemData(2, "90D")
        self.lead_period.setItemData(3, "365D")
        self.lead_period.setCurrentIndex(1)
        self.lead_period.setFixedWidth(116)
        self.lead_period.currentIndexChanged.connect(self._on_lead_period)
        self.lead_period.activated.connect(self._align_trader_period)
        lead_row.addWidget(self.lead_period)
        lead_content.addLayout(lead_row)
        lay.addWidget(lead_box)

        pos_panel, pos = card(0)
        pos_panel.setObjectName("positions")
        # Wrapped labels can make Qt's height-for-width estimate omit the
        # table's minimum height. Keep the action row below the table.
        pos.setSizeConstraint(QVBoxLayout.SetMinimumSize)
        pos.setContentsMargins(1, 1, 1, 1)
        pos_head = QHBoxLayout()
        pos_head.setContentsMargins(17, 5, 11, 5)
        pos_head.addWidget(label("当前持仓", "h2"))
        self.pnl_pos_hint = label("", "caption")
        self.pnl_pos_hint.setWordWrap(True)
        pos_head.addWidget(self.pnl_pos_hint, 1)
        self.btn_protect = QPushButton("交易所止损…")
        self.btn_protect.setObjectName("textAction")
        self.btn_protect.setToolTip("选中持仓设置标记价止损。仅支持币安测试网和实盘。")
        self.btn_protect.clicked.connect(self._arm_selected_stop)
        pos_head.addWidget(self.btn_protect)
        self.audit_btn = QPushButton("查看对账  ›")
        self.audit_btn.setObjectName("textAction")
        self.audit_btn.clicked.connect(lambda: self.pnl_tabs.setCurrentIndex(2))
        pos_head.addWidget(self.audit_btn)
        pos.addLayout(pos_head)
        self.tree_pnl_pos = self._table(
            ("品种", "方向", "数量", "开仓价", "标记价", "爆仓价",
             "距爆仓", "爆仓亏损", "浮盈"),
            (92, 40, 74, 88, 88, 88, 72, 86, 86),
            (Qt.AlignLeft, Qt.AlignHCenter, Qt.AlignRight, Qt.AlignRight,
             Qt.AlignRight, Qt.AlignRight, Qt.AlignRight, Qt.AlignRight,
             Qt.AlignRight),
            stretch_last=True)
        # 概览页整体放进滚动区，表格不再靠 stretch 分配剩余空间 ——
        # 直接给「N 行」的固定高度，10 条明细就是 10 行，不用把窗口拉高。
        self.tree_pnl_pos.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Ignored)
        self.tree_pnl_pos.setMinimumHeight(120)
        self.tree_pnl_pos.setObjectName("embedded")
        self.tree_pnl_pos.setToolTip("双击持仓查看行情与信号")
        self.tree_pnl_pos.cellDoubleClicked.connect(
            lambda r, c: self._view_symbol(self.tree_pnl_pos.item(r, 0).text()))
        self.tree_pnl_pos.setEmptyHint("暂无持仓")
        pos.addWidget(self.tree_pnl_pos, 1)
        act = QHBoxLayout()
        act.setContentsMargins(14, 10, 14, 10)
        act.setSpacing(8)
        self.btn_close_sel = QPushButton("平仓")
        self.btn_close_all = QPushButton("一键全平")
        self.btn_close_all.setObjectName("closeAll")
        self.btn_close_custom = QPushButton("部分平仓…")
        for b, w in ((self.btn_close_sel, 96), (self.btn_close_all, 104),
                     (self.btn_close_custom, 112)):
            b.setFixedWidth(w)
            b.setMinimumHeight(30)
            act.addWidget(b)
        # clicked 会发 checked=False；不能直接连到带 ratio 默认参数的方法，
        # 否则 False 会覆盖 ratio=1.0，平仓量被算成 0。用 lambda 吞掉它。
        self.btn_close_sel.clicked.connect(lambda: self._close_selected())
        self.btn_close_all.clicked.connect(self._close_all_positions)
        self.btn_close_custom.clicked.connect(self._close_custom)
        self._manual_hint = label("全平操作包括表内手动仓位。",
                                  "help")
        self._manual_hint.setWordWrap(True)
        self._manual_hint.setMinimumWidth(0)
        self._manual_hint.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        act.addWidget(self._manual_hint, 1)
        pos.addWidget(hline())
        pos.addLayout(act)
        lay.addWidget(pos_panel, 2)

        self.pnl_tabs = QTabWidget()
        self.pnl_tabs.setDocumentMode(True)
        self.pnl_tabs.tabBar().hide()
        self.pnl_tabs.addTab(overview, "概览")
        self.pnl_tabs.addTab(self._build_lead_pos_page(), "交易员仓位")
        self.pnl_tabs.addTab(self._build_sim_page(), "仓位对账")
        from ui.trials import TrialPage
        self.trial_page = TrialPage(self)
        self.paper_host = QWidget()
        paper_layout = QVBoxLayout(self.paper_host)
        paper_layout.setContentsMargins(0, 0, 0, 0)
        paper_layout.addWidget(self.trial_page)
        self.pnl_tabs.addTab(self.paper_host, "模拟跟单")
        from ui.workspace import WorkspaceController
        self.workspace = WorkspaceController(self)
        outer = QWidget()
        ol = QVBoxLayout(outer)
        ol.setContentsMargins(0, 0, 0, 0)
        ol.addWidget(self.pnl_tabs)
        self.nb.addTab(outer, "跟单盈亏")

    # ---------- 手动干预 ----------

    def _align_trader_period(self, index):
        if self.pnl_span.currentIndex() != index:
            self.pnl_span.setCurrentIndex(index)

    def _live_scope(self):
        return self._broker_epoch, self.cfg.get("portfolio_id")

    def _share_live(self):
        from ui.live_poster import show_live_poster
        if self.mode_box.currentData() != "live":
            return
        report = None
        if self._last_pnl.get("mode") == "live" and self._account_matches():
            report = self.live_series.report(self._live_scope(), self.pnl_span.currentData())
        show_live_poster(self, report, i18n.get_language() == "en")

    def _sync_pnl_period(self, index):
        if index < self.lead_period.count():
            self.lead_period.setCurrentIndex(index)
        self._render_pnl(self._last_pnl)

    def _render_pnl(self, pnl: dict | None):
        pnl = pnl or {}
        # 让「历史开单」等依赖 pnl.trades 的视图拿到同一份数据；
        # 真实运行时 _render_snapshot 已先设过 _last_pnl，这里幂等。
        self._last_pnl = pnl
        tok = self.theme.tokens()
        curve = pnl.get("curve") or []
        # 周期筛选：只影响显示与区间统计，不动库里的数据。
        # 程序跑不满这个周期时如实说明覆盖了多少天，不拿更早的点凑数。
        days = int(self.pnl_span.currentData() or 0)
        span_note = ""
        if days and curve:
            stamped = [p for p in curve if p.get("ts")]
            if stamped:
                span_days = (stamped[-1]["ts"] - stamped[0]["ts"]) / 86400.0
                cut = time.time() - days * 86400.0
                curve = [p for p in stamped if p["ts"] >= cut]
                if span_days < days:
                    span_note = f" · 程序只记录了 {span_days:.1f} 天数据"
                elif len(curve) < 2:
                    span_note = " · 该区间内没有成交或权益变化，曲线不足两点"
        # 曲线画净值：钱包余额 + 浮动盈亏。只画余额的话，一次平仓会让曲线
        # 凭空下蹲（浮盈消失、钱进了钱包），看着像亏了。
        self.pnl_curve.set_data(
            [(p.get("ts") or 0.0,
              (p.get("equity") or 0.0) + (p.get("unreal") or 0.0))
             for p in curve], tok)
        st = curve_stats(curve)
        realized = float(pnl.get("realized") or 0.0)
        # 累计盈亏 = 区间净值变化。净值（钱包 + 浮盈）里已经含了已实现，
        # 再叠加一次 `realized` 就是双算 —— 之前那版就多算了一遍。
        total = st["pnl"] if st["n"] else 0.0
        mode = pnl.get("mode") or self.mode_box.currentData()
        self.share_live.setVisible(mode == "live" and self.mode_box.currentData() == "live")

        def put(key: str, text: str, val: float | None = None):
            lab = self.pnl_metrics[key]
            lab.setText("—" if text == "-" else text)
            lab.setToolTip(lab.text())
            if val is None and lab.property("role") in ("pos", "neg"):
                lab.setProperty("role", "metric")
                repolish(lab)
            if val is not None:
                lab.setProperty("role", "pos" if val > 0 else
                                ("neg" if val < 0 else ""))
                repolish(lab)

        put("net", f"{st['last']:,.2f}" if st["n"] else "-")
        put("unreal", f"{(pnl.get('unreal') or 0.0):+.2f}",
            float(pnl.get("unreal") or 0.0))
        put("realized", f"{realized:+.2f}", realized)
        put("total", f"{total:+.2f}" if st["n"] else "-",
            total if st["n"] else None)
        # 收益率：当前显示区间的净值变化率（跟随上方周期下拉）。
        rate = float(st.get("pnl_pct") or 0.0) if st["n"] else 0.0
        put("rate", f"{rate:+.2f}%" if st["n"] else "-", rate)
        put("mdd", f"{st['mdd']:.2f} ({st['mdd_pct']:.1f}%)" if st["n"] else "-")
        # 带单员：余额、盈亏、收益率三列，数值来自平台 performance 接口
        # （不自己算）；周期由右侧下拉选，7D/30D/90D/365D。
        lw = float(curve[-1].get("lead_wallet") or 0.0) if curve else 0.0
        if mode == "watch":
            lw = pnl.get("lead_wallet", 0.)
        put("lead_bal", f"{lw:,.0f}" if lw > 0 else "-")
        perf = getattr(self, "_lead_perf", {}) or {}
        if perf and perf.get("pnl") is not None:
            lpnl = float(perf.get("pnl") or 0.0)
            roi = float(perf.get("roi") or 0.0)
            put("lead_pnl", f"{lpnl:+,.0f}", lpnl)
            put("lead_rate", f"{roi:+.2f}%", roi)
            self.pnl_metrics["lead_rate"].setToolTip(
                f"最大回撤 {float(perf.get('mdd') or 0):.2f}% · "
                f"胜率 {float(perf.get('winRate') or 0):.1f}% · "
                f"交易 {int(perf.get('totalOrder') or 0)} 笔")
        else:
            put("lead_pnl", "-")
            put("lead_rate", "-")

        # 模拟盘把「本金 / 本期 / 历史段」写清楚：改本金不等于清零，
        # 之前的收益记在历史段里，收益率的分子分母都对得上。
        sim_clause = ""
        if mode == "dry-run":
            sim = self.sim_state()
            sim_clause = (f" ｜ 模拟账户 本金 {sim['principal']:.2f} U · "
                          f"本期 {sim['since']:+.2f} U"
                          f"（{sim['since'] / sim['principal'] * 100:+.2f}%）"
                          f" · 历史段 {sim['carried']:+.2f} U")
        if st["n"]:
            self.pnl_note.setText(
                f"记录 {st['n']} 个快照 · 期初 {st['first']:.2f} → 现 "
                f"{st['last']:.2f} · 区间 {st['pnl_pct']:+.2f}% · "
                f"峰值 {st['peak']:.2f}。区间盈亏按净值算（已含已实现），"
                f"不重复叠加。"
                + span_note + sim_clause)
        else:
            i18n.set_text(self.pnl_note, "公开监控仅显示带单员数据。模拟收益请查看「模拟跟单」。"
                          if mode == "watch" else "同步账户后显示净值变化。")

        self.pnl_metrics["net"].setToolTip(self.pnl_note.text())
        self.pnl_curve.setAccessibleDescription(self.pnl_note.text())
        self.pnl_mode.setToolTip(self.pnl_note.text())
        coverage = ""
        if len(curve) >= 2 and curve[-1].get("ts") and curve[0].get("ts"):
            span = max(0, curve[-1]["ts"] - curve[0]["ts"]) / 86400
            coverage = f" · {span:.1f} d"
        self.pnl_mode.setText(f"{st['n']} 个快照{coverage}" if st["n"] else "暂无快照")
        if not st["n"] and not pnl.get("pos_rows"):
            for key in ("unreal", "realized"):
                if not pnl.get(key):
                    put(key, "—")
        rows = pnl.get("pos_rows") or []
        self.tree_pnl_pos.setRowCount(len(rows))
        self.btn_close_all.setEnabled(bool(rows))
        self.btn_close_sel.setEnabled(bool(rows))
        self.btn_close_custom.setEnabled(bool(rows))
        # 本表只显示「已成交的真实持仓」。挂单还没成交时这里是空的，
        # 但用户会误以为没跟 —— 明确提示已挂几笔、去哪个页看。
        if hasattr(self, "pnl_pos_hint"):
            pend_n = len(getattr(self.engine, "pending", {}) or {}) \
                if hasattr(self, "engine") else 0
            if mode != "watch" and not rows and pend_n:
                self.pnl_pos_hint.setText(
                    f"（真实持仓为空：已挂 {pend_n} 笔限价单等成交，"
                    f"见「未成交挂单」页）")
                self.pnl_pos_hint.setProperty("role", "warn")
            else:
                self.pnl_pos_hint.setText(f"  ({len(rows)})")
                self.pnl_pos_hint.setProperty("role", "caption")
            repolish(self.pnl_pos_hint)
        aligns = self.tree_pnl_pos._aligns
        for r, p in enumerate(rows):
            v = float(p.get("unreal") or 0.0)
            col = tok["POS"] if v > 0 else (tok["NEG"] if v < 0 else None)
            liq = float(p.get("liq") or 0.0)
            dist = float(p.get("liq_dist") or 0.0)
            loss = float(p.get("liq_loss") or 0.0)
            cells = [p.get("symbol", ""), "多" if p.get("side") == "LONG"
                     else "空", _qty(p.get("qty") or 0.0),
                     _price(p.get("entry")),
                     _price(p.get("mark")),
                     _price(liq),
                     f"{dist:.1f}%" if liq > 0 else "—",
                     f"-{loss:.2f}" if liq > 0 and p.get("liq_loss") is not None else "—", f"{v:+.2f}"]
            for c, text in enumerate(cells):
                item = self._mk_item(
                    text, aligns[c], mono=c >= 2,
                    color=col if c == 8 else (tok["POS"] if p.get("side") == "LONG" else tok["NEG"]) if c == 1 else
                    (tok["NEG"] if c == 6 and 0 < dist < 10 else None))
                if c in (5, 6, 7):
                    item.setToolTip(
                        f"逐仓强平价 {liq:.8g}（交易所值优先，拿不到才用公式估）\n"
                        f"当前标记价 {float(p.get('mark') or 0):.8g}\n"
                        f"还有 {dist:.2f}% 空间\n"
                        f"被扫到就亏 {loss:.2f} U（= 该仓位的逐仓保证金，"
                        f"{int(p.get('leverage') or 0)}x）\n"
                        f"占用名义 {float(p.get('notional') or 0):.2f} U\n"
                        "逐仓保证金在开仓时锁定，所以这个亏损额不随价格变化")
                self.tree_pnl_pos.setItem(r, c, item)

        # 平仓/撤单明细已移到独立的「成交事件」页，概览不再重复展示。
