"""The test browser is isolated, keychain-safe, and cleaned up by ``stop``."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import shlex
import shutil
import signal
import socket
import subprocess
import sys
import time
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
import socket
import socketserver
import sys
import time

if os.environ.get("FAKE_CHROME_SEPARATE_GROUP"):
    os.setpgid(0, 0)

args = sys.argv[1:]
with open(os.environ["FAKE_CHROME_ARGS"], "w", encoding="utf-8") as handle:
    json.dump(args, handle)
profile = next(arg.split("=", 1)[1] for arg in args
               if arg.startswith("--user-data-dir="))
# Chrome marks the owner of a profile with a dangling SingletonLock symlink.
lock = os.path.join(profile, "SingletonLock")
if os.path.lexists(lock):
    os.unlink(lock)
if not os.environ.get("FAKE_CHROME_NO_LOCK"):
    lock_pid = int(os.environ.get("FAKE_CHROME_LOCK_PID", os.getpid()))
    os.symlink("%s-%d" % (socket.gethostname(), lock_pid), lock)
pid_file = os.environ.get("FAKE_CHROME_PID_FILE")
if pid_file:
    with open(pid_file, "w", encoding="utf-8") as handle:
        handle.write(str(os.getpid()))
port = int(next(arg.split("=", 1)[1] for arg in args
               if arg.startswith("--remote-debugging-port=")))

class FakeHTTPServer(http.server.ThreadingHTTPServer):
    def server_bind(self):
        # HTTPServer's reverse DNS lookup runs between bind() and listen(),
        # and a runner with a stalled resolver never starts listening.
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]

class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if os.environ.get("FAKE_CHROME_STALL_HTTP"):
            time.sleep(60)
        body = json.dumps({"Browser": "FakeChrome/1.0"}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_args):
        pass

time.sleep(float(os.environ.get("FAKE_CHROME_DELAY", 0)))
FakeHTTPServer(("127.0.0.1", port), Handler).serve_forever()
'''

# A browser that is still starting: it never writes SingletonLock and never
# exposes CDP, so only the launcher knows that it owns the process.
_SLOW_BROWSER = '''#!/usr/bin/env python3
import json
import os
import sys
import time

with open(os.environ["FAKE_CHROME_ARGS"], "w", encoding="utf-8") as handle:
    json.dump(sys.argv[1:], handle)
time.sleep(60)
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


def _state_dir(tool):
    """The per-repo state directory the script derives from its own path."""
    root = os.path.realpath(tool["repo"])
    key = subprocess.run(
        ["cksum"], input=root.encode(), check=True,
        capture_output=True).stdout.split()[0].decode()
    return (Path(tool["env"]["TMPDIR"]) / f"orrery-test-browser-{os.getuid()}"
            / key)


def _record_state(tool, pid, profile, *, bin_path=None, started=None):
    state = _state_dir(tool)
    state.mkdir(parents=True, exist_ok=True)
    (state / "pid").write_text(f"{pid}\n", encoding="utf-8")
    (state / "profile").write_text(f"{profile}\n", encoding="utf-8")
    if bin_path is not None:
        (state / "bin").write_text(f"{bin_path}\n", encoding="utf-8")
    if started is not None:
        (state / "started").write_text(f"{started}\n", encoding="utf-8")
    return state


def _free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _lstart(pid):
    """The start time exactly as the script records it with ps -o lstart=."""
    started = subprocess.run(
        ["ps", "-p", str(pid), "-o", "lstart="], check=True,
        capture_output=True, text=True,
        env={**os.environ, "TZ": "UTC0", "LC_ALL": "C"}).stdout.strip()
    return f"UTC0 {started}"


def _make_lock(profile, pid):
    """Give a dummy process the SingletonLock Chrome would write."""
    (profile / "SingletonLock").unlink(missing_ok=True)
    os.symlink(f"{socket.gethostname()}-{pid}", profile / "SingletonLock")


def _build_tool(base):
    base.mkdir(parents=True, exist_ok=True)
    repo = base / "repo"
    (repo / "scripts").mkdir(parents=True)
    script = repo / "scripts" / "test-browser.sh"
    shutil.copy2(TOOL, script)
    (repo / "tools").mkdir()
    shutil.copy2(ROOT / "tools" / "browser_startup.py", repo / "tools")
    script.chmod(0o755)
    fake = base / "fake-chrome"
    fake.write_text(_FAKE_BROWSER, encoding="utf-8")
    fake.chmod(0o755)
    (base / "tmp").mkdir()
    env = dict(os.environ, TMPDIR=str(base / "tmp"),
               ORRERY_TEST_BROWSER_BIN=str(fake),
               FAKE_CHROME_ARGS=str(base / "args.json"))
    env.pop("ORRERY_TEST_CDP_TIMEOUT", None)
    return {"script": script, "env": env, "tmp": base, "repo": repo}


def _stop_quietly(tool):
    subprocess.run([str(tool["script"]), "stop"], env=tool["env"], text=True,
                   capture_output=True, timeout=20)


@pytest.fixture
def tool(tmp_path):
    fixture = _build_tool(tmp_path)
    try:
        yield fixture
    finally:
        _stop_quietly(fixture)


@pytest.fixture
def spaced_tool(tmp_path):
    fixture = _build_tool(tmp_path / "with space")
    try:
        yield fixture
    finally:
        _stop_quietly(fixture)


def test_start_uses_mock_keychain_a_free_port_and_a_temporary_profile(tool):
    started = _run(tool, "start")
    assert started.returncode == 0, started.stderr
    port = _url(started)
    assert port not in {8765, 8770, 8781, 8791}

    args = _args(tool)
    assert "--headless=new" in args
    assert ("--no-sandbox" in args) == (os.getuid() == 0)
    assert ("--disable-dev-shm-usage" in args) == sys.platform.startswith("linux")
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


def test_start_does_not_need_reverse_dns(tool):
    # HTTPServer's getfqdn() runs between bind() and listen(), and a runner
    # with a stalled resolver would never expose CDP. Refuse the lookup.
    dns = tool["tmp"] / "dns"
    dns.mkdir()
    (dns / "sitecustomize.py").write_text(
        "import socket\n"
        "def _blocked(*_args, **_kwargs):\n"
        "    raise SystemExit('the fake browser used reverse DNS')\n"
        "socket.getfqdn = _blocked\n", encoding="utf-8")
    existing = tool["env"].get("PYTHONPATH", "")
    tool["env"]["PYTHONPATH"] = str(dns) + (
        os.pathsep + existing if existing else "")
    started = _run(tool, "start")
    assert started.returncode == 0, started.stderr
    port = _url(started)
    with urllib.request.urlopen(
            f"http://127.0.0.1:{port}/json/version", timeout=2) as response:
        assert json.load(response)["Browser"] == "FakeChrome/1.0"


def test_start_does_not_select_an_occupied_port(tool):
    with socket.socket() as busy:
        busy.bind(("127.0.0.1", 0))
        busy.listen(1)
        occupied = busy.getsockname()[1]
        port = _url(_run(tool, "start"))
        assert port != occupied


@pytest.mark.skipif(sys.platform != "linux", reason="Linux command group cleanup")
@pytest.mark.parametrize("interrupt", [signal.SIGINT, signal.SIGTERM])
def test_stop_after_interrupted_runner(tool, interrupt):
    # A runner may discard its entire process group on Ctrl-C or timeout.
    # Check isolation before teardown so even a regression leaves stop usable.
    with subprocess.Popen(
        ["sh", "-c", '"$1" start || exit 1; kill -"$2" "$$"', "runner", tool["script"], str(int(interrupt))],
        env=tool["env"], start_new_session=True, text=True,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    ) as runner:
        _, err = runner.communicate(timeout=20)
        assert runner.returncode == -interrupt, err
    state = _state_dir(tool)
    supervisor = int((state / "supervisor-pid").read_text())
    assert os.getpgid(supervisor) != runner.pid
    stopped = _run(tool, "stop")
    assert stopped.returncode == 0, stopped.stderr
    assert not state.exists()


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


@pytest.mark.parametrize("failure", ["stat", "lstart", "empty-lstart"])
def test_stop_preserves_state_when_ps_cannot_verify_the_supervisor(tool, failure):
    port = _url(_run(tool, "start"))
    state = _state_dir(tool)
    profile = Path((state / "profile").read_text().strip())
    records = {file.name: file.read_bytes() for file in state.iterdir()}
    supervisor = int(records["supervisor-pid"])

    stub = tool["tmp"] / "ps"
    stub.write_text(
        '#!/bin/sh\n'
        'if [ "$1 $2 $3" = "-p $TB_SUPERVISOR -o" ]; then\n'
        '    case "$TB_FAILURE:$4" in\n'
        '        stat:stat=|lstart:lstart=) exit 23 ;;\n'
        '        empty-lstart:lstart=) exit 0 ;;\n'
        '    esac\n'
        'fi\n'
        'exec "$TB_REAL_PS" "$@"\n',
        encoding="utf-8",
    )
    stub.chmod(0o755)
    env = dict(tool["env"], PATH=f"{stub.parent}{os.pathsep}{tool['env']['PATH']}",
               TB_FAILURE=failure, TB_REAL_PS=shutil.which("ps"), TB_SUPERVISOR=str(supervisor))
    cdp = f"http://127.0.0.1:{port}/json/version"
    try:
        stopped = _run({**tool, "env": env}, "stop")
        assert stopped.returncode != 0
        assert "cannot verify" in stopped.stderr and "ps" in stopped.stderr
        assert {file.name: file.read_bytes() for file in state.iterdir()} == records
        assert (profile / "SingletonLock").is_symlink()
        os.kill(supervisor, 0)
        with urllib.request.urlopen(cdp, timeout=1) as response:
            assert json.load(response)["Browser"] == "FakeChrome/1.0"
    finally:
        # If a regression removed the state, restore the original generation
        # and session records so the normal stop can still reap the fake.
        if not state.exists():
            state.mkdir(parents=True)
            for name, content in records.items():
                (state / name).write_bytes(content)
        recovered = _run(tool, "stop")
        assert recovered.returncode == 0, recovered.stderr
        assert not state.exists() and not profile.exists()
        with pytest.raises((urllib.error.URLError, ConnectionError)):
            urllib.request.urlopen(cdp, timeout=1)


@pytest.mark.parametrize("supervisor_exited", [True, False], ids=["browser-survives", "normal-stop"])
def test_stop_uses_the_same_launch_generation_across_time_zones(tool, supervisor_exited):
    tool["env"].update(TZ="Asia/Tokyo", LC_ALL="C")
    port = _url(_run(tool, "start"))
    state = _state_dir(tool)
    profile = Path((state / "profile").read_text().strip())
    records = {file.name: file.read_bytes() for file in state.iterdir()}
    supervisor = int(records["supervisor-pid"])
    env = dict(tool["env"], TZ="UTC0")
    if supervisor_exited:
        ps = tool["tmp"] / "ps"
        ps.write_text(
            '#!/bin/sh\n'
            'if [ "$*" = "-p $TB_SUPERVISOR -o stat=" ]; then echo Z; exit 0; fi\n'
            'exec "$TB_REAL_PS" "$@"\n',
            encoding="utf-8",
        )
        ps.chmod(0o755)
        env.update(PATH=f"{ps.parent}{os.pathsep}{env['PATH']}",
                   TB_REAL_PS=shutil.which("ps"), TB_SUPERVISOR=str(supervisor))

    try:
        stopped = _run({**tool, "env": env}, "stop")
        if supervisor_exited:
            assert stopped.returncode == 1 and "browser is still running" in stopped.stderr
            assert {file.name: file.read_bytes() for file in state.iterdir()} == records
            assert (profile / "SingletonLock").is_symlink()
        else:
            assert stopped.returncode == 0, stopped.stderr
            assert not state.exists() and not profile.exists()
            with pytest.raises((urllib.error.URLError, ConnectionError)):
                urllib.request.urlopen(f"http://127.0.0.1:{port}/json/version", timeout=1)
    finally:
        # On a regression the fixture must still be able to stop its supervisor.
        if not state.exists():
            state.mkdir(parents=True)
            for name, content in records.items():
                (state / name).write_bytes(content)


@pytest.mark.parametrize("command", ["stop", "url", "start"])
@pytest.mark.parametrize("record_timezone", ["UTC0", "Asia/Tokyo"])
def test_update_recovers_live_legacy_records(tool, command, record_timezone):
    _url(_run(tool, "start"))
    state = _state_dir(tool)
    profile = Path((state / "profile").read_text().strip())
    old_pids = [int((state / name).read_text()) for name in ("pid", "supervisor-pid")]
    # These are the exact local-time records written before the UTC0 format.
    # The live supervisor already understands launch-group.stop.
    for pid, name in zip(old_pids, ("started", "supervisor-started")):
        started = subprocess.run(
            ["ps", "-p", str(pid), "-o", "lstart="], check=True,
            capture_output=True, text=True,
            env={**os.environ, "TZ": record_timezone, "LC_ALL": "C"}).stdout.strip()
        (state / name).write_text(started + "\n")
    tool["env"].update(TZ="UTC0", LC_ALL="C")

    updated = _run(tool, command)
    assert updated.returncode == 0, updated.stderr
    assert not profile.exists()
    for pid in old_pids:
        status = subprocess.run(["ps", "-p", str(pid), "-o", "stat="],
                                capture_output=True, text=True).stdout.strip()
        assert not status or status.startswith("Z")
    if command == "stop":
        assert not state.exists()
    else:
        _url(updated)
        assert (state / "started").read_text().startswith("UTC0 ")
        assert (state / "supervisor-started").read_text().startswith("UTC0 ")


def test_unresponsive_legacy_supervisor_uses_only_the_control_file(tmp_path):
    tool = _build_tool(tmp_path)
    profile = _state_dir(tool).parent / "profile.LEGACY"
    profile.mkdir(parents=True)
    state = _record_state(tool, 78002, profile, started="legacy-browser-start")
    (state / "supervisor-pid").write_text("78001\n")
    (state / "supervisor-started").write_text("legacy-supervisor-start\n")
    (state / "launch-group").write_text("78002\n")
    records = {file.name: file.read_bytes() for file in state.iterdir()}
    signals = tmp_path / "signals"
    script = """
