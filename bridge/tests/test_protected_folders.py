"""Settings -> Protected folders runs the Telemetry ledger command.

The panel never writes the ledger itself: these tests pin the argv the backend
hands to ``agentstack-protected-roots``, the shapes it passes through, and the
two states that turn editing off (no command, invalid ledger). A second case
runs the real command from the pinned Telemetry checkout when one is set.
"""
from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
import sys

import pytest
from aiohttp import ClientSession, web

BRIDGE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BRIDGE))
import protected_folders as pf  # noqa: E402

FAKE = r'''#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
Path(os.environ["FAKE_CLI_LOG"]).write_text(json.dumps(sys.argv[1:]))
mode = os.environ.get("FAKE_CLI_MODE", "ok")
if mode == "invalid":
    print(json.dumps({"ok": False, "error": {"code": "PROTECTED_ROOTS_STATE_INVALID",
        "message": "The ledger is invalid or migration is in progress."}}))
    raise SystemExit(2)
if mode == "garbage":
    print("not json", file=sys.stderr)
    raise SystemExit(1)
args = sys.argv[1:]
roots = [{"path": "/tmp/protected", "shared_id": None}]
data = {"ok": True, "schema_version": 1, "state": "active", "roots": roots}
if args[0] == "status" and "--check-path" in args:
    data.update(match="/tmp/protected", reservation_key="/tmp/protected/file.txt")
elif args[0] in {"add", "remove"}:
    data.update(input_path=args[1], normalized_path="/tmp/protected", changed=True, warnings=[])
print(json.dumps(data))
'''


async def serve(call, tmp_path):
    app = web.Application()
    pf.install(app)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    base = "http://127.0.0.1:" + str(site._server.sockets[0].getsockname()[1])
    try:
        async with ClientSession() as browser:
            return await call(browser, base)
    finally:
        await runner.cleanup()


def helper(tmp_path, monkeypatch, mode="ok"):
    log = tmp_path / "calls.json"
    path = tmp_path / "agentstack-protected-roots"
    path.write_text(FAKE)
    path.chmod(0o755)
    monkeypatch.setenv("ORRERY_PROTECTED_ROOTS_HELPER", str(path))
    monkeypatch.setenv("FAKE_CLI_LOG", str(log))
    monkeypatch.setenv("FAKE_CLI_MODE", mode)
    return log


def test_status_lists_the_ledger_and_stays_editable(monkeypatch, tmp_path):
    log = helper(tmp_path, monkeypatch)

    async def call(browser, base):
        async with browser.get(base + "/telemetry/protected-roots") as response:
            assert response.status == 200
            return await response.json()

    value = asyncio.run(serve(call, tmp_path))
    assert value["ok"] is True and value["available"] is True and value["editable"] is True
    assert value["state"] == "active"
    assert value["roots"] == [{"path": "/tmp/protected", "shared_id": None}]
    assert json.loads(log.read_text()) == ["status", "--json"]


def test_add_remove_and_check_pass_one_path_and_never_a_shell(monkeypatch, tmp_path):
    log = helper(tmp_path, monkeypatch)

    async def call(browser, base):
        answers = {}
        for action in ("add", "remove", "check"):
            async with browser.post(base + "/telemetry/protected-roots/" + action,
                                    json={"path": "/tmp/protected/sub"}) as response:
                answers[action] = (response.status, await response.json())
            answers[action + "-argv"] = json.loads(log.read_text())
        return answers

    answers = asyncio.run(serve(call, tmp_path))
    assert answers["add-argv"] == ["add", "/tmp/protected/sub", "--json"]
    assert answers["remove-argv"] == ["remove", "/tmp/protected/sub", "--json"]
    assert answers["check-argv"] == ["status", "--json", "--check-path", "/tmp/protected/sub"]
    assert answers["add"][0] == 200 and answers["add"][1]["normalized_path"] == "/tmp/protected"
    assert answers["check"][1]["match"] == "/tmp/protected"
    assert answers["check"][1]["reservation_key"] == "/tmp/protected/file.txt"


def test_a_missing_command_turns_editing_off_with_its_reason(monkeypatch, tmp_path):
    monkeypatch.setenv("ORRERY_PROTECTED_ROOTS_HELPER", str(tmp_path / "absent"))

    async def call(browser, base):
        async with browser.get(base + "/telemetry/protected-roots") as response:
            return await response.json()

    value = asyncio.run(serve(call, tmp_path))
    assert value == {"ok": True, "available": False, "editable": False,
                     "state": "unavailable", "reason": "telemetry_missing", "roots": []}


