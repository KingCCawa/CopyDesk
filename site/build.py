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
    # Publish one atomic document so cached, delayed or blocked scripts
    # cannot leave the navigation and gallery on a different release.
    html = (site / "index.html").read_text(encoding="utf-8")
    for name in ("style.css", "model.js", "app.js"):
        css = name.endswith(".css")
        tag = "style" if css else "script"
        reference = (f'<link rel="stylesheet" href="{name}">' if css
                     else f'<script src="{name}" defer></script>')
        if html.count(reference) != 1:
            raise ValueError(f"Expected one reference to {name}")
        content = (site / name).read_text(encoding="utf-8")
        if f"</{tag}" in content.lower():
            raise ValueError(f"Unexpected closing tag in {name}")
        inline = f"<{tag}>\n{content}\n</{tag}>"
        html = html.replace(reference, inline if css else "")
        if not css:
            html = html.replace("</body>", inline + "\n</body>")
    copyfile(site.parent / "desktop/icon.svg", output / "mark.svg")
    # Existing social links still request this legacy URL.
    copyfile(site.parent / "docs/live-poster.png", output / "preview.png")

    for name, source in (("live", "live-poster"), ("copy", "adjust-copy"), ("leverage", "adjust-leverage"),
                         ("timeline", "entry-timeline"), ("gaps", "entry-gaps"),
                         ("workspace-light", "workspace-light"), ("workspace-dark", "workspace-dark"),
                         ("okx", "okx-holdings"), ("star-workspace", "star-workspace"),
                         ("star-night", "star-night"), ("star-aurora", "star-aurora")):
        for suffix in (".png", "-en.png"):
            asset = output / (name + suffix)
            copyfile(site.parent / "docs" / (source + suffix), asset)
            if name in {"workspace-light", "live", "gaps", "okx"}:
                if html.count(f'src="{asset.name}" data-preview=') != 1:
                    raise ValueError(f"Missing preview for {asset.name}")
    (output / "index.html").write_text(html, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    build(Path(sys.argv[1]))
