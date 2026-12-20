from math import floor
from feed import Rule, entry_limit_price

def target_position(notional: float, qty: float, side: str, wallet: float,
                    equity: float, tick: float, step: float,
                    rule: Rule, live_price: float = 0.0) -> dict:
    """把「带单员在某品种的仓位」等比折成「本程序应持多少」。

    单一真源：`CopyEngine.rebalance()` 和界面的「仓位管理」都调它。
    两边各写一遍的话，排查时看到的数和实际下单的数就可能是两套，
    等于白排查。

    - notional / qty：带单员的累计名义与累计数量（`_replay.totals` 或 `open_context`）
    - wallet：带单员钱包余额（已剔除未实现盈亏）
    - equity：本程序权益（钱包总额，不含浮亏）
    - tick / step：该品种最小价格变动 / 最小数量步进
    - live_price：轮询到该信号时的实时标记价（可选）。更优价模式下若实时价
      已比带单员均价更优，挂单价跟随实时价，不再死守固定偏移。

    **按数量等比，不按名义等比**：带单员持 1 个 BTC、缩放系数 0.003，本程序就持
    0.003 个 BTC。名义口径（先算 USDT 敞口再除以限价）在限价与带单员成交价
    不一致时会多算或少算一份数量，那不算「份额一致」。价格相同时两种口径
    结果完全相同 —— 差异只出现在限价与带单员均价不同的时候。
    返回的 target_qty 已按 step 向下取整 —— 宁可少开一点，不能超；
    target_notional 是按限价估的占用名义，只用于展示与保证金估算。
    """
    avg = notional / qty if qty else 0.0
    limit = (entry_limit_price(avg, side, tick, rule.improve_pct,
                               rule.slippage_tol_pct,
                               rule.better_price_enabled,
                               live_price=live_price)
             if avg > 0 else 0.0)
    # 占比（带单员名义 ÷ 带单员钱包）只用于展示杠杆
    ratio = notional / wallet if wallet > 0 else 0.0
    # 份额用「数量 × 资金缩放」，与限价无关
    scale = equity / wallet if wallet > 0 else 0.0
    target_qty = (floor(qty * scale / step) * step
                  if qty > 0 and step > 0 else 0.0)
    target_notional = target_qty * limit
    return {"avg": avg, "limit": limit, "ratio": ratio,
            "target_notional": target_notional, "target_qty": target_qty}


def basis_of(wallet: float, cap: float) -> float:
    """仓位基数 = 管理额度（0 表示用全部权益），且不超过账户权益。

    这是「可用余额 100 U，只划 50 U 给本程序」的唯一实现：
    额度 > 0 时按额度等比，超额时按账户权益封顶 —— 不能凭空放大仓位。
    """
    wallet = max(0.0, float(wallet or 0.0))
    cap = float(cap or 0.0)
    if cap <= 0:
        return wallet
    return min(cap, wallet)
