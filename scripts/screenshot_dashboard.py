"""Screenshot every dashboard page from a local static build into docs/img/.

Serves dashboard/build with Python's http.server and drives Chromium with Playwright, which is
not a project dependency (dev-only, large browser download):

    uv run --with playwright python -m playwright install chromium
    uv run --with playwright python scripts/screenshot_dashboard.py
"""

from __future__ import annotations

import functools
import http.server
import socketserver
import sys
import threading
from pathlib import Path

PAGES = [
    "",
    "top-buyers-suppliers",
    "competition",
    "non-competitive",
    "savings",
    "concentration",
    "regions",
    "dependence",
    "pipeline-health",
    "about",
]
ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    from playwright.sync_api import sync_playwright  # type: ignore[import-not-found]  # optional

    build = ROOT / "dashboard" / "build"
    out = ROOT / "docs" / "img"
    out.mkdir(parents=True, exist_ok=True)
    if not (build / "index.html").exists():
        print("dashboard/build is missing: run `make dashboard-build` first", file=sys.stderr)
        return 1
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(build))
    with socketserver.TCPServer(("127.0.0.1", 0), handler) as httpd:
        port = httpd.server_address[1]
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(viewport={"width": 1400, "height": 900}, color_scheme="light")
            failed = []
            for name in PAGES:
                page.goto(f"http://127.0.0.1:{port}/{name}", wait_until="networkidle")
                # Charts render after DuckDB-WASM answers the page's queries.
                page.wait_for_timeout(2500)
                errors = page.locator(
                    "text=/Error in (Query|Data Table|[A-Za-z ]*Chart)|Dataset is empty/"
                ).count()
                file = out / f"dashboard-{name or 'index'}.png"
                page.screenshot(path=str(file), full_page=True)
                print(f"{file.relative_to(ROOT)} errors_on_page={errors}")
                if errors:
                    failed.append(name or "index")
            browser.close()
        httpd.shutdown()
    if failed:
        print(f"pages showing errors: {failed}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
