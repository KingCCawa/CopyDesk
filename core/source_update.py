"""Standalone companion for the Windows source update archive. Never launches the GUI."""
from contextlib import contextmanager
from pathlib import Path, PurePosixPath
import os
import re
import shutil
import subprocess
import sys
import tempfile
from zipfile import ZipFile

REPO = "https://github.com/KingCCawa/CopyDesk.git"


@contextmanager
def exclusive(root):
    with (root / "gui.lock").open("a+b") as lock:
        if os.name == "nt":
            import msvcrt
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def version(data):
    match = re.search(rb'^VERSION = "(\d+)\.(\d+)\.(\d+)"', data, re.M)
    if not match:
        raise ValueError("Unrecognized version file")
    return tuple(map(int, match.groups()))


THEME_IMAGE = "desktop/star-sea.jpg"
SOURCE_EXTENSIONS = {".py", ".bat", ".md", ".txt", ".svg", ".png", ".iss", ".yml"}


def install_snapshot(root, archive):
    # Only update distribution code and assets. No extraction of arbitrary ZIP entries.
    changes = []
    for item in archive.infolist():
        path = PurePosixPath(item.filename)
        if item.is_dir() or (item.filename != THEME_IMAGE and path.suffix.lower() not in SOURCE_EXTENSIONS):
            continue
        if (path.is_absolute() or ".." in path.parts or "\\" in item.filename or ":" in item.filename
                or path.parts[0] in (".venv", "venv", "logs", ".git") or
                (len(path.parts) > 1 and path.parts[0] not in {
                    "core", "ui", "risk", "network", "simulation", "vendor", "docs", "desktop",
                    "tests", ".github"})):
            raise ValueError(f"Unexpected distribution path {path}")
        target = root / path
        if target.resolve() != target or target.is_symlink():
            raise ValueError(f"Linked target {target}")
        data = archive.read(item)
        if not target.exists() or target.read_bytes() != data:
            changes.append((target, data))
    if not changes:
        return
    backup = Path(tempfile.mkdtemp(prefix="CopyDesk-backup-", dir=root.parent))
    print("Original source backup:", backup)
    for dst, _ in changes:
        if dst.exists():
            saved = backup / dst.relative_to(root)
            saved.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(dst, saved)
    replaced = []
    try:
        for dst, data in changes:
            dst.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(dir=dst.parent) as tmp:
                staged = Path(tmp) / "new"
                staged.write_bytes(data)
                staged.replace(dst)
            replaced.append(dst)
    except BaseException:
        for dst in reversed(replaced):
            saved = backup / dst.relative_to(root)
            if saved.exists():
                shutil.copy2(saved, dst)
            else:
                dst.unlink()
        raise


def fast_forward(root, revision):
    def git(*args):
        return subprocess.check_output(["git", "-C", str(root), *args], text=True).strip()

    if (git("branch", "--show-current") != "main" or git("status", "--porcelain", "-uno")
            or Path(git("rev-parse", "--show-toplevel")).resolve() != root):
        raise ValueError("Use a clean CopyDesk main checkout. Local edits were left untouched.")
    if git("rev-parse", "HEAD") == revision:
        return
    git("fetch", "--no-tags", REPO, revision)
    if git("rev-parse", "FETCH_HEAD") != revision:
        raise ValueError("Unexpected Git revision")
    git("merge", "--ff-only", "--no-overwrite-ignore", revision)
    if git("rev-parse", "HEAD") != revision:
        raise ValueError("Local history is ahead of this release. Kept current files.")


def update(root, source):
    root = root.resolve()
    if not all((root / name).is_file() for name in ("gui.py", "copy_engine.py", "theme_qss.py")):
        raise ValueError("Select an existing CopyDesk source folder, not the installed app.")
    if (root / "gui.lock").is_symlink():
        raise ValueError("Unexpected lock path")
    with ZipFile(source) as archive, exclusive(root):
        revision = archive.comment.decode("ascii")
        if not re.fullmatch("[0-9a-f]{40}", revision):
            raise ValueError("Missing source revision")
        for name in ("gui.py", "copy_engine.py", "desktop/icon.svg", "start-gui.bat"):
            archive.getinfo(name)
        current = root / "core/version.py"
        release = version(archive.read("core/version.py"))
        if release >= (1, 2, 0) and not archive.getinfo(THEME_IMAGE).file_size:
            raise ValueError("Missing Star Sea artwork")
        if current.exists() and version(current.read_bytes()) > release:
            raise ValueError("Refusing to downgrade your newer version")
        if (root / ".git").exists():
            fast_forward(root, revision)
        else:
            install_snapshot(root, archive)
        print("CopyDesk v" + ".".join(map(str, release)), root)
        print("Update complete. Open start-gui.bat when ready.")


if __name__ == "__main__":
    try:
        update(Path(sys.argv[1]), Path(__file__).with_name("source.zip"))
    except Exception as error:
        print("Update failed. Close CopyDesk and check the folder and permissions.", error)
        raise SystemExit(1)
