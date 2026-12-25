"""Telemetry can start after the cockpit page. The graph then still gets Telemetry's stylesheet."""
import json
import os
import sys
import threading
import time
import urllib.request
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

BRIDGE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BRIDGE.parent))
CDP = os.environ.get('ORRERY_TEST_CDP_URL')
SHEET = 'network_graph.css'
TELEMETRY = {SHEET: 'html{--graph:styled}', 'local_model_makers.js': '',
             'network_node.js': 'window.OrreryNetworkNode={}', 'network_core.js': 'window.OrreryNetworkCore={}'}


@pytest.mark.parametrize('page_first', [False, True])
def test_the_graph_is_styled_whichever_starts_first(page_first):
    if not CDP:
        pytest.skip('set ORRERY_TEST_CDP_URL to an existing test browser')
    from tools.theme_axis_browser_test import _WebSocket
    running = threading.Event()
    if not page_first:
        running.set()
    asked = []

    class Handler(SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=str(BRIDGE), **kwargs)

        def log_message(self, *_):
            pass

        def do_GET(self):
            if not self.path.startswith(('/telemetry/', '/api/')):
                return super().do_GET()
            name = self.path.removeprefix('/telemetry/static/')
            asked.append(name)
            body, kind = '{"agents":[],"prefs":{}}', 'application/json'
            if name in TELEMETRY and running.is_set():
                body, kind = TELEMETRY[name], 'text/css' if name == SHEET else 'text/javascript'
            self.send_response(200 if running.is_set() else 502)
            self.send_header('Content-Type', kind)
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body.encode())

    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    tab = None

    def wait(expression):
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            result = client.call('Runtime.evaluate', expression=expression, awaitPromise=True, returnByValue=True)
            if result.get('result', {}).get('value') is True:
                return
            time.sleep(.05)
        raise AssertionError((expression, asked))

    try:
        tab = json.load(urllib.request.urlopen(
            urllib.request.Request(CDP + '/json/new?about:blank', method='PUT'), timeout=5))
        client = _WebSocket(tab['webSocketDebuggerUrl'])
        client.call('Page.enable')
        client.call('Runtime.enable')
        client.call('Page.navigate', url=f'http://127.0.0.1:{server.server_port}/cockpit.html')
        wait("document.readyState==='complete'&&Boolean(window.OrreryRail)")
        running.set()
        # The page asks for the graph again 15 s after a failure; the test does not wait for that.
        wait("(()=>{const now=Date.now();Date.now=()=>now+16000;return OrreryRail.ensureTelemetryCore()})()")
        wait("getComputedStyle(document.documentElement).getPropertyValue('--graph')==='styled'")
        wait("document.querySelector('link[href$=\"network_graph.css\"]').previousElementSibling.getAttribute('href')==='orrery_view.css'")
        assert asked.count(SHEET) == (2 if page_first else 1)
    finally:
        if tab:
            urllib.request.urlopen(CDP + '/json/close/' + tab['id']).close()
        server.shutdown()
        server.server_close()
