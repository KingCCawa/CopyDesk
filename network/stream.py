"""Private execution notifications. REST remains authoritative after gaps."""
import json
import threading
import time
from urllib.parse import urlsplit
from network import routes


def connect_stream(url):
    import websocket
    proxy = routes.current.resolve() if routes.current else None
    options = {"http_no_proxy": ["*"]}
    if proxy:
        parsed = urlsplit(proxy)
        if parsed.scheme == "https":
            # Never silently bypass a TLS proxy.
            raise ValueError("HTTPS 代理下使用 REST 对账")
        options = dict(http_proxy_host=parsed.hostname, http_proxy_port=parsed.port,
                       http_no_proxy=["invalid.local"], proxy_type=parsed.scheme)
        if parsed.username:
            options["http_proxy_auth"] = (parsed.username, parsed.password or "")
    return websocket.create_connection(url, timeout=8, **options)


class UserStream:
    def __init__(self, broker, notify, report):
        self.broker = broker
        self.notify = notify
        self.report = report
        self.stop = threading.Event()
        self.socket = None

    def start(self):
        threading.Thread(target=self.run, daemon=True, name="execution-stream").start()

    def close(self):
        self.stop.set()
        if self.socket:
            self.socket.abort()

    def receive(self, message):
        event = json.loads(message)
        if event.get("e") == "listenKeyExpired":
            raise ConnectionError()
        if event.get("e") in ("ORDER_TRADE_UPDATE", "ACCOUNT_UPDATE"):
            self.notify()

    def run(self):
        try:
            import websocket
        except ImportError:
            self.report("缺少 websocket-client，使用 REST 对账")
            return
        from net import BinanceHttp
        http = BinanceHttp(proxy_url="")
        endpoint = self.broker.base_url + "/fapi/v1/listenKey"
        headers = {"X-MBX-APIKEY": self.broker.api_key}
        delay = 3
        while not self.stop.is_set():
            try:
                if (routes.current.resolve() or "").startswith("https://"):
                    self.report("HTTPS 代理下使用 REST 对账")
                    self.stop.wait(60)
                    continue
                response = http.request("POST", endpoint, headers=headers, attempts=1,
                                        allow_redirects=False)
                response.raise_for_status()
                key = response.json()["listenKey"]
                if self.stop.is_set():
                    break
                self.socket = connect_stream("wss://fstream.binance.com/private/ws/" + key)
                self.report("成交推送已连接")
                self.notify()
                delay = 3
                renew = time.monotonic() + 1800
                route = routes.current
                while not self.stop.is_set() and route == routes.current:
                    if time.monotonic() >= renew:
                        r = http.request("PUT", endpoint, headers=headers, attempts=1,
                                         allow_redirects=False)
                        r.raise_for_status()
                        renew = time.monotonic() + 1800
                    try:
                        self.receive(self.socket.recv())
                    except websocket.WebSocketTimeoutException:
                        self.socket.ping()
            except Exception as exc:
                if not self.stop.is_set():
                    self.report("成交推送断开，继续 REST 对账 · " + type(exc).__name__)
            finally:
                if self.socket:
                    self.socket.close(timeout=1)
                    self.socket = None
            self.stop.wait(delay)
            delay = min(delay * 2, 120)
