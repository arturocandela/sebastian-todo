"""Optional maintainer tool. Regenerate static guide pages with Pandoc."""
from pathlib import Path
import subprocess
from html import escape

docs = Path(__file__).resolve().parents[1] / "docs"
template = (docs / "index.html").read_text(encoding="utf-8")
for name in ("setup", "privacy"):
    src = docs / (name + ".md")
    title = escape(src.read_text(encoding="utf-8").splitlines()[0].removeprefix("# "))
    body = subprocess.check_output(
        ["pandoc", "-f", "gfm", "-t", "html5", "--no-highlight", "--wrap=none", src],
        text=True,
    )
    page = (
        template.split("<title>")[0]
        + f"<title>{title} · Sebastian Todo</title>\n<link rel="
        + template.split("<link rel=", 1)[1].split("<main>")[0]
        + '<main class="wrap body"><a href="./">← Inici</a>\n'
        + body
        + "</main>\n"
        + template.split("</main>")[1]
    )
    (docs / (name + ".html")).write_text(page, encoding="utf-8")
