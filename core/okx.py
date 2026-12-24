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
                    row.get("closeTime" if history else "openTime") or "")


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


@dataclass(frozen=True)
class Plan:
    code: str
    instruments: str
    amount: str
    total: str
    stop: str

    def payload(self, limits):
        ids = [s.strip().upper() for s in self.instruments.split(",")]
        if (len(ids) != len(set(ids)) or
                not all(re.fullmatch(r"[A-Z0-9]+-USDT-SWAP", s) for s in ids)):
            raise ValueError("请填写不重复的 USDT 永续合约，多个用英文逗号分隔")
        if not all(re.fullmatch(r"[0-9]{1,10}(?:\.[0-9]{1,8})?", s)
                   for s in (self.amount, self.total, self.stop)):
            raise ValueError("请填写每单金额、总额度和总止损，单位 USDT")
        amt, total, stop = map(positive, (self.amount, self.total, self.stop))
        low, high, maximum = (positive(limits[k]) for k in
                              ("minCopyAmt", "maxCopyAmt", "maxCopyTotalAmt"))
        if not low <= amt <= high or not amt <= total <= maximum or stop > total:
            raise ValueError(f"每单须为 {low}–{high}，总额度介于每单与 {maximum}，总止损不能超过总额度")
        return dict(uniqueCode=lead_code(self.code), copyMgnMode="isolated",
                    copyInstIdType="custom", instId=",".join(ids), copyMode="fixed_amount",
                    copyAmt=self.amount, copyTotalAmt=self.total, slTotalAmt=self.stop,
                    subPosCloseType="copy_close")


def change_copy(client, code, plan, *, deadline=None, cancelled=None):
    """Recheck server state after confirmation. Never retry an ambiguous POST."""
    def verify_context():
        if cancelled is not None and cancelled.is_set():
            raise OkxError("操作已取消，未发送变更请求")
        if deadline is not None and time.monotonic() >= deadline:
            raise OkxError("核对结果已过期，未发送变更请求，请重新核对")

    verify_context()
    code = lead_code(code)
    active = account_status(client, code) is not None
    if plan is None:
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
