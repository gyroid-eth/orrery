"""Process-ownership and teardown regressions for the bridge pytest guard."""

from contextlib import suppress
from datetime import datetime
import errno
import importlib.util
import os
from pathlib import Path
import select
import shlex
import shutil
import signal
import struct
import subprocess
import sys
import tempfile
import time
from uuid import uuid4

import pytest


@pytest.fixture(scope="module")
def guard_module():
    # Load the guard explicitly so these tests also work with --noconftest.
    path = Path(__file__).resolve().with_name("_orphan_process_guard.py")
    spec = importlib.util.spec_from_file_location("orrery_test_process_guard", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def require_pidfd():
    if not sys.platform.startswith("linux") or not hasattr(os, "pidfd_open") or not hasattr(signal, "pidfd_send_signal"):
        pytest.skip("pidfd signaling is unavailable")
    try:
        descriptor = os.pidfd_open(os.getpid())
        try:
            signal.pidfd_send_signal(descriptor, 0)
        finally:
            os.close(descriptor)
    except OSError:
        pytest.skip("the kernel cannot signal via a pidfd")


def _install_plugin(root):
    repository = Path(__file__).resolve().parents[2]
    for relative in ("conftest.py", "bridge/tests/conftest.py", "bridge/tests/_orphan_process_guard.py"):
        destination = root / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(repository / relative, destination)


def _run_pytest(cwd, *args, **extra_env):
    env = {**os.environ, "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1", "PYTEST_ADDOPTS": "", **extra_env}
    return subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", *args],
                          cwd=cwd, env=env, capture_output=True, text=True, timeout=15)


def test_linux_proc_parser_handles_parentheses_and_zombies(guard_module):
    prefix = b"42 (strange ) process) "
    fields = b" 24 " + b"0 " * 17 + b"987654 23 24"
    assert guard_module._parse_proc_stat(prefix + b"S" + fields) == guard_module._Process(42, 24, 987654)
    assert guard_module._parse_proc_stat(prefix + b"Z" + fields) is None
    assert guard_module._parse_proc_stat(b"42 (partial) S 24") is None


def test_darwin_ps_parser_requires_matching_uid_and_live_process(guard_module):
    output = """   42   24   501 S+   Thu Dec  3 07:00:00 2026
       43   24   501 Z    Thu Dec  3 07:00:01 2026
       44   24     0 Ss   Thu Dec  3 07:00:02 2026
       45   24   501 S
    """
    assert list(guard_module._parse_darwin_ps(output, 501)) == [
        guard_module._Process(42, 24, datetime(2026, 12, 3, 7)),
    ]


def test_darwin_procargs_parser_preserves_paths_and_separates_environment(guard_module):
    marker = guard_module._TOKEN_PREFIX + b"a-token"
    data = struct.pack("@i", 3) + b"/bin/probe\0\0\0probe\0/temporary/path with spaces\0"
    data += marker + b"\0OTHER=" + marker + b"\0"
    argv, env = guard_module._parse_darwin_procargs(data)
    assert argv == [b"probe", b"/temporary/path with spaces", marker]
    assert env == [b"OTHER=" + marker]
    assert guard_module._parse_darwin_procargs(data[:-1]) == ((), ())


def test_path_scope_checks_resolved_components(guard_module, monkeypatch, tmp_path):
    root = (tmp_path / "dir").resolve()
    root.mkdir()
    sibling = root.with_name("dir2")
    sibling.mkdir()
    alias = root / "other"
    alias.symlink_to(sibling, target_is_directory=True)
    guard = guard_module._ProcessGuard(lambda: root, "my-token")
    monkeypatch.setattr(guard, "_cwd", lambda pid: None)
    monkeypatch.setattr(guard_module, "_unix_listener_paths", lambda directory: iter(()))
    assert guard._has_scoped_path(42, [os.fsencode(root / "path with spaces" / "socket")], root, set())
    for path in (sibling / "socket", alias / "socket", Path("dir/socket")):
        assert not guard._has_scoped_path(42, [os.fsencode(path)], root, set())


