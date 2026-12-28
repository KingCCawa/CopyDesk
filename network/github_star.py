"""GitHub App device authorization and read-only membership check."""
import os
import re
import shutil
import subprocess
import time

import requests

from core.github_app import public_client_id
from network import routes


# Public GitHub App identifier for distributions. Never put a client secret here.
PUBLIC_CLIENT_ID = ""
DEVICE_URL = "https://github.com/login/device"
STAR_URL = "https://api.github.com/user/starred/KingCCawa/CopyDesk"


def client_id():
    return public_client_id(PUBLIC_CLIENT_ID)


def cli_path():
    # Never look up an executable in the working directory.
    path = os.pathsep.join(p for p in os.get_exec_path() if os.path.isabs(p)
                           and os.path.normcase(os.path.abspath(p)) != os.path.normcase(os.getcwd()))
    binary = shutil.which("gh.exe" if os.name == "nt" else "gh", path=path)
    if binary and os.path.dirname(os.path.abspath(binary)) != os.getcwd():
        return binary
    return None


def _star_result(status, limited=False):
    if status == 429 or (status == 403 and limited):
        return "rate_limit"
    return {204: "verified", 401: "invalid_token", 403: "permission", 404: "missing"}.get(status, "error")


def cli_verify(cancel=None):
    """Only called on an explicit CLI verification request. Never request a raw token."""
    if cancel is not None and cancel.is_set():
        return "cancelled"
    executable = cli_path()
    if not executable:
        return "unconfigured"
    try:
        result = subprocess.run(
            [executable, "api", "--hostname", "github.com", "--method", "GET", "--include",
             "/user/starred/KingCCawa/CopyDesk"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, timeout=20, check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            env=dict(os.environ, GH_PROMPT_DISABLED="1", GH_NO_UPDATE_NOTIFIER="1",
                     GH_PAGER="cat", GH_DEBUG=""))
    except (OSError, subprocess.SubprocessError):
        return "error"
    if cancel is not None and cancel.is_set():
        return "cancelled"
    status = re.match(rb"HTTP/[0-9.]+ ([0-9]{3})\b", result.stdout)
    if not status or (status[1] == b"204" and result.returncode != 0):
        return "cli_error"
    headers = result.stdout.replace(b"\r\n", b"\n").split(b"\n\n", 1)[0]
    limited = re.search(rb"^(x-ratelimit-remaining: *0 *$|retry-after:)", headers, re.I | re.M)
    outcome = _star_result(int(status[1]), bool(limited))
    return outcome if outcome != "error" else "cli_error"


def verify(notify, cancel, *, on_deadline=None):
    """Keep credentials inside this worker. Only the user-facing code and status go to Qt."""
    if cancel.is_set():
        return "cancelled"
    app_id = client_id()
    if not app_id:
        return "unconfigured"
    try:
        with requests.Session() as http:
            http.trust_env = False
            proxy = (routes.current or routes.Route()).resolve()
            if proxy:
                http.proxies.update(http=proxy, https=proxy)
            http.headers.update({"Accept": "application/json", "User-Agent": "CopyDesk"})
            return _authorize(http, app_id, notify, cancel, on_deadline=on_deadline)
    except (requests.RequestException, ValueError, TypeError, KeyError, AttributeError, OverflowError):
        return "error"


def _request(method, url, cancel, *, deadline=None, interval=1, **kwargs):
    """Bound transient retries. Never retry rejection, throttling or TLS failures."""
    for attempt in range(3):
        if cancel.is_set():
            return None, "cancelled"
        if deadline is not None and time.monotonic() >= deadline:
            return None, "expired"
        try:
            response = method(url, timeout=(5, 12), allow_redirects=False, **kwargs)
        except requests.exceptions.SSLError:
            return None, "error"
        except (requests.Timeout, requests.ConnectionError):
            response = None
        if cancel.is_set():
            return None, "cancelled"
        if deadline is not None and time.monotonic() >= deadline:
            return None, "expired"
        if response is not None:
            if response.status_code == 429:
                return None, "rate_limit"
            if response.status_code not in (502, 503, 504):
                return response, None
            if response.headers.get("Retry-After"):
                return None, "rate_limit"
        if attempt == 2:
            return None, "network"
        delay = interval * (2 ** attempt)
        if deadline is not None and time.monotonic() + delay >= deadline:
            return None, "expired"
        if cancel.wait(delay):
            return None, "cancelled"


def _device_reply(response):
    # Both the initial request and polling can report an OAuth error.
    if response.status_code not in (200, 400, 403):
        return None, "error"
    try:
        data = response.json()
    except ValueError:
        return None, "error"
    if not isinstance(data, dict):
        return None, "error"
    error = data.get("error")
    if error == "device_flow_disabled":
        return None, "disabled"
    if error == "access_denied":
        return None, "denied"
    if error == "expired_token":
        return None, "expired"
    if response.status_code != 200:
        return None, "error"
    return data, None


def _authorize(http, app_id, notify, cancel, *, on_deadline=None):
    response, failure = _request(http.post, "https://github.com/login/device/code",
                                 cancel, data={"client_id": app_id})
    if failure:
        return failure
    data, failure = _device_reply(response)
    if failure:
        return failure
    if (data.get("error") or data.get("verification_uri") != DEVICE_URL or not isinstance(data.get("device_code"), str)
            or not data["device_code"].strip()
            or not re.fullmatch(r"[A-Z0-9]{4}-[A-Z0-9]{4}", data.get("user_code", ""))):
        return "error"
    payload = dict(client_id=app_id, device_code=data["device_code"],
                   grant_type="urn:ietf:params:oauth:grant-type:device_code")
    interval = max(5, int(data.get("interval", 5)))
    lifetime = min(900, int(data["expires_in"]))
    if lifetime <= 0:
        return "expired"
    deadline = time.monotonic() + lifetime
    if cancel.is_set():
        return "cancelled"
    if on_deadline:
        on_deadline(deadline)
    notify(data["user_code"])
    while time.monotonic() < deadline:
        if cancel.wait(min(interval, max(0, deadline - time.monotonic()))):
            return "cancelled"
        response, failure = _request(http.post, "https://github.com/login/oauth/access_token",
                                     cancel, deadline=deadline, interval=interval, data=payload)
        if failure:
            return failure
        reply, failure = _device_reply(response)
        if failure:
            return failure
        error = reply.get("error")
        if error == "authorization_pending":
            continue
        if error == "slow_down":
            interval = max(interval + 5, int(reply.get("interval", 0)))
            continue
        if error:
            return "error"
        token = reply.get("access_token")
        if not isinstance(token, str) or not token.strip():
            return "error"
        check, failure = _request(http.get, STAR_URL, cancel, headers={
            "Authorization": "Bearer " + token,
            "Accept": "application/vnd.github+json",
        })
        if failure:
            return failure
        limited = check.headers.get("X-RateLimit-Remaining") == "0" or check.headers.get("Retry-After")
        return _star_result(check.status_code, bool(limited))
    return "expired"
