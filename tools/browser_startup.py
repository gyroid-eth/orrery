"""Bounded CDP startup and diagnostics for the isolated browser tests."""
from __future__ import annotations

import contextlib
import http.client
import io
import json
import math
import os
from pathlib import Path
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time

DEFAULT_TIMEOUT = 20
TIMEOUT_ENV = "ORRERY_TEST_CDP_TIMEOUT"
PROTECTED_PORTS = frozenset({8765, 8770, 8781, 8791})
MAX_BODY_BYTES = 65536
MAX_RESPONSE_BYTES = MAX_BODY_BYTES + 16384
MAX_LOG_SCAN_BYTES = 65536
LOG_TAIL_BYTES = 4096
CLI_SECRET_FLAG = (
    r"""--(?:(?:proxy[-_])?auth(?:orization)?|(?:set[-_])?cookie|"""
    r"""(?:(?:access|refresh|id)[_-]?)?token|password|passwd|api[_-]?key|(?:client[_-]?)?secret)""")
SECRET_FIELD = re.compile(
    # Consume already-masked options as a whole before matching field names.
    # A suffix like "token" in "--access-token" is part of the option, too.
    rf"""(?i)(?P<masked_cli>{CLI_SECRET_FLAG}(?:\\?["'])?=[ \t]*\[redacted\])"""
    r"""|(?P<field>\b(?:(?:proxy[-_])?authorization|(?:set[-_])?cookie|"""
    r"""(?:(?:access|refresh|id)[_-]?)?token|password|api[_-]?key|client[_-]?secret)"""
    r"""(?:\\?["'])?\s*[:=][ \t]*)"""
    # Keep the key and discard its inline or next-line JSON value, then
    # consume indented continuations (such as folded HTTP headers).
    r"""(?:[^\n]+|\n(?:[ \t]*\n)*[ \t]*\\?["'][^\n]*)?(?:\n[ \t]+[^\n]*)*""")
# Plain single quotes preserve backslashes. ANSI-C single quotes and double
# quotes can escape their delimiters.
SINGLE_QUOTED_TAIL = r"[^']*(?:'|\Z)"
ANSI_C_QUOTED_TAIL = r"(?:\\[\s\S]|[^'\\])*(?:'|\\?\Z)"
DOUBLE_QUOTED_TAIL = r'(?:\\[\s\S]|[^"\\])*(?:"|\\?\Z)'
CLI_QUOTED_ASSIGNMENT = (
    r"""(?:(?P<escaped>\\)(?P<assignment_quote>["'])|(?P<ansi_c>\$')|(?P<single>')|")"""
    rf"""[ \t]*(?P<assignment>{CLI_SECRET_FLAG}=)"""
    # The argument begins with a quote, so the value inherits that delimiter.
    r"""(?(escaped)"""
    r"""(?:\\\\\\(?P=assignment_quote)|\\(?!(?P=assignment_quote))[\s\S]|[^\\])*"""
    r"""(?:\\(?P=assignment_quote)|\\?\Z)"""
    rf"""|(?(single){SINGLE_QUOTED_TAIL}|(?(ansi_c){ANSI_C_QUOTED_TAIL}|{DOUBLE_QUOTED_TAIL})))""")
CLI_SECRET_ARGS = re.compile(
    rf"""(?i)(?<![\w-])(?:{CLI_QUOTED_ASSIGNMENT}"""
    rf"""|(?P<flag>(?:\\?["'])?{CLI_SECRET_FLAG}(?:\\?["'])?(?:[ \t]+|=[ \t]*)))"""
    # Read through the first newline outside quotes. Bash traces an apostrophe
    # between single-quoted segments as an escaped quote followed by a new quote.
    r"""(?:\\'(?=')|\\(?P<quote>["'])(?:\\\\\\(?P=quote)|\\(?!(?P=quote))[\s\S]|[^\\])*"""
    rf"""(?:\\(?P=quote)|\\?\Z)|"{DOUBLE_QUOTED_TAIL}"""
    rf"""|\$'{ANSI_C_QUOTED_TAIL}|'{SINGLE_QUOTED_TAIL}|\\(?:[^'"]|\Z)|[^\\'"\n])*""")