ps() { printf '%s\\n' S; }
sleep() { :; }
kill() { printf '%s\\n' "$*" >> "$TB_SIGNALS"; return 1; }
script=$1
shift
. "$script"
"""
    result = subprocess.run(
        ["/bin/sh", "-c", script, str(tool["script"]), str(tool["script"]), "stop"],
        env=dict(tool["env"], TB_SIGNALS=str(signals)), text=True,
        capture_output=True, timeout=5)
    assert result.returncode == 1
    assert "legacy local-time" in result.stderr and "with ps" not in result.stderr
    assert not signals.exists()
    assert (state / "launch-group.stop").is_file()
    assert all((state / name).read_bytes() == value for name, value in records.items())
    assert profile.is_dir()


@pytest.mark.parametrize("owner_record", ["not-adopted", "missing-pid"])
@pytest.mark.parametrize("lock_state", ["running", "ps-unavailable", "invalid-pid", "gone", "cleanup-unverified"])
def test_stop_preserves_unadopted_lock_owner_after_supervisor_exit(tmp_path, owner_record, lock_state):
    tool = _build_tool(tmp_path)
    profile = _state_dir(tool).parent / "profile.NOT-ADOPTED"
    profile.mkdir(parents=True)
    state = _record_state(tool, 78001, profile)
    if owner_record == "missing-pid":
        (state / "pid").unlink()
    (state / "supervisor-pid").write_text("78001\n")
    (state / "supervisor-started").write_text("UTC0 supervisor-start\n")
    (state / "launch-group").write_text("78002\n")
    if lock_state == "cleanup-unverified":
        (state / "launch-group.cleanup-failed").touch()
    lock_pid = "invalid" if lock_state == "invalid-pid" else "78002"
    (profile / "SingletonLock").symlink_to(f"fixture-{lock_pid}")
    records = {file.name: file.read_bytes() for file in state.iterdir()}
    signals = tmp_path / "signals"
    script = """
