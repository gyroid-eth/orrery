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
        self.pressure_overrides = {}
        self.commits = {}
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

    def resource_reply(self, machine):
        result = self.resources() if machine == "local" else self.peer_resources()
        pressure = self.pressure_overrides.get(machine, result["pressure"])
        if pressure is None:
            return {"ok": False}, 503
        result["pressure"] = pressure
        if machine in self.commits:
            result["commits"] = self.commits[machine]
        return result, 200


def fixture_pressure(load, memory, tmp):
    return {
        "cores": 100, "load1": load, "load_per_core": load / 100,
        "memory_available_bytes": (100 - memory) * 1_000_000_000,
        "memory_total_bytes": 100_000_000_000,
        "tmp_free_bytes": (100 - tmp) * 1_000_000_000,
        "tmp_total_bytes": 100_000_000_000,
    }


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
                self.answer(*telemetry.resource_reply("local"))
            elif path in ("/api/peer-snapshot", "/telemetry/peer-snapshot"):
                self.answer(telemetry.peer_snapshot())
            elif path in ("/api/peer-relay/fixture-route/api/machine-resources",
                          "/telemetry/peer-relay/fixture-route/api/machine-resources") and telemetry.peers:
                self.answer(*telemetry.resource_reply("peer"))
            elif path.startswith(("/api/peer-relay/", "/telemetry/peer-relay/")):
                self.answer({"error": "not_found"}, 404)
            elif path == "/telemetry/prefs":
                self.answer({"prefs": telemetry.prefs, "rev": telemetry.prefs_revision})
            elif path.startswith(("/api/", "/telemetry/")):
                self.answer({"agents": [], "messages": [], "prefs": {}, "providers": []})
            else:
                super().do_GET()

        def read_body(self):
            # Also before a refusal: the connection stays open, and an unread body
            # becomes the start of the next request, which then fails.
            return self.rfile.read(int(self.headers["Content-Length"]))

        def do_POST(self):
            body = self.read_body()
            if self.path == "/api/machine-resources/browsers/close":
                requests, reply = telemetry.close_requests, telemetry.close_reply
            elif self.path in ("/api/peer-relay/fixture-route/api/machine-resources/browsers/close",
                               "/telemetry/peer-relay/fixture-route/api/machine-resources/browsers/close"):
                requests, reply = telemetry.peer_close_requests, telemetry.peer_reply
            else:
                self.answer({"ok": False}, 404)
                return
            requests.append(json.loads(body))
            status, data = reply
            self.answer(data, status)

        def do_PUT(self):
            body = self.read_body()
            if self.path != "/telemetry/prefs":
                self.answer({"ok": False}, 404)
                return
            patch = json.loads(body)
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
    page.wait(f"['normal', 'saturated'].includes(document.querySelector('{TRIGGER}')?.dataset.reading)", timeout=120)
    page.click(TRIGGER)
    page.wait(f'document.querySelector("{PANEL}").matches(":popover-open")')


def test_resource_poll_renders_once_after_all_machines_reply(cockpit):
    telemetry, page, url = cockpit
    telemetry.peers = True
    open_resources(page, url)
    page.wait(f"document.querySelector({json.dumps(PEER_CLOSE)})", timeout=45)
    label = f"document.querySelector('{TRIGGER}').title"
    previous = page.js(label)
    local = dict(telemetry.resources(), pressure=fixture_pressure(90, 40, 20))
    peer = dict(telemetry.peer_resources(), pressure=fixture_pressure(95, 40, 20))

    page.js(f"""(() => {{
      const round = window.resourceRound = {{ panelRenders: 0 }};
      const peerGate = new Promise(resolve => {{ round.releasePeer = resolve; }});
      const panel = document.querySelector('#machineResourcesReading');
      const observer = new MutationObserver(records => {{ round.panelRenders += records.length; }});
      const fetch = window.fetch;
      window.fetch = async (url, options) => {{
        if (url === '/api/machine-resources') {{
          observer.observe(panel, {{ childList: true }});
          setTimeout(() => {{ round.localRead = true; }}, 0);
          return new Response({json.dumps(json.dumps(local))});
        }}
        if (url === '/telemetry/peer-relay/fixture-route/api/machine-resources') {{
          round.peerWaiting = true;
          await peerGate;
          return new Response({json.dumps(json.dumps(peer))});
        }}
        return fetch(url, options);
      }};
      document.dispatchEvent(new Event('visibilitychange'));
    }})()""")
    page.wait("resourceRound.localRead && resourceRound.peerWaiting", timeout=45)
    assert page.js(label) == previous
    assert page.js("resourceRound.panelRenders") == 0

    page.js("document.dispatchEvent(new CustomEvent('oc:peer-preview-changed'))")
    assert page.js(label) == previous
    assert page.js("resourceRound.panelRenders") == 0

    page.js("resourceRound.releasePeer()")
    expected = 'Fixture Pine · CPU · 0.9× (load per core)'
    page.wait(f"{label} === {json.dumps(expected)}", timeout=45)
    assert page.js("resourceRound.panelRenders") == 1


