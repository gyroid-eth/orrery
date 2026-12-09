#!/usr/bin/env python3
"""Run the cockpit theme-axis adversarial contract in a real browser.

This runner is intentionally stdlib-only.  It serves ``bridge/`` from an
ephemeral port, drives Chromium over CDP, and evaluates the checked-in browser
fixture.  Pytest opts into it with ``ORRERY_THEME_BROWSER=1``; it can also be
run directly when investigating a visual-guard regression.
"""

from __future__ import annotations

import base64
import contextlib
import glob
import json
import os
import random
import shutil
import socket
import struct
import subprocess
import tempfile
import threading
import time
import urllib.request
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
BRIDGE = ROOT / "bridge"
FIXTURE = ROOT / "tools" / "fixtures" / "theme_axis_adversarial.js"


class _QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, _format: str, *_args: object) -> None:
        return

    def do_GET(self) -> None:
        if self.path.split("?", 1)[0] in {"/network", "/network/", "/network/index.html"}:
            payload = b'<!doctype html><title>Theme axis fixture</title>'
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
            return
        super().do_GET()


def _connect_before(host: str, port: int, deadline: float) -> socket.socket:
    """Share one monotonic deadline across every resolved address."""
    last_error = None
    for family, kind, proto, _, address in socket.getaddrinfo(
        host, port, 0, socket.SOCK_STREAM
    ):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("CDP websocket connect deadline exceeded") from last_error
        candidate = None
        try:
            candidate = socket.socket(family, kind, proto)
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("CDP websocket connect deadline exceeded")
            candidate.settimeout(remaining)
            candidate.connect(address)
            if time.monotonic() >= deadline:
                raise TimeoutError("CDP websocket connect deadline exceeded")
            return candidate
        except OSError as exc:
            last_error = exc
            if candidate is not None:
                candidate.close()
        except BaseException:
            if candidate is not None:
                candidate.close()
            raise
    if last_error is not None:
        raise last_error
    raise OSError("CDP websocket address resolution returned no candidates")


class _WebSocket:
    def __init__(self, url: str, *, timeout: float = 60.0) -> None:
        _, rest = url.split("://", 1)
        hostport, path = rest.split("/", 1)
        host, port = hostport.split(":")
        self.timeout = timeout
        deadline = time.monotonic() + timeout
        self.socket = None
        try:
            self.socket = _connect_before(host, int(port), deadline)
            key = base64.b64encode(os.urandom(16)).decode()
            self._set_deadline(deadline)
            self.socket.sendall(
                f"GET /{path} HTTP/1.1\r\nHost: {hostport}\r\nUpgrade: websocket\r\n"
                f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\n"
                "Sec-WebSocket-Version: 13\r\n\r\n".encode()
            )
            response = b""
            while b"\r\n\r\n" not in response:
                chunk = self._recv(1, deadline)
                if not chunk:
                    raise EOFError("CDP websocket closed during handshake")
                response += chunk
            self.buffer = response.split(b"\r\n\r\n", 1)[1]
            self.request_id = 0
        except TimeoutError as exc:
            if self.socket is not None:
                self.socket.close()
            raise TimeoutError("CDP websocket handshake timed out") from exc
        except BaseException:
            if self.socket is not None:
                self.socket.close()
            raise

    def _set_deadline(self, deadline: float) -> None:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("CDP websocket deadline exceeded")
        self.socket.settimeout(remaining)

    def _recv(self, size: int, deadline: float) -> bytes:
        self._set_deadline(deadline)
        return self.socket.recv(size)

    def _receive(self, size: int, deadline: float) -> bytes:
        while len(self.buffer) < size:
            chunk = self._recv(65536, deadline)
            if not chunk:
                raise EOFError("CDP websocket closed")
            self.buffer += chunk
        result, self.buffer = self.buffer[:size], self.buffer[size:]
        return result

    def _message(self, deadline: float) -> dict[str, object]:
        first, second = self._receive(2, deadline)
        size = second & 0x7F
        if size == 126:
            size = struct.unpack("!H", self._receive(2, deadline))[0]
        elif size == 127:
            size = struct.unpack("!Q", self._receive(8, deadline))[0]
        return json.loads(self._receive(size, deadline))

    def call(self, method: str, **params: object) -> dict[str, object]:
        self.request_id += 1
        request_id = self.request_id
        data = json.dumps({"id": request_id, "method": method, "params": params}).encode()
        size = len(data)
        header = b"\x81"
        if size < 126:
            header += struct.pack("!B", size | 0x80)
        elif size < 65536:
            header += struct.pack("!BH", 126 | 0x80, size)
        else:
            header += struct.pack("!BQ", 127 | 0x80, size)
        mask = struct.pack("!I", random.getrandbits(32))
        payload = bytes(value ^ mask[index % 4] for index, value in enumerate(data))
        deadline = time.monotonic() + self.timeout
        try:
            self._set_deadline(deadline)
            self.socket.sendall(header + mask + payload)
            while True:
                # Even a flood of unrelated CDP events must not extend the call.
                self._set_deadline(deadline)
                message = self._message(deadline)
                if message.get("id") != request_id:
                    continue
                if "error" in message:
                    raise RuntimeError(message["error"])
                return message.get("result", {})
        except TimeoutError as exc:
            self.socket.close()
            raise TimeoutError(f"CDP websocket timed out waiting for {method}") from exc
        except (OSError, EOFError, ValueError):
            self.socket.close()
            raise


