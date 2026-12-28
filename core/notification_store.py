"""Private, atomic settings. DPAPI on Windows, owner-only local file elsewhere."""
from dataclasses import asdict
import json
import os
from pathlib import Path
import tempfile

from network.notifications import CHANNELS, TOPICS, Settings, validate


def _windows(data, decrypt=False):
    import ctypes as c
    from ctypes import wintypes as w

    class Blob(c.Structure):
        _fields_ = [("size", w.DWORD), ("data", c.c_void_p)]

    buf = c.create_string_buffer(data)
    source = Blob(len(data), c.cast(buf, c.c_void_p))
    dest = Blob()
    dll = c.WinDLL("crypt32", use_last_error=True)
    fn = dll.CryptUnprotectData if decrypt else dll.CryptProtectData
    fn.argtypes = [c.POINTER(Blob), c.c_void_p, c.c_void_p, c.c_void_p,
                   c.c_void_p, w.DWORD, c.POINTER(Blob)]
    fn.restype = w.BOOL
    if not fn(c.byref(source), None, None, None, None, 1, c.byref(dest)):
        raise OSError("DPAPI")
    try:
        return c.string_at(dest.data, dest.size)
    finally:
        c.windll.kernel32.LocalFree(c.c_void_p(dest.data))


def read_settings(path: Path):
    try:
        data = path.read_bytes()
    except FileNotFoundError:
        return Settings()
    if os.name == "nt":
        data = _windows(data, decrypt=True)
    elif path.stat().st_mode & 0o077:
        raise PermissionError("permissions")
    obj = json.loads(data.decode("utf-8"))
    if not isinstance(obj, dict):
        raise ValueError("settings")
    for name, allowed in (("enabled", CHANNELS), ("topics", TOPICS)):
        values = obj.get(name)
        if (not isinstance(values, list) or not all(v in allowed for v in values)
                or len(values) != len(set(values))):
            raise ValueError(name)
        obj[name] = tuple(values)
    if not all(isinstance(v, str) for k, v in obj.items() if k not in ("enabled", "topics")):
        raise ValueError("fields")
    settings = Settings(**obj)
    for ch in settings.enabled:
        validate(settings, ch)
    return settings


def save_settings(path: Path, cfg: Settings, remember: bool):
    if not remember:
        path.unlink(missing_ok=True)
        return
    data = json.dumps(asdict(cfg), ensure_ascii=False).encode("utf-8")
    if os.name == "nt":
        data = _windows(data)
    fd, tmp = tempfile.mkstemp(prefix=".notify-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as out:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        os.replace(tmp, path)
    finally:
        Path(tmp).unlink(missing_ok=True)
