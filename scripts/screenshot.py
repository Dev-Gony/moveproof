#!/usr/bin/env python3
"""Capture verification screenshots with headless Chromium (Playwright).

Usage:  python3 scripts/screenshot.py http://127.0.0.1:5057 docs/screenshots
The server must already be running with the demo case seeded (POST /demo).
"""
from __future__ import annotations

import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:5057"
OUT = Path(sys.argv[2] if len(sys.argv) > 2 else "docs/screenshots")
OUT.mkdir(parents=True, exist_ok=True)

SHOTS = [
    ("01-home-desktop.png", "/", 1280, 900, True),
    ("02-home-mobile.png", "/", 390, 844, True),
    ("03-case-overview.png", "/cases/demo", 1280, 900, True),
    ("04-ledger-desktop.png", "/cases/demo/ledger", 1280, 900, True),
    ("05-claims-desktop.png", "/cases/demo/claims", 1280, 900, True),
    ("06-letter-desktop.png", "/cases/demo/letter", 1280, 900, True),
    ("07-trace-desktop.png", "/cases/demo/trace", 1280, 900, True),
    ("08-claims-mobile.png", "/cases/demo/claims", 390, 844, True),
    ("09-ledger-mobile.png", "/cases/demo/ledger", 390, 844, True),
]


def main() -> None:
    errors: list[str] = []
    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--no-sandbox"])
        for name, path, w, h, full in SHOTS:
            page = browser.new_page(viewport={"width": w, "height": h}, device_scale_factor=1)
            page.on("console", lambda m, n=name: errors.append(f"{n}: console.{m.type}: {m.text}") if m.type == "error" else None)
            page.on("pageerror", lambda e, n=name: errors.append(f"{n}: pageerror: {e}"))
            page.goto(BASE + path, wait_until="networkidle")
            if full:
                # Force lazy-loaded frame thumbnails below the fold to load before capture.
                page.evaluate(
                    "async () => { const h = document.body.scrollHeight; for (let y = 0; y < h; y += 500) { window.scrollTo(0, y); await new Promise(r => setTimeout(r, 40)); } window.scrollTo(0, 0); }"
                )
                page.wait_for_load_state("networkidle")
            page.screenshot(path=str(OUT / name), full_page=full)
            page.close()
        browser.close()
    for e in errors:
        print("ERR", e)
    print("saved", len(SHOTS), "screenshots to", OUT.resolve())


if __name__ == "__main__":
    main()
