"""Exercise machine resources through the cockpit with synthetic telemetry."""

import json
import os
from contextlib import contextmanager
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import sys
import threading
from urllib.parse import urlsplit

import pytest


BRIDGE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BRIDGE.parent))

TRIGGER = '#machineResourcesBtn'
PANEL = '#machineResourcesPopover'
STATUS = '#machineResourcesStatus'
CLOSE = '[data-browser-id="fixture-browser-1"]'
CLOSE_UNKNOWN = '[data-browser-id="fixture-browser-3"]'
PEER = '[data-resource-machine="fixture-peer"]'
PEER_CLOSE = PEER + ' ' + CLOSE
PREF = "oc-settings-machine-resources"


class FakeTelemetry:
    def __init__(self):
        self.reset()

    def reset(self):
        self.capable = True
        self.saturated = False
        self.version_reads = 0
        self.resource_reads = 0
        self.close_reply = (200, {"ok": True})
        self.close_requests = []
        self.peers = False
        self.peer_saturated = False
        self.peer_reply = (200, {"ok": True})
        self.peer_close_requests = []
        self.prefs = {}
        self.prefs_revision = 0

    def resources(self):
        load = 2.6 if self.saturated else 0.6
        return {
            "ok": True,
            "ts": 1234567890,
            "pressure": {
                "cores": 10, "load1": load * 10, "load_per_core": load,
                "memory_available_bytes": 14_000_000_000, "memory_total_bytes": 32_000_000_000,
                "tmp_free_bytes": 187_000_000_000, "tmp_total_bytes": 212_000_000_000,
            },
            "saturation_reasons": ["load_per_core"] if self.saturated else [],
            "browsers": [
                {"id": "fixture-browser-1", "pid": 101, "kind": "headless",
                 "agent": "Fixture Alder", "owner_active": False, "age_seconds": 7680,
                 "cpu_percent": 0, "rss_bytes": 2_400_000_000, "can_close": True},
                {"id": "fixture-browser-2", "pid": 102, "kind": "automation",
                 "agent": "Fixture Birch", "owner_active": True, "age_seconds": 120,
                 "cpu_percent": 10, "rss_bytes": 480_000_000, "can_close": False},
                {"id": "fixture-browser-3", "pid": 103, "kind": "headless",
                 "agent": None, "owner_active": None, "age_seconds": 960,
                 "cpu_percent": 0, "rss_bytes": 249_000_000, "can_close": True},
            ],
        }

    def peer_snapshot(self):
        return {
            "configured": self.peers,
            "machines": [
                {"id": "fixture-host", "name": "Fixture Cedar", "color": "#688ccc", "isLocal": True},
                {"id": "fixture-peer", "name": "Fixture Pine", "peer_label": "fixture-route",
                 "color": "#67a67d", "isLocal": False},
                {"id": "fixture-unavailable", "name": "Fixture Elm", "peer_label": "fixture-unavailable",
                 "color": "#a779be", "isLocal": False},
            ] if self.peers else [],
            "agents": [],
            "messages": [],
        }

    def peer_resources(self):
        result = self.resources()
        load = 1.8 if self.peer_saturated else 0.4
        result["pressure"].update(load1=load * 8, cores=8, load_per_core=load)
        result["saturation_reasons"] = ["load_per_core"] if self.peer_saturated else []
        result["browsers"] = [dict(result["browsers"][0], agent="Fixture Juniper")]
        return result


