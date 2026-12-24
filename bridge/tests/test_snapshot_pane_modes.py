"""A replay must leave a later viewer in the pane's mouse mode (2026-10-02).

capture-pane returns text only. A viewer learns the pane's modes from live
output; the first one usually gets them from the redraw its attach resize
causes, but a second viewer (another tab, the app, a pane window, a reload)
attaches at the size already claimed and nothing redraws. Claude Code (tui:
fullscreen) tracks the mouse, so in that viewer the wheel never reached it and
its transcript could not be scrolled back. Measured on 2026-10-02 against a
real Claude Code 2.1.287 in a throwaway tmux: the second viewer had
mouseTrackingMode "none" before this change and "any" after it, and the wheel
scrolled the transcript.

The replay text is left exactly as it was; the on-modes tmux reports are added
at its end. An earlier, larger version also rebuilt the screen (alternate
buffer, reset, held delivery) and each review round found a new race in it;
these tests pin that the text and delivery stay as before.

Run from bridge/: ``python -m pytest tests/test_snapshot_pane_modes.py``.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
import subprocess
import sys
import time
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from control_server import (  # noqa: E402
    PANE_MODE_SEQUENCES,
    CommandResult,
    ControlConfig,
    PaneInfo,
    TmuxControlBridge,
)

PANE = PaneInfo(
    pane_id="%1",
    window_id="@1",
    session_id="$1",
    window_index="0",
    pane_index="0",
    width=20,
    height=3,
    active=True,
    window_name="claude",
    current_command="claude",
)


class FakeBridge(TmuxControlBridge):
    def __init__(self, screen: list[str], state: str | None) -> None:
        super().__init__(
            ControlConfig(
                host="127.0.0.1", port=0, session="orrery-test", tmux_bin="tmux"
            )
        )
        self.panes = {PANE.pane_id: PANE}
        self._screen = screen
        self._state = state
        self.sent: list[list[str]] = []
        self.master_fd = 123  # _write_master above records bytes, never touches an OS fd

    async def _write_master(self, payload):
        import shlex
        self.sent.append(shlex.split(payload.decode().strip()))

    async def send_command(self, args: list[str], **options: Any) -> CommandResult | None:
        if args[0] == "capture-pane":
            result = CommandResult(ok=True, lines=list(self._screen))
            if observe := options.get("on_ack"):
                observe(result)
            return result
        if args[0] == "display-message":
            if self._state is None:
                return CommandResult(ok=False, lines=[])
            return CommandResult(ok=True, lines=[self._state])
        if args[0] == "send-keys":
            self.sent.append(args)
            return None
        raise AssertionError(f"unexpected tmux command {args}")


def _state(cursor: tuple[int, int], **flags: str) -> str:
    values = [str(cursor[0]), str(cursor[1])]
    values += [flags.get(flag, "0") for flag in PANE_MODE_SEQUENCES]
    return "\t".join(values)


def _replay(screen: list[str], state: str | None, history: list[str] = ()) -> str:
    bridge = FakeBridge(screen, state)
    if history:
        bridge._restored_history[PANE.pane_id] = list(history)
    return asyncio.run(bridge.capture_pane(PANE.pane_id))


FULLSCREEN = dict(mouse_all_flag="1", mouse_sgr_flag="1")


def test_a_mouse_tracking_tui_gets_its_mouse_mode_at_the_end():
    replay = _replay(["transcript", "", "> "], _state((2, 2), **FULLSCREEN))
    assert replay == "transcript\r\n\r\n> \x1b[?1003h\x1b[?1006h\r\x1b[2C"


def test_the_text_is_what_it_was_before():
    """Same text, same cursor walk-back as before this change: only the
    on-modes are inserted ahead of the walk-back."""
    plain = _replay(["$ ls", "a b", "$ "], _state((2, 2)), history=["older"])
    moded = _replay(["$ ls", "a b", "$ "], _state((2, 2), **FULLSCREEN),
                    history=["older"])
    assert plain == "older\r\n$ ls\r\na b\r\n$ \r\x1b[2C"
    assert moded.replace("\x1b[?1003h\x1b[?1006h", "") == plain


def test_nothing_is_reset_cleared_or_switched():
    replay = _replay(["x", "", ""], _state((0, 0), **FULLSCREEN,
                     keypad_cursor_flag="1", keypad_flag="1"))
    for sequence in ("\x1bc", "\x1b[?1049", "\x1b[2J", "\x1b[3J", "2004"):
        assert sequence not in replay
    # Nothing is turned off, so a mode live output turned on is kept. (An "on"
    # here can still undo a newer "off"; that race is a known limit.)
    assert not re.search(r"\x1b\[\?\d+l|\x1b>", replay)


def test_keypad_modes_are_carried():
    replay = _replay(["x", "", ""], _state((0, 0), keypad_cursor_flag="1",
                     keypad_flag="1"))
    assert "\x1b[?1h\x1b=" in replay


def test_a_classic_mouse_mode_is_carried():
    replay = _replay(["x", "", ""], _state((0, 0), mouse_standard_flag="1"))
    assert "\x1b[?1000h" in replay
    assert "\x1b[?1006h" not in replay


def test_a_blank_screen_still_gets_its_modes():
    """A TUI that turned its modes on and has not drawn yet."""
    assert _replay(["", "", ""], _state((0, 0), **FULLSCREEN)) == (
        "\x1b[?1003h\x1b[?1006h\x1b[1;1H"
    )


def test_a_blank_plain_screen_replays_only_the_cursor():
    assert _replay(["", "", ""], _state((0, 0))) == "\x1b[1;1H"


def test_a_tmux_without_the_flags_replays_as_before():
    # Formats an older tmux does not know expand to "" and count as off.
    replay = _replay(["$ ", "", ""], "1\t0" + "\t" * len(PANE_MODE_SEQUENCES))
    assert replay == "$ \r\n\r\n\x1b[2A\r\x1b[1C"


def test_a_failed_state_query_replays_the_text():
    assert _replay(["$ ", "", ""], None) == "$ \r\n\r\n"


# --- classic mouse ----------------------------------------------------------

# A classic wheel-up report at column 193: Cb = 32+64, Cx = 32+193 (0xE1).
CLASSIC_WHEEL = "\x1b[M`\xe1!"
BRACKETED_PASTE = "\x1b[200~first\rsecond\x1b[201~"


def _sent_bytes(bridge: FakeBridge) -> bytes:
    return bytes(
        int(value, 16) for args in bridge.sent for value in args[args.index("-H") + 1 :]
    )


def _input(data: str, **extra: Any) -> FakeBridge:
    bridge = FakeBridge([], None)
    asyncio.run(
        bridge.handle_client_message(
            {"type": "input", "paneId": PANE.pane_id, "data": data, **extra}
        )
    )
    return bridge


def test_binary_input_reaches_tmux_byte_for_byte():
    assert _sent_bytes(_input(CLASSIC_WHEEL, binary=True)) == b"\x1b[M`\xe1!"


def test_text_input_is_still_utf8():
    assert _sent_bytes(_input("é")) == "é".encode()
    assert _sent_bytes(_input(BRACKETED_PASTE)) == BRACKETED_PASTE.encode()


def test_binary_input_that_is_not_bytes_is_dropped():
    assert _input("あ", binary=True).sent == []


def test_the_cockpit_forwards_binary_reports_as_binary():
    html = (Path(__file__).resolve().parent.parent / "cockpit.html").read_text(
        encoding="utf-8"
    )
    assert re.search(
        r"term\.onBinary\(data=>\{if\(activeId===meta\.paneId\)"
        r"send\(\{type:\"input\",paneId:meta\.paneId,data,binary:true\}\);\}\);",
        html,
    )


@pytest.mark.skipif(shutil.which("tmux") is None, reason="no tmux")
@pytest.mark.parametrize(
    "data,binary",
    [(CLASSIC_WHEEL, True), (BRACKETED_PASTE, False)],
    ids=["classic-wheel", "bracketed-paste"],
)
def test_input_reaches_the_programs_stdin(tmp_path, data, binary):
    """send-keys -H with the bytes the bridge builds, on a private tmux server:
    the program reads exactly what xterm produced."""
    expected = data.encode("latin-1" if binary else "utf-8")
    out = tmp_path / "stdin.bin"
    reader = (
        "import os,tty,time;tty.setraw(0);b=b'';t=time.time()\n"
        f"while len(b)<{len(expected)} and time.time()-t<5: b+=os.read(0,64)\n"
        f"open({str(out)!r},'wb').write(b)"
    )
    tmux = ["tmux", "-L", f"orrery-modes-{os.getpid()}", "-f", "/dev/null"]
    env = {k: v for k, v in os.environ.items() if k != "TMUX"}
    subprocess.run(
        tmux + ["new-session", "-d", "-s", "modes", sys.executable, "-c", reader],
        check=True,
        env=env,
    )
    try:
        time.sleep(0.5)
        bridge = FakeBridge([], None)
        asyncio.run(bridge.send_input(PANE.pane_id, data, binary=binary))
        for args in bridge.sent:
            subprocess.run(
                tmux + [args[0], "-t", "modes", *args[3:]], check=True, env=env
            )
        deadline = time.time() + 5
        while time.time() < deadline and not (out.exists() and out.stat().st_size):
            time.sleep(0.1)
        assert out.read_bytes() == expected
    finally:
        subprocess.run(tmux + ["kill-server"], env=env, capture_output=True)



def test_initial_replay_shows_the_latest_screen_and_preserves_scroll_up():
    node = shutil.which("node")
    if node is None:
        pytest.skip("node unavailable")
    vendor = Path(__file__).resolve().parents[1] / "vendor/xterm-5.5.0/xterm.js"
    replay = _replay(["latest text", "", "> "], _state((2, 2)),
                     history=[f"history {i}" for i in range(1000)])
    check = """
