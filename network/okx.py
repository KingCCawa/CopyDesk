"""OKX v5 transport. Only explicit private operations carry credentials."""
import base64
from dataclasses import dataclass
from datetime import datetime, timezone
import hmac
import json
from urllib.parse import urlencode

import requests

from network import routes


class OkxError(RuntimeError):
    pass


@dataclass(frozen=True, repr=False)
class Credentials:
    key: str
    secret: str
    passphrase: str
    mode: str = "demo"

    def __post_init__(self):
        if self.mode not in ("demo", "live"):
            raise ValueError("请选择 OKX 模拟或实盘环境")
        for value in (self.key, self.secret, self.passphrase):
            if not value or not value.isascii() or not value.isprintable() or value.strip() != value:
                raise ValueError("请完整填写 OKX Key、Secret 和 Passphrase，检查首尾空格")

    def headers(self, method, path, body):
        stamp = datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
        message = (stamp + method + path + body).encode()
        signature = base64.b64encode(hmac.digest(self.secret.encode(), message, "sha256")).decode()
        return {"OK-ACCESS-KEY": self.key, "OK-ACCESS-TIMESTAMP": stamp,
                "OK-ACCESS-SIGN": signature, "OK-ACCESS-PASSPHRASE": self.passphrase,
                "x-simulated-trading": "1" if self.mode == "demo" else "0"}


class OkxClient:
    BASE = "https://www.okx.com/api/v5/"
    READ_ROUTES = {"current-lead-traders": "copytrading/", "copy-settings": "copytrading/",
                   "fills": "trade/", "orders-pending": "trade/", "positions": "account/"}
    PRIVATE = frozenset(READ_ROUTES)
    WRITES = {"first-copy-settings", "amend-copy-settings", "stop-copy-trading"}

    def __init__(self, credentials=None):
        self.credentials = credentials
        self.http = requests.Session()
        self.http.trust_env = False
        proxy = (routes.current or routes.Route()).resolve()
        if proxy:
            self.http.proxies.update(http=proxy, https=proxy)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.http.close()

    def request(self, endpoint, **params):
        write = endpoint in self.WRITES
        private = write or endpoint in self.PRIVATE
        if not private and endpoint not in {
            "public-lead-traders", "public-current-subpositions", "public-subpositions-history",
            "public-stats", "public-config", "instruments",
        }:
            raise ValueError("未知 OKX 接口")
        if private and self.credentials is None:
            raise OkxError("需要独立的 OKX 凭证")
        route = "public/" if endpoint == "instruments" else self.READ_ROUTES.get(endpoint, "copytrading/")
        method = "POST" if write else "GET"
        params = dict(params, instType="SWAP")
        suffix = route + endpoint + ("" if write else "?" + urlencode(params))
        body = json.dumps(params, separators=(",", ":")) if write else ""
        headers = {"Content-Type": "application/json"}
        if private:
            headers.update(self.credentials.headers(method, "/api/v5/" + suffix, body))
        # No redirects, response text in logs, automatic write retries or environment fallback.
        try:
            with self.http.request(method, self.BASE + suffix, data=body or None,
                                   headers=headers, allow_redirects=False, timeout=(4, 10)) as response:
                if response.status_code != 200:
                    raise OkxError(f"OKX HTTP {response.status_code} · 请检查网络、地区和权限")
                result = response.json()
        except (requests.RequestException, ValueError) as exc:
            raise OkxError(f"OKX 连接或响应异常 · {type(exc).__name__}") from None
        if not isinstance(result, dict):
            raise OkxError("OKX 响应格式异常")
        if result.get("code") != "0":
            code = str(result.get("code", ""))
            hints = {"50102": "检查系统时间", "50101": "检查 API Key 与环境是否一致",
                     "50011": "请求过快，请稍后再试", "59269": "找不到当前带单员"}
            safe = code if code.isdecimal() and len(code) <= 8 else "未知"
            raise OkxError(f"OKX {safe} · " + hints.get(safe, "请核对参数、账户权限和服务可用性"))
        items = result.get("data")
        if not isinstance(items, list) or not all(isinstance(x, dict) for x in items):
            raise OkxError("OKX 返回的数据不完整")
        return items