def test_active_nested_roots_use_pytest_paths_and_ignore_own_ancestors(guard_module, monkeypatch, tmp_path):
    root = (tmp_path / "outer").resolve()
    root.mkdir()
    for name in ("cwd", "split", "inline", "tmp", "owner", "ancestor", "env split", "env inline", "fallback"):
        (root / name).mkdir()
    alias = tmp_path / "alias"
    alias.symlink_to(root / "tmp", target_is_directory=True)
    guard = guard_module._ProcessGuard(lambda: root, "my-token")
    owner = guard.owner
    ancestor, nested, separate, malformed = range(owner + 1, owner + 5)
    snapshot = {pid: guard_module._Process(pid, parent, pid)
                for pid, parent in ((owner, ancestor), (ancestor, 1), (nested, owner), (separate, 1), (malformed, 1))}
    pytest_argv = [b"python", b"-m", b"pytest", b"--noconftest"]
    launches = {
        owner: (pytest_argv, [guard.marker]),
        ancestor: (pytest_argv, [guard.marker]),
        nested: (pytest_argv + [b"--basetemp", b"../split"],
                 [guard.marker, b"TMPDIR=" + os.fsencode(alias), b"PYTEST_ADDOPTS=-q --basetemp '../env split'"]),
        separate: (pytest_argv + [b"--basetemp=" + os.fsencode(root / "inline")],
                   [guard_module._TOKEN_PREFIX + b"different-token", b"TMPDIR=" + os.fsencode(root),
                    b'PYTEST_ADDOPTS=--basetemp="env inline"']),
        malformed: (pytest_argv, [b"PYTEST_ADDOPTS=--basetemp='incomplete", b"TMPDIR=" + os.fsencode(root / "fallback")]),
    }
    monkeypatch.setattr(guard, "_launch", lambda pid, **kwargs: launches[pid])
    cwd = {owner: root / "owner", ancestor: root / "ancestor", nested: root / "cwd", separate: root, malformed: root}
    monkeypatch.setattr(guard, "_cwd", cwd.__getitem__)
    excluded, sharing_token = guard._active_nested_scopes(root, snapshot)
    assert excluded == {
        root / name for name in ("cwd", "split", "inline", "tmp", "env split", "env inline", "fallback")
    }
    assert sharing_token == {nested}


@pytest.mark.parametrize("evidence", ["cwd", "argv", "relative-argv", "socket", "relative-socket"])
def test_nested_evidence_overrides_an_outer_path_match(guard_module, monkeypatch, tmp_path, evidence):
    root = tmp_path.resolve()
    inner = root / "inner"
    outside = root / "inner-sibling"
    inner.mkdir()
    outside.mkdir()
    guard = guard_module._ProcessGuard(lambda: root, "my-token")
    guard.linux = True
    monkeypatch.setattr(guard, "_cwd", lambda pid: inner if evidence == "cwd" else root)
    sockets = {"socket": [inner / "listen.sock"], "relative-socket": [Path("inner/listen.sock")]}
    monkeypatch.setattr(guard_module, "_unix_listener_paths", lambda directory: iter(sockets.get(evidence, ())))
    argv = [os.fsencode(outside / "profile")]
    if evidence == "argv":
        argv.append(b"--path=" + os.fsencode(inner / "profile"))
    if evidence == "relative-argv":
        argv.append(b"inner/profile")
    assert guard._has_scoped_path(42, argv, root, {root / "some-other-root"})
    assert not guard._has_scoped_path(42, argv, root, {inner})


def test_relative_listener_alone_does_not_establish_ownership(guard_module, monkeypatch, tmp_path):
    root = tmp_path / "owned"
    guard = guard_module._ProcessGuard(lambda: root, "my-token")
    guard.linux = True
    monkeypatch.setattr(guard, "_cwd", lambda pid: tmp_path)
    monkeypatch.setattr(guard_module, "_unix_listener_paths", lambda directory: iter([Path("owned/probe.sock")]))
    assert not guard._has_scoped_path(42, [], root, set())


