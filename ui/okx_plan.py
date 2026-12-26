"""Exchange settings in display units. No credentials and no network requests."""
from decimal import Decimal
from PySide6.QtWidgets import QGridLayout, QLineEdit, QWidget
from core.okx import Plan
from ui.widgets import ComboBox, MultiplierBox, label
from core.sizing import COPY_MULTIPLIERS
import i18n

MODES = {"fixed_amount": "固定金额", "ratio_copy": "按倍数跟单"}
MARGINS = {"isolated": "逐仓", "cross": "全仓", "copy": "跟随带单员保证金模式"}
SCOPES = {"custom": "自选 USDT 永续", "copy": "同步带单员合约"}
CLOSE = {"copy_close": "跟随带单员平仓", "manual_close": "手动管理仓位",
         "market_close": "立即市价平仓"}


class CopyForm(QWidget):
    def __init__(self):
        super().__init__()
        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(7)
        grid.setColumnStretch(1, 1)

        def add(title, field):
            row = grid.rowCount()
            name = label(title, "caption")
            name.setBuddy(field)
            field.setAccessibleName(title)
            grid.addWidget(name, row, 0)
            grid.addWidget(field, row, 1)
            return name

        def choice(title, choices):
            field = ComboBox()
            for value, text in choices.items():
                field.addItem(text, value)
            add(title, field)
            return field

        def edit(title, unit):
            field = QLineEdit()
            field.setPlaceholderText(unit)
            return field, add(title, field)

        self.mode = choice("跟单方式", MODES)
        self.fixed, self.fixed_label = edit("每单金额 (USDT)", "USDT")
        self.presets = MultiplierBox()
        self.presets.setEditable(True)
        self.presets.setInsertPolicy(ComboBox.NoInsert)
        self.presets.setCompleter(None)
        self.presets.addItems([str(i) for i in COPY_MULTIPLIERS])
        self.presets.setCurrentIndex(-1)
        self.ratio = self.presets.lineEdit()
        self.ratio.setPlaceholderText("0.1–10×")
        self.ratio_label = add("每单倍数 (×)", self.presets)
        self.margin = choice("保证金模式", MARGINS)
        self.scope = choice("合约范围", SCOPES)
        self.instruments = QLineEdit()
        self.instruments.setPlaceholderText("BTC-USDT-SWAP,ETH-USDT-SWAP")
        self.instruments_label = add("合约", self.instruments)
        self.total, _ = edit("总额度 (USDT)", "USDT")
        self.stop, _ = edit("总止损 (USDT)", "USDT")
        self.take, _ = edit("单笔止盈 (%)", "可选 · %")
        self.loss, _ = edit("单笔止损 (%)", "可选 · %")
        self.on_stop = choice("触发总止损后", CLOSE)
        self.hint = label("", "help")
        self.hint.setWordWrap(True)
        grid.addWidget(self.hint, grid.rowCount(), 0, 1, 2)
        for combo in (self.mode, self.margin, self.scope, self.on_stop):
            combo.currentIndexChanged.connect(self.sync)
        self.sync()

    def sync(self, *_):
        fixed = self.mode.currentData() == "fixed_amount"
        custom = self.scope.currentData() == "custom"
        for field, active in ((self.fixed, fixed), (self.fixed_label, fixed),
                              (self.presets, not fixed), (self.ratio_label, not fixed),
                              (self.instruments, custom), (self.instruments_label, custom)):
            field.setVisible(active)
        hints = []
        if not fixed:
            hints.append("按订单价值计算，0.5 表示一半。范围 0.1–10×，受 OKX 限制，杠杆由交易所管理。")
        if self.margin.currentData() != "isolated":
            hints.append("可能使用全仓保证金。")
        if not custom:
            hints.append("合约随带单员自动增减，不受手填列表限制。")
        if self.on_stop.currentData() == "market_close":
            hints.append("触发后将市价平仓，可能有滑点。")
        self.hint.setText(" ".join(i18n.translate(t) for t in hints))
        self.hint.setVisible(bool(hints))

    def clear(self):
        self.presets.setCurrentIndex(-1)
        for field in (self.fixed, self.ratio, self.total, self.stop, self.instruments, self.take, self.loss):
            field.clear()
        for combo in (self.mode, self.margin, self.scope, self.on_stop):
            combo.setCurrentIndex(0)

    def load(self, plan):
        self.clear()
        for combo, value in ((self.mode, plan.mode), (self.margin, plan.margin),
                             (self.scope, plan.scope), (self.on_stop, plan.on_stop)):
            combo.setCurrentIndex(combo.findData(value))
        (self.fixed if plan.mode == "fixed_amount" else self.ratio).setText(plan.amount)
        self.total.setText(plan.total)
        self.stop.setText(plan.stop)
        self.take.setText(plan.take_pct)
        self.loss.setText(plan.loss_pct)
        self.instruments.setText(plan.instruments)
        if self.read(plan.code) != plan:
            raise ValueError("无法完整载入现有参数")

    def read(self, code):
        mode, scope = self.mode.currentData(), self.scope.currentData()
        size = self.fixed if mode == "fixed_amount" else self.ratio
        return Plan(code, self.instruments.text().strip() if scope == "custom" else "",
                    size.text().strip(), self.total.text().strip(), self.stop.text().strip(),
                    mode, self.margin.currentData(), scope, self.take.text().strip(),
                    self.loss.text().strip(), self.on_stop.currentData())


def describe(plan):
    t = i18n.translate
    unit = "USDT" if plan.mode == "fixed_amount" else "×"
    tp = plan.take_pct + "%" if plan.take_pct else "—"
    sl = plan.loss_pct + "%" if plan.loss_pct else "—"
    from textwrap import fill
    contracts = (fill(plan.instruments.upper().replace(",", ", "), width=46, break_on_hyphens=False)
                 if plan.scope == "custom" else t("同步带单员合约"))
    stop = plan.stop + " USDT" if plan.stop else "—"
    return (f"{t(MARGINS[plan.margin])} · {contracts}\n"
            f"{t(MODES[plan.mode])} {plan.amount} {unit} · {t('总额度')} {plan.total} USDT\n"
            f"{t('单笔止盈')} {tp} · {t('单笔止损')} {sl}\n"
            f"{t('总止损')} {stop} → {t(CLOSE[plan.on_stop])}")


def limit_summary(limits):
    from core.okx import number
    if not limits:
        return i18n.translate("暂时无法读取限额，仅可停止跟单。")

    def show(key, *, pct=False):
        value = number(limits.get(key))
        if key == "minCopyRatio" and value is not None:
            value = max(value, Decimal("0.1"))
        if key == "maxCopyRatio" and value is not None:
            value = min(value, Decimal("10"))
        return "—" if value is None else format((value * (100 if pct else 1)).normalize(), "f")

    t = i18n.translate
    low, high = show("minCopyRatio"), show("maxCopyRatio")
    interval = f"{low}–{high}×" if "—" not in (low, high) and Decimal(low) <= Decimal(high) else "—"
    return (f"{t('每单金额')}   {show('minCopyAmt')}–{show('maxCopyAmt')} USDT\n"
            f"{t('每单倍数')}   {interval}\n"
            f"{t('总额度')}   ≤ {show('maxCopyTotalAmt')} USDT\n"
            f"{t('单笔止盈')} ≤ {show('maxTpRatio', pct=True)}%  ·  "
            f"{t('单笔止损')} ≤ {show('maxSlRatio', pct=True)}%")
