"""Build the GitHub Pages version of the landing page.

The page is hosted on GitHub Pages while the chat widget talks to the backend on Azure: the
"embed on any website" use case, demonstrated live on a different site from the backend.

Usage: python scripts/build_pages.py https://your-app.azurecontainerapps.io [output_dir]
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "app" / "static" / "index.html"


def build_page(html: str, backend_url: str) -> str:
    backend = backend_url.strip().rstrip("/")
    if not backend.startswith("https://"):
        raise ValueError("Backend URL must start with https://")
    replacements = {
        '<script src="/widget.js" defer': (
            f'<script src="{backend}/widget.js" defer data-api="{backend}"'
        ),
        'href="/console"': f'href="{backend}/console"',
        'href="/docs"': f'href="{backend}/docs"',
        'href="/"': 'href="./"',  # Pages serves under /<repo>/, so the home link must be relative
    }
    for old, new in replacements.items():
        if old not in html:
            raise ValueError(f"Expected to find {old!r} in the landing page")
        html = html.replace(old, new)
    return html


def main() -> int:
    if len(sys.argv) < 2 or not sys.argv[1].strip():
        print("Usage: python scripts/build_pages.py <backend-url> [output_dir]")
        print("Set the AZURE_APP_URL repository variable for the Pages workflow.")
        return 1
    out = Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / "_site"
    out.mkdir(parents=True, exist_ok=True)
    (out / "index.html").write_text(
        build_page(SOURCE.read_text(encoding="utf-8"), sys.argv[1]), encoding="utf-8"
    )
    print(f"Wrote {out / 'index.html'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