def test_an_invalid_ledger_turns_editing_off_and_keeps_the_command_words(monkeypatch, tmp_path):
    helper(tmp_path, monkeypatch, mode="invalid")

    async def call(browser, base):
        async with browser.get(base + "/telemetry/protected-roots") as response:
            return await response.json()

    value = asyncio.run(serve(call, tmp_path))
    assert value["ok"] is True and value["available"] is True and value["editable"] is False
    assert value["state"] == "invalid"
    assert value["reason"] == "PROTECTED_ROOTS_STATE_INVALID"
    assert value["message"] == "The ledger is invalid or migration is in progress."
    assert value["roots"] == []


def test_a_bad_body_is_refused_before_the_command_runs(monkeypatch, tmp_path):
    log = helper(tmp_path, monkeypatch)

    async def call(browser, base):
        results = []
        bodies = ({"path": ""}, {"path": "/tmp/x", "extra": 1},
                  {"folders": ["/tmp/x"]}, ["/tmp/x"])
        for body in bodies:
            async with browser.post(base + "/telemetry/protected-roots/add", json=body) as response:
                results.append(response.status)
        return results

    results = asyncio.run(serve(call, tmp_path))
    assert results == [400, 400, 400, 400]
    assert not log.exists()


def test_an_unreadable_answer_is_reported_not_guessed(monkeypatch, tmp_path):
    helper(tmp_path, monkeypatch, mode="garbage")

    async def call(browser, base):
        async with browser.get(base + "/telemetry/protected-roots") as response:
            return await response.json()

    value = asyncio.run(serve(call, tmp_path))
    assert value["editable"] is False and value["state"] == "invalid"
    assert value["message"] == "not json"


def test_the_real_ledger_command_from_the_telemetry_checkout(monkeypatch, tmp_path):
    root = os.environ.get("ORRERY_TEST_TELEMETRY_ROOT")
    if not root:
        pytest.skip("ORRERY_TEST_TELEMETRY_ROOT is not set")
    helper_path = Path(root) / "bin" / "agentstack-protected-roots"
    if not helper_path.is_file():
        pytest.skip("the pinned Telemetry checkout has no agentstack-protected-roots")
    if (Path(root) / "env.sh").exists():
        pytest.skip("the Telemetry root looks installed; a test must not source its env.sh")
    home = tmp_path / "agentstack-home"
    folder = tmp_path / "shared-notes"
    folder.mkdir()
    monkeypatch.setenv("ORRERY_PROTECTED_ROOTS_HELPER", str(helper_path))
    monkeypatch.setenv("AGENTSTACK_HOME", str(home))
    monkeypatch.delenv("AGENTSTACK_PYTHON", raising=False)

    async def call(browser, base):
        def path_of(value):
            return [entry["path"] for entry in value.get("roots", [])]

        async with browser.get(base + "/telemetry/protected-roots") as response:
            before = await response.json()
        async with browser.post(base + "/telemetry/protected-roots/add",
                                json={"path": str(folder)}) as response:
            added = await response.json()
        async with browser.get(base + "/telemetry/protected-roots") as response:
            listed = await response.json()
        async with browser.post(base + "/telemetry/protected-roots/check",
                                json={"path": str(folder / "note.md")}) as response:
            checked = await response.json()
        async with browser.post(base + "/telemetry/protected-roots/add",
                                json={"path": str(folder)}) as response:
            again = await response.json()
        async with browser.post(base + "/telemetry/protected-roots/remove",
                                json={"path": str(folder)}) as response:
            removed = await response.json()
        return before, added, listed, checked, again, removed

    before, added, listed, checked, again, removed = asyncio.run(serve(call, tmp_path))
    assert before["state"] == "unmigrated" and before["roots"] == []
    assert added["changed"] is True and added["state"] == "active"
    assert str(folder.resolve()) in [entry["path"] for entry in listed["roots"]]
    assert checked["match"] == str(folder.resolve())
    assert again["changed"] is False
    assert removed["changed"] is True and removed["roots"] == []
    assert (home / "protected-roots.json").is_file()
