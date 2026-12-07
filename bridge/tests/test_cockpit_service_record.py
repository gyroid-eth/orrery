"""The backend records its clean generation for the B4 capability gate."""
from __future__ import annotations

import json
import os
from pathlib import Path
import stat
import sys

BRIDGE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BRIDGE))

import cockpit_service as service  # noqa: E402


def test_session_problem_uses_the_launcher_lists():
    assert service.session_problem({"PATH": "/usr/bin"}) == []
    assert service.session_problem({"TMUX": "/tmp/t", "AGENTSTACK_HOME": "/wrong"}) == [
        "AGENTSTACK_HOME", "TMUX"]
    # Without a marker the conditional settings are explicit, not session state.
    assert service.session_problem({"AGENTSTACK_RUNTIME_MODE": "global"}) == []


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
