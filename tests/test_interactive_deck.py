"""Playwright end-to-end behavioral tests for the interactive Deck Mode dashboard.

Opens the real generated dashboard/livin_dormancy_dashboard.html in local headless
Chrome/Edge and verifies user-observable interactions, keyboard navigation, item
pinning, sources panel, cost scenario switching, Full View / print parity, zero
console/page errors, and zero horizontal overflow on desktop (1440px) & mobile (390px).
"""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Iterator

import pytest

playwright_sync = pytest.importorskip("playwright.sync_api")

ROOT = Path(__file__).resolve().parent.parent
DASHBOARD_HTML = ROOT / "dashboard" / "livin_dormancy_dashboard.html"

ALL_EXHIBIT_IDS = [
    "exhibit-funnel",
    "exhibit-layers",
    "exhibit-severity",
    "exhibit-cost",
    "exhibit-roadmap",
]


def _find_browser() -> Path | None:
    candidates = [
        Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
        Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
        Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
    ]
    for path in candidates:
        if path.exists():
            return path
    for cmd in ("chrome", "google-chrome", "msedge", "chromium", "chromium-browser"):
        found = shutil.which(cmd)
        if found:
            return Path(found)
    return None


@pytest.fixture(scope="module")
def browser():
    if not DASHBOARD_HTML.exists():
        pytest.fail(f"Generated dashboard not found: {DASHBOARD_HTML}. Run `python build.py` first.")
    exe = _find_browser()
    with playwright_sync.sync_playwright() as p:
        launch_kwargs = {"headless": True}
        if exe is not None:
            launch_kwargs["executable_path"] = str(exe)
        b = p.chromium.launch(**launch_kwargs)
        yield b
        b.close()


@pytest.fixture()
def deck_page(browser) -> Iterator[tuple]:
    """Open the dashboard at desktop 1440x900 and assert zero console/page errors on teardown."""
    page = browser.new_page(viewport={"width": 1440, "height": 900})
    page.set_default_timeout(4000)
    console_errors: list[str] = []
    page_errors: list[str] = []
    page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)
    page.on("pageerror", lambda err: page_errors.append(str(err)))
    page.goto(DASHBOARD_HTML.resolve().as_uri(), wait_until="load")
    yield page, console_errors, page_errors
    page.close()
    assert console_errors == [], f"Unexpected console errors: {console_errors}"
    assert page_errors == [], f"Unexpected uncaught page errors: {page_errors}"


def test_opens_in_deck_mode_on_exhibit_01(deck_page) -> None:
    page, _, _ = deck_page
    assert page.locator("#deck-counter").inner_text().strip() == "1 / 5"
    assert page.locator("#btn-view-full").is_visible()
    assert page.locator("#btn-view-full").get_attribute("aria-pressed") == "false"

    # Full-viewport split layout: zero top masthead/KPI ribbon clutter in interactive mode
    assert not page.locator(".masthead").is_visible()
    assert not page.locator("#sec-kpis").is_visible()
    vp = page.evaluate("() => ({ sh: document.documentElement.scrollHeight, ih: window.innerHeight })")
    assert vp["sh"] <= vp["ih"] + 2, f"Interactive desktop view should fit cleanly in 100vh: {vp}"

    assert page.locator("#exhibit-funnel").is_visible()
    for hidden_id in ALL_EXHIBIT_IDS[1:]:
        assert not page.locator(f"#{hidden_id}").is_visible(), f"{hidden_id} should be hidden on slide 0"

    assert page.locator("#deck-side-panel").is_visible()
    assert page.locator("#tab-panel-info").get_attribute("aria-selected") == "true"
    assert page.locator("#tab-panel-sources").get_attribute("aria-selected") == "false"
    # All 5 core headline KPIs remain immediately readable in the right rail on initial load
    rail_text = page.locator("#deck-side-panel").inner_text()
    for anchor in ("30.7M", "18.5M", "12.2M", "39.7%", "Rp1.86T"):
        assert anchor in rail_text, f"Missing headline metric {anchor!r} in right rail on slide 0"


