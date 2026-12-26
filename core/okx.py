"""OKX lead snapshots and exchange-managed copying, separate from the Binance ledger."""
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
import re
import time

from core.targets import okx_code as lead_code
from network.okx import OkxError


def number(raw):
    try:
        value = Decimal(str(raw))
        if value.is_finite() and -30 <= value.adjusted() <= 30:
            return value
    except InvalidOperation:
        pass
    return None


def positive(raw):
    value = number(raw)
    if value is None or value <= 0:
        raise ValueError("缺少有效的正数")
    return value


def one(rows):
    if len(rows) != 1:
        raise OkxError("OKX 未返回唯一记录")
    return rows[0]


def ranked(client):
    rows = one(client.request("public-lead-traders", limit=20)).get("ranks")
    if not isinstance(rows, list) or not all(isinstance(x, dict) for x in rows):
        raise OkxError("带单榜数据异常")
    return [(lead_code(r["uniqueCode"]), str(r["nickName"]), r["copyTraderNum"],
             r["maxCopyTraderNum"]) for r in rows]


@dataclass(frozen=True)
class Position:
    ref: str
    instrument: str
    side: str
    contracts: Decimal | None
    units: Decimal | None
    opened: Decimal | None
    price: Decimal | None
    pnl: Decimal | None
    currency: str
    timestamp: str
    open_time: str = ""
    leverage: Decimal | None = None

    @property
    def notional(self):
        if self.units and self.price and self.price > 0:
            return self.units * self.price
        return None


def position(row, specs, history=False):
    inst = row.get("instId") or ""
    q = number(row.get("subPos"))
    side = row.get("posSide")
    if side == "net" and q:
        side = "long" if q > 0 else "short"
    direction = {"long": "多", "short": "空"}.get(side, "—")
    contracts = abs(q) if q else None
    spec = specs.get(inst, {})
    unit = number(spec.get("ctVal"))
    units = None
    if (inst.endswith("-USDT-SWAP") and spec.get("ctType") == "linear"
            and spec.get("ctValCcy") == inst.split("-")[0]
            and number(spec.get("ctMult")) == 1 and unit and unit > 0 and contracts):
        units = contracts * unit
    return Position(row["subPosId"], inst, direction, contracts, units,
                    number(row.get("openAvgPx")), number(row.get("closeAvgPx" if history else "markPx")),
                    number(row.get("pnl" if history else "upl")),
                    row.get("ccy") or "",
                    row.get("closeTime" if history else "openTime") or "",
                    row.get("openTime") or "", number(row.get("lever")))


def positions(client, code, history=False):
    endpoint = "public-subpositions-history" if history else "public-current-subpositions"
    rows = {}
    params = dict(uniqueCode=code, limit=100)
    for _ in range(20):
        page = client.request(endpoint, **params)
        for row in page:
            ref = row.get("subPosId")
            if (row.get("uniqueCode") != code or row.get("instType") != "SWAP"
                    or not ref or ref in rows):
                raise OkxError("仓位归属或分页异常，已放弃本次快照")
            rows[ref] = row
        if history or len(page) < 100:
            return list(rows.values())
        params["after"] = page[-1]["subPosId"]
        time.sleep(.42)
    raise OkxError("当前仓位超过分页上限，无法确认完整数据")


class LeadMonitor:
    def __init__(self):
        self.specs = {}
        self.updated = None

    def snapshot(self, client, raw):
        code = lead_code(raw)
        current = positions(client, code)
        history = positions(client, code, True)
        stats = client.request("public-stats", uniqueCode=code, lastDays="2")
        if self.updated is None or time.monotonic() - self.updated > 900:
            self.specs = {r["instId"]: r for r in client.request("instruments")}
            self.updated = time.monotonic()
        return (code, [position(r, self.specs) for r in current],
                [position(r, self.specs, True) for r in history], one(stats) if stats else {})