def test_scope_rejects_unrelated_tree_and_nested_pytest(guard_module, monkeypatch, tmp_path):
    owner = os.getpid()
    live_user, nested_pytest, nested_child, sibling_worker, sibling_child, execnet_worker, owned = range(owner + 1, owner + 8)
    parents = {owner: 1, live_user: 1, nested_pytest: owner, nested_child: nested_pytest,
               sibling_worker: 1, sibling_child: sibling_worker, execnet_worker: owner, owned: owner}
    snapshot = {pid: guard_module._Process(pid, parent, pid) for pid, parent in parents.items()}
    old_process = owned + 1
    snapshot[old_process] = guard_module._Process(old_process, 1, owner - 1)
    preexisting_child = owned + 2
    snapshot[preexisting_child] = guard_module._Process(preexisting_child, owner, preexisting_child)
    reparented = owned + 3
    snapshot[reparented] = guard_module._Process(reparented, 1, reparented)
    monkeypatch.setattr(guard_module._ProcessGuard, "_snapshot", lambda self: {
        preexisting_child: snapshot[preexisting_child],
    })
    guard = guard_module._ProcessGuard(lambda: tmp_path, "my-token")
    monkeypatch.setattr(guard, "_snapshot", lambda: snapshot)
    scoped_argv = [b"probe", os.fsencode(tmp_path / "socket")]
    launches = {
        live_user: (scoped_argv, []),
        nested_pytest: ([b"python", b"-u", b"-m", b"pytest"], [guard.marker]),
        nested_child: (scoped_argv, [guard.marker]),
        sibling_worker: ([b"python"], [guard_module._TOKEN_PREFIX + b"different-token"]),
        sibling_child: (scoped_argv, [guard_module._TOKEN_PREFIX + b"different-token"]),
        execnet_worker: ([b"python", b"-u", b"-c", b"import sys;exec(eval(sys.stdin.readline()))"], [guard.marker]),
        owned: (scoped_argv, []),
        reparented: ([b"probe", os.fsencode(tmp_path.with_name(tmp_path.name + "2") / "socket")], [guard.marker]),
    }
    monkeypatch.setattr(guard, "_launch", lambda pid, **kwargs: launches.get(pid, ((), ())))
    assert [process.pid for process, _, _ in guard._owned_processes()] == [owned]


@pytest.mark.parametrize("error", [ProcessLookupError, PermissionError])
def test_pidfd_signal_tolerates_a_process_disappearing_or_becoming_inaccessible(guard_module, monkeypatch, tmp_path, error):
    guard = guard_module._ProcessGuard(lambda: tmp_path, "my-token")
    guard.linux = True
    process = guard_module._Process(42, 1, 100)
    descriptor = os.open(os.devnull, os.O_RDONLY)
    monkeypatch.setattr(guard_module.os, "pidfd_open", lambda pid: descriptor, raising=False)
    monkeypatch.setattr(guard_module, "_linux_process", lambda path: process)
    monkeypatch.setattr(guard, "_snapshot", lambda: {
        guard.owner: guard_module._Process(guard.owner, 1, 99), process.pid: process,
    })
    monkeypatch.setattr(guard, "_launch", lambda pid, **kwargs: ([os.fsencode(tmp_path / "probe")], [guard.marker]))
    signals = []

    def failed_signal(fd, signum):
        signals.append((fd, signum))
        raise error()

    monkeypatch.setattr(guard_module.signal, "pidfd_send_signal", failed_signal, raising=False)
    assert not guard._signal(process, True, signal.SIGTERM)
    assert signals == [(descriptor, signal.SIGTERM)]
    with pytest.raises(OSError) as closed:
        os.fstat(descriptor)
    assert closed.value.errno == errno.EBADF


