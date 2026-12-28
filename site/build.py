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
    for name in ("index.html", "app.js", "style.css", "model.js", "preview.png"):
        copyfile(site / name, output / name)
    copyfile(site.parent / "desktop/icon.svg", output / "mark.svg")
    for name, source in (("paper.png", "trials.png"), ("paper-en.png", "paper-en-dark.png")):
        copyfile(site.parent / "docs" / source, output / name)
    for name, source in (("copy", "adjust-copy"), ("leverage", "adjust-leverage"),
                         ("timeline", "entry-timeline"), ("gaps", "entry-gaps"),
                         ("okx", "okx-positions")):
        for suffix in (".png", "-en.png"):
            copyfile(site.parent / "docs" / (source + suffix), output / (name + suffix))


if __name__ == "__main__":
    build(Path(sys.argv[1]))
