"""Record a short animated tour of the dashboard into docs/img/dashboard-tour.gif.

Serves the local static build (dashboard/build) like scripts/screenshot_dashboard.py, visits the
main pages in Chromium, captures a frame at the top of each page and one after scrolling to its
charts, and assembles the frames with Pillow. Playwright and Pillow are dev-only extras:

    uv run --with playwright python -m playwright install chromium
    uv run --with playwright --with pillow python scripts/dashboard_gif.py
"""

from __future__ import annotations

import functools
import http.server
import io
import socketserver
import sys
import threading
from pathlib import Path

# (page, pixels to scroll for the second frame; 0 = one frame only)
TOUR = [
    ("", 520),
    ("top-buyers-suppliers", 420),
    ("competition", 420),
    ("non-competitive", 380),
    ("concentration", 420),
    ("regions", 420),
    ("pipeline-health", 420),
]
VIEWPORT = {"width": 1280, "height": 800}
OUT_WIDTH = 960
FRAME_MS = 1800
ROOT = Path(__file__).resolve().parents[1]
ERRORS = "text=/Error in (Query|Data Table|[A-Za-z ]*Chart)|Dataset is empty/"


def main() -> int:
    from PIL import Image  # type: ignore[import-not-found]  # optional extra
    from playwright.sync_api import sync_playwright  # type: ignore[import-not-found]

    build = ROOT / "dashboard" / "build"
    out = ROOT / "docs" / "img" / "dashboard-tour.gif"
    if not (build / "index.html").exists():
        print("dashboard/build is missing: run `make dashboard-build` first", file=sys.stderr)
        return 1
    frames: list[Image.Image] = []
    failed: list[str] = []
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(build))
    with socketserver.TCPServer(("127.0.0.1", 0), handler) as httpd:
        port = httpd.server_address[1]
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(viewport=VIEWPORT, color_scheme="light")
            for name, scroll in TOUR:
                page.goto(f"http://127.0.0.1:{port}/{name}", wait_until="networkidle")
                # Charts render after DuckDB-WASM answers the page's queries.
                page.wait_for_timeout(2500)
                if page.locator(ERRORS).count():
                    failed.append(name or "index")
                shots = [page.screenshot()]
                if scroll:
                    page.mouse.wheel(0, scroll)
                    page.wait_for_timeout(900)
                    shots.append(page.screenshot())
                for png in shots:
                    img = Image.open(io.BytesIO(png)).convert("RGB")
                    h = round(img.height * OUT_WIDTH / img.width)
                    frames.append(img.resize((OUT_WIDTH, h), Image.Resampling.LANCZOS))
                print(f"{name or 'index'}: {len(shots)} frame(s)")
            browser.close()
        httpd.shutdown()
    if failed:
        print(f"pages showing errors: {failed}", file=sys.stderr)
        return 1
    # One adaptive palette per frame keeps chart colours; the dashboard is mostly white, so the
    # file stays small without dithering.
    pal = [
        f.quantize(colors=128, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
        for f in frames
    ]
    pal[0].save(out, save_all=True, append_images=pal[1:], duration=FRAME_MS, loop=0, optimize=True)
    print(f"{out.relative_to(ROOT)}: {len(frames)} frames, {out.stat().st_size} bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
