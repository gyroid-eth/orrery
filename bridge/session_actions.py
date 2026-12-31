"""One Cockpit coordinator for desktop and authenticated phone session actions."""
from __future__ import annotations

import asyncio
from collections import Counter
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import stat
import re
import secrets
import time
from urllib.parse import quote

from aiohttp import ClientConnectorError, ClientError, ClientTimeout, web

import past_conversations
from conversation_readers import HistoryUnavailable

APPROVAL = ("workspace-write", "auto-review", "danger-full-access")
COMPUTER = ("off", "view", "control")
BROWSER = ("off", "temporary", "personal", "ego")
PERSONAL_BROWSERS = ("chrome", "brave", "edge")
NAME = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}\Z")
REVISION = re.compile(r"[0-9a-f]{64}\Z")
INSTANCE = re.compile(r"[0-9a-f]{32}\Z")
MAIL_INSTANCE = re.compile(r"(?:[0-9a-f]{32}|[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})\Z")
REF = {"mail_instance_id", "mail_agent_id"}
CONVERSATION = ("history_session_id", "harness_kind", "parent_state", "project_key",
                "permission_managed_launch", "mail_instance_id", "mail_agent_id")
TARGET = (*CONVERSATION, "created", "running", "category", "program", "session_action_revision",
          "computer_use", "browser_use", "browser_mode", "permission_batch", "approval_mode")
STOP_UNCONFIRMED = ("Exit was sent, but the stop could not be confirmed. "
                    "The agent may already be stopped. If it is, use Resume to continue.")
WAIT_SECONDS = 30
WAIT_STEP = 1.5
SETTLE_SECONDS = 15  # Telemetry may repeat an early answer about a stopped agent for 10 seconds.
BOOKED = "booked"
STOP_NOW = ("working", "waiting")
ROOM = 0.8  # A reopened conversation leaves this much of the new model's window for new work.
LAUNCH_PROOF_API = 60
EGO_PERMISSION_API = 84
EGO_UPDATE = "Update Telemetry to API 84 or later to switch to ego lite"


def _offer(reply):
    """What another Exit can stop at once, and what this one has just stopped."""
    return {key: reply[key] for key in ("stop_now", "interrupted") if reply.get(key) in STOP_NOW}


class Refused(ValueError):
    def __init__(self, message, *, stage="check", stopped=False, pending=False, waiting=None):
        super().__init__(message)
        self.waiting = waiting  # An approval or question is open: what another Exit would stop, if anything.
        self.stage, self.stopped, self.pending = stage, stopped, pending
        self.launch_before = None


class Revoked(Refused):
    pass


class EffortRateLimited(Refused):
    def __init__(self, reason, retry_after):
        super().__init__(reason, stage="effort")
        self.retry_after = retry_after


def mail_instance_key(value):
    # The phone strips UUID separators. Never repair malformed roster IDs.
    return value.replace("-", "") if isinstance(value, str) and MAIL_INSTANCE.fullmatch(value) else value


def same(first, second, fields=None):
    for key in second if fields is None else fields:
        a, b = first.get(key), second.get(key)
        if key == "mail_instance_id":
            a, b = mail_instance_key(a), mail_instance_key(b)
        if a != b or (key == "mail_agent_id" and type(a) is not type(b)):
            return False
    return True


def message(value):
    return " ".join(value.split())[:500] if isinstance(value, str) else ""


SWITCH = {"provider", "harness", "model", "effort", "url_index", "url_key", "dsh_approval_mode"}
EFFORT = re.compile(r"[a-z][a-z0-9_-]{0,31}\Z")


RECONFIGURE_API = 86
PROOF = re.compile(r"[A-Za-z0-9_-]{16,256}\Z")
RECONFIG_FIELDS = {"model", "effort", "access", "browser_mode", "computer_use",
                   "browser_auth", "browser_profile", "personal_browser"}


def valid_reconfigure(value, *, mobile=False):
    if not isinstance(value, dict) or type(value.get("check_only")) is not bool:
        return False
    required = {"reconfigure", "check_only"}
    if not value["check_only"]:
        required.add("review")
        if not isinstance(value.get("review"), str) or not PROOF.fullmatch(value["review"]):
            return False
    changes = value.get("reconfigure")
    if (set(value) != required or not isinstance(changes, dict) or not changes
            or set(changes) - RECONFIG_FIELDS or not all(
                isinstance(v, str) and v.strip() == v and 0 < len(v) <= 256 and v.isprintable()
                for v in changes.values())):
        return False
    if changes.get("browser_mode") == "ego":
        if changes.get("browser_auth") not in ("login", "public"):
            return False
        # The phone catalog has no IDs. Telemetry resolves a unique profile before review.
        if ("browser_profile" in changes or not mobile) and not re.fullmatch(
                r"""[^,"'\\\x00-\x1f]{1,64}""", changes.get("browser_profile", "")):
            return False
    elif "browser_profile" in changes or "browser_auth" in changes:
        return False
    return (changes.get("access", "normal") in ("normal", "auto-review", "full")
            and changes.get("computer_use", "off") in COMPUTER
            and changes.get("browser_mode", "off") in BROWSER
            and ("effort" not in changes or bool(EFFORT.fullmatch(changes["effort"])))
            and ("personal_browser" not in changes or changes.get("browser_mode") == "personal"
                 and changes["personal_browser"] in PERSONAL_BROWSERS))


