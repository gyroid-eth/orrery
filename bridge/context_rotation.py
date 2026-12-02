"""Read-only context rotation candidates from the live Telemetry roster."""

from collections import Counter
from dataclasses import dataclass
import hashlib
import json
from pathlib import PurePosixPath, PureWindowsPath
import re
import time

from aiohttp import web


ENABLED_KEY = "oc-settings-context-rotation"
THRESHOLD_KEY = "oc-settings-context-rotation-threshold"
MIN_THRESHOLD = 70
MAX_THRESHOLD = 95
DEFAULT_THRESHOLD = 80
EVIDENCE_VERSION = 1
EVIDENCE_HEADER = "X-Orrery-Context-Rotation"
ROSTER_MAX_AGE = 15
CONTEXT_MAX_AGE = 120
COOLDOWN_SECONDS = 300
NATIVE_SOURCES = {"claude": "claude_statusline", "codex": "codex_rollout"}
PREVIEW_PATH = "/telemetry/context-rotation/preview"


def threshold(prefs):
    value = prefs.get(THRESHOLD_KEY)
    if isinstance(value, str) and re.fullmatch(r"[0-9]{2}", value):
        number = int(value)
        if MIN_THRESHOLD <= number <= MAX_THRESHOLD:
            return number
    return DEFAULT_THRESHOLD


def _record(value):
    return value if isinstance(value, dict) else {}


def _text(value):
    return value.strip() if isinstance(value, str) and value.strip() else None


def _absolute(value):
    return (isinstance(value, str) and "\0" not in value
            and (PurePosixPath(value).is_absolute() or PureWindowsPath(value).is_absolute()))


def _recent(stamp, now, max_age):
    # One second accommodates rounding of Telemetry's epoch timestamps.
    return type(stamp) in (int, float) and now - max_age <= stamp <= now + 1


@dataclass(frozen=True)
class Candidate:
    identity: tuple[str, int]
    generation: str
    assignment: str
    row: dict
    evidence: dict
    used: int | float
    observed_at: int | float

    @property
    def id(self):
        key = json.dumps((*self.identity, self.generation, self.assignment))
        return hashlib.sha256(key.encode()).hexdigest()

    @property
    def name(self):
        return self.row["name"]

    def summary(self, cutoff):
        return {"id": self.id, "name": self.name, "used_percent": self.used,
                "threshold_percent": cutoff, "observed_at": self.observed_at}

    def packet(self, cutoff):
        row, evidence = self.row, self.evidence
        git = _record(evidence.get("git"))
        head = git.get("head")
        dirty = git.get("has_uncommitted_changes")
        reservations = evidence.get("reservation_paths")
        paths_known = isinstance(reservations, list) and all(map(_absolute, reservations))
        return {
            "version": 1,
            "mode": "dry_run",
            "candidate": self.summary(cutoff),
            "assignment": {
                "id": self.assignment,
                "objective": _text(row.get("task")),
                "working_directory": row["cwd"] if _absolute(row.get("cwd")) else None,
                "role": _text(_record(row.get("annot")).get("role")),
                "harness": row["harness_kind"],
                "model": _text(row.get("model_id")) or _text(row.get("model_raw")),
                "effort": _text(row.get("effort")),
            },
            "git": {
                "branch": _text(git.get("branch")),
                "head": head if isinstance(head, str) and re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", head) else None,
                "has_uncommitted_changes": dirty if type(dirty) is bool else None,
            },
            "file_reservations": {"status": "observed" if paths_known else "unknown",
                                  "paths": list(dict.fromkeys(reservations)) if paths_known else None},
            "mail": {
                "instance_id": self.identity[0],
                "agent_id": self.identity[1],
                "parent": row["parent_agent"],
                "checklist": [
                    "Confirm the parent-to-assignment routing and the successor’s authenticated Mail identity.",
                    "Preserve unread messages and arrange delivery of late replies through the parent.",
                    "Confirm the successor’s receipt before changing ownership or routing.",
                ],
            },
        }