ABSOLUTE_PATH = re.compile(r"""(?<![\w/])(?:[a-zA-Z]:[/\\]|[/\\]{2}|/)(?=[^\s"'<>])""")
URL = re.compile(r"""(?i)\b(?:https?|wss?)://[^\s"'<>]+""")


def find_chrome() -> str | None:
    configured = os.environ.get("ORRERY_CHROME") or os.environ.get("ORRERY_TEST_BROWSER_BIN")
    if configured:
        return configured
    home = Path.home()
    if sys.platform == "darwin":
        testing = Path("Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing")
        cache = home / "Library/Caches/ms-playwright"
        candidates = [
            Path("/Applications") / testing,
            home / "Applications" / testing,
            *sorted(cache.glob(f"chromium-*/chrome-mac*/{testing}"), reverse=True),
            *sorted(cache.glob("chromium-*/chrome-mac*/Chromium.app/Contents/MacOS/Chromium"), reverse=True),
            Path("/Applications/Chromium.app/Contents/MacOS/Chromium"),
        ]
        names = ("chromium", "chromium-browser")
    else:
        cache = home / ".cache/ms-playwright"
        candidates = [
            *sorted(cache.glob("chromium-*/chrome-linux*/chrome"), reverse=True),
            *sorted(cache.glob("chromium_headless_shell-*/chrome-headless-shell-linux*/chrome-headless-shell"), reverse=True),
        ]
        names = ("chromium", "chromium-browser", "chrome", "google-chrome", "google-chrome-stable", "/snap/bin/chromium")
    for path in candidates:
        if path.is_file() and os.access(path, os.X_OK):
            return str(path)
    return next(filter(None, map(shutil.which, names)), None)


def chrome_command(chrome, profile, port, *, window_size="1400,900", platform=None,
                   extra_flags=("--no-sandbox", "--disable-gpu")):
    command = [
        chrome, "--headless=new", "--use-mock-keychain", "--password-store=basic",
        f"--remote-debugging-port={port}",
        f"--window-size={window_size}", f"--user-data-dir={profile}",
        "--no-first-run", "--no-default-browser-check", "--disable-sync",
        "--disable-background-networking", "--disable-component-update",
        "--disable-default-apps", "--disable-extensions",
    ]
    if (platform or sys.platform).startswith("linux"):
        command.append("--disable-dev-shm-usage")
    return [*command, *extra_flags, "about:blank"]


def startup_timeout():
    try:
        seconds = float(os.environ.get(TIMEOUT_ENV, DEFAULT_TIMEOUT))
    except ValueError:
        seconds = 0
    if not math.isfinite(seconds) or seconds <= 0:
        raise ValueError(f"{TIMEOUT_ENV} must be a positive number of seconds")
    return seconds


def _set_deadline(sock, deadline):
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError("CDP probe deadline expired")
    sock.settimeout(remaining)


class _ResponseReader(io.RawIOBase):
    """Give the HTTP parser one deadline and a capped socket stream."""

    def __init__(self, sock, deadline):
        self.sock = sock
        self.deadline = deadline
        self.remaining_bytes = MAX_RESPONSE_BYTES

    def makefile(self, _mode):
        return io.BufferedReader(self)

    def readable(self):
        return True

    def readinto(self, buffer):
        if not self.remaining_bytes:
            raise ValueError("CDP response exceeded the wire size limit")
        _set_deadline(self.sock, self.deadline)
        count = self.sock.recv_into(memoryview(buffer)[:self.remaining_bytes])
        self.remaining_bytes -= count
        return count


