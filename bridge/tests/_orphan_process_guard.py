"""Reap subprocesses left behind by tests after fixture teardown."""

import atexit
from contextlib import suppress
import ctypes
from dataclasses import dataclass
from datetime import datetime
from email.utils import parsedate_to_datetime
import os
from pathlib import Path
import shlex
import signal
import struct
import subprocess
import sys
import time
from uuid import uuid4

import pytest


_TOKEN = "ORRERY_TEST_SESSION_TOKEN"
_TOKEN_PREFIX = os.fsencode(_TOKEN + "=")
_PROC = Path("/proc")
_GRACE_SECONDS = 0.25


@dataclass(frozen=True)
class _Process:
    pid: int
    parent: int
    started: int | datetime


def _parse_proc_stat(raw):
    # The command is parenthesized and can itself contain whitespace and ')'.
    pid, separator, fields = raw.rpartition(b")")
    fields = fields.split()
    if not separator or len(fields) < 20 or fields[0] in (b"Z", b"X"):
        return None
    try:
        return _Process(int(pid.split(b" ", 1)[0]), int(fields[1]), int(fields[19]))
    except ValueError:
        return None


def _linux_process(directory):
    with suppress(OSError):
        if directory.stat().st_uid == os.geteuid():
            return _parse_proc_stat((directory / "stat").read_bytes())
    return None


def _parse_darwin_ps(output, uid):
    for line in output.splitlines():
        fields = line.split(maxsplit=4)
        if len(fields) != 5:
            continue
        pid, parent, owner, state, started = fields
        if pid.isdecimal() and parent.isdecimal() and owner == str(uid) and not state.startswith("Z"):
            with suppress(ValueError):
                yield _Process(int(pid), int(parent), parsedate_to_datetime(started))


def _run_inspector(command):
    try:
        result = subprocess.run(command, capture_output=True, env={"LC_ALL": "C", "TZ": "UTC"}, timeout=1)
    except (OSError, subprocess.TimeoutExpired):
        return b""
    return result.stdout if result.returncode == 0 else b""


def _darwin_processes(*selection):
    output = _run_inspector(["/bin/ps", *selection, "-o", "pid=", "-o", "ppid=", "-o", "uid=",
                             "-o", "stat=", "-o", "lstart="])
    return _parse_darwin_ps(os.fsdecode(output), os.geteuid())


def _parse_darwin_procargs(data):
    # KERN_PROCARGS2 returns argc, the executable, NUL padding, argv and envp.
    if len(data) < 4:
        return (), ()
    argc, = struct.unpack_from("@i", data)
    _, separator, strings = data[4:].partition(b"\0")
    fields = strings.lstrip(b"\0").split(b"\0")
    if not separator or not 0 < argc < len(fields) or fields[-1]:
        return (), ()
    return fields[:argc], fields[argc:-1]


def _darwin_procargs(pid):
    # Read the NUL-delimited environment so an argument can't impersonate a marker.
    sysctl = ctypes.CDLL("/usr/lib/libSystem.B.dylib").sysctl
    query = (ctypes.c_int * 3)(1, 49, pid)  # CTL_KERN, KERN_PROCARGS2, pid
    size = ctypes.c_size_t()
    if sysctl(query, 3, None, ctypes.byref(size), None, 0) or not size.value:
        return (), ()
    buffer = ctypes.create_string_buffer(size.value)
    if sysctl(query, 3, buffer, ctypes.byref(size), None, 0):
        return (), ()
    return _parse_darwin_procargs(buffer.raw[:size.value])


def _is_pytest(argv):
    entrypoints = (b"pytest", b"py.test", b"pytest.exe", b"py.test.exe")
    if any(os.path.basename(arg) in entrypoints for arg in argv[:2]):
        return True
    if any(arg == b"-m" and module in (b"pytest", b"pytest.__main__")
           for arg, module in zip(argv, argv[1:])):
        return True
    # Local xdist workers use execnet's bootstrap, including before their own
    # pytest session sets a fresh token. Protect their subtree at that stage too.
    return b"import sys;exec(eval(sys.stdin.readline()))" in argv


def _ancestors(pid, snapshot):
    seen = {pid}
    while pid in snapshot:
        pid = snapshot[pid].parent
        if pid <= 1 or pid in seen:
            return
        yield pid
        seen.add(pid)


def _resolved_path(path, cwd=None):
    if not path.is_absolute():
        if cwd is None:
            return None
        path = cwd / path
    with suppress(OSError, RuntimeError, ValueError):
        return path.resolve()
    return None


def _pytest_basetemps(argv):
    for index, arg in enumerate(argv):
        if arg == b"--":
            return
        if arg.startswith(b"--basetemp="):
            yield arg.partition(b"=")[2]
        elif arg == b"--basetemp" and index + 1 < len(argv):
            yield argv[index + 1]