ps() {
    if [ "$*:$TB_LOCK_STATE" = "-p 78002 -o stat=:running" ]; then
        printf '%s\\n' S; return 0
    fi
    return 1
}
kill() {
    if [ "$1" != "-0" ]; then printf '%s\\n' "$*" >> "$TB_SIGNALS"; fi
    [ "$*:$TB_LOCK_STATE" = "-0 78002:ps-unavailable" ]
}
script=$1
shift
. "$script"
"""
    result = subprocess.run(
        ["/bin/sh", "-c", script, str(tool["script"]), str(tool["script"]), "stop"],
        env=dict(tool["env"], TB_LOCK_STATE=lock_state, TB_SIGNALS=str(signals)),
        text=True, capture_output=True, timeout=5)
    assert not signals.exists()
    if lock_state == "gone":
        assert result.returncode == 0, result.stderr
        assert not state.exists() and not profile.exists()
    else:
        assert result.returncode == 1
        if lock_state == "cleanup-unverified":
            assert "could not verify browser session cleanup" in result.stderr
        else:
            assert "cannot verify the profile lock owner's launch generation" in result.stderr
        assert {file.name: file.read_bytes() for file in state.iterdir()} == records
        assert (profile / "SingletonLock").is_symlink()


def test_stop_without_a_browser_is_success(tool):
    stopped = _run(tool, "stop")
    assert stopped.returncode == 0, stopped.stderr


@pytest.mark.parametrize("browser", ["still-running", "gone", "reused", "legacy-time"])
def test_stop_checks_recorded_browser_after_supervisor_disappears(tmp_path, browser):
    tool = _build_tool(tmp_path)
    profile = _state_dir(tool).parent / "profile.SUPERVISOR-GONE"
    profile.mkdir(parents=True)
    start = "recorded-browser-start" if browser == "legacy-time" else "UTC0 recorded-browser-start"
    state = _record_state(tool, 78002, profile, started=start)
    (state / "supervisor-pid").write_text("78001\n")
    (state / "supervisor-started").write_text("UTC0 recorded-supervisor-start\n")
    (state / "launch-group").write_text("78002\n")
    signals = tmp_path / "signals"
    inspect_and_stop = """
