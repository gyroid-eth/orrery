"""Bounded CDP startup and diagnostics for the isolated browser tests."""
from __future__ import annotations

import contextlib
import http.client
import json
import math
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import time

DEFAULT_TIMEOUT = 20
TIMEOUT_ENV = "ORRERY_TEST_CDP_TIMEOUT"


def startup_timeout():
    try:
        seconds = float(os.environ.get(TIMEOUT_ENV, DEFAULT_TIMEOUT))
    except ValueError:
        seconds = 0
    if not math.isfinite(seconds) or seconds <= 0:
        raise ValueError(f"{TIMEOUT_ENV} must be a positive number of seconds")
    return seconds


def _probe(port, endpoint, timeout):
    # Use the local endpoint directly, without HTTP proxy settings or redirects.
    with contextlib.closing(http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)) as connection:
        connection.request("GET", endpoint)
        with connection.getresponse() as reply:
            if reply.status == 200:
                body = reply.read(65537)
                if len(body) <= 65536:
                    return json.loads(body)
    return None


def _version(port, timeout):
    result = _probe(port, "/json/version", timeout)
    return isinstance(result, dict) and bool(result.get("Browser"))


def _page(port, timeout):
    tabs = _probe(port, "/json", timeout)
    if isinstance(tabs, list):
        return next((tab for tab in tabs if isinstance(tab, dict) and tab.get("type") == "page"
                     and tab.get("webSocketDebuggerUrl")), None)
    return None


def _wait(probe, port, running, timeout):
    deadline = time.monotonic() + timeout
    while running():
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        with contextlib.suppress(OSError, ValueError, http.client.HTTPException):
            result = probe(port, min(1.0, remaining))
            if result and time.monotonic() <= deadline and running():
                return result
        time.sleep(max(0, min(.1, deadline - time.monotonic())))
    return None


def log_tail(path, *, private_paths=()):
    try:
        with Path(path).open("rb") as stream:
            size = stream.seek(0, os.SEEK_END)
            stream.seek(max(0, size - 4096))
            lines = stream.read(4096).decode("utf-8", errors="replace").splitlines()[-20:]
    except OSError:
        lines = []
    text = "\n".join(lines)
    text = re.sub(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]", "", text)
    paths = {str(Path.home()), str(Path.cwd()), *map(str, private_paths)}
    for item in sorted(paths, key=len, reverse=True):
        if len(item) > 1:
            text = text.replace(item, "[path]")
    host = socket.gethostname()
    if host:
        text = text.replace(host, "[host]")
    text = re.sub(r"(?i)\b(?:https?|wss?)://[^\s\"'<>]+", "[URL]", text)
    text = re.sub(r"(?i)/(?:users|home)/[^\s\"'<>]+", "[path]", text)
    text = re.sub(
        r"""(?i)\b(authorization|cookie|(?:access[_-]?)?token|password|api[_-]?key)(\s*[:=]\s*)"""
        r"""(?:"[^"\n]*"|'[^'\n]*'|(?:(?:bearer|basic)\s+)?[^\s,;]+)""",
        r"\1\2[redacted]", text)
    return text or "(empty)"


def wait_for_page(process, port, log_path, *, timeout=None):
    timeout = startup_timeout() if timeout is None else timeout
    started = time.monotonic()
    page = _wait(_page, port, lambda: process.poll() is None, timeout)
    if page is not None:
        return page
    code = process.poll()
    status = f"exit code {code}" if code is not None else "still running at deadline"
    tail = log_tail(log_path, private_paths=(Path(log_path).parent, process.args[0]))
    raise RuntimeError(f"Chromium gave no page over CDP after {time.monotonic() - started:.1f}s "
                       f"({status})\nchrome.log tail:\n{tail}")


@contextlib.contextmanager
def chrome_page(command, profile, port):
    timeout = startup_timeout()
    log_path = Path(profile) / "chrome.log"
    with log_path.open("wb") as log:
        try:
            process = subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT)
        except OSError as exc:
            raise RuntimeError(f"Could not launch Chromium (errno {exc.errno})") from None
        try:
            yield wait_for_page(process, port, log_path, timeout=timeout)
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)


def main(command, *args):
    if command == "timeout":
        try:
            print(startup_timeout())
        except ValueError as exc:
            print(f"test-browser: {exc}", file=sys.stderr)
            return 2
        return 0
    if command == "tail":
        print(log_tail(args[0], private_paths=args[1:]))
        return 0
    try:
        port = int(args[0])
    except ValueError:
        return 1
    if not 0 < port <= 65535 or port in (8765, 8770, 8791):
        return 1
    if command == "ready":
        try:
            return 0 if _version(port, 1) else 1
        except (OSError, ValueError, http.client.HTTPException):
            return 1
    if command == "wait":
        pid, timeout = args[1:]

        def running():
            result = subprocess.run(["ps", "-p", pid, "-o", "stat="],
                                    capture_output=True, text=True)
            state = result.stdout.strip()
            return bool(state) and not state.startswith("Z")

        if _wait(_version, port, running, float(timeout)):
            return 0
        return 1 if running() else 3
    raise ValueError("unknown CDP helper command")


if __name__ == "__main__":
    raise SystemExit(main(*sys.argv[1:]))