def reconfigure_target(row, changes):
    capability = row.get("reconfigure_v1") or {}
    running = row.get("running")
    if (not isinstance(capability, dict) or capability.get("enabled") is not True
            or row.get("parent_state") != "top" or row.get("parent_agent")
            or row.get("surface") == "codex-app" or row.get("permission_managed_launch")
            or row.get("peer") or row.get("remote")
            or row.get("history_binding") != "bound" or not row.get("history_session_id")
            or row.get("permission_resume_supported") is not True
            or row.get("harness_kind") not in {"claude", "codex", "antigravity", "dsh", "hermes"}
            or type(running) is not bool or (running and not start(row))
            or (row["category"] != "agent" or row.get("act_state") != "wait"
                if running else row["category"] not in {"gone", "retired"})):
        raise Refused("A verified, idle standalone conversation is required")
    controls = capability.get("controls", {})
    for key in ("access", "computer_use", "browser_mode"):
        if key not in changes:
            continue
        control = controls.get(key) or {}
        if (control.get("can_change") is not True or not control.get("value")
                or changes[key] not in control.get("options", [])
                or changes[key] in (control.get("unavailable") or {})
                or key == "access" and (row["harness_kind"] == "dsh" and not running
                                        or row["harness_kind"] != "dsh" and changes[key] == "auto-review")):
            raise Refused("This permission is unavailable")
    return "restart" if running else "resume"


def valid_action(action, value):
    if action in {"exit", "resume"}:
        return value is None
    if action == "effort":
        return value is None or (isinstance(value, str) and EFFORT.fullmatch(value) is not None)
    if action == "speed":
        return value in ("standard", "fast")
    if action == "switch":
        return (isinstance(value, dict) and set(value) <= SWITCH | {"message", "check_only", "seen"}
                and all(isinstance(value.get(key), str) and value[key] for key in ("provider", "model"))
                and all(isinstance(value.get(key, ""), str) for key in ("message", "seen")) and type(value.get("check_only", False)) is bool)
    if action == "approval_mode":
        return value in APPROVAL
    if action == "computer_use":
        return value in COMPUTER
    if action == "browser_mode":
        return value in BROWSER
    if action == "permissions":
        return (isinstance(value, dict) and set(value) == {"computer_use", "browser_mode"}
                and value["computer_use"] in COMPUTER and value["browser_mode"] in BROWSER)
    return action == "browser_use" and type(value) is bool


def permission_key(action):
    return "browser_use" if action.startswith("browser_") else action


def setting(row, key, *, legacy_api=0):
    control = (row.get("permission_controls") or {}).get(key) or {}
    effect = "restart" if row.get("running") is True else "resume"
    raw = control.get("value", row.get(key))
    if key == "approval_mode":
        value = raw if raw in APPROVAL else None
        offered = control.get("options")
        options = tuple(mode for mode in APPROVAL if mode in offered) if isinstance(offered, list) else ()
    elif key == "computer_use":
        value = raw if raw in COMPUTER else None
        offered = control.get("options")
        options = tuple(mode for mode in COMPUTER if mode in offered) if isinstance(offered, list) else COMPUTER
    else:
        value = control.get("mode")
        if value is None:
            value = row.get("browser_mode")
        value = value if value in BROWSER else "off" if raw is False else "on" if raw is True else None
        options = tuple(mode for mode in BROWSER if mode in (control.get("options") or ()))
    reason = ""
    if key == "approval_mode" and (not control or value is None or row.get("approval_mode") != value
                                     or row.get("harness_kind") != "dsh"):
        reason = "Native approval mode unavailable"
    elif control:
        if control.get("can_change") is not True or control.get("action") != effect or not options:
            reason = control.get("change_reason") or "Permission information unavailable"
    elif legacy_api >= 45 and legacy_api < 54:
        # Older Telemetry exposes capability on the row rather than as structured choices.
        if legacy_api >= 46 and row.get("permission_resume_supported") is False:
            reason = row.get("permission_resume_reason") or "Permission changes are unavailable"
        elif row.get("history_binding") != "bound":
            reason = "No verified conversation"
        elif (effect == "restart" and row.get("category") != "agent"
              or effect == "resume" and (row.get("category") not in {"gone", "retired"}
                                         or row.get("resume_capability") not in {"ready", "verification_required"})):
            reason = "Conversation cannot be resumed"
    else:
        reason = "Permission information unavailable"
    unavailable = control.get("unavailable") or {}
    modes = BROWSER if key == "browser_use" else COMPUTER
    return dict(value=value, raw=raw, effect=None if reason else effect, reason=message(reason),
                observation=message(control.get("observation_reason") or row.get(key + "_reason")),
                options=list(options) if not reason else [],
                unavailable={mode: message(detail.get("reason") if isinstance(detail, dict) else detail)
                             for mode, detail in unavailable.items() if mode in modes})


def start(row):
    revision = row.get("session_action_revision")
    return revision if isinstance(revision, str) and REVISION.fullmatch(revision) else None


def exitable(row):
    if row["name"].startswith(("warm-", "pending-")) or row.get("surface") == "codex-app":
        return False
    return row.get("category") in {"agent", "finished"}


def resume_control(row):
    category = row.get("category")
    if row.get("running") is not False or category not in {"gone", "retired", "finished"}:
        return False, ""
    if row.get("resume_capability") not in {"ready", "verification_required"}:
        return False, "Resume is unavailable for this conversation"
    history = row.get("history_session_id")
    if row.get("history_binding") != "bound" or not isinstance(history, str) or not history.strip():
        return False, "The conversation could not be verified"
    if category == "finished":
        if str(row.get("program") or "").startswith("antigravity"):
            return False, "Exit the remaining Antigravity terminal before resuming"
        if not start(row):
            return False, "The stopped terminal could not be verified"
    return True, ""


def _write_fields(revision):
    return {"expected_start": revision} if revision is not None else {}


def action_outcome_pending(status, result, *, path):
    if (status == 408 or status >= 500 or 300 <= status < 400
            or result.get("resume_confirmation_pending") is True
            or result.get("execution") == "unknown"):
        return True
    if 200 <= status < 300:
        if type(result.get("ok")) is not bool:
            return True
        if path == "/api/exit":
            actions = result.get("actions")
            return (result.get("ok") is not True or result.get("stopped") is not True
                    or isinstance(actions, list) and "exit-sent" in actions)
    if path == "/api/exit" and status == 400:
        # Older Telemetry reports unconfirmed command delivery as a plain error.
        error = message(result.get("error"))
        return (error.startswith("Cannot confirm /exit in the agent input.")
                or error in {"unknown", "delivery_unknown"})
    return False


