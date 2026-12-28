"""Build a static site with an explicit allowlist of public assets."""
from pathlib import Path
from shutil import copyfile
import sys


def build(output):
    site = Path(__file__).resolve().parent
    output.mkdir(exist_ok=True, parents=True)
    if any(output.iterdir()):
        raise ValueError("Use an empty output directory")
    (output / ".nojekyll").touch()
    for name in ("index.html", "app.js", "style.css", "preview.png"):
        copyfile(site / name, output / name)
    copyfile(site.parent / "desktop/icon.svg", output / "mark.svg")
    for name, source in (("copy", "adjust-copy"), ("leverage", "adjust-leverage"),
                         ("timeline", "entry-timeline")):
        for suffix in (".png", "-en.png"):
            copyfile(site.parent / "docs" / (source + suffix), output / (name + suffix))


if __name__ == "__main__":
    build(Path(sys.argv[1]))
