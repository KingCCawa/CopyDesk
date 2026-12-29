"""Outbound notifications only. No broker session, exchange proxy or account data."""
import base64
from dataclasses import dataclass
from email.message import EmailMessage
import hashlib
import hmac
import re
import smtplib
import ssl
import time
from urllib.parse import parse_qs, urlencode, urlsplit

import requests


CHANNELS = ("qq", "wechat", "ding", "wecom", "mail")
TOPICS = ("lead", "orders", "risk", "status")


@dataclass(frozen=True, repr=False)
class Settings:
    enabled: tuple = ()
    topics: tuple = TOPICS
    qq: str = ""
    wechat: str = ""
    ding: str = ""
    secret: str = ""
    wecom: str = ""
    host: str = ""
    port: str = "465"
    security: str = "SSL"
    user: str = ""
    password: str = ""
    recipient: str = ""
    # Empty for v1.1.0 profiles, where all destinations used the same filter.
    routes: tuple = ()

    def topics_for(self, channel):
        if not self.routes:
            return self.topics
        return dict(self.routes).get(channel, ())


HOOKS = {
    "ding": ("oapi.dingtalk.com", "/robot/send", "access_token"),
    "wecom": ("qyapi.weixin.qq.com", "/cgi-bin/webhook/send", "key"),
}


def hook_url(settings, channel):
    host, path, parameter = HOOKS[channel]
    url = urlsplit(getattr(settings, channel))
    query = parse_qs(url.query, keep_blank_values=True)
    if (url.scheme != "https" or url.netloc.lower() != host or url.path != path
            or url.fragment or set(query) != {parameter} or len(query[parameter]) != 1
            or not re.fullmatch(r"[A-Za-z0-9_-]{8,256}", query[parameter][0])):
        raise ValueError("hook")
    params = {parameter: query[parameter][0]}
    if channel == "ding" and settings.secret:
        timestamp = str(int(time.time() * 1000))
        secret = settings.secret.encode()
        signature = hmac.new(secret, timestamp.encode() + b"\n" + secret, hashlib.sha256)
        params.update(timestamp=timestamp, sign=base64.b64encode(signature.digest()).decode())
    return f"https://{host}{path}?" + urlencode(params)


def validate(settings, channel):
    if channel in HOOKS:
        hook_url(settings, channel)
    elif channel in ("qq", "wechat"):
        if not re.fullmatch(r"[A-Za-z0-9_-]{8,256}", getattr(settings, channel)):
            raise ValueError("token")
    elif channel == "mail":
        if (not re.fullmatch(r"[a-zA-Z0-9.-]{1,253}", settings.host)
                or not re.fullmatch(r"[0-9]{1,5}", settings.port)
                or not 1 <= int(settings.port) <= 65535
                or settings.security not in ("SSL", "STARTTLS") or not settings.password):
            raise ValueError("SMTP")
        for address in (settings.user, settings.recipient or settings.user):
            if not re.fullmatch(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}", address):
                raise ValueError("address")
    else:
        raise ValueError("channel")


class Rejected(Exception):
    """The service did not acknowledge the request."""


def deliver(settings, channel, text):
    validate(settings, channel)
    if channel == "mail":
        message = EmailMessage()
        message["From"] = settings.user
        message["To"] = settings.recipient or settings.user
        message["Subject"] = text.splitlines()[0][:110]
        message.set_content(text)
        context = ssl.create_default_context()
        endpoint = (settings.host, int(settings.port))
        connection = (smtplib.SMTP_SSL(*endpoint, timeout=8, context=context)
                      if settings.security == "SSL" else smtplib.SMTP(*endpoint, timeout=8))
        with connection as smtp:
            if settings.security == "STARTTLS":
                smtp.starttls(context=context)
            smtp.login(settings.user, settings.password)
            if smtp.send_message(message):
                raise Rejected()
        return

    if channel in HOOKS:
        url = hook_url(settings, channel)
        body = {"msgtype": "text", "text": {"content": text}}
        key, expected = "errcode", 0
    else:
        url = "https://www.pushplus.plus/send"
        body = {"token": getattr(settings, channel), "channel": channel,
                "template": "txt", "title": text.splitlines()[0][:70], "content": text}
        key, expected = "code", 200
    with requests.Session() as session:
        session.trust_env = False
        with session.post(url, json=body, timeout=(4, 8), allow_redirects=False) as response:
            if response.status_code != 200:
                raise Rejected()
            try:
                data = response.json()
            except ValueError:
                raise Rejected() from None
            code = data.get(key) if isinstance(data, dict) else None
            if type(code) is not int or code != expected:
                raise Rejected()
