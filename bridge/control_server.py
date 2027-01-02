#!/usr/bin/env python3
"""Multi-pane tmux control-mode bridge for the ORRERY vertical slice."""

from __future__ import annotations

import argparse
import asyncio
import codecs
import contextlib
import ctypes
import hashlib
import json
import math
import os
import pty
import re
import signal
import subprocess
import sys
import tempfile
import time
import tty
import uuid
import weakref
from collections import deque
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import Any, Callable

import pyte
import websockets

from runtime_target import (
    LegacyTargetBoundary, TargetRefused, admit_creation, admit_command, require_target,
    startup_environment, tmux_argv, tmux_env,
)

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8780
DEFAULT_TEST_SESSION = "orrery-control-test"
RECORDER_HISTORY_LINES = 2000
SNAPSHOT_HISTORY_LINES = 1000
SNAPSHOT_OUTPUT_LIMIT = 512 * 1024
SNAPSHOT_EVENT_LIMIT = 4096
HISTORY_SCHEMA = 1
HISTORY_FLUSH_SECONDS = 30
HISTORY_RETENTION_SECONDS = 7 * 24 * 60 * 60
ORPHAN_HISTORY_RETENTION_SECONDS = 24 * 60 * 60
DEFAULT_HISTORY_DIR = "~/.orrery/history"
AGY_STEER_REFUSED = 'orrery-steer-proof-changed'
PANE_FORMAT = (
    "#{pane_id}\t#{window_id}\t#{session_id}\t#{window_index}\t"
    "#{pane_index}\t#{pane_width}\t#{pane_height}\t#{pane_active}\t"
    "#{window_name}\t#{pane_current_command}\t#{alternate_on}\t"
    "#{mouse_standard_flag}\t#{mouse_button_flag}\t#{mouse_all_flag}"
)
CLIENT_SIZE_FORMAT = (
    "#{client_control_mode}\t#{client_width}\t#{client_height}\t"
    "#{client_activity}"
)
# capture-pane returns text only, so a replay alone leaves a viewer that
# attached after the app turned on mouse tracking without it. The first viewer
# usually gets the mode anyway, from the redraw its attach resize causes; a
# second viewer (another tab, the app, a pane window, a reload) attaches at the
# size already claimed, nothing redraws, and the wheel never reaches the app:
# Claude Code (tui: fullscreen) and Codex track the mouse on the alternate
# screen, and neither could be scrolled back (2026-10-02 report).
# The replay therefore ends with the modes tmux reports as on. Only "on": the
# replay never turns off a mode the viewer's live output turned on. It can
# still turn back on a mode that live output switched off between the query
# and the replay's arrival, until the app sends that mode again.
PANE_MODE_SEQUENCES = {
    "mouse_standard_flag": "\x1b[?1000h",
    "mouse_button_flag": "\x1b[?1002h",
    "mouse_all_flag": "\x1b[?1003h",
    "mouse_sgr_flag": "\x1b[?1006h",
    "mouse_utf8_flag": "\x1b[?1005h",
    "keypad_cursor_flag": "\x1b[?1h",
    "keypad_flag": "\x1b=",
}
PANE_STATE_FORMAT = "\t".join(
    ["#{cursor_x}", "#{cursor_y}"] + [f"#{{{flag}}}" for flag in PANE_MODE_SEQUENCES]
)
CONTROL_REPLY_GRACE = 0.75
# Share one wall-clock retry budget across all panes in a snapshot so brief
# redraws/resizes recover without blowing up failure latency under heavy load
# or adding waits per pane.
CAPTURE_RETRY_BUDGET = 0.7
CAPTURE_RETRY_DELAYS = (0.02, 0.05, 0.1, 0.2, 0.3)


if sys.platform == "darwin":
    class _DarwinSiginfo(ctypes.Structure):
        # Darwin's siginfo_t from sys/signal.h. waitid writes the whole struct.
        _fields_ = [
            ("signo", ctypes.c_int), ("errno", ctypes.c_int), ("code", ctypes.c_int),
            ("pid", ctypes.c_int), ("uid", ctypes.c_uint), ("status", ctypes.c_int),
            ("addr", ctypes.c_void_p), ("value", ctypes.c_void_p),
            ("band", ctypes.c_long), ("pad", ctypes.c_ulong * 7),
        ]

    _darwin_waitid = ctypes.CDLL("/usr/lib/libSystem.B.dylib", use_errno=True).waitid
    _darwin_waitid.argtypes = (ctypes.c_int, ctypes.c_uint, ctypes.POINTER(_DarwinSiginfo), ctypes.c_int)
    _darwin_waitid.restype = ctypes.c_int


def pane_mode_sequences(fields: list[str]) -> str:
    """The on-modes in a PANE_STATE_FORMAT reply (after the cursor). A flag an
    older tmux does not know formats as empty and counts as off."""
    return "".join(
        sequence
        for sequence, value in zip(PANE_MODE_SEQUENCES.values(), fields[2:])
        if value == "1"
    )


class GuardedControlShortWrite(OSError):
    """The control client received a prefix without its command terminator."""


@dataclass(frozen=True)
class CommandResult:
    ok: bool
    lines: list[str]
    overflow: bool = False
    revision: tuple[int, int] | None = None
    clipped: bool = False


@dataclass
class SnapshotOutput:
    existing_view: bool
    captured_panes: dict[str, PaneInfo] = field(default_factory=dict)
    publishing: bool = False
    pending: deque[tuple[str, str]] = field(default_factory=deque)
    buffered_bytes: int = 0
    overflow: bool = False


class SnapshotOutputOverflow(RuntimeError):
    def __init__(self):
        super().__init__("Terminal snapshot output overflow. Select this session to reattach.")


