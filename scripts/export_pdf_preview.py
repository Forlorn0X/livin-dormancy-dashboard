"""Export dashboard/livin_dormancy_dashboard.html to print-ready PDF and PNG previews.

Uses local Microsoft Edge or Google Chrome in headless mode (no external CDN needed)
and PyMuPDF to rasterize PDF pages into crisp preview PNGs.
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

    # 1. Export print-ready PDF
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

    # Remove stale pdf-page*.png before re-exporting
    for old_png in PREVIEW_DIR.glob("pdf-page*.png"):
        old_png.unlink()

    # 2. Rasterize every PDF page to PNG via PyMuPDF (2.2x zoom for crisp retina display)
    doc = pymupdf.open(PDF_PATH)
    for i, page in enumerate(doc):
        pix = page.get_pixmap(matrix=pymupdf.Matrix(2.2, 2.2), alpha=False)
        out_png = PREVIEW_DIR / f"pdf-page{i + 1}.png"
        pix.save(str(out_png))
        print(f"Exported PDF page preview: {out_png} ({pix.width}x{pix.height})")
    doc.close()

    # 3. Full-page Desktop HTML screenshot (1440px wide) + Mobile HTML screenshot (390px wide) via Playwright if installed, else Chrome
    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            b = p.chromium.launch(executable_path=str(browser), headless=True)
            # Desktop 1440px
            page = b.new_page(viewport={"width": 1440, "height": 900}, device_scale_factor=2)
            page.goto(file_url, wait_until="load")
            desktop_png = PREVIEW_DIR / "dashboard-desktop.png"
            page.screenshot(path=str(desktop_png), full_page=True)
            print(f"Exported desktop preview: {desktop_png}")

            # Above-the-fold desktop hero preview (1440x900) for README header
            hero_png = PREVIEW_DIR / "dashboard-hero.png"
            page.screenshot(path=str(hero_png), full_page=False)
            print(f"Exported hero preview: {hero_png}")

            # Mobile 390px
            mpage = b.new_page(viewport={"width": 390, "height": 844}, device_scale_factor=2)
            mpage.goto(file_url, wait_until="load")
            mobile_png = PREVIEW_DIR / "dashboard-mobile.png"
            mpage.screenshot(path=str(mobile_png), full_page=True)
            print(f"Exported mobile preview: {mobile_png}")
            b.close()
    except Exception as exc:
        print(f"Playwright screenshot fallback to Chrome CLI ({exc})")
        desktop_png = PREVIEW_DIR / "dashboard-desktop.png"
        subprocess.run(
            [
                str(browser),
                "--headless=new",
                "--disable-gpu",
                "--window-size=1440,2200",
                f"--screenshot={desktop_png}",
                file_url,
            ],
            check=True,
        )
        print(f"Exported desktop preview via Chrome CLI: {desktop_png}")


if __name__ == "__main__":
    main()