class SessionActions:
    def __init__(self, dashboard, *, announce_restart=None, on_session_change=None,
                 audit=None):
        self.dashboard = dashboard
        self.announce_restart = announce_restart
        self.on_session_change = on_session_change
        self.audit = audit
        self.active = {}
        self._forwarded_changes = Counter()
        self.restart_ids = {}
        self.recent = {}
        self.switching = {}
        self.reviews = {}
        self.unconfirmed = {}

    def progress(self):
        now = time.monotonic()
        self.recent = {name:item for name,item in self.recent.items() if item[0] > now}
        return dict(active=dict(self.active), outcomes={name:item[1] for name,item in self.recent.items()},
                    **({"switching": dict(self.switching)} if self.switching else {}))

    def changing_sessions(self):
        return self.active.keys() | self._forwarded_changes.keys()

    def _notify_session_change(self, name, **outcome):
        if self.on_session_change is not None:
            return self.on_session_change(name, **outcome)

    @contextmanager
    def track_forwarded_change(self, name):
        self._forwarded_changes[name] += 1
        before = None
        pending = False

        def mark_pending():
            nonlocal pending
            pending = True

        try:
            before = self._notify_session_change(name)
            yield mark_pending
        except asyncio.CancelledError:
            mark_pending()
            raise
        finally:
            self._forwarded_changes[name] -= 1
            if not self._forwarded_changes[name]:
                del self._forwarded_changes[name]
            self._notify_session_change(name, before=before, pending=pending)

    async def _announce(self, name, operation, state, result=None):
        if self.announce_restart is not None:
            await self.announce_restart(dict(type="session-action-restart", session=name,
                                             operation=operation, state=state, result=result))

    async def row(self, name, ref=None, *, live=False):
        # Only this agent's row. Older Telemetry ignores the name and returns everyone.
        one = "/api/agents?name=" + quote(name, safe="")
        if live:
            try:
                answer = await self.dashboard("/api/agents?scope=live", timeout=12)
                if not isinstance(answer, dict) or not isinstance(answer.get("agents"), list):
                    raise ValueError("Invalid roster")
            except (ClientError, ValueError, TypeError, KeyError, AttributeError):
                answer = await self.dashboard(one, timeout=12)
        else:
            answer = await self.dashboard(one, timeout=12)
        candidates = [row for row in answer["agents"] if row.get("name") == name]
        if len(candidates) > 1:
            raise Refused("This session could not be uniquely verified")
        row = candidates[0] if candidates else None
        return row if row and (not ref or same(row, ref)) else None

    async def _require_row(self, name, ref, *, live=False):
        for retry in (False, True):
            try:
                row = await self.row(name, ref, live=live)
                if row is None and live:
                    row = await self.row(name, ref)
                if row:
                    return row
                problem = "The session could not be found in Telemetry"
            except Refused:
                raise
            except (OSError, ClientError, TimeoutError, KeyError, ValueError):
                problem = "Could not verify the session in Telemetry"
            if not retry:
                await asyncio.sleep(0.3)
        raise Refused(problem)

    async def _write(self, authorized, path, payload, *, stage, timeout=60):
        if not authorized():
            raise Revoked("Send from phone was turned off", stage=stage)
        try:
            result = await self.dashboard(path, payload, timeout=timeout)
        except Refused as error:
            error.stage = stage
            raise
        except (OSError, ClientError, TimeoutError, KeyError, ValueError) as error:
            raise Refused("Telemetry did not return a result. Check the session before trying again",
                          stage=stage, pending=not isinstance(error, ClientConnectorError)
                          and payload.get("check_only") is not True) from None
        if result.get("ok") is not True:
            raise Refused(message(result.get("error")) or "Telemetry refused the action", stage=stage, stopped=result.get("stopped") is True,
                          pending=payload.get("check_only") is not True
                          and result.get("resume_confirmation_pending") is True,
                          waiting={"error_code": "exit_waiting", **_offer(result)}
                          if result.get("error_code") == "exit_waiting" else None)
        return result

    async def _wait_stopped(self, original, ref, permission):
        deadline = time.monotonic() + WAIT_SECONDS
        while (remaining := deadline - time.monotonic()) > 0:
            try:
                row = await asyncio.wait_for(self.row(original["name"], ref, live=not permission), remaining)
                if row is None and not permission:
                    # Live scope omits legacy finished terminals. Confirm the
                    # disappearance before treating an Exit as complete.
                    row = await asyncio.wait_for(self.row(original["name"], ref),
                                                 max(0, deadline - time.monotonic()))
            except Refused:
                raise
            except (OSError, ClientError, TimeoutError, KeyError, ValueError):
                await asyncio.sleep(min(WAIT_STEP, max(0, deadline - time.monotonic())))
                continue
            if row and ((permission and not same(original, row, CONVERSATION))
                        or (row.get("running") is True and start(row) and start(row) != start(original))):
                raise Refused("The session changed while waiting for Exit", stage="wait")
            if permission:
                if row and row.get("running") is False and (
                    row.get("category") in {"gone", "retired"}
                    or row.get("category") == "finished" and original.get("permission_managed_launch") is True
                ):
                    if row.get("category") == "finished" and start(original) and (
                        not original.get("session_action_pane")
                        or original["session_action_pane"] != row.get("session_action_pane")
                    ):
                        raise Refused("The stopped terminal changed", stage="wait")
                    return row
            # An idle row is a terminal that still closes after its agent was retired.
            elif row is None or row.get("running") is False and row.get("category") not in {"finished", "idle"}:
                return row
            await asyncio.sleep(min(WAIT_STEP, max(0, deadline - time.monotonic())))
        raise Refused(STOP_UNCONFIRMED, stage="wait", pending=True)

    async def _stop(self, original, ref, authorized, *, history=None, permission=False, wait=True, interrupt=True, after_turn=False, stop_now=None):
        payload = {"session": original["name"], **_write_fields(start(original)), **({} if interrupt else {"interrupt": False})}
        if history is not None:
            payload["history_session_id"] = history
        if after_turn:
            payload["after_turn"] = True
            if stop_now:
                payload["stop_now"] = stop_now
        reply = await self._write(authorized, "/api/exit", payload, stage="exit")
        if after_turn and reply.get("booked") is True:
            # Telemetry closes it when the present turn ends. Nothing to wait for here.
            if self.audit is not None:
                self.audit("exit", original["name"], "accepted", "after-turn")
            return {"result": BOOKED, "booked": True, "stopped": False, **_offer(reply)}
        if self.audit is not None:
            self.audit("exit", original["name"], "accepted" if wait else "sent", None)
        if wait:
            gone = await self._wait_stopped(original, ref, permission)
            if not after_turn:
                return gone
        return _offer(reply)

    async def _requires_launch_proof(self, version=None):
        if version is None:
            version = await self.dashboard("/api/version", timeout=5)
        return version.get("api", 0) >= LAUNCH_PROOF_API and version.get("session_action_revision") is True

    def _reconcile_restart(self, name, row):
        pending = self.unconfirmed.get(name)
        if pending is None:
            return
        sid, revision, deadline = pending
        # Only a fresh bound row can clear uncertainty. A stopped row can be
        # the gap between Exit and Resume, so expiry alone is never evidence.
        current = start(row)
        bound = (row.get("history_binding") == "bound" and row.get("history_session_id")
                 and not row.get("remote") and not row.get("peer")
                 and not row.get("resume_confirmation_pending")
                 and not row.get("resume_in_progress_at") and not row.get("tools_change_generation"))
        live = row.get("running") is True and row.get("category") == "agent" and current
        stopped = (row.get("running") is False and row.get("category") in {"gone", "retired"}
                   and row.get("resume_capability") == "ready" and not current)
        changed = live and current != revision
        settled = (time.monotonic() >= deadline and row.get("permission_resume_supported") is True
                   and (stopped or (live and row.get("act_state") == "wait")))
        if bound and (changed or (settled and row["history_session_id"] == sid)):
            del self.unconfirmed[name]
            return
        raise Refused("Checking the previous restart…", stage="resume", pending=True)

    async def _reconfigure(self, row, authorized, value, expected, api, scope):
        if (api < RECONFIGURE_API or not valid_reconfigure(value, mobile=scope is not None) or not expected
                or (row.get("running") and "session_action_revision" not in expected)
                or not {"history_session_id", "running",
                        "parent_state", "harness_kind"} <= expected.keys()):
            raise Refused("Refresh the original conversation")
        changes = value["reconfigure"]
        action = reconfigure_target(row, changes)
        name, sid = row["name"], row["history_session_id"]
        version = await self.dashboard("/api/version", timeout=5)
        if (version.get("api", 0) < RECONFIGURE_API or version.get("runtime_mode", "legacy") != "legacy"
                or version.get("reconfigure_v1") is not True):
            raise Refused("Update ORRERY on the target computer first")
        permission = {"history_session_id": sid, "reconfigure": changes}
        jump = {"session": name, "runtime_mode": "legacy", "open": False,
                "check_only": value["check_only"], "permission": permission,
                "expected_start": start(row) if row["running"] else "stopped"}
        # Never expose the upstream review, operation or stop proof to the webview.
        # Telemetry independently authenticates the operator at reservation time.
        now = time.monotonic()
        self.reviews = {key: item for key, item in self.reviews.items() if item[0] > now}
        if value["check_only"]:
            checked = await self._write(authorized, "/api/jump", jump, stage="check")
            review = checked.get("review")
            expands = checked.get("expands")
            ttl = checked.get("expires_in")
            if (checked.get("action") != action or not isinstance(review, str)
                    or not PROOF.fullmatch(review) or type(ttl) is not int or not 0 < ttl <= 90
                    or not isinstance(expands, list) or not all(isinstance(k, str) for k in expands)
                    or not all(isinstance(checked.get(k), dict) for k in ("before", "after"))):
                raise Refused("Telemetry did not verify the changes")
            key = secrets.token_hex(24)
            self.reviews[name] = (now + ttl, key, review, row, changes, scope)
            return dict(ok=True, review=key, expires_in=ttl, action=action, expands=expands, **{
                k: {field: v for field, v in checked[k].items()
                    if field in RECONFIG_FIELDS and isinstance(v, str)
                    and (scope is None or field != "browser_profile")} for k in ("before", "after")})
        saved = self.reviews.pop(name, None)
        if (not saved or saved[5] != scope or saved[1] != value["review"] or saved[4] != changes
                or not same(saved[3], row, (*TARGET, "model_id", "effort", "reconfigure_v1"))):
            raise Refused("Review expired or conversation changed. Check again")
        permission = {**permission, "review": saved[2]}
        jump = {**jump, "permission": permission}
        # Fence cancellations as well as lost network responses. No automatic replay.
        # A review can be almost expired at submission. Allow an in-flight
        # launch its own reconciliation window, also on task cancellation.
        self.unconfirmed[name] = (sid, start(row), time.monotonic() + 90)
        try:
            result = await self._write(authorized, "/api/jump", jump,
                                       stage="check" if row["running"] else "resume")
            if row["running"]:
                operation = result.get("operation")
                if not isinstance(operation, str) or not PROOF.fullmatch(operation):
                    raise Refused("Restart was not reserved", pending=True)
                current = await self._require_row(name, None)
                if not same(row, current, TARGET) or reconfigure_target(current, changes) != "restart":
                    raise Refused("The agent changed before Exit")
                self.active[name] = "restarting"
                marker = self.restart_ids[name] = secrets.token_hex(12)
                await self._announce(name, marker, "starting")
                stopped = await self._write(authorized, "/api/exit", {
                    "session": name, "expected_start": start(row), "history_session_id": sid,
                    "operation": operation, "interrupt": False}, stage="exit")
                proof = stopped.get("stop_proof")
                if not isinstance(proof, str) or not PROOF.fullmatch(proof):
                    raise Refused(STOP_UNCONFIRMED, stage="wait", pending=True)
                result = await self._write(authorized, "/api/jump", {
                    **jump, "permission": {**permission, "operation": operation, "stop_proof": proof}},
                    stage="resume")
            if result.get("action") != "resumed":
                raise Refused("Restart not confirmed", stage="resume", pending=True)
        except Refused as error:
            if error.pending:
                self.unconfirmed[name] = (sid, start(row), time.monotonic() + 90)
            else:
                self.unconfirmed.pop(name, None)
            if error.stage == "resume" and not error.pending:
                error.stopped = True
            raise
        self.unconfirmed.pop(name, None)
        return dict(ok=True, result="restarted" if row["running"] else "resumed",
                    warning=message(result.get("warning")))

    async def _change(self, row, ref, authorized, changes, api, personal_browser=None, confirmed=False, ego=None):
        effect = "restart" if row.get("running") is True else "resume"
        # A same-value change is a restart with the current permissions, not an error.
        use_browser_preflight = (personal_browser is not None or (
            api >= 72 and changes.get("browser_mode") == "personal" and row.get("browser_mode") == "personal"))
        for action, value in changes.items():
            current = setting(row, permission_key(action), legacy_api=api)
            check_browser = use_browser_preflight and action == "browser_mode"
            if not check_browser and value in (current.get("unavailable") or {}):
                raise Refused(current["unavailable"][value])
            invalid = (action in {"computer_use", "browser_mode", "approval_mode"} and not check_browser and value not in current["options"]
                       or action == "browser_use" and api >= 54)
            if current["reason"] or invalid:
                raise Refused(current["reason"] or "This setting is no longer available")
        combined = len(changes) > 1
        if combined and row.get("permission_batch") is not True:
            raise Refused("Telemetry does not support changing both permissions together")
        history = row.get("history_session_id")
        if not history or row.get("history_binding") != "bound":
            raise Refused("No verified conversation")
        permission = {"history_session_id": history, **changes}
        version = None
        if changes.get("browser_mode") == "ego" and (ego or row.get("browser_mode") != "ego"):
            version = await self.dashboard("/api/version", timeout=5)
            if version.get("api", 0) < EGO_PERMISSION_API:
                raise Refused(EGO_UPDATE)
            if not ego:
                raise Refused("Choose No sign-in or Sign in for ego lite")
            permission.update(ego)
        approval = "approval_mode" in changes
        if approval:
            if effect != "restart" or not start(row) or row.get("approval_mode") == changes["approval_mode"]:
                raise Refused("Choose a different approval mode for a verified running session")
            permission["previous_approval"] = row["approval_mode"]
            if confirmed is True:
                permission["confirmed"] = True
        if personal_browser:
            permission["personal_browser"] = personal_browser
        if row.get("permission_managed_launch") is True:
            permission["adopt"] = True
        jump = {"session": row["name"], "open": False, "open_terminal": False, "permission": permission}
        proof_required = start(row) is not None or await self._requires_launch_proof(version)
        initial_start = start(row) if row["category"] != "gone" and row["category"] != "retired" else "stopped"
        if proof_required and initial_start is None:
            raise Refused("This launch could not be verified")
        checked_restart = api >= 46 or proof_required or combined
        stopped = row
        if effect == "restart" and checked_restart:
            checked = await self._write(authorized, "/api/jump",
                                        {**jump, "check_only": True, **_write_fields(initial_start)},
                                        stage="check")
            if checked.get("action") != "validated":
                raise Refused("Telemetry did not validate the permission change")
            if approval:
                ticket = checked.get("review")
                if not isinstance(ticket, str) or not REVISION.fullmatch(ticket):
                    raise Refused("Telemetry did not verify the approval change")
                permission["review"] = ticket
        if effect == "restart":
            name = row["name"]
            self.active[name] = "restarting"
            operation = self.restart_ids[name] = secrets.token_hex(12)
            # Queue the announcement on the desktop socket before Exit can
            # trigger any pane/session close frames on that same socket.
            await self._announce(name, operation, "starting")
            stopped = await self._stop(row, ref, authorized, history=history if checked_restart else None, permission=True)
            # The agent is retired before its clean-up has saved what a resume needs. Until then
            # Telemetry answers that it cannot be resumed, so read the row again before refusing.
            settled = time.monotonic() + SETTLE_SECONDS
            while (authorized() and time.monotonic() < settled
                   and any(setting(stopped, permission_key(action), legacy_api=api)["effect"] != "resume" for action in changes)):
                await asyncio.sleep(WAIT_STEP)
                stopped = await self._wait_stopped(row, ref, True)
            if not authorized():
                raise Refused("Resume skipped because Send from phone was turned off",
                              stage="resume", stopped=True)
            for action, value in changes.items():
                stopped_setting = setting(stopped, permission_key(action), legacy_api=api)
                if stopped_setting["effect"] != "resume" or (
                    action in {"computer_use", "browser_mode", "approval_mode"}
                    and not (action == "browser_mode" and use_browser_preflight)
                    and value not in stopped_setting["options"]
                ):
                    raise Refused(stopped_setting["reason"] or "This setting is no longer available",
                                  stage="resume", stopped=True)
            if combined and stopped.get("permission_batch") is not True:
                raise Refused("Telemetry no longer supports changing both permissions together",
                              stage="resume", stopped=True)
            initial_start = start(stopped) if stopped["category"] == "finished" else "stopped"
        if proof_required and initial_start is None:
            raise Refused("The stopped launch could not be verified", stage="resume", stopped=effect == "restart")
        self.active[row["name"]] = "restarting" if effect == "restart" else "resuming"
        try:
            result = await self._write(authorized, "/api/jump", {**jump, **_write_fields(initial_start)}
                                       if proof_required else jump, stage="resume")
        except Revoked:
            if effect == "restart":
                raise Refused("Resume skipped because Send from phone was turned off",
                              stage="resume", stopped=True) from None
            raise
        except Refused as error:
            error.stopped = effect == "restart"
            error.launch_before = (start(stopped), False)
            raise
        if result.get("action") != "resumed" or result.get("tools_changed") is not True:
            raise Refused("Telemetry did not confirm the new permissions", stage="resume",
                          stopped=effect == "restart")
        return dict(ok=True, result="restarted" if effect == "restart" else "resumed", warning=message(result.get("warning")))

    async def _switch(self, row, value, authorized):
        """Close the agent and continue it under the same name on another provider."""
        name, history = row["name"], row.get("history_session_id")
        if not history or row.get("history_binding") != "bound":
            raise Refused("No verified conversation")
        launch = {"session": name, "history_session_id": history, **{key: value[key] for key in SWITCH & set(value)}}
        checked = await self._write(authorized, "/api/switch", {**launch, "check_only": True, "held": row.get("model_id")}, stage="check")
        used, size = row.get("ctx_used"), row.get("ctx_window_tokens") or checked["held"]  # Not known: only part of it goes along.
        whole = bool(checked["same"] and checked["window"] and size and used is not None
                     and (used + 1) / 100 * size <= ROOM * checked["window"])
        task, past, kept, total = await asyncio.to_thread(  # An unreadable conversation stops here, before anything closes.
            past_conversations.first_message, name, [*checked["past"], row], value.get("message", ""), checked["window"], None if whole else checked.get("request"))
        answer = dict(ok=True, kept=total or kept if whole else kept, total=total, whole=whole,
                      changes=[item for item in checked["changes"] if not whole or item["code"] != "tools"])  # A resume keeps its tools.
        # Stands for all that the person was shown. Its first half leaves out only how many messages go along.
        answer["seen"] = "".join(hashlib.sha256(repr(shown).encode()).hexdigest()[:16] for shown in (
            [sorted(launch.items()), start(row), whole, answer["changes"]], [answer["kept"], total]))
        if value.get("check_only"):
            return dict(answer, result="checked")
        if (seen := value.get("seen", "")) != answer["seen"]:  # Nothing is closed yet.
            return dict(ok=False, error="The agent or what would change is different now. Check again before switching", stage="check",
                        **({"count_only": True, "seen": answer["seen"]} if seen[:16] == answer["seen"][:16] else {}))
        self.active[name], self.switching[name] = "restarting", "closing"
        operation = self.restart_ids[name] = secrets.token_hex(12)
        await self._announce(name, operation, "starting")
        if row.get("running") is True:
            await self._stop(row, None, authorized, history=history, wait=False, interrupt=False)
        words = ({"whole": True, "task": value.get("message") or past_conversations.CONTINUE} if whole
                 else {"task": task, "past": past})
        self.switching[name] = "starting"
        result = await self._write(authorized, "/api/switch", {**launch, **checked.get("server", {}), **words}, stage="switch", timeout=200)
        if result.get("arrived") is False:
            answer["changes"] = [*answer["changes"], {"code": "message_unconfirmed"}]
        return dict(answer, result="restarted")

    async def run(self, name, action, value=None, *, ref=None, original=None, desktop_expected=None,
                  authorized=lambda:True, api=LAUNCH_PROOF_API, history=None, personal_browser=None,
                  wait_for_exit=True, confirmed=False, ego=None, after_turn=False, stop_now=None, review_scope=None):
        if name in self.active:
            return dict(ok=False, error="A session action is already running", stage="check")
        self.active[name] = "checking"
        before = result = None
        try:
            before = self._notify_session_change(name)
            # The live summary can omit history and resume evidence.
            live = name not in self.unconfirmed and action in {"exit", "effort", "speed", "switch"}
            try:
                row = await self._require_row(name, ref, live=live)
            except Refused as error:
                if name in self.unconfirmed:
                    error.pending = True
                    error.stage = "resume"
                raise
            self._reconcile_restart(name, row)
            if original is not None and not same(original, row, TARGET):
                raise Refused("The session changed. Refresh to continue")
            if action == "approval_mode" and (original is not None or not valid_action(action, value)
                    or not {"history_session_id", "session_action_revision", "approval_mode"} <= set(desktop_expected or {})):
                raise Refused("Refresh the session before changing approval mode")
            if desktop_expected and not same(row, desktop_expected):
                raise Refused("The agent changed. Choose the action again")
            if (action != "exit" and desktop_expected is not None and start(row)
                    and start(desktop_expected) != start(row)):
                raise Refused("This launch could not be verified")
            recent = self.recent.get(name)
            if recent and recent[0] > time.monotonic() and recent[1]["result"] == "sent":
                if action == "exit" and start(recent[1]) == start(row):
                    raise Refused("Exit was already requested")
            else:
                self.recent.pop(name, None)
            if type(row.get("running")) is bool:
                before = (start(row), row["running"])
            if action == "exit":
                if not exitable(row):
                    raise Refused("Exit is unavailable for this session")
                if not start(row) and await self._requires_launch_proof():
                    raise Refused("This launch could not be verified")
                ref = {}
                self.active[name] = "exiting"
                booked = await self._stop(row, ref, authorized, history=history, wait=wait_for_exit,
                                          after_turn=after_turn, stop_now=stop_now)
                result = dict(ok=True, result="exited" if wait_for_exit else "sent", stopped=wait_for_exit)
                if after_turn and booked:
                    result.update(booked)
            elif action == "reconfigure":
                if original is not None and review_scope is None:
                    raise Refused("A verified Reader is required")
                result = await self._reconfigure(row, authorized, value, desktop_expected or original, api, review_scope)
            elif action == "switch":
                result = await self._switch(row, value, authorized)
            elif action in ("effort", "speed"):
                # A per-request change: no stop, no restart, no resume.
                if action == "speed":
                    if row.get("speed_live") is not True:
                        raise Refused("Speed is unavailable for this Codex session")
                elif row.get("effort_live") is not True:
                    raise Refused("This harness uses its launch effort only.")
                changed = await self._write(authorized, "/api/jump",
                    {"session": name, action: value, "expected_start": start(row)},
                    stage=action, timeout=20)
                result = dict(ok=True, result=action, value=changed.get("value"),
                              pending=changed.get("pending") is True)
            elif action == "resume":
                can_resume, reason = resume_control(row)
                if not can_resume:
                    raise Refused(reason or "This session is no longer stopped")
                version = await self.dashboard("/api/version", timeout=5)
                if version.get("resume_target_proof") is not True:
                    raise Refused("Update Telemetry to resume from the phone")
                proof = {key:row[key] for key in ("program", "category", "history_session_id")}
                proof["session_action_revision"] = start(row)
                self.active[name] = "resuming"
                resumed = await self._write(authorized, "/api/jump",
                                            {"session": name, "open": False, "resume_expected": proof}, stage="resume")
                if resumed.get("action") != "resumed":
                    raise Refused("Telemetry did not confirm a resume", stage="resume")
                self.recent.pop(name, None)
                result = dict(ok=True, result="resumed", warning=message(resumed.get("warning")))
            else:
                changes = value if action == "permissions" else {action: value}
                if original is not None and any(
                    setting(original, key) != setting(row, key)
                    for key in map(permission_key, changes)
                ):
                    raise Refused("The permission changed. Refresh to continue")
                result = await self._change(row, ref or {}, authorized, changes, api, personal_browser, confirmed, ego)
            return result
        except Refused as error:
            before = error.launch_before or before
            if action == "exit" and error.stage == "check" and self.audit is not None:
                self.audit("exit", name, "refused", str(error))
            result = dict(ok=False, error=str(error), stage=error.stage, stopped=error.stopped,
                          resume_confirmation_pending=error.pending, **(error.waiting or {}))
            if isinstance(error, EffortRateLimited):
                result["_retry_after"] = error.retry_after
            return result
        except (OSError, ClientError, TimeoutError, KeyError, TypeError, ValueError, HistoryUnavailable):
            if action == "exit" and self.audit is not None:
                self.audit("exit", name, "refused", "Could not verify the session in Telemetry")
            return dict(ok=False, error="Could not verify the session in Telemetry", stage="check")
        finally:
            phase = self.active[name]
            operation = self.restart_ids.pop(name, None)
            self.switching.pop(name, None)
            try:
                if phase in ("exiting", "restarting"):
                    self.progress()
                    outcome = dict(phase=phase, result=(result or {}).get("result"))
                    if outcome["result"] == "sent":
                        outcome["session_action_revision"] = start(row)
                    if operation is not None:
                        outcome["operation"] = operation
                    self.recent[name] = (time.monotonic()+30, outcome)
                    if operation is not None:
                        await self._announce(name, operation, "finished", outcome["result"])
            finally:
                del self.active[name]
                self._notify_session_change(name, before=before,
                                            pending=(result or {}).get("resume_confirmation_pending") is True
                                            or (result or {}).get("result") == "sent")


