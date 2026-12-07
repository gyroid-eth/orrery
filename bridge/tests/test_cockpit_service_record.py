"""The backend records its clean generation for the B4 capability gate."""
from __future__ import annotations

import json
import os
from pathlib import Path
import signal
import socket
import stat
import subprocess
import sys
import time

import pytest

BRIDGE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BRIDGE))

import cockpit_service as service  # noqa: E402


def test_session_problem_uses_the_launcher_lists():
    assert service.session_problem({"PATH": "/usr/bin"}) == []
    assert service.session_problem({"TMUX": "/tmp/t", "AGENTSTACK_HOME": "/wrong"}) == [
        "AGENTSTACK_HOME", "TMUX"]
    # Without a marker the conditional settings are explicit, not session state.
    assert service.session_problem({"AGENTSTACK_RUNTIME_MODE": "global"}) == []
    assert service.session_problem({"CHILD_REGISTRATION_TOKEN": "token"}) == [
        "CHILD_REGISTRATION_TOKEN"]


def test_session_problem_only_counts_a_child_codex_home():
    child = Path("/tmp/.agentstack/runtime/child-agents/SampleAgent.codex-home")
    fresh = Path("/tmp/.agentstack/clients/abc/providers/codex")
    assert service.child_codex_home(str(child))
    assert service.child_codex_home(str(fresh))
    assert not service.child_codex_home("/home/someone/.codex")
    assert not service.child_codex_home("")
    assert service.session_problem({"CODEX_HOME": str(child)}) == ["CODEX_HOME"]
    assert service.session_problem({"CODEX_HOME": str(fresh)}) == ["CODEX_HOME"]
    # A user's own Codex home is a setting, so the backend is still clean.
    assert service.session_problem({"CODEX_HOME": "/home/someone/.codex"}) == []


def test_record_is_private_and_carries_the_pid(tmp_path):
    record = service.write_service_record(tmp_path, pid=4321, environ={"PATH": "/usr/bin"})
    info = os.lstat(record)
    assert stat.S_ISREG(info.st_mode)
    assert stat.S_IMODE(info.st_mode) == 0o600
    assert info.st_nlink == 1
    payload = json.loads(record.read_text(encoding="utf-8"))
    assert payload["pid"] == 4321
    assert payload["installed_capabilities"] == {"cockpit_clean_env_v1": True}


def test_record_omits_the_capability_when_the_backend_is_not_clean(tmp_path):
    record = service.write_service_record(
        tmp_path, pid=1, environ={"PATH": "/usr/bin", "TMUX": "/tmp/t"})
    payload = json.loads(record.read_text(encoding="utf-8"))
    assert payload["pid"] == 1
    assert "installed_capabilities" not in payload


def test_record_never_follows_a_symlinked_runtime(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    (home / "runtime").symlink_to(outside)
    assert service.write_service_record(home, pid=1) is None
    assert not (outside / "cockpit-service.json").exists()


def test_removal_keeps_a_newer_generation(tmp_path):
    record = service.write_service_record(tmp_path, pid=100, environ={"PATH": "/usr/bin"})
    service.remove_service_record(tmp_path, pid=200)
    assert record.exists()
    service.remove_service_record(tmp_path, pid=100)
    assert not record.exists()


SERVER = f"""\
import sys
sys.path.insert(0, {str(BRIDGE)!r})
from aiohttp import web
import orrery_backend as backend

app = web.Application()
app.router.add_get("/", lambda _request: web.Response(text="ok"))
web.run_app(app, host="127.0.0.1", port=int(sys.argv[1]),
            print=backend._record_when_listening(app))
"""


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def launch(script, port, home, tmp_path):
    env = {"HOME": str(tmp_path), "AGENTSTACK_HOME": str(home),
           "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
           "PYTHONDONTWRITEBYTECODE": "1"}
    return subprocess.Popen([sys.executable, str(script), str(port)], env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)


@pytest.mark.skipif(os.name == "nt", reason="the backend runs on POSIX hosts")
def test_a_real_aiohttp_app_records_after_binding_and_removes_cleanly(tmp_path):
    """Start and stop the actual aiohttp app that main() wires.

    The record must appear only once the port is bound, survive a second launch
    that cannot bind, and be removed by the async cleanup (a sync callback made
    ``await`` raise TypeError).
    """
    home = tmp_path / "home"
    record = home / "runtime" / "cockpit-service.json"
    script = tmp_path / "serve.py"
    script.write_text(SERVER, encoding="utf-8")
    port = free_port()

    first = launch(script, port, home, tmp_path)
    second = None
    try:
        deadline = time.monotonic() + 10
        while not record.exists() and time.monotonic() < deadline and first.poll() is None:
            time.sleep(0.02)
        assert record.exists(), first.stderr.read() if first.poll() is not None else ""
        payload = json.loads(record.read_text(encoding="utf-8"))
        assert payload["pid"] == first.pid
        assert payload["installed_capabilities"] == {"cockpit_clean_env_v1": True}

        second = launch(script, port, home, tmp_path)
        assert second.wait(timeout=10) != 0
        assert json.loads(record.read_text(encoding="utf-8"))["pid"] == first.pid

        first.send_signal(signal.SIGINT)
        assert first.wait(timeout=10) == 0
        assert not record.exists()
    finally:
        for process in (first, second):
            if process is not None:
                if process.poll() is None:
                    process.kill()
                process.communicate(timeout=5)
