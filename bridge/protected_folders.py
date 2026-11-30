"""Settings -> Protected folders: list and edit the reservation ledger.

The ledger belongs to Telemetry. This module does not read or write
``protected-roots.json``; it runs Telemetry's own
``agentstack-protected-roots`` command (a fixed path, an argv list, no shell)
and shows what it reports. That command is the only validating writer, so a
change made here is exactly the change an operator would make in a terminal,
and the next tool call reads it without restarting an agent.

The routes sit behind the backend's own-page and JSON-write middlewares; the
phone cannot reach them (the reader's route table is fixed).
"""
from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
import re

from aiohttp import web

HELPER_TIMEOUT = 20
MAX_BODY = 4096
MAX_OUTPUT = 256 * 1024
LOCK_KEY = web.AppKey("protected_folders_lock", asyncio.Lock)
HEADERS = {"Cache-Control": "no-store"}
ROUTE = "/telemetry/protected-roots"
CODE = re.compile(r"[A-Za-z_]{1,64}")
STATES = frozenset({"unmigrated", "active"})
PASSTHROUGH = ("input_path", "normalized_path", "changed", "warnings", "match", "reservation_key")


def helper_path() -> Path:
    override = os.environ.get("ORRERY_PROTECTED_ROOTS_HELPER")
    if override:
        return Path(override)
    home = os.environ.get("AGENTSTACK_HOME") or str(Path.home() / ".agentstack")
    return Path(home) / "bin" / "agentstack-protected-roots"


def reply(value: dict, status: int = 200) -> web.Response:
    return web.json_response(value, status=status, headers=HEADERS)


def failure(code: str, message: str = "", status: int = 200) -> web.Response:
    value: dict = {"ok": False, "error": code if CODE.fullmatch(code or "") else "unavailable"}
    if message:
        value["message"] = message
    return reply(value, status)


def unavailable() -> dict:
    """CLI absent: the list cannot be known, and editing stays off."""
    return {
        "ok": True,
        "available": False,
        "editable": False,
        "state": "unavailable",
        "reason": "telemetry_missing",
        "roots": [],
    }


def sanitized_roots(value) -> list[dict]:
    if not isinstance(value, list):
        return []
    return [
        {"path": entry["path"], "shared_id": entry.get("shared_id")}
        for entry in value
        if isinstance(entry, dict) and isinstance(entry.get("path"), str)
    ]


def view(payload: dict) -> dict:
    state = payload.get("state")
    value = {
        "ok": True,
        "available": True,
        "editable": state in STATES,
        "state": state if state in STATES else "invalid",
        "roots": sanitized_roots(payload.get("roots")),
    }
    for key in PASSTHROUGH:
        if key in payload:
            value[key] = payload[key]
    return value


async def run_helper(args: list[str]) -> tuple[int, dict | None, str]:
    helper = helper_path()
    if not helper.is_file() or not os.access(helper, os.X_OK):
        return 127, None, ""
    try:
        process = await asyncio.create_subprocess_exec(
            str(helper), *args,
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
    except (OSError, ValueError):
        return 127, None, ""
    try:
        out, err = await asyncio.wait_for(process.communicate(), HELPER_TIMEOUT)
    except asyncio.TimeoutError:
        process.kill()
        await process.wait()
        return 124, None, ""
    try:
        value = json.loads(out[:MAX_OUTPUT])
    except ValueError:
        return process.returncode or 1, None, err[:2000].decode("utf-8", "replace")
    return process.returncode or 0, value if isinstance(value, dict) else None, ""


def ledger_value(payload: dict | None, stderr: str) -> dict:
    """Turn one CLI answer into the panel's shape.

    A ledger error (exit 2) still learns the reason, so the panel can keep the
    edit fields off and print the command's own words.
    """
    if payload is not None and payload.get("ok") is True:
        return view(payload)
    if payload is not None and isinstance(payload.get("error"), dict):
        error = payload["error"]
        code_text = error.get("code")
        message = error.get("message")
        return {
            "ok": True,
            "available": True,
            "editable": False,
            "state": "invalid",
            "reason": code_text if isinstance(code_text, str) else "PROTECTED_ROOTS_STATE_INVALID",
            "message": message if isinstance(message, str) else "",
            "roots": [],
        }
    return {
        "ok": True,
        "available": True,
        "editable": False,
        "state": "invalid",
        "reason": "PROTECTED_ROOTS_STATE_INVALID",
        "message": stderr.strip() or "The command did not return a readable answer.",
        "roots": [],
    }


async def get_roots(request: web.Request) -> web.Response:
    async with request.app[LOCK_KEY]:
        code, payload, stderr = await run_helper(["status", "--json"])
    if code == 127:
        return reply(unavailable())
    return reply(ledger_value(payload, stderr))


async def post_change(request: web.Request) -> web.Response:
    action = request.match_info["action"]
    if action not in {"add", "remove", "check"}:
        return failure("change_invalid", status=404)
    data = await request.content.read(MAX_BODY + 1)
    try:
        change = json.loads(data) if len(data) <= MAX_BODY else None
    except ValueError:
        change = None
    path = change.get("path") if isinstance(change, dict) else None
    if (not isinstance(change, dict) or set(change) != {"path"}
            or not isinstance(path, str) or not path or len(path) > 4096):
        return failure("change_invalid", "Send one absolute folder path.", 400)
    args = (["status", "--json", "--check-path", path] if action == "check"
            else [action, path, "--json"])
    async with request.app[LOCK_KEY]:
        code, payload, stderr = await run_helper(args)
    if code == 127:
        return reply(unavailable())
    if payload is not None and payload.get("ok") is True:
        return reply(view(payload))
    if payload is not None and isinstance(payload.get("error"), dict):
        error = payload["error"]
        message = error.get("message")
        return failure(
            error.get("code") if isinstance(error.get("code"), str) else "unavailable",
            message if isinstance(message, str) else "",
        )
    return failure("unavailable", stderr.strip())


def install(app: web.Application) -> None:
    app[LOCK_KEY] = asyncio.Lock()
    app.router.add_get(ROUTE, get_roots)
    app.router.add_post(ROUTE + "/{action}", post_change)