def operator_capability():
    """Match http_operator.read_capability. This does not isolate unrestricted same-UID processes."""
    home = Path(os.environ.get("AGENTSTACK_HOME") or "~/.agentstack").expanduser()
    runtime = home / "runtime"
    path = runtime / "http-operator.json"
    try:
        if not home.is_absolute() or home.resolve() != home:
            raise ValueError
        for parent in (home, runtime):
            info = parent.lstat()
            if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
                raise ValueError
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as stream:
            info, current = os.fstat(fd), path.lstat()
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                    or stat.S_IMODE(info.st_mode) != 0o600 or info.st_nlink != 1
                    or not os.path.samestat(info, current)):
                raise ValueError
            raw = stream.read(4097)
        data = json.loads(raw)
        if (len(raw) > 4096 or set(data) != {"kind", "capability"}
                or data["kind"] != "orrery-http-operator-v1"
                or not re.fullmatch(r"[A-Za-z0-9_-]{43}", data["capability"])):
            raise ValueError
        return data["capability"]
    except (OSError, ValueError, AttributeError, RuntimeError, TypeError, KeyError):
        raise Refused("HTTP_OPERATOR_UNAVAILABLE") from None


async def dashboard_request(session, origin, audit, path, payload=None, *, timeout):
    exit_request = path == "/api/exit"
    recipient = payload.get("session") if exit_request else None
    options = dict(timeout=ClientTimeout(total=timeout), allow_redirects=False)
    if payload is not None:
        options["json"] = payload
        permission = payload.get("permission")
        if ((path == "/api/jump" and isinstance(permission, dict) and "reconfigure" in permission)
                or (exit_request and "operation" in payload)):
            if not re.fullmatch(r"http://(?:127\.0\.0\.1|\[::1\]):[0-9]{1,5}", origin):
                raise Refused("HTTP_OPERATOR_UNAVAILABLE")
            options["headers"] = {"Authorization": "Bearer " + operator_capability()}
    try:
        async with session.request("GET" if payload is None else "POST", origin + path, **options) as response:
            if response.status == 429 and path == "/api/jump" and payload is not None and "effort" in payload:
                try:
                    body = await response.json()
                except (ClientError, ValueError):
                    body = None
                reason = message(body.get("error")) if isinstance(body, dict) else ""
                raise EffortRateLimited(reason or "Too Many Requests", response.headers.get("Retry-After"))
            value = await response.json()
            if (not isinstance(value, dict) or 300 <= response.status < 400
                    or not response.ok and (payload is None or value.get("ok") is True)):
                raise ValueError("Invalid Telemetry response")
            if (payload is not None and payload.get("check_only") is not True
                    and action_outcome_pending(response.status, value, path=path)):
                value = {**value, "resume_confirmation_pending": True}
            # _stop knows whether the caller requested a confirmed stop.
            if exit_request and value.get("ok") is not True:
                audit("exit", recipient, "refused", message(value.get("error")))
            return value
    except (OSError, ClientError, TimeoutError, ValueError):
        if exit_request:
            audit("exit", recipient, "unknown", "dashboard-response-unavailable")
        raise