def account_status(client, raw):
    code = lead_code(raw)
    leads = client.request("current-lead-traders")
    ids = [lead_code(item["uniqueCode"]) for item in leads]
    if len(set(ids)) != len(ids):
        raise OkxError("OKX 跟单关系重复，请在交易所核实")
    if code not in ids:
        return None
    settings = one(client.request("copy-settings", uniqueCode=code))
    if (settings.get("uniqueCode", code) != code
            or settings.get("instType", "SWAP") != "SWAP"):
        raise OkxError("跟单设置与当前带单员或合约类型不一致，请重新核对")
    if settings.get("copyState") != "1":
        raise OkxError("跟单状态不一致，请稍后重新查询")
    return settings


def _decimal(text):
    if not isinstance(text, str) or not re.fullmatch(r"[0-9]{1,10}(?:\.[0-9]{1,8})?", text):
        raise ValueError("请输入正数，最多保留 8 位小数")
    return positive(text)


def _plain(value):
    return format(value.normalize(), "f")


def _percent(value):
    if value in ("", None):
        return ""
    parsed = number(value)
    if parsed is None or parsed < 0:
        raise ValueError("无法读取 OKX 止盈止损比例")
    return _plain(parsed * 100) if parsed else ""


@dataclass(frozen=True)
class Plan:
    code: str
    instruments: str
    amount: str
    total: str
    stop: str
    mode: str = "fixed_amount"
    margin: str = "isolated"
    scope: str = "custom"
    take_pct: str = ""
    loss_pct: str = ""
    on_stop: str = "copy_close"

    def payload(self, limits, *, existing=False):
        if (self.mode not in ("fixed_amount", "ratio_copy")
                or self.margin not in ("isolated", "cross", "copy")
                or self.scope not in ("custom", "copy")
                or self.on_stop not in ("copy_close", "manual_close", "market_close")):
            raise ValueError("不支持的 OKX 跟单参数")
        payload = dict(uniqueCode=lead_code(self.code), copyMgnMode=self.margin,
                       copyInstIdType=self.scope, copyMode=self.mode, copyTotalAmt=self.total,
                       slTotalAmt=self.stop, subPosCloseType=self.on_stop)
        if self.scope == "custom":
            ids = [s.strip().upper() for s in self.instruments.split(",")]
            if (len(ids) != len(set(ids)) or
                    not all(re.fullmatch(r"[A-Z0-9]+-USDT-SWAP", s) for s in ids)):
                raise ValueError("请填写不重复的 USDT 永续合约，多个用英文逗号分隔")
            payload["instId"] = ",".join(ids)
        elif self.instruments:
            raise ValueError("同步合约时不能同时指定自选合约")
        size, total = map(_decimal, (self.amount, self.total))
        if existing and self.stop == "":
            payload.pop("slTotalAmt")
            stop = 0
        else:
            if not self.stop:
                raise ValueError("请填写总止损金额")
            stop = _decimal(self.stop)
        low = positive(limits.get("minCopyAmt"))
        maximum = positive(limits.get("maxCopyTotalAmt"))
        if not low <= total <= maximum or stop > total:
            raise ValueError(f"总额度须为 {low}–{maximum} USDT，总止损不能超过总额度")
        if self.mode == "ratio_copy":
            lower, upper = (positive(limits.get(k)) for k in ("minCopyRatio", "maxCopyRatio"))
            if not existing:
                lower = max(lower, Decimal("0.1"))
                upper = min(upper, Decimal("10"))
                if lower > upper:
                    raise ValueError("OKX 当前限额不支持 0.1–10× 跟单。")
            if not lower <= size <= upper:
                raise ValueError(f"跟单倍数须为 {lower}–{upper}×")
            payload["copyRatio"] = self.amount
        else:
            high = positive(limits.get("maxCopyAmt"))
            if not low <= size <= min(total, high):
                raise ValueError(f"每单须为 {low}–{high} USDT 且不超过总额度")
            payload["copyAmt"] = self.amount
        for pct, key, limit, name in ((self.take_pct, "tpRatio", "maxTpRatio", "止盈"),
                                      (self.loss_pct, "slRatio", "maxSlRatio", "止损")):
            if pct:
                ratio = _decimal(pct) / 100
                cap = positive(limits.get(limit))
                if ratio > cap:
                    raise ValueError(f"单笔{name}不能超过 {_plain(cap * 100)}%")
                payload[key] = _plain(ratio)
        return payload

    @classmethod
    def from_settings(cls, code, settings):
        """Refuse partial settings instead of silently replacing unknown values."""
        if (settings.get("copyState") != "1" or settings.get("ccy") != "USDT"
                or settings.get("instType", "SWAP") != "SWAP" or settings.get("uniqueCode", code) != code):
            raise ValueError("请到 OKX 核实合约及保证金币种")
        mode, scope = settings["copyMode"], settings["copyInstIdType"]
        ids = []
        if scope == "custom":
            rows = settings["instIds"]
            if not isinstance(rows, list):
                raise ValueError("合约列表不完整")
            for row in rows:
                if not isinstance(row, dict) or row.get("enabled") not in ("0", "1"):
                    raise ValueError("合约启用状态不完整")
                if row["enabled"] == "1":
                    ids.append(row["instId"])
        return cls(code, ",".join(sorted(ids)),
                   str(settings["copyRatio" if mode == "ratio_copy" else "copyAmt"]),
                   str(settings["copyTotalAmt"]), str(settings["slTotalAmt"] or ""),
                   mode, settings["copyMgnMode"], scope, _percent(settings["tpRatio"]),
                   _percent(settings["slRatio"]), settings["subPosCloseType"])


