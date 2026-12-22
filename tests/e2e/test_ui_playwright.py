"""Playwright browser checks for the FIRELINE UI.

Run against a live backend and frontend dev server:

    FIRELINE_E2E_URL=http://127.0.0.1:5173 .venv/bin/python -m pytest tests/e2e -q

The browser binary must be installed first:
    .venv/bin/playwright install chromium
"""

from __future__ import annotations

import os
from urllib.request import urlopen

import pytest

sync_api = pytest.importorskip("playwright.sync_api")
Error = sync_api.Error
expect = sync_api.expect

BASE_URL = os.environ.get("FIRELINE_E2E_URL", "http://127.0.0.1:5173").rstrip("/")

PAGES = [
    ("/", "Mission Control"),
    ("/terrain", "Interactive Terrain Intelligence"),
    ("/predictive", "Predictive Intelligence"),
    ("/blackout", "THE BLACKOUT Command Center"),
    ("/containment", "Containment Operations"),
    ("/simulation", "Simulation Lab"),
    ("/strategies", "Strategy Benchmarking"),
    ("/adaption", "Adaption AI Lab"),
    ("/evaluation", "Evaluation Center"),
    ("/reports", "Technical Reports"),
]

ERROR_MARKERS = (
    "Could not load",
    "Failed to load",
    "Backend unreachable",
    "Unable to reach",
    "Unexpected error",
)


def _server_ready() -> bool:
    try:
        with urlopen(BASE_URL + "/", timeout=3) as response:  # noqa: S310 - local http URL
            return int(response.status) == 200
    except Exception:
        return False


@pytest.fixture(scope="module")
def browser():
    if not _server_ready():
        pytest.skip(f"frontend dev server is not reachable at {BASE_URL}")
    try:
        instance = sync_api.sync_playwright().start()
        launched = instance.chromium.launch(headless=True)
    except Error as exc:  # pragma: no cover - depends on local browser installation
        pytest.skip(f"Playwright Chromium is not installed: {exc}")
    yield launched
    launched.close()
    instance.stop()


@pytest.fixture()
def page(browser):
    context = browser.new_context(viewport={"width": 1440, "height": 1000})
    page = context.new_page()
    issues: dict[str, list[str]] = {"console": [], "pageerror": [], "http": []}
    page.on(
        "console",
        lambda message: issues["console"].append(message.text) if message.type == "error" else None,
    )
    page.on("pageerror", lambda exc: issues["pageerror"].append(str(exc)))
    page.on(
        "response",
        lambda response: issues["http"].append(f"{response.status} {response.url}")
        if response.status >= 400 and "/api/" in response.url
        else None,
    )
    page.issues = issues  # type: ignore[attr-defined]
    yield page
    context.close()


@pytest.fixture()
def mobile_page(browser):
    context = browser.new_context(
        viewport={"width": 390, "height": 844},
        device_scale_factor=1,
        is_mobile=True,
        has_touch=True,
    )
    page = context.new_page()
    issues: dict[str, list[str]] = {"console": [], "pageerror": [], "http": []}
    page.on(
        "console",
        lambda message: issues["console"].append(message.text) if message.type == "error" else None,
    )
    page.on("pageerror", lambda exc: issues["pageerror"].append(str(exc)))
    page.on(
        "response",
        lambda response: issues["http"].append(f"{response.status} {response.url}")
        if response.status >= 400 and "/api/" in response.url
        else None,
    )
    page.issues = issues  # type: ignore[attr-defined]
    yield page
    context.close()


@pytest.mark.parametrize(("path", "heading"), PAGES)
def test_page_renders_without_errors(page, path: str, heading: str) -> None:
    page.goto(BASE_URL + path, wait_until="domcontentloaded")
    expect(page.get_by_role("heading", name=heading, exact=False).first).to_be_visible(
        timeout=40000
    )
    # Wait until initial loading placeholders have cleared.
    expect(page.get_by_text("Loading", exact=False)).to_have_count(0, timeout=40000)
    main_text = page.locator("main").inner_text()
    assert len(main_text.strip()) > 80, f"page {path} rendered almost no content"
    for marker in ERROR_MARKERS:
        assert marker not in main_text, f"error state '{marker}' on {path}"
    for url in page.issues["http"]:  # type: ignore[attr-defined]
        pytest.fail(f"failed API request on {path}: {url}")
    assert not page.issues["pageerror"], page.issues["pageerror"]  # type: ignore[attr-defined]

    if path in {"/terrain", "/blackout"}:
        expect(page.locator("canvas").first).to_be_visible(timeout=40000)


