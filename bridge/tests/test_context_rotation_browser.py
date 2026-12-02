"""Exercise the real Cockpit settings in Chromium and WebKit with local fixtures."""

from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
from threading import Thread
from urllib.parse import urlsplit

import pytest

from test_context_rotation import ENABLED, agent, roster, rotation


BRIDGE = Path(__file__).resolve().parents[1]


@pytest.fixture
def site():
    prefs = {}
    revision = 0
    preview_requests = []
    state = rotation.ContextRotation(clock=lambda: 1051)
    state.configure(ENABLED)
    for at in (1050, 1051):
        state.observe(roster(at, agent(at, used=90)), {})
    candidate, = state.status({})["candidates"]

    class Handler(SimpleHTTPRequestHandler):
        def __init__(self, *args, **options):
            super().__init__(*args, directory=str(BRIDGE), **options)

        def log_message(self, *_):
            pass

        def send_json(self, value):
            body = json.dumps(value).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            url = urlsplit(self.path)
            if url.path == "/telemetry/prefs":
                self.send_json({"prefs": prefs, "rev": revision})
            elif url.path == "/telemetry/agents":
                output = {"agents": []}
                if prefs.get(rotation.ENABLED_KEY) == "1":
                    cutoff = rotation.threshold(prefs)
                    output["context_rotation"] = {
                        "supported": True,
                        "candidates": ([candidate | {"threshold_percent": cutoff}]
                                       if candidate["used_percent"] >= cutoff else []),
                    }
                self.send_json(output)
            elif url.path == rotation.PREVIEW_PATH:
                preview_requests.append(url.query)
                self.send_json(state.preview(candidate["id"], {}))
            elif url.path.startswith(("/api/", "/telemetry/")):
                self.send_json({})
            elif url.path.startswith("/cockpit-assets/"):
                self.path = "/assets/" + url.path.rsplit("/", 1)[-1]
                super().do_GET()
            else:
                super().do_GET()

        def do_PUT(self):
            nonlocal revision
            assert self.path == "/telemetry/prefs"
            updates = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            prefs.update(updates["set"])
            for key in updates["remove"]:
                prefs.pop(key, None)
            revision += 1
            self.send_json({"prefs": prefs, "rev": revision})

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}", preview_requests
        finally:
            server.shutdown()
            thread.join()


@pytest.mark.parametrize("theme", ["dark", "light"])
@pytest.mark.parametrize("engine", ["chromium", "webkit"])
def test_rotation_settings_persist_and_preview_in_the_cockpit(site, theme, engine):
    cdp = os.environ.get("ORRERY_TEST_CDP_URL")
    if engine == "chromium" and not cdp:
        pytest.skip("Set ORRERY_TEST_CDP_URL to an existing Chromium CDP browser.")
    if engine == "webkit" and not os.environ.get("ORRERY_TEST_WEBKIT"):
        pytest.skip("Set ORRERY_TEST_WEBKIT=1 with Playwright WebKit installed.")
    pw = pytest.importorskip("playwright.sync_api")
    url, preview_requests = site
    with pw.sync_playwright() as playwright:
        browser = playwright.chromium.connect_over_cdp(cdp) if engine == "chromium" else playwright.webkit.launch()
        context = browser.new_context(viewport={"width": 1280, "height": 900})
        context.set_default_timeout(5000)
        try:
            context.add_init_script(f"""
                localStorage.setItem('oc-first-flight-v1', '{{"seen":true,"open":false}}');
                localStorage.setItem('orrery.color-theme.v1', '{theme}');
            """)
            page = context.new_page()
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(url + "/cockpit.html")

            def open_settings():
                page.locator("#settingsBtn").click()
                page.locator('#settingsRail [data-block="orrery"]').click()

            open_settings()
            assert page.locator("html").evaluate("(root) => root.dataset.colorTheme || 'dark'") == theme
            toggle = page.locator("#contextRotationEnabled")
            threshold = page.locator("#contextRotationThreshold")
            panel = page.locator("#contextRotationResults")
            pw.expect(toggle).not_to_be_checked()
            pw.expect(threshold).to_have_value("80")
            pw.expect(threshold).to_be_disabled()
            pw.expect(panel).to_be_hidden()
            assert not preview_requests

            toggle.check()
            threshold.fill("99")
            threshold.press("Tab")
            pw.expect(threshold).to_have_value("80")
            threshold.fill("87")
            threshold.press("Tab")
            pw.expect(threshold).to_have_value("87")
            page.evaluate("OrreryPrefs.flush()")
            page.reload()
            open_settings()
            pw.expect(toggle).to_be_checked()
            pw.expect(threshold).to_have_value("87")
            pw.expect(panel).to_be_visible()

            assert page.evaluate("fetch('/telemetry/prefs').then(r => r.json())")["prefs"][rotation.ENABLED_KEY] == "1"
            preview = panel.get_by_role("button", name="Preview FixtureChild (90% used)")
            assert not errors, errors
            preview.click()
            body = page.locator("#contextRotationPacket")
            pw.expect(body).to_contain_text("Dry-run handoff snapshot")
            pw.expect(body).to_contain_text("Finish the fixture review")
            pw.expect(body).to_contain_text("Git HEAD")
            pw.expect(body).to_contain_text("Confirm the successor’s receipt")
            assert len(preview_requests) == 1
            if shots := os.environ.get("ORRERY_ROTATION_SCREENSHOTS"):
                body.get_by_text("Dry-run handoff snapshot").scroll_into_view_if_needed()
                page.locator("#settingsPopover").screenshot(path=Path(shots) / f"{engine}-{theme}.png")

            # An independent writer updates the shared preference endpoint.
            page.evaluate("""() => fetch('/telemetry/prefs', {
                method: 'PUT', headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({set: {'oc-settings-context-rotation':'0'}, remove: []})
            }).then(response => response.json())""")
            pw.expect(toggle).not_to_be_checked(timeout=7500)
            pw.expect(panel).to_be_hidden()
            pw.expect(body).to_be_empty()
        finally:
            context.close()
            if engine == "webkit":
                browser.close()