def amendment(plan, prior, limits):
    old = Plan.from_settings(plan.code, prior)
    before = old.payload(limits, existing=True)
    after = plan.payload(limits)
    if any(k in before and k not in after for k in ("tpRatio", "slRatio")):
        raise ValueError("请保留或修改已有单笔保护，移除保护请在 OKX 操作")
    def comparable(payload):
        amounts = {"copyAmt", "copyRatio", "copyTotalAmt", "slTotalAmt"}
        return {k: number(v) if k in amounts else v for k, v in payload.items()}

    if comparable(before) == comparable(after):
        raise ValueError("跟单参数没有变化")
    tag = prior.get("tag")
    if tag:
        if not isinstance(tag, str) or not re.fullmatch(r"[A-Za-z0-9]{1,16}", tag):
            raise ValueError("原跟单标记无效")
        after["tag"] = tag
    return after


def change_copy(client, code, plan, *, baseline=None, deadline=None, cancelled=None):
    """Recheck server state after confirmation. Never retry an ambiguous POST."""
    def verify_context():
        if cancelled is not None and cancelled.is_set():
            raise OkxError("操作已取消，未发送变更请求")
        if deadline is not None and time.monotonic() >= deadline:
            raise OkxError("核对结果已过期，未发送变更请求，请重新核对")

    verify_context()
    code = lead_code(code)
    current = account_status(client, code)
    active = current is not None
    if baseline is not None:
        if not active or current != baseline or plan is None or plan.code != code:
            raise OkxError("OKX 跟单设置已变化，未发送修改请求，请重新核对")
        endpoint = "amend-copy-settings"
        payload = amendment(plan, current, one(client.request("public-config")))
    elif plan is None:
        if not active:
            raise OkxError("未查到正在跟单的关系，未发送停止请求")
        endpoint = "stop-copy-trading"
        payload = dict(uniqueCode=code, subPosCloseType="manual_close")
    else:
        if active or plan.code != code:
            raise OkxError("跟单状态或带单员已变化，未启动")
        endpoint = "first-copy-settings"
        payload = plan.payload(one(client.request("public-config")))
    # Rechecking the account and limits can consume the remaining confirmation window.
    verify_context()
    try:
        result = one(client.request(endpoint, **payload))
        if result.get("result") is not True:
            raise OkxError("未收到成功回执")
    except OkxError as exc:
        raise OkxError(f"{exc}。请先核实交易所状态，切勿直接重试") from None
    return plan is not None
