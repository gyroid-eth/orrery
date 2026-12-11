"""Exercise the attach/reset failure diagnostics without starting a bridge."""

import asyncio
import json
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import e2e_bridge  # noqa: E402


TARGET = "fixture-target"


class ScriptedWebSocket:
    def __init__(self, frames):
        self.frames = iter(frames)
        self.received = 0
        self.sent = []

    async def send(self, text):
        self.sent.append(json.loads(text))

    async def recv(self):
        frame = next(self.frames, None)
        if frame is None:
            return await asyncio.Future()
        self.received += 1
        return json.dumps(frame)


def test_attach_waits_for_reset_from_the_target():
    reset = {"type": "reset", "session": TARGET, "panes": [{"paneId": "%1"}]}
    socket = ScriptedWebSocket([
        {"type": "sessions"},
        {"type": "error", "message": "unscoped"},
        {"type": "error", "session": "other", "message": "backend is shutting down"},
        {"type": "reset", "session": "other"},
        reset,
    ])
    assert asyncio.run(e2e_bridge.attach_and_wait_for_reset(socket, TARGET)) == reset
    assert socket.sent == [{"type": "attach", "session": TARGET}]
    assert socket.received == 5


def test_attach_timeout_lists_only_relative_frame_metadata(monkeypatch):
    monkeypatch.setattr(e2e_bridge, "EVENT_TIMEOUT", 0.25)
    socket = ScriptedWebSocket([
        {"type": "sessions", "sessions": [{"session": "private-name"}]},
        {"type": "output", "session": TARGET, "data": "private-terminal-output"},
        {"type": "reset", "session": "other"},
        {"type": "private-custom-type", "session": TARGET, "environment": "private-environment"},
    ])
    with pytest.raises(AssertionError, match="timed out waiting for attach reset") as exc:
        asyncio.run(e2e_bridge.attach_and_wait_for_reset(socket, TARGET))
    message = str(exc.value)
    frames = re.findall(r"\+([0-9.]+)s ([\w-]+) \(target=(yes|no)\)", message)
    assert [(kind, matches) for _, kind, matches in frames] == [
        ("sessions", "no"), ("output", "yes"), ("reset", "no"), ("unknown", "yes"),
    ]
    times = [float(elapsed) for elapsed, _, _ in frames]
    assert times == sorted(times)
    assert "private-" not in message
    assert TARGET not in message


@pytest.mark.parametrize(("fields", "category"), [
    ({"message": f"tmux session not found: {TARGET}"}, "session-not-found"),
    ({"message": "failed to attach tmux session: TimeoutError"}, "recorder-attach-timeout"),
    ({"message": "failed to attach tmux session: private-error"}, "recorder-attach-failed"),
    ({"message": "maximum 12 attached sessions per client"}, "session-limit"),
    ({"message": "backend is shutting down"}, "backend-shutting-down"),
    ({"message": "terminal-unavailable"}, "terminal-unavailable"),
    ({"message": "TMUX_SOCKET_CHANGED"}, "TMUX_SOCKET_CHANGED"),
    ({"message": "FRESH_TARGET_VIEW_CHANGED"}, "FRESH_TARGET_VIEW_CHANGED"),
    ({"code": "TERMINAL_SNAPSHOT_OVERFLOW", "message": "private-detail"}, "TERMINAL_SNAPSHOT_OVERFLOW"),
    ({"code": "private-code", "message": "private-detail"}, "unknown-refusal"),
])
def test_attach_fails_on_target_error_before_reading_another_frame(fields, category):
    socket = ScriptedWebSocket([
        {"type": "error", "session": TARGET, **fields},
        {"type": "reset", "session": TARGET},
    ])
    with pytest.raises(AssertionError, match=rf"attach refused \({category}\)") as exc:
        asyncio.run(e2e_bridge.attach_and_wait_for_reset(socket, TARGET))
    assert socket.received == 1
    assert "error (target=yes)" in str(exc.value)
    assert TARGET not in str(exc.value)
    assert "private-" not in str(exc.value)


def test_attach_rejects_invalid_frame_without_its_payload():
    socket = ScriptedWebSocket([["private-payload"]])
    with pytest.raises(AssertionError, match="invalid frame while waiting for attach reset") as exc:
        asyncio.run(e2e_bridge.attach_and_wait_for_reset(socket, TARGET))
    assert "private-payload" not in str(exc.value)
    assert exc.value.__suppress_context__