def test_old_api_keeps_trigger_hidden(cockpit):
    telemetry, page, url = cockpit
    telemetry.capable = False
    navigate_cockpit(page, url)
    # A read that hits its own time limit before it is sent also leaves an entry,
    # with status 0. Only an answered read says that the page knows the old API.
    page.wait(f"location.href === {json.dumps(url)} && document.readyState !== 'loading' && "
              "performance.getEntriesByName(new URL('/api/version', location.href).href)"
              ".some(entry => entry.responseStatus === 200)", timeout=90)
    assert telemetry.version_reads
    assert page.js(f"getComputedStyle(document.querySelector('{TRIGGER}')).display") == "none"
    assert telemetry.resource_reads == 0


def test_open_panel_refreshes_pressure_and_marks_saturation(cockpit):
    telemetry, page, url = cockpit
    open_resources(page, url)
    ring_color = f"getComputedStyle(document.querySelector('{TRIGGER} .up-meter-fill')).stroke"
    normal_color = page.js(ring_color)
    panel_text = page.js(f"document.querySelector('{PANEL}').textContent")
    assert page.js(f"""[...document.querySelectorAll('{PANEL} .machine-resources-metric > :first-child')]
        .map(label => label.textContent)""") == ['CPU', 'Memory', 'Disk']
    for reading in ('0.6×', '14.0 GB free', '187.0 GB free', 'Fixture Alder', 'Headless',
                    'Automation', '2h 8m', '2.4 GB', 'Unknown owner', '16m', '249 MB'):
        assert reading in panel_text
    assert page.js(f"document.querySelectorAll('{PANEL} button').length") == 2
    assert page.js(f"document.querySelector({json.dumps(CLOSE_UNKNOWN)}).title") == 'Close browser with unknown owner'
    telemetry.saturated = True
    page.wait(f"document.querySelector('{TRIGGER}').dataset.reading === 'saturated'", timeout=45)
    page.wait(f"{ring_color} !== {json.dumps(normal_color)}")
    assert page.js(f"document.querySelector('{TRIGGER}').getAttribute('aria-label')").endswith(' · CPU · 2.6× (load per core)')
    assert '2.6×' in page.js(f"document.querySelector('{PANEL}').textContent")


def test_optional_gpu_is_only_shown_in_machine_pressures(cockpit):
    telemetry, page, url = cockpit
    telemetry.peers = True
    local = fixture_pressure(64, 55, 40)
    telemetry.pressure_overrides = {
        "local": dict(local, gpu_utilization_percent=0),
        "peer": dict(fixture_pressure(40, 55, 20), gpu_utilization_percent=92),
    }
    open_resources(page, url)
    gpu_value = """(machine) => {
      const section = document.querySelector(`[data-resource-machine="${machine}"]`);
      const rows = section?.querySelectorAll('.machine-resources-metric') || [];
      const gpu = [...rows].find(row => row.firstElementChild.textContent === 'GPU');
      return gpu?.lastElementChild.textContent ?? null;
    }"""
    page.wait(f"({gpu_value})('fixture-peer') === '92%'", timeout=45)
    assert page.js(f"({gpu_value})('')") == '0%'
    assert page.js(f"document.querySelector('{TRIGGER}').getAttribute('aria-label')") == (
        'Fixture Cedar · CPU · 0.6× (load per core)'
    )

    telemetry.pressure_overrides["local"] = local
    page.wait(f"""document.querySelector('[data-resource-machine=""] .machine-resources-pressure') &&
                   ({gpu_value})('') === null""", timeout=45)
    assert page.js(f"({gpu_value})('fixture-peer')") == '92%'


