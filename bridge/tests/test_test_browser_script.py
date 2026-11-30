"""The test browser is isolated, keychain-safe, and cleaned up by ``stop``."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import urllib.error
import urllib.request

import pytest

ROOT = Path(__file__).resolve().parents[2]
TOOL = ROOT / "scripts" / "test-browser.sh"

_URL = re.compile(r"ORRERY_TEST_CDP_URL=http://127\.0\.0\.1:(\d+)\n?")

_FAKE_BROWSER = '''#!/usr/bin/env python3
import http.server
import json
import os
import sys

args = sys.argv[1:]
with open(os.environ["FAKE_CHROME_ARGS"], "w", encoding="utf-8") as handle:
    json.dump(args, handle)
port = int(next(arg.split("=", 1)[1] for arg in args
               if arg.startswith("--remote-debugging-port=")))

class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        body = json.dumps({"Browser": "FakeChrome/1.0"}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_args):
        pass

http.server.ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()
'''


def _run(tool, *args, timeout=20):
    return subprocess.run(
        [str(tool["script"]), *args], env=tool["env"], text=True,
        capture_output=True, timeout=timeout)


def _url(result):
    match = _URL.fullmatch(result.stdout)
    assert match, (result.stdout, result.stderr)
    return int(match[1])


def _args(tool):
    return json.loads(Path(tool["env"]["FAKE_CHROME_ARGS"]).read_text())


@pytest.fixture
def tool(tmp_path):
    repo = tmp_path / "repo"
    (repo / "scripts").mkdir(parents=True)
    script = repo / "scripts" / "test-browser.sh"
    shutil.copy2(TOOL, script)
    script.chmod(0o755)
    fake = tmp_path / "fake-chrome"
    fake.write_text(_FAKE_BROWSER, encoding="utf-8")
    fake.chmod(0o755)
    (tmp_path / "tmp").mkdir()
    env = dict(os.environ, TMPDIR=str(tmp_path / "tmp"),
               ORRERY_TEST_BROWSER_BIN=str(fake),
               FAKE_CHROME_ARGS=str(tmp_path / "args.json"))
    fixture = {"script": script, "env": env, "tmp": tmp_path}
    try:
        yield fixture
    finally:
        subprocess.run([str(script), "stop"], env=env, text=True,
                       capture_output=True, timeout=20)


def test_start_uses_mock_keychain_a_free_port_and_a_temporary_profile(tool):
    started = _run(tool, "start")
    assert started.returncode == 0, started.stderr
    port = _url(started)
    assert port not in {8765, 8770, 8791}

    args = _args(tool)
    assert "--headless=new" in args
    assert "--use-mock-keychain" in args
    assert "--password-store=basic" in args
    assert f"--remote-debugging-port={port}" in args
    profile = Path(next(arg.split("=", 1)[1] for arg in args
                        if arg.startswith("--user-data-dir=")))
    assert profile.is_relative_to(tool["tmp"])
    assert profile.parent.name == f"orrery-test-browser-{os.getuid()}"

    with urllib.request.urlopen(
            f"http://127.0.0.1:{port}/json/version", timeout=2) as response:
        assert json.load(response)["Browser"] == "FakeChrome/1.0"

    # url reuses the live browser instead of starting a second one.
    again = _run(tool, "url")
    assert _url(again) == port


def test_start_does_not_select_an_occupied_port(tool):
    with socket.socket() as busy:
        busy.bind(("127.0.0.1", 0))
        busy.listen(1)
        occupied = busy.getsockname()[1]
        port = _url(_run(tool, "start"))
        assert port != occupied


def test_stop_removes_the_process_profile_and_state(tool):
    port = _url(_run(tool, "start"))
    args = _args(tool)
    profile = Path(next(arg.split("=", 1)[1] for arg in args
                        if arg.startswith("--user-data-dir=")))
    state_root = profile.parent
    assert profile.is_dir()

    stopped = _run(tool, "stop")
    assert stopped.returncode == 0, stopped.stderr
    assert not profile.exists()
    assert not list(state_root.glob("*"))
    with pytest.raises((urllib.error.URLError, ConnectionError)):
        urllib.request.urlopen(f"http://127.0.0.1:{port}/json/version", timeout=1)


def test_stop_without_a_browser_is_success(tool):
    stopped = _run(tool, "stop")
    assert stopped.returncode == 0, stopped.stderr