@contextmanager
def serve_fake(telemetry, directory=BRIDGE):
    class Handler(SimpleHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=directory, **kwargs)

        def log_message(self, *_):
            pass

        def answer(self, data, status=200):
            payload = json.dumps(data).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(payload)

        def do_GET(self):
            path = urlsplit(self.path).path
            if path == "/api/version":
                telemetry.version_reads += 1
                self.answer({"api": 77, "machine_resources": True} if telemetry.capable else {"api": 75})
            elif path == "/api/machine-resources":
                telemetry.resource_reads += 1
                self.answer(telemetry.resources())
            elif path in ("/api/peer-snapshot", "/telemetry/peer-snapshot"):
                self.answer(telemetry.peer_snapshot())
            elif path in ("/api/peer-relay/fixture-route/api/machine-resources",
                          "/telemetry/peer-relay/fixture-route/api/machine-resources") and telemetry.peers:
                self.answer(telemetry.peer_resources())
            elif path.startswith(("/api/peer-relay/", "/telemetry/peer-relay/")):
                self.answer({"error": "not_found"}, 404)
            elif path == "/telemetry/prefs":
                self.answer({"prefs": telemetry.prefs, "rev": telemetry.prefs_revision})
            elif path.startswith(("/api/", "/telemetry/")):
                self.answer({"agents": [], "messages": [], "prefs": {}, "providers": []})
            else:
                super().do_GET()

        def do_POST(self):
            if self.path == "/api/machine-resources/browsers/close":
                requests, reply = telemetry.close_requests, telemetry.close_reply
            elif self.path in ("/api/peer-relay/fixture-route/api/machine-resources/browsers/close",
                               "/telemetry/peer-relay/fixture-route/api/machine-resources/browsers/close"):
                requests, reply = telemetry.peer_close_requests, telemetry.peer_reply
            else:
                self.answer({"ok": False}, 404)
                return
            requests.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            status, data = reply
            self.answer(data, status)

        def do_PUT(self):
            if self.path != "/telemetry/prefs":
                self.answer({"ok": False}, 404)
                return
            patch = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            telemetry.prefs.update(patch["set"])
            telemetry.prefs_revision += 1
            self.answer({"prefs": telemetry.prefs, "rev": telemetry.prefs_revision})

    class Server(ThreadingHTTPServer):
        request_queue_size = 32

    with Server(("127.0.0.1", 0), Handler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            thread.join()


@pytest.fixture(scope="module")
def cockpit_origin():
    endpoint = os.environ.get("ORRERY_TEST_CDP_URL")
    if not endpoint:
        pytest.skip("set ORRERY_TEST_CDP_URL to an isolated test browser")
    from tools.docs_media.browser import camera

    telemetry = FakeTelemetry()
    with serve_fake(telemetry) as url, camera(endpoint, (1440, 900)) as page:
        page.page.call = partial(page.page.call, timeout=45)
        yield telemetry, page, url + "/cockpit.html"


@pytest.fixture
def cockpit(cockpit_origin):
    telemetry, page, _ = cockpit_origin
    telemetry.reset()
    yield cockpit_origin
    page.page.call('Page.navigate', url='about:blank')


def navigate_cockpit(page, url):
    page.page.call('Page.bringToFront')
    page.page.call('Page.navigate', url=url)


def open_resources(page, url):
    navigate_cockpit(page, url)
    page.wait(f"['normal', 'saturated'].includes(document.querySelector('{TRIGGER}')?.dataset.reading)", timeout=90)
    page.click(TRIGGER)
    page.wait(f'document.querySelector("{PANEL}").matches(":popover-open")')


def test_old_api_keeps_trigger_hidden(cockpit):
    telemetry, page, url = cockpit
    telemetry.capable = False
    navigate_cockpit(page, url)
    page.wait(f"location.href === {json.dumps(url)} && document.readyState !== 'loading' && "
              "performance.getEntriesByName(new URL('/api/version', location.href).href).length", timeout=90)
    assert telemetry.version_reads
    assert page.js(f"getComputedStyle(document.querySelector('{TRIGGER}')).display") == "none"
    assert telemetry.resource_reads == 0


def test_open_panel_refreshes_pressure_and_marks_saturation(cockpit):
    telemetry, page, url = cockpit
    open_resources(page, url)
    normal_color = page.js(f"getComputedStyle(document.querySelector('{TRIGGER}')).color")
    panel_text = page.js(f"document.querySelector('{PANEL}').textContent")
    for reading in ('0.6×', '14.0 GB free', '187.0 GB free', 'Fixture Alder', 'Headless',
                    'Automation', '2h 8m', '2.4 GB', 'Unknown owner', '16m', '249 MB'):
        assert reading in panel_text
    assert page.js(f"document.querySelectorAll('{PANEL} button').length") == 2
    assert page.js(f"document.querySelector({json.dumps(CLOSE_UNKNOWN)}).title") == 'Close browser with unknown owner'
    telemetry.saturated = True
    page.wait(f"document.querySelector('{TRIGGER}').dataset.reading === 'saturated'", timeout=45)
    page.wait(f"getComputedStyle(document.querySelector('{TRIGGER}')).color !== {json.dumps(normal_color)}")
    assert page.js(f"document.querySelector('{TRIGGER}').getAttribute('aria-label')").endswith('(saturated)')
    assert '2.6×' in page.js(f"document.querySelector('{PANEL}').textContent")


@pytest.mark.parametrize("reply, message, remains", [
    ((200, {"ok": True}), "Browser closed.", False),
    ((404, {"ok": False}), "Browser already gone.", False),
    ((403, {"ok": False}), "Close the browser from its own machine.", True),
    ((409, {"ok": False, "reason": "The owner is active."}), "The owner is active.", True),
    ((503, {"ok": False, "error": "Close service unavailable."}), "Close service unavailable.", True),
])
def test_close_requires_confirmation_and_displays_result(cockpit, reply, message, remains):
    telemetry, page, url = cockpit
    telemetry.close_reply = reply
    unknown = reply[0] == 200
    selector = CLOSE_UNKNOWN if unknown else CLOSE
    browser_id = "fixture-browser-3" if unknown else "fixture-browser-1"
    open_resources(page, url)
    page.click(selector)
    assert page.js(f"document.querySelector({json.dumps(selector)}).hasAttribute('data-confirming')")
    assert not telemetry.close_requests
    page.click(selector)
    page.wait(f"document.querySelector('{STATUS}').textContent === {json.dumps(message)}", timeout=45)
    assert telemetry.close_requests == [{"id": browser_id}]
    assert page.js(f"Boolean(document.querySelector({json.dumps(selector)}))") is remains


def test_settings_preference_is_saved_and_restored(cockpit):
    telemetry, page, url = cockpit
    open_resources(page, url)
    page.click('#settingsBtn')
    assert page.js("document.querySelector('#machineResourcesEnabled').checked")
    page.click('#machineResourcesEnabled')
    page.wait(f"document.querySelector('{TRIGGER}').hidden")
    page.js("OrreryPrefs.flush()")
    assert telemetry.prefs[PREF] == '0'
    reads = telemetry.resource_reads
    page.page.call('Page.navigate', url='about:blank')
    navigate_cockpit(page, url)
    page.wait(f"location.href === {json.dumps(url)} && document.readyState !== 'loading'", timeout=60)
    assert page.js(f"document.querySelector('{TRIGGER}').hidden")
    assert not page.js("document.querySelector('#machineResourcesEnabled').checked")
    assert telemetry.resource_reads == reads
    page.click('#settingsBtn')
    page.click('#machineResourcesEnabled')
    page.wait(f"!document.querySelector('{TRIGGER}').hidden", timeout=45)


def test_peer_sections_and_close_are_scoped_to_the_machine(cockpit):
    telemetry, page, url = cockpit
    telemetry.peers = telemetry.peer_saturated = True
    telemetry.peer_reply = (409, {"reason": "Fixture peer refused the close."})
    open_resources(page, url)
    page.wait(f"document.querySelector({json.dumps(PEER_CLOSE)})", timeout=45)
    page.wait("document.querySelector('[data-resource-machine=fixture-unavailable] h2 span')"
              "?.textContent === 'Unavailable'", timeout=45)
    assert page.js(f"document.querySelector('{TRIGGER}').dataset.reading") == "saturated"
    peer_heading = page.js(f"document.querySelector({json.dumps(PEER + ' h2')}).textContent")
    assert peer_heading == "Fixture PineSaturated"
    assert "Fixture Cedar" in page.js(f"document.querySelector('{PANEL}').textContent")
    assert page.js(f"getComputedStyle(document.querySelector({json.dumps(PEER)})).getPropertyValue('--cloud-ink')").strip() == "#67a67d"

    local_close = '[data-resource-machine=""] ' + CLOSE
    page.click(local_close)
    page.click(PEER_CLOSE)
    assert not telemetry.close_requests and not telemetry.peer_close_requests
    page.click(PEER_CLOSE)
    page.wait(f"document.querySelector('{STATUS}').textContent === 'Fixture peer refused the close.'")
    telemetry.peer_reply = (200, {"ok": True})
    page.click(PEER_CLOSE)
    page.click(PEER_CLOSE)
    page.wait(f"document.querySelector('{STATUS}').textContent === 'Browser closed.'")
    assert not telemetry.close_requests
    assert telemetry.peer_close_requests == [{"id": "fixture-browser-1"}] * 2
    assert page.js(f"Boolean(document.querySelector({json.dumps(local_close)}))")
    assert not page.js(f"Boolean(document.querySelector({json.dumps(PEER_CLOSE)}))")