ACTIONS_KEY = web.AppKey("session_actions", SessionActions)


def _desktop_ref(body):
    ref = {key:body[key] for key in REF if key in body}
    if ref and (set(ref) != REF or not isinstance(ref["mail_instance_id"], str)
                or MAIL_INSTANCE.fullmatch(ref["mail_instance_id"]) is None
                or type(ref["mail_agent_id"]) is not int or ref["mail_agent_id"] < 1):
        raise ValueError("Invalid Mail identity")
    return ref


async def _body(request):
    if request.content_length is None or not 0 < request.content_length <= 65536:
        raise ValueError("Invalid session action request")
    value = await request.json()
    if not isinstance(value, dict):
        raise ValueError("Invalid session action request")
    return value


def _http_result(result):
    headers = {"Cache-Control": "no-store"}
    status = 200 if result.get("ok") else 409
    if result.get("error") == "HTTP_OPERATOR_UNAVAILABLE":
        status = 503
    if "_retry_after" in result:
        # Keep 429 even when the upstream omitted the optional header.
        status = 429
        result = result.copy()
        delay = result.pop("_retry_after")
        if delay is not None:
            headers["Retry-After"] = delay
    return web.json_response(result, status=status, headers=headers)


EGO_FIELDS = {"browser_auth", "browser_profile"}