@dataclass(frozen=True)
class PaneInfo:
    pane_id: str
    window_id: str
    session_id: str
    window_index: str
    pane_index: str
    width: int
    height: int
    active: bool
    window_name: str
    current_command: str
    alternate_on: bool | None = None
    mouse_tracking: bool | None = None

    def to_json(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["paneId"] = payload.pop("pane_id")
        payload["windowId"] = payload.pop("window_id")
        payload["sessionId"] = payload.pop("session_id")
        payload["windowIndex"] = payload.pop("window_index")
        payload["paneIndex"] = payload.pop("pane_index")
        payload["currentCommand"] = payload.pop("current_command")
        payload["alternateOn"] = payload.pop("alternate_on")
        payload["mouseTracking"] = payload.pop("mouse_tracking")
        payload["windowName"] = payload.pop("window_name")
        return payload


@dataclass(frozen=True)
class ControlConfig:
    host: str
    port: int
    session: str
    tmux_bin: str | LegacyTargetBoundary
    session_created: int | None = None
    history_dir: Path | None = None


@dataclass
class PaneRecorder:
    screen: pyte.HistoryScreen
    stream: pyte.Stream
    feed_count: int = 0
    flushed_feed_count: int = 0

    @classmethod
    def create(cls, columns: int, lines: int) -> PaneRecorder:
        screen = pyte.HistoryScreen(
            max(1, columns),
            max(1, lines),
            history=RECORDER_HISTORY_LINES,
        )
        return cls(screen=screen, stream=pyte.Stream(screen))

    def resize(self, columns: int, lines: int) -> None:
        self.screen.resize(lines=max(1, lines), columns=max(1, columns))

    def feed(self, data: str) -> None:
        self.stream.feed(data)
        self.feed_count += 1

    def history_lines(self, limit: int = SNAPSHOT_HISTORY_LINES) -> list[str]:
        rows = list(self.screen.history.top)[-limit:]
        return [
            "".join(row[column].data for column in range(
                min(max(row, default=-1) + 1, self.screen.columns)
            )).rstrip()
            for row in rows
        ]


def history_directory() -> Path:
    return Path(
        os.path.expanduser(
            os.environ.get("ORRERY_HISTORY_DIR", DEFAULT_HISTORY_DIR)
        )
    )


def history_file_path(history_dir: Path, session: str, pane_id: str) -> Path:
    digest = hashlib.sha256(
        f"{session}\0{pane_id}".encode()
    ).hexdigest()[:24]
    return history_dir / f"{digest}.json"


def log_history_error(action: str, path: Path, exc: BaseException) -> None:
    print(
        f"ORRERY history {action} failed for {path.name!r}: "
        f"{type(exc).__name__}: {exc}",
        file=sys.stderr,
        flush=True,
    )


def write_history_file(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    file_descriptor, temporary_name = tempfile.mkstemp(
        dir=path.parent,
        prefix=f".{path.name}.",
        suffix=".tmp",
    )
    try:
        with os.fdopen(file_descriptor, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, separators=(",", ":"))
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary_name, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.close(file_descriptor)
        with contextlib.suppress(OSError):
            os.unlink(temporary_name)
        raise


def prune_history_files(
    history_dir: Path,
    live_sessions: set[str] | None,
    *,
    now: float | None = None,
) -> None:
    """Apply startup retention without allowing filesystem failures to escape."""
    current_time = time.time() if now is None else now
    try:
        history_dir.mkdir(parents=True, exist_ok=True)
        paths = list(history_dir.glob("*.json"))
    except Exception as exc:
        log_history_error("retention scan", history_dir, exc)
        return

    for path in paths:
        try:
            modified_ts = path.stat().st_mtime
        except OSError as exc:
            log_history_error("retention stat", path, exc)
            continue

        payload: dict[str, Any] | None = None
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                payload = loaded
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            if current_time - modified_ts <= HISTORY_RETENTION_SECONDS:
                log_history_error("retention read", path, exc)

        timestamps = [modified_ts]
        if payload is not None:
            saved_ts = payload.get("saved_ts")
            if isinstance(saved_ts, (int, float)) and not isinstance(saved_ts, bool):
                try:
                    saved_ts_float = float(saved_ts)
                except (OverflowError, ValueError):
                    pass
                else:
                    if math.isfinite(saved_ts_float):
                        timestamps.append(saved_ts_float)
        age = current_time - min(timestamps)

        session = payload.get("session") if payload is not None else None
        expired = age > HISTORY_RETENTION_SECONDS
        orphaned = (
            live_sessions is not None
            and isinstance(session, str)
            and session not in live_sessions
            and age > ORPHAN_HISTORY_RETENTION_SECONDS
        )
        if not (expired or orphaned):
            continue
        try:
            path.unlink()
        except OSError as exc:
            log_history_error("retention delete", path, exc)


def tmux_session_exists(tmux_bin: str, session: str) -> bool:
    result = subprocess.run(
        tmux_argv(tmux_bin, "has-session", "-t", "=" + session),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
        **tmux_env(tmux_bin),
    )
    return result.returncode == 0


def tmux_session_gone(tmux_bin: str, session: str) -> bool | None:
    """Return True only when tmux can confirm that *session* is absent.

    ``has-session`` uses prefix matching unless its target starts with ``=``.
    A missing server and a missing session both return 1, so confirm that the
    server can list sessions before calling the session gone.  ``None`` keeps
    the cockpit's closed group when tmux itself cannot answer reliably.
    """
    try:
        result = subprocess.run(
            tmux_argv(tmux_bin, "has-session", "-t", f"={session}"),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
            timeout=1,
            **tmux_env(tmux_bin),
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if result.returncode == 0:
        return False
    if result.returncode != 1:
        return None

    try:
        roster = subprocess.run(
            tmux_argv(tmux_bin, "list-sessions", "-F", "#{session_name}"),
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            check=False,
            timeout=1,
            **tmux_env(tmux_bin),
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if roster.returncode == 0:
        return session not in roster.stdout.splitlines()
    if roster.returncode != 1:
        return None

    # With ``exit-empty off`` a live tmux server may have zero sessions, and
    # list-sessions then returns the same 1 as a missing server.  A global
    # option query needs no session and distinguishes those two cases.
    try:
        server_probe = subprocess.run(
            tmux_argv(tmux_bin, "show-options", "-gqv", "exit-empty"),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
            timeout=1,
            **tmux_env(tmux_bin),
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return True if server_probe.returncode == 0 else None


def ensure_tmux_session(tmux_bin: str, session: str, *, create: bool) -> None:
    if tmux_session_exists(tmux_bin, session):
        return

    if not create:
        raise SystemExit(
            f"tmux session {session!r} does not exist; create it or omit --session "
            f"to let this bridge create {DEFAULT_TEST_SESSION!r}."
        )

    admit_creation(tmux_bin)

    # -e CLAUDECODE=1: guard the test session's interactive shell against a
    # destructive zsh/bash exit hook (e.g. a ~/.zshrc zshexit that kills tmux
    # sessions). Without it, exiting this throwaway session can cascade-kill the
    # whole tmux server. Requires tmux >= 3.0.
    subprocess.run(
        tmux_argv(tmux_bin, "new-session", "-d", "-s", session, "-e", "CLAUDECODE=1"), check=True, **tmux_env(tmux_bin)
    )
    require_target(tmux_bin, "split", session=session)
    subprocess.run(tmux_argv(tmux_bin, "split-window", "-h", "-t", f"={session}:0"), check=True, **tmux_env(tmux_bin))


def quote_tmux_arg(value: str) -> str:
    if re.fullmatch(r"[A-Za-z0-9_./=@+-]+", value):
        return value
    return "'" + value.replace("'", "'\\''") + "'"


def make_tmux_command(args: list[str]) -> str:
    return " ".join(quote_tmux_arg(arg) for arg in args)


def _agy_steer_expiry_format(expiry_ms: int) -> str:
    # l makes %s a literal and T expands it using tmux's current server time.
    # Require the entire current second to precede the millisecond expiry.
    now = '#{l;T:%s}'
    valid_clock = '#{m/r:^[1-9][0-9]*$,' + now + '}'
    before_expiry = '#{e|<:' + now + ',' + str(expiry_ms // 1000) + '}'
    return '#{&&:' + valid_clock + ',' + before_expiry + '}'


def guard_agy_steer_command(view, args):
    from pane_submission import AGY_STEER_PROOF, AGY_STEER_STATE

    proof = view.agy_steer_state
    match = AGY_STEER_PROOF.fullmatch(proof)
    if not match:
        raise TargetRefused('steer state changed')
    name_matches = '#{==:#{option_name},' + AGY_STEER_STATE + '}'
    value_matches = '#{==:#{option_value},' + proof + '}'
    # The pane option table excludes inherited values. Ordinary #{@option}
    # expansion could match a wider setting after the pane option is unset.
    local_match = '#{O/p:#{?#{&&:' + name_matches + ',' + value_matches + '},1,}}'
    option_matches = '#{==:' + local_match + ',1}'
    pane_matches = '#{==:#{pane_pid},' + str(view.process) + '}'
    fresh = _agy_steer_expiry_format(int(match[3]))
    condition = '#{&&:' + pane_matches + ',#{&&:' + option_matches + ',' + fresh + '}}'
    refused = ['display-message', '-p', '-t', view.pane, AGY_STEER_REFUSED]
    return ['if-shell', '-F', '-t', view.pane, condition, make_tmux_command(args), make_tmux_command(refused)]


def unescape_tmux_output(value: str | bytes) -> bytes:
    raw = value.encode("utf-8", errors="replace") if isinstance(value, str) else value
    decoded = bytearray()
    index = 0
    while index < len(raw):
        byte = raw[index]
        if (
            byte == ord("\\")
            and index + 3 < len(raw)
            and all(ord("0") <= item <= ord("7") for item in raw[index + 1 : index + 4])
        ):
            decoded.append(int(raw[index + 1 : index + 4], 8))
            index += 4
            continue
        decoded.append(byte)
        index += 1
    return bytes(decoded)


def decode_tmux_output(value: str | bytes) -> str:
    """One-shot decode. For live pane streams use the per-pane incremental
    decoder instead: a multibyte character can straddle two %output events,
    and a per-event decode turns the boundary into U+FFFD mojibake."""
    return unescape_tmux_output(value).decode("utf-8", errors="replace")


def parse_pane_line(line: str) -> PaneInfo | None:
    fields = line.split("\t")
    if len(fields) not in (10, 14):
        return None

    pane_id, window_id, session_id, window_index, pane_index = fields[:5]
    width, height, active, window_name, current_command = fields[5:10]
    try:
        width_int = int(width)
        height_int = int(height)
    except ValueError:
        return None

    return PaneInfo(
        pane_id=pane_id,
        window_id=window_id,
        session_id=session_id,
        window_index=window_index,
        pane_index=pane_index,
        width=width_int,
        height=height_int,
        active=active == "1",
        window_name=window_name,
        current_command=current_command,
        alternate_on=(fields[10] == "1" if len(fields) == 14 and fields[10] in ("0", "1") else None),
        mouse_tracking=(any(flag == "1" for flag in fields[11:14])
                        if len(fields) == 14 and all(flag in ("0", "1") for flag in fields[11:14]) else None),
    )


class TmuxControlBridge:
    def __init__(self, config: ControlConfig) -> None:
        self.config = config
        self._incarnation = uuid.uuid4().hex
        self._approval_revisions: dict[str, int] = {}
        self._queue_receipts = {}  # newest native tail per pane, never the prompt itself
        self._approval_layout_revision = 0
        self._approval_captures: dict[str, tuple[tuple[int, int], tuple | None, str | None, str | None]] = {}
        self._approval_observations: dict[asyncio.Future, str] = {}
        self._command_observers: dict[asyncio.Future, Callable[[CommandResult], None]] = {}
        self.master_fd: int | None = None
        self.process: subprocess.Popen[bytes] | None = None
        self._guard_cleanup: asyncio.Task[None] | None = None
        self._guard_reaped = False
        self._lifetime_fd: int | None = None
        self.panes: dict[str, PaneInfo] = {}
        self.clients: set[Any] = set()
        self.client_locks: dict[Any, asyncio.Lock] = {}
        self._output_sequence = 0
        self._snapshot_output: dict[Any, SnapshotOutput] = {}
        self._snapshot_delivered = weakref.WeakKeyDictionary()

        self._buffer = b""
        # pane id -> incremental UTF-8 decoder: multibyte characters can
        # straddle %output events, so per-event decoding mangles boundaries.
        self._pane_decoders: dict[str, codecs.IncrementalDecoder] = {}
        self._pane_recorders: dict[str, PaneRecorder] = {}
        self._restored_history: dict[str, list[str]] = {}
        self._persisted_history: dict[str, list[str]] = {}
        self._resync_tasks: dict[str, asyncio.Task[None]] = {}
        self._current_block: list[str] | None = None
        self._pending_blocks: deque[asyncio.Future[CommandResult] | None] = deque()
        # Only the opt-in finite mobile capture uses these limits. Ordinary
        # recorder/PC commands retain their existing output behavior.
        self._bounded_blocks: dict[asyncio.Future, int] = {}
        self._block_limit: int | None = None
        self._block_bytes = 0
        self._block_overflow = False
        self._block_boundary: bytes | None = None
        self._discard_block_line = False
        self._write_lock = asyncio.Lock()
        self._last_hermes_interrupt = None
        self._refresh_lock = asyncio.Lock()
        self._history_flush_lock = asyncio.Lock()
        self._refresh_task: asyncio.Task[None] | None = None
        self._history_flush_task: asyncio.Task[None] | None = None
        self._closed_task: asyncio.Task[None] | None = None
        self._closed = False
        self._control_interrupted = False
        self._history_dir = config.history_dir or history_directory()
        self._session_created = config.session_created
        self._loop: asyncio.AbstractEventLoop | None = None

    def _schedule_closed(self) -> None:
        if self._closed:
            return
        self._closed = True
        if self.master_fd is not None and self._loop is not None:
            self._loop.remove_reader(self.master_fd)
        self._closed_task = asyncio.create_task(self._broadcast_closed())

    async def _broadcast_closed(self) -> None:
        payload: dict[str, Any] = {
            "type": "status",
            "state": "closed",
            "session": self.config.session,
            "incarnation": self._incarnation,
        }
        if self._control_interrupted:
            payload["recoverable"] = True
        session_gone = await asyncio.to_thread(
            tmux_session_gone,
            self.config.tmux_bin,
            self.config.session,
        )
        if session_gone is not None:
            payload["sessionGone"] = session_gone
        await self.broadcast(payload)

    async def start(self) -> None:
        await asyncio.to_thread(require_target, self.config.tmux_bin, "attach", session=self.config.session)
        self._loop = asyncio.get_running_loop()
        master_fd, slave_fd = pty.openpty()
        tty.setraw(slave_fd)
        self.master_fd = master_fd
        os.set_blocking(master_fd, False)

        lifetime_read = lifetime_write = None
        try:
            lifetime_read, lifetime_write = os.pipe()
            # The guard watches a private pipe, rather than trusting PTY HUP.
            # Only this backend holds its writer; the guard owns exactly one
            # tmux child, in the same process group used by stop().
            self.process = subprocess.Popen(
                [
                    sys.executable,
                    str(Path(__file__).with_name("control_client_guard.py")),
                    str(lifetime_read),
                    *tmux_argv(self.config.tmux_bin, "-CC", "attach", "-t", "=" + self.config.session),
                ],
                stdin=slave_fd,
                stdout=slave_fd,
                stderr=slave_fd,
                close_fds=True,
                pass_fds=(lifetime_read,),
                start_new_session=True,
                **tmux_env(self.config.tmux_bin),
            )
            self._lifetime_fd = lifetime_write
            self._guard_reaped = False
        except BaseException:
            if lifetime_write is not None:
                os.close(lifetime_write)
            os.close(master_fd)
            self.master_fd = None
            raise
        finally:
            if lifetime_read is not None:
                os.close(lifetime_read)
            os.close(slave_fd)

        # tmux sends the attach command's reply first. Waiting for that
        # reply keeps a slow startup from shifting the command/ACK queue.
        attached = self._loop.create_future()
        self._pending_blocks.append(attached)
        self._loop.add_reader(master_fd, self._read_ready)
        result = await asyncio.wait_for(attached, timeout=5)
        if not result.ok or self._closed:
            raise RuntimeError("tmux control attach failed")
        await self._resolve_session_created(refresh=True)
        await self.refresh_panes(send_captures=False)
        self._history_flush_task = asyncio.create_task(self._history_flush_loop())

    async def stop(self) -> None:
        self._closed = True
        closed_task = self._closed_task
        self._closed_task = None
        if closed_task is not None:
            closed_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await closed_task

        if self._lifetime_fd is not None:
            os.close(self._lifetime_fd)
            self._lifetime_fd = None
        if self._refresh_task is not None:
            self._refresh_task.cancel()

        history_flush_task = self._history_flush_task
        self._history_flush_task = None
        if history_flush_task is not None:
            history_flush_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await history_flush_task

        for task in self._resync_tasks.values():
            task.cancel()
        self._resync_tasks.clear()

        if self.master_fd is not None and self._loop is not None:
            with contextlib.suppress(Exception):
                self._loop.remove_reader(self.master_fd)
            with contextlib.suppress(OSError):
                os.close(self.master_fd)
            self.master_fd = None

        if self.process is not None:
            task = self._guard_cleanup
            if task is None or task.done():
                task = self._guard_cleanup = asyncio.create_task(self._reap_guard(self.process))
            # Concurrent callers share ownership of these signals. Cancellation
            # of a caller cannot interrupt cleanup after the leader was reaped.
            await asyncio.shield(task)
        await self.flush_history()

    @staticmethod
    def _group_has_live_members(pgid: int) -> bool | None:
        """Confirm live membership when a process group is still reported."""
        try:
            result = subprocess.run(
                ["ps", "-A", "-o", "pgid=", "-o", "stat="],
                capture_output=True, text=True, timeout=1,
            )
        except (OSError, subprocess.TimeoutExpired):
            return None
        lines = result.stdout.splitlines()
        if result.returncode or not lines:
            return None
        for line in lines:
            fields = line.split()
            if len(fields) != 2 or not fields[0].isdigit():
                return None
            if int(fields[0]) == pgid and not fields[1].startswith("Z"):
                return True
        return False

    @staticmethod
    def _guard_exited(process: subprocess.Popen[bytes]) -> bool:
        if sys.platform != "darwin" or hasattr(os, "waitid"):
            return os.waitid(os.P_PID, process.pid, os.WEXITED | os.WNOHANG | os.WNOWAIT) is not None

        # macOS exposes waitid through libSystem on Python 3.11 and 3.12.
        # P_PID, WEXITED and WNOWAIT below are from Darwin's sys/wait.h.
        info = _DarwinSiginfo()
        if _darwin_waitid(1, process.pid, ctypes.byref(info), os.WNOHANG | 0x04 | 0x20) == -1:
            error = ctypes.get_errno()
            raise OSError(error, os.strerror(error))
        return info.pid != 0

    def guard_is_running(self) -> bool:
        process = self.process
        if process is None or process.returncode is not None:
            return False
        try:
            # A recorder liveness check must leave the leader for cleanup.
            return not self._guard_exited(process)
        except ChildProcessError:
            return False

    async def _reap_guard(self, process: subprocess.Popen[bytes]) -> None:
        if not self._guard_reaped:
            if process.returncode is None:
                # Keep the leader waitable through both signals so its PID
                # cannot be reused even if a control client outlives it.
                try:
                    self._guard_exited(process)
                    with contextlib.suppress(ProcessLookupError, PermissionError):
                        os.killpg(process.pid, signal.SIGTERM)
                    deadline = time.monotonic() + 2
                    while not self._guard_exited(process) and time.monotonic() < deadline:
                        await asyncio.sleep(.05)
                    with contextlib.suppress(ProcessLookupError, PermissionError):
                        os.killpg(process.pid, signal.SIGKILL)
                except ChildProcessError:
                    # The leader was reaped elsewhere. Group membership alone
                    # cannot prove that this number still belongs to us.
                    pass
                else:
                    try:
                        await asyncio.to_thread(process.wait, 1)
                    except subprocess.TimeoutExpired:
                        print(f"ORRERY control guard {process.pid} not reaped after bounded group cleanup",
                              file=sys.stderr, flush=True)
                        return
            self._guard_reaped = True

        # The kernel can still report the group after its leader exits. From
        # this point on, observe only: later retries must not signal a reused
        # process group, nor start a recorder while retirement is uncertain.
        deadline = time.monotonic() + 1
        while True:
            try:
                os.killpg(process.pid, 0)
            except ProcessLookupError:
                self.process = None
                return
            except PermissionError:
                pass
            # Some kernels still report a group that contains only zombies.
            # Those entries cannot hold a tmux control connection.
            present = await asyncio.to_thread(self._group_has_live_members, process.pid)
            if present is False:
                self.process = None
                return
            if present is None or time.monotonic() >= deadline:
                break
            await asyncio.sleep(.05)
        print(f"ORRERY control process group {process.pid} still present after guard exit",
              file=sys.stderr, flush=True)

    async def _resolve_session_created(self, *, refresh: bool = False) -> None:
        if self._session_created is not None and not refresh:
            return
        try:
            result = await self.send_command(
                [
                    "display-message",
                    "-p",
                    "-t",
                    self.config.session,
                    "#{session_created}",
                ],
                wait=True,
            )
            if result is not None and result.ok and result.lines:
                self._session_created = int(result.lines[-1])
        except (OSError, RuntimeError, ValueError, asyncio.TimeoutError) as exc:
            if self._session_created is None:
                print(
                    f"ORRERY history session timestamp unavailable for "
                    f"{self.config.session!r}: {type(exc).__name__}: {exc}",
                    file=sys.stderr,
                    flush=True,
                )

    async def _history_flush_loop(self) -> None:
        while True:
            await asyncio.sleep(HISTORY_FLUSH_SECONDS)
            try:
                await self.flush_history()
            except Exception as exc:
                log_history_error("periodic flush", self._history_dir, exc)

    async def flush_history(self) -> None:
        async with self._history_flush_lock:
            if self._session_created is None and self.master_fd is not None:
                await self._resolve_session_created()
            for pane_id, recorder in list(self._pane_recorders.items()):
                await self._flush_pane_history(pane_id, recorder)

    async def _flush_pane_history(
        self,
        pane_id: str,
        recorder: PaneRecorder,
    ) -> None:
        feed_count = recorder.feed_count
        if feed_count == recorder.flushed_feed_count:
            return

        rendered = (
            self._restored_history.get(pane_id, [])
            + recorder.history_lines(RECORDER_HISTORY_LINES)
        )[-RECORDER_HISTORY_LINES:]
        if rendered == self._persisted_history.get(pane_id, []):
            recorder.flushed_feed_count = feed_count
            return
        if self._session_created is None:
            return

        path = history_file_path(
            self._history_dir,
            self.config.session,
            pane_id,
        )
        payload = {
            "schema": HISTORY_SCHEMA,
            "session": self.config.session,
            "pane_id": pane_id,
            "session_created": self._session_created,
            "saved_ts": time.time(),
            "lines": rendered,
        }
        if isinstance(self.config.tmux_bin, LegacyTargetBoundary):
            server = self.config.tmux_bin.history_server()
            if server is not None:
                payload["legacy_server"] = server
        try:
            await asyncio.to_thread(write_history_file, path, payload)
        except Exception as exc:
            log_history_error("flush", path, exc)
            return
        self._persisted_history[pane_id] = rendered
        recorder.flushed_feed_count = feed_count

    async def _create_pane_recorder(self, pane: PaneInfo) -> PaneRecorder:
        recorder = PaneRecorder.create(pane.width, pane.height)
        restored = await asyncio.to_thread(
            self._read_restored_history,
            pane.pane_id,
        )
        self._restored_history[pane.pane_id] = restored
        self._persisted_history[pane.pane_id] = list(restored)
        return recorder

    def _read_restored_history(self, pane_id: str) -> list[str]:
        if self._session_created is None:
            return []
        path = history_file_path(
            self._history_dir,
            self.config.session,
            pane_id,
        )
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return []
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            log_history_error("restore", path, exc)
            return []

        valid_identity = (
            isinstance(payload, dict)
            and payload.get("schema") == HISTORY_SCHEMA
            and payload.get("session") == self.config.session
            and payload.get("pane_id") == pane_id
        )
        if not valid_identity:
            print(
                f"ORRERY history restore ignored invalid record {path.name!r}",
                file=sys.stderr,
                flush=True,
            )
            return []

        stored_session_created = payload.get("session_created")
        legacy = self.config.tmux_bin
        server_changed = isinstance(legacy, LegacyTargetBoundary) and (
            "legacy_server" in payload or legacy.generation > 0
        ) and payload.get("legacy_server") != legacy.history_server()
        if (
            not isinstance(stored_session_created, int)
            or isinstance(stored_session_created, bool)
            or stored_session_created != self._session_created
            or server_changed
        ):
            try:
                path.unlink()
            except FileNotFoundError:
                pass
            except OSError as exc:
                log_history_error("discard mismatched session", path, exc)
            return []

        lines = payload.get("lines")
        if not isinstance(lines, list) or not all(
            isinstance(line, str) for line in lines
        ):
            print(
                f"ORRERY history restore ignored invalid lines in {path.name!r}",
                file=sys.stderr,
                flush=True,
            )
            return []
        return lines[-RECORDER_HISTORY_LINES:]

    def _read_ready(self) -> None:
        if self.master_fd is None or self._closed:
            return

        # Leave time for other clients and ACK deadlines even when a busy
        # terminal keeps the PTY readable between event-loop iterations.
        for _ in range(8):
            try:
                chunk = os.read(self.master_fd, 8192)
            except BlockingIOError:
                return
            except OSError:
                self._schedule_closed()
                return

            if not chunk:
                self._schedule_closed()
                return

            if self._discard_block_line:
                _, separator, chunk = chunk.partition(b"\n")
                if not separator:
                    continue
                self._discard_block_line = False
            self._buffer += chunk
            while b"\n" in self._buffer:
                raw_line, self._buffer = self._buffer.split(b"\n", 1)
                self._handle_line(raw_line.rstrip(b"\r"))
                if self._closed:
                    return
            if (self._current_block is not None and self._block_limit is not None and self._buffer
                    and len(self._buffer) + self._block_bytes > self._block_limit
                    and not any((marker + b"\r").startswith(self._buffer) for marker in self._block_terminators())):
                # A single unbounded output line must not bypass the cap while
                # waiting for its newline. Discard that line, then continue to
                # the matching ACK without changing the queue position.
                self._block_overflow = True
                self._current_block.clear()
                self._buffer = b""
                self._discard_block_line = True

    def _block_terminators(self) -> tuple[bytes, bytes]:
        boundary = self._block_boundary or b""
        return b"%end " + boundary, b"%error " + boundary

    def _handle_line(self, line: str | bytes) -> None:
        raw_line = line.encode("utf-8") if isinstance(line, str) else line

        # tmux guarantees notifications never occur inside a command output
        # block. Preserve arbitrary command output (including lines which look
        # like notifications or contain OSC string terminators).
        if self._current_block is not None:
            end, error = self._block_terminators()
            if raw_line in (end, error):
                block = self._current_block
                self._current_block = None
                pending = self._pending_blocks.popleft() if self._pending_blocks else None
                if pending is not None:
                    self._bounded_blocks.pop(pending, None)
                    pane = self._approval_observations.pop(pending, None)
                    observe = self._command_observers.pop(pending, None)
                    if not pending.done():
                        result = CommandResult(
                            ok=raw_line == end, lines=block, overflow=self._block_overflow,
                            revision=self._approval_generation(pane) if pane is not None else None,
                        )
                        if observe is not None:
                            observe(result)
                        pending.set_result(result)
                self._block_limit = None
                self._block_boundary = None
                self._block_overflow = False
                self._block_bytes = 0
                return
            if self._block_limit is not None:
                self._block_bytes += len(raw_line) + 1
                if self._block_bytes > self._block_limit:
                    self._block_overflow = True
                    self._current_block.clear()
                if self._block_overflow:
                    return
            self._current_block.append(raw_line.decode("utf-8", "replace"))
            return

        raw_line = raw_line.removeprefix(b"\x1bP1000p").removesuffix(b"\x1b\\")

        # tmux may pass UTF-8 bytes >= 0x80 through %output verbatim. A pane
        # write can end inside a code point, so decoding the whole control line
        # here would turn each partial byte into U+FFFD before the per-pane
        # incremental decoder sees it.
        if raw_line.startswith(b"%output "):
            self._handle_output(raw_line)
            return

        if raw_line.startswith(b"%extended-output "):
            self._handle_extended_output(raw_line)
            return

        line = raw_line.decode("utf-8", "replace")

        if not line:
            return

        if re.fullmatch(rb"%begin [0-9]+ [0-9]+ [0-9]+", raw_line):
            self._current_block = []
            pending = self._pending_blocks[0] if self._pending_blocks else None
            self._block_limit = self._bounded_blocks.get(pending)
            self._block_bytes = 0
            self._block_overflow = False
            self._block_boundary = raw_line.partition(b" ")[2]
            return

        if line.startswith("%exit"):
            self._schedule_closed()
            return

        if line.startswith("%pane-mode-changed"):
            self._approval_layout_revision += 1
            return

        if line.startswith(("%window-renamed ", "%unlinked-window-renamed ")):
            self.request_refresh()
            return

        if line.startswith(
            (
                "%layout-change",
                "%session-changed",
                "%session-window-changed",
                "%sessions-changed",
                "%window-add",
                "%window-close",
                "%window-pane-changed",
                "%unlinked-window-add",
                "%unlinked-window-close",
            )
        ):
            self._approval_layout_revision += 1
            self.request_refresh()

    def _decode_pane_output(self, pane_id: str, escaped: str | bytes) -> str:
        decoder = self._pane_decoders.get(pane_id)
        if decoder is None:
            decoder = codecs.getincrementaldecoder("utf-8")("replace")
            self._pane_decoders[pane_id] = decoder
        return decoder.decode(unescape_tmux_output(escaped))

    def _handle_output(self, line: str | bytes) -> None:
        raw_line = line.encode("utf-8") if isinstance(line, str) else line
        parts = raw_line.split(b" ", 2)
        if len(parts) != 3:
            return
        _, raw_pane_id, escaped = parts
        pane_id = raw_pane_id.decode("ascii", "replace")
        data = self._decode_pane_output(pane_id, escaped)
        if data:
            self._record_and_broadcast(pane_id, data)

    def _handle_extended_output(self, line: str | bytes) -> None:
        raw_line = line.encode("utf-8") if isinstance(line, str) else line
        parts = raw_line.split(b" ", 2)
        if len(parts) != 3:
            return
        _, raw_pane_id, remainder = parts
        _metadata, separator, escaped = remainder.partition(b" : ")
        if not separator:
            return
        pane_id = raw_pane_id.decode("ascii", "replace")
        data = self._decode_pane_output(pane_id, escaped)
        if data:
            self._record_and_broadcast(pane_id, data)

    def _record_and_broadcast(self, pane_id: str, data: str) -> None:
        self._approval_revisions[pane_id] = self._approval_revisions.get(pane_id, 0) + 1
        if self._closed:
            return
        self._output_sequence += 1
        sequence = self._output_sequence
        if self._snapshot_output:
            size = len(data.encode("utf-8"))
            for snapshot in self._snapshot_output.values():
                # Before a pane's capture, tmux already accounts for this
                # output in the screen we are about to read.
                if snapshot.overflow or (pane_id not in snapshot.captured_panes and not snapshot.publishing):
                    continue
                snapshot.buffered_bytes += size
                if snapshot.buffered_bytes > SNAPSHOT_OUTPUT_LIMIT or len(snapshot.pending) >= SNAPSHOT_EVENT_LIMIT:
                    snapshot.overflow = True
                else:
                    snapshot.pending.append((pane_id, data))
        recorder = self._pane_recorders.get(pane_id)
        if recorder is not None:
            recorder.feed(data)
        self._schedule_broadcast(
            {"type": "output", "paneId": pane_id, "data": data, "_output_chunks": ((sequence, data),)}
        )

    async def send_command(
        self,
        args: list[str],
        *,
        wait: bool = True,
        timeout: float = 5.0,
        observe_pane: str | None = None,
        on_ack: Callable[[CommandResult], None] | None = None,
    ) -> CommandResult | None:
        if self.master_fd is None or self._closed:
            raise RuntimeError("tmux control bridge is not running")

        future: asyncio.Future[CommandResult] | None = None
        if wait:
            future = asyncio.get_running_loop().create_future()

        command = (make_tmux_command(args) + "\n").encode("utf-8")
        queued = False
        written = False
        grace_detached = False
        loop = asyncio.get_running_loop()
        initial_deadline = loop.time() + timeout

        def detach_until(deadline):
            nonlocal grace_detached
            if future is None or future.done() or self._closed:
                return
            # Preserve the ordered slot and observers until the ACK or the
            # original bounded deadline, even when the caller has left.
            grace_detached = True
            def expire():
                if not future.done() and not self._closed:
                    self._abort_mobile_stream()
            timer = loop.call_at(deadline, expire)
            future.add_done_callback(lambda done: timer.cancel())

        try:
            async with asyncio.timeout_at(initial_deadline):
                async with self._write_lock:
                    await asyncio.to_thread(admit_command, self.config.tmux_bin, args, session=self.config.session)
                    if self.master_fd is None or self._closed:
                        raise RuntimeError("tmux control bridge is not running")
                    if future is not None:
                        if observe_pane is not None:
                            self._approval_observations[future] = observe_pane
                        if on_ack is not None:
                            self._command_observers[future] = on_ack
                    self._pending_blocks.append(future)
                    queued = True
                    try:
                        await self._write_master(command)
                        written = True
                    except (OSError, RuntimeError, asyncio.CancelledError):
                        if future is not None:
                            future.cancel()
                        self._abort_mobile_stream()
                        raise
                return await asyncio.shield(future) if future is not None else None
        except TimeoutError:
            if future is not None and written and not self._closed:
                # tmux queues command replies behind pane output. Retain this
                # command's ordered slot while the reader drains the backlog.
                # A late ACK still belongs to this command; never resend it.
                deadline = asyncio.get_running_loop().time() + CONTROL_REPLY_GRACE
                try:
                    async with asyncio.timeout_at(deadline):
                        return await asyncio.shield(future)
                except asyncio.CancelledError:
                    detach_until(deadline)
                    raise
                except TimeoutError:
                    future.cancel()
            # A writer that never queued is harmless. Partial writes or a
            # reply that never arrived still require retiring the stream.
            if queued and not self._closed:
                print(f"ORRERY tmux control command timed out: {args[0]}", file=sys.stderr, flush=True)
                self._abort_mobile_stream()
            raise
        except asyncio.CancelledError:
            if written:
                detach_until(initial_deadline + CONTROL_REPLY_GRACE)
            raise
        finally:
            if future is not None and not future.done() and not grace_detached:
                future.cancel()

    async def _write_master(self, payload: bytes, *, before_first=None) -> None:
        """Write to the control-client pty with backpressure.

        The master fd is non-blocking; a burst of commands (e.g. a long
        composer prompt chunked into many send-keys) can overrun the ~1 KB
        pty input buffer. A bare os.write silently truncates the command
        stream there (keystrokes vanish mid-paste) or raises
        BlockingIOError — loop until every byte is delivered.
        Guarded commands must reach the client in one write.
        """
        if before_first is not None and payload:
            # The caller can classify a closed stream before any byte is written.
            before_first()
        if self.master_fd is None or self._closed:
            raise RuntimeError("tmux control bridge is not running")
        if not payload:
            return
        if before_first is not None:
            written = os.write(self.master_fd, payload)
            if 0 < written < len(payload):
                # The remainder includes the newline that starts the command.
                # Close this control client before tmux can receive it.
                self._abort_mobile_stream()
                raise GuardedControlShortWrite('guarded control command was partially written')
            if written != len(payload):
                raise BlockingIOError('guarded control command wrote no bytes')
            return
        view = memoryview(payload)
        while view:
            if self.master_fd is None or self._closed:
                raise RuntimeError("tmux control bridge is not running")
            try:
                written = os.write(self.master_fd, view)
            except BlockingIOError:
                await asyncio.sleep(0.004)
                continue
            if written <= 0:
                raise OSError('tmux control stream made no write progress')
            view = view[written:]

    def request_refresh(self) -> None:
        if self._refresh_task is not None and not self._refresh_task.done():
            return
        self._refresh_task = asyncio.create_task(self._refresh_after_delay())

    async def _refresh_after_delay(self) -> None:
        await asyncio.sleep(0.08)
        with contextlib.suppress(OSError, RuntimeError, TimeoutError):
            await self.refresh_panes(send_captures=True)

    async def refresh_panes(self, *, send_captures: bool) -> None:
        async with self._refresh_lock:
            result = await self.send_command(
                [
                    "list-panes",
                    "-s",
                    "-t",
                    self.config.session,
                    "-F",
                    PANE_FORMAT,
                ],
                wait=True,
            )
            if result is None or not result.ok:
                await self.broadcast(
                    {"type": "error", "message": "Failed to enumerate tmux panes."}
                )
                return

            next_panes: dict[str, PaneInfo] = {}
            for line in result.lines:
                pane = parse_pane_line(line)
                if pane is not None:
                    next_panes[pane.pane_id] = pane

            previous_panes = self.panes
            old_ids = set(previous_panes)
            new_ids = set(next_panes)
            removed_ids = old_ids - new_ids
            added_ids = new_ids - old_ids
            retained_ids = old_ids & new_ids
            self.panes = next_panes

            for pane_id in sorted(removed_ids):
                self._pane_decoders.pop(pane_id, None)
                recorder = self._pane_recorders.pop(pane_id, None)
                if recorder is not None:
                    async with self._history_flush_lock:
                        await self._flush_pane_history(pane_id, recorder)
                self._restored_history.pop(pane_id, None)
                self._persisted_history.pop(pane_id, None)
                await self.broadcast({"type": "close", "paneId": pane_id})

            for pane_id in sorted(retained_ids):
                pane = self.panes[pane_id]
                previous = previous_panes[pane_id]
                recorder = self._pane_recorders.get(pane_id)
                if recorder is None:
                    recorder = await self._create_pane_recorder(pane)
                    self._pane_recorders[pane_id] = recorder
                await self.broadcast({"type": "update", "pane": pane.to_json()})
                if (pane.width, pane.height) != (previous.width, previous.height):
                    recorder.resize(pane.width, pane.height)
                    self._schedule_pane_resync(pane_id)

            for pane_id in sorted(added_ids):
                pane = self.panes[pane_id]
                self._pane_recorders[pane_id] = await self._create_pane_recorder(
                    pane
                )
                await self.send_command(["refresh-client", "-A", f"{pane_id}:on"], wait=False)
                await self.broadcast({"type": "add", "pane": pane.to_json()})
                if send_captures and self.clients:
                    capture = await self.capture_pane(pane_id)
                    if capture:
                        # Same replay payload as the attach snapshot, so it
                        # carries the same marker: the client must land the new
                        # pane on the bottom instead of wherever the write
                        # happened to be interrupted.
                        await self.broadcast(
                            {
                                "type": "output",
                                "paneId": pane_id,
                                "data": capture,
                                "snapshot": True,
                            }
                        )

    async def capture_pane(
        self,
        pane_id: str,
        *,
        snapshot: SnapshotOutput | None = None,
        deadline: float | None = None,
    ) -> str | None:
        """Read cursor/modes and screen from the same observed pane revision."""
        pane = self.panes.get(pane_id)
        history: list[str] = []
        if deadline is None:
            deadline = time.monotonic() + CAPTURE_RETRY_BUDGET
        attempt = 0
        while True:
            if self._closed or (snapshot is not None and snapshot.overflow):
                return None
            state = (await self.send_command(
                ["display-message", "-p", "-t", pane_id, PANE_STATE_FORMAT],
                observe_pane=pane_id,
            ) if pane is not None else None)
            fields = (state.lines[0].split("\t")
                      if state is not None and state.ok and not state.overflow and len(state.lines) == 1
                      else [])
            if snapshot is not None and pane is not None and (
                len(fields) < 2 or not all(value.isdecimal() for value in fields[:2])
            ):
                return None
            revision = state.revision if fields else None

            def checkpoint(result: CommandResult) -> None:
                nonlocal history
                if not result.ok or result.overflow or (revision is not None and revision != result.revision):
                    return
                # Freeze history before later output from the same PTY read
                # can both scroll the recorder and enter the peer's buffer.
                if pane is not None:
                    recorder = self._pane_recorders.get(pane_id)
                    live_history = recorder.history_lines() if recorder is not None else []
                    history = (self._restored_history.get(pane_id, []) + live_history)[-SNAPSHOT_HISTORY_LINES:]
                if snapshot is not None and pane is not None:
                    snapshot.captured_panes[pane_id] = pane

            result = await self.send_command(
                ["capture-pane", "-p", "-t", pane_id], observe_pane=pane_id, on_ack=checkpoint,
            )
            if result is None or not result.ok or result.overflow:
                return None
            if revision is None or revision == result.revision:
                break
            remaining = deadline - time.monotonic()
            if remaining <= 0 or self._closed or (snapshot is not None and snapshot.overflow):
                return None
            delay = CAPTURE_RETRY_DELAYS[min(attempt, len(CAPTURE_RETRY_DELAYS) - 1)]
            await asyncio.sleep(min(delay, remaining))
            if snapshot is not None:
                pane = self.panes.get(pane_id, pane)
            attempt += 1
        if pane is None:
            text = "\r\n".join(result.lines).rstrip()
            return f"{text}\r\n" if text else ""
        # Replay = recorder history + the authoritative tmux SCREEN padded to exactly
        # pane.height rows, then walk the cursor back with relative moves
        # (anchored on the last written row, so history stacked above does
        # not disturb it — unlike absolute CUP, which was tried and is
        # fragile because tmux trims trailing blank rows from captures).
        lines = list(result.lines[: pane.height])
        modes = pane_mode_sequences(fields)
        blank = not any(line.strip() for line in history + lines)
        text = modes
        if not blank:
            lines += [""] * (pane.height - len(lines))
            text = "\r\n".join(history + lines) + modes
        suffix = ""
        if len(fields) >= 2:
            try:
                cx, cy = int(fields[0]), int(fields[1])
                if blank:
                    # An empty replay has no last written row to walk back from.
                    return text + f"\x1b[{cy + 1};{cx + 1}H"
                up = max(0, (pane.height - 1) - cy)
                suffix = (f"\x1b[{up}A" if up else "") + "\r"
                if cx > 0:
                    suffix += f"\x1b[{cx}C"
            except ValueError:
                pass
        return text + suffix

    async def _drain_snapshot_output(self, websocket, snapshot):
        while snapshot.pending and not snapshot.overflow:
            pane_id, data = snapshot.pending.popleft()
            await self.send_json(websocket, {"type": "output", "paneId": pane_id, "data": data})
        if snapshot.overflow:
            raise SnapshotOutputOverflow()
        self._snapshot_delivered[websocket] = self._output_sequence

    async def send_snapshot(self, websocket: Any) -> None:
        if websocket in self._snapshot_output:
            raise RuntimeError("terminal snapshot already in progress")
        snapshot = SnapshotOutput(websocket in self._snapshot_delivered)
        self._snapshot_output[websocket] = snapshot
        deadline = time.monotonic() + CAPTURE_RETRY_BUDGET
        captures = []
        try:
            while True:
                panes = sorted(self.panes.values(), key=pane_key)
                captures = []
                for pane in panes:
                    capture = await self.capture_pane(pane.pane_id, snapshot=snapshot, deadline=deadline)
                    if capture is None:
                        if snapshot.overflow:
                            raise SnapshotOutputOverflow()
                        raise RuntimeError("terminal screen capture failed")
                    captures.append((pane, capture))
                if snapshot.overflow:
                    raise SnapshotOutputOverflow()
                if self._closed:
                    raise RuntimeError("terminal view changed during capture")
                current_panes = sorted(self.panes.values(), key=pane_key)
                if [(p.pane_id, p.window_id, p.session_id) for p in panes] != [
                    (p.pane_id, p.window_id, p.session_id) for p in current_panes
                ]:
                    raise RuntimeError("terminal view changed during capture")
                # Compare the layout used by each successful attempt, since
                # a resize during backoff is already reflected in its replay.
                if [snapshot.captured_panes.get(p.pane_id, p) for p in panes] != current_panes:
                    if time.monotonic() < deadline:
                        # Nothing has been published yet; drop partial capture
                        # bookkeeping so the next pass reads the updated panes.
                        snapshot.captured_panes.clear()
                        snapshot.pending.clear()
                        snapshot.buffered_bytes = 0
                        continue
                    raise RuntimeError("terminal view changed during capture")
                break
            # Keep existing viewers live while gathering. From reset onward
            # the peer receives only the snapshot and its ordered continuation.
            snapshot.publishing = True
            await self.send_json(
                websocket,
                {
                    "type": "reset",
                    "session": self.config.session,
                    "incarnation": self._incarnation,
                    **({"sessionCreated": self._session_created} if self._session_created is not None else {}),
                    "panes": [pane.to_json() for pane in current_panes],
                },
            )
            for pane, capture in captures:
                await self.send_json(
                    websocket,
                    {"type": "output", "paneId": pane.pane_id, "data": capture, "snapshot": True},
                )
            await self._drain_snapshot_output(websocket, snapshot)
        finally:
            self._snapshot_output.pop(websocket, None)

    async def handle_client_message(self, payload: dict[str, Any]) -> None:
        message_type = payload.get("type")
        pane_id = payload.get("paneId")
        if not isinstance(pane_id, str) and message_type in {
            "input",
            "codex-page",
            "resize",
            "release",
            "split",
            "close",
        }:
            return

        if message_type == "codex-page":
            await self.send_codex_page(pane_id, payload.get("direction"), payload.get("count"))
            return

        if message_type == "input":
            data = payload.get("data")
            if isinstance(data, str):
                await self.send_input(
                    pane_id, data, binary=payload.get("binary") is True
                )
            return

        if message_type == "resize":
            pane = self.panes.get(pane_id)
            cols = payload.get("cols")
            rows = payload.get("rows")
            if pane is None or not isinstance(cols, int) or not isinstance(rows, int):
                return
            size = f"{pane.window_id}:{max(1, cols)}x{max(1, rows)}"
            await self.send_command(["refresh-client", "-C", size], wait=False)
            # The attach snapshot is captured at the pane's PREVIOUS width
            # (e.g. the Ghostty client's), so every hard-wrapped line lands
            # misaligned in the xterm viewport until the next full redraw.
            # After the size settles, re-capture and let the client replace
            # its buffer ({"type":"refresh-pane"}).
            self._schedule_pane_resync(pane_id)
            return

        if message_type == "release":
            pane = self.panes.get(pane_id)
            if pane is None:
                return
            interactive_size = await self._latest_interactive_window_size()
            await self.send_command(
                ["set-option", "-w", "-t", pane.window_id, "-u", "window-size"],
                wait=False,
            )
            if interactive_size is not None:
                width, height = interactive_size
                await self.send_command(
                    [
                        "refresh-client",
                        "-C",
                        f"{pane.window_id}:{width}x{height}",
                    ],
                    wait=False,
                )
            self._schedule_pane_resync(pane_id)
            return

        if message_type == "split":
            direction = payload.get("direction")
            flag = "-v" if direction == "vertical" else "-h"
            await self.send_command(["split-window", flag, "-t", pane_id], wait=False)
            self.request_refresh()
            return

        if message_type == "close":
            if len(self.panes) <= 1:
                return
            await self.send_command(["kill-pane", "-t", pane_id], wait=False)
            self.request_refresh()
            return

        if message_type == "refresh":
            await self.refresh_panes(send_captures=True)

    async def _latest_interactive_window_size(self) -> tuple[int, int] | None:
        result = await self.send_command(
            [
                "list-clients",
                "-t",
                self.config.session,
                "-F",
                CLIENT_SIZE_FORMAT,
            ],
            wait=True,
        )
        if result is None or not result.ok:
            return None

        candidates: list[tuple[int, int, int]] = []
        for line in result.lines:
            fields = line.split("\t")
            if len(fields) != 4 or fields[0] != "0":
                continue
            try:
                width = int(fields[1])
                height = int(fields[2])
                activity = int(fields[3])
            except ValueError:
                continue
            candidates.append((activity, width, height))
        if not candidates:
            return None

        status_lines = 1
        status_result = await self.send_command(
            ["show-options", "-v", "-t", self.config.session, "status"],
            wait=True,
        )
        if status_result is not None and status_result.ok and status_result.lines:
            status_value = status_result.lines[-1].strip()
            if status_value == "off":
                status_lines = 0
            elif status_value != "on":
                with contextlib.suppress(ValueError):
                    status_lines = max(0, int(status_value))

        _, width, height = max(candidates)
        return max(1, width), max(1, height - status_lines)

    def _schedule_pane_resync(self, pane_id: str) -> None:
        prior = self._resync_tasks.get(pane_id)
        if prior is not None and not prior.done():
            prior.cancel()
        self._resync_tasks[pane_id] = asyncio.create_task(
            self._resync_pane(pane_id)
        )

    async def _resync_pane(self, pane_id: str) -> None:
        # Debounce: resizes arrive in bursts (drag, fit, claim); resync once
        # after they settle so xterm never replays a mid-reflow grid.
        await asyncio.sleep(0.6)
        if pane_id not in self.panes or not self.clients:
            return
        try:
            capture = await self.capture_pane_screen_addressed(pane_id)
        except (OSError, RuntimeError, TimeoutError):
            return
        if capture:
            await self.broadcast(
                {"type": "refresh-pane", "paneId": pane_id, "data": capture}
            )

    async def capture_pane_screen_addressed(self, pane_id: str) -> str:
        """Screen replacement for resyncs: every row is written with absolute
        row addressing + erase-line, so applying it never scrolls and never
        touches the client's scrollback (term.reset() on resync was wiping
        the whole history on every claim/divider/size change — 2026-07-30
        user report: 'sometimes I can't scroll up')."""
        result = await self.send_command(
            ["capture-pane", "-p", "-t", pane_id],
            wait=True,
            timeout=5.0,
        )
        pane = self.panes.get(pane_id)
        if result is None or not result.ok or pane is None:
            return ""
        lines = list(result.lines[: pane.height])
        lines += [""] * (pane.height - len(lines))
        parts = [
            f"\x1b[{row + 1};1H\x1b[2K{line}"
            for row, line in enumerate(lines)
        ]
        cursor = await self.send_command(
            [
                "display-message", "-p", "-t", pane_id,
                "#{cursor_x}\t#{cursor_y}",
            ],
            wait=True,
            timeout=5.0,
        )
        cx = cy = 0
        if cursor is not None and cursor.ok and cursor.lines:
            fields = cursor.lines[0].split("\t")
            if len(fields) == 2:
                with contextlib.suppress(ValueError):
                    cx, cy = int(fields[0]), int(fields[1])
        parts.append(f"\x1b[{cy + 1};{cx + 1}H")
        return "".join(parts)

    async def send_codex_page(self, pane_id: str, direction: Any, count: Any) -> None:
        """Recheck live tmux state before a wheel becomes application keys.

        The viewer also requires the canonical agent record. This guard rejects
        a pane that became a shell, normal screen, mouse-on app, or unknown while
        that viewer's metadata was in flight. Ordinary xterm input is unchanged.
        """
        if pane_id not in self.panes or direction not in ("up", "down"):
            return
        if type(count) is not int or not 1 <= count <= 3:
            return
        result = await self.send_command(
            ["display-message", "-p", "-t", pane_id,
             "#{pane_current_command}\t#{alternate_on}\t#{mouse_standard_flag}\t#{mouse_button_flag}\t#{mouse_all_flag}"],
            wait=True, timeout=5.0,
        )
        if result is None or not result.ok or not result.lines:
            return
        fields = result.lines[0].split("\t")
        if len(fields) != 5 or fields[0] not in ("codex", "node") or fields[1:] != ["1", "0", "0", "0"]:
            return
        await self.send_input(pane_id, ("\x1b[5~" if direction == "up" else "\x1b[6~") * count)

    async def _approval_command_locked(self, args, *, limit=65536, observe_pane=None):
        """Finite control command with the caller owning the existing write lock."""
        if not self._write_lock.locked() or self.master_fd is None or self._closed:
            raise RuntimeError('approval target unavailable')
        await asyncio.to_thread(admit_command, self.config.tmux_bin, args, session=self.config.session)
        future = asyncio.get_running_loop().create_future()
        self._bounded_blocks[future] = limit
        if observe_pane is not None:
            self._approval_observations[future] = observe_pane
        self._pending_blocks.append(future)
        await self._write_master((make_tmux_command(args) + '\n').encode('utf-8'))
        result = await asyncio.wait_for(future, 3)
        if not result.ok or result.overflow:
            raise RuntimeError('approval capture unavailable')
        return result.lines if observe_pane is None else (result.lines, result.revision)

    _APPROVAL_FIELDS = '#{session_id}\t#{session_name}\t#{pane_id}\t#{pane_pid}\t#{pane_width}\t#{pane_height}\t#{pane_in_mode}\t#{alternate_on}\t#{pane_current_command}'
    _WRAPPED_APPROVAL_FIELDS = _APPROVAL_FIELDS + '\t#{pane_tty}\t#{pane_dead}'

    def _approval_generation(self, pane_id):
        return self._approval_revisions.get(pane_id, 0), self._approval_layout_revision

    async def approval_capture_locked(self, pane_id, *, styled=False, wrapped_harness=None):
        """Only the current tmux screen, never saved or recorder history."""
        from pane_submission import SHELLS, wrapped_approval_identity
        from reader_approval import (ApprovalCaptureRevisionChanged, ApprovalCaptureTargetChanged,
                                     wrapped_approval_screen)

        fields = self._WRAPPED_APPROVAL_FIELDS if wrapped_harness else self._APPROVAL_FIELDS
        args = ['display-message', '-p', '-t', pane_id, fields]
        dsh = wrapped_harness == 'dsh'
        layout = self._approval_layout_revision
        target = None
        for _ in range(3):
            revision = self._approval_generation(pane_id)
            before = await self._approval_command_locked(args, limit=4096)
            if len(before) != 1:
                break
            meta = before[0].split('\t')
            if len(meta) != (11 if wrapped_harness else 9) or meta[1:3] != [self.config.session, pane_id] or meta[6] != '0':
                break
            foreground = None
            command = meta[8]
            if wrapped_harness:
                if meta[10] != '0' or not re.fullmatch(r'[1-9][0-9]*', meta[3]):
                    break
                if wrapped_harness != 'claude' and command not in SHELLS:
                    break
                if command in SHELLS:
                    foreground = await asyncio.to_thread(wrapped_approval_identity, wrapped_harness, int(meta[3]), meta[9])
            capture = ['capture-pane', '-p', '-e' if styled else '-J', '-t', pane_id]
            if dsh:
                # Output before capture-pane's %end is covered by the snapshot.
                # Layout and foreground remain pinned across all three attempts.
                if target is not None and target != (before[0], foreground):
                    break
                target = (before[0], foreground)
                lines, revision = await self._approval_command_locked(capture, observe_pane=pane_id)
                if revision is None:
                    raise RuntimeError('missing approval capture revision')
            else:
                lines = await self._approval_command_locked(capture)
            after = await self._approval_command_locked(args, limit=4096)
            if before != after:
                if dsh:
                    break
                continue
            text = '\n'.join(lines).rstrip()
            if foreground is not None:
                if (wrapped_approval_screen(text, wrapped_harness)
                        and await asyncio.to_thread(wrapped_approval_identity, wrapped_harness, *foreground[:2]) == foreground):
                    command = wrapped_harness
                    meta.append(foreground)
                else:
                    foreground = None
            if dsh and (revision[1] != layout or self._approval_layout_revision != layout
                        or target[1] != foreground):
                break
            # Output or a layout/mode change during capture invalidates the
            # text and its authorization together.
            if revision != self._approval_generation(pane_id):
                if dsh and foreground is None:
                    break
                continue
            self._approval_captures[pane_id] = (revision, foreground, wrapped_harness, before[0])
            return dict(text=text, command=command, identity=meta)
        else:
            if dsh:
                raise ApprovalCaptureRevisionChanged
        if dsh:
            raise ApprovalCaptureTargetChanged
        raise RuntimeError('approval target changed')

    async def approval_keys_locked(self, pane_id, keys, *, authorize=None, redraw=None, dsh_retry=None):
        from reader_approval import ApprovalNotSent
        args = ['send-keys', '-t', pane_id, *keys]
        stage = 'target_unavailable'
        try:
            if not self._write_lock.locked() or self.master_fd is None or self._closed:
                raise RuntimeError('approval target unavailable')
            stage = 'admission_refused'
            await asyncio.to_thread(admit_command, self.config.tmux_bin, args, session=self.config.session)
            revision, foreground, wrapped_harness, captured = self._approval_captures.get(pane_id, (None,) * 4)
            if redraw is not None:
                from pane_submission import wrapped_claude_foreground

                identity, screen_matches, still_current = redraw
                stage = 'foreground_changed'
                if wrapped_harness != 'claude' or foreground is None or identity[-1] != foreground:
                    raise RuntimeError('approval foreground proof unavailable')
                terminal = wrapped_claude_foreground(foreground)
                if terminal is None:
                    raise RuntimeError('approval foreground unavailable before capture')
                layout = self._approval_layout_revision
            if foreground is not None:
                from pane_submission import wrapped_approval_identity

                pid, tty = foreground[:2]
                target, expected = self._WRAPPED_APPROVAL_FIELDS, captured
                if redraw is not None:
                    expected = '\t'.join(identity[:-1])
                elif wrapped_harness == 'claude':
                    target = '#{pane_id}\t#{pane_pid}\t#{pane_tty}\t#{pane_dead}'
                    expected = f'{pane_id}\t{pid}\t{tty}\t0'
                stage = 'foreground_metadata_unavailable'
                metadata = await self._approval_command_locked(['display-message', '-p', '-t', pane_id, target], limit=4096)
                stage = 'foreground_changed'
                if (metadata != [expected]
                        or await asyncio.to_thread(wrapped_approval_identity, wrapped_harness, pid, tty) != foreground):
                    raise RuntimeError('approval foreground process changed before key write')
            if dsh_retry is not None:
                from pane_submission import wrapped_dsh_foreground

                identity, layout, matches = dsh_retry
                stage = 'dsh_approval_changed'
                if (wrapped_harness != 'dsh' or foreground is None or authorize is None or redraw is not None
                        or identity[-1] != foreground or '\t'.join(identity[:-1]) != captured):
                    raise RuntimeError('dsh target changed')
                stage = 'screen_revision_changed'
                if revision[1] != layout or self._approval_layout_revision != layout:
                    raise RuntimeError('dsh layout changed')
                if self._approval_generation(pane_id)[0] > revision[0]:
                    # Admission and process discovery can span a spinner tick.
                    # Only a fresh matching menu can establish a later boundary.
                    stage = 'target_unavailable'
                    lines, final = await self._approval_command_locked(
                        ['capture-pane', '-p', '-J', '-t', pane_id], observe_pane=pane_id)
                    if final is None:
                        raise RuntimeError('missing dsh capture revision')
                    stage = 'screen_revision_changed'
                    if final[0] <= revision[0] or final[1] != layout or self._approval_layout_revision != layout:
                        raise RuntimeError('invalid dsh capture generation')
                    stage = 'dsh_approval_changed'
                    if not matches('\n'.join(lines).rstrip()):
                        raise RuntimeError('dsh permission changed')
                    revision = final
            if redraw is None and revision != self._approval_generation(pane_id):
                stage = ('admission_refused' if revision is not None and revision[1] != self._approval_layout_revision
                         else 'screen_revision_changed')
                raise RuntimeError('approval screen changed before key write')
        except Exception:
            raise ApprovalNotSent(stage) from None

        def before_first():
            if dsh_retry is not None and not wrapped_dsh_foreground(foreground):
                raise ApprovalNotSent('foreground_changed')
            if redraw is not None and wrapped_claude_foreground(foreground) != terminal:
                raise ApprovalNotSent('foreground_changed')
            current_check = still_current if redraw is not None else authorize
            if not current_check():
                raise ApprovalNotSent('admission_refused')
            # Drain any ready control bytes before the first key byte. The
            # capture revision is stamped at its %end, before later output.
            self._read_ready()
            if self.master_fd is None or self._closed:
                raise ApprovalNotSent('target_unavailable')
            generation = self._approval_generation(pane_id)
            if generation[1] != revision[1]:
                raise ApprovalNotSent('screen_revision_changed' if dsh_retry is not None else 'admission_refused')
            if generation != revision:
                raise ApprovalNotSent('screen_revision_changed')

        payload = (make_tmux_command(args) + '\n').encode('utf-8')
        if redraw is None:
            return await self._write_approval_keys_locked(payload, before_first if authorize else None)

        # Display traffic can overtake the final capture on its way back.
        # Retry only while no key byte was written, and compare every capture
        # against the same dialog, foreground, layout and pending record.
        for _ in range(4):
            try:
                lines, revision = await self._approval_command_locked(
                    ['capture-pane', '-p', '-J', '-t', pane_id], observe_pane=pane_id)
            except Exception:
                raise ApprovalNotSent('screen_revision_changed') from None
            if (revision is None or revision[1] != layout or self._approval_layout_revision != layout
                    or not screen_matches('\n'.join(lines).rstrip())):
                raise ApprovalNotSent('screen_revision_changed')
            if revision != self._approval_generation(pane_id):
                continue
            try:
                return await self._write_approval_keys_locked(payload, before_first)
            except ApprovalNotSent as exc:
                if exc.reason != 'screen_revision_changed':
                    raise
        raise ApprovalNotSent('screen_revision_changed')

    async def _write_approval_keys_locked(self, payload, before_first):
        from reader_approval import ApprovalNotSent

        future = asyncio.get_running_loop().create_future()
        self._pending_blocks.append(future)
        if before_first is None:
            await self._write_master(payload)
        else:
            try:
                await self._write_master(payload, before_first=before_first)
            except (ApprovalNotSent, BlockingIOError) as exc:
                with contextlib.suppress(ValueError):
                    self._pending_blocks.remove(future)
                future.cancel()
                if isinstance(exc, BlockingIOError):
                    raise ApprovalNotSent('admission_refused') from None
                raise
        result = await asyncio.wait_for(future, 3)
        if not result.ok:
            raise RuntimeError('approval key acknowledgement unavailable')

    async def send_input(
        self, pane_id: str, data: str, *, binary: bool = False, acknowledge=False
    ) -> str | None:
        # xterm hands classic (non-SGR) mouse reports to onBinary as a string
        # of byte values 0-255; UTF-8 would turn a coordinate byte >= 0x80
        # into two bytes and the app would misread the report.
        if binary:
            try:
                raw = data.encode("latin-1")
            except UnicodeEncodeError:
                return
        else:
            raw = data.encode("utf-8", errors="replace")
        commands = [
            ['send-keys', '-t', pane_id, '-H', *[f'{byte:02x}' for byte in raw[start:start+64]]]
            for start in range(0, len(raw), 64)
        ]
        if not commands:
            return
        if self.master_fd is None:
            raise RuntimeError('tmux control bridge is not running')
        # One input intent, one admission, one lock. No other command can
        # interleave between the proof and any chunk of this paste.
        async with self._write_lock:
            await asyncio.to_thread(admit_command, self.config.tmux_bin, commands[0], session=self.config.session)
            acknowledgements = []
            try:
                for args in commands:
                    pending = asyncio.get_running_loop().create_future() if acknowledge else None
                    if pending is not None:
                        acknowledgements.append(pending)
                        self._bounded_blocks[pending] = 4096
                    self._pending_blocks.append(pending)
                    await self._write_master((make_tmux_command(args) + '\n').encode('utf-8'))
                if acknowledge:
                    results = await asyncio.wait_for(asyncio.gather(*acknowledgements), 3)
                    return 'accepted' if all(result.ok and not result.overflow for result in results) else 'unknown'
            except (OSError, RuntimeError, asyncio.TimeoutError):
                if not acknowledge:
                    raise
                # A partial write can leave the control command stream misaligned.
                self._abort_mobile_stream()
                return 'unknown'

    @staticmethod
    def _queue_signature(view, process, incarnation, text):
        # The bridge owns one session. Include the native queue in order,
        # but keep only a digest of the terminal text.
        scope = (incarnation, view.identity, process, view.editor, view.turn_marker,
                 view.queue_rows, text)
        return hashlib.sha256(repr(scope).encode()).digest()

    @staticmethod
    def _same_clock(start, view, since):
        if start is None:
            return view.turn_seconds is None
        return (view.turn_seconds is not None and view.turn_seconds >= start
                and abs(view.turn_seconds - start - (time.monotonic() - since)) < 1.5)

    def _remember_tail(self, pane_id, before, view, process, text, diagnostics):
        rows = view.queue_rows
        if (not process or not rows or not view.empty or not view.has_output_generation
                or not before.running or not (view.running or view.agy_queued_spinner)
                or view.editor != 'codex' and len(rows) != 1
                or view.editor != before.editor or rows[:-1] != before.queue_rows
                or view.turn_marker != before.turn_marker or not view.native_queue_ready):
            return
        tail = rows[-1]
        prefix = tail.removesuffix('…') if tail.endswith('…') else tail.removesuffix('...')
        clipped = prefix != tail
        if (not prefix or not text.startswith(prefix) or not clipped and text.rstrip(' ') != tail
                or any(row.startswith(prefix) for row in rows[:-1])):
            return
        # Even a complete label could be recalled and requeued manually.
        # Without a stable native item ID any pane output invalidates it.
        if len(self._queue_receipts) >= 64:
            self._queue_receipts.pop(next(iter(self._queue_receipts)))
        token = uuid.uuid4().hex
        self._queue_receipts[pane_id] = (token, time.monotonic() + 180,
            self._queue_signature(view, process, self._incarnation, text), view.key_state,
            view.turn_seconds, time.monotonic())
        diagnostics['queueId'] = token

    def _proven_tail(self, pane_id, view, process, text, diagnostics):
        stamp = self._queue_receipts.get(pane_id)
        return (stamp and stamp[0] == (diagnostics or {}).get('queueId')
                and time.monotonic() < stamp[1] and stamp[2] == self._queue_signature(view, process, self._incarnation, text)
                and stamp[3] == view.key_state
                and self._same_clock(stamp[4], view, stamp[5]))

    async def submit_prompt(self, pane_id: str, text: str, *, diagnostics=None,
                            mode=None, valid=None) -> str:
        """Hold the host pane lock through visible paste, submit, and confirmation."""
        incarnation = self._incarnation

        def current():
            return self._incarnation == incarnation and (valid is None or valid())

        return await self._composer_effect(pane_id, text, diagnostics=diagnostics,
                                           mode=mode, valid=current)

    async def interrupt(self, pane_id: str) -> str:
        """Interrupt the current turn and check that its editor returns."""
        return await self._composer_effect(pane_id, None)

    async def _composer_effect(self, pane_id: str, text: str | None, *,
                               deadline=None, mobile_admission=None, valid=None, claim=None,
                               diagnostics=None, mode=None, renew_deadline=None) -> str:
        import pane_submission as submission

        wrote = paste_acknowledged = enter_attempted = False
        receipt = None
        accepted = False
        before = last_view = None
        last_input_state = None

        def outcome(status, reason):
            if diagnostics is not None:
                # Only an unsent paste or an explicit tmux refusal permits
                # queue fallback. Clearing a pasted draft also resets wrote.
                if (status == 'refused' and reason == 'steer-state-changed'
                        and not wrote and not paste_acknowledged):
                    reason = 'steer-unavailable'
                    diagnostics['detail'] = 'screen-busy'
                diagnostics["reason"] = reason
                if (status == 'refused' and last_input_state is not None
                        and reason in ('editor-not-ready', 'editor-not-empty', 'editor-changed')):
                    diagnostics['input_state'] = last_input_state
                if status == 'unknown' and wrote and text is not None and mode is None and 'detail' not in diagnostics:
                    # These reasons alone don't say whether Enter went out.
                    if reason in ('pane-changed', 'terminal-unavailable', 'terminal-timed-out'):
                        diagnostics['detail'] = 'enter-attempted' if enter_attempted else 'enter-not-sent'
                    elif reason == 'draft-unconfirmed' and last_view is not None and last_view.scrolled:
                        diagnostics['detail'] = 'scrolled-draft'
            if mobile_admission is not None and text is not None and wrote:
                # After a paste, even a rejected Enter can leave an editable
                # draft. Report that only when the same pane showed our text.
                if (reason in ('screen-changed-before-key', 'draft-unconfirmed')
                        and not (enter_attempted or steer_key_started) and paste_acknowledged
                        and last_view is not None and last_view.identity == before.identity
                        and submission.ready(last_view, text, operator=True)):
                    return 'drafted'
                return 'unknown'
            return status

        if not isinstance(pane_id, str) or not re.fullmatch(r'%[0-9]+', pane_id):
            return outcome('refused', 'invalid-pane')
        strict_mobile = bool(getattr(mobile_admission, 'strict_reverify', False))
        steer = mode == 'steer'
        voice = (steer and mobile_admission is not None and isinstance(text, str)
                 and re.search(r' \[Voice [0-9a-f]{8} · Reply briefly in spoken language\.[^\]\n]*\]\Z', text) is not None)
        native = mode in submission.QUEUE_MODES
        if mode is not None and (not (steer or native) or not submission.composed_steer_text(text)):
            return outcome('refused', 'invalid-steer-input')
        one_line = submission.plain_steer_text(text)
        # A last word such as @name or :smile can open a completion that takes
        # Enter and rewrites the prompt. A space ends it.
        if (text and mode in (None, 'queue') and not text.lstrip().startswith(('/', '$', '!'))
                and set('@$:\\') & set(re.split(r'\s', text)[-1])):
            text += ' '
        target = self.config.tmux_bin
        ordinary_deadline = deadline is None
        if ordinary_deadline:
            deadline = time.monotonic() + submission.TIMEOUT
        name = 'orrery-compose-' + uuid.uuid4().hex
        paste = ['paste-buffer', '-r', '-p', '-d', '-b', name, '-t', pane_id]
        escape = ['send-keys', '-t', pane_id, 'Escape']
        pending = None
        conditional_result = None

        class EditorNotReady(RuntimeError):
            pass

        class OutputBeforePaste(EditorNotReady):
            pass

        class KeyNotSent(RuntimeError):
            pass

        class ScreenChangedBeforeKey(KeyNotSent):
            pass

        class RedrawBeforeWrite(ScreenChangedBeforeKey):
            pass

        def check_stream():
            remaining = deadline - time.monotonic()
            if (self.master_fd is None or self._closed or remaining <= 0
                    or (valid is not None and not valid())):
                raise TargetRefused('tmux prompt unavailable')
            return remaining

        async def begin_command(args, limit=4096, *, before_first=None, conditional=False, observe=False):
            nonlocal pending, conditional_result
            remaining = check_stream()
            loop = asyncio.get_running_loop()
            pending = loop.create_future()
            # Format-mode if-shell emits a separate ACK for the chosen branch.
            conditional_result = loop.create_future() if conditional else None
            queued = (pending, conditional_result) if conditional else (pending,)
            if observe:
                self._approval_observations[pending] = pane_id
            for reply in queued:
                self._bounded_blocks[reply] = limit
                self._pending_blocks.append(reply)
            payload = (make_tmux_command(args) + '\n').encode('utf-8')
            if before_first is None:
                await asyncio.wait_for(self._write_master(payload), remaining)
                return
            try:
                async with asyncio.timeout(remaining):
                    await self._write_master(payload, before_first=before_first)
            except GuardedControlShortWrite:
                pending = conditional_result = None  # The writer already quarantined the stream.
                raise
            except (BlockingIOError, KeyNotSent, TargetRefused, EditorNotReady) as exc:
                # The guarded writer raises these before sending any byte.
                for reply in queued:
                    with contextlib.suppress(ValueError):
                        self._pending_blocks.remove(reply)
                    self._bounded_blocks.pop(reply, None)
                    reply.cancel()
                pending = conditional_result = None
                if isinstance(exc, BlockingIOError) and not steer:
                    raise KeyNotSent('key-write-blocked') from None
                raise

        async def complete_command():
            nonlocal pending, conditional_result
            result = await asyncio.wait_for(pending, max(0, deadline - time.monotonic()))
            if conditional_result is not None:
                pending, conditional_result = conditional_result, None
                if not result.ok or result.overflow or (steer and result.lines):
                    raise OSError('guarded tmux command acknowledgement failed')
                result = await asyncio.wait_for(pending, max(0, deadline - time.monotonic()))
            pending = None
            return result

        turn_changed = False

        def same_turn(view):
            nonlocal turn_changed, last_seconds
            if (view is None or not view.running or not initial_turn.running
                    or view.turn_marker != initial_turn.turn_marker
                    or not self._same_clock(initial_turn.turn_seconds, view, turn_observed)
                    or last_seconds is not None and view.turn_seconds < last_seconds):
                turn_changed = True
            elif view.turn_seconds is not None:
                last_seconds = view.turn_seconds
            return not turn_changed

        async def begin_steer_effect(args, generation, view, draft, *, confirm=False):
            nonlocal steer_key_started
            conditional = view.editor == 'agy'
            if conditional:
                args = guard_agy_steer_command(view, args)
            elif confirm and view.steer_revision is not None:
                # tmux 3.6a can recheck pane, geometry and caret here, but not the draft text.
                args = submission.observed_key_command(pane_id, view, key)
                conditional = True

            def before_first():
                nonlocal steer_key_started
                current_process = (submission.steer_process(view, allow_unlinked_agy=True)
                                   if view.editor == 'agy' else submission.steer_process(view))
                if view.editor == 'agy':
                    # An option change need not produce any pane output.
                    state = submission.read_agy_steer_state(
                        view, binary=tmux_argv(target)[0], timeout=min(check_stream(), .25), **tmux_env(target))
                    if state != view.agy_steer_state:
                        raise TargetRefused('steer state changed')
                self._read_ready()
                check_stream()
                if (self._buffer or self._discard_block_line or self._current_block is not None
                        or current_process != process or not same_turn(view)
                        or submission.steer_key(view, current_process, draft) != key):
                    raise TargetRefused('steer state changed')
                revision = self._approval_generation(pane_id)
                if generation != revision:
                    if view.steer_observed and revision[1] == generation[1]:
                        raise ScreenChangedBeforeKey('steer screen changed before key write')
                    raise TargetRefused('steer state changed')
                steer_key_started = confirm

            try:
                await begin_command(args, before_first=before_first, conditional=conditional)
            except (BlockingIOError, GuardedControlShortWrite):
                steer_key_started = False
                raise

        async def command(args, limit=4096, *, observe=False):
            await begin_command(args, limit, observe=observe)
            return await complete_command()

        def agy_spinner_retry(view):
            return (not steer and bool(text) and view is not None
                    and view.editor == 'agy' and view.has_output_generation
                    and (view.running or (view.agy_queued_spinner and mode is None and one_line)))

        async def capture_with_metadata(*, preserve_spaces=False):
            nonlocal last_view, last_input_state
            last_view = last_input_state = None
            steer_options = {'steer': True} if steer or native else {}
            metadata = submission.metadata_command(pane_id, **steer_options)
            capture_args = submission.screen_command(pane_id)
            # A working turn redraws without changing the pane or its editor.
            # Read the whole frame again until nothing moved during one read.
            settle = min(deadline, time.monotonic() + submission.REDRAW_GRACE)
            attempts = 0
            while attempts < 3 or time.monotonic() < settle:
                attempts += 1
                reading = self._approval_generation(pane_id) if steer else None
                meta = await command(metadata)
                screen = await command(capture_args, 262144)
                exact = await command(['capture-pane', '-e', '-J', '-p', '-t', pane_id], 262144) if preserve_spaces else None
                current = await command(metadata, observe=True)
                if (not meta.ok or meta.overflow or not screen.ok or screen.overflow or not current.ok
                        or current.overflow or (exact is not None and (not exact.ok or exact.overflow))
                        or len(meta.lines) != 1 or len(current.lines) != 1):
                    break
                if current.lines != meta.lines:
                    await asyncio.sleep(.025)
                    continue
                view = submission.frame(meta.lines[0], screen.lines, pane_id, **steer_options)
                if (steer and view and view.key_state and not view.has_output_generation
                        and view.editor in ('claude', 'codex', 'hermes', 'dsh')):
                    # Equal cursor positions alone cannot prove a stable screen.
                    # Reject output or layout changes spanning this capture.
                    if current.revision != reading:
                        await asyncio.sleep(.025)
                        continue
                    view = replace(view, steer_revision=reading)
                if steer and paste_acknowledged and not enter_attempted:
                    view = submission.rendered_steer(view, text, screen.lines, voice=voice)
                    # Claude hides the interrupt hint while editing. Enter also
                    # submits normally if streaming ended during this paste.
                    if (view and view.steer_editor
                            and (view.editor == 'claude' or
                                 (view.editor == 'codex' and view.running and view.turn_seconds is None
                                  and submission.codex_draft_footer(screen.lines)))
                            and view.steer_observed and view.identity == before.identity
                            and submission.steer_draft_matches(view, text)):
                        # The previous prompt can reflow or scroll off while
                        # the acknowledged draft remains intact at the caret.
                        view = replace(view, running=True, turn_marker=initial_turn.turn_marker)
                if (view and (steer or mode == 'promote') and not view.steer_draft_visible
                        and len(view.steer_wrap_rows) > 1 and view.has_output_generation):
                    joined = await command(['capture-pane', '-J', '-p', '-t', pane_id], 262144)
                    current = await command(metadata, observe=True)
                    if not current.ok or current.overflow or current.lines != meta.lines:
                        continue
                    if joined.ok and not joined.overflow:
                        view = submission.verified_wrap(view, screen.lines, joined.lines,
                                                       int(meta.lines[0].split('\t')[4]))
                if submission.needs_wrapped_editor(view, text):
                    view = await asyncio.to_thread(submission.confirm_wrapped_editor, view)
                last_view = view
                if receipt:
                    receipt.observe(view, text)
                fields = meta.lines[0].split('\t')
                cursor = int(fields[4])
                if view is not None:
                    # Record only parser state, never prompt or screen contents.
                    last_input_state = {
                        'draft': 'unavailable' if view.draft is None else 'nonempty' if view.draft else 'empty',
                        'editor': view.editor, 'waiting': view.waiting, 'selected': view.selected,
                        'redrawing': view.redrawing, 'bracketed': view.bracketed,
                        'cursor_row': cursor, 'screen_rows': len(screen.lines),
                        'pane_in_mode': bool(int(fields[5])),
                    }
                    if len(fields) > 6 and fields[6].isdigit():
                        last_input_state['cursor_column'] = int(fields[6])
                lines = submission.agy_spinner_screen(exact.lines, screen.lines, cursor, text=text) if exact is not None else None
                return view, meta.lines[0], current.revision, lines
            return None, None, None, None

        async def capture():
            view, _, _, _ = await capture_with_metadata()
            return view

        async def capture_steer_effect():
            initial = self._approval_generation(pane_id)
            view, _, observed, _ = await capture_with_metadata()
            # Capture retries can settle on a newer stable frame while the
            # working TUI redraws. Preserve any change in pane layout.
            if view is not None and view.steer_observed and observed and observed[1] == initial[1]:
                return view, observed
            return view, initial

        async def start_steer_effect(args, view, generation, draft, *, confirm=False):
            def redraw_generation(frame):
                return frame.steer_revision or frame.key_state.partition(':')[0]

            def redraw_state(frame):
                state = frame.key_state.split(':')[1:]
                if confirm and frame.steer_wrap_rows:
                    # Output above a wrapped draft can move its verified
                    # caret vertically without changing the pane geometry.
                    del state[5]
                return state

            settle = min(deadline, time.monotonic() + submission.REDRAW_GRACE)
            while time.monotonic() < settle:
                try:
                    await begin_steer_effect(args, generation, view, draft, confirm=confirm)
                except ScreenChangedBeforeKey:
                    if strict_mobile:
                        return None
                    await asyncio.sleep(submission.POLL)
                    current, revision = await capture_steer_effect()
                    if (not same_turn(current) or current.identity != view.identity or current.editor != view.editor
                            or current.foreground_command != view.foreground_command
                            or not current.steer_observed or revision[1] != generation[1]
                            or redraw_state(current) != redraw_state(view)
                            or redraw_generation(current) == redraw_generation(view)
                            or submission.steer_key(current, process, draft) != key):
                        return None
                    view, generation = current, revision
                else:
                    return view
            return None

        async def refuse_steer(reason):
            nonlocal deadline, wrote
            if not paste_acknowledged:
                return outcome('refused', reason)
            if steer_key_started:
                return outcome('unknown', reason)
            # The Reader gives every utterance a fresh nonce. Only within this
            # acknowledged paste, before any submit key, can that exact wire
            # text identify our draft across a turn change. Never use it to send.
            def can_clear(frame):
                if same_turn(frame):
                    return True
                return (voice and not enter_attempted and reason == 'steer-state-changed' and frame is not None
                        and frame.foreground_command == before.foreground_command
                        and submission.steer_draft_matches(frame, text))

            # A refusal after paste is definitive only if the editor is empty.
            # Give a local submission whose time ran out a brief cleanup window
            # while retaining the pane lock. Mobile keeps its admission deadline.
            stop = time.monotonic() + 1.2
            deadline = stop if ordinary_deadline else min(deadline, stop)
            layout = self._approval_layout_revision
            try:
                while time.monotonic() < deadline:
                    async with authorized():
                        view, generation = await capture_steer_effect()
                        if (not can_clear(view) or generation[1] != layout or view.identity != before.identity
                                or view.editor != before.editor
                                or not view.steer_editor or view.waiting or view.selected or view.redrawing
                                or view.scrolled or view.draft_continues or view.dsh_clipped or view.paste_chars is not None
                                or view.bash_mode or view.mcp_preparing or view.bracketed is False):
                            return outcome('unknown', reason)
                        if submission.steer_draft_matches(view, ''):
                            break
                        if not view.steer_observed or not submission.steer_draft_matches(view, text):
                            return outcome('unknown', reason)

                        def before_clear():
                            current_process = (submission.steer_process(view, allow_unlinked_agy=True)
                                               if view.editor == 'agy' else submission.steer_process(view))
                            self._read_ready()
                            check_stream()
                            revision = self._approval_generation(pane_id)
                            if (not can_clear(view) or current_process != process or revision[1] != generation[1]
                                    or self._buffer or self._discard_block_line or self._current_block is not None):
                                raise KeyNotSent('steer-draft-changed-before-clear')
                            if revision != generation:
                                raise ScreenChangedBeforeKey('steer screen changed before clear')

                        args = submission.observed_key_command(pane_id, view, 'BSpace', repeat=len(text))
                        try:
                            await begin_command(args, before_first=before_clear, conditional=True)
                        except ScreenChangedBeforeKey:
                            continue
                    result = await complete_command()
                    if not result.ok or result.overflow:
                        return outcome('unknown', reason)
                    if result.lines == [submission.KEY_REFUSED]:
                        await asyncio.sleep(submission.POLL)
                        continue
                    if result.lines:
                        return outcome('unknown', reason)
                    break
                confirmation = submission.SubmissionConfirmation(before, text)
                while time.monotonic() < deadline:
                    current = await capture()
                    if current is None or current.identity != before.identity:
                        break
                    if confirmation.accepted(current) and submission.steer_draft_matches(current, ''):
                        wrote = False
                        return outcome('refused', reason)
                    await asyncio.sleep(submission.POLL)
            except TargetRefused:
                return outcome('unknown', reason)
            except (OSError, RuntimeError, asyncio.TimeoutError):
                if pending is not None and self.master_fd is not None:
                    self._abort_mobile_stream()
            return outcome('unknown', reason)

        async def capture_retry_screen(metadata, generation):
            if generation != self._approval_generation(pane_id):
                return None
            # Keep this separate from the parser's row-aligned capture.
            # tmux -J preserves trailing spaces and joins wrapped rows.
            screen = await command(['capture-pane', '-e', '-J', '-p', '-t', pane_id], 262144)
            if not screen.ok or screen.overflow or not screen.lines:
                return None
            current = await command(submission.metadata_command(pane_id))
            if (current.ok and not current.overflow and current.lines == [metadata]
                    and generation == self._approval_generation(pane_id)):
                return screen.lines
            return None

        async def begin_observed_key(view, key, observation):
            nonlocal enter_attempted
            args = submission.observed_key_command(pane_id, view, key)
            if args is None:
                raise KeyNotSent('completion-generation-unavailable')
            fd, incarnation, generation = observation

            def before_first():
                nonlocal enter_attempted
                self._read_ready()
                if self.master_fd != fd or self._incarnation != incarnation:
                    raise KeyNotSent('pane-changed')
                try:
                    check_stream()
                except TargetRefused:
                    raise KeyNotSent('pane-changed') from None
                if self._buffer or generation != self._approval_generation(pane_id):
                    raise RedrawBeforeWrite('screen-changed-before-key')
                if key == 'C-m' or mode == 'queue' and key == 'Tab':
                    if receipt:
                        receipt.last = None
                    enter_attempted = True

            try:
                await begin_command(args, before_first=before_first, conditional=args[0] == 'if-shell')
            except KeyNotSent:
                if key == 'C-m' or mode == 'queue' and key == 'Tab':
                    enter_attempted = False
                raise

        async def foreground(view):
            if view is not None and view.editor and view.steer_editor and view.running:
                kwargs = {'allow_unlinked_agy': True} if view.editor == 'agy' else {}
                return await asyncio.to_thread(submission.steer_process, view, **kwargs)
            return None

        def submit_key(view):
            if mode == 'queue' and (view.codex_queue_hint or view.editor in {'codex', 'dsh'} and view.running):
                return 'Tab'
            return 'C-m'

        streaming_output = False

        def streaming_rows(lines):
            # tmux -J can pad even the draft to the pane width on redraw.
            # The parsed draft and cursor must still match in retry_key.
            start = lines.index(submission.AGY_SPINNER_NORMALIZED)
            return [row.rstrip(' ') for row in lines[start:]]

        async def retry_key(view, key, screen_lines, observation):
            nonlocal streaming_output
            fd, incarnation, generation = observation
            retry_generation = self._approval_generation(pane_id)
            if screen_lines is None or generation[1] != retry_generation[1]:
                raise ScreenChangedBeforeKey('screen-changed-before-key')
            agy = view.editor == 'agy'
            current, retry_metadata, revision, lines = await capture_with_metadata(preserve_spaces=agy)
            if (current is None or replace(current, key_state=view.key_state) != view
                    or (current.key_state or '').partition(':')[2] != (view.key_state or '').partition(':')[2]):
                raise ScreenChangedBeforeKey('screen-changed-before-key')
            if agy:
                if not current.has_output_generation or revision is None or revision[1] != retry_generation[1]:
                    raise ScreenChangedBeforeKey('screen-changed-before-key')
                retry_generation = revision
                current_lines = lines
            else:
                current_lines = await capture_retry_screen(retry_metadata, retry_generation)
            # Output above a verified spinner can stream between attempts.
            # Compare every row below it, including styling.
            marker = submission.AGY_SPINNER_NORMALIZED
            if (agy and key == 'C-m' and streaming_prompt(view, screen_lines)
                    and current_lines is not None and marker in current_lines):
                streaming_output = current_lines != screen_lines
                screen_lines = streaming_rows(screen_lines)
                current_lines = streaming_rows(current_lines)
            if current_lines != screen_lines:
                raise ScreenChangedBeforeKey('screen-changed-before-key')
            await begin_observed_key(current, key, (fd, incarnation, retry_generation))
            return current

        def streaming_prompt(view, lines):
            if not one_line or view.selected or view.scrolled or submission.AGY_SPINNER_NORMALIZED not in lines:
                return False
            if mode == 'queue' and view.editor == 'agy' and view.native_queue_ready:
                return submission.steer_draft_matches(submission.rendered_steer(view, text, lines), text)
            return normal_prompt

        def redraw_may_retry(view):
            # No key went out, and plain text opens no picker: the next loop
            # turn reads the draft again before another guarded Enter.
            # An idle Antigravity repaints the same screen every two seconds.
            # A picker we moved through keeps its single attempt, and the last
            # second is left for reporting why nothing was sent.
            if view.editor == 'agy':
                return (navigated is None and view.has_output_generation and time.monotonic() < deadline - 1
                        and not (view.running or view.agy_queued_spinner))
            return (view.editor in ('claude', 'codex') and not view.selected
                    and not text.lstrip().startswith(('/', '$')))

        async def begin_submit_key(view, metadata, observation, lines):
            screen_lines = None
            # Phone commits cannot resume a draft. For a fresh multiline reply
            # ready() checks the visible tail and the number of hidden rows.
            phone_scroll = (mobile_admission is not None and normal_prompt and multiline
                            and view.scrolled and view.running and not view.selected
                            and not text.lstrip().startswith(('/', '!', '$', '>'))
                            and lines is not None and submission.AGY_SPINNER_NORMALIZED in lines)
            retry_agy = (lines is not None and agy_spinner_retry(view)
                         and (not view.scrolled or phone_scroll or repeated_redraws(view, lines))
                         and not (view.slash_view or view.draft_continues
                                  or view.redrawing or view.mcp_preparing)
                         and submission.ready(view, text, operator=True))
            if retry_agy:
                screen_lines = lines
            elif view.editor == 'hermes':
                screen_lines = await capture_retry_screen(metadata, observation[2])
            try:
                await begin_observed_key(view, submit_key(view), observation)
            except RedrawBeforeWrite:
                if retry_agy and (phone_scroll or streaming_prompt(view, screen_lines)):
                    # Leave the current admission before finish_submit_key
                    # verifies the recipient and composer again.
                    return view, screen_lines
                if strict_mobile:
                    raise KeyNotSent('screen-changed-before-key') from None
                if retry_agy and repeated_redraws(view, screen_lines):
                    return view, screen_lines
                # No key was sent. Require a fresh, matching screen and keep
                # both the local revision check and tmux's server-side guard.
                return await retry_key(view, submit_key(view), screen_lines, observation), None
            return view, screen_lines if retry_agy else None

        def repeated_redraws(view, lines):
            if (mobile_admission is not None or mode is not None or view.selected
                    or submission.AGY_SPINNER_NORMALIZED not in lines):
                return False
            if view.scrolled:
                # Only retry a fresh paste. A resumed draft could have changed above the viewport.
                return (view.running and not resume_only and multiline
                        and not text.lstrip().startswith(('/', '!', '$', '>')))
            return one_line

        async def finish_submit_key(view, lines, observation):
            nonlocal enter_attempted
            result = await complete_command() if pending is not None else None
            if lines is None:
                return view, result
            # Only unsent keys can retry: no bytes written locally, or tmux
            # explicitly ran its refusal branch. Never retry an uncertain ACK.
            queued_stream = mode == 'queue' and streaming_prompt(view, lines)
            retries = 4 if queued_stream or repeated_redraws(view, lines) else 1
            while retries or (not queued_stream and streaming_output and time.monotonic() < deadline - 1):
                if result is not None:
                    if not result.ok or result.overflow or result.lines != [submission.KEY_REFUSED]:
                        break
                    enter_attempted = False
                if retries:
                    retries -= 1
                else:
                    await asyncio.sleep(submission.POLL)
                try:
                    async with authorized():
                        view = await retry_key(view, submit_key(view), lines, observation)
                except RedrawBeforeWrite:
                    result = None
                    continue
                result = await complete_command()
            if result is None:
                raise ScreenChangedBeforeKey('screen-changed-before-key')
            return view, result

        @contextlib.asynccontextmanager
        async def authorized():
            check_stream()
            if mobile_admission is not None:
                async with mobile_admission(deadline):
                    check_stream()
                    yield
                return
            await asyncio.to_thread(admit_command, target, escape if text is None else paste,
                                    session=self.config.session)
            yield

        # pane_pid can remain the wrapper shell while the foreground editor changes.
        normal_prompt = text is not None and mode is None
        first_job = first_command = first_editor = None
        waited_for_lock = resume_only = False
        draft_revision = None

        def recorded_draft(view):
            if (lock is None or loaded or mobile_admission is not None or text.lstrip().startswith(('/', '$'))
                    or not view.draft or not submission.ready(view, text, operator=True)):
                return False
            digest = submission.operator_paste_digest(view, text)
            with contextlib.suppress(OSError):
                return os.pread(lock, len(digest) + 1, 0) == digest
            return False

        def check_draft(view, metadata, *, preparing=False):
            nonlocal first_editor, resume_only
            if view is None or view.identity != observed.identity:
                raise EditorNotReady('pane-changed')
            if not normal_prompt and not view.empty:
                return
            if normal_prompt:
                if (view.foreground_command != first_command
                        or first_editor and view.editor and view.editor != first_editor):
                    raise EditorNotReady('editor-changed')
                first_editor = first_editor or view.editor
            if view.bash_mode:
                raise EditorNotReady('editor-shell-mode')
            if view.mcp_preparing and not preparing:
                raise EditorNotReady('antigravity-mcp-preparing')
            if view.bracketed is False or (normal_prompt and not view.allows_paste(text, operator=True)):
                raise EditorNotReady('paste-unavailable')
            if view.waiting or view.selected or int(metadata.split('\t')[5]):
                raise EditorNotReady('editor-not-ready')
            # An owned draft may resume with Enter, but can never turn into a new paste.
            if normal_prompt and (view.draft or resume_only):
                if not recorded_draft(view):
                    raise EditorNotReady('editor-not-empty' if view.draft else 'editor-changed')
                resume_only = True
            elif view.scrolled or view.slash_view or view.draft_continues:
                raise EditorNotReady('editor-not-ready')
            if normal_prompt and view.draft is None and not preparing and first_job is None:
                raise EditorNotReady('editor-not-ready')

        async def capture_draft(*, admission_held=False):
            def settling(view):
                return view.redrawing or (mode is None and view.draft is None)

            async def read():
                nonlocal draft_revision
                view, metadata, draft_revision, _ = await capture_with_metadata()
                check_draft(view, metadata)
                if first_job is not None:
                    job = await asyncio.to_thread(submission.foreground_job, view, first_editor)
                    if job != first_job:
                        raise EditorNotReady('editor-changed')
                return view

            view = await read()
            if not settling(view):
                return view
            # A partial redraw can hide the editor without setting redrawing.
            # Retry reads only, before any paste, and stop at a known blocker.
            redraw_deadline = min(deadline, time.monotonic() + submission.REDRAW_GRACE)
            while time.monotonic() + submission.POLL < redraw_deadline:
                await asyncio.sleep(submission.POLL)
                async with (contextlib.nullcontext() if admission_held else authorized()):
                    view = await read()
                if not settling(view):
                    if view.empty:
                        async with (contextlib.nullcontext() if admission_held else authorized()):
                            view = await read()
                    return view
            return view

        async def promote_native(before, process, recalled_text):
            nonlocal wrote
            claimed = False
            observed = time.monotonic()

            def matches(view, *, recalled):
                if (view is None or view.identity != before.identity or view.editor != before.editor
                        or not view.native_queue_ready or not view.steer_draft_visible or not view.has_output_generation
                        or view.selected or view.waiting or view.scrolled or view.mcp_preparing):
                    return False
                if recalled:
                    return (view.running and view.turn_marker == before.turn_marker
                            and self._same_clock(before.turn_seconds, view, observed)
                            and view.queue_rows == before.queue_rows[:-1]
                            and submission.steer_draft_matches(view, recalled_text))
                return view.empty and self._proven_tail(pane_id, view, process, text, diagnostics) and (view.running or view.editor == 'agy')

            async def effect(key, *, recalled=False):
                nonlocal claimed, wrote
                for _ in range(3):
                    async with authorized():
                        # Codex redraws every 33 ms while it works. Read the
                        # screen last, so that the key can follow in time.
                        if await asyncio.to_thread(submission.steer_process, before) != process:
                            return 'refused'
                        view, _, generation, _ = await capture_with_metadata()
                        if not matches(view, recalled=recalled):
                            return 'refused'
                        if mode == 'queue-status':
                            return 'accepted'
                        if not claimed and claim is not None and not claim():
                            return 'refused'
                        claimed = True
                        try:
                            await begin_observed_key(view, key, (self.master_fd, self._incarnation, generation))
                        except ScreenChangedBeforeKey:
                            continue
                    wrote = True
                    result = await complete_command()
                    if not result.ok or result.overflow:
                        self._queue_receipts.pop(pane_id, None)
                        return 'unknown'
                    if result.lines != [submission.KEY_REFUSED]:
                        self._queue_receipts.pop(pane_id, None)
                        return 'accepted'
                return 'refused'

            result = await effect(submission.QUEUE_PROMOTE_KEYS[before.editor])
            if mode == 'queue-status' or result != 'accepted':
                return result
            if before.editor != 'agy':
                while time.monotonic() < deadline:
                    view = await capture()
                    if view and not view.running:
                        return 'unknown'
                    if matches(view, recalled=True):
                        break
                    await asyncio.sleep(submission.POLL)
                if await effect('C-m', recalled=True) != 'accepted':
                    return 'unknown'  # Recall may have left the text in the editor.
            while time.monotonic() < deadline:
                view = await capture()
                if (view and view.identity == before.identity and view.editor == before.editor
                        and view.empty and view.queue_rows == before.queue_rows[:-1]
                        and view.queued_prompt != text):
                    return 'accepted'
                await asyncio.sleep(submission.POLL)
            return 'unknown'

        async with self._write_lock:
            lock = None
            loaded = steer_key_started = False
            problem = None
            record = b''
            try:
                async with authorized():
                    observed, observed_meta, _, _ = await capture_with_metadata()
                if steer:
                    initial_turn, turn_observed = observed, time.monotonic()
                    last_seconds = observed.turn_seconds if observed else None
                if normal_prompt and observed is not None:
                    first_command = observed.foreground_command
                    first_editor = observed.editor or next((editor for editor, commands in
                        submission.EDITOR_EXECUTABLES.items() if observed.foreground_command in commands), None)
                    first_job = await asyncio.to_thread(submission.foreground_job, observed, first_editor)
                preparation_deadline = deadline
                if not steer and observed is not None and observed.mcp_preparing and ordinary_deadline:
                    preparation_deadline = time.monotonic() + submission.MCP_PREPARATION_WAIT
                    deadline = preparation_deadline + submission.TIMEOUT
                while (not steer and observed is not None and observed.mcp_preparing
                       and time.monotonic() + submission.POLL < preparation_deadline):
                    if normal_prompt:
                        check_draft(observed, observed_meta, preparing=True)
                    await asyncio.sleep(submission.POLL)
                    async with authorized():
                        updated, observed_meta, _, _ = await capture_with_metadata()
                    if updated is None or updated.identity != observed.identity:
                        return outcome('refused', 'pane-changed')
                    observed = updated
                if observed is None:
                    return outcome('refused', 'input-not-found')
                if observed.mcp_preparing:
                    return outcome('refused', 'antigravity-mcp-preparing')
                if ordinary_deadline:
                    deadline = time.monotonic() + submission.TIMEOUT
                while time.monotonic() < deadline:
                    lock = submission.try_lock(observed)
                    if lock is not None:
                        break
                    waited_for_lock = True
                    await asyncio.sleep(submission.POLL)
                if lock is None:
                    return outcome('refused', 'pane-locked')

                if normal_prompt:
                    check_draft(observed, observed_meta)
                if text is None or steer:
                    async with authorized():
                        before = await capture()
                else:
                    before = await capture_draft()
                if before is None or before.identity != observed.identity:
                    return outcome('refused', 'pane-changed')
                if before.mcp_preparing:
                    return outcome('refused', 'antigravity-mcp-preparing')
                if normal_prompt and (before.editor or first_editor) == 'codex' and text.lstrip().startswith('/'):
                    resolve = getattr(self, 'codex_skill_prompt', None)
                    if resolve:
                        paths = await command(['display-message', '-p', '-t', pane_id, '#{pane_current_path}'])
                        cwd = paths.lines[0] if paths.ok and not paths.overflow and len(paths.lines) == 1 else None
                        text = await asyncio.to_thread(resolve, text, cwd)
                    token = text.split(None, 1)[0].casefold()
                    if any(cmd.startswith(token) and cmd != token for cmd in submission.SENSITIVE_SLASH_COMMANDS):
                        return outcome('refused', 'unsafe-slash-prefix')
                if mode in {'queue-status', 'promote'}:
                    # Codex and dsh drop the space after a recalled prompt, so @name (or
                    # $skill in Codex) opens a completion and the text stays unsent.
                    if (not before.queue_rows or not before.empty
                            or set({'codex': '@$', 'dsh': '@'}.get(before.editor, '')) & set(re.split(r'\s', text)[-1])):
                        return outcome('refused', 'native-queue-changed')
                    process = await asyncio.to_thread(submission.steer_process, before)
                    if process is None:
                        return outcome('refused', 'native-queue-changed')
                    recalled_text = text
                    if set('@$:\\') & set(re.split(r'\s', text)[-1]):
                        text += ' '  # Match the completion separator added on enqueue.
                    result = await promote_native(before, process, recalled_text)
                    return result if result == 'accepted' else outcome(result, 'native-queue-changed')
                if text is not None and before.bash_mode:
                    # A paste into an empty shell editor would run as a command
                    # on the terminal's next Enter. Refuse before loading one.
                    return outcome('refused', 'editor-shell-mode')
                if text is None:
                    # Phone stop is only for a verified running turn. Keep
                    # target admission held through the key write, not its ACK.
                    async with (authorized() if mobile_admission is not None
                                else contextlib.nullcontext()):
                        if mobile_admission is not None:
                            current = await capture()
                            if (not observed.running or not before.running or current is None
                                    or current.identity != before.identity
                                    or current.editor != before.editor or not current.running
                                    or current.waiting or current.selected or current.mcp_preparing):
                                return outcome('refused', 'turn-not-running')
                            before = current
                        keys = escape
                        if before.hermes:
                            # An idle Ctrl+C can exit Hermes. A second Ctrl+C within
                            # two seconds can force an exit even during a running turn.
                            now = time.monotonic()
                            last = self._last_hermes_interrupt
                            if (not before.running or not before.empty or
                                    (last is not None and last[0] == before.identity and now - last[1] < 2)):
                                return 'refused'
                            self._last_hermes_interrupt = before.identity, now
                            keys = ['send-keys', '-t', pane_id, 'C-c']
                        wrote = True
                        await begin_command(keys)
                    result = await complete_command()
                    if not result.ok or result.overflow:
                        return 'unknown'
                    if not before.running:
                        return 'sent'
                    while time.monotonic() < deadline:
                        view = await capture()
                        if view is not None:
                            if view.identity != before.identity:
                                return 'unknown'
                            if (view.editor == before.editor and view.draft is not None
                                    and not view.waiting and not view.selected
                                    and not view.running and not view.hermes_busy):
                                return 'accepted'
                        await asyncio.sleep(submission.POLL)
                    return 'unknown'

                key = 'C-m'
                process = None
                if mode == 'queue':
                    self._queue_receipts.pop(pane_id, None)
                    if diagnostics is not None and before.native_queue_ready:
                        process = await asyncio.to_thread(submission.steer_process, before)
                if steer:
                    if before.running and not same_turn(before):
                        return outcome('refused', 'steer-state-changed')
                    if '\n' in text and before.bracketed is not True:
                        return outcome('refused', 'paste-unavailable')
                    process = await foreground(before)
                    key = submission.steer_key(before, process, '')
                    if key is None:
                        if diagnostics is not None:
                            diagnostics['detail'] = submission.steer_unavailable(before, process, '')
                        return outcome('refused', 'steer-unavailable')
                    if before.hermes:
                        text = '/steer ' + text
                    if voice and before.editor == 'dsh' and before.key_state:
                        # The fifth row can hide the start of the paste. Allow
                        # for the right edge and a wide glyph at each break.
                        column, width = map(int, before.key_state.split(':')[7:9])
                        if '\n' in text or submission._row_width(text) >= 4 * (width - column - 6):
                            return outcome('refused', 'editor-not-ready')
                    if not submission.steer_draft_fits(before, text):
                        if diagnostics is not None:
                            diagnostics['detail'] = 'draft-hidden'
                        return outcome('refused', 'steer-unavailable')
                multiline = '\n' in text or '\r' in text
                if not before.allows_paste(text, operator=True):
                    return outcome('paste-unavailable' if multiline else 'refused', 'paste-unavailable')
                # A cockpit paste names itself in the pane lock until an Enter
                # for it is tried, so a send that stopped before Enter can finish.
                record = (submission.operator_paste_digest(before, text)
                          if mode is None and mobile_admission is None else b'')
                if not before.empty and not resume_only:
                    return outcome('refused', 'editor-not-empty' if before.draft else 'editor-not-ready')
                if resume_only:
                    wrote = paste_acknowledged = True
                else:
                    with tempfile.TemporaryDirectory(prefix='orrery-compose-') as tmp:
                        path = Path(tmp) / 'prompt'
                        path.write_bytes(text.encode('utf-8', errors='replace'))
                        result = await command(['load-buffer', '-b', name, str(path)])
                        if not result.ok or result.overflow:
                            return outcome('refused', 'load-buffer-failed')
                        loaded = True
                    async with authorized():
                        if steer:
                            current, generation = await capture_steer_effect()
                        else:
                            current = await capture_draft(admission_held=mobile_admission is not None)
                        if current is None or current.identity != before.identity:
                            return outcome('refused', 'pane-changed')
                        if current.mcp_preparing:
                            return outcome('refused', 'antigravity-mcp-preparing')
                        if (steer or native) and multiline and current.bracketed is not True:
                            return outcome('refused', 'paste-unavailable')
                        if not current.allows_paste(text, operator=True):
                            return outcome('paste-unavailable' if multiline else 'refused', 'paste-unavailable')
                        if steer and (not same_turn(current) or current.editor != before.editor or current.foreground_command != before.foreground_command
                                      or submission.steer_key(current, process, '') != key):
                            return outcome('refused', 'steer-state-changed')
                        if not current.empty or (claim is not None and not claim()):
                            return outcome('refused', 'editor-changed' if not current.empty else 'input_busy')
                        wrote = True
                        if mobile_admission is not None and diagnostics is not None:
                            diagnostics['paste_attempted'] = True
                        if steer:
                            if await start_steer_effect(paste, current, generation, '') is None:
                                wrote = False
                                return outcome('refused', 'steer-state-changed')
                        else:
                            guard_paste = normal_prompt and (waited_for_lock or first_job is not None)
                            layout = draft_revision[1] if draft_revision is not None else None

                            def before_paste():
                                nonlocal wrote
                                if guard_paste:
                                    job = submission.foreground_job(current, first_editor)
                                    self._read_ready()
                                    revision = self._approval_generation(pane_id)
                                    if first_job is None or job != first_job or self._buffer or revision[1] != layout:
                                        wrote = False
                                        raise EditorNotReady('editor-changed')
                                    if revision != draft_revision:
                                        wrote = False
                                        raise OutputBeforePaste('editor-changed')
                                if record:
                                    with contextlib.suppress(OSError):
                                        os.ftruncate(lock, 0)
                                        os.pwrite(lock, record, 0)

                            if guard_paste:
                                stop = min(deadline, time.monotonic() + submission.REDRAW_GRACE)
                                while True:
                                    try:
                                        await begin_command(paste, before_first=before_paste)
                                        break
                                    except OutputBeforePaste:
                                        if strict_mobile:
                                            raise EditorNotReady('editor-changed') from None
                                        # No byte was written. An ordinary status redraw can
                                        # advance pane output while the same editor stays empty.
                                        if time.monotonic() >= stop:
                                            raise
                                        async with (contextlib.nullcontext() if mobile_admission is not None else authorized()):
                                            updated = await capture_draft(admission_held=True)
                                        if not updated.empty or updated.editor != current.editor:
                                            raise EditorNotReady('editor-changed')
                                        current = updated
                                        wrote = True
                            else:
                                before_paste()
                                await begin_command(paste)
                            if renew_deadline is not None:
                                deadline = renew_deadline()
                            elif ordinary_deadline and before.editor == 'agy':
                                # The steps before the paste must not use up
                                # the time a slow Antigravity needs to draw it.
                                deadline = time.monotonic() + submission.TIMEOUT
                    # The target admission covers the write. Wait for its ACK
                    # after releasing admission, with the pane still serialized.
                    result = await complete_command()
                    if not result.ok or result.overflow:
                        return outcome('unknown', 'paste-unconfirmed')
                    if steer and before.editor == 'agy' and result.lines == [AGY_STEER_REFUSED]:
                        wrote = False
                        return outcome('refused', 'steer-state-changed')
                    paste_acknowledged = True
                    if normal_prompt and self._session_created and before.key_state:
                        sid = before.key_state.split(':')[3]
                        target_id = (f'{before.server}|{sid}|{self.config.session}|'
                                     f'{self._session_created}|{pane_id}|{before.process}')
                        registration = getattr(mobile_admission, 'registration', None)
                        receipt = submission._core.DraftReceipt.start(before, target_id, text,
                                                                       registration=registration)
                    loaded = False

                # Wait for the editor to render the same draft on consecutive
                # observations. Some editors still treat a near-paste Enter as a newline.
                draft_settle = time.monotonic() + submission.REDRAW_GRACE
                previous = None
                unsent = None
                navigated = None
                menu_wait = submission.SlashMenuWait(text, operator=True)
                while time.monotonic() < deadline:
                    view = await capture()
                    if navigated is not None:
                        if view is None or view.identity != before.identity:
                            return outcome('unknown', 'pane-changed')
                        if not submission.picker_generation_available(navigated, view):
                            return outcome('unknown', 'completion-generation-unavailable')
                        if not submission.picker_effect_matches(navigated, view):
                            return outcome('completion-mismatch', 'completion-mismatch')
                    choice = None
                    if steer:
                        if (view is None or view.identity != before.identity or view.editor != before.editor
                                or not view.steer_editor or not same_turn(view) or view.selected):
                            return await refuse_steer('steer-state-changed')
                        if not (view.empty or submission.steer_draft_matches(view, text)):
                            # The new rows may already be visible while the
                            # editor is moving the caret to the last row.
                            if (not view.steer_draft_visible and '\n' in view.draft
                                    and not (view.waiting or view.scrolled or view.dsh_clipped
                                             or view.paste_chars is not None or view.bash_mode
                                             or view.mcp_preparing or view.bracketed is False)
                                    and time.monotonic() < draft_settle):
                                previous = None
                                await asyncio.sleep(submission.POLL)
                                continue
                            return await refuse_steer('steer-state-changed')
                        if submission.steer_key(view, process, text) == key:
                            if previous == text:
                                async with authorized():
                                    current, generation = await capture_steer_effect()
                                    if (not same_turn(current) or current.identity != before.identity
                                            or current.editor != before.editor
                                            or current.foreground_command != before.foreground_command
                                            or submission.steer_key(current, process, text) != key):
                                        current = None
                                    else:
                                        current = await start_steer_effect(['send-keys', '-t', pane_id, key], current,
                                                                           generation, text, confirm=True)
                                if current is None:
                                    return await refuse_steer('steer-state-changed')
                                result = await complete_command()
                                if not result.ok or result.overflow:
                                    return outcome('unknown', 'enter-unconfirmed')
                                if ((current.editor == 'agy' and result.lines == [AGY_STEER_REFUSED])
                                        or (current.steer_revision is not None and result.lines == [submission.KEY_REFUSED])):
                                    steer_key_started = False
                                    return await refuse_steer('steer-state-changed')
                                entered_from = current
                                break
                            previous = text
                        else:
                            previous = None
                        await asyncio.sleep(submission.POLL)
                        continue
                    problem = submission.completion_problem(view, text, operator=True)
                    is_ready = menu_wait.ready(view, picker_verified=navigated is not None)
                    observed_key = submission.picker_key(view, text, operator=True, navigating=navigated is not None)
                    if view is not None:
                        if view.identity != before.identity:
                            return outcome('unknown', 'pane-changed')
                        if is_ready or problem == 'completion-mismatch' or observed_key:
                            choice = (view.editor, view.draft, view.selected_command)
                        if unsent is not None and before.editor == 'agy' and choice not in (None, unsent):
                            # Someone else changed the draft or the selection.
                            return outcome('unknown', 'screen-changed-before-key')
                        if choice is not None and choice == previous:
                            if is_ready and renew_deadline is not None:
                                deadline = renew_deadline(draft_matched=True)
                            entered_from = None
                            selection_key = None
                            retry_selection = None
                            prior_view = view
                            async with authorized():
                                observation = (self.master_fd, self._incarnation, self._approval_generation(pane_id))
                                view, metadata, captured_revision, lines = await capture_with_metadata(
                                    preserve_spaces=agy_spinner_retry(prior_view),
                                )
                                if navigated is not None:
                                    if view is None or view.identity != before.identity:
                                        return outcome('unknown', 'pane-changed')
                                    if not submission.picker_generation_available(navigated, view):
                                        return outcome('unknown', 'completion-generation-unavailable')
                                    if not submission.picker_effect_matches(navigated, view):
                                        return outcome('completion-mismatch', 'completion-mismatch')
                                confirmed = menu_wait.ready(view, picker_verified=navigated is not None)
                                if (view is not None and view.identity == before.identity
                                        and (view.editor, view.draft, view.selected_command) == choice):
                                    if (view.selected and not view.has_output_generation
                                            and (before.has_output_generation or prior_view.has_output_generation)):
                                        return outcome('unknown', 'completion-generation-unavailable')
                                    if ((agy_spinner_retry(view) or redraw_may_retry(view) and view.has_output_generation)
                                            and captured_revision
                                            and captured_revision[1] == observation[2][1]):
                                        observation = (*observation[:2], captured_revision)
                                    if confirmed and time.monotonic() < deadline:
                                        problem = None
                                        if ordinary_deadline and before.editor == 'agy' and unsent is None:
                                            # Nor may a slow paste use up the time to see
                                            # Enter work. A refused Enter adds no time.
                                            deadline = time.monotonic() + submission.TIMEOUT
                                        try:
                                            entered_from, retry_screen = await begin_submit_key(
                                                view, metadata, observation, lines)
                                        except ScreenChangedBeforeKey:
                                            if not redraw_may_retry(view):
                                                raise
                                            unsent = choice
                                    elif observed_key or submission.mismatched_command(view, text, operator=True):
                                        selection_key = submission.picker_key(
                                            view, text, operator=True, navigating=navigated is not None)
                                        if (selection_key is None or selection_key != observed_key or view.editor != before.editor
                                                or selection_key != 'C-m' and not submission.slash_navigation_matches(prior_view, view)):
                                            return outcome('completion-mismatch', 'completion-mismatch')
                                        retry_selection = (
                                            lines if (lines is not None and selection_key in ('Up', 'Down')
                                                      and agy_spinner_retry(view)
                                                      and not (view.slash_view or view.scrolled or view.draft_continues
                                                               or view.redrawing or view.mcp_preparing))
                                            else None)
                                        try:
                                            await begin_observed_key(view, selection_key, observation)
                                        except ScreenChangedBeforeKey:
                                            if strict_mobile or retry_selection is None:
                                                raise
                                            view = await retry_key(view, selection_key, retry_selection, observation)
                                            retry_selection = None
                            if selection_key is not None:
                                result = await complete_command()
                                if (result.ok and not result.overflow and result.lines == [submission.KEY_REFUSED]
                                        and retry_selection is not None):
                                    # Re-enter admission so a mobile recipient is verified again.
                                    async with authorized():
                                        view = await retry_key(view, selection_key, retry_selection, observation)
                                    result = await complete_command()
                                if not result.ok or result.overflow:
                                    return outcome('unknown', 'completion-navigation-unconfirmed')
                                if result.lines == [submission.KEY_REFUSED]:
                                    if selection_key == 'C-m':
                                        enter_attempted = False
                                    last_view = None
                                    return outcome('unknown', 'screen-changed-before-key')
                                await asyncio.sleep(submission.POLL)
                                async with authorized():
                                    navigated = await capture()
                                if navigated is None or navigated.identity != before.identity:
                                    return outcome('unknown', 'pane-changed')
                                if not submission.picker_generation_available(view, navigated):
                                    return outcome('unknown', 'completion-generation-unavailable')
                                if not submission.picker_effect_matches(view, navigated, selection_key):
                                    return outcome('completion-mismatch', 'completion-mismatch')
                                previous = None
                                continue
                            if entered_from is not None:
                                entered_from, result = await finish_submit_key(
                                    entered_from, retry_screen, observation)
                                if not result.ok or result.overflow:
                                    return outcome('unknown', 'enter-unconfirmed')
                                if result.lines == [submission.KEY_REFUSED]:
                                    enter_attempted = False
                                    if redraw_may_retry(entered_from):
                                        unsent = choice
                                        await asyncio.sleep(submission.POLL)
                                        continue
                                    if mobile_admission is not None:
                                        async with authorized():
                                            await capture()
                                    return outcome('unknown', 'screen-changed-before-key')
                                break
                    previous = choice
                    await asyncio.sleep(submission.POLL)
                else:
                    if steer:
                        return await refuse_steer('steer-draft-unconfirmed')
                    if problem == 'completion-unverified':
                        return outcome(problem, problem)
                    return outcome('unknown', 'draft-unconfirmed')

                if (before.hermes and entered_from.editor is None
                        and entered_from.foreground_command == before.foreground_command):
                    # Hermes can redraw the verified echo without its status
                    # or rules. Confirm the clear in the admitted Hermes editor.
                    entered_from = replace(entered_from, editor=before.editor)
                confirmation = submission.SubmissionConfirmation(entered_from, text)
                while time.monotonic() < deadline:
                    view = await capture()
                    if receipt:
                        receipt.last = view
                    if view is None:
                        confirmation = submission.SubmissionConfirmation(entered_from, text)
                    else:
                        if view.identity != before.identity:
                            return outcome('unknown', 'pane-changed')
                        if confirmation.accepted(view):
                            accepted = True
                            if mode == 'queue' and process:
                                self._remember_tail(pane_id, before, view, process, text, diagnostics)
                            return 'accepted'
                    await asyncio.sleep(submission.POLL)
                return outcome('unknown', 'enter-unconfirmed')
            except EditorNotReady as error:
                reason = str(error)
                multiline = text is not None and ('\n' in text or '\r' in text)
                return outcome('paste-unavailable' if multiline and reason == 'paste-unavailable' else 'refused', reason)
            except KeyNotSent as exc:
                # The last observation may predate the change that withheld
                # Enter. A stale frame can't prove the draft is still there.
                last_view = None
                return outcome('unknown', str(exc))
            except (OSError, RuntimeError, asyncio.TimeoutError, asyncio.CancelledError) as error:
                if pending is not None and self.master_fd is not None:
                    self._abort_mobile_stream()
                if problem == 'completion-unverified':
                    return outcome(problem, problem)
                effect_started = steer_key_started if steer else wrote
                target_changed = isinstance(error, TargetRefused) and str(error) == 'input_target_changed'
                reason = ('input_target_changed' if target_changed else
                          'terminal-timed-out' if isinstance(error, (asyncio.TimeoutError, asyncio.CancelledError))
                          and time.monotonic() >= deadline else 'terminal-unavailable')
                if (steer and paste_acknowledged and not effect_started and not target_changed
                        and not isinstance(error, asyncio.CancelledError)):
                    return await refuse_steer(reason)
                return outcome('unknown' if effect_started or steer and paste_acknowledged else 'refused', reason)
            finally:
                try:
                    if loaded and self.master_fd is not None and not self._closed:
                        self._pending_blocks.append(None)
                        await asyncio.wait_for(self._write_master(
                            (make_tmux_command(['delete-buffer', '-b', name]) + '\n').encode('ascii')), .5)
                except (OSError, RuntimeError, asyncio.TimeoutError, asyncio.CancelledError):
                    self._abort_mobile_stream()
                finally:
                    if lock is not None:
                        if receipt:
                            receipt.finish(enter_attempted, accepted)
                        if record and enter_attempted:
                            # Enter may have taken the draft: never resume it.
                            with contextlib.suppress(OSError):
                                os.ftruncate(lock, 0)
                        os.close(lock)

    async def read_mobile_history_size(self, pane_id: str, *, deadline: float) -> int | None:
        """Read this pane's history size with a separate, non-streaming tmux."""
        remaining = deadline - time.monotonic()
        if not re.fullmatch(r'%[0-9]+', pane_id) or remaining <= 0 or remaining > 3.01:
            return None
        # Leave most of the shared tail deadline for capture. Admission and the
        # subprocess share this one budget; a slow admission must not consume it.
        budget = min(1.0, max(.02, remaining * .25))
        query_deadline = time.monotonic() + budget
        args = ['display-message', '-p', '-t', pane_id, '#{history_size}']
        try:
            async with asyncio.timeout(budget):
                await asyncio.to_thread(admit_command, self.config.tmux_bin, args, session=self.config.session)
                def run():
                    return subprocess.run(tmux_argv(self.config.tmux_bin, *args),
                                          **tmux_env(self.config.tmux_bin),
                                          capture_output=True, text=True,
                                          timeout=max(.01, query_deadline - time.monotonic()))
                result = await asyncio.to_thread(run)
        except Exception:
            return None
        if result.returncode != 0:
            return None
        value = result.stdout.strip()
        return int(value) if re.fullmatch(r'[0-9]+', value) else None

    async def capture_mobile_preview(self, pane_id: str, height: int, *, deadline: float,
                                     max_lines: int = 40) -> CommandResult:
        """One finite raw capture of the pane tail."""
        from mobile_input import InputRefused, _deadline, MAX_PREVIEW_CAPTURE_BYTES, MAX_PREVIEW_LINES
        if (not re.fullmatch(r'%[0-9]+', pane_id) or type(height) is not int
                or not 1 <= height <= 10000 or type(max_lines) is not int
                or not 1 <= max_lines <= MAX_PREVIEW_LINES or deadline <= time.monotonic()
                or deadline > time.monotonic() + 3.01):
            raise InputRefused('preview_unavailable')
        future = asyncio.get_running_loop().create_future()
        args = ['capture-pane', '-p', '-J', '-t', pane_id,
                '-S', str(height - max_lines), '-E', str(height - 1)]
        started = False
        try:
            async with _deadline(deadline):
                async with self._write_lock:
                    if self.master_fd is None or self._closed:
                        raise InputRefused('preview_unavailable')
                    await asyncio.to_thread(admit_command, self.config.tmux_bin,
                                            args, session=self.config.session)
                    if deadline <= time.monotonic() or self.master_fd is None or self._closed:
                        raise InputRefused('preview_unavailable')
                    self._bounded_blocks[future] = MAX_PREVIEW_CAPTURE_BYTES
                    self._pending_blocks.append(future)
                    started = True
                    await self._write_master((make_tmux_command(args) + '\n').encode('ascii'))
                result = await future
        except (Exception, asyncio.CancelledError):
            if started:
                self._abort_mobile_stream()
            raise InputRefused('preview_unavailable') from None
        if not result.ok or result.overflow:
            # Its matching ACK was consumed, so this complete stream is still
            # synchronized. An overflow never becomes a partial successful view.
            raise InputRefused('preview_unavailable')
        return result

    async def capture_mobile_snapshot(self, pane_id: str, *, deadline: float) -> CommandResult:
        """One finite capture of the pane history plus visible screen.

        A history larger than the capture bound is retried from a newer start
        and marked clipped instead of failing the reader.
        """
        from mobile_input import InputRefused, _deadline, MAX_SNAPSHOT_CAPTURE_BYTES
        if (not re.fullmatch(r'%[0-9]+', pane_id) or deadline <= time.monotonic()
                or deadline > time.monotonic() + 3.01):
            raise InputRefused('preview_unavailable')
        clipped = False
        for start in ('-', '-2048', '-512', '-128', '-32', '-8', '-1', '0'):
            if deadline <= time.monotonic():
                break
            future = asyncio.get_running_loop().create_future()
            args = ['capture-pane', '-p', '-J', '-t', pane_id, '-S', start]
            started = False
            try:
                async with _deadline(deadline):
                    async with self._write_lock:
                        if self.master_fd is None or self._closed:
                            raise InputRefused('preview_unavailable')
                        await asyncio.to_thread(admit_command, self.config.tmux_bin,
                                                args, session=self.config.session)
                        if deadline <= time.monotonic() or self.master_fd is None or self._closed:
                            raise InputRefused('preview_unavailable')
                        self._bounded_blocks[future] = MAX_SNAPSHOT_CAPTURE_BYTES
                        self._pending_blocks.append(future)
                        started = True
                        await self._write_master((make_tmux_command(args) + '\n').encode('ascii'))
                    result = await future
            except (Exception, asyncio.CancelledError):
                if started:
                    self._abort_mobile_stream()
                raise InputRefused('preview_unavailable') from None
            if not result.ok:
                raise InputRefused('preview_unavailable')
            if not result.overflow:
                return result if not clipped else CommandResult(
                    result.ok, result.lines, result.overflow, result.revision, True)
            clipped = True
        raise InputRefused('preview_unavailable')

    async def send_confirmed_input(self, pane_id: str, text: str, *, admission,
                                   valid, claim, deadline=None, submit_deadline=None, mode=None,
                                   diagnostics=None) -> str:
        """Submit a reviewed phone intent through the shared pane composer."""
        from mobile_input import COMMIT_TIMEOUT, InputRefused, _held_admission, validate_text
        from pane_submission import TIMEOUT

        now = time.monotonic()
        deadline = now + TIMEOUT if deadline is None else deadline
        incarnation = self._incarnation

        def current():
            return self._incarnation == incarnation and valid()

        @contextlib.asynccontextmanager
        async def authorize(deadline):
            try:
                async with _held_admission(admission, deadline) as observed:
                    if (not isinstance(observed, dict) or observed.get('session') != self.config.session
                            or observed.get('pane_id') != pane_id or observed.get('incarnation') != incarnation):
                        raise InputRefused('input_target_changed')
                    yield
            except InputRefused as exc:
                raise TargetRefused('input_target_changed') from exc
        authorize.strict_reverify = getattr(admission, 'before_admission', None) is not None
        authorize.registration = getattr(admission, 'registration', None)

        def renew_deadline(*, draft_matched=False):
            # Allow a slow redraw after paste and save time for re-admission,
            # Enter and the clear-screen grace after the draft matches.
            renewed = submit_deadline if draft_matched else max(deadline, submit_deadline - .5)
            timeout.reschedule(renewed)
            return renewed

        if diagnostics is None:
            diagnostics = {}
        try:
            validate_text(text, allow_newline=True)
            if (not now < deadline <= now + TIMEOUT + .01 or not current()
                    or (submit_deadline is not None and (
                        mode is not None or not deadline <= submit_deadline <= now + COMMIT_TIMEOUT))):
                diagnostics['reason'] = 'input_target_changed'
                return 'refused'
            async with asyncio.timeout_at(deadline) as timeout:
                outcome = await self._composer_effect(pane_id, text, deadline=deadline,
                    mobile_admission=authorize, valid=current, claim=claim, mode=mode, diagnostics=diagnostics,
                    renew_deadline=renew_deadline if submit_deadline is not None else None)
        except InputRefused as error:
            diagnostics['reason'] = str(error)
            return 'unknown' if diagnostics.get('paste_attempted') else 'refused'
        except (TimeoutError, asyncio.CancelledError):
            diagnostics['reason'] = 'terminal-timed-out'
            return 'unknown' if diagnostics.get('paste_attempted') else 'refused'
        return 'refused' if outcome == 'paste-unavailable' else outcome

    async def send_confirmed_interrupt(self, pane_id: str, *, admission,
                                       valid, claim, deadline=None) -> str:
        """Interrupt a phone-selected turn through the shared pane composer.

        The same held admission and revision proof that guard a reviewed phone
        input guard this one Escape, and the composer decides whether the
        editor is actually running before it writes a key.
        """
        from mobile_input import InputRefused, _deadline, _held_admission

        now = time.monotonic()
        deadline = now + 5 if deadline is None else deadline
        incarnation = self._incarnation
        claimed = False

        def current():
            return self._incarnation == incarnation and valid()

        @contextlib.asynccontextmanager
        async def authorize(deadline):
            nonlocal claimed
            try:
                async with _held_admission(admission, deadline) as observed:
                    if (not isinstance(observed, dict) or observed.get('session') != self.config.session
                            or observed.get('pane_id') != pane_id or observed.get('incarnation') != incarnation):
                        raise InputRefused('input_target_changed')
                    # An interrupt has no paste to claim against, so the one
                    # operator press takes its rate slot at the first proof.
                    if not claimed:
                        if not claim():
                            raise InputRefused('input_busy')
                        claimed = True
                    yield
            except InputRefused as exc:
                raise TargetRefused('input_target_changed') from exc

        try:
            if not now < deadline <= now + 5.01 or not current():
                return 'refused'
            async with _deadline(deadline):
                outcome = await self._composer_effect(pane_id, None, deadline=deadline,
                    mobile_admission=authorize, valid=current, claim=claim)
        except (InputRefused, asyncio.CancelledError):
            return 'refused'
        return 'accepted' if outcome == 'sent' else outcome

    def _abort_mobile_stream(self) -> None:
        """Retire a control stream whose command completion is unknown."""
        self._control_interrupted = True
        lifetime, self._lifetime_fd = self._lifetime_fd, None
        if lifetime is not None:
            with contextlib.suppress(OSError): os.close(lifetime)
        fd, self.master_fd = self.master_fd, None
        if fd is not None:
            if self._loop is not None:
                with contextlib.suppress(Exception): self._loop.remove_reader(fd)
            with contextlib.suppress(OSError): os.close(fd)
        for pending in self._pending_blocks:
            if pending is not None and not pending.done():
                pending.set_exception(RuntimeError("tmux control bridge is not running"))
                # A writer can abandon its ACK before it starts awaiting it.
                # Active waiters still receive this exception.
                pending.exception()
        self._pending_blocks.clear()
        self._bounded_blocks.clear()
        self._approval_observations.clear()
        self._command_observers.clear()
        self._current_block = None
        self._buffer = b''
        self._discard_block_line = False
        self._block_limit = None
        self._schedule_closed()

    async def broadcast(self, payload: dict[str, Any]) -> None:
        stale_clients = []
        for websocket in list(self.clients):
            try:
                await self.send_json(websocket, payload)
            except Exception:
                stale_clients.append(websocket)
        for websocket in stale_clients:
            self.clients.discard(websocket)
            self.client_locks.pop(websocket, None)

    def _schedule_broadcast(self, payload: dict[str, Any]) -> None:
        if self.clients:
            asyncio.create_task(self.broadcast(payload))

    async def send_json(self, websocket: Any, payload: dict[str, Any]) -> None:
        output_chunks = payload.get("_output_chunks")
        if "_output_chunks" in payload:
            payload = {key: value for key, value in payload.items() if key != "_output_chunks"}
        lock = self.client_locks.setdefault(websocket, asyncio.Lock())
        async with lock:
            if self._closed and payload.get("type") in {"output", "refresh-pane", "add", "update", "close"}:
                return
            snapshot = self._snapshot_output.get(websocket)
            if (
                snapshot is not None
                and not snapshot.existing_view
                and not snapshot.publishing
                and payload.get("type") in {"add", "update", "close", "refresh-pane"}
            ):
                # Before the reset, these events either describe panes the
                # capture already covers or a topology the capture check
                # rejects. Delivering them would put them ahead of the reset.
                return
            if output_chunks is not None:
                delivered = self._snapshot_delivered.get(websocket, -1)
                if snapshot is not None and (snapshot.publishing or not snapshot.existing_view):
                    return
                output = "".join(data for sequence, data in output_chunks if sequence > delivered)
                if not output:
                    return
                payload = dict(payload, data=output)
            await websocket.send(json.dumps(payload, ensure_ascii=False))


def pane_key(pane: PaneInfo) -> tuple[int, int, str]:
    try:
        window_index = int(pane.window_index)
    except ValueError:
        window_index = 0
    try:
        pane_index = int(pane.pane_index)
    except ValueError:
        pane_index = 0
    return (window_index, pane_index, pane.pane_id)


async def handle_websocket(websocket: Any, bridge: TmuxControlBridge) -> None:
    bridge.clients.add(websocket)
    bridge.client_locks.setdefault(websocket, asyncio.Lock())
    await bridge.send_snapshot(websocket)

    try:
        async for raw_message in websocket:
            if not isinstance(raw_message, str):
                continue
            try:
                payload = json.loads(raw_message)
            except json.JSONDecodeError:
                continue
            if isinstance(payload, dict):
                await bridge.handle_client_message(payload)
    finally:
        bridge.clients.discard(websocket)
        bridge.client_locks.pop(websocket, None)


async def run_server(config: ControlConfig) -> None:
    bridge = TmuxControlBridge(config)

    async def handler(websocket: Any, _path: str | None = None) -> None:
        await handle_websocket(websocket, bridge)

    try:
        await bridge.start()
        # Browsers always send Origin on a WebSocket handshake; only this
        # bridge's own loopback page may connect. Local tools send none.
        origins = [None, *(f"http://{name}:{config.port}" for name in ("127.0.0.1", "localhost", "[::1]"))]
        async with websockets.serve(handler, config.host, config.port, origins=origins):
            print(
                f"ORRERY control bridge listening on ws://{config.host}:{config.port}/ws "
                f"for tmux session {config.session!r}",
                flush=True,
            )
            await asyncio.Future()
    finally:
        await bridge.stop()


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default=os.environ.get("HOST", DEFAULT_HOST))
    parser.add_argument("--port", default=int(os.environ.get("PORT", DEFAULT_PORT)), type=int)
    parser.add_argument(
        "--session",
        default=os.environ.get("SESSION") or os.environ.get("ORRERY_TMUX_SESSION"),
        help="tmux session to attach; defaults to a self-created two-pane test session",
    )
    parser.add_argument("--tmux-bin", default=os.environ.get("TMUX_BIN", "tmux"))
    return parser.parse_args(argv)


def main(argv: list[str]) -> int:
    args = parse_args(argv)
    if args.host != DEFAULT_HOST:
        raise SystemExit("This control-mode bridge is restricted to 127.0.0.1.")

    # Reject unsupported saved modes before even probing the tmux session.
    startup_environment()
    session = args.session or DEFAULT_TEST_SESSION
    target = LegacyTargetBoundary(args.tmux_bin)
    ensure_tmux_session(target, session, create=args.session is None)
    config = ControlConfig(
        host=args.host,
        port=args.port,
        session=session,
        tmux_bin=target,
    )
    try:
        asyncio.run(run_server(config))
    except KeyboardInterrupt:
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