@pytest.mark.parametrize(("path", "heading"), PAGES)
def test_mobile_page_has_no_global_overflow_or_errors(mobile_page, path: str, heading: str) -> None:
    mobile_page.goto(BASE_URL + path, wait_until="domcontentloaded")
    expect(mobile_page.get_by_role("heading", name=heading, exact=False).first).to_be_visible(
        timeout=40000
    )
    expect(mobile_page.get_by_text("Loading", exact=False)).to_have_count(0, timeout=40000)
    dimensions = mobile_page.evaluate(
        "() => ({scrollWidth: document.documentElement.scrollWidth, "
        "clientWidth: document.documentElement.clientWidth})"
    )
    assert dimensions["scrollWidth"] <= dimensions["clientWidth"] + 2, (path, dimensions)
    main_text = mobile_page.locator("main").inner_text()
    for marker in ERROR_MARKERS:
        assert marker not in main_text, f"mobile error state '{marker}' on {path}"
    assert not mobile_page.issues["http"], mobile_page.issues["http"]  # type: ignore[attr-defined]
    assert not mobile_page.issues["pageerror"], mobile_page.issues["pageerror"]  # type: ignore[attr-defined]


def test_mission_control_shows_scenarios_and_metrics(page) -> None:
    page.goto(BASE_URL + "/", wait_until="domcontentloaded")
    expect(page.get_by_role("heading", name="Mission Control", exact=False).first).to_be_visible(
        timeout=40000
    )
    expect(page.get_by_text("Loading", exact=False)).to_have_count(0, timeout=40000)
    main_text = page.locator("main").inner_text()
    assert "CAL01" in main_text
    assert "Synthetic benchmark only" in page.locator("body").inner_text()


def test_adaptive_strategy_and_adaption_truthfulness(page) -> None:
    page.goto(BASE_URL + "/strategies", wait_until="domcontentloaded")
    expect(page.get_by_text("Strategy metrics", exact=False).first).to_be_visible(timeout=40000)
    expect(page.get_by_role("button", name="Wind-shift perturbation")).to_be_visible()
    page.get_by_role("button", name="Wind-shift perturbation").click()
    expect(page.get_by_text("Wind shift", exact=False).first).to_be_visible(timeout=40000)
    for url in page.issues["http"]:  # type: ignore[attr-defined]
        pytest.fail(f"failed API request on /strategies: {url}")

    page.goto(BASE_URL + "/adaption", wait_until="domcontentloaded")
    expect(page.get_by_role("heading", name="Adaption AI Lab", exact=False).first).to_be_visible(
        timeout=40000
    )
    expect(page.get_by_text("Loading", exact=False)).to_have_count(0, timeout=40000)
    body = page.locator("main").inner_text()
    assert (
        "Adaption AI integration is blocked" in body or "Adaption AI experiments recorded" in body
    )
    assert "never fabricates" in body


def test_evaluation_center_and_reports_load(page) -> None:
    page.goto(BASE_URL + "/evaluation", wait_until="domcontentloaded")
    expect(page.get_by_text("Verification checks", exact=False).first).to_be_visible(timeout=60000)
    expect(page.get_by_text("Model validation", exact=False).first).to_be_visible(timeout=60000)
    expect(page.get_by_role("button", name="Build submission package")).to_be_visible()
    evaluation_text = page.locator("main").inner_text()
    assert "Core checks passing" in evaluation_text
    assert "provisional" in evaluation_text.lower()

    page.goto(BASE_URL + "/reports", wait_until="domcontentloaded")
    content = page.get_by_test_id("report-content")
    expect(content).to_be_visible(timeout=40000)
    expect(content.get_by_text("FIRELINE", exact=False).first).to_be_visible(timeout=40000)
    assert len(content.inner_text().strip()) > 300
    documents = page.locator("button[aria-current='page']")
    expect(documents.first).to_be_visible()


def test_simulation_lab_runs_short_experiment(page) -> None:
    page.goto(BASE_URL + "/simulation", wait_until="domcontentloaded")
    expect(page.get_by_role("heading", name="Simulation Lab", exact=False).first).to_be_visible(
        timeout=40000
    )
    expect(page.get_by_text("Loading", exact=False)).to_have_count(0, timeout=40000)
    page.get_by_label("Horizon").select_option("6")
    page.get_by_test_id("run-experiment").click()
    expect(page.locator("main").get_by_text("completed", exact=True)).to_be_visible(timeout=90000)
    for url in page.issues["http"]:  # type: ignore[attr-defined]
        pytest.fail(f"failed API request on /simulation: {url}")
    assert not page.issues["pageerror"], page.issues["pageerror"]  # type: ignore[attr-defined]
