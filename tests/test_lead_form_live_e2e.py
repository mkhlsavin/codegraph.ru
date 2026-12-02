"""Local browser E2E coverage for the public CodeGraph lead form."""

from __future__ import annotations

from collections.abc import Generator
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

import pytest

pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect, sync_playwright  # noqa: E402

LANDING_ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def site_url() -> Generator[str, None, None]:
    """Serve the landing page on an ephemeral local port."""
    handler = partial(SimpleHTTPRequestHandler, directory=str(LANDING_ROOT))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()
        thread.join(timeout=5)


def test_local_lead_form_reaches_success_with_synthetic_api_response(
    site_url: str,
) -> None:
    """Submit synthetic data and intercept the API response before it reaches a service."""
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1365, "height": 900})
        page.route("https://**/*", lambda route: route.abort())
        page.add_init_script(
            """window.fetch = async (url, options = {}) => {
                if (url !== 'http://localhost:8001/api/v1/leads') {
                    throw new Error('Unexpected external fetch blocked by local E2E');
                }
                window.__submittedLead = JSON.parse(options.body);
                return {
                    ok: true,
                    status: 201,
                    clone: () => ({ json: async () => ({ id: 'synthetic-lead-1' }) }),
                };
            };"""
        )
        try:
            page.goto(f"{site_url}/#demo", wait_until="domcontentloaded")

            expect(page.locator("#demo-form")).to_be_visible()
            page.locator("#name").fill("CodeGraph Synthetic E2E")
            page.locator("#email").fill("lead-e2e@example.test")
            page.locator("#company").fill("Synthetic Company")
            page.locator("#buyer-role").select_option("cto")
            page.locator("#initiative-task").select_option("quality")
            page.locator("#team-size").evaluate("""(el) => {
                el.value = '80-149';
                el.dispatchEvent(new Event('input', { bubbles: true }));
                el.dispatchEvent(new Event('change', { bubbles: true }));
            }""")
            page.locator("#consent").check()
            assert page.locator("#demo-form").evaluate("form => form.checkValidity()")

            page.locator("#demo-submit-btn").click()
            expect(page.locator("#demo-status")).to_contain_text("Заявка отправлена")
            submitted = page.evaluate("window.__submittedLead")
            assert submitted["email"] == "lead-e2e@example.test"
            assert submitted["team_size"] == "80-149"
            assert submitted["consent"] is True
        finally:
            browser.close()
