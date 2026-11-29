"""Verified Reader requests to the desktop's existing session action routes."""
from __future__ import annotations

import asyncio
import re
import secrets
import time

from aiohttp import ClientError, ClientTimeout

COMPUTER = ("off", "view", "control")
BROWSER = ("off", "temporary", "personal")
NAME = re.compile(r"[A-Za-z][A-Za-z0-9_-]{0,95}\Z")
TOKEN = re.compile(r"[0-9a-f]{32}\Z")
REF = {"mail_instance_id", "mail_agent_id"}
FIELDS = {
    "capability": set(),
    "view": {"name"},
    "exit": {"ticket"},
    "computer_use": {"ticket", "value"},
    "browser_mode": {"ticket", "value"},
}
CONVERSATION = ("history_session_id", "harness_kind", "parent_state", "project_key",
                "permission_managed_launch", "mail_instance_id", "mail_agent_id")
TARGET = (*CONVERSATION, "created", "running", "category", "program", "native_session_id")
TICKET_SECONDS = 120
WAIT_SECONDS = 30
WAIT_STEP = 1.5


class Refused(ValueError):
    pass


def _matches(pattern, value):
    return isinstance(value, str) and pattern.fullmatch(value) is not None


def valid(payload):
    action = payload.get("action")
    if not isinstance(action, str) or action not in FIELDS:
        return False
    fields = FIELDS[action] | {"action"}
    if action == "view" and REF & payload.keys():
        fields |= REF
        if (not _matches(TOKEN, payload.get("mail_instance_id"))
                or type(payload.get("mail_agent_id")) is not int or payload["mail_agent_id"] < 1):
            return False
    if set(payload) != fields:
        return False
    if action == "view":
        return _matches(NAME, payload["name"])
    if action == "capability":
        return True
    options = COMPUTER if action == "computer_use" else BROWSER if action == "browser_mode" else ()
    return _matches(TOKEN, payload["ticket"]) and (not options or payload["value"] in options)


def _text(value):
    return " ".join(value.split())[:500] if isinstance(value, str) else ""


def _unavailable_reason(detail):
    return _text(detail.get("reason") if isinstance(detail, dict) else detail)


def _setting(row, key):
    control = (row.get("permission_controls") or {}).get(key) or {}
    action = "restart" if row.get("running") is True else "resume"
    if key == "computer_use":
        value = control.get("value", row.get(key))
        value = value if value in COMPUTER else None
        options = COMPUTER
    else:
        raw = control.get("value", row.get(key))
        value = control.get("mode")
        value = value if value in BROWSER else "off" if raw is False else "on" if raw is True else None
        options = tuple(mode for mode in BROWSER if mode in (control.get("options") or ()))
    reason = _text(control.get("change_reason"))
    if control.get("can_change") is not True or control.get("action") != action or not options:
        reason = reason or "Permission information unavailable"
    unavailable = (control.get("unavailable") or {}) if key == "browser_use" else {}
    return dict(value=value, action=None if reason else action,
                reason=reason, observation=_text(control.get("observation_reason") or row.get(key + "_reason")),
                options=list(options) if not reason else [],
                unavailable={mode: _unavailable_reason(unavailable[mode]) for mode in BROWSER if mode in unavailable})


def _exitable(row, fresh):
    if row["name"].startswith(("warm-", "pending-")) or row.get("surface") == "codex-app":
        return False
    if fresh:
        return row.get("running") is True and row.get("retired") is not True
    return row.get("category") in {"agent", "finished"}


def _same(first, second, fields):
    return all(first.get(key) == second.get(key) for key in fields)