global.self=global;
const {Terminal}=require(process.argv[1]);
const terminal=new Terminal({cols:20,rows:3,scrollback:6000});
terminal.write(JSON.parse(process.argv[2]),()=>{
  terminal.scrollToBottom();
  const buffer=terminal.buffer.active;
  const latest=buffer.getLine(buffer.viewportY).translateToString(true);
  const earliest=buffer.getLine(0).translateToString(true);
  console.log(JSON.stringify({latest,earliest,scrollback:buffer.baseY}));
});
"""
    result = subprocess.run([node, "-e", check, str(vendor), json.dumps(replay)],
                            check=True, capture_output=True, text=True)
    assert json.loads(result.stdout) == {
        "latest": "latest text", "earliest": "history 0", "scrollback": 1000,
    }



@pytest.mark.parametrize(("succeeded", "cursor"), [(True, "0\t0"), (False, "0\t0"), (True, None)])
def test_attach_distinguishes_an_empty_screen_from_a_refused_capture(succeeded, cursor):
    class EmptyBridge(FakeBridge):
        async def send_command(self, args, **options):
            if args[0] == "capture-pane":
                return CommandResult(ok=succeeded, lines=[])
            return await super().send_command(args, **options)

    class Peer:
        def __init__(self):
            self.events = []

        async def send(self, data):
            self.events.append(json.loads(data))

    async def scenario():
        bridge = EmptyBridge([], cursor)
        peer = Peer()
        bridge.clients.add(peer)
        if not succeeded or cursor is None:
            with pytest.raises(RuntimeError):
                await bridge.send_snapshot(peer)
            assert peer.events == []
        else:
            await bridge.send_snapshot(peer)
            assert peer.events[0]["type"] == "reset"
            assert peer.events[1]["snapshot"] and peer.events[1]["data"] == "\x1b[1;1H"

    asyncio.run(scenario())


def test_attach_replays_output_after_each_panes_capture_in_order():
    other = replace(PANE, pane_id="%2", pane_index="1")

    class Peer:
        def __init__(self):
            self.events = []

        async def send(self, data):
            event = json.loads(data)
            self.events.append(event)
            if event["type"] == "reset":
                bridge._record_and_broadcast("%1", "during reset")
            await asyncio.sleep(0)

    class ActiveBridge(TmuxControlBridge):
        advanced_second = False

        async def _write_master(self, data):
            command = data.decode()
            pane_id = "%1" if "%1" in command else "%2"
            capture = "capture-pane" in command
            if capture and pane_id == "%2" and not self.advanced_second:
                self.advanced_second = True
                self._record_and_broadcast("%1", "while second pane captured")
                self._record_and_broadcast("%2", "already included in second snapshot")
                await asyncio.sleep(0)
            self._handle_line("%begin 1 2 0")
            self._handle_line(f"screen {pane_id}" if capture else "0\t0")
            self._handle_line("%end 1 2 0")
            if capture and pane_id == "%1":
                # In the same fd read as the ACK. The snapshot coroutine does
                # not resume between these two notifications.
                self._record_and_broadcast("%1", "immediately after capture")

    async def scenario():
        nonlocal bridge
        bridge = ActiveBridge(ControlConfig("127.0.0.1", 0, "fixture", "unused"))
        bridge.master_fd = 100
        bridge.panes = {"%1": PANE, "%2": other}
        peer = Peer()
        bridge.clients.add(peer)
        await bridge.send_snapshot(peer)
        await asyncio.sleep(0)
        assert [event["type"] for event in peer.events] == ["reset"] + ["output"] * 5
        assert [event["paneId"] for event in peer.events[1:]] == ["%1", "%2", "%1", "%1", "%1"]
        assert [event["data"] for event in peer.events[3:]] == [
            "immediately after capture", "while second pane captured", "during reset",
        ]

    bridge = None
    asyncio.run(scenario())


@pytest.mark.parametrize("after_capture", [False, True])
def test_attach_output_limit_applies_only_to_uncaptured_output_and_keeps_peer_open(after_capture, monkeypatch):
    from control_server import SNAPSHOT_OUTPUT_LIMIT, SnapshotOutputOverflow
    import orrery_backend as backend

    class Peer:
        def __init__(self):
            self.events = []
            self.closes = []

        async def send(self, data):
            self.events.append(json.loads(data))

        async def close(self, **options):
            self.closes.append(options)

    class ActiveBridge(backend.SessionTmuxBridge):
        injected = False

        async def _write_master(self, data):
            capture = "capture-pane" in data.decode()
            overflow = "x" * (SNAPSHOT_OUTPUT_LIMIT + 1)
            if capture and not after_capture and not self.injected:
                self.injected = True
                self._record_and_broadcast("%1", overflow)
            self._handle_line("%begin 1 2 0")
            self._handle_line("latest" if capture else "0\t0")
            self._handle_line("%end 1 2 0")
            if capture and after_capture:
                self._record_and_broadcast("%1", overflow)

    async def scenario():
        bridge = ActiveBridge(ControlConfig("127.0.0.1", 0, "active", "unused"))
        other = backend.SessionTmuxBridge(ControlConfig("127.0.0.1", 0, "other", "unused"))
        bridge.master_fd = 100
        bridge.panes = {"%1": PANE}
        manager = backend.SessionBridgeManager("unused")
        manager.states = {"active": backend.SessionState(bridge), "other": backend.SessionState(other)}
        monkeypatch.setattr(backend, "tmux_session_exists", lambda *_: True)

        async def known_state(session, **options):
            return manager.states[session]

        monkeypatch.setattr(manager, "_ensure_bridge", known_state)
        peer, attached = Peer(), set()
        await manager.attach(peer, attached, "other")
        if after_capture:
            with pytest.raises(SnapshotOutputOverflow):
                await manager.attach(peer, attached, "active")
            assert attached == {"other"} and peer not in bridge.clients
        else:
            await manager.attach(peer, attached, "active")
            assert attached == {"active", "other"}
            assert [event["type"] for event in peer.events if event["session"] == "active"] == [
                "reset", "output",
            ]
        other._record_and_broadcast("%9", "other session continues")
        await asyncio.sleep(0)
        assert peer.closes == []
        assert peer.events[-1]["session"] == "other"
        assert peer.events[-1]["data"] == "other session continues"

    asyncio.run(scenario())


@pytest.mark.parametrize(("screen", "cursor", "live", "expected", "expected_cursor"), [
    (["", "", ""], (1, 1), "Y", ["", " Y", ""], (2, 1)),
    (["alpha", "beta", "gamma"], (5, 2), "\r\ndelta", ["alpha", "beta", "gamma", "delta"], (5, 2)),
], ids=["blank-screen-cursor", "no-duplicate-scrollback"])
def test_xterm_replays_post_capture_output_from_the_same_screen_and_history(
    screen, cursor, live, expected, expected_cursor,
):
    from control_server import PaneRecorder

    node = shutil.which("node")
    if node is None:
        pytest.skip("node unavailable")
    vendor = Path(__file__).resolve().parents[1] / "vendor/xterm-5.5.0/xterm.js"

    class Peer:
        def __init__(self):
            self.output = []

        async def send(self, data):
            event = json.loads(data)
            if event["type"] == "output":
                self.output.append(event["data"])

    class ScriptedBridge(TmuxControlBridge):
        async def _write_master(self, data):
            capture = "capture-pane" in data.decode()
            self._handle_line("%begin 1 2 0")
            for line in screen if capture else [_state(cursor)]:
                self._handle_line(line)
            self._handle_line("%end 1 2 0")
            if capture:
                # Both notifications arrive before the snapshot coroutine resumes.
                self._record_and_broadcast(PANE.pane_id, live)

    async def attach():
        bridge = ScriptedBridge(ControlConfig("127.0.0.1", 0, "fixture", "unused"))
        bridge.master_fd = 100
        bridge.panes = {PANE.pane_id: PANE}
        recorder = PaneRecorder.create(PANE.width, PANE.height)
        recorder.feed("\r\n".join(screen) if any(screen) else "\x1b[2;2H")
        bridge._pane_recorders[PANE.pane_id] = recorder
        peer = Peer()
        bridge.clients.add(peer)
        await bridge.send_snapshot(peer)
        return peer.output

    script = """
