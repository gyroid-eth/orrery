"""Scoped, one-use Reader reviews for the shared session action coordinator."""
from __future__ import annotations

import re
import secrets
import time

from aiohttp import ClientError

from session_actions import (EGO_FIELDS, INSTANCE, MAIL_INSTANCE, PERSONAL_BROWSERS, REF, STOP_NOW, Refused, ego_selection, exitable,
                             resume_control, setting, start, valid_action, valid_reconfigure, RECONFIGURE_API)

NAME = re.compile(r"[A-Za-z][A-Za-z0-9_-]{0,95}\Z")
TICKET_SECONDS = 120


def _selection(payload):
    action, value = payload["action"], payload.get("value")
    if action == "reconfigure":
        if not valid_reconfigure(value, mobile=True):
            raise ValueError("Invalid reconfiguration")
        return value, {}
    if action == "permissions":
        if not isinstance(value, dict) or EGO_FIELDS.intersection(payload):
            raise ValueError("Invalid permission selection")
        # Mobile batches carry sign-in fields inside value. Only the two
        # controls are checked against the roster.
        ego = {key: value[key] for key in EGO_FIELDS if key in value}
        value = {key: item for key, item in value.items() if key not in EGO_FIELDS}
        payload = dict(action=action, value=value, **ego)
    if not valid_action(action, value):
        raise ValueError("Invalid session action")
    return value, ego_selection(payload)


def valid(payload):
    action = payload.get("action")
    if action == "view":
        fields = set(payload) - {"action", "name"}
        if "resume" in fields:
            if payload["resume"] is not True:
                return False
            fields.remove("resume")
        return (isinstance(payload.get("name"), str) and NAME.fullmatch(payload["name"]) is not None
                and (not fields or fields == REF and isinstance(payload["mail_instance_id"], str)
                     and MAIL_INSTANCE.fullmatch(payload["mail_instance_id"]) is not None
                     and type(payload["mail_agent_id"]) is int and payload["mail_agent_id"] > 0))
    if action not in ("exit", "resume", "computer_use", "browser_mode", "permissions", "effort", "speed", "switch", "reconfigure"):
        return False
    fields = {"action", "ticket"} | ({"value"} if action not in {"exit", "resume"} else set())
    if action == "exit" and payload.get("after_turn") is True:
        fields.add("after_turn")
        if payload.get("stop_now") in STOP_NOW:
            fields.add("stop_now")
    try:
        _, ego = _selection(payload)
        if action == "browser_mode":
            fields.update(ego)
    except ValueError:
        return False
    return set(payload) == fields and isinstance(payload["ticket"], str) and INSTANCE.fullmatch(payload["ticket"]) is not None