class SessionControls:
    def __init__(self, dashboard, enabled, *, fresh=False):
        self.dashboard = dashboard
        self.enabled = enabled
        self.fresh = fresh
        self.tickets = {}
        self.busy = set()

    def clear(self):
        self.tickets.clear()

    def _prune(self):
        now = time.monotonic()
        self.tickets = {key: row for key, row in self.tickets.items() if row[0] > now}

    async def _row(self, name, ref):
        answer = await self.dashboard("/api/agents", timeout=10)
        rows = [row for row in answer["agents"] if row.get("name") == name
                and all(row.get(key) == value for key, value in ref.items())]
        if len(rows) > 1:
            raise Refused("This session could not be uniquely verified")
        return rows[0] if rows else None

    async def _stop(self, original, ref, permission=None):
        name = original["name"]
        payload = {"session": name, **ref} if self.fresh else {"session": name}
        if permission:
            payload["history_session_id"] = permission["history_session_id"]
        await self._post("/api/exit", payload, timeout=35)
        deadline = time.monotonic() + WAIT_SECONDS
        while time.monotonic() < deadline:
            try:
                row = await asyncio.wait_for(self._row(name, ref), deadline - time.monotonic())
            except Refused:
                raise
            except (OSError, ClientError, TimeoutError, KeyError, ValueError):
                await asyncio.sleep(min(WAIT_STEP, max(0, deadline - time.monotonic())))
                continue
            if row and not _same(original, row, CONVERSATION):
                raise Refused("The conversation changed while waiting for Exit")
            if permission:
                if row and row.get("running") is False and (
                    row.get("category") in {"gone", "retired"}
                    or row.get("category") == "finished" and original.get("permission_managed_launch") is True
                ):
                    return row
            elif row is None or row.get("running") is False and row.get("category") != "finished":
                return row
            await asyncio.sleep(min(WAIT_STEP, max(0, deadline - time.monotonic())))
        raise Refused("Exit was requested. The roster did not confirm that the session stopped")

    async def _post(self, path, payload, *, timeout):
        try:
            result = await self.dashboard(path, payload, timeout=timeout)
        except (OSError, ClientError, TimeoutError, KeyError, ValueError):
            raise Refused("Telemetry did not return a result. Check the session before trying again") from None
        if result.get("ok") is not True:
            raise Refused(_text(result.get("error")) or "Telemetry refused the action")
        return result

    async def _change(self, row, ref, action, value):
        key = "browser_use" if action == "browser_mode" else action
        setting = _setting(row, key)
        permission_action = setting["action"]
        if setting["reason"] or value not in setting["options"] or value == setting["value"]:
            raise Refused(setting["reason"] or "This setting is no longer available")
        history = row.get("history_session_id")
        if not history or row.get("history_binding") != "bound" or self.fresh:
            raise Refused("No verified conversation")
        permission = {"history_session_id": history, action: value}
        adopt = row.get("permission_managed_launch") is True
        if adopt:
            permission["adopt"] = True
        jump = {"session": row["name"], "open": False, "open_terminal": False, "permission": permission}
        checked = await self._post("/api/jump", {**jump, "check_only": True}, timeout=20)
        if checked.get("action") != "validated":
            raise Refused("Telemetry did not validate the permission change")
        if not self.enabled():
            raise Refused("Send from phone is off")
        if permission_action == "restart":
            stopped = await self._stop(row, ref, permission)
            stopped_setting = _setting(stopped, key)
            if stopped_setting["action"] != "resume" or value not in stopped_setting["options"]:
                raise Refused("Session stopped. " + (stopped_setting["reason"] or "This setting is no longer available"))
        try:
            result = await self._post("/api/jump", jump, timeout=60)
        except Refused as error:
            if permission_action == "restart":
                raise Refused(f"Session stopped. Resume result: {error}") from None
            raise
        if result.get("action") != "resumed" or result.get("tools_changed") is not True:
            raise Refused("Telemetry did not confirm the new permissions")
        return dict(ok=True, result="restarted" if permission_action == "restart" else "resumed",
                    warning=_text(result.get("warning")))

    async def request(self, payload, scope):
        if not valid(payload):
            return dict(ok=False, error="Invalid session controls request")
        if not self.enabled():
            return dict(ok=False, error="Send from phone is off")
        action = payload["action"]
        if action == "capability":
            return dict(ok=True, available=True)
        self._prune()
        try:
            if action == "view":
                name = payload["name"]
                ref = {key: payload[key] for key in REF if key in payload}
                if self.fresh and not ref:
                    raise Refused("This session does not have a verified Mail identity")
                row = await self._row(name, ref)
                if not row:
                    raise Refused("This session could not be verified")
                if not self.enabled():
                    raise Refused("Send from phone is off")
                desktop = {key: _setting(row, key) for key in ("computer_use", "browser_use")}
                can_exit = _exitable(row, self.fresh)
                ticket = None
                if can_exit or any(setting["action"] for setting in desktop.values()):
                    if len(self.tickets) >= 64:
                        del self.tickets[next(iter(self.tickets))]
                    ticket = secrets.token_hex(16)
                    self.tickets[ticket] = (time.monotonic() + TICKET_SECONDS, scope, row, ref)
                return dict(ok=True, controls=desktop, can_exit=can_exit, ticket=ticket,
                            managed_launch=row.get("permission_managed_launch") is True)
            ticket = payload["ticket"]
            issued = self.tickets.get(ticket)
            if issued is None or issued[1] != scope:
                raise Refused("These controls expired. Refresh to continue")
            _, _, original, ref = self.tickets.pop(ticket)
            name = original["name"]
            if name in self.busy:
                raise Refused("A session action is already running")
            self.busy.add(name)
            try:
                current = await self._row(name, ref)
                if not current or not _same(original, current, TARGET):
                    raise Refused("The session changed. Refresh to continue")
                if not self.enabled():
                    raise Refused("Send from phone is off")
                if action == "exit":
                    if not _exitable(current, self.fresh):
                        raise Refused("Exit is unavailable for this session")
                    await self._stop(current, ref)
                    return dict(ok=True, result="exited")
                key = "browser_use" if action == "browser_mode" else action
                if _setting(original, key) != _setting(current, key):
                    raise Refused("The permission changed. Refresh to continue")
                return await self._change(current, ref, action, payload["value"])
            finally:
                self.busy.discard(name)
        except Refused as error:
            return dict(ok=False, error=str(error))
        except (OSError, ClientError, TimeoutError, KeyError, TypeError, ValueError):
            return dict(ok=False, error="Could not verify the session in Telemetry")


async def dashboard_request(session, origin, audit, path, payload=None, *, timeout):
    """The same dashboard routes used by Cockpit's permission and Exit actions."""
    exit_request = path == "/api/exit"
    recipient = (payload.get("session") or payload.get("mail_agent_id")) if exit_request else None
    options = dict(timeout=ClientTimeout(total=timeout), allow_redirects=False)
    if payload is not None:
        options["json"] = payload
    try:
        async with session.request("GET" if payload is None else "POST", origin + path, **options) as response:
            value = await response.json()
            if (not isinstance(value, dict) or 300 <= response.status < 400
                    or not response.ok and (payload is None or value.get("ok") is True)):
                raise ValueError("Invalid Telemetry response")
            if exit_request:
                accepted = response.ok and value.get("ok") is True
                audit("exit", recipient, "accepted" if accepted else "refused", None if accepted else _text(value.get("error")))
            return value
    except (OSError, ClientError, TimeoutError, ValueError):
        if exit_request:
            audit("exit", recipient, "unknown", "dashboard-response-unavailable")
        raise
