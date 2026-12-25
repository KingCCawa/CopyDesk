"""Read-only USDⓈ-M demo REST soak check. No production configuration or order API."""
import argparse
from datetime import datetime, timezone
import hashlib
import hmac
import json
import math
import os
from pathlib import Path
import time
from urllib.parse import urlencode

import requests

HOST = "https://demo-fapi.binance.com"
CLOCK = "/fapi/v1/time"
ACCOUNT = "/fapi/v3/account"
KEY_ENV = "COPYDESK_TESTNET_KEY"
SECRET_ENV = "COPYDESK_TESTNET_SECRET"
CLOCK_TOLERANCE_MS = 5000


class ProbeError(Exception):
    """Only locally assigned categories are safe to put into a report."""

    def __init__(self, category, *, stop=False, delay=0):
        super().__init__(category)
        self.category = category
        self.stop = stop
        self.delay = delay


def _get(session, path, *, key=None, params=None):
    if path not in (CLOCK, ACCOUNT) or (path == ACCOUNT) != bool(key):
        raise ValueError("请求超出测试网只读范围")
    headers = {"X-MBX-APIKEY": key} if key else {"Cache-Control": "no-cache, no-store"}
    verify = session.verify if path == CLOCK and isinstance(session.verify, str) else True
    with session.get(HOST + path, params=params, headers=headers, timeout=(8, 8),
                     allow_redirects=False, verify=verify) as response:
        status = response.status_code
        if status == 429:
            try:
                wait = int(response.headers.get("Retry-After", "60"))
            except ValueError:
                wait = 60
            raise ProbeError("rate_limit", delay=max(60, wait))
        if status != 200:
            # Never surface response bodies, redirect destinations or signed URLs.
            raise ProbeError(f"http_{status}", stop=300 <= status < 500 and status != 408)
        data = response.json()
        if not isinstance(data, dict) or "code" in data:
            raise ProbeError("invalid_response")
        return data


def probe(session, credentials=None, *, clock=time, previous=None):
    sent_ms = clock.time() * 1000
    stamp = _get(session, CLOCK).get("serverTime")
    if type(stamp) is not int or stamp <= 0:
        raise ProbeError("invalid_clock")
    if previous is not None and stamp <= previous:
        raise ProbeError("clock_stalled")
    if not sent_ms - CLOCK_TOLERANCE_MS <= stamp <= clock.time() * 1000 + CLOCK_TOLERANCE_MS:
        raise ProbeError("clock_skew")
    if credentials:
        key, secret = credentials
        params = {"timestamp": stamp, "recvWindow": 5000}
        payload = urlencode(params).encode()
        params["signature"] = hmac.new(secret.encode(), payload, hashlib.sha256).hexdigest()
        account = _get(session, ACCOUNT, key=key, params=params)
        if (not isinstance(account.get("positions"), list)
                or not isinstance(account.get("assets"), list)
                or not math.isfinite(float(account.get("totalWalletBalance", "nan")))):
            raise ProbeError("invalid_account")
    return stamp