def _candidate(row, instance, now):
    evidence = _record(row.get("context_rotation_evidence"))
    observation = _record(evidence.get("context"))
    current_instance = _text(evidence.get("mail_instance_id"))
    agent_id = evidence.get("mail_agent_id")
    generation = _text(row.get("session_action_revision"))
    assignment = _text(evidence.get("assignment_id"))
    parent = _text(row.get("parent_agent"))
    session_id = _text(row.get("history_session_id"))
    source = NATIVE_SOURCES.get(_text(row.get("harness_kind")))
    if (row.get("running") is not True or row.get("category") != "agent"
            or row.get("surface") != "tmux" or row.get("parent_state") != "child"
            or not parent or parent == row["name"] or row.get("lifecycle") == "persistent"
            or row.get("parentless") is True or row.get("mail_linked") is not True
            or row.get("retired") or row.get("retired_but_alive")
            or row.get("act_state") != "wait" or row.get("provider_stall") or row.get("reader_phase")
            or row.get("history_binding") != "bound" or row.get("mail_status") == "unavailable"
            or evidence.get("managed_ephemeral_child") is not True
            or evidence.get("assignment_state") != "unfinished"
            or evidence.get("checkpoint_safe") is not True or evidence.get("has_children") is not False
            or not current_instance or type(agent_id) is not int or agent_id < 1
            or (instance is not None and instance != current_instance)
            or row.get("mail_instance_id", current_instance) != current_instance
            or row.get("mail_agent_id", agent_id) != agent_id
            or not generation or evidence.get("generation") != generation or not assignment
            or not session_id or observation.get("session_id") != session_id
            or observation.get("generation") != generation
            or not source or observation.get("source") != source):
        return None
    used, observed_at = observation.get("used_percent"), observation.get("observed_at")
    created, checkpoint_at = row.get("created"), evidence.get("checkpoint_at")
    if (type(used) not in (int, float) or not 0 <= used <= 100 or row.get("ctx_used") != used
            or not _recent(observed_at, now, CONTEXT_MAX_AGE)
            or not _recent(checkpoint_at, now, ROSTER_MAX_AGE)
            or type(created) not in (int, float) or not 0 < created <= min(observed_at, checkpoint_at)):
        return None
    return Candidate((current_instance, agent_id), generation, assignment, row, evidence, used, observed_at)


