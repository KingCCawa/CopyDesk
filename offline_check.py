"""Run the regression suite with isolated files and no external network."""
from pathlib import Path
import argparse
import os
import shutil
import subprocess
import sys
import tempfile

from core.guide_assets import IMAGES


ROOT = Path(__file__).resolve().parent
CASES = [
    ["position_ledger", "--selftest"],
    ["pnl_tracker", "--selftest"],
    ["state_store", "--selftest"],
    ["copy_engine", "--selftest"],
    ["unittest", "discover", "-s", "tests"],
    ["gui", "--selftest"],
]
BOOTSTRAP = """
import os, runpy, socket, sys
def offline(*args, **kw):
    raise OSError("network disabled by offline_check")
socket.socket.connect = offline
socket.getaddrinfo = offline
sys.argv = sys.argv[1:]
runpy.run_module(sys.argv[0], run_name="__main__", alter_sys=True)
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stress", action="store_true", help="also replay 10,000 simulated polls")
    options = parser.parse_args()
    cases = CASES + ([["tests.stress_replay"]] if options.stress else [])
    failed = []
    with tempfile.TemporaryDirectory(prefix="follow-check-") as tmp:
        target = Path(tmp)
        for folder in ("", "core", "risk", "network", "simulation", "ui", "vendor", "tests"):
            source = ROOT / folder
            files = source.rglob("*.py") if folder else source.glob("*.py")
            for file in files:
                dest = target / file.relative_to(ROOT)
                dest.parent.mkdir(exist_ok=True, parents=True)
                shutil.copyfile(file, dest)
        (target / "desktop").mkdir()
        for asset in ("icon.svg", "icon-light.svg", "star-sea.jpg"):
            shutil.copyfile(ROOT / "desktop" / asset, target / "desktop" / asset)
        (target / "docs").mkdir()
        for name in IMAGES:
            shutil.copyfile(ROOT / "docs" / name, target / "docs" / name)
        env = {k: v for k, v in os.environ.items()
               if not k.upper().startswith(("BINANCE_", "OKX_", "GH_", "GITHUB_", "COPYDESK_"))
               and k.upper() != "PYTHONPATH"}
        env.update(TEMP=tmp, TMP=tmp, TMPDIR=tmp, QT_QPA_PLATFORM="offscreen",
                   PYTHONIOENCODING="utf-8")
        for args in cases:
            result = subprocess.run([sys.executable, "-B", "-c", BOOTSTRAP, *args],
                                    cwd=tmp, env=env, capture_output=True,
                                    timeout=300 if args[0] == "tests.stress_replay" else 90,
                                    encoding="utf8", errors="replace")
            if result.returncode:
                print(result.stdout[-1500:], result.stderr[-1500:])
                failed.append(args[0])
            else:
                lines = (result.stdout + result.stderr).splitlines()
                summary = next((x for x in lines if "selftest" in x or "Ran " in x), "PASS")
                print(args[0], summary)
    return int(bool(failed))


if __name__ == "__main__":
    raise SystemExit(main())