def test_stage_arrows_advance_and_wrap_through_all_five_exhibits(deck_page) -> None:
    page, _, _ = deck_page
    next_btn = page.locator("#btn-next-stage")
    prev_btn = page.locator("#btn-prev-stage")

    assert "Next chart" in (next_btn.get_attribute("aria-label") or "")
    assert "02 Layers" in (next_btn.get_attribute("aria-label") or "")

    expected_sequence = [
        ("2 / 5", "exhibit-layers", "03 Causes"),
        ("3 / 5", "exhibit-severity", "04 Rp1.86T Loss"),
        ("4 / 5", "exhibit-cost", "05 Roadmap"),
        ("5 / 5", "exhibit-roadmap", "01 Funnel"),
        ("1 / 5", "exhibit-funnel", "02 Layers"),
    ]
    for counter_text, visible_id, next_label_hint in expected_sequence:
        next_btn.click()
        assert page.locator("#deck-counter").inner_text().strip() == counter_text
        assert page.locator(f"#{visible_id}").is_visible()
        for other_id in ALL_EXHIBIT_IDS:
            if other_id != visible_id:
                assert not page.locator(f"#{other_id}").is_visible()
        assert next_label_hint in (next_btn.get_attribute("aria-label") or "")

    prev_btn.click()
    assert page.locator("#deck-counter").inner_text().strip() == "5 / 5"
    assert page.locator("#exhibit-roadmap").is_visible()


def test_exhibit_tab_item_pinning_reset_and_sources_panel(deck_page) -> None:
    page, _, _ = deck_page
    tab_causes = page.locator('[data-slide="2"]')
    tab_causes.click()

    assert page.locator("#deck-counter").inner_text().strip() == "3 / 5"
    assert page.locator("#exhibit-severity").is_visible()
    assert tab_causes.get_attribute("aria-selected") == "true"

    # Pin C1 bar details in the side panel
    c1_bar = page.locator('[data-item-id="C1"]')
    c1_bar.click()

    panel = page.locator("#deck-side-panel")
    panel_text = panel.inner_text()
    assert "9.8 / 10" in panel_text
    assert "115" in panel_text
    assert "Every time I want to log in" in panel_text
    assert "REV-590" in panel_text
    assert page.locator("#btn-reset-item").is_visible()
    assert c1_bar.get_attribute("aria-pressed") == "true"

    # Reset back to exhibit summary
    page.locator("#btn-reset-item").click()
    assert not page.locator("#btn-reset-item").is_visible()
    assert c1_bar.get_attribute("aria-pressed") == "false"

    # Re-pin C1 and verify switching to Sources & Basis renders all provenance pills and caveats
    c1_bar.click()
    page.locator("#tab-panel-sources").click()
    assert page.locator("#tab-panel-sources").get_attribute("aria-selected") == "true"
    sources_text = panel.inner_text()
    for badge in ("Official", "External", "Derived", "Team Est."):
        assert badge.lower() in sources_text.lower(), f"Missing provenance badge {badge!r} in Sources panel"
    assert "Caveat" in sources_text or "Limitation" in sources_text or "Play Store" in sources_text


def test_keyboard_arrow_navigation_and_cost_scenarios(deck_page) -> None:
    page, _, _ = deck_page
    page.locator('[data-slide="2"]').click()
    page.locator('[data-item-id="C1"]').click()
    assert page.locator("#btn-reset-item").is_visible()

    # ArrowRight moves to Exhibit 04 and clears previous selection
    page.keyboard.press("ArrowRight")
    assert page.locator("#deck-counter").inner_text().strip() == "4 / 5"
    assert page.locator("#exhibit-cost").is_visible()
    assert not page.locator("#btn-reset-item").is_visible()

    # Bear / Bull / Base scenario updates visible cost totals
    page.locator('.seg-btn[data-sc="bear"]').click()
    assert "Rp0.90T" in page.locator("#td-tot-val").inner_text()
    assert "Rp0.90T" in (page.locator("#lbl-tot").text_content() or "")

    page.locator('.seg-btn[data-sc="bull"]').click()
    assert "Rp3.24T" in page.locator("#td-tot-val").inner_text()
    assert "Rp3.24T" in (page.locator("#lbl-tot").text_content() or "")

    page.locator('.seg-btn[data-sc="base"]').click()
    assert "Rp1.86T" in page.locator("#td-tot-val").inner_text()

    # Pin a cost channel in the side panel
    page.locator('[data-item-id="cost-casa"]').click()
    panel_text = page.locator("#deck-side-panel").inner_text()
    assert "1.37T" in panel_text
    assert "4.93%" in panel_text

    # ArrowLeft moves back to Exhibit 03
    page.keyboard.press("ArrowLeft")
    assert page.locator("#deck-counter").inner_text().strip() == "3 / 5"
    assert page.locator("#exhibit-severity").is_visible()