def test_tmpfs_uses_temp_and_disk_keeps_its_name(cockpit):
    telemetry, page, url = cockpit
    telemetry.peers = True
    telemetry.pressure_overrides = {
        "local": dict(fixture_pressure(54, 45, 75), tmp_in_memory=False),
        "peer": dict(fixture_pressure(37, 56, 0), tmp_in_memory=True,
                     tmp_total_bytes=32_000_000_000, tmp_free_bytes=10_200_000_000),
    }
    open_resources(page, url)
    page.wait(f"document.querySelector({json.dumps(PEER_CLOSE)})", timeout=45)
    labels = """(machine) => [...document.querySelectorAll(
      `[data-resource-machine="${machine}"] .machine-resources-metric > :first-child`
    )].map(label => label.textContent)"""
    assert page.js(f"({labels})('')") == ['CPU', 'Memory', 'Disk']
    assert page.js(f"({labels})('fixture-peer')") == ['CPU', 'Memory', 'Temp']
    assert page.js(f"document.querySelector({json.dumps(PEER)}).textContent.includes('10.2 GB free')")
    assert page.js(f"document.querySelector({json.dumps(PEER + ' .machine-resources-metric[title]')}).title") == (
        '/tmp in memory (tmpfs)'
    )
    assert page.js(f"document.querySelector('{TRIGGER}').title") == (
        'Fixture Cedar · Disk · 75% (/tmp filesystem)'
    )

    telemetry.pressure_overrides["local"] = dict(fixture_pressure(54, 45, 45), tmp_in_memory=False)
    expected = 'Fixture Pine · Temp · 68% (/tmp in memory (tmpfs))'
    page.wait(f"document.querySelector('{TRIGGER}').title === {json.dumps(expected)}", timeout=45)
    assert page.js(f"document.querySelector('{TRIGGER}').getAttribute('aria-label')") == expected
    assert page.js(f"document.querySelector('{TRIGGER} .machine-resources-letter').textContent") == 'T'


def test_closed_meter_keeps_the_last_reading_through_one_retry(cockpit):
    telemetry, page, url = cockpit
    navigate_cockpit(page, url)
    state = f"document.querySelector('{TRIGGER}')?.dataset.reading"
    label = f"document.querySelector('{TRIGGER}').getAttribute('aria-label')"
    page.wait(f"{state} === 'normal'", timeout=120)
    first = page.js(label)

    def fail_refresh():
        telemetry.pressure_overrides = {"local": None}
        page.js("document.dispatchEvent(new Event('visibilitychange'))")
        page.wait(f"{state} === 'stale'", timeout=45)

    fail_refresh()
    assert page.js(label) == f"{first} · Last reading"
    assert page.js(f"document.querySelector('{TRIGGER} b').textContent") == '0.6×'
    assert page.js(f"!document.querySelector('{PANEL}').matches(':popover-open')")
    telemetry.pressure_overrides = {"local": fixture_pressure(76, 40, 20)}
    page.wait(f"{state} === 'normal' && {label}.includes('0.8×')", timeout=20)

    fail_refresh()
    assert page.js(f"document.querySelector('{TRIGGER} b').textContent") == '0.8×'
    page.wait(f"{state} === 'unavailable'", timeout=20)
    assert page.js(f"document.querySelector('{TRIGGER} b').textContent") == ''
    assert page.js(label) == 'No machine resource readings available'