def ego_selection(body):
    action, value = body.get("action"), body.get("value")
    ego = {key: body[key] for key in EGO_FIELDS if key in body}
    if ego:
        if not (action == "browser_mode" and value == "ego"
                or action == "permissions" and value["browser_mode"] == "ego"):
            raise ValueError("Sign-in choices require ego lite")
        if "browser_auth" in ego and ego["browser_auth"] not in ("public", "login"):
            raise ValueError("Invalid ego lite sign-in choice")
        if "browser_profile" in ego:
            profile = ego["browser_profile"]
            if not isinstance(profile, str) or not re.fullmatch(r"""[^,"'\\\x00-\x1f]{1,64}""", profile):
                raise ValueError("Invalid ego lite profile id")
    return ego


async def desktop_action(request):
    try:
        body = await _body(request)
        name, action, value, api = (body.get(key) for key in ("session", "action", "value", "api"))
        expected = body.get("expected")
        browser = body.get("personal_browser")
        if "confirmed" in body and (action != "approval_mode" or body["confirmed"] is not True):
            raise ValueError("Invalid approval confirmation")
        if action == "reconfigure":
            # Browser provenance is an additional guard, never operator authorization.
            origin = request.headers.get("Origin")
            if (not origin or origin != "http://" + request.host
                    or len(request.headers.getall("Origin", [])) != 1
                    or request.headers.getall("Sec-Fetch-Site", []) != ["same-origin"]
                    or "Authorization" in request.headers):
                return web.json_response({"ok": False, "error": "Desktop origin required"}, status=403)
            if (set(body) != {"session", "action", "value", "api", "expected"}
                    or not valid_reconfigure(value)):
                raise ValueError("Invalid desktop reconfiguration")
        optional = {"personal_browser", "confirmed"} | EGO_FIELDS
        if (set(body) - optional != {"session", "action", "value", "api", "expected"}
                or not isinstance(name, str) or NAME.fullmatch(name) is None
                or action in {"exit", "resume"} or (action != "reconfigure" and not valid_action(action, value))
                or type(api) is not int or api < 45
                or not isinstance(expected, dict) or set(expected) - set(TARGET)):
            raise ValueError("Invalid session action request")
        ego = ego_selection(body)
        if ego and api < EGO_PERMISSION_API:
            raise ValueError(EGO_UPDATE)
        if "personal_browser" in body and (
                api < 72 or browser not in PERSONAL_BROWSERS
                or not (action == "browser_mode" and value == "personal"
                        or action == "permissions" and value["browser_mode"] == "personal")):
            raise ValueError("Invalid My Browser selection")
    except (ValueError, TypeError) as error:
        return _http_result(dict(ok=False, error=message(str(error))))
    return _http_result(await request.app[ACTIONS_KEY].run(
        name, action, value, desktop_expected=expected if expected or action != "switch" else None, api=api,
        **({"ego": ego} if ego else {}),
        **({"confirmed": True} if body.get("confirmed") else {}),
        **({"personal_browser": browser} if browser else {})))