def test_item_pinning_across_funnel_layers_and_roadmap(deck_page) -> None:
    page, _, _ = deck_page

    # Exhibit 01 Funnel
    page.locator('[data-item-id="funnel-ar24"]').click()
    assert "14.874M" in page.locator("#deck-side-panel").inner_text()
    assert page.locator("#btn-reset-item").is_visible()

    # Exhibit 02 Layers (layer card + direct donut arc hit-testing)
    page.locator('[data-slide="1"]').click()
    page.locator('[data-item-id="L1"]').click()
    l1_text = page.locator("#deck-side-panel").inner_text()
    assert "55.0%" in l1_text
    assert "170" in l1_text
    # Direct click on Layer 3 donut arc pins Layer 3 cleanly
    page.locator('.donut-seg[data-layer-arc="L3"]').click()
    l3_text = page.locator("#deck-side-panel").inner_text()
    assert "Layer 3" in l3_text
    assert "16.8%" in l3_text

    # Exhibit 05 Roadmap (table row + synced Gantt bar click)
    page.locator('[data-slide="4"]').click()
    page.locator('[data-gantt-phase="P0"]').click()
    p0_text = page.locator("#deck-side-panel").inner_text()
    assert "Fix the Gate" in p0_text
    assert "Rp85B" in p0_text


def test_hover_animations_and_cross_chart_sync_across_all_five_exhibits(deck_page) -> None:
    page, _, _ = deck_page

    # Slide 01 Funnel: hovering a 3D funnel tier reveals the blueprint telemetry tooltip
    page.locator('[data-item-id="funnel-mau"]').hover()
    assert page.locator("#tooltip").evaluate("el => el.classList.contains('is-visible')")

    # Slide 02 Donut: hovering Layer 2 card pops L2 donut wedge and previews 28.2% in the donut center
    page.locator('[data-slide="1"]').click()
    page.locator('.layer-item[data-item-id="L2"]').hover()
    assert page.locator("#donut-center-val").text_content() == "28.2%"
    assert page.locator('.donut-seg[data-layer-arc="L2"]').evaluate("el => el.classList.contains('is-hovered')")

    # Slide 03 Severity: hovering C4 reveals tooltip and bar drop-guide
    page.locator('[data-slide="2"]').click()
    page.locator('[data-item-id="C4"]').hover()
    assert page.locator("#tooltip").evaluate("el => el.classList.contains('is-visible')")

    # Slide 04 Waterfall: hovering CASA column sync-highlights the paired formula table row
    page.locator('[data-slide="3"]').click()
    page.locator('[data-item-id="cost-casa"]').hover()
    assert page.locator('[data-cost-row="cost-casa"]').evaluate("el => el.classList.contains('is-hovered')")

    # Slide 05 Roadmap Gantt: hovering P1 Gantt bar sync-highlights the paired P1 roadmap rows
    page.locator('[data-slide="4"]').click()
    page.locator('[data-gantt-phase="P1"]').hover()
    assert page.locator('.roadmap-phase-group[data-item-id="P1"]').evaluate("el => el.classList.contains('is-hovered')")