class ContextRotation:
    """One tracker per bridge. Same-generation previews have a stable ID."""

    def __init__(self, *, clock=time.time):
        self.clock = clock
        self.cutoff = None
        self.policy_generation = 0
        self.action_generation = 0
        self.action_at = {}
        self.launches = {}
        self.uncertain_changes = {}
        self.observations = {}
        self.candidates = {}
        self.announced = {}
        self.roster_at = None
        self.supported = False

    def configure(self, prefs):
        cutoff = threshold(prefs) if prefs.get(ENABLED_KEY) == "1" else None
        if cutoff != self.cutoff:
            self.cutoff = cutoff
            self.policy_generation += 1
            self.invalidate()

    def invalidate(self):
        self.launches.clear()
        self.observations.clear()
        self.candidates.clear()
        self.roster_at = None
        self.supported = False

    @property
    def poll_generation(self):
        if self.cutoff is None:
            return None
        return self.policy_generation, self.action_generation

    def session_changed(self, name, *, before=None, pending=False):
        self.action_generation += 1
        now = self.clock()
        self.action_at = {agent: at for agent, at in self.action_at.items() if now - at <= CONTEXT_MAX_AGE}
        self.action_at[name] = now
        self.observations = {key: value for key, value in self.observations.items() if value[0] != name}
        self.candidates = {key: candidate for key, candidate in self.candidates.items() if candidate.name != name}
        if pending:
            self.uncertain_changes.setdefault(name, set()).add(before or (None, None))
        return self.launches.get(name) if _recent(self.roster_at, now, ROSTER_MAX_AGE) else None

    def _observe_launches(self, rows, names, roster_at, active_actions):
        self.launches = {}
        for row in rows:
            name, running = row["name"], row.get("running")
            if names[name] != 1 or type(running) is not bool:
                continue
            generation = _text(row.get("session_action_revision"))
            self.launches[name] = (generation, running)
            uncertain = self.uncertain_changes.get(name)
            if not uncertain or name in active_actions or roster_at <= self.action_at.get(name, 0):
                continue
            remaining = set()
            for old_generation, was_running in uncertain:
                replaced = old_generation is not None and generation is not None and generation != old_generation
                stopped = was_running is True and running is False
                if not (replaced or stopped):
                    # A missing baseline cannot prove a transition. Remember
                    # the first observation, then wait for a verified change.
                    remaining.add((old_generation or generation, running if was_running is None else was_running))
            if remaining:
                self.uncertain_changes[name] = remaining
            else:
                del self.uncertain_changes[name]

    def observe(self, roster, active_actions):
        if self.cutoff is None:
            return
        now = self.clock()
        roster_at = roster.get("ts")
        rows = roster.get("agents")
        if (not _recent(roster_at, now, ROSTER_MAX_AGE) or not isinstance(rows, list)
                or roster.get("error") or roster.get("degraded")):
            self.invalidate()
            return
        if self.roster_at is not None:
            if roster_at < self.roster_at:
                return
            if not _recent(self.roster_at, now, ROSTER_MAX_AGE):
                self.invalidate()
        self.roster_at = roster_at
        version = roster.get("context_rotation_evidence_version")
        self.supported = type(version) is int and version == EVIDENCE_VERSION
        if not self.supported:
            self.launches.clear()
            self.observations.clear()
            self.candidates.clear()
            return

        instance = _text(roster.get("mail_instance_id"))
        rows = [row for row in rows if isinstance(row, dict) and _text(row.get("name"))]
        names = Counter(row["name"] for row in rows)
        self._observe_launches(rows, names, roster_at, active_actions)
        parents = {_text(row.get("parent_agent")) for row in rows if row.get("running") is True}
        eligible = [
            candidate for row in rows
            if names[row["name"]] == 1 and row["name"] not in parents and row["name"] not in active_actions
            and row["name"] not in self.uncertain_changes
            if (candidate := _candidate(row, instance, now)) is not None
        ]
        identities = Counter(candidate.identity for candidate in eligible)
        self.announced = {identity: announcement for identity, announcement in self.announced.items()
                          if identity in identities or now - announcement[1] < COOLDOWN_SECONDS}
        previous_observations, previous_candidates = self.observations, self.candidates
        self.observations, self.candidates = {}, {}
        for candidate in eligible:
            if identities[candidate.identity] != 1 or candidate.used < self.cutoff:
                continue
            action_at = self.action_at.get(candidate.name)
            if action_at is not None and min(candidate.observed_at, candidate.evidence["checkpoint_at"]) <= action_at:
                continue
            key = candidate.id
            _, previous = previous_observations.get(key, (None, None))
            if previous is not None and candidate.observed_at < previous:
                continue
            self.observations[key] = (candidate.name, candidate.observed_at)
            if key not in previous_candidates and (
                previous is None or candidate.observed_at <= previous or now - previous > CONTEXT_MAX_AGE
            ):
                continue
            announcement = self.announced.get(candidate.identity)
            if announcement is None or (announcement[0] != key and now - announcement[1] >= COOLDOWN_SECONDS):
                self.announced[candidate.identity] = (key, now)
            # A confirmed streak survives the cooldown. current() only exposes
            # the generation in the announcement ledger.
            self.candidates[key] = candidate

    def current(self, active_actions):
        now = self.clock()
        if self.cutoff is None or not _recent(self.roster_at, now, ROSTER_MAX_AGE):
            return {}
        return {
            key: candidate for key, candidate in self.candidates.items()
            if candidate.name not in active_actions
            and candidate.name not in self.uncertain_changes
            and _recent(candidate.observed_at, now, CONTEXT_MAX_AGE)
            and _recent(candidate.evidence.get("checkpoint_at"), now, ROSTER_MAX_AGE)
            and self.announced.get(candidate.identity, (None,))[0] == key
        }

    def status(self, active_actions):
        candidates = self.current(active_actions).values()
        return {"supported": self.supported,
                "candidates": [candidate.summary(self.cutoff) for candidate in sorted(candidates, key=lambda c: c.name)]}

    def preview(self, key, active_actions):
        candidate = self.current(active_actions).get(key)
        return candidate.packet(self.cutoff) if candidate is not None else None


ROTATION_KEY = web.AppKey("context_rotation", ContextRotation)