def _unix_listener_paths(directory):
    # tmux -L gives the server a label in argv. The kernel has the full socket
    # path and inode, even when the server daemonizes outside the test root.
    with suppress(OSError):
        sockets = set()
        for descriptor in (directory / "fd").iterdir():
            with suppress(OSError):
                target = os.readlink(os.fsencode(descriptor))
                if target.startswith(b"socket:[") and target.endswith(b"]"):
                    sockets.add(target[8:-1])
        if not sockets:
            return
        for line in (directory / "net" / "unix").read_bytes().splitlines():
            fields = line.split(maxsplit=7)
            if len(fields) != 8:
                continue
            flags, kind, inode, path = fields[3], fields[4], fields[6], fields[7]
            if inode in sockets and (flags, kind) == (b"00010000", b"0001"):
                yield Path(os.fsdecode(path))


class _ProcessGuard:
    def __init__(self, basetemp, token):
        self.basetemp = basetemp
        self.owner = os.getpid()
        self.marker = _TOKEN_PREFIX + os.fsencode(token)
        self.linux = sys.platform.startswith("linux")
        self.preexisting = {(process.pid, process.started) for process in self._snapshot().values()}
        self.reported_unavailable = False
        self.reported_shared_token = False

    def _snapshot(self):
        if self.linux:
            with suppress(OSError):
                return {entry.pid: entry for directory in _PROC.iterdir()
                        if directory.name.isdecimal() and (entry := _linux_process(directory))}
            return {}
        return {entry.pid: entry for entry in _darwin_processes("-ax")}

    def _launch(self, pid, *, pytest_only=False):
        with suppress(OSError):
            if not self.linux:
                return _darwin_procargs(pid)
            directory = _PROC / str(pid)
            command = (directory / "cmdline").read_bytes().rstrip(b"\0")
            argv = command.split(b"\0") if command else ()
            if pytest_only and not _is_pytest(argv):
                return (), ()
            with suppress(OSError):
                return argv, (directory / "environ").read_bytes().split(b"\0")
            return argv, ()
        return (), ()

    def _cwd(self, pid):
        if self.linux:
            with suppress(OSError):
                return _resolved_path((_PROC / str(pid) / "cwd").readlink())
        else:
            output = _run_inspector(["/usr/sbin/lsof", "-nP", "-a", "-p", str(pid), "-d", "cwd", "-Fn0"])
            for field in output.split(b"\0"):
                if field.startswith(b"n/"):
                    return _resolved_path(Path(os.fsdecode(field[1:])))
        return None

    def _active_nested_scopes(self, root, snapshot):
        related = {0, 1, self.owner, *_ancestors(self.owner, snapshot)}
        excluded = set()
        sharing_token = set()
        for pid in snapshot.keys() - related:
            argv, env = self._launch(pid, pytest_only=True)
            if not _is_pytest(argv):
                continue
            if self.marker in env:
                sharing_token.add(pid)
            cwd = self._cwd(pid)
            locations = set(_pytest_basetemps(argv))
            for entry in env:
                name, _, value = entry.partition(b"=")
                if name == b"TMPDIR":
                    locations.add(value)
                elif name == b"PYTEST_ADDOPTS":
                    with suppress(ValueError):
                        options = shlex.split(os.fsdecode(value))
                        locations.update(_pytest_basetemps([os.fsencode(option) for option in options]))
            paths = {_resolved_path(Path(os.fsdecode(location)), cwd) for location in locations if location}
            paths.add(cwd)
            excluded.update(path for path in paths if path is not None and path != root and path.is_relative_to(root))
        return excluded, sharing_token

    def _process_paths(self, pid, argv, check_relative):
        cwd = self._cwd(pid) if check_relative else None
        for arg in argv:
            # Also handle Chromium's --user-data-dir=/path and tmux's -S /path.
            value = arg.partition(b"=")[2] if arg.startswith(b"-") else arg
            path = Path(os.fsdecode(value))
            resolved = _resolved_path(path, cwd if b"/" in value else None)
            if resolved is not None:
                # Relative arguments can protect a nested tree without
                # broadening which processes provide positive scope evidence.
                yield resolved, path.is_absolute()
        if not check_relative:
            cwd = self._cwd(pid)
        if cwd is not None:
            yield cwd, True
        if self.linux:
            for path in _unix_listener_paths(_PROC / str(pid)):
                resolved = _resolved_path(path, cwd=cwd)
                if resolved is not None:
                    # A relative socket was bound against the cwd at bind
                    # time. The current cwd can justify exclusion only.
                    yield resolved, path.is_absolute()

    def _has_scoped_path(self, pid, argv, root, excluded):
        scoped = False
        for path, absolute in self._process_paths(pid, argv, bool(excluded)):
            if any(path.is_relative_to(nested) for nested in excluded):
                return False
            if absolute and path.is_relative_to(root):
                if not excluded:
                    return True
                scoped = True
        return scoped

    def _owned_processes(self):
        root = self.basetemp()
        if root is None:
            return
        snapshot = self._snapshot()
        owner = snapshot.get(self.owner)
        if owner is None:
            return
        excluded, sharing_token = self._active_nested_scopes(root, snapshot)

        blocked = set()
        launches = {}
        for pid, process in snapshot.items():
            # The same interpreter can host more than one pytest.main() run.
            if pid <= 1 or pid == self.owner or process.started < owner.started:
                continue
            if (pid, process.started) in self.preexisting:
                continue
            argv, env = self._launch(pid)
            markers = {entry for entry in env if entry.startswith(_TOKEN_PREFIX)}
            if not argv or _is_pytest(argv) or markers - {self.marker}:
                blocked.add(pid)
            else:
                launches[pid] = argv, bool(markers)

        for pid, (argv, marked) in launches.items():
            ancestor = snapshot[pid].parent
            seen = {pid}
            while ancestor in launches and ancestor not in seen:
                seen.add(ancestor)
                ancestor = snapshot[ancestor].parent
            if ancestor in blocked or ancestor in seen:
                continue
            # Nested pytest can pass the token on to a daemon outside this
            # session. Always require evidence within this session's root.
            if (marked or ancestor == self.owner) and self._has_scoped_path(pid, argv, root, excluded):
                if sharing_token and self._defer_detached(ancestor == self.owner):
                    continue
                yield snapshot[pid], marked, len(seen)

    def _defer_detached(self, descends_from_owner):
        if descends_from_owner:
            return False
        # A current path cannot recover the original scope of a daemon that
        # inherited our token and changed cwd after leaving a nested pytest.
        if not self.reported_shared_token:
            print("pytest orphan process guard: deferred a detached subprocess while another pytest shares the session token",
                  file=sys.stderr)
            self.reported_shared_token = True
        return True

    def _report_pidfd_unavailable(self):
        if not self.reported_unavailable:
            print("pytest orphan process guard: found a scoped subprocess but safe pidfd signaling is unavailable",
                  file=sys.stderr)
            self.reported_unavailable = True

    def _signal(self, process, marked, signum):
        # The descriptor pins the target across ownership checks and sending.
        # Platforms without pidfds can report what they find during inspection.
        if not (self.linux and hasattr(os, "pidfd_open") and hasattr(signal, "pidfd_send_signal")):
            self._report_pidfd_unavailable()
            return False
        try:
            pidfd = os.pidfd_open(process.pid)
        except ProcessLookupError:
            return False
        except OSError:
            self._report_pidfd_unavailable()
            return False
        try:
            argv, env = self._launch(process.pid)
            markers = {entry for entry in env if entry.startswith(_TOKEN_PREFIX)}
            if not argv or _is_pytest(argv) or markers != ({self.marker} if marked else set()):
                return False
            root = self.basetemp()
            if root is None:
                return False
            snapshot = self._snapshot()
            if self.owner not in snapshot or snapshot.get(process.pid) != process:
                return False
            excluded, sharing_token = self._active_nested_scopes(root, snapshot)
            if not self._has_scoped_path(process.pid, argv, root, excluded):
                return False
            if sharing_token:
                ancestors = set(_ancestors(process.pid, snapshot))
                if sharing_token & ancestors or self._defer_detached(self.owner in ancestors):
                    return False
            if _linux_process(_PROC / str(process.pid)) != process:
                return False
            signal.pidfd_send_signal(pidfd, signum)
            return True
        except ProcessLookupError:
            return False
        except OSError:
            self._report_pidfd_unavailable()
            return False
        finally:
            os.close(pidfd)

    def cleanup(self):
        if os.getpid() != self.owner:
            return
        # A signal handler may briefly start another child during the first pass.
        for _ in range(2):
            # Signal children first so a parent's exit can't break their lineage.
            candidates = sorted(self._owned_processes(), key=lambda candidate: candidate[2], reverse=True)
            if not candidates:
                return
            terminated = {(process.pid, process.started) for process, marked, _ in candidates
                          if self._signal(process, marked, signal.SIGTERM)}
            if terminated:
                time.sleep(_GRACE_SECONDS)
                candidates = sorted(self._owned_processes(), key=lambda candidate: candidate[2], reverse=True)
                for process, marked, _ in candidates:
                    if (process.pid, process.started) in terminated:
                        self._signal(process, marked, signal.SIGKILL)