def test_full_view_toggle_and_print_parity(deck_page) -> None:
    page, _, _ = deck_page

    # Switch to Full View: all 5 exhibits + masthead + KPI ribbon visible, deck chrome hidden
    page.locator("#btn-view-full").click()
    assert page.locator("#btn-view-full-top").get_attribute("aria-pressed") == "true"
    assert page.locator("#btn-view-deck").get_attribute("aria-pressed") == "false"
    assert page.locator(".masthead").is_visible()
    assert page.locator("#sec-kpis").is_visible()
    for ex_id in ALL_EXHIBIT_IDS:
        assert page.locator(f"#{ex_id}").is_visible(), f"{ex_id} should be visible in Full View"
    assert not page.locator("#deck-side-panel").is_visible()
    assert not page.locator("#btn-next-stage").is_visible()

    # Switch back to Interactive split view
    page.locator("#btn-view-deck").click()
    assert page.locator("#deck-side-panel").is_visible()
    assert not page.locator(".masthead").is_visible()
    assert page.locator("#exhibit-funnel").is_visible()
    assert not page.locator("#exhibit-layers").is_visible()

    # Print media parity: forces all 5 exhibits + KPIs visible and hides deck chrome even from Deck Mode
    page.emulate_media(media="print")
    assert page.locator(".masthead").is_visible()
    assert page.locator("#sec-kpis").is_visible()
    for ex_id in ALL_EXHIBIT_IDS:
        assert page.locator(f"#{ex_id}").is_visible(), f"{ex_id} must be visible in @media print"
    assert not page.locator("#deck-side-panel").is_visible()
    assert not page.locator("#btn-next-stage").is_visible()
    assert not page.locator(".plane-bottom").is_visible()


@pytest.mark.parametrize("viewport", [{"width": 1440, "height": 900}, {"width": 390, "height": 844}])
def test_zero_horizontal_overflow_desktop_and_mobile(browser, viewport: dict[str, int]) -> None:
    page = browser.new_page(viewport=viewport)
    page.set_default_timeout(4000)
    console_errors: list[str] = []
    page_errors: list[str] = []
    page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)
    page.on("pageerror", lambda err: page_errors.append(str(err)))
    page.goto(DASHBOARD_HTML.resolve().as_uri(), wait_until="load")

    try:
        # Check every slide in Deck Mode
        for slide_idx in range(5):
            page.locator(f'[data-slide="{slide_idx}"]').click()
            metrics = page.evaluate(
                """() => {
                  const stage = document.querySelector('.deck-stage-shell');
                  return {
                    scrollW: document.documentElement.scrollWidth,
                    innerW: window.innerWidth,
                    stageScrollH: stage ? stage.scrollHeight : 0,
                    stageClientH: stage ? stage.clientHeight : 0
                  };
                }"""
            )
            assert metrics["scrollW"] <= metrics["innerW"] + 1, (
                f"Horizontal overflow at {viewport['width']}px on slide {slide_idx}: {metrics}"
            )
            if viewport["width"] >= 1440:
                assert metrics["stageScrollH"] <= metrics["stageClientH"] + 2, (
                    f"Desktop stage vertical clipping on slide {slide_idx}: {metrics}"
                )

        # Verify interactive top controls fit within viewport with zero clipping
        for sel in ("#btn-view-full", ".btn-print-inline"):
            box = page.locator(sel).bounding_box()
            assert box is not None, f"Interactive control {sel} should be visible at {viewport['width']}px"
            assert box["x"] >= 0 and box["x"] + box["width"] <= viewport["width"] + 1, (
                f"Interactive control {sel} clipped at {viewport['width']}px: {box}"
            )

        # Check Full View topbar + overflow as well
        page.locator("#btn-view-full").click()
        for sel in ("#btn-view-deck", "#btn-view-full-top", ".btn-print"):
            box = page.locator(sel).bounding_box()
            assert box is not None, f"Full-view topbar control {sel} should be visible at {viewport['width']}px"
            assert box["x"] >= 0 and box["x"] + box["width"] <= viewport["width"] + 1, (
                f"Full-view topbar control {sel} clipped at {viewport['width']}px: {box}"
            )
        metrics_full = page.evaluate(
            "() => ({ scrollW: document.documentElement.scrollWidth, innerW: window.innerWidth })"
        )
        assert metrics_full["scrollW"] <= metrics_full["innerW"] + 1, (
            f"Horizontal overflow at {viewport['width']}px in Full View: {metrics_full}"
        )
    finally:
        page.close()

    assert console_errors == [], f"Unexpected console errors: {console_errors}"
    assert page_errors == [], f"Unexpected uncaught page errors: {page_errors}"