class MobileSessions:
    def __init__(self, actions, enabled, *, saved_generation=None):
        self.actions = actions
        self.enabled = enabled
        self.saved_generation = saved_generation
        self.generation = 0
        self.tickets = {}

    def clear(self):
        self.generation += 1
        self.tickets.clear()

    async def request(self, payload, scope, *, managed_send=False, permission_batch=False, exit_after_turn=False):
        generation = self.generation
        owner, _reader = scope
        saved = self.saved_generation(owner) if managed_send and self.saved_generation else None

        def authorized():
            return (self.enabled() and self.generation == generation
                    and (not managed_send or saved is not None and self.saved_generation(owner) == saved))

        if not authorized():
            return dict(ok=False, error="Send from phone is off")
        action = payload["action"]
        if action != "view":
            ticket = self.tickets.get(payload["ticket"])
            if ticket is None or ticket[1] != scope:
                return dict(ok=False, error="These controls expired. Refresh to continue")
            expiry, _, row, ref, managed_at_review, saved_at_review, can_resume = ticket
            if not (action in ("switch", "reconfigure") and isinstance(payload.get("value"), dict)
                    and payload["value"].get("check_only") is True):  # Asking what would change uses nothing up.
                del self.tickets[payload["ticket"]]
            if time.monotonic() >= expiry or (managed_at_review, saved_at_review) != (managed_send, saved):
                return dict(ok=False, error="These controls expired. Refresh to continue")
            if action == "resume" and not can_resume:
                return dict(ok=False, error="Resume was not available when the controls were opened")
            try:
                value, ego = _selection(payload)
            except ValueError as error:
                return dict(ok=False, error=str(error))
            if action == "reconfigure":
                if not managed_send or not row.get("reconfigure_v1"):
                    return dict(ok=False, error="Update ORRERY on this computer first")
                outcome = await self.actions.run(
                    row["name"], action, value, original=row, ref=ref, authorized=authorized,
                    api=RECONFIGURE_API, review_scope=(scope, payload["ticket"], saved, generation))
                if not outcome["ok"]:
                    return dict(ok=False, error=outcome["error"], stopped=outcome.get("stopped", False),
                                **({"resume_confirmation_pending": True}
                                   if outcome.get("resume_confirmation_pending") else {}))
                return outcome if value["check_only"] else dict(ok=True, action="resumed")
            new_personal = (action == "browser_mode" and value == "personal"
                            or action == "permissions" and value["browser_mode"] == "personal")
            browser = None
            if new_personal:
                current = setting(row, "browser_use")
                if current["value"] != "personal" and "personal" in current["options"]:
                    try:
                        version = await self.actions.dashboard("/api/version", timeout=5)
                        if version.get("api", 0) >= 72:
                            prefs = await self.actions.dashboard("/api/browser-prefs", timeout=5)
                            if prefs.get("managed_personal_browser") is True:
                                browser = prefs.get("personal_browser")
                                if browser not in PERSONAL_BROWSERS:
                                    return dict(ok=False, error="Choose My Browser in Settings first")
                    except (OSError, ClientError, TimeoutError, TypeError, ValueError):
                        return dict(ok=False, error="Could not read My Browser settings")
            outcome = await self.actions.run(row["name"], action, value,
                                             ref=ref, original=row, authorized=authorized,
                                             after_turn=payload.get("after_turn") is True, stop_now=payload.get("stop_now"),
                                             **({"ego": ego} if ego else {}),
                                             **({"personal_browser": browser} if browser else {}))
            return {key:value for key,value in outcome.items()
                    if key in {"ok", "result", "error", "warning", "stopped", "value", "pending", "kept", "total", "changes", "whole", "seen", "count_only", "stop_now", "interrupted"}}

        ref = {key:payload[key] for key in REF if key in payload}
        try:
            row = await self.actions.row(payload["name"], ref)
        except (Refused, OSError, ClientError, TimeoutError, KeyError, TypeError, ValueError):
            return dict(ok=False, error="Could not verify the session in Telemetry")
        if not row or not authorized():
            return dict(ok=False, error="This session could not be verified")
        progress = {"exiting":"Exiting…", "restarting":"Restarting…", "resuming":"Resuming…"}
        if (status := progress.get(self.actions.active.get(row["name"]))) is not None:
            return dict(ok=False, error=status)

        has_launch = start(row) is not None
        stopped = row.get("running") is False and row.get("category") in {"retired", "gone"}
        controls = {}
        for key in ("computer_use", "browser_use"):
            current = setting(row, key)
            display = {field:current[field] for field in ("value", "reason", "observation", "options", "unavailable")}
            display["action"] = current["effect"]
            if current["effect"] and not (has_launch or stopped):
                display.update(action=None, options=[], reason="This launch could not be verified")
            controls[key] = display
        can_exit = has_launch and exitable(row)
        resume = {}
        can_resume = False
        if payload.get("resume") is True:
            can_resume, reason = resume_control(row)
            resume = dict(can_resume=can_resume, resume_reason=reason)
        capability = row.get("reconfigure_v1") if managed_send else None
        ticket = None
        if (capability or can_exit or can_resume or row.get("effort_live") is True or row.get("speed_live") is True
                or any(control["action"] for control in controls.values())):
            now = time.monotonic()
            self.tickets = {key:value for key,value in self.tickets.items() if value[0] > now}
            if len(self.tickets) >= 64:
                del self.tickets[next(iter(self.tickets))]
            ticket = secrets.token_hex(16)
            self.tickets[ticket] = (now + TICKET_SECONDS, scope, row, ref, managed_send, saved, can_resume)
        reply = dict(ok=True, controls=controls, can_exit=can_exit, ticket=ticket,
                     managed_launch=row.get("permission_managed_launch") is True, **resume)
        if capability:
            reply["reconfigure_v1"] = capability
        if permission_batch and row.get("permission_batch") is True and all(control["action"] for control in controls.values()):
            reply["permission_batch"] = True
        if exit_after_turn and can_exit:
            # What one more Exit does: ask for the end of the turn, or stop what is there now.
            asks = row.get("act_state") in ("ask", "question")
            reply["exit_after_turn"] = ("available" if row.get("exit_after_turn") is not True else
                                        "booked" if row.get("exit_stop_now") is not True else "waiting" if asks else "working")
        return reply
