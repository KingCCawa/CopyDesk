"""Desktop integration. Development checkouts keep their original local profile."""
import atexit
import os
from pathlib import Path
import plistlib
import subprocess
import sys
import tempfile


FROZEN = bool(getattr(sys, "frozen", False))
PROJECT = Path(__file__).resolve().parents[1]


def _xdg(key, default):
    path = Path(os.environ.get(key, ""))
    return path if path.is_absolute() else Path.home() / default


def profile():
    if not FROZEN:
        return PROJECT
    if sys.platform == "win32":
        return Path(os.getenv("LOCALAPPDATA") or Path.home() / "AppData/Local") / "CopyDesk"
    if sys.platform == "darwin":
        return Path.home() / "Library/Application Support/CopyDesk"
    return _xdg("XDG_DATA_HOME", ".local/share") / "copydesk"


DATA = profile()


def lock(path):
    fh = path.open("a+b")
    try:
        if sys.platform == "win32":
            import msvcrt
            fh.seek(0)
            msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        fh.close()
        raise
    return fh


def desktop_arg(arg):
    if any(ch in arg for ch in "\r\n\t"):
        raise ValueError("路径不能包含换行或制表符")
    value = "".join(("\\" if ch in '\\"$`' else "") + ch for ch in arg)
    return '"' + value.replace("\\", "\\\\").replace("%", "%%") + '"'


def login_entry():
    args = [sys.executable]
    if not FROZEN:
        args.append(str(PROJECT / "gui.py"))
    if sys.platform == "darwin":
        label = "io.github.kingccawa.copydesk"
        path = Path.home() / "Library/LaunchAgents" / (label + ".plist")
        return path, plistlib.dumps(dict(Label=label, ProgramArguments=args, RunAtLoad=True))
    path = _xdg("XDG_CONFIG_HOME", ".config") / "autostart/CopyDesk.desktop"
    command = " ".join(map(desktop_arg, args))
    return path, ("[Desktop Entry]\nType=Application\nName=CopyDesk\n"
                  f"Exec={command}\nTerminal=false\n").encode()


def sync_login(enabled, *, check=False):
    try:
        path, payload = login_entry()
        if path.is_symlink() or (path.exists() and path.read_bytes() != payload):
            return "fail 已保留其他安装或手动修改的启动项 " + str(path)
        if not enabled:
            path.unlink(missing_ok=True)
            return "已关闭"
        if path.exists():
            return "" if check else "已开启"
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=path.parent) as folder:
            tmp = Path(folder) / "entry"
            tmp.write_bytes(payload)
            tmp.chmod(0o600)
            os.link(tmp, path)
        return "已重建" if check else "已开启"
    except (OSError, ValueError) as exc:
        return "fail " + str(exc)


def system_env():
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("BINANCE_", "OKX_"))}
    if FROZEN and sys.platform.startswith("linux"):
        original = env.pop("LD_LIBRARY_PATH_ORIG", None)
        env.pop("LD_LIBRARY_PATH", None)
        if original:
            env["LD_LIBRARY_PATH"] = original
    return env


_inhibitor = None


def inhibit(enabled):
    global _inhibitor
    proc = _inhibitor
    if proc and proc.poll() is None:
        if enabled:
            return "on"
        try:
            proc.stdin.close()
            proc.terminate()
            proc.wait(timeout=1)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
        except OSError:
            pass
    _inhibitor = None
    if not enabled:
        return "off"
    command = (["/usr/bin/caffeinate", "-i", "-w", str(os.getpid())] if sys.platform == "darwin"
               else ["/usr/bin/systemd-inhibit", "--what=sleep", "--mode=block", "--who=CopyDesk",
                     "--why=Monitoring active", "/bin/cat"])
    try:
        proc = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL, env=system_env())
        proc.wait(timeout=0.15)
        proc.stdin.close()
        return f"fail {command[0]} ({proc.returncode})"
    except subprocess.TimeoutExpired:
        _inhibitor = proc
        return "on"
    except OSError as exc:
        return "fail " + str(exc)


atexit.register(inhibit, False)