ps() {
    case "$*:$TB_BROWSER" in
        "-p 78002 -o stat=:still-running"|"-p 78002 -o stat=:reused"|"-p 78002 -o stat=:legacy-time") printf '%s\\n' S ;;
        "-p 78002 -o lstart=:still-running") printf '%s\\n' recorded-browser-start ;;
        "-p 78002 -o lstart=:reused") printf '%s\\n' later-browser-start ;;
        *) return 1 ;;
    esac
}
kill() {
    if [ "$1" != "-0" ]; then
        printf '%s\\n' "$*" >> "$TB_SIGNALS"
    fi
    return 1
}
script=$1
shift
. "$script"
"""
    result = subprocess.run(["/bin/sh", "-c", inspect_and_stop, str(tool["script"]),
                             str(tool["script"]), "stop"],
                            env=dict(tool["env"], TB_BROWSER=browser, TB_SIGNALS=str(signals)),
                            text=True, capture_output=True, timeout=5)
    assert not signals.exists()
    if browser in {"still-running", "legacy-time"}:
        assert result.returncode == 1, result.stderr
        message = "cannot verify" if browser == "legacy-time" else "browser is still running"
        assert message in result.stderr
        assert state.is_dir() and profile.is_dir()
        assert (state / "launch-group").read_text() == "78002\n"
    else:
        assert result.returncode == 0, result.stderr
        assert not state.exists() and not profile.exists()


def test_stop_does_not_kill_the_same_browser_binary_with_another_profile(tool):
    fake = tool["env"]["ORRERY_TEST_BROWSER_BIN"]
    decoy_profile = tool["tmp"] / "decoy-profile"
    decoy_profile.mkdir()
    decoy = subprocess.Popen(
        [fake, f"--remote-debugging-port={_free_port()}",
         f"--user-data-dir={decoy_profile}"],
        env=dict(tool["env"]), stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL)
    try:
        own_profile = tool["tmp"] / "own-profile"
        own_profile.mkdir()
        state = _record_state(tool, decoy.pid, own_profile, bin_path=fake,
                              started=_lstart(decoy.pid))

        stopped = _run(tool, "stop")
        assert stopped.returncode == 0, stopped.stderr
        assert decoy.poll() is None, "stop killed another profile's browser"
        assert not state.exists()
    finally:
        decoy.terminate()
        decoy.wait(timeout=10)


def test_stop_does_not_kill_a_process_that_merely_mentions_the_binary(tool):
    fake = tool["env"]["ORRERY_TEST_BROWSER_BIN"]
    decoy_profile = tool["tmp"] / "decoy-profile"
    decoy_profile.mkdir()
    sleeper = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(60)", fake,
         f"--user-data-dir={decoy_profile}"],
        env=dict(tool["env"]))
    try:
        own_profile = tool["tmp"] / "own-profile"
        own_profile.mkdir()
        _record_state(tool, sleeper.pid, own_profile, bin_path=fake,
                      started=_lstart(sleeper.pid))

        stopped = _run(tool, "stop")
        assert stopped.returncode == 0, stopped.stderr
        assert sleeper.poll() is None, "stop killed an unrelated process"
    finally:
        sleeper.terminate()
        sleeper.wait(timeout=10)


def test_stop_does_not_kill_a_reused_pid_with_another_start_time(tool):
    own_profile = tool["tmp"] / "own-profile"
    own_profile.mkdir()
    sleeper = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(60)",
         f"--user-data-dir={own_profile}"],
        env=dict(tool["env"]))
    try:
        _record_state(tool, sleeper.pid, own_profile,
                      started="UTC0 Thu Jan  1 00:00:00 1970")

        stopped = _run(tool, "stop")
        assert stopped.returncode == 0, stopped.stderr
        assert sleeper.poll() is None, "stop killed a reused PID"
    finally:
        sleeper.terminate()
        sleeper.wait(timeout=10)


@pytest.mark.parametrize("has_pid_file", [False, True])
def test_stop_refuses_a_legacy_profile_lock_without_a_launch_generation(tool, has_pid_file):
    profile = _state_dir(tool).parent / "profile.LEGACY"
    profile.mkdir(parents=True)
    unrelated = subprocess.Popen(["sleep", "60"])
    try:
        _make_lock(profile, unrelated.pid)
        state = _record_state(tool, unrelated.pid, profile)
        if not has_pid_file:
            (state / "pid").unlink()

        stopped = _run(tool, "stop")
        assert unrelated.poll() is None, "stop signaled an unverified process"
        assert stopped.returncode == 1 and not stopped.stdout
        assert "cannot verify the profile lock owner's launch generation" in stopped.stderr
        assert state.is_dir() and (profile / "SingletonLock").is_symlink()
    finally:
        unrelated.terminate()
        unrelated.wait(timeout=5)


def test_start_discards_a_profile_left_without_a_pid(tool):
    state_root = (Path(tool["env"]["TMPDIR"])
                  / f"orrery-test-browser-{os.getuid()}")
    state = _state_dir(tool)
    state.mkdir(parents=True)
    old_profile = state_root / "profile.INTERRUPTED"
    old_profile.mkdir()
    (state / "profile").write_text(f"{old_profile}\n", encoding="utf-8")

    started = _run(tool, "start")
    assert started.returncode == 0, started.stderr
    _url(started)
    new_profile = Path(next(arg.split("=", 1)[1] for arg in _args(tool)
                            if arg.startswith("--user-data-dir=")))
    assert new_profile != old_profile
    assert not old_profile.exists(), "the interrupted profile was left behind"

    stopped = _run(tool, "stop")
    assert stopped.returncode == 0, stopped.stderr
    assert not new_profile.exists()
    assert not list(state_root.glob("*"))


def test_start_failure_keeps_the_browser_output(tool):
    fake = Path(tool["env"]["ORRERY_TEST_BROWSER_BIN"])
    fake.write_text(
        "#!/bin/sh\n"
        "echo 'boom: cannot start the test browser' >&2\n"
        "exit 42\n", encoding="utf-8")
    fake.chmod(0o755)

    failed = _run(tool, "start")
    assert failed.returncode == 1
    assert "boom: cannot start the test browser" in failed.stderr
    assert "browser exited before CDP was ready" in failed.stderr
    assert "browser launcher exit code: 42" in failed.stderr
    assert not _state_dir(tool).exists()


def test_start_retries_a_hung_browser_with_fresh_profile_and_port(tool):
    first = tool["tmp"] / "first"
    fake = Path(tool["env"]["ORRERY_TEST_BROWSER_BIN"])
    fake.write_text(_FAKE_BROWSER.replace("class FakeHTTPServer", """
if not os.path.exists(os.environ["FIRST_START"]):
    with open(os.environ["FIRST_START"], "w") as out:
        json.dump([os.getpid(), port, profile], out)
    time.sleep(60)