async def desktop_exit(request):
    service = request.app[ACTIONS_KEY]
    name = None
    try:
        body = await _body(request)
        name = body.get("session")
        ref = _desktop_ref(body)
        expected = body.get("expected_start")
        history = body.get("history_session_id")
        if set(body) - (REF | {"session", "expected_start", "history_session_id", "runtime_mode", "stop_now"}):
            raise ValueError("Invalid Exit request")
        stop_now = body.get("stop_now")
        if "stop_now" in body and stop_now not in STOP_NOW:
            raise ValueError("Invalid Exit request")
        if history is not None and (not isinstance(history, str) or body.get("runtime_mode") not in (None, "legacy")):
            raise ValueError("Invalid Exit history")
        if "expected_start" in body and not (isinstance(expected, str) and REVISION.fullmatch(expected)):
            raise ValueError("Invalid launch proof")
        if not isinstance(name, str) or NAME.fullmatch(name) is None:
            raise ValueError("Invalid session name")
    except (ValueError, TypeError, ClientError, OSError, TimeoutError, KeyError) as error:
        reason = message(str(error)) or "Could not verify the session"
        # The request never reached Telemetry, so dashboard_request could not
        # write its usual audit line. Keep the refusal with its reason here.
        if service.audit is not None:
            service.audit("exit", name if isinstance(name, str) else None, "refused", reason)
        return _http_result(dict(ok=False, error=reason))
    # Without Prefer: respond-async (including Reboot), wait for a stop.
    # History-bound requests always wait, even with that preference.
    # Only an Exit that does not wait may be left for the end of the turn:
    # Reboot would otherwise find the agent running and never resume it.
    waits = history is not None or request.headers.get("Prefer") != "respond-async"
    result = await service.run(name, "exit", ref=ref, api=0, history=history, wait_for_exit=waits, after_turn=not waits,
                               stop_now=None if waits else stop_now,
                               desktop_expected={"session_action_revision":expected} if expected else None)
    # The desktop already keeps the row/tab while waiting and reports a slow roster.
    if result.get("stage") == "wait" and result["error"] == STOP_UNCONFIRMED:
        return _http_result(dict(ok=True, session=name, stopped=False))
    return _http_result({**result, "session":name})
