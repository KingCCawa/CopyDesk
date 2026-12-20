"""A public history can arrive minutes late. Never date a catch-up order 'now'."""
from math import isfinite


def parse_age_limit(value):
    try:
        seconds = int(str(value).strip())
    except (TypeError, ValueError):
        seconds = 0
    if not 30 <= seconds <= 900:
        raise ValueError("开仓信号有效期应为 30 至 900 秒的整数")
    return seconds


def fresh(stamp, now, limit):
    return isfinite(stamp) and stamp > 0 and -5 <= now - stamp <= limit


def eligible_lots(replay, stamp_of, now, limit, after=0.0):
    """Keep the complete ledger for exits. Size new entries only from surviving fresh lots."""
    groups = {}
    for lot in replay.surviving:
        stamp = stamp_of(lot.ts)
        if not fresh(stamp, now, limit) or stamp <= after or lot.qty <= 0:
            continue
        g = groups.setdefault((lot.symbol, lot.side),
                              dict(qty=0.0, notional=0.0, ts=lot.ts))
        g["qty"] += lot.left
        g["notional"] += lot.notional * (lot.left / lot.qty)
        g["last_key"] = lot.key
        # A grouped order expires as soon as any included lot expires.
        g["ts"] = min(g["ts"], lot.ts)
    return groups