def _probe(port, endpoint, deadline):
    # A socket read timeout alone resets as bytes arrive, so set the
    # remaining time before each receive, including reads by the HTTP parser.
    with socket.socket() as sock:
        _set_deadline(sock, deadline)
        sock.connect(("127.0.0.1", port))
        _set_deadline(sock, deadline)
        sock.sendall(f"GET {endpoint} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nConnection: close\r\n\r\n".encode())
        with http.client.HTTPResponse(_ResponseReader(sock, deadline)) as reply:
            reply.begin()
            if reply.status == 200:
                body = reply.read(MAX_BODY_BYTES + 1)
                if len(body) <= MAX_BODY_BYTES:
                    return json.loads(body)
    return None


def _version(port, deadline):
    result = _probe(port, "/json/version", deadline)
    return isinstance(result, dict) and bool(result.get("Browser"))


def _page(port, deadline):
    tabs = _probe(port, "/json", deadline)
    if isinstance(tabs, list):
        return next((tab for tab in tabs if isinstance(tab, dict) and tab.get("type") == "page"
                     and tab.get("webSocketDebuggerUrl")), False)
    return False


class _StartupStall(Exception):
    """The launcher is still alive but CDP has never answered."""


def _wait(probe, port, running, timeout, *, retry=False):
    start = time.monotonic()
    deadline = start + timeout
    # Short overrides leave too little time for cleanup and a second launch.
    limit = start + min(12, timeout * .6) if retry and timeout >= 4 else deadline
    while running():
        now = time.monotonic()
        if now >= deadline:
            break
        if now >= limit:
            raise _StartupStall
        with contextlib.suppress(OSError, ValueError, http.client.HTTPException):
            result = probe(port, min(limit, now + 1))
            if result is not None:  # Even an empty tab list is a CDP response.
                limit = deadline
            if result and time.monotonic() <= deadline and running():
                return result
        time.sleep(max(0, min(.1, limit - time.monotonic())))
    return None


def log_tail(path, *, private_paths=()):
    try:
        with Path(path).open("rb") as stream:
            contents = stream.read(MAX_LOG_SCAN_BYTES + 1)
    except OSError:
        return "(empty)"
    if len(contents) > MAX_LOG_SCAN_BYTES:
        return "(log exceeds the redaction scan limit)"
    text = contents.decode("utf-8", errors="replace")
    text = re.sub(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]", "", text)
    # Redact before clipping the tail so it cannot start inside a value.
    text = CLI_SECRET_ARGS.sub(
        lambda match: (match["assignment"] or match["flag"]) + "[redacted]", text,
    )
    text = SECRET_FIELD.sub(
        lambda match: match["masked_cli"] or match["field"] + "[redacted]", text,
    )
    safe_log = text.encode("utf-8")
    if len(safe_log) > LOG_TAIL_BYTES:
        safe_log = safe_log[-LOG_TAIL_BYTES - 1:].partition(b"\n")[2]
    text = safe_log.decode("utf-8")
    paths = sorted({str(Path.home()), str(Path.cwd()), *map(str, private_paths)}, key=len, reverse=True)
    host = socket.gethostname()
    lines = []
    for line in text.rstrip("\n").split("\n")[-20:]:
        for item in paths:
            if len(item) > 1:
                line = line.replace(item, "[path]")
        if host:
            line = line.replace(host, "[host]")
        line = URL.sub("[URL]", line)
        absolute_path = ABSOLUTE_PATH.search(line)
        if absolute_path:
            # Paths can contain spaces and need not be quoted by Chrome.
            line = line[:absolute_path.start()] + "[path]"
        lines.append(line)
    return "\n".join(lines) or "(empty)"


def _assigned_page(profile, deadline):
    # Chrome writes this only after binding its own ephemeral debugging port.
    # The test owns a new profile, so no pre-existing listener can satisfy it.
    with (Path(profile) / "DevToolsActivePort").open(encoding="ascii") as stream:
        rows = stream.read(256).splitlines()
    if len(rows) != 2 or not rows[0].isdigit() or not rows[1].startswith("/devtools/browser/"):
        return None
    port = int(rows[0])
    if not 0 < port <= 65535 or port in PROTECTED_PORTS:
        return None
    return _page(port, deadline)