class FakeHTTPServer"""))
    tool["env"].update(FIRST_START=str(first), ORRERY_TEST_CDP_TIMEOUT="5")
    started = _run(tool, "start")
    assert started.returncode == 0, started.stderr
    pid, port, profile = json.loads(first.read_text())
    assert _url(started) != port
    assert not Path(profile).exists()
    with pytest.raises(ProcessLookupError):
        os.kill(pid, 0)


def test_start_accepts_delayed_cdp_with_an_override(tool):
    tool["env"].update(FAKE_CHROME_DELAY="0.3", ORRERY_TEST_CDP_TIMEOUT="2")
    started = _run(tool, "start")
    assert started.returncode == 0, started.stderr
    _url(started)


@pytest.mark.parametrize("permanent", [False, True], ids=["transient", "permanent"])
def test_start_recovers_or_cleans_up_when_initial_supervisor_lstart_fails(tool, permanent):
    stub = tool["tmp"] / "ps"
    probes = tool["tmp"] / "lstart-probes"
    stub.write_text(
        '#!/bin/sh\n'
        'if [ "$1" = -p ] && [ "$3" = -o ] && [ "$4" = lstart= ]; then\n'
        '    first=yes\n'
        '    if [ -f "$TB_LSTART_PROBES" ]; then first=no; fi\n'
        '    printf "%s\\n" "$2" >> "$TB_LSTART_PROBES"\n'
        '    if [ "$first" = yes ] || [ "$TB_PS_PERMANENT" = yes ]; then exit 23; fi\n'
        'fi\n'
        'exec "$TB_REAL_PS" "$@"\n',
        encoding="utf-8",
    )
    stub.chmod(0o755)
    env = dict(tool["env"], PATH=f"{stub.parent}{os.pathsep}{tool['env']['PATH']}",
               TB_LSTART_PROBES=str(probes), TB_PS_PERMANENT="yes" if permanent else "no",
               TB_REAL_PS=shutil.which("ps"), ORRERY_TEST_CDP_TIMEOUT="2")
    state = _state_dir(tool)
    try:
        result = _run({**tool, "env": env}, "start", timeout=8)
        attempts = list(map(int, probes.read_text().splitlines()))
        if permanent:
            assert result.returncode == 1 and not result.stdout
            assert not state.exists() and not list(state.parent.glob("profile.*"))
            assert "could not record browser supervisor start time with ps" in result.stderr
            assert attempts.count(attempts[0]) >= 2
            with pytest.raises(ProcessLookupError):
                os.kill(attempts[0], 0)
            assert not Path(env["FAKE_CHROME_ARGS"]).exists()
        else:
            assert result.returncode == 0, result.stderr
            _url(result)
            assert attempts.count(attempts[0]) >= 2
            assert (state / "supervisor-started").read_text().strip() == _lstart(attempts[0])
            stopped = _run(tool, "stop")
            assert stopped.returncode == 0, stopped.stderr
            assert not state.exists()
    finally:
        pid_file, start_file = state / "supervisor-pid", state / "supervisor-started"
        if pid_file.is_file() and not start_file.is_file():
            # Recover a failing fixture only if its disposable supervisor
            # still owns the recorded PID.
            pid = int(pid_file.read_text())
            command = subprocess.run(["ps", "-p", str(pid), "-o", "command="],
                                     capture_output=True, text=True).stdout
            if str(tool["repo"] / "tools/browser_startup.py") in command:
                start_file.write_text(_lstart(pid) + "\n")


@pytest.mark.parametrize("timeout", ["", "0", "NaN", "inf", "no"])
def test_start_rejects_an_invalid_timeout_before_launch(tool, timeout):
    tool["env"]["ORRERY_TEST_CDP_TIMEOUT"] = timeout
    failed = _run(tool, "start")
    assert failed.returncode == 2
    assert "ORRERY_TEST_CDP_TIMEOUT must be a positive number of seconds" in failed.stderr
    assert not Path(tool["env"]["FAKE_CHROME_ARGS"]).exists()
    assert not _state_dir(tool).exists()


def test_timeout_bounds_a_stalled_cdp_probe(tool):
    tool["env"].update(FAKE_CHROME_STALL_HTTP="1", ORRERY_TEST_CDP_TIMEOUT="0.9")
    # Include process launch and cleanup time in the test's own budget.
    # Ignoring the override would exceed this budget with the 20-second default.
    failed = _run(tool, "start", timeout=10)
    assert failed.returncode == 1 and not failed.stdout
    assert "timed out after 0.9s waiting for CDP" in failed.stderr
    assert "browser launcher still running at failure" in failed.stderr
    assert re.search(r"browser launcher exit code: \d+", failed.stderr)
    assert not _state_dir(tool).exists()


def test_start_fails_and_cleans_up_when_cdp_has_no_lock(tool):
    tool["env"]["FAKE_CHROME_NO_LOCK"] = "1"
    failed = _run(tool, "start")
    assert failed.returncode == 1 and not failed.stdout
    assert "browser did not write a SingletonLock" in failed.stderr
    assert not _state_dir(tool).exists()
    profile = next(arg.split("=", 1)[1] for arg in _args(tool)
                   if arg.startswith("--user-data-dir="))
    assert not Path(profile).exists()


def test_start_timeout_reaps_the_wrapper_and_its_lock_owner(tool):
    fake = tool["env"]["ORRERY_TEST_BROWSER_BIN"]
    wrapper = tool["tmp"] / "starting-wrapper"
    pids = tool["tmp"] / "wrapper-owned-pids"
    wrapper.write_text(
        '#!/bin/sh\n"$TB_FAKE_BROWSER" "$@" &\n'
        'printf "%s\\n" "$$" "$!" > "$TB_PIDS"\nwait "$!"\n',
        encoding="utf-8")
    wrapper.chmod(0o755)
    tool["env"].update(ORRERY_TEST_BROWSER_BIN=str(wrapper), TB_FAKE_BROWSER=fake,
                       TB_PIDS=str(pids), FAKE_CHROME_DELAY="60", ORRERY_TEST_CDP_TIMEOUT="1.2")
    failed = _run(tool, "start", timeout=8)
    assert failed.returncode == 1
    assert "timed out after 1.2s" in failed.stderr
    assert not _state_dir(tool).exists()
    for pid in map(int, pids.read_text().splitlines()):
        with pytest.raises(ProcessLookupError):
            os.kill(pid, 0)


def test_timeout_does_not_signal_an_unrelated_singleton_lock_pid(tool):
    unrelated = subprocess.Popen(["sleep", "60"])
    fake = Path(tool["env"]["ORRERY_TEST_BROWSER_BIN"])
    launched = tool["tmp"] / "launched-pid"
    fake.write_text(
        '#!/bin/sh\n'
        'for arg do case "$arg" in --user-data-dir=*) profile=${arg#*=};; esac; done\n'
        'ln -s "fixture-$TB_FOREIGN_PID" "$profile/SingletonLock"\n'
        'echo "$$" > "$TB_LAUNCHED_PID"\nexec sleep 60\n',
        encoding="utf-8")
    try:
        tool["env"].update(TB_FOREIGN_PID=str(unrelated.pid), TB_LAUNCHED_PID=str(launched),
                           ORRERY_TEST_CDP_TIMEOUT="1.2")
        failed = _run(tool, "start", timeout=8)
        assert failed.returncode == 1 and not _state_dir(tool).exists()
        assert unrelated.poll() is None
        with pytest.raises(ProcessLookupError):
            os.kill(int(launched.read_text()), 0)
    finally:
        unrelated.terminate()
        unrelated.wait(timeout=5)


def test_start_failure_filters_private_details_from_log_tail(tool):
    fake = Path(tool["env"]["ORRERY_TEST_BROWSER_BIN"])
    fake.write_text(
        "#!/bin/sh\n"
        "i=0; while [ \"$i\" -lt 22 ]; do echo \"old line $i\"; i=$((i + 1)); done\n"
        "printf '%s\\n' \"$0\" \"token=$TB_SECRET\" 'No usable sandbox' "
        "'Failed argument \"--password\" \"dummy-argv-credential\"' "
        "'launch flags: --api-key dummy-argv-key' "
        "\"+ browser --client-secret 'dummy-argv-line-one\ndummy-argv-line-two'\" >&2\n"
        "exit 17\n", encoding="utf-8")
    tool["env"]["TB_SECRET"] = "synthetic-marker-credential"
    failed = _run(tool, "start")
    assert failed.returncode == 1
    assert "browser launcher exit code: 17" in failed.stderr
    assert "chrome.log tail" in failed.stderr
    assert "No usable sandbox" in failed.stderr
    assert "token=[redacted]" in failed.stderr
    assert 'Failed argument "--password" [redacted]' in failed.stderr
    assert "launch flags: --api-key [redacted]" in failed.stderr
    assert "browser --client-secret [redacted]" in failed.stderr
    assert "dummy-argv-credential" not in failed.stderr
    assert "dummy-argv-key" not in failed.stderr
    assert "dummy-argv-line-" not in failed.stderr
    assert tool["env"]["TB_SECRET"] not in failed.stderr
    assert str(fake) not in failed.stderr
    assert "old line 0" not in failed.stderr


def test_stop_does_not_kill_a_process_that_only_mentions_the_profile(tool):
    # ps flattens argv into one string, so a single unrelated argument that
    # contains "--user-data-dir=<profile>" must not look like ownership.
    own_profile = tool["tmp"] / "own-profile"
    own_profile.mkdir()
    sleeper = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(60)",
         f"configuration text --user-data-dir={own_profile} end of text"],
        env=dict(tool["env"]))
    try:
        _record_state(tool, sleeper.pid, own_profile,
                      started=_lstart(sleeper.pid))

        stopped = _run(tool, "stop")
        assert stopped.returncode == 0, stopped.stderr
        assert sleeper.poll() is None, "stop killed an unrelated process"
    finally:
        sleeper.terminate()
        sleeper.wait(timeout=10)


def test_start_and_stop_handle_a_tmpdir_with_a_space(spaced_tool):
    started = _run(spaced_tool, "start")
    assert started.returncode == 0, started.stderr
    port = _url(started)
    profile = Path(next(arg.split("=", 1)[1] for arg in _args(spaced_tool)
                        if arg.startswith("--user-data-dir=")))
    assert " " in str(profile)
    assert profile.is_dir()

    stopped = _run(spaced_tool, "stop")
    assert stopped.returncode == 0, stopped.stderr
    assert not profile.exists()
    with pytest.raises((urllib.error.URLError, ConnectionError)):
        urllib.request.urlopen(f"http://127.0.0.1:{port}/json/version",
                               timeout=1)


def test_stop_kills_the_browser_the_profile_lock_names(tool):
    # Ownership now comes from the SingletonLock, not from the command line:
    # this dummy process has no --user-data-dir argument at all. A short-lived
    # shell is its parent so it is reaped as soon as stop signals it.
    own_profile = tool["tmp"] / "own-profile"
    own_profile.mkdir()
    marker = tool["tmp"] / "sleeper.pid"
    shell = subprocess.Popen(
        ["/bin/sh", "-c",
         f'{shlex.quote(sys.executable)} -c "import time; time.sleep(60)" '
         f"& echo $! > {shlex.quote(str(marker))}; wait"],
        env=dict(tool["env"]))
    for _ in range(500):
        if marker.exists() and marker.read_text().strip():
            pid = int(marker.read_text())
            break
        time.sleep(0.01)
    else:
        shell.kill()
        raise AssertionError("the dummy browser did not start")
    try:
        _make_lock(own_profile, pid)
        _record_state(tool, pid, own_profile, started=_lstart(pid))

        stopped = _run(tool, "stop")
        assert stopped.returncode == 0, stopped.stderr
        shell.wait(timeout=10)
        with pytest.raises(ProcessLookupError):
            os.kill(pid, 0)
    finally:
        if shell.poll() is None:
            shell.kill()
            shell.wait(timeout=10)


def test_stop_does_not_kill_a_pid_the_profile_lock_does_not_name(tool):
    own_profile = tool["tmp"] / "own-profile"
    own_profile.mkdir()
    sleeper = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(60)"],
        env=dict(tool["env"]))
    try:
        _make_lock(own_profile, os.getpid())
        _record_state(tool, sleeper.pid, own_profile,
                      started=_lstart(sleeper.pid))

        stopped = _run(tool, "stop")
        assert stopped.returncode == 0, stopped.stderr
        assert sleeper.poll() is None, "stop killed a process the lock disowns"
    finally:
        sleeper.terminate()
        sleeper.wait(timeout=10)


def test_start_stops_a_browser_it_launched_before_the_lock_exists(tool):
    # Right after launch Chrome has not written SingletonLock yet; only the
    # launching shell may use the recorded start time on its own.
    fake = tool["tmp"] / "slow-chrome"
    fake.write_text(_SLOW_BROWSER, encoding="utf-8")
    fake.chmod(0o755)
    env = dict(tool["env"], ORRERY_TEST_BROWSER_BIN=str(fake))
    args_file = Path(env["FAKE_CHROME_ARGS"]).with_name("args-slow.json")
    env["FAKE_CHROME_ARGS"] = str(args_file)
    args_file.unlink(missing_ok=True)
    proc = subprocess.Popen([str(tool["script"]), "start"], env=env, text=True,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    pid = None
    try:
        state = _state_dir(tool)
        for _ in range(200):
            if args_file.exists() and (state / "pid").exists():
                pid = int((state / "pid").read_text())
                break
            time.sleep(0.05)
        assert pid is not None, "the browser was never launched"
        proc.send_signal(signal.SIGTERM)
        _out, err = proc.communicate(timeout=20)
        assert proc.returncode == 1, proc.returncode
        assert "interrupted" in err
        for _ in range(100):
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                break
            time.sleep(0.05)
        else:
            raise AssertionError("the launched browser was left running")
    finally:
        if proc.poll() is None:
            proc.kill()
        args_file.unlink(missing_ok=True)
        _stop_quietly(tool)


@pytest.mark.parametrize("separate_group", [False, True], ids=["launch-pgid", "other-pgid"])
def test_stop_follows_a_wrapper_to_the_browser_the_lock_names(tool, separate_group):
    # A wrapper that backgrounds the browser makes $! the wrapper, but the
    # profile's SingletonLock names the browser. start must record the owner.
    fake = Path(tool["env"]["ORRERY_TEST_BROWSER_BIN"])
    wrapper = tool["tmp"] / "chromium-wrapper"
    child_pid = tool["tmp"] / "child.pid"
    wrapper.write_text(
        '#!/bin/sh\n"$TB_FAKE_BROWSER" "$@" &\nprintf "%s %s\\n" "$!" "$$" > "$TB_CHILD_PID"\n'
        "wait\n", encoding="utf-8")
    wrapper.chmod(0o755)
    env = dict(tool["env"], ORRERY_TEST_BROWSER_BIN=str(wrapper),
               TB_FAKE_BROWSER=str(fake), TB_CHILD_PID=str(child_pid),
               FAKE_CHROME_SEPARATE_GROUP="1" if separate_group else "")
    try:
        started = subprocess.run([str(tool["script"]), "start"], env=env,
                                 text=True, capture_output=True, timeout=20)
        assert started.returncode == 0, started.stderr
        _url(started)
        pid, sid = map(int, child_pid.read_text().split())
        assert os.getsid(pid) == sid
        assert (os.getpgid(pid) != sid) is separate_group
        recorded = int((_state_dir(tool) / "pid").read_text())
        assert recorded == pid, "PID_FILE names the wrapper, not the browser"
        stopped = subprocess.run([str(tool["script"]), "stop"], env=env,
                                 text=True, capture_output=True, timeout=20)
        assert stopped.returncode == 0, stopped.stderr
        for _ in range(100):
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                break
            time.sleep(0.05)
        else:
            raise AssertionError("stop left the browser behind the wrapper")
    finally:
        if child_pid.exists():
            pid, sid = map(int, child_pid.read_text().split())
            try:
                if os.getsid(pid) == sid:
                    os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        _stop_quietly(tool)


def test_stop_finds_the_owner_in_the_lock_when_the_pid_files_are_gone(tool):
    _url(_run(tool, "start"))
    state = _state_dir(tool)
    pid = int((state / "pid").read_text())
    (state / "pid").unlink()
    (state / "started").unlink()

    stopped = _run(tool, "stop")
    assert stopped.returncode == 0, stopped.stderr
    for _ in range(100):
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            break
        time.sleep(0.05)
    else:
        raise AssertionError("stop did not recover the browser PID from the lock")


def test_stop_follows_a_slow_wrapper_that_locks_after_start(tool):
    # The lock can appear later than any fixed grace period; it must still be
    # the browser, not the wrapper, that stop records and signals.
    fake = Path(tool["env"]["ORRERY_TEST_BROWSER_BIN"])
    wrapper = tool["tmp"] / "slow-wrapper"
    child_pid = tool["tmp"] / "slow-child.pid"
    wrapper_pid = tool["tmp"] / "slow-wrapper.pid"
    wrapper.write_text(
        '#!/bin/sh\necho $$ > "$TB_WRAPPER_PID"\nsleep 8\n'
        '"$TB_FAKE_BROWSER" "$@" &\necho $! > "$TB_CHILD_PID"\nwait\n',
        encoding="utf-8")
    wrapper.chmod(0o755)
    env = dict(tool["env"], ORRERY_TEST_BROWSER_BIN=str(wrapper),
               TB_FAKE_BROWSER=str(fake), TB_CHILD_PID=str(child_pid),
               TB_WRAPPER_PID=str(wrapper_pid))
    started = subprocess.run([str(tool["script"]), "start"], env=env,
                             text=True, capture_output=True, timeout=30)
    assert started.returncode == 0, started.stderr
    _url(started)
    pid = int(child_pid.read_text())
    wpid = int(wrapper_pid.read_text())
    try:
        recorded = int((_state_dir(tool) / "pid").read_text())
        assert recorded == pid, "PID_FILE names the wrapper, not the browser"
        stopped = subprocess.run([str(tool["script"]), "stop"], env=env,
                                 text=True, capture_output=True, timeout=20)
        assert stopped.returncode == 0, stopped.stderr
        for target in (pid, wpid):
            for _ in range(100):
                try:
                    os.kill(target, 0)
                except ProcessLookupError:
                    break
                time.sleep(0.05)
            else:
                raise AssertionError(f"stop left process {target} behind")
    finally:
        for target in (pid, wpid):
            try:
                os.kill(target, signal.SIGKILL)
            except ProcessLookupError:
                pass
        _stop_quietly(tool)


def test_cdp_ready_rejects_a_foreign_singleton_lock_owner(tool):
    unrelated = subprocess.Popen(["sleep", "60"])
    pid_file = tool["tmp"] / "real-fake-pid"
    try:
        tool["env"].update(FAKE_CHROME_LOCK_PID=str(unrelated.pid), FAKE_CHROME_PID_FILE=str(pid_file))
        started = _run(tool, "start")
        assert started.returncode == 1 and not started.stdout
        assert "SingletonLock" in started.stderr
        assert unrelated.poll() is None
        with pytest.raises(ProcessLookupError):
            os.kill(int(pid_file.read_text()), 0)
    finally:
        if pid_file.exists():
            try:
                os.kill(int(pid_file.read_text()), signal.SIGKILL)
            except ProcessLookupError:
                pass
        unrelated.terminate()
        unrelated.wait(timeout=5)


def test_stop_never_resamples_a_reused_pid_as_the_expected_generation(tool):
    replacement = subprocess.Popen(["sleep", "60"])
    bin_dir = tool["tmp"] / "bin"
    bin_dir.mkdir()
    ps = bin_dir / "ps"
    ps.write_text(
        '#!/bin/sh\n'
        'if [ "$1 $2 $3 $4" = "-p $TB_PID -o lstart=" ]; then\n'
        '    if [ -e "$TB_SAMPLE" ]; then echo "$TB_REPLACEMENT";\n'
        '    else : > "$TB_SAMPLE"; echo "$TB_EXPECTED"; fi\n'
        'else exec "$TB_PS" "$@"; fi\n')
    ps.chmod(0o755)
    try:
        profile = tool["tmp"] / "own-profile"
        profile.mkdir()
        _make_lock(profile, replacement.pid)
        _record_state(tool, replacement.pid, profile, started="UTC0 expected-generation")
        tool["env"].update(PATH=str(bin_dir) + os.pathsep + tool["env"]["PATH"],
                           TB_PS=shutil.which("ps"), TB_PID=str(replacement.pid),
                           TB_EXPECTED="expected-generation", TB_REPLACEMENT="new-generation",
                           TB_SAMPLE=str(bin_dir / "sample"))
        assert _run(tool, "stop").returncode == 0
        assert replacement.poll() is None
    finally:
        replacement.terminate()
        replacement.wait(timeout=5)


@pytest.mark.parametrize(("separate_group", "ps_unavailable"), [
    (False, False), (True, False), (True, True),
], ids=["launch-pgid", "other-pgid", "ps-unavailable"])
def test_start_cleans_up_lock_owner_after_the_launcher_exits(tool, separate_group, ps_unavailable):
    fake = Path(tool["env"]["ORRERY_TEST_BROWSER_BIN"])
    child_file = tool["tmp"] / "orphan"
    fake.write_text("""#!/usr/bin/env python3
