"""One route policy for the desktop API clients. No local port scanning."""
from dataclasses import dataclass
import os
import time
from urllib.parse import urlsplit
from urllib.request import getproxies


@dataclass(frozen=True)
class Route:
    mode: str = "auto"
    address: str = ""

    def resolve(self):
        if self.mode == "direct":
            return None
        if self.mode not in ("auto", "system", "custom"):
            raise ValueError("无效网络模式")
        value = self.address.strip() if self.mode == "custom" else ""
        if self.mode == "auto":
            if os.getenv("BINANCE_NET_MODE", "").lower() == "direct":
                return None
            value = os.getenv("BINANCE_NET_PROXY", "").strip()
        if not value and self.mode != "custom":
            routes = getproxies()
            value = routes.get("https") or routes.get("all") or routes.get("http") or ""
        if not value and self.mode == "auto" and os.getenv("BINANCE_NET_MODE", "").lower() != "proxy":
            return None
        if not value:
            raise ValueError("没有可用代理，请检查系统设置或指定端口")
        if "://" not in value:
            value = "http://" + value
        u = urlsplit(value)
        if (u.scheme not in ("http", "https", "socks5", "socks5h") or not u.hostname
                or not u.port or u.path not in ("", "/") or u.query or u.fragment
                or any(c.isspace() for c in value)):
            raise ValueError("代理格式应为 http://地址:端口 或 socks5://地址:端口")
        if self.mode == "custom" and u.username is not None:
            raise ValueError("请勿在配置中保存代理密码，认证代理可通过系统环境变量配置")
        scheme = "socks5h" if u.scheme == "socks5" else u.scheme
        return f"{scheme}://{u.netloc}"


current = None


def configure(route):
    global current
    current = route


def probe(route):
    import requests
    proxy = route.resolve()
    with requests.Session() as client:
        client.trust_env = False
        if proxy:
            client.proxies.update(http=proxy, https=proxy)
        results = []
        for name, url in (("合约", "https://fapi.binance.com/fapi/v1/time"),
                          ("网页", "https://www.binance.com/")):
            start = time.monotonic()
            try:
                with client.get(url, timeout=(3, 5), stream=True, allow_redirects=False) as r:
                    results.append(f"{name} HTTP {r.status_code} · {(time.monotonic()-start)*1000:.0f} ms")
            except requests.RequestException as exc:
                results.append(f"{name} {type(exc).__name__}")
        return "    /    ".join(results)