def test_resource_meter_ranks_all_readable_machine_metrics(cockpit):
    telemetry, page, url = cockpit
    telemetry.peers = True
    open_resources(page, url)
    page.wait(f"document.querySelector({json.dumps(PEER_CLOSE)})", timeout=45)
    # Local and peer values are (CPU, Memory, Disk), expressed as percent used.
    cases = [
        ("local CPU", (64, 42, 30), (25, 46, 34), False, "Fixture Cedar · CPU · 0.6× (load per core)", "C", 64, "warn"),
        ("peer memory", (52, 48, 25), (43, 76, 60), False, "Fixture Pine · Memory · 76%", "M", 76, "warn"),
        ("local Disk", (30, 46, 69), (42, 59, 67), False, "Fixture Cedar · Disk · 69% (/tmp filesystem)", "D", 69, "warn"),
        ("CPU wins a three-way tie", (35, 88, 88), (88, 41, 70), False, "Fixture Pine · CPU · 0.9× (load per core)", "C", 88, "low"),
        ("Memory wins the remaining tie", (35, 55, 77), (42, 77, 77), False, "Fixture Pine · Memory · 77%", "M", 77, "warn"),
        ("unreadable peer", (21, 37, 47), None, False, "Fixture Cedar · Disk · 47% (/tmp filesystem)", "D", 47, "ok"),
        ("unreadable local", None, (37, 68, 58), False, "Fixture Pine · Memory · 68%", "M", 68, "warn"),
        ("readable zero", (0, 0, 0), None, False, "Fixture Cedar · CPU · 0.0× (load per core)", "C", 0, "ok"),
        ("saturated below full", (35, 43, 52), (78, 47, 75), True, "Fixture Pine · CPU · 0.8× (load per core)", "C", 78, "low"),
        ("load above full", (35, 43, 52), (128, 47, 75), True, "Fixture Pine · CPU · 1.3× (load per core)", "C", 100, "low"),
        ("no readable machine", None, None, False, "No machine resource readings available", "", 0, "none"),
    ]
    for case, local, peer, saturated, label, letter, fill, tone in cases:
        telemetry.pressure_overrides = {
            "local": fixture_pressure(*local) if local is not None else None,
            "peer": fixture_pressure(*peer) if peer is not None else None,
        }
        telemetry.peer_saturated = saturated
        expected_state = 'unavailable' if tone == 'none' else 'saturated' if saturated else 'normal'
        page.wait(f"document.querySelector('{TRIGGER}').getAttribute('aria-label') === {json.dumps(label)} && "
                  f"document.querySelector('{TRIGGER}').dataset.reading === {json.dumps(expected_state)} && "
                  f"Number(document.querySelector('{TRIGGER} .up-p').style.getPropertyValue('--usage-left')) === {fill}", timeout=45)
        state = page.js(f"""(() => {{
          const trigger = document.querySelector('{TRIGGER}');
          const reading = trigger.querySelector('.up-p');
          return {{
            title: trigger.title, tip: trigger.dataset.tip,
            letter: reading.querySelector('.machine-resources-letter').textContent,
            number: reading.querySelector('b').textContent,
            fill: Number(reading.style.getPropertyValue('--usage-left')),
            tone: ['none', 'warn', 'low'].find(tone => reading.classList.contains(tone)) || 'ok',
            visible: !trigger.hidden,
          }};
        }})()""")
        assert state == {
            "title": label, "tip": label, "letter": letter, "number": label.rsplit(' · ', 1)[-1].split()[0] if letter else "",
            "fill": fill, "tone": tone, "visible": True,
        }, case

    tooltip = page.js(f"""(() => {{
      OrreryTooltip.show(document.querySelector('{TRIGGER}'));
      const label = OrreryTooltip.element().textContent;
      OrreryTooltip.hide();
      return label;
    }})()""")
    assert tooltip == "No machine resource readings available"


def test_close_requires_confirmation_and_displays_result(cockpit):
    telemetry, page, url = cockpit
    open_resources(page, url)
    cases = [
        ((403, {"ok": False}), "Close the browser from its own machine.", True),
        ((409, {"ok": False, "reason": "The owner is active."}), "The owner is active.", True),
        ((503, {"ok": False, "error": "Close service unavailable."}), "Close service unavailable.", True),
        ((404, {"ok": False}), "Browser already gone.", False),
        ((200, {"ok": True}), "Browser closed.", False),
    ]
    expected_requests = []
    for reply, message, remains in cases:
        telemetry.close_reply = reply
        unknown = reply[0] == 200
        selector = CLOSE_UNKNOWN if unknown else CLOSE
        browser_id = "fixture-browser-3" if unknown else "fixture-browser-1"
        page.click(selector)
        assert page.js(f"document.querySelector({json.dumps(selector)}).hasAttribute('data-confirming')")
        assert telemetry.close_requests == expected_requests
        page.click(selector)
        page.wait(f"document.querySelector('{STATUS}').textContent === {json.dumps(message)}", timeout=45)
        expected_requests.append({"id": browser_id})
        assert telemetry.close_requests == expected_requests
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
    page.wait(f"document.querySelector({json.dumps(local_close)})", timeout=45)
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