def wait_for_page(process, port, log_path, *, timeout=None, retry=False):
    timeout = startup_timeout() if timeout is None else timeout
    started = time.monotonic()
    probe = _page if port else lambda _port, deadline: _assigned_page(Path(log_path).parent, deadline)
    page = _wait(probe, port, lambda: process.poll() is None, timeout, retry=retry)
    if page is not None:
        return page
    code = process.poll()
    status = f"exit code {code}" if code is not None else "still running at deadline"
    tail = log_tail(log_path, private_paths=(Path(log_path).parent, process.args[0]))
    raise RuntimeError(f"Chromium gave no page over CDP after {time.monotonic() - started:.1f}s "
                       f"({status})\nchrome.log tail:\n{tail}")


def _in_session(pid, sid):
    if pid <= 1:
        return False
    try:
        return os.getsid(pid) == sid
    except (PermissionError, ProcessLookupError):
        return False


def _session_processes(sid, *, timeout=1):
    try:
        result = subprocess.run(["ps", "-A", "-o", "pid=", "-o", "stat="],
                                capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if result.returncode:
        return None
    members = []
    for line in result.stdout.splitlines():
        fields = line.split()
        if len(fields) == 2 and fields[0].isdigit() and not fields[1].startswith("Z"):
            pid = int(fields[0])
            if _in_session(pid, sid):
                members.append(pid)
    return members


class _CleanupUnverified(RuntimeError):
    def __init__(self):
        super().__init__("could not verify browser session cleanup")


class _BrowserProcess:
    def __init__(self, command, profile, **streams):
        self.args = command
        self._lock = Path(profile) / "SingletonLock"
        self.process = subprocess.Popen(command, start_new_session=True, **streams)
        self.pid = self.process.pid
        self.launch_sid = self.pid
        self._known_pids = {self.pid}
        self._known_groups = {self.pid}

    def poll(self):
        # Popen.poll would reap the leader too early. Keep its PID reserved
        # until session signaling is complete, even if it has already exited.
        if self.process.returncode is not None or not _pid_running(self.pid):
            return self.stop()
        return None

    def _group_in_session(self, pid):
        try:
            group = os.getpgid(pid)
            if _in_session(pid, self.launch_sid):
                return group
        except (PermissionError, ProcessLookupError, OverflowError):
            pass
        return None

    def _remember_members(self, members):
        for pid in members:
            group = self._group_in_session(pid)
            if group is not None:
                self._known_pids.add(pid)
                self._known_groups.add(group)

    def _remember_lock_owner(self):
        with contextlib.suppress(OSError, ValueError):
            _, separator, owner = os.readlink(self._lock).rpartition("-")
            if separator and owner.isdecimal() and int(owner) > 1:
                self._remember_members((int(owner),))

    def _scan_session(self, *, timeout=1):
        self._remember_lock_owner()
        members = _session_processes(self.launch_sid, timeout=timeout)
        if members is not None:
            self._remember_members(members)
        return members

    def _signal_session(self, signum):
        groups_signaled = set()
        # A cached group number can be reused. Signal only groups with a
        # witness that still belongs to the pinned launch session.
        for pid in self._known_pids | self._known_groups:
            group = self._group_in_session(pid)
            if group is None or group in groups_signaled:
                continue
            self._known_groups.add(group)
            try:
                os.killpg(group, signum)
            except (PermissionError, ProcessLookupError):
                with contextlib.suppress(PermissionError, ProcessLookupError):
                    if _in_session(pid, self.launch_sid):
                        os.kill(pid, signum)
            else:
                groups_signaled.add(group)

    def _wait_for_session(self, seconds, *, signum=None):
        deadline = time.monotonic() + seconds
        if signum is not None:
            self._remember_lock_owner()
            self._signal_session(signum)
        while (remaining := deadline - time.monotonic()) > 0:
            members = self._scan_session(timeout=min(1, remaining))
            if members == []:
                return True
            if signum is not None:
                self._signal_session(signum)
            time.sleep(max(0, min(.05, deadline - time.monotonic())))
        return False

    def stop(self):
        if self.process.returncode is not None:
            return self.process.returncode
        verified = False
        try:
            self._scan_session()
            self._signal_session(signal.SIGTERM)
            verified = self._wait_for_session(.8)
            if not verified:
                # Allow a full ps timeout and still have time for another scan.
                verified = self._wait_for_session(2.25, signum=signal.SIGKILL)
        finally:
            try:
                code = self.process.wait(timeout=1)
            except subprocess.TimeoutExpired:
                raise _CleanupUnverified() from None
        if not verified:
            raise _CleanupUnverified()
        return code


@contextlib.contextmanager
def _launch_page(command, profile, port):
    log_path = Path(profile) / "chrome.log"
    if port == 0 and os.path.lexists(Path(profile) / "DevToolsActivePort"):
        raise RuntimeError("Chromium automatic port requires a fresh profile")
    with log_path.open("wb") as log:
        try:
            process = _BrowserProcess(command, profile, stdout=log, stderr=subprocess.STDOUT)
        except OSError as exc:
            raise RuntimeError(f"Could not launch Chromium (errno {exc.errno})") from None
        try:
            yield process, log_path
        finally:
            process.stop()


@contextlib.contextmanager
def chrome_page(command, profile, port, *, max_timeout=math.inf):
    timeout = min(startup_timeout(), max_timeout)
    profile_arg = f"--user-data-dir={profile}"
    port_arg = f"--remote-debugging-port={port}"
    with _launch_page(command, profile, port) as (process, log):
        if profile_arg not in command or port_arg not in command:
            # A custom launcher cannot safely be redirected to a fresh profile.
            yield wait_for_page(process, port, log, timeout=timeout)
            return
        deadline = time.monotonic() + timeout
        try:
            page = wait_for_page(process, port, log, timeout=timeout, retry=True)
        except _StartupStall:
            pass
        else:
            yield page
            return
    # Only retry after stop() verified the original session is gone.
    with tempfile.TemporaryDirectory(prefix="orrery-retry-") as fresh:
        replacements = {profile_arg: f"--user-data-dir={fresh}", port_arg: "--remote-debugging-port=0"}
        retry = [replacements.get(arg, arg) for arg in command]
        with _launch_page(retry, fresh, 0) as (process, log):
            yield wait_for_page(process, 0, log, timeout=deadline - time.monotonic())


def _record_supervisor_start(path, deadline, cancelled):
    # The supervisor verifies its own generation before it starts a browser.
    # Its PID cannot be recycled while it is doing this.
    deadline = min(deadline, time.monotonic() + 1)
    while not cancelled() and (remaining := deadline - time.monotonic()) > 0:
        try:
            result = subprocess.run(["ps", "-p", str(os.getpid()), "-o", "lstart="],
                                    capture_output=True, text=True, timeout=min(.25, remaining),
                                    env={**os.environ, "TZ": "UTC0", "LC_ALL": "C"})
            started = result.stdout.strip()
            if result.returncode == 0 and started and time.monotonic() < deadline:
                Path(path).write_text(f"UTC0 {started}\n")
                return True
        except (OSError, subprocess.TimeoutExpired):
            pass
        time.sleep(max(0, min(.05, deadline - time.monotonic())))
    return False


def _supervise(session_file, start_file, profile, owner_file, deadline, command):
    # The shell has a stable supervisor PID to signal even after a wrapper
    # exits. Only this supervisor signals the session that it created.
    stopping = False
    stop_file = Path(f"{session_file}.stop")

    def request_stop(_signum, _frame):
        nonlocal stopping
        stopping = True

    def cancelled():
        return stopping or stop_file.exists()

    signal.signal(signal.SIGTERM, request_stop)
    started = _record_supervisor_start(start_file, deadline, cancelled)
    if cancelled():
        return 0
    if not started:
        print("could not record browser supervisor start time with ps", file=sys.stderr)
        return 1
    signal.signal(signal.SIGCHLD, request_stop)
    try:
        browser = _BrowserProcess(command, profile)
    except OSError as exc:
        print(f"Could not launch Chromium (errno {exc.errno})", file=sys.stderr)
        return 127 if isinstance(exc, FileNotFoundError) else 126
    try:
        try:
            Path(session_file).write_text(f"{browser.launch_sid}\n")
            while not cancelled():
                time.sleep(.05)
        finally:
            # Keep the shell's adopted owner even if its lock has disappeared.
            # The same SID check applies to this recorded PID.
            with contextlib.suppress(OSError, ValueError):
                browser._remember_members((int(Path(owner_file).read_text()),))
            code = browser.stop()
    except _CleanupUnverified:
        Path(f"{session_file}.cleanup-failed").touch()
        return 125
    # A child's exit status alone does not prove the supervisor finished
    # cleaning up its launch session (both can exit with a signal code).
    Path(f"{session_file}.cleanup-ok").touch()
    return code if code >= 0 else 128 - code


def _read_session(path):
    try:
        sid = int(Path(path).read_text())
        return sid if sid > 1 else None
    except (OSError, ValueError):
        return None


def _session_owns(pid, path):
    sid = _read_session(path)
    return sid is not None and _in_session(pid, sid)


def _pid_running(pid):
    result = subprocess.run(["ps", "-p", str(pid), "-o", "stat="],
                            capture_output=True, text=True)
    state = result.stdout.strip()
    return bool(state) and not state.startswith("Z")


def main(command, *args):
    if command == "find-chrome":
        chrome = find_chrome()
        if chrome and (executable := shutil.which(chrome)):
            print(executable)
            return 0
        return 1
    if command == "free-port":
        for _ in range(100):
            with socket.socket() as sock:
                sock.bind(("127.0.0.1", 0))
                port = sock.getsockname()[1]
            if port not in PROTECTED_PORTS and str(port) not in args:
                print(port)
                return 0
        return 1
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
    if command == "deadline":
        print(time.monotonic() + float(args[0]))
        return 0
    if command == "launch":
        # Linux runners can kill the whole command group after start returns.
        # Keep the supervisor alive for stop, with its recorded PID unchanged.
        if sys.platform == "linux" and os.getpgrp() != os.getpid():
            os.setsid()
        session_file, start_file, profile, owner_file, deadline, chrome, port = args
        flags = ["--remote-debugging-address=127.0.0.1"]
        if os.getuid() == 0:
            flags.append("--no-sandbox")
        # Keep compositor input within the native window at the desktop fixture size.
        argv = chrome_command(chrome, profile, port, window_size="1600,1000", extra_flags=flags)
        return _supervise(session_file, start_file, profile, owner_file, float(deadline), argv)
    if command == "owns":
        return 0 if _session_owns(int(args[0]), args[1]) else 1
    try:
        port = int(args[0])
    except ValueError:
        return 1
    if not 0 < port <= 65535 or port in PROTECTED_PORTS:
        return 1
    if command == "ready":
        try:
            return 0 if _version(port, time.monotonic() + 1) else 1
        except (OSError, ValueError, http.client.HTTPException):
            return 1
    if command == "wait":
        supervisor, session_file, deadline = args[1:4]

        def running():
            sid = _read_session(session_file)
            return _pid_running(supervisor) and (sid is None or _pid_running(sid))

        def ready(port, deadline):
            return _version(port, deadline) if _read_session(session_file) is not None else None

        try:
            if _wait(ready, port, running, float(deadline) - time.monotonic(), retry=args[4:] == ("retry",)):
                return 0
        except _StartupStall:
            return 4
        return 1 if running() else 3
    raise ValueError("unknown CDP helper command")


if __name__ == "__main__":
    raise SystemExit(main(*sys.argv[1:]))
