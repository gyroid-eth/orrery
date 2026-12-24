"""The Android app recognises the page that the phone relay really sends."""
import os
from pathlib import Path
import re
import subprocess
import sys

import pytest

APP = Path(__file__).resolve().parents[2] / 'app/android/src/Main.java'
PAGE = """
import sys, threading, http.client
from dashboard import mobile_relay as relay
class Store:
    def snapshot(self, window): return {}
server = relay.make_server(relay.Config('owner@example.test', 'https://viewer.example.ts.net:9443'), store=Store(), test_port=0)
threading.Thread(target=server.serve_forever, daemon=True).start()
con = http.client.HTTPConnection('127.0.0.1', server.server_port, timeout=10)
con.request('GET', '/', headers={'Host': 'viewer.example.ts.net:9443', 'Tailscale-User-Login': 'owner@example.test'})
answer = con.getresponse()
assert answer.status == 200
sys.stdout.write(answer.read().decode())
"""


def is_orrery(html):
    """What Main.came() asks the page: is there a script with this address, or one that starts with it?"""
    asked = re.search(r'!!document\.querySelector\(\'([^\n]*?)\'\)"', APP.read_text())[1].replace('\\"', '"')
    wanted = [re.fullmatch(r'script\[src(\^?)="([^"]+)"\]', part).groups() for part in asked.split(',')]
    scripts = re.findall(r'<script\b[^>]*\bsrc="([^"]+)"', html)
    return any(src.startswith(value) if start else src == value for src in scripts for start, value in wanted)


def test_other_pages_are_not_orrery():
    assert is_orrery('<script defer src="/mobile.js"></script>')
    assert is_orrery('<script defer src="/mobile.js?v=0123456789ab"></script>')
    for html in ('<title>Hello</title>', '<script src="/mobile-theme.js?v=0123456789ab"></script>',
                 '<script src="/mobile.jsx"></script>', '<script src="https://other.example/mobile.js"></script>'):
        assert not is_orrery(html)


def test_the_relays_own_page_is_orrery(tmp_path):
    root = os.environ.get('ORRERY_TEST_TELEMETRY_ROOT')
    if not root:
        pytest.skip('ORRERY_TEST_TELEMETRY_ROOT is required for the real relay')
    env = dict(os.environ, HOME=str(tmp_path), AGENTSTACK_HOME=str(tmp_path / 'home'), PYTHONPATH=root, PYTHONDONTWRITEBYTECODE='1')
    page = subprocess.run([sys.executable, '-c', PAGE], cwd=tmp_path, env=env, capture_output=True, text=True, timeout=30)
    assert page.returncode == 0, page.stderr
    assert '/mobile.js?v=' in page.stdout  # The relay adds it. The file in the repository does not have it.
    assert is_orrery(page.stdout)