def test_a_different_version_is_marked_only_when_both_sides_report_it(cockpit):
    telemetry, page, url = cockpit
    telemetry.peers = True
    old, new = "a1" * 20, "b2" * 20
    here = {"telemetry": new, "cockpit": old}
    telemetry.commits = {"local": here, "peer": {"telemetry": old, "cockpit": old}}
    open_resources(page, url)
    page.wait(f"document.querySelector({json.dumps(PEER_CLOSE)})", timeout=45)
    notes = """(() => Object.fromEntries([...document.querySelectorAll('[data-resource-machine]')].map(section =>
      [section.dataset.resourceMachine, [...section.querySelectorAll('h2 span')].map(note => [note.textContent, note.title])])))()"""

    def peer_shows(expected, local=()):
        page.js("document.dispatchEvent(new Event('visibilitychange'))")  # read again now
        expected = {"": list(local), "fixture-peer": expected, "fixture-unavailable": [["Unavailable", ""]]}
        page.wait(f"JSON.stringify({notes}) === JSON.stringify({json.dumps(expected)})", timeout=45)

    def marked(there):
        return ["Different version", f"Fixture Cedar · Telemetry b2b2b2b · Cockpit a1a1a1a\nFixture Pine · {there}"]

    peer_shows([marked("Telemetry a1a1a1a · Cockpit a1a1a1a")])
    telemetry.commits["peer"] = {"telemetry": new, "cockpit": new}
    peer_shows([marked("Telemetry b2b2b2b · Cockpit b2b2b2b")])
    # Only what both report is compared.
    telemetry.commits["peer"] = {"telemetry": old}
    peer_shows([marked("Telemetry a1a1a1a")])
    for local, peer in ((here, here), (here, {"telemetry": new}), (here, None), (None, here),
                        ({"telemetry": new}, {"cockpit": old})):
        telemetry.commits = {name: value for name, value in (("local", local), ("peer", peer)) if value}
        peer_shows([])
        telemetry.commits = {"local": here, "peer": {"cockpit": new}}
        peer_shows([marked("Cockpit b2b2b2b")])
    # A machine that cannot be read is not called different.
    telemetry.pressure_overrides = {"local": None}
    peer_shows([], local=[["Unavailable", ""]])
    # Next to Saturated, which stays at the right edge.
    telemetry.pressure_overrides = {}
    telemetry.peer_saturated = True
    peer_shows([marked("Cockpit b2b2b2b"), ["Saturated", "load_per_core"]])
    boxes = page.js(f"""(() => {{
      const heading = document.querySelector({json.dumps(PEER + ' h2')});
      const [name, version, saturated] = [...heading.children].map(item => item.getBoundingClientRect());
      return {{ name: name.right, version: [version.left, version.right], saturated: saturated.left,
               edge: heading.getBoundingClientRect().right - saturated.right }};
    }})()""")
    assert boxes["name"] < boxes["version"][0]
    assert boxes["version"][1] + 8 == pytest.approx(boxes["saturated"], abs=1)
    assert boxes["edge"] == pytest.approx(16, abs=1)