global.self=global;
const {Terminal}=require(process.argv[1]);
const term=new Terminal({cols:20,rows:3,scrollback:100});
for(const chunk of JSON.parse(process.argv[2]))term.write(chunk);
term.write('',()=>{
  const buffer=term.buffer.active;
  const lines=Array.from({length:buffer.length},(_,i)=>buffer.getLine(i).translateToString(true));
  console.log(JSON.stringify([lines,[buffer.cursorX,buffer.cursorY]]));
});
"""
    result = subprocess.check_output(
        [node, "-e", script, str(vendor), json.dumps(asyncio.run(attach()))],
        text=True, timeout=10,
    )
    assert json.loads(result) == [expected, list(expected_cursor)]


def test_initial_snapshot_defers_pane_updates_without_stalling_existing_viewers():
    class Peer:
        def __init__(self):
            self.events = []

        async def send(self, data):
            self.events.append(json.loads(data))

    class RefreshDuringCapture(FakeBridge):
        async def capture_pane(self, pane_id, *, snapshot=None, deadline=None):
            await self.broadcast({"type": "update", "pane": PANE.to_json()})
            return await super().capture_pane(pane_id, snapshot=snapshot, deadline=deadline)

    async def scenario():
        bridge = RefreshDuringCapture(["screen"], "0\t0")
        old, new = Peer(), Peer()
        bridge.clients.add(old)
        await bridge.send_snapshot(old)
        old.events.clear()
        bridge.clients.add(new)
        await bridge.send_snapshot(new)
        assert [event["type"] for event in new.events] == ["reset", "output"]
        assert [event["type"] for event in old.events] == ["update"]
        await bridge.broadcast({"type": "update", "pane": PANE.to_json()})
        assert new.events[-1]["type"] == "update"
        await bridge.send_snapshot(new)
        assert [event["type"] for event in new.events[-3:]] == ["update", "reset", "output"]

    asyncio.run(scenario())


@pytest.mark.parametrize("change", ["add", "close"])
def test_initial_snapshot_rejects_a_topology_change_during_capture(change):
    other = replace(PANE, pane_id="%2", pane_index="1")

    class Peer:
        def __init__(self):
            self.events = []

        async def send(self, data):
            self.events.append(json.loads(data))

    class TopologyChangeDuringCapture(FakeBridge):
        armed = False
        changed = False

        async def capture_pane(self, pane_id, *, snapshot=None, deadline=None):
            capture = await super().capture_pane(pane_id, snapshot=snapshot, deadline=deadline)
            if self.armed and not self.changed:
                self.changed = True
                if change == "add":
                    self.panes[other.pane_id] = other
                    await self.broadcast({"type": "add", "pane": other.to_json()})
                else:
                    self.panes.pop(pane_id)
                    await self.broadcast({"type": "close", "paneId": pane_id})
            return capture

    async def scenario():
        bridge = TopologyChangeDuringCapture(["screen"], "0\t0")
        old, new = Peer(), Peer()
        bridge.clients.add(old)
        await bridge.send_snapshot(old)
        old.events.clear()
        bridge.armed = True
        bridge.clients.add(new)
        with pytest.raises(RuntimeError, match="terminal view changed during capture"):
            await bridge.send_snapshot(new)
        # The new peer never got a stale topology, and the event it was not
        # shown before the rejected reset was still delivered to the old peer.
        assert new.events == []
        assert [event["type"] for event in old.events] == [change]
        assert bridge._snapshot_output == {}

    asyncio.run(scenario())


def test_initial_snapshot_delivers_a_pane_change_after_the_reset():
    other = replace(PANE, pane_id="%2", pane_index="1")

    class Peer:
        def __init__(self, bridge):
            self.bridge = bridge
            self.events = []

        async def send(self, data):
            event = json.loads(data)
            self.events.append(event)
            if event["type"] == "reset":
                # refresh_panes runs while the reset is being written. Its
                # broadcast waits for this peer's send lock, so it lands after
                # the reset rather than ahead of it.
                self.bridge.panes[other.pane_id] = other
                asyncio.create_task(
                    self.bridge.broadcast({"type": "add", "pane": other.to_json()})
                )

    async def scenario():
        bridge = FakeBridge(["screen"], "0\t0")
        peer = Peer(bridge)
        bridge.clients.add(peer)
        await bridge.send_snapshot(peer)
        await asyncio.sleep(0)
        types = [event["type"] for event in peer.events]
        assert types[0] == "reset"
        assert types.index("add") > types.index("reset")
        assert bridge._snapshot_output == {}

    asyncio.run(scenario())


# --- transient capture retries and stale tab error clearing (#9197) ----------


class _RevisionedBridge(FakeBridge):
    """Simulates a pane whose revision advances while redrawing or streaming."""

    def __init__(self, mismatches_before_match: int | None, *, command: str = "codex",
                 overflow_on_attempt: int | None = None, close_on_attempt: int | None = None) -> None:
        super().__init__(["settled"], "0\t0")
        self.panes = {PANE.pane_id: replace(PANE, current_command=command)}
        self._mismatches = mismatches_before_match
        self._overflow_on = overflow_on_attempt
        self._close_on = close_on_attempt
        self._snapshot_ref = None
        self.attempts = 0
        self.screens_seen: list[str] = []

    async def send_command(self, args: list[str], **options: Any) -> CommandResult | None:
        if args[0] == "display-message":
            self.attempts += 1
            return CommandResult(ok=True, lines=[self._state], revision=(1, self.attempts * 10))
        if args[0] == "capture-pane":
            attempt = self.attempts - 1
            if self._overflow_on == attempt and self._snapshot_ref is not None:
                self._snapshot_ref.overflow = True
            if self._close_on == attempt:
                self._closed = True
            matched = self._mismatches is not None and attempt >= self._mismatches
            rev = (1, self.attempts * 10) if matched else (1, self.attempts * 10 + 1)
            line = f"settled-{self.attempts}" if matched else f"mid-redraw-{self.attempts}"
            self.screens_seen.append(line)
            result = CommandResult(ok=True, lines=[line, "", ""], revision=rev)
            if matched and (observe := options.get("on_ack")):
                observe(result)
            return result
        return await super().send_command(args, **options)


def test_capture_pane_retries_with_backoff_during_resize_redraw(monkeypatch):
    """A TUI redrawing after resize shifts revision across the first 3 reads.
    capture_pane backs off, retries strictly by revision, and returns only the
    matching settled screen (never a mismatched earlier capture)."""
    clock = [100.0]
    sleeps: list[float] = []

    async def fake_sleep(delay: float) -> None:
        sleeps.append(delay)
        clock[0] += delay

    monkeypatch.setattr(time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(asyncio, "sleep", fake_sleep)
    bridge = _RevisionedBridge(mismatches_before_match=3)
    capture = asyncio.run(bridge.capture_pane(PANE.pane_id))
    assert capture == "settled-4\r\n\r\n\x1b[2A\r"
    assert bridge.attempts == 4
    assert len(sleeps) == 3
    assert all(delay > 0 for delay in sleeps)
    assert sum(sleeps) < 1.0


def test_capture_pane_survives_burst_output_and_gives_up_boundedly(monkeypatch):
    """Brief burst output settles within the shared deadline; nonstop or slow
    output stops at the budget instead of multiplying latency."""
    import control_server

    clock = [100.0]
    sleeps: list[float] = []

    async def fake_sleep(delay: float) -> None:
        sleeps.append(delay)
        clock[0] += delay

    monkeypatch.setattr(time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(asyncio, "sleep", fake_sleep)
    burst = _RevisionedBridge(mismatches_before_match=5)
    capture = asyncio.run(burst.capture_pane(PANE.pane_id))
    assert capture == "settled-6\r\n\r\n\x1b[2A\r"
    assert burst.attempts == 6
    assert len(sleeps) == 5

    # Nonstop fast mismatches stop at CAPTURE_RETRY_BUDGET.
    clock[0] = 200.0
    sleeps.clear()
    nonstop = _RevisionedBridge(mismatches_before_match=None)

    class Peer:
        async def send(self, data):
            raise AssertionError("must not publish a snapshot on failed capture")

    nonstop.clients.add(Peer())
    with pytest.raises(RuntimeError, match="terminal screen capture failed"):
        asyncio.run(nonstop.send_snapshot(next(iter(nonstop.clients))))
    assert sum(sleeps) == pytest.approx(control_server.CAPTURE_RETRY_BUDGET)
    assert sum(sleeps) < 1.0

    # Under heavy load where one round-trip already exceeds the budget, do not
    # retry again or add more sleeps.
    clock[0] = 300.0
    sleeps.clear()

    class SlowBurstBridge(_RevisionedBridge):
        async def send_command(self, args: list[str], **options: Any) -> CommandResult | None:
            if args[0] == "capture-pane":
                clock[0] += 0.8
            return await super().send_command(args, **options)

    slow = SlowBurstBridge(mismatches_before_match=None)
    slow_peer = Peer()
    slow.clients.add(slow_peer)
    with pytest.raises(RuntimeError, match="terminal screen capture failed"):
        asyncio.run(slow.send_snapshot(slow_peer))
    assert slow.attempts == 1
    assert sleeps == []


def test_send_snapshot_shares_deadline_across_panes(monkeypatch):
    """Multiple panes share one deadline instead of adding waits per pane."""
    import control_server

    clock = [100.0]
    sleeps: list[float] = []

    async def fake_sleep(delay: float) -> None:
        sleeps.append(delay)
        clock[0] += delay

    monkeypatch.setattr(time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(asyncio, "sleep", fake_sleep)

    other = replace(PANE, pane_id="%2", pane_index="1")

    class TwoPaneBridge(FakeBridge):
        def __init__(self):
            super().__init__(["ok"], "0\t0")
            self.panes = {PANE.pane_id: PANE, other.pane_id: other}
            self.calls = {PANE.pane_id: 0, other.pane_id: 0}

        async def send_command(self, args: list[str], **options: Any) -> CommandResult | None:
            pane_id = args[args.index("-t") + 1]
            if args[0] == "display-message":
                self.calls[pane_id] += 1
                return CommandResult(ok=True, lines=[self._state], revision=(1, self.calls[pane_id]))
            if args[0] == "capture-pane":
                if pane_id == PANE.pane_id:
                    clock[0] += 0.68  # consumes nearly the whole shared budget
                    result = CommandResult(ok=True, lines=["p1", "", ""], revision=(1, self.calls[pane_id]))
                    if observe := options.get("on_ack"):
                        observe(result)
                    return result
                return CommandResult(ok=True, lines=["p2", "", ""], revision=(1, self.calls[pane_id] + 99))
            return await super().send_command(args, **options)

    class Peer:
        async def send(self, data):
            raise AssertionError("must not publish snapshot")

    bridge = TwoPaneBridge()
    peer = Peer()
    bridge.clients.add(peer)
    with pytest.raises(RuntimeError, match="terminal screen capture failed"):
        asyncio.run(bridge.send_snapshot(peer))
    assert sum(sleeps) <= control_server.CAPTURE_RETRY_BUDGET + 1e-9
    assert bridge.calls[other.pane_id] <= 2


@pytest.mark.parametrize(
    "changes",
    [
        {"width": 40, "height": 10},
        {"width": 40, "height": 10, "active": False, "window_name": "renamed",
         "current_command": "node", "alternate_on": True, "mouse_tracking": True},
    ],
)
def test_send_snapshot_retries_on_same_pane_metadata_change_and_clears_stale_buffer(changes):
    """When the pane identities stay the same (only size or metadata like
    active/window_name/current_command/mode changes) during capture, retry
    within the same deadline, drop pre-retry buffered output, and publish the
    updated PaneInfo."""
    class Peer:
        def __init__(self):
            self.events = []

        async def send(self, data):
            self.events.append(json.loads(data))

    class ChangeDuringCapture(FakeBridge):
        changed = False

        async def capture_pane(self, pane_id, *, snapshot=None, deadline=None):
            capture = await super().capture_pane(pane_id, snapshot=snapshot, deadline=deadline)
            if not self.changed:
                self.changed = True
                self.panes[pane_id] = replace(self.panes[pane_id], **changes)
                self._record_and_broadcast(pane_id, "stale-before-retry")
            return capture

    async def scenario():
        bridge = ChangeDuringCapture(["after-change"], "0\t0")
        peer = Peer()
        bridge.clients.add(peer)
        await bridge.send_snapshot(peer)
        assert peer.events[0]["type"] == "reset"
        published = peer.events[0]["panes"][0]
        if "width" in changes:
            assert published["width"] == changes["width"]
            assert published["height"] == changes["height"]
        if "window_name" in changes:
            assert published["windowName"] == changes["window_name"]
            assert published["currentCommand"] == changes["current_command"]
            assert published["active"] is changes["active"]
            assert published["alternateOn"] is changes["alternate_on"]
            assert published["mouseTracking"] is changes["mouse_tracking"]
        assert all("stale-before-retry" not in ev.get("data", "") for ev in peer.events)

    asyncio.run(scenario())


@pytest.mark.parametrize("moved", [False, True])
def test_snapshot_uses_the_size_of_the_settled_attempt_at_deadline(monkeypatch, moved):
    """A resize during backoff must not invalidate a later stable capture."""
    import control_server

    bridge = _RevisionedBridge(mismatches_before_match=1)
    clock = 0.0
    events = []

    async def resize(delay):
        nonlocal clock
        clock = control_server.CAPTURE_RETRY_BUDGET
        bridge.panes[PANE.pane_id] = replace(PANE, height=5, session_id="$2" if moved else PANE.session_id)

    class Peer:
        async def send(self, data):
            events.append(json.loads(data))

    monkeypatch.setattr(time, "monotonic", lambda: clock)
    monkeypatch.setattr(asyncio, "sleep", resize)
    peer = Peer()
    bridge.clients.add(peer)
    if moved:
        with pytest.raises(RuntimeError, match="terminal view changed during capture"):
            asyncio.run(bridge.send_snapshot(peer))
        assert not events
        return
    asyncio.run(bridge.send_snapshot(peer))
    assert bridge.attempts == 2
    assert [event["type"] for event in events] == ["reset", "output"]
    assert events[0]["panes"][0]["height"] == 5
    assert events[1]["data"] == "settled-2\r\n\r\n\r\n\r\n\x1b[4A\r"


def test_capture_pane_stops_retrying_on_snapshot_overflow_or_close(monkeypatch):
    """Overflow and bridge close abort retries immediately without sleeping."""
    from control_server import SnapshotOutput, SnapshotOutputOverflow

    sleeps: list[float] = []

    async def fake_sleep(delay: float) -> None:
        sleeps.append(delay)

    monkeypatch.setattr(asyncio, "sleep", fake_sleep)

    overflow_bridge = _RevisionedBridge(mismatches_before_match=None, overflow_on_attempt=0)

    class Peer:
        async def send(self, data):
            raise AssertionError("must not send snapshot on overflow")

    peer = Peer()
    overflow_bridge.clients.add(peer)
    orig_capture = overflow_bridge.capture_pane

    async def attach_ref(pane_id, *, snapshot=None, deadline=None):
        overflow_bridge._snapshot_ref = snapshot
        return await orig_capture(pane_id, snapshot=snapshot, deadline=deadline)

    overflow_bridge.capture_pane = attach_ref
    with pytest.raises(SnapshotOutputOverflow):
        asyncio.run(overflow_bridge.send_snapshot(peer))
    assert overflow_bridge.attempts == 1
    assert sleeps == []

    closed_bridge = _RevisionedBridge(mismatches_before_match=None, close_on_attempt=0)
    assert asyncio.run(closed_bridge.capture_pane(PANE.pane_id, snapshot=SnapshotOutput(False))) is None
    assert closed_bridge.attempts == 1
    assert sleeps == []


def test_capture_pane_has_no_per_harness_difference(monkeypatch):
    """All harnesses share the exact same tmux capture_pane retry path."""
    async def fake_sleep(_delay: float) -> None:
        return None

    monkeypatch.setattr(asyncio, "sleep", fake_sleep)
    results = {
        cmd: asyncio.run(_RevisionedBridge(mismatches_before_match=3, command=cmd).capture_pane(PANE.pane_id))
        for cmd in ("claude", "codex", "gemini", "hermes", "dsh", "agy")
    }
    assert len(set(results.values())) == 1 and next(iter(results.values())) == "settled-4\r\n\r\n\x1b[2A\r"
