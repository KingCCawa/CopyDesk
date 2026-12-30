"""Build and test the installer on its native OS, without copying any account data."""
import hashlib
import os
from pathlib import Path
import platform
import plistlib
import shutil
import subprocess
import sys
import tarfile
import tempfile

from PIL import Image
from PySide6.QtCore import QSize
from PySide6.QtGui import QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / "build/desktop"
DIST = ROOT / "dist"
OUT = DIST / "installers"
APP = DIST / "CopyDesk"
sys.path.insert(0, str(ROOT))
from core.version import VERSION
from core.guide_assets import IMAGES
from core.github_app import add_client_metadata


def run(*args, **kw):
    subprocess.run([str(a) for a in args], check=True, **kw)


def icon():
    canvas = QImage(QSize(1024, 1024), QImage.Format_RGBA8888)
    canvas.fill(0)
    renderer = QSvgRenderer(str(ROOT / "desktop/icon.svg"))
    if not renderer.isValid():
        raise ValueError("Invalid SVG icon")
    with QPainter(canvas) as painter:
        renderer.render(painter)
    img = Image.frombytes("RGBA", (1024, 1024), bytes(canvas.bits()))
    img.resize((512, 512), Image.Resampling.LANCZOS).save(WORK / "icon.png")
    suffix = {"win32": "ico", "darwin": "icns"}.get(sys.platform, "png")
    path = WORK / ("icon." + suffix)
    if suffix != "png":
        img.save(path)
    return path


def smoke(binary):
    with tempfile.TemporaryDirectory() as folder:
        run(binary, "--smoke-test", cwd=folder, timeout=90)


def windows():
    compiler = shutil.which("iscc") or Path(os.environ["ProgramFiles(x86)"]) / "Inno Setup 6/ISCC.exe"
    run(compiler, "/Qp", "/DBuildVersion=" + VERSION, "desktop/windows.iss")
    with tempfile.TemporaryDirectory() as folder:
        target = Path(folder) / "installed"
        run(next(OUT.glob("*.exe")), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART",
            "/NOICONS", "/TASKS=", "/DIR=" + str(target), timeout=180)
        smoke(target / "CopyDesk.exe")
        run(target / "unins000.exe", "/VERYSILENT", "/NORESTART", timeout=90)


def mac():
    folder = WORK / "volume"
    folder.mkdir()
    bundle = folder / "CopyDesk.app"
    shutil.move(str(DIST / bundle.name), str(bundle))
    info = bundle / "Contents/Info.plist"
    metadata = plistlib.loads(info.read_bytes())
    metadata.update(CFBundleShortVersionString=VERSION, CFBundleVersion=VERSION)
    info.write_bytes(plistlib.dumps(metadata))
    (folder / "Applications").symlink_to("/Applications")
    run("codesign", "--force", "--deep", "--sign", "-", bundle)
    run("codesign", "--verify", "--deep", "--strict", bundle)
    image = OUT / f"CopyDesk-macOS-{platform.machine()}.dmg"
    run("hdiutil", "create", "-volname", "CopyDesk", "-srcfolder", folder, "-format", "UDZO", image)
    mount = WORK / "mounted"
    run("hdiutil", "attach", image, "-readonly", "-nobrowse", "-mountpoint", mount)
    try:
        smoke(mount / "CopyDesk.app/Contents/MacOS/CopyDesk")
    finally:
        run("hdiutil", "detach", mount)


def linux():
    stage = WORK / "deb"
    dest = stage / "opt/CopyDesk"
    shutil.copytree(APP, dest, symlinks=True)
    share = stage / "usr/share"
    launcher = share / "applications/copydesk.desktop"
    launcher.parent.mkdir(parents=True)
    launcher.write_text("[Desktop Entry]\nType=Application\nName=CopyDesk\n"
                        "Exec=/opt/CopyDesk/CopyDesk\nIcon=copydesk\nTerminal=false\n"
                        "Categories=Office;Finance;\n")
    icons = share / "icons/hicolor/512x512/apps"
    icons.mkdir(parents=True)
    shutil.copy(WORK / "icon.png", icons / "copydesk.png")
    control = stage / "DEBIAN/control"
    control.parent.mkdir()
    arch = subprocess.check_output(["dpkg", "--print-architecture"], text=True).strip()
    glibc = platform.libc_ver()[1]
    control.write_text(f"""Package: copydesk
Version: {VERSION}
Section: utils
Priority: optional
Architecture: {arch}
Maintainer: CopyDesk <kingccawa@users.noreply.github.com>
Depends: libc6 (>= {glibc}), libegl1, libgl1, libxkbcommon-x11-0, libxcb-cursor0, libxcb-icccm4, libxcb-keysyms1, libxcb-shape0, libxcb-randr0, libxcb-render-util0, libdbus-1-3, libfontconfig1, libx11-xcb1, libxrender1, libxi6
Recommends: pipewire-bin | pulseaudio-utils | alsa-utils
Description: CopyDesk desktop monitor for Binance and OKX
""")
    deb = OUT / f"CopyDesk-Linux-{arch}.deb"
    run("dpkg-deb", "--root-owner-group", "-Zxz", "-z3", "--build", stage, deb)
    run("dpkg-deb", "-x", deb, WORK / "check")
    smoke(WORK / "check/opt/CopyDesk/CopyDesk")
    with tarfile.open(OUT / f"CopyDesk-Linux-{platform.machine()}.tar.gz", "w:gz", compresslevel=5) as tar:
        tar.add(APP, arcname="CopyDesk")


def main():
    os.chdir(ROOT)
    for folder in (WORK, OUT):
        if folder.exists():
            shutil.rmtree(folder)
        folder.mkdir(parents=True)
    args = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--windowed", "--onedir",
            "--name", "CopyDesk", "--paths", ROOT, "--paths", ROOT / "vendor",
            "--specpath", WORK, "--workpath", WORK / "pyi", "--distpath", DIST,
            "--collect-submodules", "chatdsn", "--collect-submodules", "python_socks.sync",
            "--hidden-import", "socks", "--exclude-module", "tests", "--exclude-module", "numpy",
            "--exclude-module", "PIL", "--icon", icon(), "--add-data", f"{WORK / 'icon.png'}:.",
            "--add-data", f"{ROOT / 'desktop/icon-light.svg'}:.",
            "--add-data", f"{ROOT / 'desktop/star-sea.jpg'}:desktop"]
    add_client_metadata(args, WORK)
    for name in IMAGES:
        image = ROOT / "docs" / name
        args.extend(["--add-data", f"{image}:docs"])
    for name in ["LICENSE", "THIRD-PARTY.md", "vendor/CHATDSN-LICENSE"]:
        args.extend(["--add-data", f"{ROOT / name}:notices"])
    if sys.platform == "darwin":
        args.extend(["--osx-bundle-identifier", "io.github.kingccawa.copydesk"])
    run(*args, "desktop/entry.py")
    for path in APP.rglob("*"):
        if (path.name in {".env", "gui-config.json", "gui.lock", "notifications.dat"}
                or path.match(".notify-*")
                or path.match("paper-trials.json*") or path.match("state*.db*")):
            raise ValueError(f"Private file in build: {path.name}")
    {"darwin": mac, "win32": windows, "linux": linux}[sys.platform]()
    with (OUT / "SHA256SUMS.txt").open("w", encoding="ascii", newline="\n") as sums:
        for file in sorted(OUT.iterdir()):
            if file.name != "SHA256SUMS.txt":
                with file.open("rb") as source:
                    sums.write(hashlib.file_digest(source, "sha256").hexdigest() + "  " + file.name + "\n")


if __name__ == "__main__":
    main()
