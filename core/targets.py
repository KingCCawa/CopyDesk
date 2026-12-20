"""Resolve supported trader links locally. Never request a pasted URL."""
import re
from urllib.parse import parse_qs, urlsplit


def _target(raw, domain, route, query_keys, pattern, message):
    text = raw.strip()
    if re.fullmatch(pattern, text):
        return text
    try:
        url = urlsplit(text if "://" in text else "https://" + text)
        if (url.scheme != "https" or url.hostname not in (domain, "www." + domain)
                or url.username is not None or url.port not in (None, 443)):
            raise ValueError
        path = re.fullmatch(r"/(?:[a-zA-Z-]+/)?copy-trading/" + route +
                            r"(?:/(" + pattern + r"))?/?", url.path)
        if not path:
            raise ValueError
        query = parse_qs(url.query, keep_blank_values=True)
        values = {value for key in query_keys for value in query.get(key, [])}
        if path[1]:
            values.add(path[1])
        if len(values) == 1:
            value = values.pop()
            if re.fullmatch(pattern, value):
                return value
    except ValueError:
        pass
    raise ValueError(message)


def binance_id(raw):
    return _target(raw, "binance.com", "lead-details", ("portfolioId", "leadPortfolioId"),
                   r"[0-9]{10,24}", "请输入币安合约带单员主页链接或数字 ID")


def okx_code(raw):
    return _target(raw, "okx.com", "(?:account|lead-trader)", ("uniqueCode",),
                   r"[a-zA-Z0-9]{16}(?:[a-zA-Z0-9]{2})?",
                   "请输入 OKX 带单主页链接或 16、18 位 uniqueCode，区分大小写")