def watch(session, report, *, duration=86400, interval=30, credentials=None, clock=time):
    """Write one JSON line per observation; a missing final summary means incomplete."""
    def record(event, **fields):
        utc = datetime.fromtimestamp(clock.time(), timezone.utc).isoformat(timespec="seconds")
        print(json.dumps(dict(event=event, utc=utc, **fields)), file=report, flush=True)

    started = clock.monotonic()
    deadline = started + duration
    scheduled = math.ceil(duration / interval)
    record("start", host=HOST, mode="account_read" if credentials else "public_only",
           duration_s=duration, interval_s=interval, scheduled=scheduled)
    attempted = successes = recoveries = streak = longest = 0
    worst_ms = 0
    reason = "elapsed"
    previous = None
    try:
        while clock.monotonic() < deadline:
            begin = clock.monotonic()
            error = None
            try:
                previous = probe(session, credentials, clock=clock, previous=previous)
            except ProbeError as exc:
                error = exc
            except requests.Timeout:
                error = ProbeError("timeout")
            except requests.exceptions.SSLError:
                error = ProbeError("tls")
            except (ValueError, TypeError, OverflowError):
                error = ProbeError("invalid_response")
            except requests.RequestException:
                error = ProbeError("network")
            attempted += 1
            latency = round((clock.monotonic() - begin) * 1000)
            worst_ms = max(worst_ms, latency)
            if error:
                streak += 1
                longest = max(longest, streak)
                wait = max(error.delay, min(max(interval, 300), interval * 2 ** min(streak - 1, 6)))
                state = error.category
            else:
                successes += 1
                recoveries += int(streak > 0)
                state = "recovered" if streak else "ok"
                streak = 0
                wait = interval
            record("sample", number=attempted, status=state, elapsed_ms=latency)
            if error and error.stop:
                reason = "blocked"
                break
            now = clock.monotonic()
            # Avoid bursts after sleep, slow HTTP or an outage. Honor Retry-After
            # starting at receipt of the rate-limit response.
            due = now + wait if error or now - begin >= interval else begin + interval
            clock.sleep(max(0, min(due, deadline) - now))
    except KeyboardInterrupt:
        reason = "interrupted"
    missed = max(0, scheduled - attempted)
    healthy = reason == "elapsed" and attempted == successes and successes > 0 and not missed
    record("summary", reason=reason, elapsed_s=round(clock.monotonic()-started, 3),
           attempts=attempted, successes=successes, failures=attempted-successes,
           missed=missed, recoveries=recoveries, longest_failure_streak=longest,
           worst_round_ms=worst_ms, healthy=healthy)
    return 130 if reason == "interrupted" else 0 if healthy else 1


def main(argv=None):
    parser = argparse.ArgumentParser(description="币安 USDⓈ-M 测试网只读检测")
    parser.add_argument("--duration", type=int, default=86400, help="观察时长，单位秒，默认 86400")
    parser.add_argument("--interval", type=int, default=30, help="采样间隔，单位秒，默认 30")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--account", action="store_true", help="同时读取独立测试网账户，需配置测试网环境变量")
    modes.add_argument("--env-proxy", action="store_true", help="仅公开查询使用环境代理与环境 CA 证书，禁止与账户模式同时使用")
    parser.add_argument("--report", type=Path, help="新建 JSONL 报告，默认保存在 logs 目录")
    args = parser.parse_args(argv)
    if args.duration < 1 or not 5 <= args.interval <= 3600:
        parser.error("时长至少 1 秒，间隔必须为 5 至 3600 秒")
    credentials = None
    proxy = None
    ca_bundle = None
    if args.env_proxy:
        proxy = requests.utils.select_proxy(HOST, requests.utils.get_environ_proxies(HOST))
        if not proxy:
            parser.error("当前测试网站点未配置可用环境代理，未发送请求")
        ca_bundle = os.getenv("REQUESTS_CA_BUNDLE") or os.getenv("CURL_CA_BUNDLE")
        if ca_bundle and not Path(ca_bundle).exists():
            parser.error("环境 CA 证书路径不存在，未发送请求")
    if args.account:
        credentials = tuple(os.getenv(name, "").strip() for name in (KEY_ENV, SECRET_ENV))
        if not all(credentials):
            parser.error(f"需要独立的测试网凭证 {KEY_ENV} 和 {SECRET_ENV}，未发送请求")
        print("账户只读模式，仅查询测试网时间和账户信息，不下单。")
    else:
        print("仅测试网公开连通性，未验证账户、委托或成交。")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    path = args.report or Path(__file__).resolve().parent / "logs" / f"testnet-{stamp}.jsonl"
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("x", encoding="utf-8") as report, requests.Session() as session:
            session.trust_env = False  # no implicit proxy, .netrc or custom trust store
            if proxy:
                session.proxies = {"https": proxy}
                session.verify = ca_bundle or True
            print(f"报告位置 {path}", flush=True)
            result = watch(session, report, duration=args.duration, interval=args.interval,
                           credentials=credentials)
    except OSError:
        print("无法新建或写入报告，请检查目录权限和文件名。")
        return 2
    print("本次采样完整且无错误。" if not result else "存在异常或运行未完成，请检查报告。")
    return result


if __name__ == "__main__":
    raise SystemExit(main())