_SESSION = pytest.StashKey()


@pytest.hookimpl(tryfirst=True)
def pytest_sessionstart(session):
    if not (sys.platform.startswith("linux") or sys.platform == "darwin"):
        return
    config = session.config
    previous = os.environ.get(_TOKEN)
    guard = None
    if not hasattr(config, "workerinput") and config.getoption("dist", "no") != "no":
        # The xdist controller neither owns the workers nor supplies their token.
        os.environ.pop(_TOKEN, None)
    else:
        token = uuid4().hex
        factory = config._tmp_path_factory
        # Read the path once pytest allocates it. Calling getbasetemp here
        # would clear --basetemp even for suites that don't use temp fixtures.
        guard = _ProcessGuard(lambda: factory._basetemp, token)
        atexit.register(guard.cleanup)
        os.environ[_TOKEN] = token
    config.stash[_SESSION] = previous, guard


@pytest.hookimpl(trylast=True)
def pytest_unconfigure(config):
    if _SESSION in config.stash:
        previous, guard = config.stash[_SESSION]
        try:
            if guard is not None:
                guard.cleanup()
                atexit.unregister(guard.cleanup)
        finally:
            if previous is None:
                os.environ.pop(_TOKEN, None)
            else:
                os.environ[_TOKEN] = previous