def find_chrome() -> str | None:
    configured = os.environ.get("ORRERY_CHROME")
    if configured:
        return configured
    candidates = [
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        shutil.which("chromium"),
        shutil.which("chromium-browser"),
        shutil.which("google-chrome"),
    ]
    candidates.extend(sorted(glob.glob(
        str(Path.home() / "Library/Caches/ms-playwright/chromium_headless_shell-*/"
            "chrome-headless-shell-*/chrome-headless-shell")
    ), reverse=True))
    return next((str(candidate) for candidate in candidates if candidate and Path(candidate).is_file()), None)


def _free_port() -> int:
    with contextlib.closing(socket.socket()) as candidate:
        candidate.bind(("127.0.0.1", 0))
        return candidate.getsockname()[1]


def _run_browser_fixture(fixture: Path, chrome: str | None = None) -> dict[str, object]:
    executable = chrome or find_chrome()
    if not executable:
        raise RuntimeError("Chromium not found; set ORRERY_CHROME")
    handler = partial(_QuietHandler, directory=str(BRIDGE))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    server_thread = threading.Thread(target=server.serve_forever, daemon=True)
    server_thread.start()
    cdp_port = _free_port()
    profile = tempfile.mkdtemp(prefix="orrery-theme-cdp-")
    process = subprocess.Popen(
        [executable, "--headless=new", "--use-mock-keychain", "--password-store=basic", "--no-sandbox", "--single-process", "--disable-gpu",
         f"--remote-debugging-port={cdp_port}", "--window-size=1600,1000",
         f"--user-data-dir={profile}", "about:blank"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        tabs = None
        for _ in range(80):
            try:
                tabs = json.load(urllib.request.urlopen(f"http://127.0.0.1:{cdp_port}/json"))
                break
            except OSError:
                time.sleep(.1)
        if not tabs:
            raise RuntimeError("Chromium CDP endpoint did not start")
        page = next(tab for tab in tabs if tab["type"] == "page")
        client = _WebSocket(page["webSocketDebuggerUrl"])
        client.call("Page.enable")
        client.call("Runtime.enable")
        client.call("Network.enable")
        client.call("Network.setCacheDisabled", cacheDisabled=True)
        client.call(
            "Page.navigate",
            url=f"http://127.0.0.1:{server.server_port}/cockpit.html",
        )
        for _ in range(80):
            ready = client.call(
                "Runtime.evaluate",
                expression="document.readyState",
                returnByValue=True,
            ).get("result", {}).get("value")
            if ready == "complete":
                break
            time.sleep(.1)
        time.sleep(.5)
        evaluated = client.call(
            "Runtime.evaluate",
            expression=fixture.read_text(),
            awaitPromise=True,
            returnByValue=True,
        )
        if evaluated.get("exceptionDetails"):
            raise AssertionError(evaluated["exceptionDetails"])
        return evaluated["result"]["value"]
    finally:
        process.terminate()
        with contextlib.suppress(subprocess.TimeoutExpired):
            process.wait(timeout=5)
        if process.poll() is None:
            process.kill()
        server.shutdown();server.server_close();server_thread.join(timeout=2)
        shutil.rmtree(profile, ignore_errors=True)


def run_browser_contract(chrome: str | None = None) -> dict[str, object]:
    return _run_browser_fixture(FIXTURE, chrome)






def assert_browser_contract(result: dict[str, object]) -> None:
    baseline = result["baseline"]
    normal = result["normal"]
    assert len(normal) == 20
    changed_key = {
        "dim-contrast": "dimColor",
        "small-text": "smallFontSize",
        "tracking": "trackingSpacing",
        "glow": "glowShadow",
        "background": "bgColor",
    }
    for record in normal:
        axis = record["axis"]
        assert record["ok"] is True, record
        after = record["after"]
        assert after["active"] == axis and after["attr"] == axis, record
        assert after[changed_key[axis]] != baseline[changed_key[axis]], record
        if axis == "glow":
            assert after["amberGlow"] != baseline["amberGlow"], record
        assert record["restored"] == baseline, record

    for record in result["zero"]:
        assert record["ok"] is True, record
        assert record["active"] is None and record["attr"] is None, record

    assert result["final"] == {"active": None, "runtimeStyle": False}






if __name__ == "__main__":
    output = run_browser_contract()
    assert_browser_contract(output)
    print(json.dumps(output, indent=2))