@pytest.mark.parametrize("change", ["pid-reused", "scoped-path-lost", "nested-root-appeared", "shared-token-pytest-appeared"])
def test_pidfd_revalidates_identity_and_scope_before_signaling(guard_module, monkeypatch, tmp_path, change):
    guard = guard_module._ProcessGuard(lambda: tmp_path, "my-token")
    guard.linux = True
    process = guard_module._Process(42, 1, 100)
    current = guard_module._Process(42, 1, 101 if change == "pid-reused" else 100)
    command = [os.fsencode(tmp_path / "inner" / "probe")] if change != "scoped-path-lost" else [b"probe"]
    descriptor = os.open(os.devnull, os.O_RDONLY)
    monkeypatch.setattr(guard_module.os, "pidfd_open", lambda pid: descriptor, raising=False)
    monkeypatch.setattr(guard_module, "_linux_process", lambda path: current)
    monkeypatch.setattr(guard, "_launch", lambda pid, **kwargs: (command, [guard.marker]))
    monkeypatch.setattr(guard, "_snapshot", lambda: {
        guard.owner: guard_module._Process(guard.owner, 1, 99), process.pid: process,
    })
    if change == "nested-root-appeared":
        monkeypatch.setattr(guard, "_active_nested_scopes", lambda root, snapshot: ({root / "inner"}, set()))
    if change == "shared-token-pytest-appeared":
        monkeypatch.setattr(guard, "_active_nested_scopes", lambda root, snapshot: (set(), {43}))
    with monkeypatch.context() as inspector:
        inspector.setattr(guard_module.signal, "pidfd_send_signal",
                          lambda *args: pytest.fail("signaled a target without revalidation"), raising=False)
        assert not guard._signal(process, True, signal.SIGTERM)


@pytest.mark.parametrize("platform", ["darwin", "old-linux", "missing-python-api"])
def test_cleanup_without_pidfd_is_diagnostic_only(guard_module, monkeypatch, tmp_path, capsys, platform):
    guard = guard_module._ProcessGuard(lambda: tmp_path, "my-token")
    guard.linux = platform != "darwin"
    process = guard_module._Process(42, 1, 100)
    monkeypatch.setattr(guard, "_owned_processes", lambda: iter([(process, True, 1)]))

    def unsupported(pid):
        assert platform == "old-linux" and pid == process.pid
        raise OSError(errno.ENOSYS, "pidfds unavailable")

    monkeypatch.setattr(guard_module.os, "pidfd_open", unsupported, raising=False)
    monkeypatch.setattr(guard_module.os, "kill", lambda *args: pytest.fail("sent a numeric-PID signal"))
    monkeypatch.setattr(guard_module.signal, "pidfd_send_signal",
                        lambda *args: pytest.fail("sent a signal without a verified pidfd"), raising=False)
    if platform == "missing-python-api":
        monkeypatch.delattr(guard_module.signal, "pidfd_send_signal")
    guard.cleanup()
    assert capsys.readouterr().err.count("safe pidfd signaling is unavailable") == 1


def test_darwin_inspection_tolerates_missing_ps(guard_module, monkeypatch):
    guard = guard_module._ProcessGuard(lambda: None, "my-token")
    guard.linux = False

    def missing_ps(*args, **kwargs):
        raise FileNotFoundError()

    monkeypatch.setattr(guard_module.subprocess, "run", missing_ps)
    assert not guard._snapshot()


def test_reaps_detached_sleepers_and_spares_prefix_sibling(guard_module, tmp_path, require_pidfd):
    root = (tmp_path / "dir").resolve()
    root.mkdir()
    sibling = root.with_name("dir2")
    sibling.mkdir()
    token = uuid4().hex
    guard = guard_module._ProcessGuard(lambda: root, token)
    env = os.environ.copy()
    env.pop(guard_module._TOKEN, None)
    marked_env = {**env, guard_module._TOKEN: token}
    cases = [(root, sibling, env), (sibling, root, env), (root, root, marked_env),
             (sibling, sibling, marked_env), (sibling, sibling, env)]
    children = []
    try:
        for cwd, arg_root, child_env in cases:
            script = ("import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); "
                      "print('ready', flush=True); time.sleep(15)")
            child = subprocess.Popen(
                [sys.executable, "-c", script, str(arg_root / "socket")],
                cwd=cwd, env=child_env, start_new_session=True, stdout=subprocess.PIPE, text=True,
            )
            children.append(child)
            # A ready line proves SIGTERM will be ignored before the guard runs.
            assert select.select([child.stdout], [], [], 5)[0] and child.stdout.readline() == "ready\n"
        guard.cleanup()
        for child in children[:3]:
            assert child.wait(timeout=5) == -signal.SIGKILL
        assert all(child.poll() is None for child in children[3:])
    finally:
        for child in children:
            if child.poll() is None:
                child.kill()
            child.communicate(timeout=5)