def test_cpu_scale_matches_header_and_popover(cockpit):
    telemetry, page, url = cockpit
    telemetry.peers = True
    open_resources(page, url)
    page.wait(f"document.querySelector({json.dumps(PEER_CLOSE)})", timeout=45)

    read_state = """(machine) => {
      const trigger = document.querySelector('#machineResourcesBtn');
      const slot = trigger.querySelector('.up-p');
      const section = document.querySelector(`[data-resource-machine="${machine}"]`);
      const cpuRow = section?.querySelector('.machine-resources-metric');
      const meter = cpuRow?.querySelector('.machine-resources-meter');
      return {
        label: trigger.getAttribute('aria-label'),
        title: trigger.title,
        tip: trigger.dataset.tip,
        reading: trigger.dataset.reading,
        number: slot.querySelector('b').textContent,
        fill: Number(slot.style.getPropertyValue('--usage-left')),
        headerHasOverflow: slot.hasAttribute('data-overflow'),
        headerOverflow: Number(slot.style.getPropertyValue('--resource-overflow') || 0),
        tone: ['none', 'warn', 'low'].find(tone => slot.classList.contains(tone)) || 'ok',
        barText: cpuRow?.lastElementChild.textContent ?? null,
        barWidth: meter ? parseFloat(meter.querySelector('i').style.width) : null,
        barSaturated: meter?.hasAttribute('data-saturated') ?? false,
        barHasOverflow: meter?.hasAttribute('data-overflow') ?? false,
        barOverflow: meter ? parseFloat(meter.style.getPropertyValue('--resource-overflow') || '0') : 0,
      };
    }"""

    cases = [
        ("0.4x", 40, 20, "0.4×", 40, 0, False, "ok", False),
        ("1.0x", 100, 20, "1.0×", 100, 0, False, "low", False),
        ("1.2x", 120, 20, "1.2×", 100, 20, True, "low", True),
        ("2.0x", 200, 20, "2.0×", 100, 100, True, "low", True),
        ("2.5x", 250, 20, "2.5×", 100, 100, True, "low", True),
    ]
    for name, load, mem, text, fill, overflow, has_overflow, tone, bar_sat in cases:
        telemetry.pressure_overrides = {
            "local": fixture_pressure(load, mem, 20),
            "peer": fixture_pressure(20, 20, 20),
        }
        expected_label = f"Fixture Cedar · CPU · {text} (load per core)"
        page.wait(f"document.querySelector('{TRIGGER}').getAttribute('aria-label') === {json.dumps(expected_label)}", timeout=45)
        st = page.js(f"({read_state})('')")
        assert st == {
            "label": expected_label,
            "title": expected_label,
            "tip": expected_label,
            "reading": "normal",
            "number": text,
            "fill": fill,
            "headerHasOverflow": has_overflow,
            "headerOverflow": pytest.approx(overflow),
            "tone": tone,
            "barText": f"{text} · 100 cores",
            "barWidth": fill,
            "barSaturated": bar_sat,
            "barHasOverflow": has_overflow,
            "barOverflow": pytest.approx(overflow),
        }, name

    # Peer is busiest with overflowing CPU load.
    telemetry.pressure_overrides = {
        "local": fixture_pressure(40, 20, 20),
        "peer": fixture_pressure(120, 20, 20),
    }
    peer_label = "Fixture Pine · CPU · 1.2× (load per core)"
    page.wait(f"document.querySelector('{TRIGGER}').getAttribute('aria-label') === {json.dumps(peer_label)}", timeout=45)
    local_st = page.js(f"({read_state})('')")
    peer_st = page.js(f"({read_state})('fixture-peer')")
    assert local_st["barWidth"] == 40 and not local_st["barHasOverflow"] and not local_st["barSaturated"]
    assert peer_st["number"] == "1.2×" and peer_st["fill"] == 100
    assert peer_st["headerHasOverflow"] and peer_st["headerOverflow"] == pytest.approx(20)
    assert peer_st["barWidth"] == 100 and peer_st["barHasOverflow"] and peer_st["barOverflow"] == pytest.approx(20)
    assert peer_st["barSaturated"]

    # Missing CPU values fall back cleanly to Memory in header and '—' in popover.
    telemetry.pressure_overrides = {
        "local": {
            "cores": 100, "load1": None, "load_per_core": None,
            "memory_available_bytes": 50_000_000_000, "memory_total_bytes": 100_000_000_000,
            "tmp_free_bytes": 80_000_000_000, "tmp_total_bytes": 100_000_000_000,
        },
        "peer": None,
    }
    mem_label = "Fixture Cedar · Memory · 50%"
    page.wait(f"document.querySelector('{TRIGGER}').getAttribute('aria-label') === {json.dumps(mem_label)}", timeout=45)
    missing_st = page.js(f"({read_state})('')")
    assert not missing_st["headerHasOverflow"] and missing_st["headerOverflow"] == 0
    assert missing_st["barText"] == "— · 100 cores"
    assert missing_st["barWidth"] == 0 and not missing_st["barHasOverflow"] and not missing_st["barSaturated"]

    # Closed meter preserves overflow ring across one failed refresh (Last reading), then clears.
    telemetry.pressure_overrides = {
        "local": fixture_pressure(120, 20, 20),
        "peer": None,
    }
    page.wait(f"document.querySelector('{TRIGGER}').getAttribute('aria-label') === 'Fixture Cedar · CPU · 1.2× (load per core)'", timeout=45)
    page.js(f"document.querySelector('{PANEL}').hidePopover()")
    telemetry.pressure_overrides = {"local": None, "peer": None}
    page.js("document.dispatchEvent(new Event('visibilitychange'))")
    page.wait(f"document.querySelector('{TRIGGER}').dataset.reading === 'stale'", timeout=45)
    stale_st = page.js(f"({read_state})('')")
    assert stale_st["label"] == "Fixture Cedar · CPU · 1.2× (load per core) · Last reading"
    assert stale_st["number"] == "1.2×" and stale_st["fill"] == 100
    assert stale_st["headerHasOverflow"] and stale_st["headerOverflow"] == pytest.approx(20)
    page.wait(f"document.querySelector('{TRIGGER}').dataset.reading === 'unavailable'", timeout=20)
    unavail_st = page.js(f"({read_state})('')")
    assert unavail_st["number"] == "" and not unavail_st["headerHasOverflow"] and unavail_st["headerOverflow"] == 0