import os
from pathlib import Path
import signal
import sys
import time

profile = Path(next(arg.split("=", 1)[1] for arg in sys.argv if arg.startswith("--user-data-dir=")))
if os.environ.get("TB_PS"):
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
child = os.fork()
if not child:
    time.sleep(10)
    os._exit(0)
if os.environ["TB_SEPARATE_GROUP"] == "True":
    os.setpgid(child, child)
    assert os.getpgid(child) != os.getpgrp()
sid = os.getsid(0)
assert os.getsid(child) == sid
(profile / "SingletonLock").symlink_to(f"fixture-{child}")
Path(os.environ["TB_CHILD_PID"]).write_text(f"{child} {sid}")
os._exit(17)
""", encoding="utf-8")
    if ps_unavailable:
        bin_dir = tool["tmp"] / "bin"
        bin_dir.mkdir()
        ps = bin_dir / "ps"
        ps.write_text('#!/bin/sh\n[ "$1" != -A ] || exit 1\nexec "$TB_PS" "$@"\n')
        ps.chmod(0o755)
        tool["env"].update(TB_PS=shutil.which("ps"),
                           PATH=str(bin_dir) + os.pathsep + tool["env"]["PATH"])
    try:
        tool["env"].update(TB_CHILD_PID=str(child_file), TB_SEPARATE_GROUP=str(separate_group),
                           ORRERY_TEST_CDP_TIMEOUT="2")
        failed = _run(tool, "start", timeout=10)
        assert failed.returncode == 1
        if ps_unavailable:
            assert "could not verify browser session cleanup" in failed.stderr
        else:
            assert "browser launcher exit code: 17" in failed.stderr
        assert not _state_dir(tool).exists()
        pid, _sid = map(int, child_file.read_text().split())
        state = subprocess.run(["ps", "-p", str(pid), "-o", "stat="],
                               capture_output=True, text=True).stdout.strip()
        assert not state or state.startswith("Z")
    finally:
        if child_file.exists():
            try:
                pid, sid = map(int, child_file.read_text().split())
                if os.getsid(pid) == sid:
                    os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass


def test_start_preserves_live_unadopted_lock_after_abrupt_supervisor_exit(tool):
    # A disposable process stands in for a browser whose supervisor died
    # before the owner was adopted. The real wait/stop script runs unchanged.
    owner = subprocess.Popen(["sleep", "60"])
    helper = tool["repo"] / "tools/browser_startup.py"
    original = helper.read_text()
    stub = '''
def _fixture_launch():
    import os
    from pathlib import Path
    import sys
    session_file, _, profile = sys.argv[2:5]
    pid = os.environ["TB_ABRUPT_OWNER"]
    Path(session_file).write_text(pid + "\\n")
    (Path(profile) / "SingletonLock").symlink_to("fixture-" + pid)
    return 137

'''
    marker = 'if __name__ == "__main__":\n'
    assert marker in original
    helper.write_text(original.replace(marker,
        stub + marker + '    if sys.argv[1] == "launch":\n        raise SystemExit(_fixture_launch())\n'))
    try:
        tool["env"].update(TB_ABRUPT_OWNER=str(owner.pid), ORRERY_TEST_CDP_TIMEOUT="2")
        failed = _run(tool, "start", timeout=10)
        assert failed.returncode == 1
        assert "browser launcher exit code: 137" in failed.stderr
        state = _state_dir(tool)
        assert state.exists()
        profile = Path((state / "profile").read_text().strip())
        assert (profile / "SingletonLock").is_symlink()
        assert "Browser state was preserved" in failed.stderr
        assert owner.poll() is None
    finally:
        owner.terminate()
        owner.wait(timeout=5)