@pytest.mark.parametrize("endpoint", ["-S", "-L"])
def test_reaps_only_the_scoped_tmux_server(guard_module, endpoint, require_pidfd):
    tmux = shutil.which("tmux")
    if not tmux:
        pytest.skip("tmux is unavailable")
    # Keep Unix socket names short on macOS as well as on Linux.
    with tempfile.TemporaryDirectory(prefix="orrery-guard-", dir="/tmp") as directory:
        base = Path(directory).resolve()
        root = base / "dir"
        sibling = base / "dir2"
        root.mkdir()
        sibling.mkdir()
        token = uuid4().hex
        guard = guard_module._ProcessGuard(lambda: root, token)
        clean_env = {key: value for key, value in os.environ.items()
                     if key not in (guard_module._TOKEN, "TMUX", "TMUX_PANE")}

        def server(path, token=None):
            env = {**clean_env, "TMUX_TMPDIR": str(path)}
            if token:
                env[guard_module._TOKEN] = token
            socket = str(path / "probe") if endpoint == "-S" else "probe"
            return [tmux, endpoint, socket], env

        own_server = server(root, token)
        other_server = server(sibling, token)

        def request(server, *args, check=True):
            command, env = server
            return subprocess.run([*command, *args], env=env, check=check, capture_output=True, timeout=5)

        descriptors = []
        try:
            for instance in (own_server, other_server):
                request(instance, "-f", os.devnull, "new-session", "-d", "-s", "probe", "sleep 15")
                pid = int(request(instance, "display-message", "-p", "#{pid}").stdout)
                descriptors.append(os.pidfd_open(pid))
            guard.cleanup()
            assert request(own_server, "has-session", "-t", "=probe", check=False).returncode != 0
            request(other_server, "has-session", "-t", "=probe")
        finally:
            for descriptor in descriptors:
                with suppress(ProcessLookupError):
                    signal.pidfd_send_signal(descriptor, signal.SIGTERM)
                os.close(descriptor)


def test_pytest_session_teardown_reaps_a_leaked_test_process(guard_module, tmp_path, require_pidfd):
    _install_plugin(tmp_path)
    (tmp_path / "test_leak.py").write_text("""
import atexit
import os
from pathlib import Path
import subprocess
import sys

def test_leak(tmp_path):
    assert os.environ['ORRERY_TEST_SESSION_TOKEN'] != 'inherited-from-outer-session'
    child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(15)'],
                             cwd=tmp_path, start_new_session=True)

    @atexit.register
    def report():
        try:
            status = child.wait(timeout=2)
            Path('status').write_text(str(status))
        finally:
            if child.poll() is None:
                child.kill()
                child.wait(timeout=2)
""")
    result = _run_pytest(tmp_path, "test_leak.py", **{guard_module._TOKEN: "inherited-from-outer-session"})
    assert result.returncode == 0, result.stdout + result.stderr
    assert (tmp_path / "status").read_text() == str(-signal.SIGTERM)


