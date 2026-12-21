"""Export dashboard/livin_dormancy_dashboard.html to print-ready PDF and PNG previews.

Captures:
- 4-page 16:10 widescreen executive PDF + rasterized pdf-page1..4.png
- Interactive Deck Mode desktop hero (Slide 01 settled), Slide 03 with C1 pinned,
  Slide 04 with Sources & Basis open, 390px Mobile Deck Mode, and Full View desktop overview.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pymupdf

ROOT = Path(__file__).resolve().parent.parent
HTML_PATH = ROOT / "dashboard" / "livin_dormancy_dashboard.html"
PDF_PATH = ROOT / "dashboard" / "livin_dormancy_dashboard.pdf"
PREVIEW_DIR = ROOT / "dashboard" / "preview"


def _find_browser() -> Path:
    candidates = [
        Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
        Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
        Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
    ]
    for path in candidates:
        if path.exists():
            return path
    for cmd in ("chrome", "google-chrome", "msedge", "chromium"):
        found = shutil.which(cmd)
        if found:
            return Path(found)
    raise RuntimeError("No headless Chrome/Edge browser found for PDF/PNG export.")


def main() -> None:
    browser = _find_browser()
    PREVIEW_DIR.mkdir(parents=True, exist_ok=True)
    file_url = HTML_PATH.resolve().as_uri()

    # 1. Export print-ready 4-page PDF
    subprocess.run(
        [
            str(browser),
            "--headless=new",
            "--disable-gpu",
            "--no-pdf-header-footer",
            f"--print-to-pdf={PDF_PATH}",
            file_url,
        ],
        check=True,
    )
    print(f"Exported PDF: {PDF_PATH} ({PDF_PATH.stat().st_size:,} bytes)")

    for old_png in PREVIEW_DIR.glob("pdf-page*.png"):
        old_png.unlink()

    # 2. Rasterize every PDF page to PNG via PyMuPDF
    doc = pymupdf.open(PDF_PATH)
    for i, page in enumerate(doc):
        pix = page.get_pixmap(matrix=pymupdf.Matrix(2.2, 2.2), alpha=False)
        out_png = PREVIEW_DIR / f"pdf-page{i + 1}.png"
        pix.save(str(out_png))
        print(f"Exported PDF page preview: {out_png} ({pix.width}x{pix.height})")
    doc.close()

    # 3. Interactive Deck Mode + Full View + Mobile PNG captures via Playwright
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=str(browser), headless=True)

        # Desktop 1440x900 — Interactive Deck Mode (Slide 01 settled)
        page = b.new_page(viewport={"width": 1440, "height": 900}, device_scale_factor=2)
        page.goto(file_url, wait_until="load")
        page.wait_for_timeout(850)
        hero_png = PREVIEW_DIR / "dashboard-hero.png"
        page.screenshot(path=str(hero_png), full_page=False)
        print(f"Exported Deck hero preview: {hero_png}")

        # Interactive Deck Mode — Slide 02 Blueprint Donut with hover state on Layer 2
        page.locator('[data-slide="1"]').click()
        page.wait_for_timeout(700)
        layers_png = PREVIEW_DIR / "deck-layers.png"
        page.screenshot(path=str(layers_png), full_page=False)
        print(f"Exported Deck Layers preview: {layers_png}")

        # Interactive Deck Mode — Slide 03 Causes with C1 pinned
        page.locator('[data-slide="2"]').click()
        page.wait_for_timeout(850)
        page.locator('[data-item-id="C1"]').click()
        page.wait_for_timeout(200)
        causes_png = PREVIEW_DIR / "deck-causes-pinned.png"
        page.screenshot(path=str(causes_png), full_page=False)
        print(f"Exported Deck C1-pinned preview: {causes_png}")

        # Interactive Deck Mode — Slide 04 Rp1.86T Waterfall with Sources & Basis tab open
        page.locator("#btn-next-stage").click()
        page.wait_for_timeout(650)
        page.locator("#tab-panel-sources").click()
        page.wait_for_timeout(200)
        sources_png = PREVIEW_DIR / "deck-sources.png"
        page.screenshot(path=str(sources_png), full_page=True)
        print(f"Exported Deck Sources preview: {sources_png}")

        # Interactive Deck Mode — Slide 05 Roadmap Gantt
        page.locator("#btn-next-stage").click()
        page.wait_for_timeout(650)
        page.locator("#tab-panel-info").click()
        page.wait_for_timeout(200)
        roadmap_png = PREVIEW_DIR / "deck-roadmap.png"
        page.screenshot(path=str(roadmap_png), full_page=False)
        print(f"Exported Deck Roadmap preview: {roadmap_png}")

        # Desktop Full View — All 5 exhibits stacked
        page.locator("#btn-view-full").click()
        page.wait_for_timeout(300)
        desktop_png = PREVIEW_DIR / "dashboard-desktop.png"
        page.screenshot(path=str(desktop_png), full_page=True)
        print(f"Exported Full View desktop preview: {desktop_png}")

        # Mobile 390px — Interactive Deck Mode
        mpage = b.new_page(viewport={"width": 390, "height": 844}, device_scale_factor=2)
        mpage.goto(file_url, wait_until="load")
        mpage.wait_for_timeout(850)
        mobile_png = PREVIEW_DIR / "dashboard-mobile.png"
        mpage.screenshot(path=str(mobile_png), full_page=True)
        print(f"Exported Mobile Deck preview: {mobile_png}")

        b.close()


if __name__ == "__main__":
    main()
