"""Offline regressions for the browser-test transport's bounded failure modes."""
import json
import socket
from collections import deque

import pytest

from tools import theme_axis_browser_test as browser


class FakeSocket:
    def __init__(self, chunks):
        self.chunks = deque(chunks)
        self.timeout = None
        self.closed = False
        self.sent = []

    def settimeout(self, timeout):
        assert timeout > 0
        self.timeout = timeout

    def sendall(self, data):
        self.sent.append(data)

    def recv(self, size):
        chunk = self.chunks.popleft()
        if isinstance(chunk, Exception):
            raise chunk
        if len(chunk) > size:
            self.chunks.appendleft(chunk[size:])
        return chunk[:size]

    def close(self):
        self.closed = True


def frame(message):
    payload = json.dumps(message).encode()
    assert len(payload) < 126
    return bytes([0x81, len(payload)]) + payload


def setup_socket(monkeypatch, chunks):
    clock = [0.0]
    sock = FakeSocket(chunks)
    monkeypatch.setattr(browser.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(browser, "_connect_before", lambda *a, **kw: sock)
    return sock, clock


HANDSHAKE = b"HTTP/1.1 101 Switching Protocols\r\n\r\n"


def test_handshake_eof_closes_socket(monkeypatch):
    sock, _ = setup_socket(monkeypatch, [b"HTTP/1.1", b""])
    with pytest.raises(EOFError, match="during handshake"):
        browser._WebSocket("ws://127.0.0.1:1234/devtools")
    assert sock.closed


def test_handshake_timeout_closes_socket(monkeypatch):
    sock, _ = setup_socket(monkeypatch, [TimeoutError()])
    with pytest.raises(TimeoutError, match="handshake timed out"):
        browser._WebSocket("ws://127.0.0.1:1234/devtools")
    assert sock.closed


def test_call_timeout_names_method_not_parameters(monkeypatch):
    sock, _ = setup_socket(monkeypatch, [HANDSHAKE, TimeoutError()])
    client = browser._WebSocket("ws://127.0.0.1:1234/devtools")
    with pytest.raises(TimeoutError, match="Runtime.evaluate") as error:
        client.call("Runtime.evaluate", expression="private test expression")
    assert "private test expression" not in str(error.value)
    assert sock.closed


def test_event_flood_cannot_reset_absolute_deadline(monkeypatch):
    sock, clock = setup_socket(monkeypatch, [HANDSHAKE])
    client = browser._WebSocket("ws://127.0.0.1:1234/devtools", timeout=3)
    def event_stream(size):
        clock[0] += 1
        return frame({"method": "Page.event"})
    monkeypatch.setattr(sock, "recv", event_stream)
    with pytest.raises(TimeoutError, match="Page.enable"):
        client.call("Page.enable")
    assert clock[0] == 3
    assert sock.closed


def test_success_and_remote_error_keep_protocol_semantics(monkeypatch):
    sock, _ = setup_socket(monkeypatch, [
        HANDSHAKE, frame({"method": "Page.event"}) + frame({"id": 1, "result": {"value": 7}}),
        frame({"id": 2, "error": {"message": "not supported"}}),
        frame({"id": 3, "result": {}}),
    ])
    client = browser._WebSocket("ws://127.0.0.1:1234/devtools")
    assert client.call("Runtime.evaluate") == {"value": 7}
    with pytest.raises(RuntimeError, match="not supported"):
        client.call("Page.invalid")
    assert client.call("Page.enable") == {}
    assert not sock.closed


def test_partial_frame_eof_closes_socket(monkeypatch):
    sock, _ = setup_socket(monkeypatch, [HANDSHAKE, b"\x81\x05ab", b""])
    client = browser._WebSocket("ws://127.0.0.1:1234/devtools")
    with pytest.raises(EOFError, match="websocket closed"):
        client.call("Page.enable")
    assert sock.closed


def test_real_socket_without_response_fails_and_closes(monkeypatch):
    # No external server or browser: use an actual connected socket pair.
    client_socket, peer = socket.socketpair()
    try:
        peer.sendall(HANDSHAKE)
        monkeypatch.setattr(browser, "_connect_before",
                            lambda *a, **kw: client_socket)
        client = browser._WebSocket("ws://127.0.0.1:1234/devtools", timeout=1)
        with pytest.raises(TimeoutError, match="Page.enable"):
            client.call("Page.enable")
        assert client_socket.fileno() == -1
    finally:
        client_socket.close()
        peer.close()

def test_connect_attempts_share_one_deadline(monkeypatch):
    clock = [0.0]
    attempts = []
    sockets = []
    addresses = [("127.0.0.1", 1234), ("127.0.0.2", 1234), ("127.0.0.3", 1234)]

    class Candidate:
        def __init__(self, *args):
            self.closed = False
            sockets.append(self)

        def settimeout(self, timeout):
            self.timeout = timeout

        def connect(self, address):
            attempts.append((address, self.timeout))
            if address == addresses[0]:
                clock[0] += 2
                raise OSError("first address unavailable")
            clock[0] += self.timeout
            raise TimeoutError("second address timed out")

        def close(self):
            self.closed = True

    monkeypatch.setattr(browser.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(browser.socket, "getaddrinfo", lambda *a: [
        (socket.AF_INET, socket.SOCK_STREAM, 0, "", address) for address in addresses
    ])
    monkeypatch.setattr(browser.socket, "socket", Candidate)
    with pytest.raises(TimeoutError, match="handshake timed out"):
        browser._WebSocket("ws://localhost:1234/devtools", timeout=3)
    assert attempts == [(addresses[0], 3), (addresses[1], 1)]
    assert clock[0] == 3
    assert all(candidate.closed for candidate in sockets)


def test_connect_fallback_uses_remaining_handshake_budget(monkeypatch):
    clock = [0.0]
    sockets = []

    class Candidate(FakeSocket):
        def __init__(self, *args):
            super().__init__([HANDSHAKE])
            sockets.append(self)

        def connect(self, address):
            if address[0] == "127.0.0.1":
                clock[0] += 2
                raise OSError("first address unavailable")
            assert self.timeout == 1
            clock[0] += 0.5

    monkeypatch.setattr(browser.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(browser.socket, "getaddrinfo", lambda *a: [
        (socket.AF_INET, socket.SOCK_STREAM, 0, "", (address, 1234))
        for address in ("127.0.0.1", "127.0.0.2")
    ])
    monkeypatch.setattr(browser.socket, "socket", Candidate)
    client = browser._WebSocket("ws://localhost:1234/devtools", timeout=3)
    assert sockets[0].closed
    assert not sockets[1].closed
    assert client.socket.timeout == 0.5


def test_handshake_byte_drip_cannot_reset_absolute_deadline(monkeypatch):
    sock, clock = setup_socket(monkeypatch, [])

    def drip(size):
        clock[0] += 1
        return b"x"

    monkeypatch.setattr(sock, "recv", drip)
    with pytest.raises(TimeoutError, match="handshake timed out"):
        browser._WebSocket("ws://127.0.0.1:1234/devtools", timeout=3)
    assert clock[0] == 3
    assert sock.closed


def test_frame_body_byte_drip_cannot_reset_absolute_deadline(monkeypatch):
    sock, clock = setup_socket(monkeypatch, [HANDSHAKE])
    client = browser._WebSocket("ws://127.0.0.1:1234/devtools", timeout=3)
    chunks = iter([b"\x81\x0a", b"a", b"b", b"c"])

    def drip(size):
        clock[0] += 1
        return next(chunks)

    monkeypatch.setattr(sock, "recv", drip)
    with pytest.raises(TimeoutError, match="Page.enable"):
        client.call("Page.enable")
    assert clock[0] == 3
    assert sock.closed