@pytest.mark.parametrize("case", ["outside", "inside-and-resume", "addopts-relative-socket", "addopts-chdir", "socket-chdir"])
def test_active_nested_noconftest_orphan_is_spared(guard_module, tmp_path, require_pidfd, capsys, case):
    root = tmp_path / "dir"
    root.mkdir()
    peer = {"outside": tmp_path / "dir2", "inside-and-resume": root / "inner-suite"}.get(case, root)
    peer.mkdir(exist_ok=True)
    token = uuid4().hex
    guard = guard_module._ProcessGuard(lambda: root, token)
    (peer / "sleeper.py").write_text("""
import os
from pathlib import Path
import socket
import time

if 'ORRERY_TEST_SOCKET' in os.environ:
    listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    listener.bind(os.environ['ORRERY_TEST_SOCKET'])
    listener.listen()
if 'ORRERY_TEST_DAEMON_CWD' in os.environ:
    os.chdir(os.environ['ORRERY_TEST_DAEMON_CWD'])
state = Path(__file__).resolve().parent
file = state / 'starting'
file.write_text(str(os.getpid()))
file.replace(state / 'sleeper-pid')
deadline = time.monotonic() + 15
while not (state / 'stop-sleeper').exists() and time.monotonic() < deadline:
    time.sleep(0.02)
""")
    (peer / "relay.py").write_text("""
import os
from pathlib import Path
import subprocess
import sys

state = Path(__file__).resolve().parent
(state / 'relay-pid').write_text(str(os.getpid()))
subprocess.Popen([sys.executable, str(state / 'sleeper.py')], start_new_session=True,
                 stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
""")
    (peer / "test_nested.py").write_text("""
import os
from pathlib import Path
import subprocess
import sys
import time

def test_start_daemon(tmp_path):
    state = Path(__file__).resolve().parent
    assert tmp_path.is_relative_to(state)
    child_cwd = tmp_path.parent if 'ORRERY_TEST_START_IN_BASETEMP' in os.environ else state
    subprocess.run([sys.executable, str(state / 'relay.py')], cwd=child_cwd, check=True, timeout=5)
    deadline = time.monotonic() + 5
    ready = state / 'sleeper-pid'
    while time.monotonic() < deadline and not ready.is_file():
        time.sleep(0.02)
    assert ready.is_file()
    if 'ORRERY_TEST_NESTED_CWD' in os.environ:
        os.chdir(os.environ['ORRERY_TEST_NESTED_CWD'])
    (state / 'pytest-active').touch()
    deadline = time.monotonic() + 12
    while time.monotonic() < deadline and not (state / 'stop-pytest').exists():
        time.sleep(0.02)
    assert (state / 'stop-pytest').exists()
""")
    env = {**os.environ, "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1", "PYTEST_ADDOPTS": "", guard_module._TOKEN: token}
    for name in ("ORRERY_TEST_SOCKET", "ORRERY_TEST_DAEMON_CWD", "ORRERY_TEST_NESTED_CWD", "ORRERY_TEST_START_IN_BASETEMP"):
        env.pop(name, None)
    args = ["--basetemp=nested-temp"]
    base = "nested storage"
    if case == "addopts-relative-socket":
        # Both processes use the outer cwd. Only ADDOPTS and the listener
        # identify their nested scope.
        env["PYTEST_ADDOPTS"] = "--basetemp=" + shlex.quote(str(root / base))
        env["ORRERY_TEST_SOCKET"] = str(Path(base) / "probe.sock")
        args = []
    elif case == "addopts-chdir":
        moved = root / "new-pytest-cwd"
        moved.mkdir()
        env["PYTEST_ADDOPTS"] = "--basetemp=" + shlex.quote(base)
        env["ORRERY_TEST_START_IN_BASETEMP"] = "1"
        env["ORRERY_TEST_NESTED_CWD"] = str(moved)
        args = []
    elif case == "socket-chdir":
        env["ORRERY_TEST_START_IN_BASETEMP"] = "1"
        env["ORRERY_TEST_SOCKET"] = "probe.sock"
        env["ORRERY_TEST_DAEMON_CWD"] = str(root)
    nested = subprocess.Popen([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "--noconftest",
                               *args, "test_nested.py"],
                              cwd=peer, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    descriptor = None
    outer_descriptor = None
    direct = None
    try:
        deadline = time.monotonic() + 7
        ready = peer / "pytest-active"
        while time.monotonic() < deadline and nested.poll() is None and not ready.is_file():
            time.sleep(0.02)
        assert ready.is_file() and nested.poll() is None
        pid = int((peer / "sleeper-pid").read_text())
        descriptor = os.pidfd_open(pid)
        process = guard_module._linux_process(Path("/proc") / str(pid))
        assert process is not None and process.parent not in (nested.pid, int((peer / "relay-pid").read_text()))
        argv, child_env = guard._launch(pid)
        assert guard.marker in child_env
        if case == "addopts-relative-socket":
            assert guard._cwd(nested.pid) == guard._cwd(pid) == root.resolve()
            assert Path(base) / "probe.sock" in guard_module._unix_listener_paths(Path("/proc") / str(pid))
        if case in ("addopts-chdir", "socket-chdir"):
            snapshot = guard._snapshot()
            assert guard.owner not in set(guard_module._ancestors(pid, snapshot))
            excluded, sharing_token = guard._active_nested_scopes(root.resolve(), snapshot)
            assert nested.pid in sharing_token
            # Current paths alone would misidentify the orphan after chdir.
            assert guard._has_scoped_path(pid, argv, root.resolve(), excluded)
            if case == "socket-chdir":
                assert guard._cwd(pid) == root.resolve()
                assert (root / "nested-temp" / "probe.sock").is_socket()
                assert Path("probe.sock") in guard_module._unix_listener_paths(Path("/proc") / str(pid))
        assert pid not in {candidate.pid for candidate, _, _ in guard._owned_processes()}
        assert not guard._signal(process, True, signal.SIGTERM)
        if case == "inside-and-resume":
            relay = ("import subprocess, sys; "
                     "print(subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(15)'], "
                     "start_new_session=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, "
                     "stderr=subprocess.DEVNULL).pid)")
            launched = subprocess.run([sys.executable, "-c", relay], cwd=root, env=env,
                                      capture_output=True, text=True, check=True, timeout=5)
            outer_pid = int(launched.stdout)
            outer_descriptor = os.pidfd_open(outer_pid)
            assert guard.owner not in set(guard_module._ancestors(outer_pid, guard._snapshot()))
            direct = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(15)"], cwd=root, env=env)
        guard.cleanup()
        assert not select.select([descriptor], [], [], 0.2)[0]
        assert nested.poll() is None
        if case in ("addopts-chdir", "socket-chdir"):
            assert capsys.readouterr().err.count("deferred a detached subprocess") == 1
        if case == "inside-and-resume":
            assert direct.wait(timeout=5) == -signal.SIGTERM
            assert not select.select([outer_descriptor], [], [], 0)[0]
            (peer / "stop-sleeper").touch()
            (peer / "stop-pytest").touch()
            output, errors = nested.communicate(timeout=5)
            assert nested.returncode == 0, output + errors
            guard.cleanup()
            assert select.select([outer_descriptor], [], [], 5)[0]
    finally:
        (peer / "stop-sleeper").touch()
        (peer / "stop-pytest").touch()
        try:
            output, errors = nested.communicate(timeout=5)
        except subprocess.TimeoutExpired:
            nested.kill()
            output, errors = nested.communicate(timeout=5)
        if descriptor is not None:
            try:
                assert select.select([descriptor], [], [], 5)[0]
            finally:
                os.close(descriptor)
        if direct is not None and direct.poll() is None:
            direct.kill()
            direct.wait(timeout=5)
        if outer_descriptor is not None:
            try:
                with suppress(ProcessLookupError):
                    signal.pidfd_send_signal(outer_descriptor, signal.SIGKILL)
            finally:
                os.close(outer_descriptor)
    assert nested.returncode == 0, output + errors


@pytest.mark.parametrize(("subdir", "args"), [
    (".", ()),
    (".", ("bridge/tests",)),
    ("bridge", ("tests",)),
])
def test_pytest_entrypoints_register_the_guard_once(tmp_path, subdir, args):
    if not (sys.platform.startswith("linux") or sys.platform == "darwin"):
        pytest.skip("guard startup supports Linux and Darwin")
    _install_plugin(tmp_path)
    tests = tmp_path / "bridge" / "tests"
    (tests / "test_probe.py").write_text("""
import os

def test_session_started():
    assert os.environ['ORRERY_TEST_SESSION_TOKEN'] != 'outer-token'
""")
    result = _run_pytest(tmp_path / subdir, "--trace-config", *args, ORRERY_TEST_SESSION_TOKEN="outer-token")
    assert result.returncode == 0, result.stdout + result.stderr
    registrations = [line for line in result.stdout.splitlines()
                     if line.startswith("PLUGIN registered:") and "_orphan_process_guard.py" in line]
    assert len(registrations) == 1, result.stdout
