#!/usr/bin/env python3
"""Unified HTTP, telemetry, and multi-session tmux backend for ORRERY."""

from __future__ import annotations

import argparse
import asyncio
import base64
import collections
import contextlib
import errno
import hashlib
import hmac
from html import escape as escape_html
import json
import logging
from datetime import datetime, timezone
import os
import re
import secrets
import shutil
import socket
import sqlite3
import threading
import stat
import pathlib
import subprocess
import tempfile
import threading
import urllib.parse
import sys
import time
import weakref
import uuid
from dataclasses import dataclass, field
from ipaddress import ip_address
from pathlib import Path
from collections.abc import Mapping
from typing import Any
from urllib.parse import quote, urlencode, urlsplit

from local_model_makers import LOCAL_MAKER_ASSETS
import cockpit_service

# Manual and desktop launches can reach this entry point without the shell check.
if __name__ == "__main__" and sys.version_info < (3, 11):
    raise SystemExit("Python 3.11 or newer is required.")

from aiohttp import (
    ClientConnectorError,
    ClientError,
    ClientSession,
    ClientTimeout,
    WSMsgType,
    web,
)
from yarl import URL
from control_server import (
    ControlConfig,
    SnapshotOutputOverflow,
    TmuxControlBridge,
    history_directory,
    prune_history_files,
    tmux_session_exists,
)
from runtime_target import (LegacyTargetBoundary,
                            TargetRefused, require_target, tmux_argv, tmux_env, startup_environment,
                            installed_literal)
from usage_probe import (
    ProviderUsage,
    UsageCache,
    provider_from_quota_payload,
)
from conversation_history import (HistoryUnavailable, UnchangedPolls, bound_agent, bound_signature, conversation_binding, open_reader)
from conversation_readers import provider as provider_of
import conversation_find
import past_conversations
import sound_output
from conversation_preview import (LinkedDesktopPdfOrigin, RecordedDesktopPdfOrigin, ReferenceStore, PreviewUnavailable,
                                  PDF_FILES, clicked_path, crop_image_region, location_of, media_signature, open_file,
                                  resolve_clicked_path)
from conversation_document_media import MEDIA_MIME, media_header_matches
from conversation_markdown_images import IMAGE_EXT, may_have_image_targets
from conversation_step_diff import encode as encode_step_diff
import pdf_reading
import vault_notes
import pasted_image_store as paste
from context_rotation import ContextRotation, EVIDENCE_HEADER, PREVIEW_PATH, ROTATION_KEY
from folder_search import search_fs_dirs_async

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8791
DASHBOARD_URL = (
    os.environ.get("ORRERY_DASHBOARD_URL", "").strip()
    or "http://127.0.0.1:8770"
).rstrip("/")
GHOSTTY_BIN = "/Applications/Ghostty.app/Contents/MacOS/ghostty"
HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent
MAX_CLIENT_SESSIONS = 12
STEER_RECEIPT_LIMIT = 1024
RECORDER_ROSTER_SECONDS = 5
SESSION_FORMAT = (
    "#{session_name}\t#{session_attached}\t#{session_windows}\t#{session_created}\t#{pid}"
    "\t#{session_id}\t#{window_panes}\t#{pane_id}"
)
# A real counter never approaches this; longer strings are corruption and may
# also trip Python's integer-string conversion limit.
TMUX_ROSTER_MAX_DIGITS = 20
CLIENT_CONTROL_MODE_FORMAT = "#{client_control_mode}"

CONFIG_PATH = Path(os.path.expanduser("~/.orrery/config.json"))
CONFIG_KEYS = frozenset(
    {"project_key", "mail_db", "annotations_path", "orrery_root", "telemetry_home"}
)


def load_user_config(path: Path = CONFIG_PATH) -> dict[str, Any]:
    """Read the optional shared ORRERY config without making startup fragile."""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    if not isinstance(raw, dict):
        return {}
    config = {
        key: value.strip()
        for key, value in raw.items()
        if key in CONFIG_KEYS and isinstance(value, str) and value.strip()
    }
    # Keep the raw opt-in value for exact boolean validation by parse_args.
    # Existing optional path settings retain their permissive loading rules.
    if "enable_mobile_terminal" in raw:
        config["enable_mobile_terminal"] = raw["enable_mobile_terminal"]
    if 'telemetry_home' in raw:config['telemetry_home']=raw['telemetry_home']
    return config


USER_CONFIG = load_user_config()
STARTUP_ENV = startup_environment(config=USER_CONFIG)
os.environ.update(STARTUP_ENV)
DASHBOARD_URL = os.environ.get('ORRERY_DASHBOARD_URL',DASHBOARD_URL).rstrip('/')


def configured_value(env_names: tuple[str, ...], config_key: str) -> str | None:
    """Resolve non-empty environment values before the shared config file."""
    for env_name in env_names:
        value = os.environ.get(env_name)
        if isinstance(value, str) and value.strip():
            return os.path.expanduser(value.strip())
    value = USER_CONFIG.get(config_key)
    return os.path.expanduser(value) if value is not None else None


def default_mail_db() -> str:
    """The ORRERY Mail state root is the only mail database ORRERY reads.

    The third-party mcp_agent_mail layout was retired on 2026-09-03; its
    fallback was the last code path tying ORRERY to that implementation.
    """
    return os.path.expanduser("~/.agentstack/mail/storage.sqlite3")


MAIL_DB = Path(
    os.path.expanduser(configured_value(("ORRERY_MAIL_DB",), "mail_db") or default_mail_db())
)
MAIL_PROJECT_KEY = configured_value(
    ("ORRERY_PROJECT_KEY", "AGENTSTACK_PROJECT_KEY"),
    "project_key",
)
PORTRAIT_DIR = Path(
    os.path.expanduser(
        os.environ.get(
            "ORRERY_PORTRAIT_DIR",
            str(REPO_ROOT / "assets" / "portraits_64"),
        )
    )
)
PORTRAIT_DIR_HI = Path(
    os.path.expanduser(
        os.environ.get(
            "ORRERY_PORTRAIT_DIR_HI",
            str(REPO_ROOT / "assets" / "portraits"),
        )
    )
)
PORTRAIT_DIR_PX = Path(
    os.path.expanduser(
        os.environ.get(
            "ORRERY_PORTRAIT_DIR_PX",
            str(REPO_ROOT / "assets" / "portraits_px"),
        )
    )
)
_configured_annotations_path = configured_value(
    ("AGENTSTACK_ANNOTATIONS",),
    "annotations_path",
)
ANNOTATIONS_PATHS = tuple(
    Path(os.path.expanduser(path))
    for path in (
        (_configured_annotations_path,)
        if _configured_annotations_path
        else (
            "~/.agentstack/runtime/annotations.json",
            "~/.claude/tools/agent-dashboard/annotations.json",
        )
    )
)
SPAWN_CATALOG_PATH = HERE / "spawn_catalog.json"

# The dashboard recognises only interactive AskUserQuestion widgets.  ORRERY
# also needs to surface a normal prose question when the agent has returned to
# its idle prompt (for example, a push confirmation).  Keep this deliberately
# narrow: only the *last* substantive line before the idle prompt counts.  The
# TUI hard-wraps prose at pane width, so a "?" mid-paragraph can end a rendered
# line; requiring the final substantive line kills that false positive while a
# message that visually ends with "?" still reads as a question to the human.
_PENDING_QUESTION_LINE_RE = re.compile(r"^\s*\S[^\n]{6,258}[?？]\s*$")
_SUBSTANTIVE_LINE_RE = re.compile(r"[0-9A-Za-z぀-ヿ一-鿿]")
_IDLE_PROMPT_RE = re.compile(r"(?m)^\s*[❯>]\s*$")
_QUESTION_PROBE_TTL = 4.0
_question_probe_cache: dict[str, tuple[float, bool]] = {}
# A pane that has not changed since it was read needs no new capture-pane.
# Agents waiting for a reply cost a capture-pane and its admission (ps,
# list-panes, display-message) each, about every other roster poll, for
# screens that never change. One list-panes -a, taken by each probe when it
# decides, says whether the pane changed: see _question_target and
# _unchanged_since_read. Taken per probe, not shared over time, so a reused
# answer reflects the pane as of that listing. The listing adds one process
# per probe; it is given _QUESTION_LISTING_TIMEOUT and, if slower, the probe
# reads the session as before. The listings of one roster answer share that
# time as one budget (roster_pass): once spent, or after a failure, the rest of
# the answer reads as before, so listing adds at most the budget per answer.
_QUESTION_PROOF_MAX_AGE = 30.0
_QUESTION_LISTING_TIMEOUT = 0.3
_question_proofs: dict[str, dict[str, Any]] = {}
# The last reason a pane probe was refused, per session (tests read it; the
# probe itself shows "no question", as any failed probe always has).
_question_refusals: dict[str, str] = {}
_QUESTION_LISTING_FORMAT = "\t".join((
    "#{session_id}", "#{session_name}", "#{session_created}",
    "#{window_active}", "#{pane_active}", "#{pane_id}", "#{window_activity}",
))

SCIENTIST_PORTRAITS = tuple(
    sorted(
        (
            "Leeuwenhoek",
            "Boltzmann",
            "Arrhenius",
            "Ramanujan",
            "Langmuir",
            "Guericke",
            "Vesalius",
            "Faraday",
            "Feynman",
            "Einstein",
            "Pasteur",
            "Linnaeus",
            "Ostwald",
            "Maxwell",
            "Pascal",
            "Newton",
            "Planck",
            "Kepler",
            "Mendel",
            "Turing",
            "Hubble",
            "Darwin",
            "Tesla",
            "Curie",
            "Euler",
            "Gauss",
            "Hooke",
            "Bohr",
            "Fabre",
            "Copernicus",
            "Archimedes",
            "Mendeleev",
            "Franklin",
            "Galileo",
            "Edison",
            "Dirac",
            "Fermi",
            "Koch",
            "Bell",
            "Somerville",
            "Lavoisier",
            "Lovelace",
            "Goodall",
            "Pauling",
            "Noether",
            "Yukawa",
            "Hopper",
            "Lamarr",
            "Bose",
            "Watt",
            "McClintock",
            "Meitner",
            "Chandrasekhar",
            "Jemison",
            "Carson",
            "Sagan",
            "Raman",
            "Galilei",
        ),
        key=len,
        reverse=True,
    )
)
PORTRAIT_ALIASES = {"Galilei": "Galileo"}
BODY_HEAD_STRIP_RE = re.compile(r"^[#>*\-\s`]+")

SPAWN_CATALOG_ROUTE = "/telemetry/spawn-catalog"

# The dashboard's history windows. /api/agents?days= also accepts an integer,
# but the cockpit only offers these three; everything else is a client bug.
ROSTER_DAYS = ("7", "30", "all")

# telemetry path -> (dashboard path, allowed query keys)
PROXY_ROUTES = {
    "/telemetry/agent-history": ("/api/agent-history", ("names", "include_pane_states")),
    "/telemetry/agents": ("/api/agents", ("scope", "days", "name")),
    "/telemetry/messages": ("/api/messages-since", ("since", "limit")),
    "/telemetry/graph": ("/api/graph", ("all", "days", "spawn_only", "similarity")),
    SPAWN_CATALOG_ROUTE: ("/api/spawn-names", ()),
    "/telemetry/model-load": ("/api/model-load", ("name",)),
    "/telemetry/connections": ("/api/connections", ()),
    "/telemetry/spawn-workspace": ("/api/spawn-workspace", ("provider", "dir")),
    "/telemetry/suggest-name": ("/api/suggest-name", ("scientist", "choices")),
    "/telemetry/spawn-status": ("/api/spawn-status", ("name", "attempt_id", "mail_instance_id", "mail_agent_id")),
    "/telemetry/peer-snapshot": ("/api/peer-snapshot", ()),
}
PEER_RELAY_PREFIX = "/telemetry/peer-relay/"
PEER_RELAY_MACHINE_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}\Z")
PEER_RELAY_MAX_POST_BYTES = 12 * 1024 * 1024
PEER_RELAY_TIMEOUT_SECONDS = 35
# A launch runs the remote readiness checks; only the spawn POST waits longer.
PEER_RELAY_SPAWN_TIMEOUT_SECONDS = 100
PEER_RELAY_GET_TAILS = frozenset({
    "api/edge-messages",
    "api/machine-resources",
    "api/model-inventory",
    "view/mail",
    "view/message",
    "view/history",
    "view/conversation",
    "view/stickers",
    "view/conversation/preview",
    "view/conversation/document-media",
    "view/conversation/diff",
    "view/conversation/detail",
    "view/terminal",
    "view/portrait",
    "view/snapshot",
    "reader-pane",
    "view/spawn",
    "view/spawn/dirs",
    "view/spawn/dir-search",
    "view/spawn/status",
})
PEER_RELAY_POST_TAILS = frozenset({
    "api/agent-role",
    "api/machine-resources/browsers/close",
    "api/model-control",
    "view/conversation/document",
    "view/conversation/image-region",
    "view/conversation/find",
    "view/find",
    "view/terminal/capability",
    "view/terminal/targets",
    "view/terminal/preview",
    "view/terminal/prepare",
    "view/terminal/commit",
    "view/terminal/steer",
    "view/terminal/queue",
    "view/terminal/file",
    "view/terminal/image",
    "view/terminal/cancel",
    "view/terminal/status",
    "view/terminal/keys",
    "view/terminal/interrupt",
    "view/terminal/approve",
    "view/terminal/deny",
    "view/terminal/session",
    "view/spawn",
})


def peer_relay_timeout(method: str, tail: str) -> int:
    """Keep resource reads within the cockpit's polling window."""
    if method in {"GET", "HEAD"} and tail == "api/machine-resources":
        return 5
    return (
        PEER_RELAY_SPAWN_TIMEOUT_SECONDS
        if method == "POST" and tail in {"view/spawn", "view/terminal/session"}
        else PEER_RELAY_TIMEOUT_SECONDS
    )


TELEMETRY_STATIC_FILES = frozenset({
    "network_core.js",
    "network_node.js",
    "local_model_makers.js",
    "network_graph.css",
})
TELEMETRY_STATIC_TIMEOUT = 5.0
PEER_STYLE_MAX_POST_BYTES = 4096


_ANNOTATIONS_CACHE_SECONDS = 4.5
_annotations_cache: tuple[float, dict[str, dict[str, str]]] = (0.0, {})
_annotations_generation = 0


def invalidate_annotations_cache() -> None:
    """A completed annotation write fences every older compatibility read."""
    global _annotations_cache, _annotations_generation
    _annotations_generation += 1
    _annotations_cache = (0.0, {})


def normalize_annotations(raw: Any) -> dict[str, dict[str, str]]:
    """Normalize the dashboard's public annotation response."""
    if isinstance(raw, dict):
        for key in ("annotations", "agents"):
            if isinstance(raw.get(key), dict):
                raw = raw[key]
                break
    if not isinstance(raw, dict):
        return {}
    labels: dict[str, dict[str, str]] = {}
    for name, value in raw.items():
        if not isinstance(name, str) or not isinstance(value, dict):
            continue
        annot = {
            "role": str(value.get("role", "")).strip()[:40],
            "emoji": str(value.get("emoji", "")).strip()[:8],
            "group": str(value.get("group", "")).strip()[:24],
        }
        task = str(value.get('task') or '').strip()[:200]
        if task:
            annot['task'] = task
        if any(annot.values()):
            labels[name] = annot
    return labels


def annotations_from_file() -> dict[str, dict[str, str]]:
    """Read the first available annotation fallback when the dashboard is down."""
    for path in ANNOTATIONS_PATHS:
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        return normalize_annotations(raw)
    return {}


async def annotations_by_agent(
    http_session: ClientSession,
) -> dict[str, dict[str, str]]:
    """Fetch the dashboard's optional labels without owning them.

    The dashboard API is the public contract for both live and OSS installs.
    Keep the environment-configurable local file as a compatibility fallback,
    but only use it when the dashboard cannot be reached.
    """
    global _annotations_cache
    while True:
        now = time.monotonic()
        if now - _annotations_cache[0] < _ANNOTATIONS_CACHE_SECONDS:
            return _annotations_cache[1]
        generation = _annotations_generation
        try:
            async with http_session.get(DASHBOARD_URL + "/api/annotations") as response:
                body = await response.read()
                if response.status == 200:
                    try:
                        labels = normalize_annotations(json.loads(body))
                    except (TypeError, json.JSONDecodeError, UnicodeDecodeError):
                        labels = {}
                else:
                    labels = {}
        except (ClientError, asyncio.TimeoutError):
            labels = annotations_from_file()
        if generation != _annotations_generation:
            # A post-save poll may share this in-flight roster request. Read
            # the current generation instead of returning its stale snapshot.
            continue
        _annotations_cache = (time.monotonic(), labels)
        return labels


def _pending_question_in(text: str) -> bool:
    tail = "\n".join(text.splitlines()[-32:])
    prompts = list(_IDLE_PROMPT_RE.finditer(tail))
    if prompts:
        before_prompt = tail[: prompts[-1].start()].splitlines()
        for line in reversed(before_prompt):
            if not _SUBSTANTIVE_LINE_RE.search(line):
                continue  # skip blanks / box-drawing chrome
            return bool(_PENDING_QUESTION_LINE_RE.match(line))
    return False


def _question_target(session: str, tmux_bin, roster_pass: dict[str, Any] | None = None) -> dict[str, Any] | None:
    """The pane a session-targeted capture reads now (the active pane of the
    active window), from a list-panes -a taken at this moment. None when that
    pane cannot be told exactly, or the listing takes longer than
    _QUESTION_LISTING_TIMEOUT: the caller then reads the session as before.

    roster_pass is shared by the probes of one roster answer (they run one
    after another). The listings of one answer share one time budget,
    _QUESTION_LISTING_TIMEOUT in total, whether they succeed or not. Once it
    is spent, or a listing fails, the rest of that answer reads as before
    without listing: listing adds at most that budget to the whole answer."""
    timeout = _QUESTION_LISTING_TIMEOUT
    if roster_pass is not None:
        if roster_pass.get("listing_failed"):
            return None
        timeout -= roster_pass.get("listing_spent", 0.0)
        if timeout <= 0:
            roster_pass["listing_failed"] = True
            return None
    started = time.monotonic()
    try:
        result = subprocess.run(
            tmux_argv(tmux_bin, "list-panes", "-a", "-F", _QUESTION_LISTING_FORMAT),
            capture_output=True, text=True, timeout=timeout, **tmux_env(tmux_bin),
        )
    except (OSError, subprocess.SubprocessError):
        result = None
    if roster_pass is not None:
        roster_pass["listing_spent"] = roster_pass.get("listing_spent", 0.0) + time.monotonic() - started
    if result is None or result.returncode != 0:
        if roster_pass is not None:
            roster_pass["listing_failed"] = True
        return None
    rows = [line.split("\t") for line in result.stdout.splitlines()]
    active = [r for r in rows if len(r) == 7 and r[1] == session and r[3] == "1" and r[4] == "1"]
    if len(active) != 1:
        return None
    session_id, _name, created, _w, _p, pane_id, activity = active[0]
    if not (re.fullmatch(r"\$[0-9]+", session_id) and re.fullmatch(r"%[0-9]+", pane_id)
            and created.isdigit() and activity.isdigit()):
        return None
    return {"session_id": session_id, "created": created, "pane_id": pane_id, "activity": int(activity)}


def _unchanged_since_read(target: dict[str, Any] | None, proof: dict[str, Any] | None) -> bool:
    """True only when the pane is provably the one read and unchanged since.

    tmux keeps window_activity in whole seconds. A read that began in the same
    second as the last activity may have missed output written later in that
    second, so the read must have begun in a strictly later second."""
    return (target is not None and proof is not None
            and all(target[k] == proof[k] for k in ("session_id", "created", "pane_id", "activity"))
            and int(proof["read_started"]) > target["activity"]
            and time.time() - proof["read_started"] < _QUESTION_PROOF_MAX_AGE)


def _admitted_pane(value: Any, session: str, target: dict[str, Any]) -> bool:
    """The pane-only admission proof belongs to the session the listing chose."""
    rows = value.get("panes") if isinstance(value, dict) else None
    return (isinstance(rows, list) and len(rows) == 1 and isinstance(rows[0], dict)
            and rows[0].get("pane_id") == target["pane_id"]
            and rows[0].get("session_id") == target["session_id"]
            and rows[0].get("session") == session)


def _read_session_as_before(session: str, tmux_bin) -> bool:
    require_target(tmux_bin, "capture", session=session)
    # "=name:" (exact session, its active pane). capture-pane takes a target
    # pane, and tmux 3.6 does not resolve a bare "=name" as one ("can't find
    # pane"), so the probe always read nothing.
    result = subprocess.run(
        tmux_argv(tmux_bin, "capture-pane", "-p", "-J", "-t", "=" + session + ":", "-S", "-36"),
        capture_output=True, text=True, timeout=2, **tmux_env(tmux_bin),
    )
    return _pending_question_in(result.stdout) if result.returncode == 0 else False


def pane_has_pending_user_question(session: str, tmux_bin="tmux",
                                   roster_pass: dict[str, Any] | None = None) -> bool:
    """Detect a recent prose question followed by Claude's idle prompt."""
    now = time.monotonic()
    cached = _question_probe_cache.get(session)
    if cached and now - cached[0] < _QUESTION_PROBE_TTL:
        return cached[1]
    target = _question_target(session, tmux_bin, roster_pass)
    proof = _question_proofs.get(session)
    if _unchanged_since_read(target, proof):
        _question_probe_cache[session] = (now, proof["pending"])
        return proof["pending"]
    _question_proofs.pop(session, None)
    _question_refusals.pop(session, None)
    pending = False
    try:
        if target is None:
            # The pane cannot be told exactly (no listing, or not one active
            # pane): read the session as before and keep nothing for reuse.
            pending = _read_session_as_before(session, tmux_bin)
        else:
            # The shared admission takes exactly one selector: the pane alone.
            try:
                value = require_target(tmux_bin, "capture", pane=target["pane_id"])
            except RuntimeError as exc:
                # Refused: the answer is "no question" for this probe, as for
                # any failed probe. No retry under another selector.
                _question_refusals[session] = str(exc) or type(exc).__name__
                raise
            if value is None:
                # Pure legacy admission (no shared helper, no proof): the old read.
                pending = _read_session_as_before(session, tmux_bin)
            elif not _admitted_pane(value, session, target):
                # The pane moved to another session since the listing.
                _question_refusals[session] = "PANE_NOT_IN_SESSION"
            else:
                read_started = time.time()
                result = subprocess.run(
                    tmux_argv(tmux_bin, "capture-pane", "-p", "-J", "-t", target["pane_id"], "-S", "-36"),
                    capture_output=True, text=True, timeout=2, **tmux_env(tmux_bin),
                )
                if result.returncode == 0:
                    pending = _pending_question_in(result.stdout)
                    _question_proofs[session] = {**target, "read_started": read_started, "pending": pending}
    except (OSError, RuntimeError, subprocess.SubprocessError):
        pending = False
    _question_probe_cache[session] = (now, pending)
    return pending


def _parse_roster(payload: bytes) -> dict | None:
    try:
        data = json.loads(payload)
    except (TypeError, ValueError):
        return None
    return data if isinstance(data, dict) and isinstance(data.get("agents"), list) else None


def prepare_agents_payload(
    payload: bytes,
    labels: dict[str, dict[str, str]],
    tmux_bin="tmux",
    *,
    roster: dict | None = None,
) -> bytes:
    """The roster as the cockpit shows it: self-test agents dropped, cockpit
    annotations and conservative prose-question state added.

    One parse and at most one serialization per dashboard answer. The answer
    is about half a megabyte every 3 s; dropping the self-test rows used to
    parse and write it a second time, once for every waiting tab.
    """
    data = roster if roster is not None else _parse_roster(payload)
    if data is None:
        return payload
    agents = data["agents"]
    kept = [agent for agent in agents if not is_selftest_entry(agent)]
    changed = len(kept) != len(agents)
    roster_pass: dict[str, Any] = {}  # shared by this answer's question probes
    for agent in kept:
        if isinstance(agent, dict) and isinstance(agent.get("name"), str):
            annot = labels.get(agent["name"])
            if annot and 'annot' not in agent:
                agent["annot"] = annot
                changed = True
            if agent.get("running") and agent.get("act_state") == "wait" \
                    and pane_has_pending_user_question(agent["name"], tmux_bin, roster_pass):
                agent["act_state"] = "question"
                if "act_disp" in agent:
                    agent["act_disp"] = "question"
                changed = True
    if not changed:
        return payload
    data["agents"] = kept
    return json.dumps(data, ensure_ascii=False).encode("utf-8")


def normalize_spawn_catalog(remote: Any) -> dict[str, Any] | None:
    """Convert ``/api/spawn-names`` output to the cockpit catalog contract."""
    if not isinstance(remote, dict):
        return None

    providers = remote.get("providers")
    if isinstance(providers, list):
        normalized_providers: list[Any] = []
        for provider in providers:
            if not isinstance(provider, dict):
                normalized_providers.append(provider)
                continue
            normalized = dict(provider)
            # Optional picker capabilities inherit from provider to model. Old
            # catalogs still describe the same single, available launch path.
            normalized.setdefault("locality", "cloud")
            program = provider.get("program") or {
                "claude": "claude-code", "codex": "codex-cli",
            }.get(provider.get("id"), provider.get("id"))
            normalized.setdefault("harnesses", [{
                "id": program, "label": {"claude-code": "Claude Code", "codex-cli": "Codex"}.get(program, program),
                "available": True, "default": True,
            }] if program else [])
            models = provider.get("models")
            default_model = provider.get("default_model")
            # Previous models the dashboard names from the Claude catalog; the
            # cockpit folds them away. The default model is never one of them.
            overflow = provider.get("overflow_models")
            overflow_ids: list[str] = []
            if isinstance(overflow, list):
                for model in overflow:
                    if isinstance(model, str) and model != default_model \
                            and model not in overflow_ids:
                        overflow_ids.append(model)
                normalized["overflow_models"] = overflow_ids
            if isinstance(models, list):
                normalized["models"] = [
                    {
                        "id": model,
                        "label": model,
                        **({"default": True} if model == default_model else {}),
                        **({"overflow": True} if model in overflow_ids else {}),
                    }
                    if isinstance(model, str)
                    else {**model, "label": model["id"]} if isinstance(model, dict) and model.get("id")
                    else model
                    for model in models
                ]
            normalized_providers.append(normalized)
        remote["providers"] = normalized_providers

    dirs = remote.get("dirs")
    if isinstance(dirs, list):
        remote["dirs"] = [
            {"path": path, "label": path}
            if isinstance(path, str)
            else path
            for path in dirs
        ]

    naming = remote.get("naming")
    if not isinstance(naming, dict):
        names = remote.get("names")
        scientists = (
            [
                entry["name"]
                for entry in names
                if isinstance(entry, dict)
                and isinstance(entry.get("name"), str)
                and entry.get("status") != "occupied"
            ]
            if isinstance(names, list)
            else []
        )
        adjectives = remote.get("adjectives")
        remote["naming"] = {
            "scientists": scientists,
            "adjectives": adjectives if isinstance(adjectives, list) else [],
            # The compact API exposes per-scientist availability rather than
            # the full historical identity set. Exact collisions remain
            # authoritative at POST /api/spawn.
            "taken": [],
        }
    remote.setdefault("schema", 1)
    return remote


def merge_spawn_catalog(payload: bytes, *, runtime_mode: str | None = None) -> bytes:
    """Normalize telemetry data without local model or provider name overrides."""
    try:
        remote = normalize_spawn_catalog(json.loads(payload))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return payload
    if remote is None:
        return payload
    if runtime_mode is not None:
        remote["runtime_mode"] = runtime_mode
    return json.dumps(remote, ensure_ascii=False).encode("utf-8")


HTTP_SESSION_KEY = web.AppKey("http_session", ClientSession)
CONVERSATION_REFERENCES_KEY = web.AppKey("conversation_references", ReferenceStore)
TMUX_BIN_KEY = web.AppKey("tmux_bin", LegacyTargetBoundary)
USAGE_CACHE_KEY = web.AppKey("usage_cache", UsageCache)
USAGE_LOCKS_KEY = web.AppKey("usage_locks", dict)
USAGE_LOG = logging.getLogger("orrery.usage")
# Telemetry may wait for several provider adapters, including a 10 s
# credential lookup followed by an 8 s account request. Its quota route
# must not inherit the short timeout used for ordinary dashboard reads.
QUOTA_REQUEST_TIMEOUT_SECONDS = 30
PREFS_PATH = Path(os.path.expanduser(os.environ.get("ORRERY_PREFS_PATH") or "~/.orrery/prefs.json"))
PREFS_LOCK_KEY = web.AppKey("prefs_lock", asyncio.Lock)
PROXY_INFLIGHT_KEY = web.AppKey("proxy_inflight", dict)

BACKEND_RESTART_ROUTE = "/telemetry/backend-restart"


class BackendActivity:
    def __init__(self):
        self.operations = collections.Counter()
        self.drain_token = None
        self.drain_until = 0.0
        self.websockets = weakref.WeakSet()
        self.shutting_down = False

    @property
    def draining(self):
        return self.drain_token is not None and time.monotonic() < self.drain_until

    async def prepare_websocket(self, request: web.Request, ws: web.WebSocketResponse) -> bool:
        if self.shutting_down:
            raise web.HTTPServiceUnavailable()
        await ws.prepare(request)
        if self.shutting_down:
            # The upgrade may have yielded while shutdown took its socket snapshot.
            with contextlib.suppress(asyncio.TimeoutError):
                await asyncio.wait_for(ws.close(code=1001), timeout=3)
            return False
        self.websockets.add(ws)
        return True

    @contextlib.contextmanager
    def track(self, operation):
        self.operations[operation] += 1
        try:
            yield
        finally:
            self.operations[operation] -= 1
            if not self.operations[operation]:
                del self.operations[operation]


BACKEND_ACTIVITY_KEY = web.AppKey("backend_activity", BackendActivity)
COCKPIT_OPERATIONS = frozenset({"send", "batch send", "exit", "permission restart", "reboot"})


async def backend_operation(request: web.Request) -> web.WebSocketResponse:
    operation = request.query.get("kind")
    if operation not in COCKPIT_OPERATIONS:
        raise web.HTTPBadRequest()
    activity = request.app[BACKEND_ACTIVITY_KEY]
    if activity.draining:
        raise web.HTTPServiceUnavailable()
    # Reserve before the upgrade can yield. Closing the socket, including an
    # abandoned window, releases the reservation.
    with activity.track(operation):
        ws = web.WebSocketResponse(heartbeat=15, max_msg_size=1024)
        if not await activity.prepare_websocket(request, ws):
            return ws
        await ws.send_str("ready")
        async for _ in ws:
            pass
    return ws


async def close_backend_websockets(app: web.Application) -> None:
    activity = app[BACKEND_ACTIVITY_KEY]
    activity.shutting_down = True
    sockets = list(activity.websockets)
    await asyncio.gather(*(asyncio.wait_for(ws.close(code=1001), timeout=3) for ws in sockets),
                         return_exceptions=True)


async def close_sticker_bridge(app: web.Application) -> None:
    bridge = app.get(STICKER_BRIDGE_KEY)
    if bridge is not None:
        bridge.close()


async def backend_restart_guard(request: web.Request) -> web.Response:
    try:
        payload = await request.json()
    except ValueError:
        raise web.HTTPBadRequest() from None
    if not isinstance(payload, dict) or payload.get("boot") != BACKEND_BOOT_ID:
        raise web.HTTPConflict()
    activity = request.app[BACKEND_ACTIVITY_KEY]
    action = payload.get("action")
    if action in ("confirm", "release"):
        if not activity.drain_token or payload.get("token") != activity.drain_token:
            raise web.HTTPConflict()
        if action == "confirm":
            if not activity.draining or activity.operations:
                raise web.HTTPConflict()
            return web.json_response({"state": "drained"})
        activity.drain_token = None
        return web.json_response({"state": "released"})
    if action != "drain":
        raise web.HTTPBadRequest()
    if activity.operations or activity.draining:
        return web.json_response({"state": "busy", "operations": sorted(activity.operations)})
    activity.drain_token = secrets.token_hex(16)
    activity.drain_until = time.monotonic() + 30
    return web.json_response({"state": "drained", "token": activity.drain_token})


def _cutover_maintenance_active() -> bool:
    """Return True when the B4 cutover maintenance sentinel file is active."""
    home = Path(os.path.expanduser(os.environ.get("AGENTSTACK_HOME") or "~/.agentstack"))
    runtime_dir = home / "runtime"
    sentinel = runtime_dir / "cutover-maintenance.json"
    try:
        if home.is_symlink() or runtime_dir.is_symlink():
            return False
        st = os.lstat(sentinel)
        if stat.S_ISLNK(st.st_mode) or not stat.S_ISREG(st.st_mode) or st.st_size > 16384:
            return False
        fd = os.open(sentinel, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
        with os.fdopen(fd, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError, TypeError):
        return False
    return isinstance(data, dict) and data.get("active") is True


BODY_IDLE_SECONDS = 30


@web.middleware
async def track_backend_writes(request: web.Request, handler):
    activity = request.app[BACKEND_ACTIVITY_KEY]
    if request.method in {"GET", "HEAD", "OPTIONS"} or request.path == BACKEND_RESTART_ROUTE:
        return await handler(request)
    if activity.draining:
        return web.json_response({"ok": False, "error": "Backend is updating. Try again shortly."}, status=503)
    if _cutover_maintenance_active():
        return web.json_response(
            {"ok": False, "error": "Scope cutover maintenance in progress. Try again shortly."},
            status=503,
            headers={"Retry-After": "5"},
        )
    operation = {"/api/exit": "exit", "/api/jump": "restart",
                 "/telemetry/session-action": "permission restart"}.get(
                     request.path, request.match_info.route.resource.canonical
                     if request.match_info.route.resource else "cockpit write")
    # Interrupt only a stalled body read, never cancel work in the handler.
    stream = request.content
    timer = None

    def check_body(previous=None):
        nonlocal timer
        if stream.is_eof() or stream.exception():
            return
        if stream.total_bytes == previous:
            error = web.HTTPRequestTimeout()
            error.force_close()
            stream.set_exception(error)
            return
        timer = asyncio.get_running_loop().call_later(BODY_IDLE_SECONDS, check_body, stream.total_bytes)

    with activity.track(operation):
        check_body()
        try:
            return await handler(request)
        finally:
            if timer:
                timer.cancel()


# Identifies this backend process. The page compares it on every poll and
# reloads itself when it changes, so a restarted backend never sits behind a
# window still running the page it served hours ago.
BACKEND_BOOT_ID = f"{int(time.time())}-{os.getpid()}"
BACKEND_LISTENING_AT = None


def _announce_listener(message: str) -> None:
    # aiohttp calls this after the listening socket starts accepting connections.
    global BACKEND_LISTENING_AT
    BACKEND_LISTENING_AT = datetime.now(timezone.utc).isoformat(timespec="milliseconds")
    print(message, flush=True)


def _record_when_listening(app):
    """Record this generation only after aiohttp has bound the port.

    run_app calls its print hook after every site is listening. Recording here
    (instead of before run_app) keeps a second launch that cannot bind from
    overwriting the running backend's record. aiohttp freezes the cleanup
    signal when the app starts, so the async cleanup is registered up front;
    its PID check leaves another generation's record alone.
    """
    async def remove_record(_app):
        cockpit_service.remove_service_record(pid=os.getpid())

    app.on_cleanup.append(remove_record)

    def announce(message: str) -> None:
        _announce_listener(message)
        bridge = app.get(STICKER_BRIDGE_KEY)
        if bridge is not None:
            bridge.remove_stale_descriptor()
        # Without a .git of its own, Git answers for a checkout around this folder.
        own = (REPO_ROOT / ".git").exists()
        cockpit_service.write_service_record(commit=BACKEND_COMMIT if own else "")

    return announce


def _checkout_commit() -> str:
    """The commit this backend was started from ("" outside a git checkout)."""
    try:
        done = subprocess.run(
            ["git", "-C", str(REPO_ROOT), "rev-parse", "HEAD"],
            capture_output=True, text=True, timeout=5, check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return done.stdout.strip() if done.returncode == 0 else ""


# Fixed at startup, so the health answer tells which checkout and commit are
# actually running (scripts/setup.sh compares them after an update).
BACKEND_ROOT = str(REPO_ROOT)
BACKEND_COMMIT = _checkout_commit()
# Which localStorage keys are cockpit preferences worth sharing between the
# app window and browser tabs. Drafts, histories and caches stay per window.
# Mirrors SYNC_RE in bridge/prefs_sync.js.
PREFS_KEY_RE = re.compile(
    r"^(oc-(term-|mini-|split-|pinned-|settings-)|oc-mail-(view|layout-v1)$|oc-voice-(language|scientists|own)$|orrery\.(color-theme|spawn-advanced)"
    r"|orrery\.demo\.shared\.v1$|agentstack\.theme-profile\.v1\.state$|agentdash\.(netparams|netctl|holdMs))"
)
PREFS_MAX_VALUE = 16 * 1024
PREFS_MAX_KEYS = 200
MAIL_LAYOUT_VERSION_KEY = "oc-mail-layout-v1"
MINI_NETWORK_DEFAULT_VERSION_KEY = "oc-mini-network-default-v1"
MINI_DEFAULTS_VERSION_KEY = "oc-mini-defaults-migrated"
MINI_DEFAULTS_VERSION = "2026-12-10"
MINI_DEFAULTS_PREVIOUS_VERSION = "2026-12-07"
MINI_APPEARANCE_KEY = "oc-mini-appearance-v1"
MINI_PHYSICS_KEY = "oc-telemetry-netparams"
# Mirrors MINI_APPEARANCE_RANGES in orrery_view.js and
# TELEMETRY_MINI_PHYSICS_DEFAULTS in cockpit.html.
OLDER_MINI_APPEARANCE_DEFAULTS = {
    "haloWidth": 7, "haloOpacity": 12, "coreWidth": 1, "opacityFloor": 50,
    "nodeSize": 100, "nameSize": 9, "ringGap": 4,
}
OLDER_MINI_PHYSICS_DEFAULTS = {
    "NSIZE": 13, "L": 110, "LWMUL": 1, "KR": 2600, "GR": 0.012, "KS": 0.012,
    "FRAME": 0.25, "MGAP": 72, "MREPEL": 0.008, "MCOHESION": 0.14,
    "XLEN": 1.6, "XSPRING": 0.25,
}
MINI_APPEARANCE_DEFAULTS_2026_12_07 = {
    "haloWidth": 7, "haloOpacity": 26, "coreWidth": 0.5, "opacityFloor": 56,
    "nodeSize": 135, "nameSize": 11, "roleSize": 100, "ringGap": 0,
    "workingRingSpeed": 65,
}
MINI_PHYSICS_DEFAULTS_2026_12_07 = {
    "NSIZE": 18, "L": 205, "LWMUL": 0.9, "KR": 8000, "GR": 0.043, "KS": 0,
    "FRAME": 0.3, "MGAP": 0, "MREPEL": 0, "MCOHESION": 0.02,
    "XLEN": 1.3, "XSPRING": 0.15,
}
MINI_APPEARANCE_DEFAULTS = {
    "haloWidth": 7, "haloOpacity": 26, "coreWidth": 0.5, "opacityFloor": 56,
    "nodeSize": 95, "nameSize": 11, "roleSize": 90, "ringGap": 0,
    "workingRingSpeed": 48,
}
MINI_PHYSICS_DEFAULTS = {
    "NSIZE": 19, "L": 215, "LWMUL": 0.9, "KR": 8200, "GR": 0.031, "KS": 0.055,
    "FRAME": 1.3, "MGAP": 140, "MREPEL": 0.01, "MCOHESION": 0.23,
    "XLEN": 2.4, "XSPRING": 0.4,
}


def _migrate_saved_defaults(
    raw: str, old_defaults: dict[str, float], new_defaults: dict[str, float],
) -> str:
    """Replace saved values that still equal the old defaults; keep the rest."""
    try:
        saved = json.loads(raw)
    except (TypeError, ValueError):
        return raw
    if not isinstance(saved, dict):
        return raw
    changed = False
    for key, old_value in old_defaults.items():
        if key not in saved or isinstance(saved[key], bool):
            continue
        try:
            matches = float(saved[key]) == float(old_value)
        except (TypeError, ValueError):
            matches = False
        if matches:
            saved[key] = new_defaults[key]
            changed = True
    return json.dumps(saved, separators=(",", ":")) if changed else raw


def prefs_key_ok(key: object) -> bool:
    return (
        isinstance(key, str)
        and len(key) <= 120
        and bool(PREFS_KEY_RE.match(key))
        and "history" not in key.lower()
    )


def read_prefs(path: Path = PREFS_PATH) -> dict[str, str]:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    prefs = raw.get("prefs") if isinstance(raw, dict) else None
    if not isinstance(prefs, dict):
        return {}
    return {k: v for k, v in prefs.items() if prefs_key_ok(k) and isinstance(v, str)}


def read_removed_prefs(path: Path = PREFS_PATH) -> list[str]:
    """Keys someone set back to the default, so other windows drop theirs too."""
    try:
        removed = json.loads(path.read_text(encoding="utf-8")).get("removed")
    except (OSError, ValueError, AttributeError):
        return []
    return [key for key in removed if prefs_key_ok(key)] if isinstance(removed, list) else []


def merge_prefs(current: dict[str, str], body: object) -> dict[str, str]:
    """Apply a ``{"set": {...}, "remove": [...]}`` request. Unknown keys and
    non-string values are ignored rather than rejected, so an older or newer
    cockpit never breaks the exchange."""
    merged = dict(current)
    if not isinstance(body, dict):
        return merged
    updates = body.get("set")
    if isinstance(updates, dict):
        for key, value in updates.items():
            if prefs_key_ok(key) and isinstance(value, str) and len(value) <= PREFS_MAX_VALUE:
                merged[key] = value
    removals = body.get("remove")
    if isinstance(removals, list):
        for key in removals:
            if isinstance(key, str):
                merged.pop(key, None)
    if len(merged) > PREFS_MAX_KEYS:
        merged = dict(sorted(merged.items())[:PREFS_MAX_KEYS])
    return merged


def write_prefs(prefs: dict[str, str], path: Path = PREFS_PATH) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    removed = sorted({*read_removed_prefs(path), *read_prefs(path)} - set(prefs))[:PREFS_MAX_KEYS]
    tmp.write_text(json.dumps({"version": 1, "prefs": prefs, "removed": removed}, ensure_ascii=False, indent=2, sort_keys=True),
                   encoding="utf-8")
    os.replace(tmp, path)
    return prefs_rev(path)


def prefs_rev(path: Path = PREFS_PATH) -> int:
    try:
        return path.stat().st_mtime_ns
    except OSError:
        return 0


def prefs_response(path: Path = PREFS_PATH) -> web.Response:
    return web.json_response({"rev": prefs_rev(path), "prefs": read_prefs(path), "removed": read_removed_prefs(path)},
                             headers={"Cache-Control": "no-store"})


def migrate_prefs(prefs: dict[str, str]) -> dict[str, str]:
    if prefs.get(MAIL_LAYOUT_VERSION_KEY) != "1":
        prefs = {
            **prefs,
            "oc-mail-view": "timeline",
            "oc-mini-mail-graph": "1",
            MAIL_LAYOUT_VERSION_KEY: "1",
        }
    if prefs.get(MINI_NETWORK_DEFAULT_VERSION_KEY) != "1":
        # The old orrery->network rewrite is retired. Many upgrades carry the
        # old network default without choosing it, so the migration below moves
        # that value to Telemetry once; Hierarchy choices are kept.
        prefs = {**prefs, MINI_NETWORK_DEFAULT_VERSION_KEY: "1"}
    if prefs.get(MINI_DEFAULTS_VERSION_KEY) != MINI_DEFAULTS_VERSION:
        migrated = dict(prefs)
        # The physics key is local-only in the current prefs whitelist; the
        # client migrates it too. Keep it here so a whitelist change is safe.
        if prefs.get(MINI_DEFAULTS_VERSION_KEY) != MINI_DEFAULTS_PREVIOUS_VERSION:
            for key, old_defaults, new_defaults in (
                (MINI_APPEARANCE_KEY, OLDER_MINI_APPEARANCE_DEFAULTS,
                 MINI_APPEARANCE_DEFAULTS_2026_12_07),
                (MINI_PHYSICS_KEY, OLDER_MINI_PHYSICS_DEFAULTS,
                 MINI_PHYSICS_DEFAULTS_2026_12_07),
            ):
                raw = migrated.get(key)
                if isinstance(raw, str):
                    replaced = _migrate_saved_defaults(raw, old_defaults, new_defaults)
                    if replaced != raw:
                        migrated[key] = replaced
            if migrated.get("oc-mini-view") == "network":
                migrated["oc-mini-view"] = "telemetry"
        for key, old_defaults, new_defaults in (
            (MINI_APPEARANCE_KEY, MINI_APPEARANCE_DEFAULTS_2026_12_07,
             MINI_APPEARANCE_DEFAULTS),
            (MINI_PHYSICS_KEY, MINI_PHYSICS_DEFAULTS_2026_12_07,
             MINI_PHYSICS_DEFAULTS),
        ):
            raw = migrated.get(key)
            if isinstance(raw, str):
                replaced = _migrate_saved_defaults(raw, old_defaults, new_defaults)
                if replaced != raw:
                    migrated[key] = replaced
        migrated[MINI_DEFAULTS_VERSION_KEY] = MINI_DEFAULTS_VERSION
        prefs = migrated
    return prefs


async def serve_prefs(request: web.Request) -> web.Response:
    async with request.app[PREFS_LOCK_KEY]:
        current = read_prefs()
        migrated = migrate_prefs(current)
        if migrated != current:
            try:
                await asyncio.to_thread(write_prefs, migrated)
            except OSError:
                return web.json_response({"error": "write_failed"}, status=500)
        rotation = request.app.get(ROTATION_KEY)
        if rotation is not None:
            rotation.configure(migrated)
    return prefs_response()


async def update_prefs(request: web.Request) -> web.Response:
    try:
        body = await request.json()
    except ValueError:
        return web.json_response({"error": "invalid_json"}, status=400)
    async with request.app[PREFS_LOCK_KEY]:
        merged = merge_prefs(migrate_prefs(read_prefs()), body)
        try:
            await asyncio.to_thread(write_prefs, merged)
        except OSError:
            return web.json_response({"error": "write_failed"}, status=500)
        rotation = request.app.get(ROTATION_KEY)
        if rotation is not None:
            rotation.configure(merged)
    return prefs_response()
USAGE_PROVIDERS = ("claude", "codex")


def resolve_codex_bin() -> str | None:
    """The Codex CLI the App Server probe should start. ``AGENTSTACK_CODEX_BIN``
    wins so a pinned binary (Air's nodebrew install) is used; otherwise PATH."""
    pinned = (os.environ.get("AGENTSTACK_CODEX_BIN") or "").strip()
    if pinned and os.access(pinned, os.X_OK):
        return pinned
    return shutil.which("codex")


async def serve_usage(request: web.Request) -> web.Response:
    """Account usage windows for the roster's USAGE ledger.

    The dashboard already reads these on a budget it manages, so this asks the
    dashboard rather than the providers. Two mouths on one account is how the
    Claude usage endpoint came to answer 429, and the cost fell on the numbers
    themselves: the account source dropped out and its per-model window went
    with it.

    When the dashboard cannot answer, keep the last observation instead of
    probing directly — reaching for the endpoint here is exactly what would
    put the second mouth back.
    """
    cache = request.app[USAGE_CACHE_KEY]
    locks = request.app[USAGE_LOCKS_KEY]
    now = time.time()
    force = request.query.get("refresh") == "1"

    providers = USAGE_PROVIDERS + cache.reported_providers
    cached = {p: cache.get(p, now) for p in providers}
    if not force and all(hit is not None for hit in cached.values()):
        snapshots = [cached[p] for p in providers]
    else:
        # single flight: a second page (the app and a browser tab, say) polling
        # at the same moment waits for the read in progress instead of opening
        # another one
        async with locks.setdefault("dashboard", asyncio.Lock()):
            providers = USAGE_PROVIDERS + cache.reported_providers
            fresh = None if force else {p: cache.get(p, time.time()) for p in providers}
            if fresh is not None and all(hit is not None for hit in fresh.values()):
                snapshots = [fresh[p] for p in providers]
            else:
                snapshots = await _usage_from_dashboard(request, cache)

    return web.json_response(
        {"ts": int(now), "providers": [s.to_json() for s in snapshots]},
        headers={"Cache-Control": "no-store"},
    )


async def _usage_from_dashboard(request: web.Request, cache: UsageCache) -> list[ProviderUsage]:
    """Read `/api/quotas`, or answer from what was last seen."""
    http_session = request.app[HTTP_SESSION_KEY]
    payload: Any = None
    received = False
    requested_at = time.time()
    try:
        async with http_session.get(
            DASHBOARD_URL + "/api/quotas",
            timeout=ClientTimeout(total=QUOTA_REQUEST_TIMEOUT_SECONDS),
        ) as response:
            if response.status == 200:
                payload = await response.json(content_type=None)
                received = True
            else:
                USAGE_LOG.warning("Telemetry /api/quotas returned HTTP %d", response.status)
    except (ClientError, asyncio.TimeoutError, ValueError) as exc:
        payload, received = None, False
        USAGE_LOG.warning("Telemetry /api/quotas read failed (%s)", type(exc).__name__)

    entries = payload.get("providers") if isinstance(payload, Mapping) else None
    by_provider = {
        str(entry.get("provider")): entry
        for entry in (entries if isinstance(entries, list) else [])
        if isinstance(entry, Mapping)
    }

    if isinstance(entries, list):
        reported = [p for p in by_provider if p.startswith("codex:") and p[6:].strip()]
        reported.extend(p for p in ("antigravity", "opencode-go", "dsh") if p in by_provider)
        omitted = "dsh" in cache.reported_providers and "dsh" not in by_provider
        if omitted:
            USAGE_LOG.warning("Telemetry /api/quotas omitted DeepSeek")
            last_balance = cache.last("dsh")
            if not cache.balance_omitted and last_balance is not None and last_balance.balance is not None:
                reported.append("dsh")
        cache.balance_omitted = omitted and "dsh" in reported
        cache.reported_providers = tuple(reported)
    elif received:
        USAGE_LOG.warning("Telemetry /api/quotas returned an invalid provider list")

    reason = "provider_not_reported" if isinstance(entries, list) else "telemetry_unavailable"
    received_at = time.time()
    snapshots: list[ProviderUsage] = []
    for provider in USAGE_PROVIDERS + cache.reported_providers:
        entry = by_provider.get(provider)
        if entry is not None:
            snapshot = provider_from_quota_payload(entry)
            if provider == "dsh" and snapshot.balance is None:
                USAGE_LOG.warning("Telemetry /api/quotas reported no DeepSeek balance")
            checked_at = entry.get("checked_at")
            if type(checked_at) is not int or not 0 <= checked_at <= received_at:
                checked_at = requested_at
            snapshots.append(cache.put(snapshot, received_at, telemetry_checked_at=checked_at))
            continue
        last = cache.last(provider, reason=reason)
        snapshot = last if last is not None else ProviderUsage(provider, "unavailable", None, reason=reason)
        # Replace old observations so an ordinary request cannot revive them
        # as current. With nothing observed yet, let the next request retry.
        snapshots.append(cache.put(snapshot, received_at) if last is not None else snapshot)
    return snapshots


def _interactive_sessions(tmux_bin: str) -> set[str]:
    """Sessions with at least one non-control (human terminal) client."""
    result = subprocess.run(
        tmux_argv(tmux_bin, "list-clients", "-F",
         "#{session_name}\t#{client_control_mode}"),
        capture_output=True,
        text=True,
        check=False,
        **tmux_env(tmux_bin),
    )
    if result.returncode != 0:
        return set()
    names: set[str] = set()
    for line in result.stdout.splitlines():
        fields = line.split("\t")
        if len(fields) == 2 and fields[1].strip() == "0":
            names.add(fields[0])
    return names


# A GUI launch (Finder / launchd / Tauri sidecar) inherits only
# /usr/bin:/bin:/usr/sbin:/sbin, so a bare "tmux" cannot be resolved and every
# tmux call raises FileNotFoundError.  The old code caught that as OSError and
# reported an empty roster, which is indistinguishable from "no sessions" — the
# terminal pane simply stayed dead with no explanation.  Resolve the binary once
# at startup, searching PATH first and then the usual install prefixes.
TMUX_FALLBACK_PATHS = (
    "/opt/homebrew/bin/tmux",
    "/usr/local/bin/tmux",
    "/opt/local/bin/tmux",
    "/usr/bin/tmux",
)


def resolve_tmux_bin(preferred: str) -> str:
    """Return an executable tmux path, or raise with what was searched."""
    if os.path.sep in preferred:
        if os.access(preferred, os.X_OK):
            return preferred
        raise SystemExit(f"ORRERY: tmux not executable at {preferred}")
    found = shutil.which(preferred)
    if found:
        return found
    for candidate in TMUX_FALLBACK_PATHS:
        if os.access(candidate, os.X_OK):
            return candidate
    searched = os.environ.get("PATH", "") or "(empty PATH)"
    raise SystemExit(
        f"ORRERY: cannot find '{preferred}'.\n"
        f"  PATH searched: {searched}\n"
        f"  also tried: {', '.join(TMUX_FALLBACK_PATHS)}\n"
        "  Install tmux, or set TMUX_BIN to its absolute path.\n"
        "  (A GUI launch inherits a minimal PATH — this is the usual cause.)"
    )


def list_tmux_sessions(tmux_bin: str) -> list[dict[str, Any]]:
    """Return the protocol-v2 session roster from tmux."""
    # A concurrent first pin must not turn an older roster reply into a warning.
    watch_server = (isinstance(tmux_bin, LegacyTargetBoundary) and tmux_bin.pin is not None
                    and tmux_bin.pin['server_pid'] is not None)
    generation = tmux_bin.generation if watch_server else None
    result = subprocess.run(
        tmux_argv(tmux_bin, "list-sessions", "-F", SESSION_FORMAT),
        capture_output=True,
        text=True,
        check=False,
        **tmux_env(tmux_bin),
    )
    if result.returncode != 0:
        # An empty tmux server reports an error rather than an empty result.
        # Treat that ordinary state as an empty roster.
        if not result.stdout.strip():
            return []
        raise RuntimeError(result.stderr.strip() or "tmux list-sessions failed")

    interactive = _interactive_sessions(tmux_bin)
    sessions: list[dict[str, Any]] = []
    lines = result.stdout.splitlines()
    roster_lines = sum(1 for line in lines if line.strip())
    malformed_lines = 0
    for line in lines:
        if not line.strip():
            continue
        fields = line.split("\t")
        if len(fields) not in (5, 8):
            malformed_lines += 1
            continue
        session, attached, windows, created, server_pid, *pane = fields
        # Never infer a destination from the active pane of a split session.
        # Older listings can still populate the roster without a reply target.
        destination = {}
        if pane:
            session_id, count, pane_id = pane
            if not (re.fullmatch(r"\$[0-9]{1,20}", session_id) and re.fullmatch(r"[0-9]{1,20}", count)
                    and re.fullmatch(r"%[0-9]{1,20}", pane_id)):
                malformed_lines += 1
                continue
            if windows == count == "1":
                destination = {"sessionId": session_id, "paneId": pane_id}
        # Validate every field before observe_server_pid(): a broken line must
        # never move the pinned server or produce a half-valid session.
        if (not session or not all(
                re.fullmatch(r"[0-9]+", value) and len(value) <= TMUX_ROSTER_MAX_DIGITS
                for value in (attached, windows, created, server_pid))):
            malformed_lines += 1
            continue
        try:
            attached_count, window_count, created_at, server_pid_value = map(
                int, (attached, windows, created, server_pid))
        except ValueError:
            # Defense in depth for interpreters whose digit limit is lower.
            malformed_lines += 1
            continue
        if server_pid_value <= 0:
            malformed_lines += 1
            continue
        # The normal roster query sees the current PID even when an
        # inherited TMUX points at the same socket with the old PID.
        if watch_server:
            tmux_bin.observe_server_pid(server_pid_value, generation=generation)
        sessions.append(
            {
                "session": session,
                "attached": attached_count > 0,
                "windows": window_count,
                "created": created_at,
                **destination,
                # AUTO claim signal: without a human terminal attached the
                # tmux size is a meaningless default, so the cockpit fits
                # the pane to its own viewport; a Ghostty appearing flips
                # this and the cockpit auto-releases back to follow.
                "interactive": session in interactive,
            }
        )
    if malformed_lines:
        # Keep the normal empty-server contract, but never turn an unreadable
        # roster into "there are no sessions": that leaves the cockpit blank
        # with no trace of why. Partial damage is just as invisible.
        reason = "no_parseable_sessions" if not sessions else "partial_unparseable_sessions"
        logging.getLogger(__name__).warning(
            "ORRERY tmux roster unparsed: reason=%s lines=%d parsed=%d malformed=%d "
            "returncode=%d stderr=%s",
            reason, roster_lines, len(sessions), malformed_lines, result.returncode,
            result.stderr.strip().replace("\n", " ")[:200])
    return sessions


SESSION_LIST_SHARE_SECONDS = 2.0
_session_list_shared: dict[Any, tuple[float, "asyncio.Task[list[dict[str, Any]]]", int | None]] = {}


async def shared_session_list(tmux_bin) -> list[dict[str, Any]]:
    """list_tmux_sessions, shared between the callers that ask within a couple
    of seconds of each other.

    Every cockpit window keeps a connection that asks for the list every 5 s,
    and the recorder asks too; each ask runs tmux twice. With several windows
    open they now share one answer instead of running tmux once per window.
    An answer older than SESSION_LIST_SHARE_SECONDS is never reused, so a
    session that appears is still seen within that much of the ordinary beat.
    """
    key = tmux_bin if isinstance(tmux_bin, str) else id(tmux_bin)
    while True:
        now = time.monotonic()
        shared = _session_list_shared.get(key)
        generation = getattr(tmux_bin, "generation", None)
        if (
            shared is None
            or shared[1].get_loop() is not asyncio.get_running_loop()
            or shared[2] != generation
            or (shared[1].done() and now - shared[0] >= SESSION_LIST_SHARE_SECONDS)
        ):
            task = asyncio.ensure_future(asyncio.to_thread(list_tmux_sessions, tmux_bin))
            _session_list_shared[key] = shared = (now, task, generation)
            task.add_done_callback(lambda finished: finished.cancelled() or finished.exception())
        try:
            sessions = await asyncio.shield(shared[1])
        except Exception:
            if (_session_list_shared.get(key) is shared
                    and generation == getattr(tmux_bin, "generation", None)):
                raise
        else:
            if (_session_list_shared.get(key) is shared
                    and generation == getattr(tmux_bin, "generation", None)):
                return sessions
        # Even existing waiters must retry after the server is re-pinned.
        if _session_list_shared.get(key) is shared:
            _session_list_shared.pop(key)


def invalidate_shared_session_list(tmux_bin) -> None:
    key = tmux_bin if isinstance(tmux_bin, str) else id(tmux_bin)
    _session_list_shared.pop(key, None)


def pane_tmux_session(tmux_bin: str, pane_id: str) -> str | None:
    """Resolve a pane's current session name for destructive-op checks."""
    result = subprocess.run(
        tmux_argv(tmux_bin, "display-message", "-p", "-t", pane_id, "#{session_name}"),
        capture_output=True,
        text=True,
        check=False,
        **tmux_env(tmux_bin),
    )
    if result.returncode != 0:
        return None
    session = result.stdout.strip()
    return session or None


class WebSocketPeer:
    """Small adapter giving aiohttp websockets the send API used by the bridge."""

    def __init__(self, response: web.WebSocketResponse) -> None:
        self.response = response
        self._send_lock = asyncio.Lock()

    async def send(self, data: str) -> None:
        async with self._send_lock:
            await self.response.send_str(data)

    async def send_json(self, payload: dict[str, Any]) -> None:
        await self.send(json.dumps(payload, ensure_ascii=False))


async def send_approval_reply(peer, payload, result, *, bridge=None, pane_id=None):
    """Record the decision independently of whether the requester is still connected."""
    kind = payload['type']
    session = bridge.config.session if bridge is not None else payload.get('session')
    if kind == 'approval-answer':
        # Only coordinator status messages, never the choice, text or token.
        log_agent_action(kind, session, result['state'], result.get('message'))
    frame = dict(type='approval', paneId=pane_id or payload.get('paneId'), session=session,
                 requestId=payload.get('requestId'), **result)
    try:
        if bridge is None:
            await peer.send_json(frame)
        else:
            await bridge.send_json(peer, frame)
    except ConnectionError:
        # A second error frame cannot reach a closing socket. Do not replay input.
        log_agent_action(kind + '-reply', session, 'failed', 'connection-closed')


SESSION_ACTION_PEERS_KEY = web.AppKey("session_action_peers", set)


async def announce_session_restart(app, event):
    async def send(peer):
        with contextlib.suppress(OSError, RuntimeError, asyncio.TimeoutError):
            await asyncio.wait_for(peer.send_json(event), 2)

    await asyncio.gather(*(send(peer) for peer in tuple(app[SESSION_ACTION_PEERS_KEY])))


@dataclass(frozen=True)
class WindowSizeSnapshot:
    """tmux window state captured immediately before ORRERY first claims it."""

    local_option: str | None
    width: int
    height: int


class SessionTmuxBridge(TmuxControlBridge):
    """The proven v1 bridge, scoped to one named v2 session."""

    def codex_skill_prompt(self, text, cwd=None):
        from codex_skill_catalog import SKILL_NAME
        from pane_submission import SENSITIVE_SLASH_COMMANDS
        token = text.split(None, 1)[0]
        name = token[1:]
        if (not token.startswith('/') or not SKILL_NAME.fullmatch(name)
                or token.casefold() in SENSITIVE_SLASH_COMMANDS
                or any(item['name'] == name.casefold() for item in _BUILTIN_SLASH['codex'])):
            return text
        root = os.environ.get('CODEX_HOME')
        skills = Path(root).expanduser() / 'skills' if root else Path(SKILL_SOURCES['codex']['dir'])
        roots = [skills, Path.home() / '.agents/skills']
        if cwd and Path(cwd).is_absolute():
            folder = Path(cwd)
            roots.append(folder / '.agents/skills')
            for parent in (folder, *folder.parents):
                if (parent / '.git').exists():
                    while folder != parent:
                        folder = folder.parent
                        roots.append(folder / '.agents/skills')
                    break
        return text.replace('/', '$', 1) if any((d / name / 'SKILL.md').is_file() for d in roots) else text

    async def broadcast(self, payload: dict[str, Any]) -> None:
        event = dict(payload)
        event.setdefault("session", self.config.session)
        await super().broadcast(event)

    async def send_json(self, websocket: Any, payload: dict[str, Any]) -> None:
        event = dict(payload)
        event.setdefault("session", self.config.session)
        await super().send_json(websocket, event)

    async def capture_window_size(self, window_id: str) -> WindowSizeSnapshot | None:
        """Capture local policy presence/value and exact grid before a claim."""
        option = await self.send_command(
            ["show-window-options", "-v", "-t", window_id, "window-size"],
            wait=True,
        )
        size = await self.send_command(
            [
                "display-message",
                "-p",
                "-t",
                window_id,
                "#{window_width}\t#{window_height}",
            ],
            wait=True,
        )
        if option is None or not option.ok or size is None or not size.ok or not size.lines:
            return None
        fields = size.lines[0].split("\t")
        if len(fields) != 2:
            return None
        try:
            width, height = int(fields[0]), int(fields[1])
        except ValueError:
            return None
        local_option = option.lines[0].strip() if option.lines else None
        return WindowSizeSnapshot(local_option or None, width, height)

    async def restore_window_size(
        self,
        window_id: str,
        snapshot: WindowSizeSnapshot,
    ) -> bool:
        """Restore one ORRERY-owned window to its exact pre-claim state."""
        resized = await self.send_command(
            [
                "resize-window",
                "-t",
                window_id,
                "-x",
                str(snapshot.width),
                "-y",
                str(snapshot.height),
            ],
            wait=True,
        )
        if resized is None or not resized.ok:
            return False

        refreshed = await self.send_command(
            [
                "refresh-client",
                "-C",
                f"{window_id}:{snapshot.width}x{snapshot.height}",
            ],
            wait=True,
        )
        if refreshed is None or not refreshed.ok:
            return False

        option_args = ["set-option", "-w", "-t", window_id]
        if snapshot.local_option is None:
            option_args.extend(["-u", "window-size"])
        else:
            option_args.extend(["window-size", snapshot.local_option])
        restored = await self.send_command(option_args, wait=True)
        if restored is None or not restored.ok:
            return False

        for pane in self.panes.values():
            if pane.window_id == window_id:
                self._schedule_pane_resync(pane.pane_id)
        return True


REMOTE_VIEW_LEASE_SECONDS = 15.0


@dataclass(eq=False)
class RemoteClaim:
    """A window sized for a viewer on another machine, until it stops asking."""

    holder: str
    size: tuple[int, int]
    # A claim without a timer is waiting for its original size to be restored.
    timer: asyncio.TimerHandle | None = None


@dataclass
class SessionState:
    bridge: SessionTmuxBridge
    claimed_windows: dict[str, WindowSizeSnapshot] = field(default_factory=dict)
    # Subset of claimed_windows that no viewer on this machine asked for.
    remote_claims: dict[str, RemoteClaim] = field(default_factory=dict)
    claim_lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    # The terminal view can outlive a recorder stream. Track the owners of
    # window claims separately from current WebSocket output subscriptions.
    viewers: set[WebSocketPeer] = field(default_factory=set)
    view_identity: tuple[str, int] | None = None


class SessionBridgeManager:
    """Keep one recording tmux control connection alive per live session."""

    def __init__(
        self,
        tmux_bin: str,
        history_dir: Path | None = None,
        ink_store: ReferenceStore | None = None,
    ) -> None:
        self.tmux_bin = tmux_bin
        self.ink_store = ink_store
        self.history_dir = history_dir or history_directory()
        self.states: dict[str, SessionState] = {}
        self._lock = asyncio.Lock()
        self._closed = False
        self._roster_task: asyncio.Task[None] | None = None
        self._legacy_epoch = 0
        self._legacy_peers: dict[WebSocketPeer, int] = {}
        self._legacy_retiring: list[tuple[SessionState, subprocess.Popen | None]] | None = None
        self._legacy_recovery_lock = asyncio.Lock()
        self._attach_errors: dict[tuple[str | None, str], float] = {}
        self._steer_receipts: dict[int, dict[str, tuple[tuple, dict | None]]] = {}
        self._remote_restores: set[asyncio.Task[None]] = set()

    def _log_attach_error(self, session: str | None, exc: Exception) -> None:
        reason = str(exc) if isinstance(exc, TargetRefused) else type(exc).__name__
        detail = exc.detail if isinstance(exc, TargetRefused) and exc.detail else None
        key = (session, reason)
        now = time.monotonic()
        if now - self._attach_errors.get(key, -float("inf")) < 60:
            return
        self._attach_errors[key] = now
        if len(self._attach_errors) > 1024:
            self._attach_errors.pop(next(iter(self._attach_errors)))
        operation = f"failed to attach {session!r}" if session is not None else "cannot rebind tmux"
        suffix = f" ({detail})" if detail else ""
        print(f"ORRERY recorder {operation}: {reason}{suffix}", file=sys.stderr, flush=True)

    def _legacy_peer_current(self, peer: WebSocketPeer) -> bool:
        return (
            self._legacy_peers.setdefault(peer, self._legacy_epoch) == self._legacy_epoch
            and self._legacy_retiring is None
        )

    @staticmethod
    async def _close_restarted_peer(peer: WebSocketPeer) -> None:
        response = getattr(peer, "response", None)
        if response is not None:
            await asyncio.wait_for(response.close(code=1012, message=b"tmux server restarted"), timeout=2)

    async def _recover_legacy_socket(self) -> bool:
        boundary = self.tmux_bin
        if not isinstance(boundary, LegacyTargetBoundary):
            return True
        async with self._legacy_recovery_lock:
            try:
                if self._legacy_retiring is None:
                    if not await asyncio.to_thread(boundary.socket_replaced):
                        return True
                    async with self._lock:
                        if self._closed:
                            return False
                        self._legacy_epoch += 1
                        self._legacy_retiring = [(state, state.bridge.process) for state in self.states.values()]
                        self.states.clear()
                        invalidate_shared_session_list(boundary)

                peers = {peer for peer, epoch in self._legacy_peers.items()
                         if epoch != self._legacy_epoch}
                for state, _ in self._legacy_retiring:
                    peers.update(state.bridge.clients)
                await asyncio.gather(*(self._close_restarted_peer(peer) for peer in peers),
                                     return_exceptions=True)
                # Old window claims cannot be restored on the replacement server.
                retired = await asyncio.gather(*(state.bridge.stop() for state, _ in self._legacy_retiring),
                                               return_exceptions=True)
                self._legacy_retiring = [
                    (state, process) for (state, process), result in zip(self._legacy_retiring, retired)
                    if isinstance(result, BaseException) or state.bridge.process is not None
                ]
                if self._legacy_retiring:
                    raise TargetRefused("TMUX_CONTROL_RETIRE_FAILED")
                if self._closed:
                    return False
                rebound = await asyncio.to_thread(boundary.rebind_server)
                invalidate_shared_session_list(boundary)
                self._legacy_retiring = None
                if rebound:
                    print("ORRERY recorder revalidated a restarted tmux server", file=sys.stderr, flush=True)
                return True
            except (OSError, RuntimeError) as exc:
                self._log_attach_error(None, exc)
                return False

    async def start(self) -> None:
        await self._prune_history()
        await self._reconcile_sessions()
        async with self._lock:
            if not self._closed and self._roster_task is None:
                self._roster_task = asyncio.create_task(self._roster_loop())

    async def _prune_history(self) -> None:
        live_sessions: set[str] | None
        try:
            sessions = await asyncio.to_thread(list_tmux_sessions, self.tmux_bin)
            live_sessions = {item["session"] for item in sessions}
        except (OSError, RuntimeError):
            live_sessions = None
        try:
            await asyncio.to_thread(
                prune_history_files,
                self.history_dir,
                live_sessions,
            )
        except Exception as exc:
            print(
                f"ORRERY history retention failed: "
                f"{type(exc).__name__}: {exc}",
                file=sys.stderr,
                flush=True,
            )

    async def _roster_loop(self) -> None:
        while True:
            await asyncio.sleep(RECORDER_ROSTER_SECONDS)
            await self._reconcile_sessions()

    async def _reconcile_sessions(self) -> None:
        if not await self._recover_legacy_socket():
            return
        try:
            sessions = await shared_session_list(self.tmux_bin)
        except (OSError, RuntimeError):
            return
        live_sessions = {
            item["session"]: item["created"]
            for item in sessions
        }

        async with self._lock:
            if self._closed:
                return
            stale_states = {
                session: state for session, state in self.states.items()
                if session not in live_sessions
            }

        if stale_states:
            await asyncio.gather(
                *(self._stop_bridge(state) for state in stale_states.values()),
                return_exceptions=True,
            )
            async with self._lock:
                for session, state in stale_states.items():
                    if self.states.get(session) is state and state.bridge.process is None:
                        self.states.pop(session)

        for session, session_created in sorted(live_sessions.items()):
            try:
                await self._ensure_bridge(session, session_created)
            except Exception as exc:
                self._log_attach_error(session, exc)

    async def _ensure_bridge(
        self,
        session: str,
        session_created: int | None = None,
        *, legacy_epoch=None,
    ) -> SessionState | None:
        async with self._lock:
            if self._closed:
                return None
            if self._legacy_retiring is not None or (legacy_epoch is not None and legacy_epoch != self._legacy_epoch):
                raise TargetRefused("TMUX_SOCKET_CHANGED")
            state = self.states.get(session)
            if state is not None:
                old = state.bridge
                same_creation = (session_created is None or old._session_created is None
                                 or session_created == old._session_created)
                if (same_creation and not old._closed and old.master_fd is not None
                        and old.guard_is_running()):
                    return state
                await old.stop()
                if old.process is not None:
                    raise RuntimeError("previous tmux control guard is still running")

            target = self.tmux_bin
            if isinstance(target, LegacyTargetBoundary):
                if target.pin is not None and target.pin["server_pid"] is None:
                    await asyncio.to_thread(target.admit, "attach", session=session)
                target = target.pinned_copy()
            bridge = SessionTmuxBridge(
                ControlConfig(
                    host=DEFAULT_HOST,
                    port=0,
                    session=session,
                    tmux_bin=target,
                    session_created=session_created,
                    history_dir=self.history_dir,
                )
            )
            try:
                await bridge.start()
            except BaseException:
                try:
                    await bridge.stop()
                finally:
                    if bridge.process is not None:
                        # Keep the failed startup's guard available for the next
                        # retirement attempt. The previous view owns any claims.
                        retained = SessionState(bridge=bridge)
                        if state is not None:
                            retained.viewers = state.viewers
                            retained.claimed_windows = state.claimed_windows
                            retained.remote_claims = state.remote_claims
                            retained.claim_lock = state.claim_lock
                            retained.view_identity = state.view_identity
                        self.states[session] = retained
                raise
            replacement = SessionState(bridge=bridge)
            session_ids = {pane.session_id for pane in bridge.panes.values()}
            if len(session_ids) == 1 and bridge._session_created is not None:
                replacement.view_identity = (session_ids.pop(), bridge._session_created)
            if (state is not None and replacement.view_identity is not None
                    and replacement.view_identity == state.view_identity):
                replacement.viewers.update(state.viewers)
                window_ids = {pane.window_id for pane in bridge.panes.values()}
                async with state.claim_lock:
                    replacement.claimed_windows.update(
                        (window, snapshot) for window, snapshot in state.claimed_windows.items()
                        if window in window_ids
                    )
                    replacement.remote_claims = state.remote_claims
                if not replacement.viewers:
                    await self._restore_claimed_windows(replacement)
            self.states[session] = replacement
            return replacement

    async def attach(
        self,
        peer: WebSocketPeer,
        attached: set[str],
        session: str,
    ) -> None:
        async def refuse(reason: str) -> None:
            log_agent_action('attach', session, 'refused', reason)
            await send_error(peer, session, reason)

        legacy_epoch = None
        if isinstance(self.tmux_bin, LegacyTargetBoundary):
            if not self._legacy_peer_current(peer):
                raise TargetRefused("TMUX_SOCKET_CHANGED")
            legacy_epoch = self._legacy_epoch
        try:
            await asyncio.to_thread(require_target, self.tmux_bin, "attach", session=session)
        except TargetRefused as exc:
            await refuse(str(exc))
            return
        # Recorder reconciliation can remove a session before the browser
        # sees it disappear. The peer's set can still contain its old name.
        attached.intersection_update(
            name for name, state in self.states.items()
            if peer in state.viewers or (not state.bridge._closed and peer in state.bridge.clients)
        )
        for attempt in range(2):
            if session not in attached:
                if len(attached) >= MAX_CLIENT_SESSIONS:
                    await refuse(f"maximum {MAX_CLIENT_SESSIONS} attached sessions per client")
                    return
                try:
                    exists = await asyncio.to_thread(tmux_session_exists, self.tmux_bin, session)
                except OSError:
                    exists = False
                if not exists:
                    await refuse(f"tmux session not found: {session}")
                    return

            try:
                state = await self._ensure_bridge(session, legacy_epoch=legacy_epoch)
            except TargetRefused as exc:
                await refuse(str(exc))
                return
            except (OSError, RuntimeError, TimeoutError) as exc:
                await refuse(f"failed to attach tmux session: {type(exc).__name__}")
                return
            if state is None:
                await refuse("backend is shutting down")
                return

            bridge = state.bridge
            async with self._lock:
                if (self.states.get(session) is not state
                        or (legacy_epoch is not None and not self._legacy_peer_current(peer))):
                    await refuse(f"tmux session not found: {session}")
                    return
                was_viewer = peer in state.viewers
                was_subscribed = peer in bridge.clients
                state.viewers.add(peer)
                bridge.clients.add(peer)
                bridge.client_locks.setdefault(peer, asyncio.Lock())
                attached.add(session)

            try:
                await bridge.send_snapshot(peer)
                return
            except SnapshotOutputOverflow:
                await self.detach(peer, attached, session)
                raise
            except Exception:
                if not bridge._closed:
                    if not was_viewer:
                        await self.detach(peer, attached, session)
                    elif not was_subscribed:
                        bridge.clients.discard(peer)
                        bridge.client_locks.pop(peer, None)
                    raise
                # Keep the view's ownership until the socket detaches. A new
                # recorder has to present a fresh snapshot before it can send.
                bridge.clients.discard(peer)
                bridge.client_locks.pop(peer, None)
                if attempt:
                    await refuse("terminal-unavailable")

    async def detach(
        self,
        peer: WebSocketPeer,
        attached: set[str],
        session: str,
    ) -> None:
        async with self._lock:
            state = self.states.get(session)
            attached.discard(session)
            if state is None:
                return
            was_viewer = peer in state.viewers or peer in state.bridge.clients
            state.viewers.discard(peer)
            state.bridge.clients.discard(peer)
            state.bridge.client_locks.pop(peer, None)
            if was_viewer and not state.viewers and not state.bridge.clients:
                await self._restore_claimed_windows(state)

    async def disconnect(
        self,
        peer: WebSocketPeer,
        attached: set[str],
        *,
        activity: BackendActivity | None = None,
    ) -> None:
        try:
            for session in list(attached):
                # Shutdown restores remaining claims and stops recorders in parallel.
                if activity is not None and activity.shutting_down:
                    break
                await self.detach(peer, attached, session)
        finally:
            self._legacy_peers.pop(peer, None)
            self._steer_receipts.pop(id(peer), None)

    async def handle_message(
        self,
        peer: WebSocketPeer,
        attached: set[str],
        payload: dict[str, Any],
        *, approval_request=None,
    ) -> None:
        message_type = payload.get("type")
        if isinstance(self.tmux_bin, LegacyTargetBoundary) and not self._legacy_peer_current(peer):
            raise TargetRefused("TMUX_SOCKET_CHANGED")

        if message_type in {"attach", "detach", "refresh"}:
            session = payload.get("session")
            if not isinstance(session, str) or not session:
                await send_error(peer, None, "session must be a non-empty string")
                return
            if message_type == "attach":
                await self.attach(peer, attached, session)
            elif message_type == "detach":
                await self.detach(peer, attached, session)
            else:
                state = self.states.get(session)
                if session not in attached or state is None:
                    await send_error(peer, session, "session is not attached")
                    return
                await state.bridge.refresh_panes(send_captures=True)
            return

        if message_type not in {"input", "submit-prompt", "steer-prompt", "interrupt", "codex-page", "resize", "release", "split", "close", "approval-inspect", "approval-answer"}:
            await send_error(peer, None, "unsupported message type")
            return

        pane_id = payload.get("paneId")
        if not isinstance(pane_id, str):
            await send_error(peer, None, "paneId must be a string")
            return

        steer = message_type == 'steer-prompt'
        submit = steer or message_type == 'submit-prompt'
        ink = payload.pop('inkTicket', None) if submit else None
        interrupt = message_type == 'interrupt'
        mode = 'steer' if steer else None
        if message_type == 'submit-prompt' and 'mode' in payload:
            from pane_submission import QUEUE_MODES

            mode = payload['mode']
            if not isinstance(mode, str) or mode not in QUEUE_MODES:
                await send_error(peer, None, 'unsupported input mode')
                return
        ack = payload.get('inputAck') if submit or interrupt or message_type == 'input' else None
        if (submit or interrupt or ack is not None) and (not isinstance(ack, str) or not re.fullmatch(r'[0-9]{1,16}:[0-9]{1,12}', ack)):
            await send_error(peer, None, "invalid input receipt request")
            return
        state = self._find_attached_pane(attached, pane_id)
        if state is None or state.bridge._closed or (submit and peer not in state.bridge.clients):
            if ack is not None:
                reply = dict(type='input-ack', id=ack, paneId=pane_id, status='refused')
                if submit:
                    log_agent_action(message_type, payload.get('session'), 'refused', 'pane-not-attached')
                    reply['reason'] = 'pane-not-attached'
                await peer.send_json(reply)
                return
            if message_type in {'approval-inspect', 'approval-answer'}:
                await send_approval_reply(peer, payload, dict(state='unavailable', message='Pane unavailable'))
                return
            await send_error(peer, None, f"pane is not attached: {pane_id}")
            return

        session = state.bridge.config.session
        if message_type in {'approval-inspect', 'approval-answer'}:
            bridge = state.bridge
            coordinator = approval_coordinator(approval_request, bridge)
            if message_type == 'approval-inspect':
                result = await coordinator.inspect(pane_id, peer)
            else:
                result = await coordinator.answer(pane_id, peer, payload.get('token'), payload.get('choice'),
                                                  payload.get('operation'), text=payload.get('text'))
            await send_approval_reply(peer, payload, result, bridge=bridge, pane_id=pane_id)
            return
        if ack is not None:
            bridge = state.bridge
            data = payload.get('data')
            status = 'refused'
            diagnostics = {'reason': 'target-or-prompt-invalid'}
            receipts = None
            if mode is not None:
                from pane_submission import plain_steer_text, composed_steer_text

                fields = {'type', 'paneId', 'session', 'incarnation', 'inputAck', 'data',
                          'mail_instance_id', 'mail_agent_id'}
                if not steer:
                    fields.add('mode')
                validate = plain_steer_text
                if payload.get('steerVersion') == 2:
                    fields.add('steerVersion')
                    validate = composed_steer_text
                    if isinstance(data, str):
                        data = data.replace('\r\n', '\n')
                if mode in ('queue-status', 'promote') and isinstance(payload.get('queueId'), str) and re.fullmatch('[0-9a-f]{32}', payload['queueId']):
                    fields.add('queueId')
                if (ink is not None and mode in ('queue-status', 'promote')
                        or set(payload) - fields or payload.get('session') != session
                        or payload.get('incarnation') != bridge._incarnation or not validate(data)):
                    await peer.send_json(dict(type='input-ack', id=ack, paneId=pane_id,
                                              status='refused', reason='invalid-steer-input'))
                    return
                fingerprint = (mode, session, pane_id, payload.get("queueId"), bridge._incarnation, hashlib.sha256(data.encode('utf-8')).digest())
                if mode != 'queue-status':
                    receipts = self._steer_receipts.setdefault(id(peer), {})
            if receipts is not None:
                if ack in receipts:
                    original, receipt = receipts[ack]
                    if original != fingerprint:
                        receipt = dict(type='input-ack', id=ack, paneId=pane_id, status='refused',
                                       reason='steer-receipt-reused')
                    await peer.send_json(receipt or dict(type='input-ack', id=ack, paneId=pane_id, status='unknown'))
                    return
                if len(receipts) >= STEER_RECEIPT_LIMIT:
                    await peer.send_json(dict(type='input-ack', id=ack, paneId=pane_id,
                                              status='refused', reason='steer-receipt-capacity'))
                    return
                receipts[ack] = fingerprint, None

            def current():
                return (payload.get('incarnation') == bridge._incarnation
                        and self._find_attached_pane(attached, pane_id) is state
                        and (not isinstance(self.tmux_bin, LegacyTargetBoundary) or self._legacy_peer_current(peer)))

            if (payload.get('session') == session and payload.get('incarnation') == bridge._incarnation
                    and (interrupt or isinstance(data, str) and data
                         and len(data.encode('utf-8', errors='replace')) <= 262144)):
                write = bridge.interrupt if interrupt else bridge.submit_prompt if submit else bridge.send_input
                args = () if interrupt else (data,)
                diagnostics.clear()
                options = {'diagnostics': diagnostics, 'valid': current} if submit else {} if interrupt else {'acknowledge': True}
                if mode is not None:
                    options['mode'] = mode
                    if mode in ('queue-status', 'promote'):
                        diagnostics['queueId'] = payload.get('queueId')
                try:
                    if ink is not None:
                        if self.ink_store is None:
                            raise RuntimeError('ink unavailable')
                        write = self.ink_store.ink_writer(ink,session,write)
                    status = await write(pane_id, *args, **options)
                except (TargetRefused, OSError, RuntimeError):
                    status = 'refused'
                    diagnostics['reason'] = 'target-unavailable'
            reason = None
            detail = None
            if submit:
                reason = None if status == 'accepted' else diagnostics.get('reason') or status
                candidate = diagnostics.get('detail')
                detail = candidate if isinstance(candidate, str) and re.fullmatch(r'[a-z][a-z-]{0,31}', candidate) else None
                if mode != 'queue-status':
                    log_agent_action(message_type, session, status,
                                     reason + ':' + detail if isinstance(reason, str) and detail else reason,
                                     input_state=diagnostics.get('input_state') if status == 'refused' else None)
            ack_payload = dict(type='input-ack', id=ack, paneId=pane_id, status=status)
            # A refusal without its reason reads as silence in the cockpit; the
            # operator needs the same reason the log keeps.
            if reason and isinstance(reason, str):
                ack_payload['reason'] = reason[:64]
            if diagnostics.get('queueId') and status == 'accepted':
                ack_payload['queueId'] = diagnostics['queueId']
            if detail:
                ack_payload['detail'] = detail
            if receipts is not None:
                receipts[ack] = fingerprint, ack_payload
            await peer.send_json(ack_payload)
            return
        if message_type in {"split", "close"}:
            try:
                current_session = await asyncio.to_thread(
                    pane_tmux_session, self.tmux_bin, pane_id
                )
            except OSError:
                current_session = None
            if current_session is None:
                await send_error(peer, session, f"pane no longer exists: {pane_id}")
                return
            session = current_session
            if not session.startswith("orrery-"):
                await send_error(
                    peer,
                    session,
                    "refusing destructive op on non-test session",
                )
                return

        if message_type == "resize":
            cols = payload.get("cols")
            rows = payload.get("rows")
            pane = state.bridge.panes.get(pane_id)
            if pane is not None and isinstance(cols, int) and isinstance(rows, int):
                self._drop_remote_claim(state, pane.window_id)  # this machine's viewer wins
                claimed = await self._claim_window(
                    state,
                    payload,
                    pane.window_id,
                    cols,
                    rows,
                )
                if not claimed:
                    await send_error(peer, session, "failed to claim tmux window")
                return

        if message_type == "release":
            pane = state.bridge.panes.get(pane_id)
            if pane is not None:
                await self._restore_claimed_windows(state, {pane.window_id})
            return

        await state.bridge.handle_client_message(payload)

    @staticmethod
    def _drop_remote_claim(state: SessionState, window_id: str) -> None:
        claim = state.remote_claims.pop(window_id, None)
        if claim is not None and claim.timer is not None:
            claim.timer.cancel()

    async def remote_viewport(
        self,
        bridge: SessionTmuxBridge,
        pane_id: str,
        cols: int,
        rows: int,
        holder: str,
    ) -> bool:
        """Size a pane's window for a viewer on another machine, when it is free.

        Left alone: a window someone sees through a terminal client here, one
        this machine's cockpit holds, a split window, and a window another
        remote viewer is keeping at a different size. Returns whether the pane
        is on the alternate screen.
        """
        state = next((s for s in self.states.values() if s.bridge is bridge), None)
        pane = bridge.panes.get(pane_id)
        if state is None or pane is None:
            return False
        window_id = pane.window_id
        clients = await bridge.send_command(
            ["list-clients", "-t", bridge.config.session, "-F", "#{client_control_mode}"],
            wait=True,
        )
        info = await bridge.send_command(
            ["display-message", "-p", "-t", pane_id, "#{window_id}\t#{window_panes}\t#{alternate_on}"],
            wait=True,
        )
        window, _, alternate = (
            info.lines[0].rpartition("\t") if info is not None and info.ok and info.lines else ("", "", "")
        )
        available = (
            window == f"{window_id}\t1" and clients is not None and clients.ok and "0" not in clients.lines
        )
        claim = state.remote_claims.get(window_id)
        if claim is not None and (not available or claim.timer is None):
            await self._restore_claimed_windows(state, {window_id}, remote_claim=claim)
            await bridge.refresh_panes(send_captures=False)
        elif available and (
                (claim is None and window_id not in state.claimed_windows)
                or (claim is not None and (claim.holder == holder or claim.size == (cols, rows)))):
            pane = bridge.panes.get(pane_id, pane)
            resize = claim is None or claim.size != (cols, rows) or (pane.width, pane.height) != (cols, rows)
            applied = True
            if resize:
                payload = {"type": "resize", "paneId": pane_id, "cols": cols, "rows": rows}
                try:
                    applied = await self._claim_window(state, payload, window_id, cols, rows)
                except TargetRefused:
                    applied = False
            if window_id in state.claimed_windows:
                self._drop_remote_claim(state, window_id)
                claim = state.remote_claims[window_id] = RemoteClaim(holder, (cols, rows))
                if applied:
                    claim.timer = asyncio.get_running_loop().call_later(
                        REMOTE_VIEW_LEASE_SECONDS, self._expire_remote_claim, window_id, claim,
                    )
            if resize:
                await bridge.refresh_panes(send_captures=False)
        return alternate == "1"

    def _expire_remote_claim(self, window_id: str, claim: RemoteClaim) -> None:
        for state in self.states.values():
            if state.remote_claims.get(window_id) is claim:
                task = asyncio.create_task(
                    self._restore_claimed_windows(state, {window_id}, remote_claim=claim)
                )
                self._remote_restores.add(task)
                task.add_done_callback(self._remote_restores.discard)

    @staticmethod
    async def _claim_window(
        state: SessionState,
        payload: dict[str, Any],
        window_id: str,
        cols: int,
        rows: int,
    ) -> bool:
        async with state.claim_lock:
            created_snapshot = window_id not in state.claimed_windows
            if created_snapshot:
                snapshot = await state.bridge.capture_window_size(window_id)
                if snapshot is None:
                    return False
                state.claimed_windows[window_id] = snapshot

            result = await state.bridge.send_command(
                [
                    "resize-window",
                    "-t",
                    window_id,
                    "-x",
                    str(max(1, cols)),
                    "-y",
                    str(max(1, rows)),
                ],
                wait=True,
            )
            if result is not None and result.ok:
                # Commit the manual policy before refresh-client can expose
                # the requested size under the old automatic policy. Admission
                # may yield between commands; size alone is not a claim.
                await state.bridge.handle_client_message(payload)
                return True

            if created_snapshot:
                snapshot = state.claimed_windows[window_id]
                try:
                    restored = await state.bridge.restore_window_size(
                        window_id,
                        snapshot,
                    )
                except (OSError, RuntimeError, asyncio.TimeoutError):
                    restored = False
                if restored:
                    state.claimed_windows.pop(window_id, None)
            return False

    @staticmethod
    async def _restore_claimed_windows(
        state: SessionState,
        window_ids: set[str] | None = None,
        *,
        remote_claim: RemoteClaim | None = None,
    ) -> None:
        async with state.claim_lock:
            targets = [
                (window_id, snapshot)
                for window_id, snapshot in state.claimed_windows.items()
                if window_ids is None or window_id in window_ids
            ]
            for window_id, snapshot in targets:
                claim = state.remote_claims.get(window_id)
                if remote_claim is not None and claim is not remote_claim:
                    continue
                if claim is not None and claim.timer is not None:
                    claim.timer.cancel()
                    claim.timer = None
                try:
                    if claim is not None:
                        direct = await state.bridge._latest_interactive_window_size()
                        if direct is not None:
                            snapshot = WindowSizeSnapshot(snapshot.local_option, *direct)
                    restored = await state.bridge.restore_window_size(
                        window_id,
                        snapshot,
                    )
                except (OSError, RuntimeError, asyncio.TimeoutError):
                    restored = False
                if restored:
                    state.claimed_windows.pop(window_id, None)
                    SessionBridgeManager._drop_remote_claim(state, window_id)

    def _find_attached_pane(
        self,
        attached: set[str],
        pane_id: str,
    ) -> SessionState | None:
        matches=[]
        for session in attached:
            state = self.states.get(session)
            if state is not None and pane_id in state.bridge.panes:
                matches.append(state)
        return matches[0] if len(matches)==1 else None

    @staticmethod
    async def _stop_bridge(state: SessionState) -> None:
        # Restore only ORRERY-owned windows while the control client is alive.
        try:
            await SessionBridgeManager._restore_claimed_windows(state)
            if state.claimed_windows:
                remaining = ", ".join(sorted(state.claimed_windows))
                print(
                    f"ORRERY window-size restore incomplete for "
                    f"{state.bridge.config.session!r}: {remaining}",
                    file=sys.stderr,
                    flush=True,
                )
        finally:
            await state.bridge.stop()

    async def close(self) -> None:
        async with self._lock:
            self._closed = True
            roster_task = self._roster_task
            self._roster_task = None
            states = list(self.states.values()) + [state for state, _ in (self._legacy_retiring or [])]
            self.states.clear()
            self._legacy_peers.clear()
        try:
            if roster_task is not None:
                roster_task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await roster_task
        finally:
            await asyncio.gather(
                *(self._stop_bridge(state) for state in states),
                return_exceptions=True,
            )


BRIDGE_MANAGER_KEY = web.AppKey("bridge_manager", SessionBridgeManager)


async def send_error(
    peer: WebSocketPeer,
    session: str | None,
    message: str,
    *,
    code: str | None = None,
) -> None:
    payload: dict[str, Any] = {"type": "error", "message": message}
    if session is not None:
        payload["session"] = session
    if code is not None:
        payload["code"] = code
    await peer.send_json(payload)


# The polled routes: every cockpit tab and pane window asks for these every few
# seconds with the same query. While one is on its way to the dashboard, the
# same request from another tab shares its answer instead of starting a second
# computation there (the dashboard computes these in seconds, and computations
# that overlap slow each other down). These pollers keep only in-flight work.
CATALOG_PROXY_TIMEOUT = 20.0
ACTION_ROSTER_PROXY_TIMEOUT = 12.0
REPLAY_PANE_HISTORY_TIMEOUT = 60.0
COALESCED_ROUTES = frozenset({"/telemetry/agents", "/telemetry/graph", "/telemetry/messages", "/telemetry/peer-snapshot"})


async def fetch_proxied(
    http_session: ClientSession, path: str, url: str, tmux_bin="tmux", *, timeout=None, rotation_evidence=False,
) -> tuple[bytes, int, str]:
    """One upstream GET for proxy_dashboard: (body, status, content type).
    Raises ClientError / asyncio.TimeoutError when the dashboard does not answer."""
    # Catalog construction can outlast ordinary six-second dashboard polls.
    if path == SPAWN_CATALOG_ROUTE:
        timeout = CATALOG_PROXY_TIMEOUT
    options = {"timeout": ClientTimeout(total=timeout)} if timeout is not None else {}
    if rotation_evidence:
        options["headers"] = {EVIDENCE_HEADER: "1"}
    async with http_session.get(url, **options) as response:
        body = await response.read()
        status = response.status
        content_type = response.headers.get("Content-Type", "application/octet-stream")
    if path == "/telemetry/agents" and status == 200:
        roster = await asyncio.to_thread(_parse_roster, body)
        labels = {}
        if roster is not None and any(
                isinstance(row, dict) and "annot" not in row for row in roster["agents"]):
            labels = await annotations_by_agent(http_session)
        if roster is not None:
            body = await asyncio.to_thread(prepare_agents_payload, body, labels, tmux_bin, roster=roster)
    if path == SPAWN_CATALOG_ROUTE and status == 200:
        body = merge_spawn_catalog(body, runtime_mode='legacy')
    return body, status, content_type


_WSL_COMPUTER_RETRY_REASON = "Windows Cua Driver did not answer. Check that its daemon is running."
_WSL_CHROME_RETRY_PREFIXES = (
    "ORRERY cannot check Windows Chrome from WSL.",
    "ORRERY could not check Chrome on Windows.",
)


def _unconfirmed_computer_use(catalog):
    return (catalog.get("computer_use_transport") == "orrery-screen"
            and catalog.get("computer_use") is False
            and catalog.get("computer_use_reason") == _WSL_COMPUTER_RETRY_REASON)


def _unconfirmed_my_chrome(entry):
    return (isinstance(entry, dict) and entry.get("unavailable") is False
            and str(entry.get("reason", "")).startswith(_WSL_CHROME_RETRY_PREFIXES))


def _retain_catalog_probe_results(catalog, previous):
    """Keep the last verified value of each independent probe during WSL startup.

    Existing telemetry catalogs report inconclusive checks using these reasons.
    Missing tools and confirmed unavailability are ordinary catalog results.
    """
    checking = _unconfirmed_computer_use(catalog)
    if (checking and previous.get("computer_use_transport") == "orrery-screen"
            and isinstance(previous.get("computer_use"), bool)
            and not _unconfirmed_computer_use(previous)):
        for key in ("computer_use", "computer_modes", "computer_use_reason"):
            if key in previous:
                catalog[key] = previous[key]
            else:
                catalog.pop(key, None)

    browser = catalog.get("browser")
    old_browser = previous.get("browser")
    personal = browser.get("personal") if isinstance(browser, dict) else None
    old_personal = old_browser.get("personal") if isinstance(old_browser, dict) else None
    if isinstance(personal, dict) and isinstance(personal.get("status_by_harness"), dict):
        same_browser = isinstance(old_personal, dict) and old_personal.get("id") == personal.get("id")
        old_status = old_personal.get("status_by_harness", {}) if same_browser else {}
        for harness, status in personal["status_by_harness"].items():
            if not isinstance(status, dict) or status.get("state") != "interop":
                continue
            checking = True
            last = old_status.get(harness) if isinstance(old_status, dict) else None
            if isinstance(last, dict) and last.get("state") not in (None, "unknown", "interop"):
                personal["status_by_harness"][harness] = last

    statuses = catalog.get("personal_browser_status")
    if not isinstance(statuses, dict):
        return checking
    old_statuses = previous.get("personal_browser_status")
    old_modes = previous.get("browser_modes")
    for harness, status in list(statuses.items()):
        if not _unconfirmed_my_chrome(status):
            continue
        checking = True
        modes = old_modes.get(harness) if isinstance(old_modes, dict) else None
        previous_status = old_statuses.get(harness) if isinstance(old_statuses, dict) else None
        if isinstance(modes, list) and "personal" in modes and not _unconfirmed_my_chrome(previous_status):
            if previous_status is None:
                statuses.pop(harness)
            else:
                statuses[harness] = previous_status
    if not statuses:
        catalog.pop("personal_browser_status", None)
    return checking


class SpawnCatalogCache:
    """Keep the last picker snapshot for this app and one upstream refresh."""

    FRESH_SECONDS = 45
    RETRY_SECONDS = 5

    def __init__(self, session: ClientSession, tmux_bin, *, clock=time.monotonic):
        self._session = session
        self._tmux_bin = tmux_bin
        self._url = DASHBOARD_URL + PROXY_ROUTES[SPAWN_CATALOG_ROUTE][0]
        self._clock = clock
        self._snapshot: tuple[bytes, int, str] | None = None
        self._updated_at: float | None = None
        self._retry_at = 0.0
        self._pending: asyncio.Task[tuple[bytes, int, str]] | None = None
        self._generation = 0

    def invalidate(self):
        self._generation += 1
        self._snapshot = None
        self._updated_at = None
        self._retry_at = 0.0

    def refresh(self) -> asyncio.Task[tuple[bytes, int, str]]:
        if self._pending is None or self._pending.done():
            self._pending = asyncio.create_task(self._fetch())
            self._pending.add_done_callback(self._finished)
        return self._pending

    def _finished(self, task: asyncio.Task) -> None:
        if self._pending is task:
            self._pending = None
        if not task.cancelled():
            task.exception()  # The startup or background refresh may have no waiter.

    async def _fetch(self) -> tuple[bytes, int, str]:
        try:
            while True:
                generation = self._generation
                result = await fetch_proxied(self._session, SPAWN_CATALOG_ROUTE, self._url, self._tmux_bin)
                if self._generation == generation:
                    break
            body, status, content_type = result
            if status == 200:
                try:
                    payload = json.loads(body)
                except (ValueError, UnicodeDecodeError):
                    payload = None
                if (isinstance(payload, dict) and payload.get("ok") is not False
                        and isinstance(payload.get("providers"), list)):
                    previous = json.loads(self._snapshot[0]) if self._snapshot is not None else {}
                    checking = _retain_catalog_probe_results(payload, previous)
                    if checking:
                        result = json.dumps(payload, ensure_ascii=False).encode("utf-8"), status, content_type
                    self._snapshot = result
                    self._updated_at = None if checking else self._clock()
            elif 400 <= status < 500 and status not in (408, 429):
                # An explicitly removed or denied catalog invalidates the snapshot.
                self._snapshot = None
            return result
        finally:
            self._retry_at = self._clock() + self.RETRY_SECONDS

    async def read(self, *, fresh=False) -> tuple[tuple[bytes, int, str], str | None]:
        now = self._clock()
        if fresh or self._snapshot is None:
            result = await asyncio.shield(self.refresh())
            return result, "checking" if self._snapshot is not None and self._updated_at is None else None
        state = ("checking" if self._updated_at is None else
                 "stale" if now - self._updated_at >= self.FRESH_SECONDS else None)
        if state and now >= self._retry_at:
            self.refresh()
        return self._snapshot, state

    async def close(self) -> None:
        if self._pending is not None:
            self._pending.cancel()
            await asyncio.gather(self._pending, return_exceptions=True)


SPAWN_CATALOG_KEY = web.AppKey("spawn_catalog", SpawnCatalogCache)


def shared_fetch(
    inflight: dict[tuple[str, float | None, tuple[int, int] | None], "asyncio.Task[tuple[bytes, int, str]]"],
    http_session: ClientSession,
    path: str,
    url: str,
    tmux_bin="tmux",
    *,
    timeout=None,
    poll_generation=None,
) -> "asyncio.Task[tuple[bytes, int, str]]":
    """The fetch for `url` already on its way, or a new one. The task is not
    tied to the request that started it, so a tab that closes mid-request
    does not cancel the answer the others wait for."""
    key = (url, timeout, poll_generation)
    task = inflight.get(key)
    if task is None:
        task = asyncio.create_task(fetch_proxied(http_session, path, url, tmux_bin,
                                                timeout=timeout, rotation_evidence=poll_generation is not None))
        inflight[key] = task

        def done(finished: asyncio.Task) -> None:
            if inflight.get(key) is finished:
                del inflight[key]
            if not finished.cancelled():
                finished.exception()  # retrieved, even when every waiter has gone

        task.add_done_callback(done)
    return task


# agentstack-selftest (run by the one-line install) registers two test agents
# under this program and retires them. They are not the user's agents, so the
# cockpit's roster and network leave them out; the dashboard still lists them.
SELFTEST_PROGRAM = "agentstack-selftest"


def is_selftest_entry(entry: Any) -> bool:
    return isinstance(entry, dict) and entry.get("program") == SELFTEST_PROGRAM


def hide_selftest_nodes(body: bytes) -> bytes:
    """Drop the self-test's nodes (and links touching them) from a proxied graph.

    The roster's self-test rows are dropped in prepare_agents_payload, in the
    same pass that adds the annotations."""
    try:
        payload = json.loads(body)
    except (ValueError, UnicodeDecodeError):
        return body
    if not isinstance(payload, dict):
        return body
    nodes = payload.get("nodes")
    if not isinstance(nodes, list):
        return body
    hidden = {n.get("name") for n in nodes if is_selftest_entry(n)}
    if not hidden:
        return body
    payload["nodes"] = [n for n in nodes if not is_selftest_entry(n)]
    sim = payload.get("similarity")
    if isinstance(sim, dict):
        sim["eligible"] = [n for n in sim.get("eligible", []) if n not in hidden]
        sim["pairs"] = [e for e in sim.get("pairs", []) if not hidden.intersection(e[:2])]
    for key in ("edges", "spawn"):
        links = payload.get(key)
        if isinstance(links, list):
            payload[key] = [
                link for link in links
                if not (isinstance(link, dict)
                        and (link.get("source") in hidden or link.get("target") in hidden))
            ]
    for key in ("total", "shown"):
        if isinstance(payload.get(key), int):
            payload[key] = max(0, payload[key] - len(hidden))
    return json.dumps(payload).encode()


async def proxy_dashboard(request: web.Request) -> web.Response:
    dash_path, allowed = PROXY_ROUTES[request.path]
    if request.path == "/telemetry/agents" and "days" in request.query:
        days = request.query.getall("days")
        if len(days) != 1 or days[0] not in ROSTER_DAYS:
            return web.json_response(
                {"ok": False, "error": "days must be 7, 30 or all"},
                status=400,
            )
    kept = {
        key: request.query[key]
        for key in allowed
        if key in request.query and request.query[key]
    }
    action_check = (request.path == "/telemetry/agents" and kept.get("scope") == "live"
                    and request.headers.get("X-Orrery-Action-Check") == "1")
    rotation = None
    poll_generation = None
    if request.path == "/telemetry/agents" and kept.get("scope") == "live" and not action_check:
        rotation = request.app.get(ROTATION_KEY)
        if rotation is not None:
            poll_generation = rotation.poll_generation
    def current_rotation_poll():
        return poll_generation is not None and rotation.poll_generation == poll_generation

    url = DASHBOARD_URL + dash_path
    if kept:
        url += "?" + urlencode(kept)

    http_session = request.app[HTTP_SESSION_KEY]
    headers = {"Cache-Control": "no-store"}
    try:
        if (request.path == SPAWN_CATALOG_ROUTE and "view" in request.query
                and request.query.getall("view", []) == ["models"]
                and request.query.getall("refresh", []) == ["1"]):
            # This read can ask the selected CLI for its models. Its reply omits
            # names and folders, so never replace the full picker snapshot with it.
            if not request_from_own_page(request, allow_navigation=False, strict_same_origin=True):
                return web.json_response({"ok": False, "error": "request_denied"}, status=403)
            body, status, content_type = await fetch_proxied(
                http_session, request.path, url + "?view=models&refresh=1", request.app[TMUX_BIN_KEY])
        elif request.path == SPAWN_CATALOG_ROUTE:
            (body, status, content_type), catalog_state = await request.app[SPAWN_CATALOG_KEY].read(
                fresh=request.query.get("refresh") == "1")
            if catalog_state:
                headers["X-Orrery-Catalog-State"] = catalog_state
        elif request.path in COALESCED_ROUTES:
            task = shared_fetch(request.app[PROXY_INFLIGHT_KEY], http_session, request.path, url,
                                request.app[TMUX_BIN_KEY],
                                timeout=(ACTION_ROSTER_PROXY_TIMEOUT
                                         if (action_check or request.path == "/telemetry/peer-snapshot")
                                         else None),
                                poll_generation=poll_generation)
            body, status, content_type = await asyncio.shield(task)
        elif request.path == "/telemetry/agent-history" and kept.get("include_pane_states") == "1":
            # A cold Replay can spend nearly 50 s reading pane logs. Keep
            # ordinary history lookups and dashboard polls on the short timeout.
            body, status, content_type = await fetch_proxied(
                http_session, request.path, url, request.app[TMUX_BIN_KEY], timeout=REPLAY_PANE_HISTORY_TIMEOUT)
        else:
            body, status, content_type = await fetch_proxied(http_session, request.path, url, request.app[TMUX_BIN_KEY])
        if status == 200 and request.path == "/telemetry/graph":
            body = hide_selftest_nodes(body)
        if status == 200 and request.path == "/telemetry/agents":
            from session_actions import ACTIONS_KEY
            actions = request.app.get(ACTIONS_KEY)
            action_progress = actions is not None and (actions.active or actions.recent)
            if action_progress or poll_generation is not None:
                roster = _action_object(body)
                if action_progress:
                    roster["session_actions"] = actions.progress()
                if poll_generation is not None:
                    active = actions.changing_sessions() if actions is not None else ()
                    if current_rotation_poll():
                        rotation.observe(roster, active)
                        roster["context_rotation"] = rotation.status(active)
                    roster.pop("context_rotation_evidence_version", None)
                    if isinstance(roster.get("agents"), list):
                        for agent in roster["agents"]:
                            if isinstance(agent, dict):
                                agent.pop("context_rotation_evidence", None)
                body = json.dumps(roster).encode()
        elif current_rotation_poll():
            rotation.invalidate()
        return web.Response(
            body=body,
            status=status,
            headers={**headers, "Content-Type": content_type},
        )
    except asyncio.TimeoutError:
        if current_rotation_poll():
            rotation.invalidate()
        # it is there but did not answer in time (a heavy graph, many tabs):
        # the cockpit says "slow" rather than sending people to restart it
        return web.json_response(
            {"error": "dashboard slow"},
            status=502,
        )
    except ClientError:
        if current_rotation_poll():
            rotation.invalidate()
        return web.json_response(
            {"error": "dashboard offline"},
            status=502,
        )


async def proxy_telemetry_static(request: web.Request) -> web.Response:
    """Proxy strictly allowlisted telemetry dashboard scripts with zero local copies."""
    name = request.match_info.get("name", "")
    raw_path = request.raw_path.split("?", 1)[0]
    if name not in TELEMETRY_STATIC_FILES or raw_path != f"/telemetry/static/{name}":
        return web.Response(status=404, text="Not found", headers={"Cache-Control": "no-store"})
    http_session = request.app[HTTP_SESSION_KEY]
    url = f"{DASHBOARD_URL}/{name}"
    try:
        async with http_session.get(
            url,
            timeout=ClientTimeout(total=TELEMETRY_STATIC_TIMEOUT),
            allow_redirects=False,
        ) as response:
            payload = await response.read()
            if response.status != 200:
                return web.Response(
                    status=response.status,
                    text="Not found",
                    headers={"Cache-Control": "no-store"},
                )
            content_type = "text/css; charset=utf-8" if name.endswith(".css") else "application/javascript; charset=utf-8"
            return web.Response(
                body=payload,
                status=200,
                headers={
                    "Content-Type": content_type,
                    "Cache-Control": "no-cache",
                },
            )
    except asyncio.TimeoutError:
        return web.json_response(
            {"error": "dashboard slow"},
            status=502,
            headers={"Cache-Control": "no-store"},
        )
    except (ClientError, OSError):
        return web.json_response(
            {"error": "dashboard offline"},
            status=502,
            headers={"Cache-Control": "no-store"},
        )


async def context_rotation_preview(request: web.Request) -> web.Response:
    from session_actions import ACTIONS_KEY

    rotation = request.app[ROTATION_KEY]
    rotation.configure(read_prefs())
    actions = request.app.get(ACTIONS_KEY)
    active = actions.changing_sessions() if actions is not None else ()
    packet = rotation.preview(request.query.get("candidate"), active)
    headers = {"Cache-Control": "no-store"}
    if packet is None:
        return web.json_response({"error": "candidate_unavailable"}, status=404, headers=headers)
    return web.json_response(packet, headers=headers)


async def connection_efforts(request: web.Request) -> web.Response:
    """Save only the declared effort keys of one connection."""
    try:
        if request.content_length is None or not 0 < request.content_length <= 65536:
            raise ValueError
        body = await request.json()
        if not isinstance(body, dict):
            raise ValueError
    except (ValueError, TypeError):
        return web.json_response({"ok": False, "error": "Invalid connection settings"}, status=400)
    http_session = request.app[HTTP_SESSION_KEY]
    try:
        async with http_session.post(DASHBOARD_URL + "/api/connection-efforts", json=body,
                                     headers={"Cache-Control": "no-store"}) as response:
            payload = await response.read()
            return web.Response(body=payload, status=response.status,
                                content_type="application/json")
    except (ClientError, TimeoutError, OSError):
        return web.json_response({"ok": False, "error": "dashboard offline"}, status=502)


CONVERSATION_DASHBOARD_KEY = web.AppKey("conversation_dashboard", dict)
CONVERSATION_UNCHANGED_KEY = web.AppKey("conversation_unchanged", UnchangedPolls)
# Which Mail scope the dashboard reports. A successful answer is trusted for a
# minute; a failed one is retried on the next request.
DASHBOARD_SCOPE_KEY = web.AppKey("dashboard_scope", dict)
DASHBOARD_SCOPE_SECONDS = 60.0
DASHBOARD_SCOPE_TIMEOUT = 2.0
DASHBOARD_VERSION_SECONDS = 60.0
CONVERSATION_WAIT_SECONDS = 25
CONVERSATION_WAIT_STEP = 0.25
# Held polls across every page and tab of this cockpit. Each keeps one browser
# connection open (HTTP/1.1 allows about six per host); a poll beyond the cap
# is answered at once without `held`, so its client keeps the plain interval.
CONVERSATION_MAX_HELD = 4
# A held poll this quiet may give its slot to a reader whose record changed.
CONVERSATION_QUIET_SECONDS = 2.0


async def conversation_live_agents(request: web.Request, *, not_before: float | None = None):
    """The live roster, sharing one dashboard request among History panes.

    The live roster is the dashboard's most expensive answer (about a second
    on a busy machine). A pane may join a request that is still in flight; a
    recheck after a read passes `not_before` so it only joins one that started
    after its own read finished. Nothing is kept once the answer arrives.
    """
    session=request.app[HTTP_SESSION_KEY]

    async def fetch():
        async with session.get(DASHBOARD_URL + '/api/agents?scope=live') as response:
            if response.status != 200:
                return None
            return await response.json()
    shared=request.app.get(CONVERSATION_DASHBOARD_KEY)
    if shared is None:
        payload=await fetch()
    else:
        loop=asyncio.get_running_loop();entry=shared.get('live')
        if entry is None or entry[1].done() or not_before is not None and entry[0] < not_before:
            task=asyncio.ensure_future(fetch());entry=(loop.time(),task);shared['live']=entry

            def done(finished,entry=entry):
                if shared.get('live') is entry:shared.pop('live',None)
                if not finished.cancelled():finished.exception()
            task.add_done_callback(done)
        payload=await asyncio.shield(entry[1])
    if payload is None:
        raise HistoryUnavailable('dashboard_unavailable')
    return payload


async def conversation_api_version(request: web.Request, *, hint: bool = False) -> int:
    """Dashboard API generation; a successful answer is trusted for a minute.

    `hint=True` (only to choose which binding source to try first) may answer
    with an expired value at once while one shared request refreshes it.
    Without `hint` (whether non-Codex content may be published), only a value
    confirmed within DASHBOARD_VERSION_SECONDS counts: an expired one is
    refreshed and waited for. A failed or malformed answer drops the cached
    value instead of extending it, and counts as generation 34.
    """
    shared=request.app.get(CONVERSATION_DASHBOARD_KEY)
    now=asyncio.get_running_loop().time()
    cached=shared.get('version') if shared is not None else None
    if cached and now-cached[0] < DASHBOARD_VERSION_SECONDS:
        return cached[1]

    async def fetch():
        try:
            async with request.app[HTTP_SESSION_KEY].get(DASHBOARD_URL+'/api/version') as response:
                version=await response.json() if response.status==200 else {}
        except BaseException:
            if shared is not None:shared.pop('version',None)
            raise
        value=version.get('api') if isinstance(version,dict) else None
        if isinstance(value,int) and not isinstance(value,bool):
            if shared is not None:shared['version']=(asyncio.get_running_loop().time(),value)
            return value
        if shared is not None:shared.pop('version',None)  # never extend an old value
        return 34
    if shared is None:
        return await fetch()
    task=shared.get('version_task')
    if task is None or task.done():
        task=asyncio.ensure_future(fetch());shared['version_task']=task

        def done(finished):
            if shared.get('version_task') is finished:shared.pop('version_task',None)
            if not finished.cancelled():finished.exception()
        task.add_done_callback(done)
    if hint and cached:
        return cached[1]  # a hint only: the refresh runs behind
    return await asyncio.shield(task)


CONVERSATION_STATS_KEY = web.AppKey("conversation_stats", collections.Counter)
STAT_NAMES = ("full_reads", "unchanged", "other_session_only", "held_cap_reached", "held_client_gone", "held_taken_over", "held_given_up", "pre_check_skipped",
              "recent_mismatch", "binding_route", "binding_route_fallback", "roster")


def conversation_stats(app) -> "collections.Counter":
    """This app's History counters, or a throwaway one (apps built in tests)."""
    found = app.get(CONVERSATION_STATS_KEY)
    return found if found is not None else collections.Counter()


async def serve_conversation_stats(request: web.Request) -> web.Response:
    """Counts only (no names, paths or content), for an operator to check the
    behaviour REPORT measured: held polls now, polls answered without a read,
    reads that skipped the pre-read check, route use and fallbacks."""
    stats = conversation_stats(request.app)
    shared = request.app.get(CONVERSATION_DASHBOARD_KEY) or {}
    return web.json_response(dict({key: stats[key] for key in STAT_NAMES}, held_now=shared.get('held', 0),
                                  held_cap=CONVERSATION_MAX_HELD), headers={"Cache-Control": "no-store"})


DASHBOARD_BINDING_ROUTE_API = 36
_BINDING_ROUTE_UNAVAILABLE = object()


async def conversation_binding_route(request: web.Request, name: str):
    """One agent's binding from telemetry API 36, without the live roster.

    The dashboard gives the verdict of that agent's live-roster row (the same
    binding functions) without capturing panes: about 1.3 s becomes tens of
    ms. Returns the row, None when the dashboard says the agent is not in the
    live roster, or _BINDING_ROUTE_UNAVAILABLE to use the roster instead.
    """
    url=DASHBOARD_URL+'/api/agents/'+urllib.parse.quote(name,safe='')+'/history-binding'
    async with request.app[HTTP_SESSION_KEY].get(url) as response:
        try:data=await response.json(content_type=None)
        except ValueError:return _BINDING_ROUTE_UNAVAILABLE
        status=response.status
    if status==404 and isinstance(data,dict) and data.get('ok') is False and data.get('error')=='agent_unavailable':
        return None
    if (status!=200 or not isinstance(data,dict) or data.get('ok') is not True
            or not isinstance(data.get('agent'),dict) or data['agent'].get('name')!=name):
        return _BINDING_ROUTE_UNAVAILABLE
    return data['agent']


async def approval_harness(request, bridge, pane):
    """Resolve the named agent on the server; browser claims never authorize keys."""
    if request is None or not bridge.panes:
        return None
    # A roster row describes the agent's original pane, not arbitrary splits
    # running under the same session name.
    primary = min(bridge.panes.values(), key=lambda p: (p.window_index, p.pane_index))
    if pane != primary.pane_id:
        return None
    name = bridge.config.session
    try:
        async with asyncio.timeout(3):
            payload = await conversation_live_agents(request)
        if not isinstance(payload, dict) or not isinstance(payload.get('agents'), list):
            return None
        rows = [r for r in payload.get('agents', []) if isinstance(r, dict) and r.get('name') == name]
        row = rows[0] if len(rows) == 1 else None
        if not isinstance(row, dict) or row.get('name') != name or row.get('running') is not True:
            return None
        program = row.get('program')
        provider = row.get('provider')
        if program in ('codex', 'codex-cli') and provider in ('openai', 'codex'):
            return 'codex'
        if program in ('claude', 'claude-code') and provider in ('anthropic', 'claude'):
            return 'claude'
        if program in ('hermes', 'dsh'):
            return program
        if (program in ('agy', 'antigravity', 'antigravity-cli', 'antigravity-agent', 'gemini-cli')
                and provider in ('google', 'gemini', 'agy', 'antigravity')):
            return 'agy'
    except (ClientError, asyncio.TimeoutError, ValueError, TypeError, KeyError):
        pass
    return None


def approval_coordinator(request, bridge):
    from reader_approval import ApprovalCoordinator
    coordinator = getattr(bridge, '_approval_coordinator', None)
    if coordinator is None:
        async def harness(pane):
            return await approval_harness(request, bridge, pane)
        coordinator = bridge._approval_coordinator = ApprovalCoordinator(
            bridge, harness_resolver=harness,
            record_resolver=lambda pane, partial: approval_record(request, bridge, pane))
    return coordinator


async def approval_record(request, bridge, pane):
    """The sole pending tool call behind a folded Claude Bash dialog.

    It reads the same bound transcript as the History reader. A non-primary
    pane, a stale binding, a hidden argument or more than one pending call
    yields no body, so the dialog stays on the terminal path.
    """
    if request is None or pane not in bridge.panes:
        return None
    primary = min(bridge.panes.values(), key=lambda item: (item.window_index, item.pane_index))
    if pane != primary.pane_id:
        return None
    try:
        async with asyncio.timeout(3):
            row = await conversation_bound_row(request, bridge.config.session)
            manager = await asyncio.to_thread(open_reader, row)
            reader = await asyncio.to_thread(manager.__enter__)
            try:
                def source_version(info):
                    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns

                observed = source_version(os.fstat(reader.fileno()))
                path = reader.path
                events = (await asyncio.to_thread(reader.read_page, limit=200)).get('events', [])
                pending, results = [], set()
                for event in reversed(events):
                    step = event.get('step') if isinstance(event, dict) else None
                    if not isinstance(step, dict):
                        if event.get('kind') == 'text' and event.get('role') in ('user', 'assistant'):
                            break
                        continue
                    if step.get('phase') == 'result':
                        results.add(step.get('id'))
                    elif step.get('phase') == 'call' and event.get('kind') == 'tool' and step.get('id') not in results:
                        pending.append(event)
                if len(pending) != 1:
                    return {'state': 'multiple' if pending else 'none'}
                event = pending[0]
                call_id = event['step'].get('id')
                if not isinstance(call_id, str) or not call_id:
                    return None
                artifact, raw_digest = await asyncio.to_thread(reader.record_at, event['id'])
                payload = artifact.get('payload') if isinstance(artifact, dict) else None
                if not isinstance(payload, dict) or payload.get('type') != 'function_call':
                    return None
                tool, arguments = payload.get('name'), payload.get('arguments')
                if isinstance(arguments, str):
                    arguments = json.loads(arguments)
                command = arguments.get('command') if isinstance(arguments, dict) else None
                if not isinstance(tool, str) or not isinstance(arguments, dict):
                    return None
                body = command if tool == 'Bash' and isinstance(command, str) and command.strip() else \
                    json.dumps(arguments, ensure_ascii=False, indent=2)
                if not body.strip() or len(body.encode('utf-8')) > 65536:
                    return None
                if source_version(os.fstat(reader.fileno())) != observed:
                    return None

                def still_current():
                    try:
                        current = os.stat(path, follow_symlinks=False)
                        return stat.S_ISREG(current.st_mode) and source_version(current) == observed
                    except OSError:
                        return False

                first = next((line.strip() for line in body.splitlines() if line.strip()), '')
                binding = (conversation_binding(row), observed[:2], event['id'], call_id, raw_digest.hex())
                digest = hashlib.sha256(json.dumps(binding).encode()).hexdigest()
                record = dict(state='ready', name=tool, body=body, digest=digest, still_current=still_current,
                              summary=tool + (' · ' + first[:120] if first else ''))
                description = arguments.get('description') if tool == 'Bash' else None
                if isinstance(description, str) and description.strip():
                    description = description.strip()
                    if (len(description.encode('utf-8')) <= 4096
                            and '\x00' not in description and '\ufffd' not in description):
                        record['description'] = description
                return record
            finally:
                await asyncio.to_thread(manager.__exit__, None, None, None)
    except (HistoryUnavailable, OSError, sqlite3.Error, ClientError, asyncio.TimeoutError,
            ValueError, TypeError, KeyError):
        return None


async def conversation_bound_row(request: web.Request, name: str, not_before: float | None = None) -> dict:
    shared=request.app.get(CONVERSATION_DASHBOARD_KEY)
    if shared is not None:
        # Which source to ask first: an expired generation may decide that.
        try:api=await conversation_api_version(request,hint=True)
        except (ClientError,asyncio.TimeoutError,ValueError):api=None
        if api is not None and api>=DASHBOARD_BINDING_ROUTE_API:
            # A new request each time, so a recheck always starts after its read.
            # Only an explicit agent_unavailable is authoritative; any other
            # failure, including transport errors and timeouts, uses the roster.
            try:found=await conversation_binding_route(request,name)
            except (ClientError,asyncio.TimeoutError,ValueError):found=_BINDING_ROUTE_UNAVAILABLE
            stats=conversation_stats(request.app)
            if found is not _BINDING_ROUTE_UNAVAILABLE:
                # Keep the negotiated generation for newer provider contracts.
                stats['binding_route']+=1
                return bound_agent({'agents':[found] if found else []},name,
                                   api_generation=api)
            stats['binding_route_fallback']+=1
    cached=shared.get('version') if shared is not None else None
    version=None
    if shared is not None and not (cached and asyncio.get_running_loop().time()-cached[0] < DASHBOARD_VERSION_SECONDS):
        # Ask in parallel with the roster rather than after it.
        version=asyncio.ensure_future(conversation_api_version(request))
    conversation_stats(request.app)['roster']+=1
    try:
        payload=await conversation_live_agents(request,not_before=not_before)
    except BaseException:
        if version is not None:
            version.add_done_callback(lambda task: task.cancelled() or task.exception())
        raise
    rows=payload.get('agents',[]) if isinstance(payload,dict) else []
    other=any(isinstance(row,dict) and row.get('name')==name
              and row.get('program') not in {'codex','codex-cli'} for row in rows)
    api=34
    if other:
        api=await (version if version is not None else conversation_api_version(request))
    elif version is not None:
        version.add_done_callback(lambda task: task.cancelled() or task.exception())
    return bound_agent(payload,name,api_generation=api)


def conversation_reply(name, body, *, slot=False, held=False):
    """A History answer. `hold`: this server can hold a poll (a client may ask
    for a slot at once after opening); `slot`: this request held a server
    slot, so the client may ask again at once; `held`: it really waited."""
    return web.json_response(dict(body, ok=True, agent=name, hold=True, **({'slot': True} if slot else {}),
                                  **({'held': True} if held else {})),
                             headers={"Cache-Control": "no-store"})


async def conversation_legacy_read(request, name, query, limit, wait, polls, stats, bound_row):
    """Legacy History read: hold an unchanged poll, read on a change.

    A request that got a slot returns only when this session has new content,
    when its wait ends, when its client goes away, or when REVALIDATE elapses
    while it waits. A read that finds no new content for this session (the
    same Hermes snapshot after another session wrote, or no event after the
    cursor) refreshes the stored state and goes back to waiting.
    """
    loop=asyncio.get_running_loop()
    cursor=query.get('after')
    shared=request.app.get(CONVERSATION_DASHBOARD_KEY)
    slot=held=False
    # A slot is remembered by (reader, agent): the same reader's next held
    # poll takes it over at once (the old one answers 204 and does not give
    # the slot back), so re-asking right after a user operation never meets
    # the cap before the old requests' disconnect is noticed. A reader id
    # only names a slot to take over; content is always bound-checked.
    reader=query.get('reader')
    key=(reader,name) if reader else None
    mine={'event':asyncio.Event(),'superseded':False,'evicted':False,'since':None}
    if wait and cursor is not None and polls is not None and shared is not None:
        holders=shared.setdefault('holders',{})
        previous=holders.get(key) if key else None
        if previous is not None:
            previous['superseded']=True;previous['event'].set()
            holders[key]=mine;slot=True;stats['held_taken_over']+=1
        elif shared.get('held',0)<CONVERSATION_MAX_HELD:
            shared['held']=shared.get('held',0)+1;slot=True
            if key:holders[key]=mine
        else:
            # At the cap. A reader whose record has changed takes the slot of
            # one that has waited quietly for CONVERSATION_QUIET_SECONDS: that
            # one answers "unchanged" without a slot and polls every 4 s.
            victim=None
            if key and await asyncio.to_thread(conversation_record_moved,polls,name,cursor):
                quiet=[(entry['since'],other) for other,entry in holders.items() if entry['since'] is not None
                       and not entry['superseded'] and loop.time()-entry['since']>=CONVERSATION_QUIET_SECONDS]
                victim=min(quiet,default=(None,None))[1]
            if victim is not None:
                given=holders.pop(victim);given['superseded']=given['evicted']=True;given['event'].set()
                holders[key]=mine;slot=True;stats['held_given_up']+=1
            else:stats['held_cap_reached']+=1
    deadline=loop.time()+(wait if slot else 0)
    try:
        while True:
            expired=False
            if polls is not None and cursor is not None:
                # An unchanged, recently verified record: no record read, no
                # dashboard request, no events in the reply. The lstat hint
                # only wakes the authoritative no-follow check.
                quiet=await asyncio.to_thread(polls.unchanged,name,cursor)
                hint=polls.quick(name,cursor) if quiet is not None and slot else None
                if quiet is not None and slot:mine['since']=loop.time()
                while quiet is not None and slot and loop.time()<deadline:
                    try:await asyncio.wait_for(mine['event'].wait(),min(CONVERSATION_WAIT_STEP,max(0.0,deadline-loop.time())))
                    except asyncio.TimeoutError:pass
                    held=True
                    if mine['evicted']:
                        # A reader with new content took this slot. Check this
                        # record once more: unchanged answers "unchanged" (poll
                        # again at the plain interval); a change, or an expired
                        # check, reads and answers with the content, no slot.
                        quiet=await asyncio.to_thread(polls.unchanged,name,cursor)
                        if quiet is not None:
                            return conversation_reply(name,quiet,slot=False,held=True)
                        slot=False;break
                    if mine['superseded']:
                        # The same reader asked again: its new request has this slot.
                        return web.Response(status=204)
                    if request.transport is None or request.transport.is_closing():
                        # The client went away (abort, pane or tab closed).
                        stats['held_client_gone']+=1
                        return web.Response(status=204)
                    if polls.entry(name,cursor) is None:
                        # REVALIDATE elapsed while held: ask the dashboard.
                        quiet=None;expired=True;break
                    moved=polls.quick(name,cursor)
                    if moved!=hint or loop.time()>=deadline:
                        quiet=await asyncio.to_thread(polls.unchanged,name,cursor)
                        hint=moved
                mine['since']=None
                if quiet is not None:
                    stats['unchanged']+=1
                    return conversation_reply(name,quiet,slot=slot,held=held)
                if not expired and await conversation_same_session(name,cursor,polls,stats):
                    if slot and loop.time()<deadline:continue  # only another session wrote
                    stats['unchanged']+=1
                    return conversation_reply(name,dict(polls.entry(name,cursor)['reply']),slot=slot,held=held)
            body,empty=await conversation_full_read(request,name,query,cursor,limit,polls,stats,bound_row)
            if (empty and slot and not expired and loop.time()<deadline
                    and polls.entry(name,body['after'],fresh=True) is not None):
                cursor=body['after']  # nothing new for this session: wait again
                continue
            return conversation_reply(name,body,slot=slot,held=held)
    finally:
        if slot and not mine['superseded']:
            shared['held']-=1
            if key and shared.get('holders',{}).get(key) is mine:del shared['holders'][key]


def conversation_record_moved(polls, name, cursor):
    """Has the file stored for this cursor changed? Only a reason to take a
    quiet reader's slot; the content is read and checked as usual."""
    entry=polls.entry(name,cursor,fresh=False) if isinstance(cursor,str) else None
    if entry is None:
        return False
    try:
        return bound_signature(entry['path'])!=entry['signature']
    except (HistoryUnavailable, OSError):
        return False


async def conversation_same_session(name, cursor, polls, stats):
    """Hermes: is this session unchanged although its shared state.db changed?

    Opens the recorded DB only when the binding was confirmed within
    REVALIDATE and the descriptor is the confirmed (dev, inode); reads one
    aggregate row, publishes nothing. Any doubt answers False (a full read).
    """
    entry=polls.entry(name,cursor)
    recent=polls.recent_row(name)
    if entry is None or entry.get('fingerprint') is None or recent is None:
        return False
    def check():
        signature=bound_signature(recent['row']['transcript_path'])
        with open_reader(recent['row'],expect_inode=recent['inode']) as reader:
            return polls.same_session(name,cursor,reader.session_fingerprint(),signature)
    try:same=await asyncio.to_thread(check)
    except (HistoryUnavailable,OSError,sqlite3.Error,ValueError):return False
    if same:stats['other_session_only']+=1
    return same


async def conversation_full_read(request, name, query, cursor, limit, polls, stats, bound_row):
    """One dashboard-checked read: (reply body, no new content for this session)."""
    if (query.get('before') or '').startswith('past.'):
        row=await bound_row()
        page=await asyncio.to_thread(past_conversations.older_page,row.get('past_conversations',[]),query['before'],limit)
        return dict(page,events=[past_conversations.recorded(event) for event in page['events']],provider=provider_of(row)),False
    if (cursor or '').startswith('past.') and cursor!='past..':
        row=await bound_row()
        page=await asyncio.to_thread(past_conversations.newer_page,row.get('past_conversations',[]),cursor,limit)
        return dict(page,events=[past_conversations.recorded(event) for event in page['events']],provider=provider_of(row)),False
    # A binding the dashboard confirmed after a read within REVALIDATE
    # seconds stands in for the check before this read. The check after the
    # read is never skipped, and nothing read is published before it passes;
    # a file that is not the recorded (dev, inode) is not read before a check.
    recent=polls.recent_row(name) if polls is not None else None
    if recent is not None:
        row=recent['row'];verified=recent['verified']
    else:
        row=await bound_row()
        verified=polls.clock() if polls is not None else 0.0
    signature=None
    if polls is not None:
        try:signature=await asyncio.to_thread(bound_signature,row['transcript_path'])
        except (HistoryUnavailable,OSError):signature=None
    # Keep the no-follow descriptor pinned across the authoritative recheck.
    # With a confirmed binding, the bare descriptor's (dev, inode) is compared
    # before the Reader reads any byte (its header check).
    manager=open_reader(row,**({'expect_inode':recent['inode']} if recent is not None else {}))
    try:
        reader=await asyncio.to_thread(manager.__enter__)
    except (HistoryUnavailable,OSError,sqlite3.Error):
        if recent is None:raise
        # Not the confirmed file (nothing was read) or unreadable: ask the
        # dashboard first, then open what it binds.
        polls.forget_row(name);stats['recent_mismatch']+=1
        row=await bound_row();verified=polls.clock();recent=None
        try:signature=await asyncio.to_thread(bound_signature,row['transcript_path'])
        except (HistoryUnavailable,OSError):signature=None
        manager=open_reader(row)
        reader=await asyncio.to_thread(manager.__enter__)
    if recent is not None:stats['pre_check_skipped']+=1
    digest=None
    try:
        provider=reader.provider
        stats['full_reads']+=1  # every read_page call, including one that fails
        if cursor=='past..':cursor=past_conversations.start(reader)
        result=await asyncio.to_thread(reader.read_page,before=query.get('before'),after=cursor,limit=limit)
        if row.get('past_conversations') and cursor is None and result.get('has_older') and len(result['events'])<limit:
            # Most records open with lines that are no message. Nothing older than those is an earlier message.
            first=await asyncio.to_thread(reader.read_page,before=result['before'],limit=1)
            result['has_older']=bool(first['events'] or first.get('queue_events') or first['has_older'])
        # Hermes: the digest of the very rows this page shows, from the same
        # scan (no second query; within the reader's SQLite time budget).
        fingerprint=reader.last_fingerprint if polls is not None else None
        if polls is not None and result.get('mode')=='snapshot':
            digest=hashlib.sha256(json.dumps(result['events'],sort_keys=True).encode()).hexdigest()
            previous=polls.entry(name,cursor,fresh=False)
            if previous is not None and previous['digest']==digest:
                # Same visible snapshot (another session wrote to the shared
                # DB): keep the client's rows, send no content.
                if recent is None:
                    # The dashboard confirmed this binding just before this
                    # read of the pinned file: later reads may skip that
                    # check (never the one after a read that publishes).
                    pinned=await asyncio.to_thread(os.fstat,reader.fileno())
                    polls.remember_row(name,row,(pinned.st_dev,pinned.st_ino),verified)
                return polls.remember(name,row,result,signature,verified,digest,provider=provider,fingerprint=fingerprint),True
        store=request.app.get(CONVERSATION_REFERENCES_KEY)
        if store is not None:
            candidates=[event for event in result['events'] if event['kind'] in {'tool','tool_result','mail'} or
                        event['kind']=='text' and (event['role']=='user' or may_have_image_targets(event['text']))]
            local=local_recorded_pdf_request(request)
            if candidates or local:
                scope=await asyncio.to_thread(store.decorate_all,row,reader,candidates,local_recorded_pdf=local)
                if scope:result['file_pin_scope']=scope
        checked=polls.clock() if polls is not None else 0.0
        try:
            current=await bound_row(asyncio.get_running_loop().time())
            if conversation_binding(current)!=conversation_binding(row):raise HistoryUnavailable('history_changed')
            await asyncio.to_thread(reader.assert_identity)
        except BaseException:
            # The read is discarded with the error; the next read checks the
            # dashboard before it reads.
            if polls is not None:polls.forget_row(name)
            raise
        inode=await asyncio.to_thread(lambda:(lambda st:(st.st_dev,st.st_ino))(os.fstat(reader.fileno())))
    finally:
        await asyncio.to_thread(manager.__exit__,None,None,None)
    result.setdefault('mode','cursor')
    if polls is not None:
        polls.remember_row(name,current,inode,checked)
        polls.remember(name,current,result,signature,checked,digest,provider=provider,fingerprint=fingerprint)
    result['events']=[past_conversations.recorded(event) for event in result['events']]
    if cursor is None and not result.get('has_older') and not result.get('limited') and current.get('past_conversations'):
        result.update(has_older=True,before=f"past.{current['past_conversations'][-1]['id']}.")  # Held on another provider.
    empty=(cursor is not None and query.get('before') is None and not result['events'] and not result.get('queue_events')
           and not result.get('has_newer'))
    return dict(result,provider=provider),empty


async def serve_conversation(request: web.Request) -> web.Response:
    """A read-only provider view. Browser input can select an agent, never a path.

    Legacy resolves a bound dashboard row on each read and rechecks it before
    publishing. Fresh keeps its existing protected history route and its public
    text projection; it deliberately cannot expose raw paths or byte cursors.
    """
    query = request.query
    if (set(query) - {"agent", "before", "after", "limit", "wait", "reader"}
            or any(len(query.getall(key)) != 1 for key in query)
            or "before" in query and "after" in query):
        return web.json_response({"ok": False, "error": "invalid_query"}, status=400)
    name = query.get("agent", "")
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,95}", name):
        return web.json_response({"ok": False, "error": "invalid_agent"}, status=400)
    try:
        limit = int(query.get("limit", "80"))
        if not 1 <= limit <= 200:
            raise ValueError
    except ValueError:
        return web.json_response({"ok": False, "error": "invalid_limit"}, status=400)
    try:
        wait = int(query.get("wait", "0"))
        if not 0 <= wait <= CONVERSATION_WAIT_SECONDS or wait and "after" not in query:
            raise ValueError
        if "reader" in query and (not wait or not re.fullmatch(r"[A-Za-z0-9_-]{16,64}", query["reader"])):
            raise ValueError
    except ValueError:
        return web.json_response({"ok": False, "error": "invalid_query"}, status=400)
    async def bound_row(not_before=None):
        return await conversation_bound_row(request, name, not_before)

    stats=conversation_stats(request.app)
    try:
        polls=request.app.get(CONVERSATION_UNCHANGED_KEY)
        return await conversation_legacy_read(request, name, query, limit, wait, polls, stats, bound_row)
    except HistoryUnavailable as exc:
        return web.json_response(dict(ok=False,error=str(exc),**({"reason":exc.reason} if getattr(exc,"reason","") else {}),**({"reason_code":exc.reason_code} if getattr(exc,"reason_code","") else {})), status=409 if str(exc) == "history_changed" else 400,
                                 headers={"Cache-Control": "no-store"})
    except sqlite3.Error:
        return web.json_response({"ok":False,"error":"history_unreadable"},status=400,headers={"Cache-Control":"no-store"})
    except TargetRefused:
        return web.json_response({"ok": False, "error": "history_unconfirmed"}, status=409,
                                 headers={"Cache-Control": "no-store"})
    except (ClientError, asyncio.TimeoutError, ValueError, TypeError):
        return web.json_response({"ok": False, "error": "dashboard_unavailable"}, status=502,
                                 headers={"Cache-Control": "no-store"})


def local_recorded_pdf_request(request: web.Request) -> bool:
    port=_local_port(request)
    return (isinstance(request.app.get(TMUX_BIN_KEY),LegacyTargetBoundary)
            and port is not None and _sticker_loopback_peer(request)
            and request.headers.getall('Host',[])==[f'127.0.0.1:{port}']
            and request_from_own_page(request,allow_navigation=False,strict_same_origin=True))


async def find_in_conversation(request: web.Request) -> web.Response:
    """Search one conversation. The words come in the body, so no address or access log keeps them."""
    headers={'Cache-Control':'no-store'}
    try:
        payload=await request.json()
        if (request.query or not isinstance(payload,dict) or not {'agent','words'}<=set(payload)<={'agent','words','before'}
                or any(not isinstance(value,str) for value in payload.values())
                or not conversation_find.fold(payload['words']) or len(payload['words'])>conversation_find.MAX_WORDS):
            return web.json_response({'ok':False,'error':'invalid_query'},status=400,headers=headers)
        name=payload['agent'];row=await conversation_bound_row(request,name)
        gone=threading.Event()  # The next letter typed ends this request.
        search=asyncio.create_task(asyncio.to_thread(conversation_find.find,row,payload['words'],payload.get('before'),gone.is_set))
        try:
            while not (await asyncio.wait({search},timeout=.1))[0]:
                if request.transport is None or request.transport.is_closing():gone.set()
        finally:gone.set()
        result=await search
        current=await conversation_bound_row(request,name,asyncio.get_running_loop().time())
        if conversation_binding(current)!=conversation_binding(row):raise HistoryUnavailable('history_changed')
        return web.json_response(dict(result,ok=True,agent=name),headers=headers)
    except HistoryUnavailable as exc:
        return web.json_response({'ok':False,'error':str(exc)},status=400,headers=headers)
    except TargetRefused:
        return web.json_response({'ok':False,'error':'history_unconfirmed'},status=409,headers=headers)
    except (OSError,sqlite3.Error):
        return web.json_response({'ok':False,'error':'history_unreadable'},status=400,headers=headers)
    except (ClientError,asyncio.TimeoutError):
        return web.json_response({'ok':False,'error':'dashboard_unavailable'},status=502,headers=headers)
    except (ValueError,TypeError):
        return web.json_response({'ok':False,'error':'invalid_query'},status=400,headers=headers)


async def find_in_all_conversations(request: web.Request) -> web.Response:
    """Search every recorded conversation of this computer. Telemetry reads the records; closing the request stops it."""
    headers={'Cache-Control':'no-store'}
    async def ask(payload):
        async with request.app[HTTP_SESSION_KEY].post(DASHBOARD_URL+'/api/find',json=payload,timeout=ClientTimeout(total=15)) as response:
            if response.status==404:return 502,{'ok':False,'error':'dashboard_upgrade_required'}
            return response.status,await response.json(content_type=None)
    try:
        payload=await request.json()
        if request.query or not isinstance(payload,dict) or not {'words'}<=set(payload)<={'words','next'}:raise ValueError
        search=asyncio.create_task(ask(payload))
        try:
            while not (await asyncio.wait({search},timeout=.1))[0]:
                if request.transport is None or request.transport.is_closing():break
        finally:
            if not search.done():search.cancel()
        status,result=await search
        return web.json_response(result,status=status,headers=headers)
    except (ClientError,asyncio.TimeoutError):
        return web.json_response({'ok':False,'error':'dashboard_unavailable'},status=502,headers=headers)
    except (ValueError,TypeError):
        return web.json_response({'ok':False,'error':'invalid_query'},status=400,headers=headers)


async def conversation_reference(request: web.Request, *, reveal: bool = False) -> web.Response:
    headers={'Cache-Control':'no-store','X-Content-Type-Options':'nosniff',
             'Content-Security-Policy':"default-src 'none'; frame-ancestors 'none'"}
    try:
        thumbnail=mobile=html=False
        if reveal:
            if request.query:raise PreviewUnavailable('invalid_query')
            payload=await request.json()
            if isinstance(payload,dict) and set(payload)=={'note'}:
                note=payload['note']
                if not _names_linked_pdf(note) or not local_recorded_pdf_request(request):
                    raise PreviewUnavailable('invalid_query')
                path=await asyncio.to_thread(request.app[CONVERSATION_REFERENCES_KEY].linked_pdf_path,
                                             note['document'],note['target'],wiki=note['wiki'])
                await asyncio.to_thread(reveal_in_finder,path)
                return web.json_response({'ok':True},headers=headers)
            if (not isinstance(payload,dict) or set(payload) not in ({'ref'},{'ref','html'})
                    or payload.get('html',True) is not True):raise PreviewUnavailable('invalid_query')
            ref=payload['ref']
            html=payload.get('html',False)
        else:
            if (set(request.query)-{'ref','thumbnail','mobile','html','mesh'}
                    or ('mesh' in request.query and (set(request.query)!={'ref','mesh'}
                        or len(request.query.getall('mesh'))!=1 or not re.fullmatch('[a-f0-9]{64}',request.query['mesh'])))
                    or len(request.query.getall('ref',[]))!=1
                    or any(request.query.getall(key,['1'])!=['1'] for key in ('thumbnail','mobile','html'))
                    or ('html' in request.query and ('mobile' not in request.query or 'thumbnail' in request.query))):
                raise PreviewUnavailable('invalid_query')
            ref=request.query['ref']
            thumbnail=request.query.get('thumbnail')=='1'
            mobile=request.query.get('mobile')=='1'
            html=request.query.get('html')=='1'
        if not isinstance(ref,str) or not re.fullmatch(r'[A-Za-z0-9_-]{32}',ref):raise PreviewUnavailable('invalid_reference')
        store=request.app[CONVERSATION_REFERENCES_KEY]
        name=store.owner(ref)
        row=await conversation_bound_row(request,name)
        result=await asyncio.to_thread(store.read,ref,row,reveal=reveal,thumbnail=thumbnail,mobile=mobile,
                                       local_recorded_pdf=local_recorded_pdf_request(request),
                                       **({'mesh':request.query['mesh']} if 'mesh' in request.query else {}),
                                       **({'html':True} if html else {}))
        current=await conversation_bound_row(request,name)
        if conversation_binding(row)!=conversation_binding(current):raise PreviewUnavailable('reference_expired')
        if 'mesh' in request.query:
            return web.Response(body=result,content_type='application/octet-stream',headers=headers)
        if reveal:
            if html:return web.json_response({'ok':True,'path':str(result)},headers=headers)
            # Same file-manager adapter as existing reveal-path, never serves
            # bytes and never accepts a browser path. Explicit click only.
            await asyncio.to_thread(reveal_in_finder,result)
            return web.json_response({'ok':True},headers=headers)
        return web.json_response(dict(result,ok=True),headers=headers)
    except (PreviewUnavailable,HistoryUnavailable) as exc:
        return web.json_response({'ok':False,'error':str(exc)},status=400,headers=headers)
    except (ClientError,asyncio.TimeoutError):
        return web.json_response({'ok':False,'error':'dashboard_unavailable'},status=502,headers=headers)
    except (ValueError,TypeError,OSError,sqlite3.Error,RevealUnavailable):
        return web.json_response({'ok':False,'error':'preview_unavailable'},status=400,headers=headers)


async def conversation_html(request: web.Request) -> web.Response:
    """Desktop Reader only. A clicked path is never a write grant."""
    from conversation_html import describe, image, save
    from conversation_preview import resolve_clicked_path
    headers = {'Cache-Control':'no-store'}
    try:
        if request.query or not local_recorded_pdf_request(request):
            raise PreviewUnavailable('invalid_query')
        payload = await request.json()
        if not isinstance(payload,dict) or set(payload) not in ({'ref'}, {'ref','edit'}, {'ref','image'}, {'path'}):
            raise PreviewUnavailable('invalid_query')
        store = request.app[CONVERSATION_REFERENCES_KEY]
        if 'path' in payload:
            _, path = await asyncio.to_thread(resolve_clicked_path,payload['path'])
            if path.suffix.lower()!='.html':
                raise PreviewUnavailable('preview_type_denied')
        else:
            ref = payload['ref']
            if not isinstance(ref,str) or not re.fullmatch(r'[A-Za-z0-9_-]{32}',ref):
                raise PreviewUnavailable('invalid_reference')
            name = store.owner(ref)
            row = await conversation_bound_row(request,name)
            path = await asyncio.to_thread(store.read,ref,row,reveal=True,html=True,
                                           phone_html='edit' not in payload and 'Origin' not in request.headers)
            if conversation_binding(row)!=conversation_binding(await conversation_bound_row(request,name)):
                raise PreviewUnavailable('reference_expired')
            if 'image' in payload:
                png=await asyncio.to_thread(image,store,path,payload['image'])
                return web.json_response({'ok':True,'png':png},headers=headers)
            if 'edit' in payload:
                text = await asyncio.to_thread(save,path,payload['edit'])
                result = dict(kind='html',mime='text/html',text=text)
        if 'edit' not in payload:
            result = await asyncio.to_thread(store.read_file,path,html=True)
        if 'ref' in payload:
            result.update(await asyncio.to_thread(describe,result['text']))
        return web.json_response(dict(result,ok=True,document_path=str(path)),headers=headers)
    except PreviewUnavailable as exc:
        return web.json_response({'ok':False,'error':str(exc)},status=400,headers=headers)
    except (ClientError, asyncio.TimeoutError, ValueError, TypeError, OSError, sqlite3.Error, HistoryUnavailable):
        return web.json_response({'ok':False,'error':'preview_unavailable'},status=400,headers=headers)


async def serve_conversation_preview(request: web.Request) -> web.Response:
    return await conversation_reference(request)


async def conversation_step_reference(request: web.Request, *, command: bool = False) -> web.Response:
    headers={'Cache-Control':'no-store','X-Content-Type-Options':'nosniff',
             'Content-Security-Policy':"default-src 'none'; frame-ancestors 'none'"}
    query=request.query
    refs=query.getall('ref',[])
    mobile=query.getall('mobile',[])
    if (set(query)-{'ref','mobile'} or len(refs)!=1 or mobile not in ([],['1'])
            or not re.fullmatch(r'[A-Za-z0-9_-]{32}',refs[0])):
        return web.json_response({'ok':False,'error':'invalid_query'},status=400,headers=headers)
    try:
        from mobile_access import INPUT_KEY
        if mobile and not getattr(request.app.get(INPUT_KEY), 'enabled', False):
            raise PreviewUnavailable('reference_expired')
        store=request.app[CONVERSATION_REFERENCES_KEY]
        name=store.owner(refs[0])
        row=await conversation_bound_row(request,name)
        read=store.read_step_command if command else store.read_step_diff
        result=await asyncio.to_thread(read,refs[0],row)
        current=await conversation_bound_row(request,name)
        if (conversation_binding(row)!=conversation_binding(current)
                or mobile and not getattr(request.app.get(INPUT_KEY), 'enabled', False)):
            raise PreviewUnavailable('reference_expired')
        return web.json_response(result,headers=headers,dumps=encode_step_diff)
    except (PreviewUnavailable,HistoryUnavailable):
        return web.json_response({'ok':False,'error':'reference_expired'},status=400,headers=headers)
    except (ClientError,asyncio.TimeoutError):
        return web.json_response({'ok':False,'error':'dashboard_unavailable'},status=502,headers=headers)


async def serve_conversation_diff(request: web.Request) -> web.Response:
    return await conversation_step_reference(request)


async def serve_conversation_detail(request: web.Request) -> web.Response:
    return await conversation_step_reference(request,command=True)


async def reveal_conversation_reference(request: web.Request) -> web.Response:
    return await conversation_reference(request,reveal=True)


async def mobile_sticker_document(request,store,payload):
    """Forward the relay's signed lookup. Only the dashboard supplies the path."""
    key,proof=payload['sticker'],payload['proof']
    if (not store or _is_direct_loopback(request) is None or 'Origin' in request.headers
            or 'Sec-Fetch-Site' in request.headers or not isinstance(key,str)
            or not re.fullmatch('[0-9a-f]{32}',key) or not isinstance(proof,str)
            or not re.fullmatch(r'[0-9a-f]{32}\.r\.\d{1,12}\.[0-9a-f]{64}\.[0-9a-f]{64}',proof)
            or not re.fullmatch(r'http://(?:127\.0\.0\.1|localhost):[0-9]{1,5}',DASHBOARD_URL)):
        raise PreviewUnavailable('invalid_query')
    body=json.dumps(dict(action='file',key=key),separators=(',',':')).encode()
    headers={'Content-Type':'application/json','X-Orrery-Stickers':proof}
    url=DASHBOARD_URL.replace('localhost','127.0.0.1')+'/api/mobile-stickers'
    async with request.app[HTTP_SESSION_KEY].post(url,
            data=body,headers=headers,allow_redirects=False,timeout=ClientTimeout(total=3)) as response:
        if response.status!=200:raise PreviewUnavailable('preview_unavailable')
        path=(await response.json()).get('file')
    if not path:raise PreviewUnavailable('reference_expired')
    return await asyncio.to_thread(store.sticker_document,path)


async def preview_clicked_path(request: web.Request) -> web.Response:
    """Own-page JSON POST only: preview a clicked local path."""
    headers={'Cache-Control':'no-store','X-Content-Type-Options':'nosniff',
             'Content-Security-Policy':"default-src 'none'; frame-ancestors 'none'"}
    try:
        payload=await request.json()
        mobile=request.query.getall('mobile',[])
        if (set(request.query)-{'mobile'} or mobile not in ([],['1']) or not isinstance(payload,dict)):
            raise PreviewUnavailable('invalid_query')
        store=request.app.get(CONVERSATION_REFERENCES_KEY)
        options={'store':store} if store is not None else {}
        if not mobile and set(payload)=={'path','agent','event'}:
            name=payload['agent']
            if (not local_recorded_pdf_request(request) or not isinstance(name,str)
                    or not re.fullmatch(r'[A-Za-z][A-Za-z0-9_-]{0,95}',name)):
                raise PreviewUnavailable('invalid_query')
            value=payload['path']
            try:
                row=await conversation_bound_row(request,name)
                ref=await asyncio.to_thread(store.clicked_reference,row,payload['event'],value)
            except (ValueError,OSError,RuntimeError,OverflowError,ClientError):
                # Match an already shown PDF by location only. No new read or grant.
                if not isinstance(value,str) or Path(value).suffix.lower() not in PDF_FILES:raise
                _,path=await asyncio.to_thread(resolve_clicked_path,value)
                if path.suffix.lower() not in PDF_FILES:raise
                return web.json_response(dict(ok=True,kind='pdf',**location_of(path)),headers=headers)
            return web.json_response(dict(ok=True,reference=ref),headers=headers)
        if mobile:
            if set(payload)=={'sticker','proof'}:
                result=await mobile_sticker_document(request,store,payload)
                return web.json_response(dict(result,ok=True),headers=headers)
            if set(payload) in ({'name','path'},{'name','path','event'}):
                name=payload['name']
                if not isinstance(name,str) or not re.fullmatch(r'[A-Za-z][A-Za-z0-9_-]{0,95}',name):
                    raise PreviewUnavailable('invalid_query')
                if 'event' in payload:
                    if (_is_direct_loopback(request) is None or 'Origin' in request.headers
                            or 'Sec-Fetch-Site' in request.headers):
                        raise PreviewUnavailable('invalid_query')
                    row=await phone_document_row(request,name)
                    ref=await asyncio.to_thread(store.clicked_reference,row,payload['event'],payload['path'],mobile=True)
                    return web.json_response(dict(ok=True,ref=ref['id']),headers=headers)
                options['row']=await phone_document_row(request,name)
            elif set(payload)!={'path'}:
                raise PreviewUnavailable('invalid_query')
            options['mobile']=True
        elif set(payload)!={'path'}:
            raise PreviewUnavailable('invalid_query')
        result=await asyncio.to_thread(clicked_path,payload['path'],**options)
        return web.json_response(dict(result,ok=True),headers=headers)
    except PreviewUnavailable as exc:
        return web.json_response({'ok':False,'error':str(exc)},status=400,headers=headers)
    except (HistoryUnavailable,ClientError,asyncio.TimeoutError,OSError,RuntimeError,OverflowError):
        return web.json_response({'ok':False,'error':'reference_expired'},status=400,headers=headers)
    except (ValueError,TypeError):
        return web.json_response({'ok':False,'error':'invalid_query'},status=400,headers=headers)


async def preview_mail_path(request: web.Request) -> web.Response:
    headers={'Cache-Control':'no-store','X-Content-Type-Options':'nosniff',
             'Content-Security-Policy':"default-src 'none'; frame-ancestors 'none'"}
    try:
        payload=await request.json()
        if request.query or not isinstance(payload,dict):
            raise PreviewUnavailable('invalid_query')
        store=request.app[CONVERSATION_REFERENCES_KEY]
        if set(payload)=={'path','refs'} and local_recorded_pdf_request(request):
            ref=await asyncio.to_thread(store.shown_ref,payload['path'],payload['refs'])
            return web.json_response(dict(ok=True,ref=ref),headers=headers)
        if set(payload)!={'path'}:raise PreviewUnavailable('invalid_query')
        result=await asyncio.to_thread(store.read_mail_path,payload['path'])
        return web.json_response(dict(result,ok=True),headers=headers)
    except PreviewUnavailable as exc:
        return web.json_response({'ok':False,'error':str(exc)},status=400,headers=headers)
    except PermissionError:
        return web.json_response({'ok':False,'error':'preview_permission_denied'},status=400,headers=headers)
    except (ValueError,TypeError,OSError,RuntimeError):
        return web.json_response({'ok':False,'error':'preview_unavailable'},status=400,headers=headers)


async def stream_markdown_media(request, path, headers, *, signature=None, projection=None):
    suffix='.pdf' if projection is not None else path.suffix.lower()
    with open_file(path) as (fd,info):
        if signature is not None and media_signature(info)!=signature:
            raise PreviewUnavailable('preview_changed')
        if projection is None and not media_header_matches(suffix,os.pread(fd,64,0)):
            raise PreviewUnavailable('preview_type_denied')
        size=projection.size if projection is not None else info.st_size
        start,end,status=0,size,200
        headers=dict(headers, **{'Accept-Ranges':'bytes'})
        if 'Range' in request.headers:
            try:
                bounds=request.http_range
                start=bounds.start if bounds.start>=0 else max(size+bounds.start,0)
                end=min(bounds.stop,size) if bounds.stop is not None else size
                if start>=end:
                    raise ValueError
            except (ValueError,TypeError):
                headers['Content-Range']=f'bytes */{size}'
                return web.Response(status=416,headers=headers)
            headers['Content-Range']=f'bytes {start}-{end-1}/{size}'
            status=206
        response=web.StreamResponse(status=status,headers=headers)
        response.content_type=MEDIA_MIME[suffix]
        response.content_length=end-start
        await response.prepare(request)
        if request.method!='HEAD':
            try:
                while start<end:
                    count=min(256*1024,end-start)
                    chunk=projection.read(start,count) if projection is not None else os.pread(fd,count,start)
                    if not chunk:
                        response.force_close()
                        break
                    if signature is not None and projection is None and media_signature(os.fstat(fd)) != signature:
                        response.force_close()
                        break
                    await response.write(chunk)
                    start+=len(chunk)
            except ConnectionResetError:
                return response
        return response


async def phone_document_row(request,name):
    try:
        return await conversation_bound_row(request,name)
    except HistoryUnavailable:
        raise PreviewUnavailable('reference_expired') from None


async def preview_markdown_media(request: web.Request) -> web.StreamResponse:
    headers={'Cache-Control':'no-store','X-Content-Type-Options':'nosniff',
             'Referrer-Policy':'no-referrer',
             'Content-Security-Policy':"default-src 'none'; frame-ancestors 'self'"}
    try:
        query=request.query
        store=request.app[CONVERSATION_REFERENCES_KEY]
        if (set(query)=={'media'} and len(query.getall('media'))==1
                and re.fullmatch(r'[A-Za-z0-9_-]{32}',query['media'])):
            token=query['media']
            grant=store.media_context(token)
            if isinstance(grant.origin,RecordedDesktopPdfOrigin):
                if not local_recorded_pdf_request(request):raise PreviewUnavailable('reference_expired')
                row=await conversation_bound_row(request,grant.origin.owner[0])
                await asyncio.to_thread(grant.origin.verify,row)
                if store.media_context(token) is not grant:raise PreviewUnavailable('reference_expired')
            elif isinstance(grant.origin,LinkedDesktopPdfOrigin):
                if not local_recorded_pdf_request(request):raise PreviewUnavailable('reference_expired')
                await asyncio.to_thread(store.verify_linked_pdf,grant,listed=False)
                if store.media_context(token) is not grant:raise PreviewUnavailable('reference_expired')
            elif grant.origin is not None:
                row=await phone_document_row(request,grant.origin.owner[0])
                grant=await asyncio.to_thread(store.open_phone_media,token,row)
            return await stream_markdown_media(request,grant.path,headers,signature=grant.signature,projection=grant.projection)
        if (set(query)!={'document','target','wiki'} or any(len(query.getall(key))!=1 for key in query)
                or not re.fullmatch(r'[A-Za-z0-9_-]{32}',query['document']) or query['wiki'] not in {'0','1'}):
            raise PreviewUnavailable('invalid_query')
        path=await asyncio.to_thread(store.document_media_path,query['document'],query['target'],wiki=query['wiki']=='1')
        if path.suffix.lower() in IMAGE_EXT:
            result=await asyncio.to_thread(store.read_file,path)
            return web.json_response(dict(result,ok=True),headers=headers)
        return await stream_markdown_media(request,path,headers)
    except (OSError,ValueError,RuntimeError,ClientError) as exc:
        error=str(exc) if isinstance(exc,PreviewUnavailable) else 'preview_unavailable'
        return web.json_response({'ok':False,'error':error},status=400,
                                 headers=dict(headers,**{'X-Orrery-Preview-Error':error}))


PDF_NOTE_MAX_INPUT = 16 * 1024 * 1024
PDF_NOTE_MAX_OUTPUT = 8 * 1024 * 1024
PDF_NOTE_MAX_PIXELS = 2_000_000
PDF_NOTE_MAX_EDGE = 1600
PDF_NOTE_MAX_LINKS = 500
_PDF_NOTE_WORK = threading.Lock()
_PDF_SPEECH_WORK = threading.Lock()


def _is_direct_loopback(request: web.Request) -> str | None:
    """Return normalized loopback Host if request came straight over http loopback without proxy headers."""
    transport = request.transport
    if transport is None or request.scheme != "http":
        return None
    peer = transport.get_extra_info("peername")
    local = transport.get_extra_info("sockname")
    hosts = request.headers.getall("Host", [])
    if (not isinstance(local, tuple) or len(local) < 2 or type(local[1]) is not int
            or not 1 <= local[1] <= 65535 or len(hosts) != 1):
        return None
    host = hosts[0].lower()
    if host not in {f"{name}:{local[1]}" for name in ("127.0.0.1", "localhost", "[::1]")}:
        return None
    try:
        address = ip_address(peer[0]) if isinstance(peer, tuple) and peer else None
        if address is not None and getattr(address, "ipv4_mapped", None) is not None:
            address = address.ipv4_mapped
    except (TypeError, ValueError):
        return None
    if (address is None or not address.is_loopback
            or any(name in request.headers for name in (
                "Forwarded", "X-Forwarded-For", "X-Forwarded-Host", "X-Forwarded-Proto",
                "X-Forwarded-Port", "X-Real-IP",
            ))):
        return None
    return host


def _pdf_note_from_local_page(request: web.Request) -> bool:
    host = _is_direct_loopback(request)
    origins = request.headers.getall("Origin", [])
    return (host is not None
            and request_from_own_page(request, allow_navigation=False, strict_same_origin=True)
            and len(origins) == 1 and origins[0].lower() == f"http://{host}")


def _read_pdf_note_bytes(store, document, target, wiki, *, fixed=None):
    if fixed is None:
        path = store.document_media_path(document, target, wiki=wiki)
    else:
        token, grant = fixed
        if store.media_context(token) is not grant:
            raise PreviewUnavailable("reference_expired")
        path = grant.path

    def assert_current(signature):
        if fixed is None:
            if store.document_media_path(document, target, wiki=wiki) != path:
                raise PreviewUnavailable("preview_changed")
        elif store.media_context(token) is not grant:
            raise PreviewUnavailable("reference_expired")
        with open_file(path) as (_, info):
            if media_signature(info) != signature:
                raise PreviewUnavailable("preview_changed")

    if fixed is not None and grant.projection is not None:
        assert_current(grant.signature)
        return grant.projection.read(), lambda: assert_current(grant.signature), path
    if path.suffix.lower() != ".pdf":
        raise PreviewUnavailable("preview_type_denied")
    with open_file(path) as (fd, info):
        signature = media_signature(info)
        if fixed is not None and signature != grant.signature:
            raise PreviewUnavailable("preview_changed")
        if info.st_size > PDF_NOTE_MAX_INPUT:
            raise PreviewUnavailable("preview_too_large")
        if not media_header_matches(".pdf", os.pread(fd, 64, 0)):
            raise PreviewUnavailable("preview_type_denied")
        raw = bytearray()
        while len(raw) < info.st_size:
            chunk = os.pread(fd, min(256 * 1024, info.st_size - len(raw)), len(raw))
            if not chunk:
                raise PreviewUnavailable("preview_changed")
            raw.extend(chunk)
        if media_signature(os.fstat(fd)) != signature:
            raise PreviewUnavailable("preview_changed")
        assert_current(signature)
    return raw, lambda: assert_current(signature), path


def _pdf_note_links(value, count):
    """The reader's links that stay in this document or lead to a web page."""
    links = []
    for link in value[:PDF_NOTE_MAX_LINKS] if type(value) is list else ():
        try:
            box = link["box"]
            if (type(box) is not list or len(box) != 4 or any(type(n) is not int or not 0 <= n <= 10000 for n in box)
                    or box[0] >= box[2] or box[1] >= box[3]):
                continue
            if set(link) == {"box", "url"}:
                url = link["url"]
                if (type(url) is not str or len(url) > 2048 or re.search(r"[\s\x00-\x1f\x7f]", url)
                        or urlsplit(url).scheme.lower() not in ("http", "https") or not urlsplit(url).hostname):
                    continue
            elif (set(link) != {"box", "page", "y"} or type(link["page"]) is not int or not 1 <= link["page"] <= count
                    or type(link["y"]) is not int or not 0 <= link["y"] <= 10000):
                continue
            links.append(link)
        except (ValueError, KeyError, TypeError):
            continue
    return links


def _pdf_page_reader():
    beside = HERE / "orrery-pdf-page-reader"
    reader = os.environ.get("ORRERY_PDF_PAGE_READER") or (str(beside) if beside.is_file() else "")
    return reader if os.path.isabs(reader) else None


def _pdf_page_speech(raw, page, start):
    """What is read aloud of one page, from its `start`-th visible character. Needs the page reader."""
    reader = _pdf_page_reader()
    if reader is None:
        raise PreviewUnavailable("pdf_text_unavailable")
    try:
        reply = json.loads(_run_pdf_note_renderer(
            raw, page, [reader, str(page), *([] if start is None else [str(start)])]))
        count, warnings = reply["page_count"], reply["warnings"]
        if reply["layout"] != "error" and reply["at"]:
            clips = pdf_reading.clips(reply["text"], reply["at"])
        elif reply["layout"] != "error" or warnings in (["no_text_layer"], ["page_out_of_range"], ["start_not_found"]):
            clips = []  # A picture, or past the end: reading goes on to the next page or is over.
        else:
            raise PreviewUnavailable("pdf_text_unavailable")
        # Text whose order on the page is not known is not read.
        return dict(pages=count, clips=clips, skipped=reply["layout"] == "source_order")
    except (ValueError, KeyError, TypeError):
        raise PreviewUnavailable("pdf_text_unavailable") from None


def _pdf_note_lines(raw, page):
    """Selectable text and links of one page, or none.

    The reader is the small Mac program built from app/src-tauri/helpers/pdf-page-reader.swift,
    beside this file unless the environment names another one. Without it, or for
    a scanned page, the picture still opens and area notes keep working.
    """
    reader = _pdf_page_reader()
    if reader is None:
        return None, [], []
    try:
        reply = json.loads(_run_pdf_note_renderer(raw, page, [reader, str(page), "lines"]))
        count, lines = reply["page_count"], reply["lines"]
        if reply["page"] != page or type(count) is not int or not page <= count <= 9999 or type(lines) is not list:
            return None, [], []
        for line in lines:
            box, edges = line["box"], line["x"]
            if (set(line) != {"text", "start", "box", "x"} or type(line["text"]) is not str
                    or type(line["start"]) is not int or line["start"] < 0 or len(box) != 4
                    or len(edges) != len(line["text"])
                    or any(type(n) is not int or not 0 <= n <= 10000 for n in (*box, *edges))):
                return None, [], []
        return count, lines, _pdf_note_links(reply.get("links"), count)
    except (PreviewUnavailable, ValueError, KeyError, TypeError):
        return None, [], []


def _run_pdf_note_renderer(raw, page, command=None):
    import selectors

    helper = HERE / "conversation_pdf_page.py"
    if sys.platform != "darwin" or not helper.is_file():
        raise PreviewUnavailable("pdf_renderer_unavailable")
    expires = time.monotonic() + 5.0
    try:
        proc = subprocess.Popen(
            command or [sys.executable, "-I", "-B", str(helper), str(page)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            cwd=HERE, env={"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"},
        )
    except OSError:
        raise PreviewUnavailable("pdf_renderer_unavailable") from None
    png = bytearray()
    offset = 0
    try:
        with selectors.DefaultSelector() as selector:
            os.set_blocking(proc.stdin.fileno(), False)
            os.set_blocking(proc.stdout.fileno(), False)
            selector.register(proc.stdin, selectors.EVENT_WRITE)
            selector.register(proc.stdout, selectors.EVENT_READ)
            while selector.get_map():
                left = expires - time.monotonic()
                if left <= 0:
                    raise PreviewUnavailable("pdf_render_timeout")
                for key, _ in selector.select(left):
                    fd = key.fd
                    if key.fileobj is proc.stdin:
                        try:
                            offset += os.write(fd, memoryview(raw)[offset:offset + 65536])
                        except BlockingIOError:
                            continue
                        except BrokenPipeError:
                            offset = len(raw)
                        if offset == len(raw):
                            selector.unregister(proc.stdin)
                            proc.stdin.close()
                    else:
                        try:
                            chunk = os.read(fd, min(65536, PDF_NOTE_MAX_OUTPUT + 1 - len(png)))
                        except BlockingIOError:
                            continue
                        if not chunk:
                            selector.unregister(proc.stdout)
                        else:
                            png.extend(chunk)
                            if len(png) > PDF_NOTE_MAX_OUTPUT:
                                raise PreviewUnavailable("pdf_render_failed")
        status = proc.wait(timeout=max(0.0, expires - time.monotonic()))
        if status == 65 and command:
            return bytes(png)  # The page reader says what is wrong with the page.
        if status != 0:
            raise PreviewUnavailable({
                65: "preview_type_denied", 66: "pdf_renderer_unavailable",
                67: "pdf_page_out_of_range", 68: "pdf_password_protected",
            }.get(status, "pdf_render_failed"))
        return bytes(png)
    except subprocess.TimeoutExpired:
        raise PreviewUnavailable("pdf_render_timeout") from None
    except OSError:
        raise PreviewUnavailable("pdf_render_failed") from None
    finally:
        if proc.poll() is None:
            with contextlib.suppress(ProcessLookupError):
                proc.kill()
        proc.wait()
        proc.stdin.close()
        proc.stdout.close()


def _pdf_note_result(store, document, target, wiki, *, page=None, version=None, speech=None, start=None, fixed=None, source=False):
    work = _PDF_NOTE_WORK if speech is None else _PDF_SPEECH_WORK
    if not work.acquire(blocking=False):
        raise PreviewUnavailable("pdf_preview_busy")
    try:
        if fixed is None:
            raw, assert_current, path = _read_pdf_note_bytes(store, document, target, wiki)
        else:
            raw, assert_current, path = _read_pdf_note_bytes(store, document, target, wiki, fixed=fixed)
        digest = hashlib.sha256(raw).hexdigest()
        if version is not None:
            if digest != version:
                raise PreviewUnavailable("preview_changed")
            assert_current()
            return {}
        if speech is not None:
            result = _pdf_page_speech(raw, speech, start)
            assert_current()
            return dict(result, pdf_version=digest)
        if source:
            assert_current()
            return dict(kind="pdf-source", data=base64.b64encode(raw).decode("ascii"), pdf_version=digest,
                        **(location_of(path) if fixed is None else {}))
        png = _run_pdf_note_renderer(raw, page)
        if (not isinstance(png, bytes) or not 33 <= len(png) <= PDF_NOTE_MAX_OUTPUT
                or png[:16] != b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"):
            raise PreviewUnavailable("pdf_render_failed")
        width, height = int.from_bytes(png[16:20], "big"), int.from_bytes(png[20:24], "big")
        if not (0 < width <= PDF_NOTE_MAX_EDGE and 0 < height <= PDF_NOTE_MAX_EDGE
                and width * height <= PDF_NOTE_MAX_PIXELS):
            raise PreviewUnavailable("pdf_render_failed")
        pages, lines, links = _pdf_note_lines(raw, page)
        assert_current()
        return dict(kind="pdf-page", mime="image/png", data=base64.b64encode(png).decode("ascii"),
                    page=page, width=width, height=height, pdf_version=digest, pages=pages, lines=lines, links=links,
                    # A link is resolved again for every page; a fixed file cannot move.
                    **(location_of(path) if fixed is None else {}))
    finally:
        work.release()


async def _recorded_pdf_region_grant(request, store, token, expected=None):
    if (not local_recorded_pdf_request(request) or not isinstance(token, str)
            or re.fullmatch(r"[A-Za-z0-9_-]{32}", token) is None):
        raise PreviewUnavailable("reference_expired")
    grant = store.media_context(token)
    if (type(grant.origin) is not RecordedDesktopPdfOrigin
            or (expected is not None and grant is not expected)):
        raise PreviewUnavailable("reference_expired")
    try:
        row = await conversation_bound_row(request, grant.origin.owner[0],
                                           not_before=asyncio.get_running_loop().time())
        await asyncio.to_thread(grant.origin.verify, row)
    except HistoryUnavailable:
        raise PreviewUnavailable("reference_expired") from None
    if store.media_context(token) is not grant:
        raise PreviewUnavailable("reference_expired")
    if expected is not None:
        # The PDF may have been saved again while the conversation was checked.
        with open_file(grant.path) as (_, info):
            if media_signature(info) != grant.signature:
                raise PreviewUnavailable("preview_changed")
    return grant


# Only anonymous stroke geometry, never the document, comments or attachments.
class InkDraft:
    """A bounded in-memory outbox. A claim transfers the lines to one local draft."""
    def __init__(self):
        self.rows = {}
        self.checks, self.busy = {}, set()
        self.size = 0
        self.timer = None

    def touch(self, rooms, room):
        if self.timer:
            self.timer.cancel()
        self.timer = asyncio.get_running_loop().call_later(86400, rooms.pop, room, None)

    def remember(self, peer):
        if len(self.checks) >= 48 and peer.device not in self.checks:
            self.checks.pop(next(iter(self.checks)))
        self.checks[peer.device] = peer.check

    def snapshot(self, device):
        return [data if data else [uid] for uid, (author, data, winner) in self.rows.items()
                if not data or author != device]

    def update(self, rooms, peer, delta):
        changes = {}
        size = self.size
        for entry in delta:
            if not isinstance(entry, list) or not entry:
                raise ValueError
            uid = entry[0]
            if not isinstance(uid, str) or not re.fullmatch('[0-9a-f]{48}', uid) or len(entry) not in (1, 4):
                raise ValueError
            author, old, winner = self.rows.get(uid, (peer.device, None, None))
            if author != peer.device or winner or uid in self.busy:
                continue
            if uid in changes:
                raise ValueError
            if len(entry) == 4:
                if uid in self.rows:
                    continue
                _, page, pen, raw = entry
                if not (type(page) is int and 1 <= page <= 9999 and isinstance(pen, dict)
                        and set(pen) <= {'type','color','w','alpha','dark'}
                        and pen.get('type') in (0,1,2) and 1 <= pen['w'] <= 30 and 10 <= pen['alpha'] <= 100
                        and re.fullmatch('#[0-9a-fA-F]{6}', pen['color'])
                        and isinstance(raw, str) and 0 < len(raw) <= 480000):
                    raise ValueError
                import struct
                points = base64.b64decode(raw, validate=True)
                if len(points)%8 or any(not (0 <= x <= 760 and 0 <= y <= 1000000)
                                        for x,y in struct.iter_unpack('<ff',points)):
                    raise ValueError
                if any(uid in draft.rows for draft in rooms.values()):
                    raise ValueError
                size += len(json.dumps(entry)) + 128
                changes[uid] = (author, entry, None)
            elif old:
                size -= len(json.dumps(old))
                changes[uid] = (author, None, None)
        # Leave room for the envelope on the mobile relay (1 MB).
        if size > 700000 or sum(d.size for d in rooms.values()) - self.size + size > 8388608:
            return [uid for uid in changes if uid not in self.rows]
        if changes:
            self.rows.update(changes)
            self.size = size
            self.touch(rooms, peer.room)
            event = json.dumps(['draft', [data or [uid] for uid, (_, data, _) in changes.items()]])
            for p in peer.others():
                if p.device and p.device != peer.device:
                    self.remember(p)
                    p.post(event)


async def claim_ink(request, store, ids, device, name, discard, batch=None):
    if not isinstance(ids, list) or not (0 if batch else 1) <= len(ids) <= 4000 or len(set(ids)) != len(ids):
        raise ValueError
    wanted = set(ids)
    take = [(room,d,keys) for room,d in store.ink_rooms.items() if (keys:=wanted.intersection(d.rows))]
    if sum(len(keys) for _,_,keys in take) != len(ids):
        return False
    for room,d,keys in take:
        if (room[3][0] if room[3] else None) != name or device not in d.checks:
            return False
        if discard and any(d.rows[k][0] != device for k in keys):
            return False
    async def valid():
        for room,d,_ in take:
            await d.checks[device](request)
            if await asyncio.to_thread(_ink_stamp,room[0]) != room[2]:
                return False
        return all(store.ink_rooms.get(room) is d and not keys.intersection(d.busy)
                   and all(d.rows[k][1] for k in keys) for room,d,keys in take)
    def consume():
        for room,d,keys in take:
            for k in keys:
                author,data,_ = d.rows[k]
                d.size -= len(json.dumps(data))
                d.rows[k] = (author,None,None if discard else device)
            d.touch(store.ink_rooms,room)
            event = json.dumps(['draft', [[k] for k in keys]])
            for p in list(store.ink_peers.values()):
                if p.room == room and p.device and p.device != device:
                    p.post(event)
    if not await valid():
        return False
    if batch:
        await batch('claim',None)
    if discard:
        consume()
        return True
    # Preparation is read-only. Only the actual terminal writer owns the batch.
    if len(store.ink_tickets) >= 128:
        return False
    token = secrets.token_hex(24)
    result = fingerprint = None
    writing = False
    def release():
        for _,d,keys in take:
            d.busy.difference_update(keys)
    def expire():
        store.ink_tickets.pop(token,None)
        if not batch and not writing and result in ('unknown','drafted'):
            release()
    async def deliver(write,args,options):
        nonlocal result, fingerprint, writing
        identity = hashlib.sha256(json.dumps(args).encode()).digest()
        if result:
            return result if identity == fingerprint else 'refused'
        try:
            if not await valid() or token not in store.ink_tickets:
                return 'refused'
        except (KeyError, ValueError, OSError, ClientError, HistoryUnavailable, PreviewUnavailable):
            return 'refused'
        for _,d,keys in take:
            d.busy.update(keys)
        if batch:
            if writing or result:
                release()
                return 'refused'
            try:
                await batch('busy',token)
                try:
                    await batch('verify',token)
                    paste.require(token in store.ink_tickets,'forbidden')
                except Exception:
                    await batch('release',token)
                    raise
            except (ValueError, KeyError, OSError, ClientError, HistoryUnavailable, paste.Refusal, asyncio.TimeoutError):
                release()
                return 'refused'
        result, fingerprint, writing = 'unknown', identity, True
        try:
            status = await write(*args,**options)
            if status == 'accepted':
                consume()
            result = status if status in ('accepted','unknown','drafted') else None
            return status
        except TargetRefused:
            result = None
            raise
        finally:
            writing = False
            if batch:
                final = 'sent' if result=='accepted' else 'unknown' if result else 'release'
                try:
                    await asyncio.shield(batch(final,token))
                except (OSError, paste.Refusal):
                    # An interrupted finalization leaves the durable busy record frozen.
                    pass
            if result not in ('unknown','drafted') or not batch and token not in store.ink_tickets:
                release()
    store.ink_tickets[token] = (name,deliver)
    asyncio.get_running_loop().call_later(60,expire)
    return token


class InkPeer:
    device = None
    refresh_seconds = 10

    def __init__(self, peers, key, owner, room, check, request):
        self.peers, self.key, self.owner, self.room = peers, key, owner, room
        self.id, self.pending, self.size = secrets.token_hex(12), [], 0
        self.monitor = asyncio.create_task(self.watch(check, request))
        self.ready, self.waiting = asyncio.Event(), False
        self.expire = asyncio.get_running_loop().call_later(45, self.close)

    async def watch(self, check, request):
        # Keep dashboard I/O off the delivery path. Allow one missed refresh.
        missed = False
        while True:
            await asyncio.sleep(self.refresh_seconds)
            try:
                await asyncio.wait_for(check(request), 10)
                missed = False
            except (ClientError, OSError, HistoryUnavailable) as exc:
                if missed or str(exc) in ('agent_unavailable', 'history_stale'):
                    break
                missed = True
            except Exception:
                break
        self.close()

    async def validate(self):
        if await asyncio.to_thread(_ink_stamp, self.room[0]) != self.room[2] or self.peers.get(self.key) is not self:
            raise ValueError

    def others(self):
        return [p for p in self.peers.values() if p is not self and p.room == self.room]

    def post(self, event):
        self.size += len(event)
        if self.size > 2_000_000 or len(self.pending) >= 256:
            return self.close()  # slow subscriber must rejoin for a fresh snapshot
        self.pending.append(event)
        self.ready.set()

    def close(self, replacing=False):
        if self.peers.get(self.key) is self:
            del self.peers[self.key]
            self.monitor.cancel()
            self.expire.cancel()
            self.ready.set()
            for p in (() if replacing else self.others()):
                p.post(json.dumps(['left', self.id]))

    async def wait(self):
        if self.waiting:
            raise ValueError
        self.waiting = True
        self.expire.cancel()
        self.expire = asyncio.get_running_loop().call_later(45, self.close)
        try:
            with contextlib.suppress(asyncio.TimeoutError):
                await asyncio.wait_for(self.ready.wait(), 11)
            await self.validate()
            batch, n = [], 0
            while self.pending and n < 256000:
                batch.append(self.pending.pop(0))
                n += len(batch[-1])
            self.size -= n
            if not self.pending:
                self.ready.clear()
            return batch
        finally:
            self.waiting = False


def _ink_stamp(path):
    with open_file(path) as (_, info):
        return media_signature(info)


async def ink_room(request, store, target, name, session=None):
    from conversation_preview import resolve_clicked_path
    version = target.pop('version')
    if not isinstance(version, str) or not re.fullmatch('[0-9a-f]{64}', version):
        raise ValueError
    mobile = name is not None
    ref, media = target.get('ref'), target.get('media')
    grant = row = origin = None
    if set(target) == {'ref'}:
        row = await conversation_bound_row(request, store.owner(ref))
        path, data, origin = await asyncio.to_thread(store.read, ref, row, mobile=mobile,
                                                     raw_image=True, with_image_path=True)
    elif set(target) == {'path'}:
        if mobile:
            row = await phone_document_row(request, name)
        _, path = await asyncio.to_thread(resolve_clicked_path, target['path'])
        data = await asyncio.to_thread(store.read_file, path, raw_image=True)
    elif set(target) == {'media'}:
        grant = store.media_context(media)
        if grant.projection or grant.path.suffix.lower() != '.pdf':
            raise ValueError
        if isinstance(grant.origin, RecordedDesktopPdfOrigin):
            if mobile:
                raise ValueError
            await _recorded_pdf_region_grant(request, store, media)
            origin = grant.origin
        elif isinstance(grant.origin, LinkedDesktopPdfOrigin):
            if mobile or not local_recorded_pdf_request(request):
                raise ValueError
            await asyncio.to_thread(store.verify_linked_pdf, grant, listed=False)
        elif grant.origin is not None:
            row = await phone_document_row(request, grant.origin.owner[0])
            await asyncio.to_thread(store.open_phone_media, media, row)
            origin = grant.origin
        data, _, path = await asyncio.to_thread(_read_pdf_note_bytes, store, None, None, True, fixed=(media, grant))
    elif not mobile and set(target) in ({'document','target'}, {'document','target','wiki'}):
        args = target['document'], target['target'], target.get('wiki', True)
        path = await asyncio.to_thread(store.document_media_path, *args[:2], wiki=args[2])
        if path.suffix.lower() == '.pdf':
            data, _, path = await asyncio.to_thread(_read_pdf_note_bytes, store, *args)
        else:
            data = await asyncio.to_thread(store.read_file, path, raw_image=True)
    else:
        raise ValueError

    stamp = await asyncio.to_thread(_ink_stamp, path)
    if (grant and stamp != grant.signature) or (await asyncio.to_thread(hashlib.sha256, data)).hexdigest() != version:
        raise ValueError
    # File tabs use the active composer's draft. A recorded preview already
    # carries its verified transcript binding, including desktop PDF grants.
    bound = conversation_binding(row) if row else origin.owner if origin else None
    if mobile and bound and bound[0] != name:
        raise ValueError
    if (name or session) and (not bound or bound[0] != (name or session)):
        bound = conversation_binding(await conversation_bound_row(request, name or session))

    async def check(req):
        if ref:
            store.owner(ref)
        if media and store.media_context(media) is not grant:
            raise ValueError
        if bound:
            current = await conversation_bound_row(req, bound[0])
            if conversation_binding(current) != bound:
                raise ValueError
            if origin:
                if origin.owner != bound:
                    current = await conversation_bound_row(req, origin.owner[0])
                await asyncio.to_thread(origin.verify, current)
        if grant and isinstance(grant.origin, LinkedDesktopPdfOrigin):
            await asyncio.to_thread(store.verify_linked_pdf, grant, listed=False)
        elif 'document' in target and await asyncio.to_thread(store.document_media_path,*args[:2],wiki=args[2]) != path:
            raise ValueError
    return (path, version, stamp, bound), check


def paste_error(code):
    return web.json_response({'ok':False,'error':code},status=paste.STATUS[code],headers={'Cache-Control':'no-store'})


def paste_broker(store):
    if not hasattr(store,'paste_broker'):
        store.paste_broker = paste.Broker()
    return store.paste_broker


async def paste_binding(request,name,target=None):
    from session_actions import mail_instance_key
    # The compact History binding omits scope and foreground launch identity.
    payload = await conversation_live_agents(request,not_before=asyncio.get_running_loop().time())
    row = bound_agent(payload,name,api_generation=await conversation_api_version(request))
    instance = mail_instance_key(row.get('mail_instance_id'))
    agent = row.get('mail_agent_id')
    mode = payload.get('scope_mode')
    if mode == SCOPE_INSTANCE:
        paste.require(payload.get('scope') == 'live' and
                      mail_instance_key(payload.get('mail_instance_id')) == instance, 'forbidden')
        scope = [mode, instance]
    else:
        project = payload.get('project_key')
        paste.require(mode == SCOPE_PROJECT and isinstance(project, str) and project.strip()
                      and row.get('project_key', project) == project, 'forbidden')
        scope = [mode, project]
    revision = row.get('session_action_revision')
    paste.require(row.get('name')==name and row.get('running') is True and row.get('history_binding')=='bound'
                  and row.get('history_session_id') and row.get('transcript_path') and row.get('created')
                  and paste.opaque(revision,64)
                  and paste.opaque(instance,32) and paste.integer(agent),'forbidden')
    if target:
        paste.require(instance==target['mail_instance_id'] and agent==target['mail_agent_id'],'forbidden')
    binding = [os.uname().nodename, scope, instance, agent, revision, conversation_binding(dict(row,mail_instance_id=instance))]
    return hashlib.sha256(paste.packed(binding)).hexdigest()


async def pasted_request(request, original=True):
    try:
        mobile = request.raw_path.endswith('?mobile=1')
        path = '/telemetry/conversation/'+('pasted-image' if original else 'ink')
        paste.require(request.raw_path==path+('?mobile=1' if mobile else ''))
        h = request.headers
        if mobile:
            paste.require(_is_direct_loopback(request) is not None and request.remote=='127.0.0.1'
                          and not any(k.lower().startswith(('sec-fetch-','x-orrery-','x-forwarded-')) or
                                      k.lower() in {'origin','cookie','authorization','proxy-authorization'} for k in h),'forbidden')
        else:
            paste.require(_pdf_note_from_local_page(request),'forbidden')
        paste.require(len(h.getall('Content-Length',[]))==1 and request.content_type=='application/json'
                      and len(h.getall('Content-Type',[]))==1 and h.getall('Accept',[])==['application/json']
                      and not ('Transfer-Encoding' in h or 'Content-Encoding' in h)
                      and (request.charset or 'utf-8').lower()=='utf-8')
        limit = 14000000 if original else 550000
        paste.require(request.content_length<=limit,'image_limit' if original else 'notes_limit')
        raw = await request.content.readexactly(request.content_length) if original else await request.read()
        body = json.loads(raw.decode('utf-8'),object_pairs_hook=paste.unique)
        name = paste.validate(body,mobile,original)
        store = request.app[CONVERSATION_REFERENCES_KEY]
        broker = paste_broker(store)
        key,device,op = body['key'],body['device'],body['action']
        identity = (mobile,name,device)
        room = await paste_binding(request,name,body.get('target'))
        for k,p in list(broker.clients.items()):
            if not p.waiting and (time.monotonic()-p.last>90 or p.expired()):
                broker.clients.pop(k)
        if op=='join':
            state = await broker.change(room)
            paste.require(key not in broker.clients and key not in store.ink_peers and len(broker.clients)<48,'busy')
            peer = broker.clients[key] = paste.Subscription(room,identity,state)
            result = dict(pasted=1,room=room,seq=peer.seq,items=list(peer.items.values()))
        else:
            peer = broker.clients.get(key)
            def authorized():
                paste.require(peer and not peer.expired() and broker.clients.get(key) is peer and peer.identity==identity
                              and peer.room==room==body['room'],'forbidden')
            authorized()
            peer.last = time.monotonic()
            async def recheck():
                paste.require(await paste_binding(request,name)==room,'forbidden')
                authorized()
            if op=='leave':
                broker.clients.pop(key)
                peer.wake.set()
                result = {}
            elif op=='wait':
                paste.require(not peer.waiting,'busy')
                peer.waiting = True
                try:
                    try:
                        await asyncio.wait_for(peer.wake.wait(),11)
                    except asyncio.TimeoutError:
                        await broker.change(room)
                    await recheck()
                    result = peer.drain()
                finally:
                    peer.waiting = False
            elif op=='claim':
                async def batch(phase,token):
                    if phase=='verify':
                        await recheck()
                        return
                    if phase in ('claim','busy'):
                        await recheck()
                    await broker.change(room,phase,body=body['pastes'],ticket=token)
                taken = await claim_ink(request,store,body['ids'],device,name,False,batch)
                paste.require(taken,'version_conflict')
                result = dict(taken=taken)
            else:
                registration = (room,body.get('id'))
                if op=='put':
                    paste.require(registration not in broker.registering,'busy')
                    broker.registering[registration] = device
                    try:
                        image = await asyncio.to_thread(paste.inspect_image,body)
                        await recheck()
                        result = await broker.change(room,op,body=body,device=device,image=image)
                    finally:
                        broker.registering.pop(registration,None)
                else:
                    if op=='remove' and not body['rev']:
                        paste.require(broker.registering.get(registration,device)==device,'forbidden')
                    result = await broker.change(room,op,body=body.get('delta',body),device=device)
                if op=='get':
                    await recheck()
        payload = paste.packed(dict(ok=True,**result))
        paste.require(len(payload)<=(14000000 if original else 1000000),'image_limit' if original else 'notes_limit')
        return web.Response(body=payload,content_type='application/json',headers={'Cache-Control':'no-store'})
    except paste.Refusal as error:
        return paste_error(str(error))
    except HistoryUnavailable:
        return paste_error('forbidden')
    except (KeyError,TypeError,ValueError,OverflowError,RecursionError,asyncio.IncompleteReadError):
        return paste_error('invalid_request')
    except (OSError,RuntimeError,ClientError,asyncio.TimeoutError):
        return paste_error('unavailable')


async def preview_ink(request):
    if request.content_length and request.content_length>550000:
        return paste_error('notes_limit')
    try:
        envelope = json.loads((await request.read()).decode("utf-8"),object_pairs_hook=paste.unique)
        if isinstance(envelope,dict) and ('room' in envelope or 'pastes' in envelope
                or isinstance(envelope.get('target'),dict) and 'pasted' in envelope['target']
                or envelope.get('key') in getattr(getattr(request.app[CONVERSATION_REFERENCES_KEY],'paste_broker',None),'clients',{})):
            return await pasted_request(request,False)
    except (paste.Refusal,ValueError,TypeError,KeyError,RecursionError,web.HTTPRequestEntityTooLarge):
        return paste_error('invalid_request')
    headers = {'Cache-Control':'no-store'}
    try:
        mobile = request.query_string == 'mobile=1'
        if mobile:
            if _is_direct_loopback(request) is None or 'Origin' in request.headers or 'Sec-Fetch-Site' in request.headers:
                raise ValueError
        elif request.query or not _pdf_note_from_local_page(request):
            raise ValueError
        body = await request.json()
        name = body['name'] if mobile else None
        if mobile and (not isinstance(name, str) or not re.fullmatch('[A-Za-z][A-Za-z0-9_-]{0,95}', name)):
            raise ValueError
        key, action = body['key'], body['action']
        if not isinstance(key, str) or not re.fullmatch('[a-f0-9]{48}', key):
            raise ValueError
        store = request.app[CONVERSATION_REFERENCES_KEY]
        peers, result = store.ink_peers, {}
        rooms = store.ink_rooms
        device = body.get('device')
        if device is not None and not re.fullmatch('[0-9a-f]{48}', device):
            raise ValueError
        if action in ('claim', 'discard') and device:
            taken = await claim_ink(request, store, body['ids'], device, name if mobile else body.get('session'), action == 'discard')
            return web.json_response({'ok': True, 'taken': taken}, headers=headers)
        if action == 'join':
            client = body['client']
            if not isinstance(client,str) or not re.fullmatch('[a-f0-9]{48}', client):
                raise ValueError
            session = body.get('session')
            if session is not None and (mobile or not isinstance(session, str)):
                raise ValueError
            room, check = await ink_room(request, store, body['target'], name, session)
            if key in peers or len(peers) >= 48:
                raise ValueError
            if device and room not in rooms and len(rooms) >= 128:
                raise ValueError
            peer = InkPeer(peers, key, (name, client), room, check, request)
            peer.device, peer.check = device, check
            if device:
                if room in rooms:
                    rooms[room].remember(peer)
                result['draft'] = rooms[room].snapshot(device) if room in rooms else []
                result['own'] = [uid for uid,(author,data,_) in rooms[room].rows.items()
                                 if author == device and data] if room in rooms else []
            for old in list(peers.values()):
                if old.owner == peer.owner and old.room == room:
                    peer.id = old.id
                    old.close(replacing=True)
            peers[key] = peer
            result['others'] = []
            for p in peer.others():
                result['others'].append(p.id)
                p.post(json.dumps(['join', peer.id]))
        else:
            peer = peers[key]
            if peer.owner[0] != name:
                raise ValueError
            if action == 'leave':
                peer.close()
            elif action == 'wait':
                result['events'] = await peer.wait()
            elif action == 'push' and peer.device:
                await peer.validate()
                if peer.room not in rooms and len(rooms) >= 128:
                    raise ValueError
                draft = rooms.get(peer.room) or InkDraft()
                draft.remember(peer)
                result['full'] = draft.update(rooms, peer, body['delta'])
                if draft.size:
                    rooms[peer.room] = draft
            elif action == 'push':
                event = json.dumps(['ink',peer.id,body['delta']], separators=(',',':'), allow_nan=False)
                if len(event) > 512000:
                    raise ValueError
                await peer.validate()
                for p in peer.others():
                    p.post(event)
            else:
                raise ValueError
        return web.json_response(dict(ok=True,**result), headers=headers)
    except (ValueError, KeyError, TypeError, OSError, RuntimeError, ClientError, HistoryUnavailable, PreviewUnavailable):
        return web.json_response({'ok':False}, status=400, headers=headers)


async def preview_image_region(request: web.Request) -> web.Response:
    """Verify an image's SHA-256 and optionally crop a normalized [0..10000] area."""
    headers = {'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff',
               'Content-Security-Policy': "default-src 'none'; frame-ancestors 'none'"}
    try:
        mobile = request.query.getall('mobile', [])
        if set(request.query) - {'mobile'} or mobile not in ([], ['1']):
            raise PreviewUnavailable('invalid_query')
        is_mobile = bool(mobile)
        if is_mobile:
            if (_is_direct_loopback(request) is None
                    or request.headers.get('Origin') is not None
                    or request.headers.get('Sec-Fetch-Site') is not None):
                return web.json_response({'ok': False, 'error': 'request_denied'}, status=403, headers=headers)
        elif not _pdf_note_from_local_page(request):
            return web.json_response({'ok': False, 'error': 'local_browser_required'}, status=403, headers=headers)
        payload = await request.json()
        if not isinstance(payload, dict):
            raise PreviewUnavailable('invalid_query')
        version = payload.get('image_version')
        if not isinstance(version, str) or re.fullmatch(r'[0-9a-f]{64}', version) is None:
            raise PreviewUnavailable('invalid_query')
        box = payload.get('box')
        store = request.app[CONVERSATION_REFERENCES_KEY]
        keys = set(payload) - {'box'}
        if keys == {'ref', 'image_version'}:
            ref = payload['ref']
            if not isinstance(ref, str) or not re.fullmatch(r'[A-Za-z0-9_-]{32}', ref):
                raise PreviewUnavailable('invalid_reference')
            name = store.owner(ref)
            row = await conversation_bound_row(request, name)
            raw = await asyncio.to_thread(store.read_image_bytes, ref, row)
            current = await conversation_bound_row(request, name)
            if conversation_binding(row) != conversation_binding(current):
                raise PreviewUnavailable('reference_expired')
        elif keys == ({'name', 'path', 'image_version'} if is_mobile else {'path', 'image_version'}):
            if is_mobile:
                name = payload['name']
                if not isinstance(name, str) or not re.fullmatch(r'[A-Za-z][A-Za-z0-9_-]{0,95}', name):
                    raise PreviewUnavailable('invalid_query')
                await phone_document_row(request, name)
            original, path = await asyncio.to_thread(resolve_clicked_path, payload['path'])
            if path.suffix.lower() not in IMAGE_EXT:
                raise PreviewUnavailable('preview_type_denied')
            raw = await asyncio.to_thread(store.read_file, path, raw_image=True)
            if await asyncio.to_thread(lambda: original.resolve(strict=True)) != path:
                raise PreviewUnavailable('preview_changed')
        elif keys == {'document', 'target', 'wiki', 'image_version'}:
            doc, target, wiki = payload['document'], payload['target'], payload['wiki']
            if (not isinstance(doc, str) or not re.fullmatch(r'[A-Za-z0-9_-]{32}', doc)
                    or not isinstance(target, str) or not 0 < len(target) <= 2000
                    or type(wiki) is not bool):
                raise PreviewUnavailable('invalid_query')
            if is_mobile:
                row = await phone_document_row(request, store.phone_document_owner(doc))
                context = await asyncio.to_thread(store.document_context, doc, mobile=True, row=row)
                path = await asyncio.to_thread(store.resolve_document_attachment, context, target, wiki=wiki)
            else:
                path = await asyncio.to_thread(store.document_media_path, doc, target, wiki=wiki)
            if path.suffix.lower() not in IMAGE_EXT:
                raise PreviewUnavailable('preview_type_denied')
            raw = await asyncio.to_thread(store.read_file, path, raw_image=True)
        else:
            raise PreviewUnavailable('invalid_query')
        result = await asyncio.to_thread(crop_image_region, raw, expected_version=version, box=box,
                                         max_pixels=store.max_pixels, mobile=is_mobile)
        return web.json_response(dict(result, ok=True), headers=headers)
    except (PreviewUnavailable, HistoryUnavailable) as exc:
        code = str(exc)
        return web.json_response({'ok': False, 'error': code, **({'code': code} if code == 'reference_expired' else {})},
                                 status=400, headers=headers)
    except (ClientError, asyncio.TimeoutError):
        return web.json_response({'ok': False, 'error': 'dashboard_unavailable'}, status=502, headers=headers)
    except (OSError, ValueError, TypeError, RuntimeError, sqlite3.Error):
        return web.json_response({'ok': False, 'error': 'preview_unavailable'}, status=400, headers=headers)


async def preview_markdown_note(request: web.Request) -> web.Response:
    headers={'Cache-Control':'no-store','X-Content-Type-Options':'nosniff'}
    try:
        payload=await request.json()
        mobile=request.query.getall('mobile',[])
        if set(request.query)-{'mobile'} or mobile not in ([],['1']) or not isinstance(payload,dict):
            raise PreviewUnavailable('invalid_query')
        document=payload.get('document')
        pdf_keys = set(payload) & {"pdf_page", "pdf_version", "pdf_speech", "pdf_source"}
        media_pdf = bool(pdf_keys) and "media" in payload
        if not media_pdf and (not isinstance(document,str) or not re.fullmatch(r'[A-Za-z0-9_-]{32}',document)):
            raise PreviewUnavailable('invalid_query')
        store=request.app[CONVERSATION_REFERENCES_KEY]
        if pdf_keys:
            if mobile or request.query_string or not _pdf_note_from_local_page(request):
                return web.json_response({"ok":False,"error":"local_browser_required"}, status=403, headers=headers)
            fields = {"document", "target"} | pdf_keys
            start = payload.pop("start", None) if "pdf_speech" in pdf_keys else None
            if start is not None and (type(start) is not int or not 0 <= start < 100_000):
                raise PreviewUnavailable("invalid_query")
            target, wiki = payload.get("target"), payload.get("wiki", True)
            if len(pdf_keys) != 1:
                raise PreviewUnavailable("invalid_query")
            if media_pdf:
                if set(payload) != ({"media"} | pdf_keys):
                    raise PreviewUnavailable("invalid_query")
            elif (set(payload) not in (fields, fields | {"wiki"})
                  or not isinstance(target, str) or not 0 < len(target) <= 2000
                  or type(wiki) is not bool):
                raise PreviewUnavailable("invalid_query")
            if "pdf_source" in pdf_keys:
                if payload["pdf_source"] is not True or not PDFJS_FILES:
                    raise PreviewUnavailable("invalid_query")
                options = {"source": True}
            elif "pdf_version" not in pdf_keys:
                (page,) = (payload[key] for key in pdf_keys)
                if type(page) is not int or not 1 <= page <= 9999:
                    raise PreviewUnavailable("invalid_query")
                options = {"page": page} if "pdf_page" in pdf_keys else {"speech": page, "start": start}
            else:
                version = payload["pdf_version"]
                if not isinstance(version, str) or re.fullmatch(r"[0-9a-f]{64}", version) is None:
                    raise PreviewUnavailable("invalid_query")
                options = {"version": version}
            if media_pdf:
                media = payload["media"]
                grant = await _recorded_pdf_region_grant(request, store, media)
                options["fixed"] = (media, grant)
            result = await asyncio.to_thread(_pdf_note_result, store, document, target, wiki, **options)
            if media_pdf:
                await _recorded_pdf_region_grant(request, store, media, expected=grant)
            return web.json_response(dict(result,ok=True),headers=headers)
        row=await phone_document_row(request,store.phone_document_owner(document)) if mobile else None
        if (set(payload)=={'document','target'} or (set(payload)=={'document','target','wiki'} and payload['wiki'] is False)):
            target=payload['target']
            if not isinstance(target,str) or not 0<len(target)<=2000:
                raise PreviewUnavailable('invalid_query')
            result=await asyncio.to_thread(store.read_document_link,document,target,
                                           wiki=payload.get('wiki',True),mobile=bool(mobile),row=row)
        elif set(payload)=={'document','links'}:
            links=payload['links']
            if not isinstance(links,list) or not 1<=len(links)<=128:
                raise PreviewUnavailable('invalid_query')
            for link in links:
                target=link['target'] if isinstance(link,dict) and set(link)=={'target'} else link
                if not isinstance(target,str) or not 0<len(target)<=2000:
                    raise PreviewUnavailable('invalid_query')
            result=dict(available=await asyncio.to_thread(store.document_links,document,links,mobile=bool(mobile),row=row))
        elif (mobile and set(payload)=={'document','target','wiki','media'}
              and isinstance(payload['target'],str) and type(payload['wiki']) is bool
              and payload['media'] in ('image','pdf','video')):
            result=await asyncio.to_thread(store.read_phone_attachment,document,payload['target'],
                                           wiki=payload['wiki'],kind=payload['media'],row=row)
        else:
            raise PreviewUnavailable('invalid_query')
        return web.json_response(dict(result,ok=True),headers=headers)
    except (OSError,ValueError,RuntimeError,ClientError) as exc:
        error=str(exc) if isinstance(exc,PreviewUnavailable) else 'preview_unavailable'
        return web.json_response({'ok':False,'error':error},status=400,headers=headers)


def probe_reader_path(text):
    """Bounded literal existence checks; no reads or ellipsis directory walks."""
    if (not isinstance(text,str) or not text.startswith(('/', '~/')) or len(text)>2000
            or re.search(r'[\x00-\x1f\x7f]',text)):return None
    # Long prose must not consume every slot before the filename boundary.
    # Try the full text, spaces and ASCII-to-Unicode transitions first, then
    # remaining Unicode positions. Keep the longest match within 64 stats.
    primary={len(text)}
    other=set()
    for i,ch in enumerate(text):
        if ch==' ' or not ch.isascii() and i>0 and text[i-1].isascii():primary.add(i)
        if not ch.isascii():other.add(i)
    ends=sorted(primary,reverse=True)+sorted(other-primary,reverse=True)
    best=None;seen=set();attempts=0
    for end in ends:
        # A slash before a path component is not a prose boundary. Explicit
        # directory paths (whole input or followed by whitespace) stay valid.
        if end<len(text) and text[end-1:end]=='/' and not text[end].isspace():continue
        shown=text[:end].rstrip(' .,;:!?')
        if len(shown)<2 or shown in seen or best and len(shown)<=len(best['shown']):continue
        seen.add(shown);attempts+=1
        try:
            path=Path(shown).expanduser()
            if path.exists():
                best={'shown':shown,'path':str(path)}
                if end==len(text):return best
        except (OSError,ValueError):pass
        if attempts>=64:break
    return best


async def probe_conversation_paths(request: web.Request) -> web.Response:
    try:
        payload=await request.json()
        texts=payload.get('texts') if isinstance(payload,dict) else None
        if (request.query or not isinstance(payload,dict) or not {'texts'}<=set(payload)<={'texts','vault'}
                or not isinstance(texts,list) or len(texts)>32
                or any(not isinstance(text,str) or len(text)>2000 for text in texts)
                or sum(map(len,texts))>32768):raise ValueError
        def probe():
            # `vault`: the text came from another computer, so its paths only
            # mean something here as notes of a vault with the same name.
            results=[None if payload.get('vault') else probe_reader_path(text) for text in texts]
            missing_note=any(found is None and '.md' in text.lower() for found,text in zip(results,texts))
            known=vault_notes.vaults(host_kind()) if missing_note else []
            for index,text in enumerate(texts):
                if known and results[index] is None and (note:=vault_notes.note_in_text(text,known)):
                    results[index]={'shown':note,'note':note}
            return results
        results=await asyncio.to_thread(probe)
        return web.json_response({'ok':True,'paths':results},headers={'Cache-Control':'no-store'})
    except (ValueError,TypeError):
        return web.json_response({'ok':False,'error':'invalid_query'},status=400)


async def proxy_spawn(request: web.Request) -> web.Response:
    try:
        payload = await request.json()
    except (json.JSONDecodeError, UnicodeDecodeError):
        return web.json_response(
            {"error": "body must be a JSON object"},
            status=400,
        )
    if not isinstance(payload, dict):
        return web.json_response(
            {"error": "body must be a JSON object"},
            status=400,
        )

    http_session = request.app[HTTP_SESSION_KEY]
    try:
        # The shared session's 6-second budget fits status polls, not spawns:
        # preregister + tmux + Ghostty routinely run longer, and cutting the
        # response off mid-spawn showed the user "offline" while the dashboard
        # went on to finish the spawn successfully (2026-08-13, IcyOstwald).
        async with http_session.post(
            DASHBOARD_URL + "/api/spawn",
            json=payload,
            timeout=ClientTimeout(total=90),
        ) as response:
            body = await response.read()
            content_type = response.headers.get(
                "Content-Type", "application/octet-stream"
            )
            return web.Response(
                body=body,
                status=response.status,
                headers={
                    "Content-Type": content_type,
                    "Cache-Control": "no-store",
                },
            )
    except asyncio.TimeoutError:
        return web.json_response(
            {"error": "spawn still running after 90s — check the roster before retrying"},
            status=504,
        )
    except ClientError:
        return web.json_response(
            {"error": "dashboard offline"},
            status=502,
        )


# Let static responses (portraits, logos) keep the upstream Cache-Control.
# Stamping no-store on everything threw away the max-age=86400 the dashboard
# sets, so the embedded UI re-fetched every 38KB portrait on each repaint.
# API responses stay no-store.
_CACHEABLE_PREFIXES = ("/assets/", "/portrait")


def cache_control_for(request: web.Request, response: Any) -> str:
    path = request.path
    if request.method == "GET" and any(
        path == prefix.rstrip("/") or path.startswith(prefix)
        for prefix in _CACHEABLE_PREFIXES
    ):
        upstream = response.headers.get("Cache-Control")
        if upstream:
            return upstream
    return "no-store"


# A POST through the passthrough is an action (EXIT, RESUME, kill, annotate),
# not a display poll. The shared session gives up after 6 s, which a loaded
# dashboard overruns: on 2026-10-01 (load 40-50) a NETWORK bulk EXIT was cut
# off and shown as "failed" while the dashboard went on and sent the exit.
# An action gets longer, and when even that runs out the error says the action
# may still go through instead of calling the dashboard offline.
ACTION_PROXY_TIMEOUT = 60.0
ACTION_RESULT_UNKNOWN = (
    "the action may still go through — check the agent before trying again"
)


async def proxy_browser_prefs(request: web.Request) -> web.Response:
    """Keep browser selection in Telemetry, behind Cockpit's own-origin check."""
    if not request_from_own_page(request, strict_same_origin=True):
        return web.json_response({"ok": False, "error": "request_denied"}, status=403)
    if request.method not in {"GET", "POST"}:
        raise web.HTTPMethodNotAllowed(request.method, {"GET", "POST"})
    target = "/api/browser-prefs"
    body, headers = None, {}
    if request.method == "POST":
        if request.content_type != "application/json":
            return web.json_response({"ok": False, "error": "json_required"}, status=415)
        body = await request.read()
        headers["Content-Type"] = "application/json"
    result = await _forward_dashboard_request(
        request, URL(DASHBOARD_URL + target), body, headers, target=target, allow_redirects=False)
    if request.method == "POST" and result.status == 200:
        cache = request.app.get(SPAWN_CATALOG_KEY)
        if cache is not None:
            cache.invalidate()
    return result


async def proxy_peer_style(request: web.Request) -> web.Response:
    """Proxy GET/POST /telemetry/peer-style to dashboard /api/peer-style (bounded <= 4 KiB)."""
    if not request_from_own_page(request, strict_same_origin=True):
        return web.json_response({"ok": False, "error": "request_denied"}, status=403)
    if request.method not in {"GET", "POST"}:
        raise web.HTTPMethodNotAllowed(request.method, {"GET", "POST"})
    parsed_dash = urllib.parse.urlsplit(DASHBOARD_URL)
    if not parsed_dash.scheme or not parsed_dash.netloc:
        return web.json_response({"ok": False, "error": "dashboard_unavailable"}, status=503)
    headers: dict[str, str] = {
        "Origin": f"{parsed_dash.scheme}://{parsed_dash.netloc}",
        "Cache-Control": "no-store",
    }
    body: bytes | None = None
    if request.method == "POST":
        if request.content_type != "application/json":
            return web.json_response({"ok": False, "error": "json_required"}, status=415)
        if request.content_length is not None and request.content_length > PEER_STYLE_MAX_POST_BYTES:
            return web.json_response({"ok": False, "error": "payload_too_large"}, status=413)
        buf = bytearray()
        async for chunk in request.content.iter_chunked(1024):
            buf.extend(chunk)
            if len(buf) > PEER_STYLE_MAX_POST_BYTES:
                return web.json_response({"ok": False, "error": "payload_too_large"}, status=413)
        body = bytes(buf)
        try:
            parsed = json.loads(body.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return web.json_response({"ok": False, "error": "invalid_json"}, status=400)
        if not isinstance(parsed, dict):
            return web.json_response({"ok": False, "error": "JSON body must be an object"}, status=400)
        headers["Content-Type"] = "application/json"
    http_session = request.app[HTTP_SESSION_KEY]
    try:
        async with http_session.request(
            request.method,
            f"{DASHBOARD_URL}/api/peer-style",
            data=body,
            headers=headers,
            allow_redirects=False,
            timeout=ClientTimeout(total=TELEMETRY_STATIC_TIMEOUT),
        ) as response:
            payload = await response.read()
            return web.Response(
                body=payload,
                status=response.status,
                headers={
                    "Content-Type": response.headers.get("Content-Type", "application/json; charset=utf-8"),
                    "Cache-Control": "no-store",
                },
            )
    except asyncio.TimeoutError:
        return web.json_response({"ok": False, "error": "dashboard slow"}, status=503)
    except (ClientError, OSError):
        return web.json_response({"ok": False, "error": "dashboard offline"}, status=502)


def _input_state_for_log(value):
    if not isinstance(value, dict):
        return None
    state = {}
    draft = value.get('draft')
    if isinstance(draft, str) and draft in ('unavailable', 'empty', 'nonempty'):
        state['draft'] = draft
    editor = value.get('editor')
    if 'editor' in value and (editor is None or isinstance(editor, str)
                              and editor in ('claude', 'codex', 'dsh', 'hermes', 'agy')):
        state['editor'] = editor
    for key in ('waiting', 'selected', 'redrawing', 'pane_in_mode'):
        if type(value.get(key)) is bool:
            state[key] = value[key]
    if 'bracketed' in value and (value['bracketed'] is None or type(value['bracketed']) is bool):
        state['bracketed'] = value['bracketed']
    for key in ('cursor_row', 'cursor_column', 'screen_rows'):
        if type(value.get(key)) is int and value[key] >= 0:
            state[key] = value[key]
    return state or None


def log_agent_action(action, recipient, status, reason, *, input_state=None):
    name = recipient if isinstance(recipient, str) and re.fullmatch(r'[A-Za-z0-9_.-]{1,128}', recipient) else None
    record = {'operation': action, 'recipient': name, 'status': status,
              'confirmed': status == 'accepted',
              'reason': reason[:240] if isinstance(reason, str) else None}
    if action in ('submit-prompt', 'steer-prompt'):
        record['timestamp'] = datetime.now(timezone.utc).isoformat(timespec='milliseconds')
    state = _input_state_for_log(input_state)
    if state is not None:
        record['input_state'] = state
    print('[orrery action] ' + json.dumps(record, ensure_ascii=True), file=sys.stderr, flush=True)


def _action_object(data):
    try:
        value = json.loads(data)
    except (ValueError, TypeError):
        return {}
    return value if isinstance(value, dict) else {}


async def log_unrouted_prompt(request: web.Request) -> web.Response:
    data = _action_object(await request.read())
    reason = data.get('reason')
    if reason not in ('target-unavailable', 'target-changed', 'attachment-failed',
                      'terminal-attach-refused', 'terminal-attach-timeout', 'terminal-attach-limit',
                      'question-with-other-recipients', 'dispatch-failed', 'preparation-failed',
                      'delivery-unconfirmed', 'delivered-not-cleared'):
        return web.json_response({'error': 'invalid prompt routing result'}, status=400)
    # The sender may already have the prompt: an acknowledgment that never came
    # back is not the same outcome as a paste that was refused.
    status = 'unknown' if reason in ('delivery-unconfirmed', 'delivered-not-cleared') else 'refused'
    log_agent_action('submit-prompt', data.get('recipient'), status, reason)
    return web.Response(status=204)


WORKTREE_READS = frozenset(("/api/worktrees/inventory", "/api/worktrees/revision",
                            "/api/worktrees/peers/revision"))


async def proxy_local_git(request: web.Request, upstream: URL) -> web.Response:
    """Only opt in to a local Git check for a direct, same-origin request."""
    target = upstream.path
    title = target in ("/api/worktrees/title", "/api/worktrees/translate")
    peers = target == "/api/worktrees/peers"
    card = target == "/api/unpushed-work"
    header = "X-Orrery-Unpushed-Work" if card else "X-Orrery-Worktrees"
    host = _is_direct_loopback(request)
    referers = request.headers.getall("Referer", [])
    if (not host or not request_from_own_page(request, strict_same_origin=True)
            or (title and "Origin" not in request.headers)
            or request.rel_url.raw_path != target or request.headers.getall(header, []) != ["1"]
            or len(referers) > 1 or (referers and not referers[0].lower().startswith(f"http://{host}/"))
            or DASHBOARD_URL not in {f"http://{addr}:{upstream.port}" for addr in LOOPBACK_NAMES}):
        return web.json_response({"ok": False, "error": "request_denied"}, status=403)
    method = "POST" if title else "GET"
    if request.method != method:
        raise web.HTTPMethodNotAllowed(request.method, {method})
    if title:
        no_store = {"Cache-Control": "no-store"}
        if request.raw_path != target:
            return web.json_response({"error": "invalid_request"}, status=400, headers=no_store)
        # Preserve the original JSON for Telemetry's duplicate-key and revision checks.
        limit = 65536 if target == "/api/worktrees/translate" else 4096
        if request.content_length is not None and request.content_length > limit:
            return web.json_response({"error": "payload_too_large"}, status=413, headers=no_store)
        body = bytearray()
        async for chunk in request.content.iter_chunked(1024):
            if len(body) + len(chunk) > limit:
                return web.json_response({"error": "payload_too_large"}, status=413, headers=no_store)
            body.extend(chunk)
        response = await _forward_dashboard_request(
            request, upstream, bytes(body), {header: "1", "Content-Type": "application/json"},
            target=target, allow_redirects=False)
        if 300 <= response.status < 400:
            return web.json_response({"error": "redirect_denied"}, status=502, headers=no_store)
        response.headers.update(no_store)
        return response
    if target in WORKTREE_READS and request.raw_path != target:
        return web.json_response({"ok": False, "error": "invalid_request"}, status=400)
    if target == "/api/spawn-worktrees":
        if len(request.query) != 1 or not request.query.get("path"):
            return web.json_response({"error":"invalid_request"}, status=400)
        upstream = upstream.with_query(path=request.query["path"])
    elif card:
        name = request.query.get("name", "")
        if len(request.query) != 1 or not re.fullmatch(r"[A-Za-z0-9_.-]+", name):
            return web.json_response({"ok": False, "error": "invalid_request"}, status=400)
        upstream = upstream.with_query(name=name)
    else:
        if target == "/api/worktrees/history" or (peers and request.rel_url.raw_query_string):
            pattern = r"repo=[0-9a-f]{32}(?:&(?:before|page|entry)=[0-9a-f]{32})?"
        else:
            pattern = r"id=[0-9a-f]{32}" if target == "/api/worktrees/detail" else ""
        if not re.fullmatch(pattern, request.rel_url.raw_query_string):
            return web.json_response({"ok": False, "error": "invalid_request"}, status=400)
    response = await _forward_dashboard_request(
        request, upstream, None, {header: "1"}, target=target, allow_redirects=False)
    if (peers or target in ("/api/worktrees/history", "/api/spawn-worktrees") or target in WORKTREE_READS) and 300 <= response.status < 400:
        return web.json_response({"error": "redirect_denied"}, status=502,
                                 headers={"Cache-Control": "no-store"})
    return response


async def proxy_dashboard_passthrough(request: web.Request) -> web.Response:
    """Same-origin embed support: forward /network/*, /api/*, /assets/* to :8770.

    The NETWORK tab iframes `/network/?embed=1`; the dashboard page fetches
    absolute `/api/...` + `/assets/...` paths, which land here and are relayed
    verbatim so the embedded UI is fully same-origin with the cockpit.
    """
    tail = request.match_info.get("tail", "")
    if request.path == "/network" or request.path.startswith("/network/"):
        target = "/" + tail
    else:
        target = request.path
    url = DASHBOARD_URL + target
    if request.query_string:
        url += "?" + request.query_string
    upstream = URL(url)
    if upstream.path in WORKTREE_READS or upstream.path in {
            "/api/spawn-worktrees", "/api/unpushed-work", "/api/worktrees", "/api/worktrees/detail",
            "/api/worktrees/history", "/api/worktrees/peers", "/api/worktrees/title", "/api/worktrees/translate"}:
        return await proxy_local_git(request, upstream)
    # Export belongs exclusively to the authenticated peer relay.
    if re.fullmatch(r"/+api/+worktrees/+(?:title|translate|history|inventory|revision|(?:peers|export)(?:/+revision)?)/*", upstream.path):
        return web.json_response({"error": "request_denied"}, status=403)
    if upstream.path == "/api/browser-prefs":
        return await proxy_browser_prefs(request)
    # Apply the guard to the path that will be sent after rewriting and
    # normalization. Browser provenance describes the Bridge connection, so
    # the relay does not forward it to the upstream origin.
    if upstream.path in DESKTOP_NOTIFY_PATHS and not request_from_own_page(request, strict_same_origin=True):
        return web.json_response({"ok": False, "error": "request_denied"}, status=403)
    body = await request.read() if request.method == "POST" else None
    headers = {}
    content_type = request.headers.get("Content-Type")
    if content_type:
        headers["Content-Type"] = content_type
    # Only the dedicated desktop transaction may forward a review or a stop proof.
    if body and upstream.path.rstrip("/") in {"/api/jump", "/api/exit"}:
        incoming = _action_object(body)
        permission = incoming.get("permission")
        if "operation" in incoming or (isinstance(permission, dict)
                and {"reconfigure", "operation", "stop_proof"}.intersection(permission)):
            return web.json_response({"ok": False, "error": "Use the session action"}, status=403)
    change = contextlib.nullcontext()
    if request.method == "POST" and target in {"/api/jump", "/api/kill", "/api/exit", "/api/reactivate"}:
        from session_actions import ACTIONS_KEY

        actions = request.app.get(ACTIONS_KEY)
        data = _action_object(body)
        name = data.get("session")
        # A jump can focus or resume with the same payload. Fence it before
        # forwarding, when only Telemetry can determine which action it takes.
        check_only = target == "/api/jump" and data.get("check_only") is True
        if actions is not None and isinstance(name, str) and name and not check_only:
            change = actions.track_forwarded_change(name)
    with change as mark_pending:
        return await _forward_dashboard_request(request, upstream, body, headers,
                                                target=target, mark_pending=mark_pending)


async def _forward_dashboard_request(request, upstream, body, headers, *, target, mark_pending=None,
                                     allow_redirects=True):
    http_session = request.app[HTTP_SESSION_KEY]
    action = request.method == "POST"
    exit_request = action and request.path == '/api/exit'
    recipient = _action_object(body).get('session') if exit_request else None
    options = {"timeout": ClientTimeout(total=ACTION_PROXY_TIMEOUT)} if action else {}
    if mark_pending is not None or not allow_redirects:
        options["allow_redirects"] = False
    try:
        async with http_session.request(
            request.method, upstream, data=body, headers=headers, **options,
        ) as response:
            payload = await response.read()
            if mark_pending is not None:
                from session_actions import action_outcome_pending

                if action_outcome_pending(response.status, _action_object(payload), path=target):
                    mark_pending()
            if exit_request:
                result = _action_object(payload)
                status = 'accepted' if response.ok and result.get('ok') is True else 'refused'
                reason = None if status == 'accepted' else result.get('error') or f'HTTP {response.status}'
                log_agent_action('exit', recipient, status, reason)
            if action and request.path == '/api/annotate' and 200 <= response.status < 300:
                invalidate_annotations_cache()
            content_type = response.headers.get(
                "Content-Type", "application/octet-stream"
            )
            payload = inject_telemetry_light(payload, content_type)
            return web.Response(
                body=payload,
                status=response.status,
                headers={
                    "Content-Type": content_type,
                    "Cache-Control": cache_control_for(request, response),
                },
            )
    except asyncio.TimeoutError:
        if action:
            if mark_pending is not None:
                mark_pending()
            if exit_request:
                log_agent_action('exit', recipient, 'unknown', 'dashboard-timeout')
            return web.json_response(
                {
                    "ok": False,
                    "error": (
                        f"the dashboard did not answer within {ACTION_PROXY_TIMEOUT:g} s; "
                        f"{ACTION_RESULT_UNKNOWN}"
                    ),
                },
                status=504,
            )
        return web.json_response({"error": "dashboard offline"}, status=502)
    except ClientConnectorError:
        # Refused before anything was sent: the dashboard is not there.
        if exit_request:
            log_agent_action('exit', recipient, 'refused', 'dashboard-offline')
        return web.json_response(
            {"ok": False, "error": "dashboard offline"} if action else {"error": "dashboard offline"},
            status=502,
        )
    except (ClientError, OSError):
        if action:
            if mark_pending is not None:
                mark_pending()
            if exit_request:
                log_agent_action('exit', recipient, 'unknown', 'dashboard-answer-lost')
            # Connected and sent, then the answer was lost (closed, cut short):
            # the dashboard may well have acted on it.
            return web.json_response(
                {
                    "ok": False,
                    "error": f"the dashboard's answer was lost; {ACTION_RESULT_UNKNOWN}",
                },
                status=502,
            )
        return web.json_response({"error": "dashboard offline"}, status=502)


def _validate_peer_relay_target(request: web.Request) -> tuple[str, str] | None:
    raw_path = request.raw_path.split("?", 1)[0]
    if not raw_path.startswith(PEER_RELAY_PREFIX):
        return None
    rest = raw_path[len(PEER_RELAY_PREFIX):]
    if (
        not rest
        or ".." in rest
        or "%2e" in rest.lower()
        or "//" in rest
        or "\\" in rest
        or "%" in rest
        or any(ord(ch) < 32 or ord(ch) == 127 for ch in rest)
    ):
        return None
    parts = rest.split("/", 1)
    if len(parts) != 2:
        return None
    machine, tail = parts
    if not PEER_RELAY_MACHINE_RE.fullmatch(machine):
        return None
    if request.method in {"GET", "HEAD"}:
        if tail not in PEER_RELAY_GET_TAILS:
            return None
    elif request.method == "POST":
        if tail not in PEER_RELAY_POST_TAILS:
            return None
    else:
        return None
    if request.match_info.get("machine") != machine or request.match_info.get("tail") != tail:
        return None
    return machine, tail


async def proxy_peer_relay(request: web.Request) -> web.Response:
    """Strictly allowlisted proxy from cockpit to dashboard /api/peer-relay."""
    if request.headers.get("Upgrade"):
        raise web.HTTPNotFound()
    target = _validate_peer_relay_target(request)
    if target is None:
        return web.json_response({"ok": False, "error": "not_found"}, status=404)
    machine, tail = target
    parsed_dash = urllib.parse.urlsplit(DASHBOARD_URL)
    if not parsed_dash.scheme or not parsed_dash.netloc:
        return web.json_response({"ok": False, "error": "dashboard_unavailable"}, status=503)

    raw_qs = request.url.raw_query_string
    upstream_raw = f"{DASHBOARD_URL}/api/peer-relay/{machine}/{tail}"
    if raw_qs:
        upstream_raw += f"?{raw_qs}"
    try:
        upstream = URL(upstream_raw, encoded=True)
    except ValueError:
        return web.json_response({"ok": False, "error": "invalid_query"}, status=400)

    body: bytes | None = None
    if request.method == "POST":
        if request.content_length is not None and request.content_length > PEER_RELAY_MAX_POST_BYTES:
            return web.json_response({"ok": False, "error": "payload_too_large"}, status=413)
        buf = bytearray()
        async for chunk in request.content.iter_chunked(65536):
            buf.extend(chunk)
            if len(buf) > PEER_RELAY_MAX_POST_BYTES:
                return web.json_response({"ok": False, "error": "payload_too_large"}, status=413)
        body = bytes(buf)

    headers: dict[str, str] = {
        "Origin": f"{parsed_dash.scheme}://{parsed_dash.netloc}",
    }
    for header_name in (
        "Content-Type",
        "Range",
        "X-Orrery-Steer",
        "X-ORRERY-Mobile-Steer",
        "X-ORRERY-Mobile-Instance-Identity",
        "X-ORRERY-Attachment-Label",
        "X-ORRERY-Mobile-Contract",
    ):
        value = request.headers.get(header_name)
        if value is not None:
            headers[header_name] = value

    if tail == "view/conversation/document-media" and "If-Range" in request.headers:
        headers["If-Range"] = request.headers["If-Range"]
    http_session = request.app[HTTP_SESSION_KEY]
    try:
        async with http_session.request(
            request.method,
            upstream,
            data=body,
            headers=headers,
            allow_redirects=False,
            timeout=ClientTimeout(total=peer_relay_timeout(request.method, tail)),
        ) as response:
            payload = b"" if request.method == "HEAD" else await response.read()
            resp_headers: dict[str, str] = {
                "Content-Type": response.headers.get("Content-Type", "application/octet-stream"),
                "Cache-Control": response.headers.get("Cache-Control", "no-store"),
            }
            for resp_header in (
                "Content-Range",
                "Accept-Ranges",
                "Content-Disposition",
                "ETag",
                "X-Orrery-Preview-Error",
            ):
                val = response.headers.get(resp_header)
                if val is not None:
                    resp_headers[resp_header] = val
            if request.method == "HEAD":
                content_length = response.headers.get("Content-Length")
                if content_length is not None:
                    resp_headers["Content-Length"] = content_length
                return web.Response(body=None, status=response.status, headers=resp_headers)
            return web.Response(body=payload, status=response.status, headers=resp_headers)
    except asyncio.TimeoutError:
        return web.json_response({"ok": False, "error": "peer_relay_timeout"}, status=503)
    except (ClientConnectorError, ClientError, OSError):
        return web.json_response({"ok": False, "error": "peer_relay_unavailable"}, status=502)


# The cockpit has always posted its colour theme at the NETWORK iframe and
# waited for an acknowledgement.  Whether anything answers depends on which
# dashboard clone is running behind the proxy, and the one in daily use has no
# theme system at all — so light mode stopped at the iframe boundary.
#
# Injecting the receiver here rather than shipping it in the dashboard means it
# reaches whichever clone is behind the proxy.  The sentinel is the contract the
# cockpit already speaks: a clone that answers for itself contains the reply
# type, and is left alone.
_TELEMETRY_LIGHT_SENTINEL = b"orrery-color-theme-ready"
_TELEMETRY_LIGHT_TAG = (
    b'<link rel="stylesheet" href="/telemetry_light.css">'
    b'<script src="/telemetry_light.js"></script>'
)


def inject_telemetry_light(payload: bytes, content_type: str) -> bytes:
    if "html" not in content_type.lower():
        return payload
    if _TELEMETRY_LIGHT_SENTINEL in payload:
        return payload
    # Appended at </body> so the dashboard's own scripts have defined whatever
    # they define first; the receiver only touches custom properties on :root.
    marker = b"</body>"
    index = payload.rfind(marker)
    if index == -1:
        return payload + _TELEMETRY_LIGHT_TAG
    return payload[:index] + _TELEMETRY_LIGHT_TAG + payload[index:]


# The two CLIs invoke a skill differently, and the composer must not offer one
# vocabulary while talking to the other: Claude reads `/log`, Codex reads
# `$log` and treats a leading `/` as one of its own builtins — so `/log` sent
# to Codex lands on /logout. Same name, opposite meaning, no warning.
SKILL_SOURCES = {
    "claude": {"dir": os.path.expanduser("~/.claude/skills"), "prefix": "/"},
    "codex": {"dir": os.path.expanduser("~/.codex/skills"), "prefix": "$"},
    # dsh links the product skills and, when available, the Claude personal
    # skills into its native profile. The personal name wins.
    "dsh": {"dir": os.path.expanduser("~/.agentstack/skills"),
            "extra": [os.path.expanduser(os.environ.get("CLAUDE_CONFIG_DIR") or "~/.claude") + "/skills"],
            "prefix": "/"},
    # Hermes projects only the product skills into its private profile.
    "hermes": {"dir": os.path.expanduser("~/.agentstack/skills"), "prefix": "/"},
    # Gemini CLI keeps Agent Skills as ~/.gemini/skills/<name>/SKILL.md and
    # runs them with the same slash as Claude.
    "gemini": {"dir": os.path.expanduser("~/.gemini/skills"), "prefix": "/"},
    # https://antigravity.google/docs/skills/ and /docs/customization-discovery/
    # App-wide config first; the two CLI-only roots win on a duplicate name.
    "agy": {"dir": os.path.expanduser("~/.gemini/config/skills"),
            "extra": [os.path.expanduser("~/.gemini/skills"),
                      os.path.expanduser("~/.gemini/antigravity-cli/skills")],
            "prefix": "/"},
}
SKILLS_DIR = SKILL_SOURCES["claude"]["dir"]  # kept: older callers import this
# Composer autocomplete: REPL builtins each TUI understands besides skills.
# Both CLIs take builtins with a leading slash; only the skill prefix differs.
_BUILTIN_SLASH = {
    "claude": (
        {"name": "compact", "kind": "builtin", "description": "Summarize and compress the context"},
        {"name": "clear", "kind": "builtin", "description": "Clear the conversation and start fresh"},
        {"name": "model", "kind": "builtin", "description": "Switch model"},
        {"name": "mcp", "kind": "builtin", "description": "MCP connection status and reconnect"},
        {"name": "resume", "kind": "builtin", "description": "Resume a past session"},
        {"name": "help", "kind": "builtin", "description": "Help"},
    ),
    "codex": (
        {"name": "compact", "kind": "builtin", "description": "Summarize and compress the context"},
        {"name": "new", "kind": "builtin", "description": "Start a new conversation"},
        {"name": "model", "kind": "builtin", "description": "Switch model and reasoning effort"},
        {"name": "approvals", "kind": "builtin", "description": "Switch approval mode"},
        {"name": "status", "kind": "builtin", "description": "Show session status"},
        {"name": "skills", "kind": "builtin", "description": "Choose a skill"},
        {"name": "permissions", "kind": "builtin", "description": "Change approval mode"},
        {"name": "review", "kind": "builtin", "description": "Start a review"},
        {"name": "mcp", "kind": "builtin", "description": "List MCP tools"},
        {"name": "plan", "kind": "builtin", "description": "Switch to planning mode"},
        {"name": "diff", "kind": "builtin", "description": "Show working tree changes"},
        {"name": "copy", "kind": "builtin", "description": "Copy the latest response"},
        {"name": "resume", "kind": "builtin", "description": "Resume a conversation"},
        {"name": "help", "kind": "builtin", "description": "Help"},
    ),
    "agy": (
        {"name": "compact", "kind": "builtin", "description": "Compact the conversation"},
        {"name": "skills", "kind": "builtin", "description": "List or reload skills"},
        {"name": "help", "kind": "builtin", "description": "Help"},
    ),
    "gemini": (
        {"name": "compress", "kind": "builtin", "description": "Summarize and compress the context"},
        {"name": "clear", "kind": "builtin", "description": "Clear the screen and history"},
        {"name": "model", "kind": "builtin", "description": "Switch model"},
        {"name": "mcp", "kind": "builtin", "description": "MCP server status"},
        {"name": "stats", "kind": "builtin", "description": "Show session statistics"},
        {"name": "help", "kind": "builtin", "description": "Help"},
    ),
}
_SKILLS_CACHE_SECONDS = 30.0
_skills_cache: dict[str, tuple[float, list[dict[str, str]]]] = {}


def _read_skill_description(md_path: str) -> str:
    """First `description:` frontmatter line (or first h1) from a SKILL.md."""
    try:
        with open(md_path, encoding="utf-8", errors="replace") as handle:
            head = [handle.readline() for _ in range(30)]
    except OSError:
        return ""
    for line in head:
        stripped = line.strip()
        if stripped.lower().startswith("description:"):
            return stripped.split(":", 1)[1].strip().strip('"')
    for line in head:
        stripped = line.strip()
        if stripped.startswith("# "):
            return stripped[2:].strip()
    return ""


async def serve_fs_dirs(request: web.Request) -> web.Response:
    """List subdirectories for the spawn modal's directory browser.

    Localhost-only convenience: lets the NEW AGENT modal navigate the
    filesystem like a file manager instead of hand-typing absolute paths.
    Directories only, hidden entries skipped, capped at 200.
    """
    raw = request.query.get("path", "~")
    path = os.path.realpath(os.path.expanduser(raw))
    if not os.path.isdir(path):
        return web.json_response({"error": f"not a directory: {path}"}, status=400)
    dirs: list[dict[str, str]] = []
    try:
        with os.scandir(path) as it:
            for entry in it:
                if entry.name.startswith("."):
                    continue
                try:
                    if entry.is_dir(follow_symlinks=True):
                        dirs.append({"name": entry.name, "path": entry.path})
                except OSError:
                    continue
    except OSError as exc:
        return web.json_response({"error": str(exc)}, status=400)
    dirs.sort(key=lambda d: d["name"].lower())
    parent = os.path.dirname(path)
    return web.json_response({
        "path": path,
        "home": os.path.realpath(os.path.expanduser("~")),
        "parent": parent if parent != path else None,
        "dirs": dirs[:200],
        "truncated": len(dirs) > 200,
    })


async def serve_fs_dir_search(request: web.Request) -> web.Response:
    """Folder-name search for the spawn modal, in the browser's own scope.

    The dashboard's /api/fs/dir-search only accepts paths under its configured
    spawn roots, while /telemetry/fs/dirs lists any local folder. Searching from
    a breadcrumb outside those roots (home, for one) answered 400 and the picker
    showed "Folder search failed"; the backend answers it here instead, on the
    same localhost-only boundary as the browser. Only the operator's work roots
    are searched recursively; anywhere else the displayed level is matched by
    name, so the picker never opens folders the user has not opened.
    """
    query = request.query
    if ("q" not in query or set(query) - {"q", "under"}
            or any(len(query.getall(key)) != 1 for key in query)):
        return web.json_response({"error": "QUERY_INVALID"}, status=400)
    term, under = query["q"], query.get("under")
    if len(term) > 255 or (under is not None and len(under) > 4096):
        return web.json_response({"error": "QUERY_INVALID"}, status=400)
    return web.json_response(await search_fs_dirs_async(term, under))


def _collect_skills(root: str) -> list[dict[str, str]]:
    """`<root>/<name>/SKILL.md` entries, plus Codex's bundled `.system/<name>`."""
    found: list[dict[str, str]] = []
    try:
        entries = sorted(os.listdir(root))
    except OSError:
        return found
    for entry in entries:
        if entry == ".system":
            for builtin in sorted(os.listdir(os.path.join(root, entry)) or []):
                md_path = os.path.join(root, entry, builtin, "SKILL.md")
                if os.path.isfile(md_path):
                    found.append({
                        "name": builtin,
                        "kind": "bundled",
                        "description": _read_skill_description(md_path),
                    })
            continue
        if entry.startswith("."):
            continue
        md_path = os.path.join(root, entry, "SKILL.md")
        if os.path.isfile(md_path):
            found.append({
                "name": entry,
                "kind": "skill",
                "description": _read_skill_description(md_path),
            })
    return found


async def codex_skill_context(request, name, pane_id, incarnation):
    from codex_skill_catalog import codex_home
    from conversation_preview import root_path, workspace

    state = composer_pane_state(request.app, name, pane_id)
    if state is None or state.bridge._incarnation != incarnation:
        raise ValueError('skill target changed')
    row = await conversation_bound_row(request, name)
    if row.get('program') not in {'codex', 'codex-cli'}:
        raise ValueError('skill target is not Codex')
    home = codex_home(row['transcript_path'])
    with open_reader(row) as reader:
        root = workspace(reader)
        reader.assert_identity()
    current_path = await pane_probe_cwd(request.app, name, pane_id)
    cwd = root_path(str(current_path)) if current_path is not None else None
    if (home is None or cwd is None or root != cwd or composer_pane_state(request.app, name, pane_id) is not state):
        raise ValueError('skill workspace unavailable')
    binary = resolve_codex_bin()
    if binary is None:
        raise ValueError('Codex not installed')
    return os.path.abspath(binary), cwd, home


CODEX_SKILLS_KEY = web.AppKey('codex_skill_catalog', dict)
CODEX_SKILLS_LIMIT = web.AppKey('codex_skill_limit', asyncio.Semaphore)


async def codex_user_skills(request, name):
    """Read CODEX_HOME/skills without trusting a browser-supplied path.

    The verified transcript supplies the home when it is available. An
    unknown transcript falls back to the configured CODEX_HOME or ~/.codex.
    Only user-level skills are returned; repo-level skills still need the
    exact workspace match from the native catalog.
    """
    from codex_skill_catalog import codex_home
    home = None
    if name:
        try:
            row = await conversation_bound_row(request, name)
            path = row.get('transcript_path')
            if row.get('program') in {'codex', 'codex-cli'} and isinstance(path, str):
                home = codex_home(path)
        except (ClientError, HistoryUnavailable, OSError, KeyError, ValueError,
                TypeError, asyncio.TimeoutError):
            home = None
    if home is None:
        configured = os.environ.get('CODEX_HOME')
        home = Path(configured).expanduser() if configured else Path.home() / '.codex'
    found = _collect_skills(str(Path(home) / 'skills'))
    return [dict(item, kind='skill') for item in found if item.get('kind') == 'skill']


def _collect_skill_dirs(roots):
    found = {}
    for root in roots:
        for item in _collect_skills(root):
            if item.get('kind') == 'skill':
                found[item['name']] = item
    return list(found.values())


async def serve_skills(request: web.Request) -> web.Response:
    """A scoped native catalog for Codex. Other programs keep their own catalog."""
    from codex_skill_catalog import list_skills

    program = str(request.query.get("program") or "claude").lower()
    program = {"claude-code": "claude", "claudecode": "claude",
               "codex-cli": "codex", "dsh-tui": "dsh"}.get(program, program)
    if program.startswith("antigravity"):
        program = "agy"
    source = SKILL_SOURCES.get(program)
    if source is None:
        return web.json_response({"program": program, "prefix": "/", "skills": []})

    items = [dict(entry) for entry in _BUILTIN_SLASH.get(program, ())]
    if program == "codex":
        name, pane, instance = (request.query.get(key, '') for key in ('agent', 'paneId', 'incarnation'))
        if not name and not pane and not instance:
            items.extend(await codex_user_skills(request, None))
            return web.json_response(dict(program=program, prefix='$', skills=items))
        if (not re.fullmatch(r'[A-Za-z][A-Za-z0-9_-]{0,95}', name)
                or not re.fullmatch(r'%[0-9]+', pane)
                or not re.fullmatch(r'[a-f0-9]{32}', instance)):
            return web.json_response(dict(program=program, prefix='$', skills=items), status=400)
        cache = request.app[CODEX_SKILLS_KEY]
        key = (name, pane, instance)
        try:
            # Derive cwd and runtime from the exact pane and its verified
            # history binding. Never execute a browser-selected path.
            async with asyncio.timeout(10):
                async with request.app[CODEX_SKILLS_LIMIT]:
                    context = await codex_skill_context(request, name, pane, instance)
                    cached = cache.get(key)
                    now = time.monotonic()
                    if cached and cached[1] == context and now - cached[0] < _SKILLS_CACHE_SECONDS:
                        skills = cached[2]
                    else:
                        skills = await list_skills(*context)
                        if await codex_skill_context(request, name, pane, instance) != context:
                            raise ValueError('skill target changed')
                        if len(cache) >= 64:
                            cache.pop(next(iter(cache)))
                        cache[key] = (time.monotonic(), context, skills)
                    items.extend(skills)
        except (ClientError, HistoryUnavailable, OSError, KeyError, ValueError, RuntimeError, asyncio.TimeoutError):
            # The exact workspace match failed. User-level skills do not depend
            # on cwd, so keep them available; repo-level skills still wait for
            # the exact native catalog.
            items.extend(await codex_user_skills(request, name))
            return web.json_response(dict(program=program, prefix='$', skills=items),
                                     headers={'Cache-Control': 'no-store'})
    else:
        now = time.monotonic()
        cached = _skills_cache.get(program)
        if cached and now - cached[0] < _SKILLS_CACHE_SECONDS:
            items = cached[1]
        else:
            items.extend(await asyncio.to_thread(_collect_skill_dirs, [source["dir"], *source.get("extra", [])]))
            _skills_cache[program] = (now, items)
    return web.json_response(dict(program=program, prefix=source["prefix"], skills=items),
                             headers={'Cache-Control': 'no-store'})


# A browser never learns where a pasted file lives — the File object carries a
# name and bytes, never a path — so a Finder copy cannot become something an
# agent can open. The backend is on the same machine as the Finder that did the
# copying, and the pasteboard does carry the path, so it reads it here.
#
# Per-item `public.file-url`, not NSFilenamesPboardType: the latter is the
# deprecated route and returns nils on macOS 15 (measured 2026-08-06), and
# `readObjectsForClasses:` collapsed a two-file copy to one.
# The reply carries `changeCount` as well as the paths, because "no files on
# the pasteboard" and "this process cannot see the pasteboard" otherwise
# arrive as the same empty list. A process that has lost its window-server
# session reports no change count at all; a live one reports a large
# monotonic integer. A backend orphaned by the app that spawned it drifts into
# the first state and then quietly answers "clipboard is empty" forever
# (2026-08-24: an 8-day-old sidecar returned [] for a pasteboard that a fresh
# one read correctly).
_CLIPBOARD_FILES_JXA = HERE / "clipboard_mac.jxa"


# --- the Windows clipboard, read from WSL (2026-09-29) ------------------------
# Under WSL the cockpit is shown in a Windows browser, so the file or the
# screenshot was copied on Windows and the agent that must open it lives in
# the distro. Windows PowerShell (always present, unlike pwsh) reads the
# clipboard: a file copy comes back as Windows paths that `wslpath -u` turns
# into paths in the distro. Image data (Win+Shift+S) is exported as PNG.
# The composer snapshots file or image bytes so its draft is independent of
# the host clipboard. The older paths endpoint can still stage a local PNG.
#
# The script travels as -EncodedCommand (UTF-16LE base64) because the WSL
# interop re-quotes arguments, and it answers in tab-separated lines with the
# console forced to UTF-8, since the default code page (cp932 on a Japanese
# Windows) mangles non-ASCII file names. SessionId 0 is the non-interactive
# service session a backend started over ssh ends up in: its clipboard is not
# the user's, so an empty answer from there is "cannot see", not "empty".
# (It is a hint, not proof of how the backend was started: ssh is the case
# seen so far.) A clipboard that holds neither files nor an image answers
# empty; a failure inside the script exits non-zero with its message.
_WINDOWS_CLIPBOARD_PS = r"""
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
try {
  [Console]::OutputEncoding = New-Object System.Text.UTF8Encoding $false
  Add-Type -AssemblyName System.Drawing
  Write-Output ("S`t" + [System.Diagnostics.Process]::GetCurrentProcess().SessionId)
  $files = @(Get-Clipboard -Format FileDropList | ForEach-Object { $_.FullName })
  foreach ($f in $files) { if ($f) { Write-Output ("F`t" + $f) } }
  if ($files.Count -eq 0) {
    $img = Get-Clipboard -Format Image
    if ($img) {
      if ($orrerySnapshot -and ([long]$img.Width * $img.Height -gt 24000000)) {
        Write-Output "L"
      } else {
        $ms = New-Object System.IO.MemoryStream
        try {
          $img.Save($ms, [System.Drawing.Imaging.ImageFormat]::Png)
          if ($orrerySnapshot -and ($ms.Length -gt 10MB)) {
            Write-Output "L"
          } else {
            Write-Output ("I`t" + [Convert]::ToBase64String($ms.ToArray()))
          }
        } finally {
          $ms.Dispose()
        }
      }
    }
  }
} catch {
  [Console]::Error.WriteLine($_.Exception.Message)
  exit 1
}
"""
WINDOWS_CLIPBOARD_TIMEOUT = 10.0
CLIPBOARD_IMAGE_KEEP = 50
POWERSHELL_FALLBACK = "/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe"


def windows_powershell() -> str | None:
    found = windows_exe("powershell.exe")
    if found:
        return found
    return POWERSHELL_FALLBACK if os.path.isfile(POWERSHELL_FALLBACK) else None


def windows_clipboard_problem() -> str | None:
    """Why the Windows clipboard cannot be read from here, or None if it can."""
    if not windows_powershell():
        return "powershell.exe is not reachable from WSL (Windows interop is off?)"
    if not shutil.which("wslpath"):
        return "wslpath is not on PATH"
    return None


def clipboard_image_dir() -> Path:
    configured = os.environ.get("ORRERY_CLIPBOARD_DIR", "").strip()
    if configured:
        folder = Path(configured).expanduser()
        if not folder.is_absolute():
            # the agent's cwd is not the backend's, so a relative path it is
            # handed would name a different file (or none)
            raise OSError(f"ORRERY_CLIPBOARD_DIR must be an absolute path: {configured}")
        return folder
    return Path(tempfile.gettempdir()) / f"orrery-clipboard-{os.getuid()}"


def private_clipboard_dir() -> Path:
    """The image folder, made or confirmed to be this user's own 0700 dir.

    A screenshot can hold anything on screen. The default name under /tmp is
    predictable, so an existing entry must be a real directory owned by us
    (never a symlink, never someone else's) and is tightened to 0700.
    """
    folder = clipboard_image_dir()
    folder.parent.mkdir(parents=True, exist_ok=True)
    with contextlib.suppress(FileExistsError):
        folder.mkdir(mode=0o700)
    st = os.lstat(folder)
    if stat.S_ISLNK(st.st_mode) or not stat.S_ISDIR(st.st_mode):
        raise OSError(f"{folder} is not a directory (a symlink?); refusing to save there")
    if st.st_uid != os.getuid():
        raise OSError(f"{folder} belongs to another user; refusing to save there")
    if stat.S_IMODE(st.st_mode) & 0o077:
        os.chmod(folder, 0o700)
    return folder


def save_clipboard_image(png: bytes) -> str:
    """Write a pasted image (0600) where the agent can open it; keep the newest."""
    folder = private_clipboard_dir()
    stamp = time.strftime("%Y%m%d-%H%M%S")
    target = folder / f"clipboard-{stamp}-{os.urandom(3).hex()}.png"
    fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0),
                 0o600)
    with os.fdopen(fd, "wb") as fh:
        fh.write(png)
    from conversation_images import remember_saved
    remember_saved(str(target))
    old = sorted(folder.glob("clipboard-*.png"), key=lambda p: p.stat().st_mtime,
                 reverse=True)[CLIPBOARD_IMAGE_KEEP:]
    for stale in old:
        with contextlib.suppress(OSError):
            stale.unlink()
    return str(target)


async def _run_reader(argv: list[str], timeout: float) -> tuple[int, bytes, bytes]:
    """Run a helper to completion; on timeout or cancel, kill and reap it.

    wait_for cancelling communicate() leaves the OS process running, so a hung
    PowerShell would otherwise stay behind and pile up with every retry.
    """
    proc = await asyncio.create_subprocess_exec(
        *argv, stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
    )
    try:
        stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=timeout)
    except BaseException:
        if proc.returncode is None:
            with contextlib.suppress(ProcessLookupError):
                proc.kill()
            with contextlib.suppress(Exception):
                await asyncio.wait_for(proc.wait(), timeout=2)
        raise
    return proc.returncode, stdout, stderr


async def _wslpath_u(windows_path: str) -> str | None:
    try:
        rc, stdout, stderr = await _run_reader(
            [shutil.which("wslpath") or "wslpath", "-u", windows_path], 4)
    except (OSError, asyncio.TimeoutError) as exc:
        print(f"[clipboard] wslpath could not run: {exc!r}", file=sys.stderr, flush=True)
        return None
    converted = stdout.decode("utf-8", "replace").strip()
    if rc != 0 or not converted:
        print(f"[clipboard] wslpath -u {windows_path!r} failed: "
              f"{stderr.decode('utf-8', 'replace').strip()!r}", file=sys.stderr, flush=True)
        return None
    return converted


async def read_windows_clipboard(*, snapshot: bool = False) -> dict[str, Any]:
    """The /telemetry/clipboard/files answer on WSL (same shape as the Mac's)."""
    problem = windows_clipboard_problem()
    if problem:
        return {"files": [], "error": "clipboard_unsupported", "detail": problem}
    code = ("$orrerySnapshot = $true\n" if snapshot else "") + _WINDOWS_CLIPBOARD_PS
    script = base64.b64encode(code.encode("utf-16-le")).decode("ascii")
    try:
        rc, stdout, stderr = await _run_reader(
            [windows_powershell(), "-NoProfile", "-NonInteractive", "-STA",
             "-EncodedCommand", script],
            WINDOWS_CLIPBOARD_TIMEOUT)
    except (OSError, asyncio.TimeoutError) as exc:
        print(f"[clipboard] powershell could not run: {exc!r}", file=sys.stderr, flush=True)
        return {"files": [], "error": "clipboard_unavailable"}
    detail = stderr.decode("utf-8", "replace").strip()
    if rc != 0:
        print(f"[clipboard] powershell failed rc={rc} stderr={detail!r}",
              file=sys.stderr, flush=True)
        return {"files": [], "error": "clipboard_unreadable", "detail": detail[:400]}
    session, windows_paths, image, oversized = None, [], "", False
    for line in stdout.decode("utf-8-sig", "replace").splitlines():
        tag, _, value = line.rstrip("\r").partition("\t")
        if tag == "S":
            session = value.strip()
        elif tag == "F" and value:
            windows_paths.append(value)
        elif tag == "I" and value:
            image = value.strip()
        elif tag == "L":
            oversized = True
    if snapshot:
        if session == "0":
            return {"attachments": [], "error": "clipboard_no_session"}
        if oversized:
            return {"attachments": [], "skipped": 1}
        if windows_paths:
            paths = await asyncio.gather(*(_wslpath_u(path) for path in windows_paths[:5]))
            files = [path for path in paths if path]
            return await asyncio.to_thread(clipboard_file_snapshots, files, len(windows_paths) - len(files))
    files, skipped = [], []
    for windows_path in windows_paths:
        converted = await _wslpath_u(windows_path)
        if converted:
            files.append(converted)
        else:
            skipped.append(windows_path)
    if files:
        return {"files": files, "skipped": skipped} if skipped else {"files": files}
    if windows_paths:
        return {"files": [], "error": "clipboard_unreadable",
                "detail": "wslpath could not convert: " + "; ".join(windows_paths)[:300]}
    if image and snapshot:
        from mobile_image import MAX_IMAGE_BYTES
        max_encoded = 4 * ((MAX_IMAGE_BYTES + 2) // 3)
        try:
            data = base64.b64decode(image, validate=True) if len(image) <= max_encoded else b""
            if 0 < len(data) <= MAX_IMAGE_BYTES and data.startswith(b"\x89PNG\r\n\x1a\n"):
                return {"attachments": [{"name": "Clipboard image.png", "type": "image/png", "data": image}]}
        except ValueError:
            pass
        return {"attachments": [], "skipped": 1}
    if image:
        try:
            saved = save_clipboard_image(base64.b64decode(image, validate=True))
        except (ValueError, OSError) as exc:
            print(f"[clipboard] could not save the pasted image: {exc}",
                  file=sys.stderr, flush=True)
            return {"files": [], "error": "clipboard_unreadable",
                    "detail": f"could not save the image: {exc}"[:400]}
        return {"files": [saved], "image": True}
    if session == "0":
        print("[clipboard] powershell runs in Windows session 0 (no desktop) — "
              "start the backend from WSL in the logged-in Windows desktop "
              "(e.g. Windows Terminal), not over ssh",
              file=sys.stderr, flush=True)
        return {"files": [], "error": "clipboard_no_session"}
    return {"attachments": []} if snapshot else {"files": []}


async def serve_clipboard_files(request: web.Request) -> web.Response:
    """Absolute paths of files on the macOS pasteboard or, under WSL, the
    Windows clipboard (may be []).

    "the reader failed" and "the clipboard holds no files" are different
    answers and must not share a response: the old code sent stderr to
    /dev/null and read empty stdout as ``[]``, so a reader that could not
    reach the pasteboard at all looked exactly like an empty clipboard, and
    the composer told the user there was nothing to paste (2026-08-24).
    """
    if host_kind() == "wsl":
        return web.json_response(await read_windows_clipboard())
    try:
        proc = await asyncio.create_subprocess_exec(
            "osascript", "-l", "JavaScript", "-e", _CLIPBOARD_FILES_JXA.read_text(encoding="utf-8"),
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=4)
    except (OSError, asyncio.TimeoutError) as exc:
        print(f"[clipboard] reader could not run: {exc}", file=sys.stderr,
              flush=True)
        return web.json_response({"files": [], "error": "clipboard_unavailable"})
    detail = stderr.decode("utf-8", "replace").strip()
    raw = stdout.decode("utf-8", "replace").strip()
    if proc.returncode != 0 or not raw:
        print(f"[clipboard] reader failed rc={proc.returncode} "
              f"stdout={raw!r} stderr={detail!r}", file=sys.stderr, flush=True)
        return web.json_response(
            {"files": [], "error": "clipboard_unreadable", "detail": detail[:400]},
            status=200,
        )
    try:
        parsed = json.loads(raw)
    except ValueError:
        print(f"[clipboard] reader returned non-JSON: {raw!r}", file=sys.stderr,
              flush=True)
        return web.json_response({"files": [], "error": "clipboard_unreadable"})
    if isinstance(parsed, list):          # older reader, no change count
        paths, change_count = parsed, None
    else:
        paths = parsed.get("files") or []
        change_count = parsed.get("changeCount")
    files = [p for p in paths if isinstance(p, str) and p]
    if not files and change_count == 0:
        print("[clipboard] pasteboard reports no change count — this process "
              "has no window-server session; restart the backend",
              file=sys.stderr, flush=True)
        return web.json_response({"files": [], "error": "clipboard_no_session"})
    return web.json_response({"files": files})


def clipboard_file_snapshots(paths, skipped=0):
    """Read files returned by the OS clipboard reader, using the upload limits."""
    from mobile_attachment_store import IMAGE_FORMATS
    from mobile_file import MAX_FILE_BYTES
    from mobile_image import MAX_IMAGE_BYTES

    images = IMAGE_FORMATS | {'jpeg', 'webp'}
    attachments = []
    remaining, oversized = MAX_FILE_BYTES, 0
    for path in map(Path, paths):
        extension = path.suffix.lower().lstrip('.')
        if not path.is_absolute():
            skipped += 1
            continue
        limit = min(remaining, MAX_IMAGE_BYTES if extension in images else MAX_FILE_BYTES)
        try:
            fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
            with os.fdopen(fd, 'rb') as handle:
                info = os.fstat(handle.fileno())
                if not stat.S_ISREG(info.st_mode) or not info.st_size:
                    raise ValueError('clipboard_file_size')
                if info.st_size > limit:
                    oversized += 1
                    continue
                data = handle.read(limit + 1)
            if not data:
                raise ValueError('clipboard_file_size')
            if len(data) > limit:
                oversized += 1
                continue
        except (OSError, ValueError):
            skipped += 1
            continue
        attachments.append({
            'name': path.name, 'modified': info.st_mtime_ns // 1_000_000,
            'data': base64.b64encode(data).decode('ascii'),
        })
        remaining -= len(data)
    return {'attachments': attachments, 'skipped': skipped, **({'oversized': oversized} if oversized else {})}


async def serve_clipboard_attachments(request: web.Request) -> web.Response:
    """Read the host clipboard once. The request cannot supply file paths."""
    try:
        if request.content_length is None or request.content_length > 64 or await request.json() != {}:
            raise ValueError('unexpected_body')
    except ValueError:
        return web.json_response({'error': 'clipboard_request_invalid'}, status=400)

    host = host_kind()
    if host == 'wsl':
        result = await read_windows_clipboard(snapshot=True)
    elif host == 'mac':
        try:
            script = _CLIPBOARD_FILES_JXA.read_text(encoding='utf-8')
            rc, output, _ = await _run_reader(
                ['osascript', '-l', 'JavaScript', '-e', script, '--', 'snapshot'], 12)
            result = json.loads(output) if rc == 0 else None
        except (OSError, ValueError, asyncio.TimeoutError):
            result = None
        if not isinstance(result, dict) or not isinstance(result.get('attachments'), list):
            result = {'error': 'clipboard_unavailable'}
        elif result.pop('changeCount', 0) == 0:
            result = {'error': 'clipboard_no_session'}
    else:
        result = {'error': 'clipboard_unsupported'}
    return web.json_response(result, headers={'Cache-Control': 'no-store'})


def tmux_has_non_control_client(tmux_bin: str, session: str) -> bool:
    """Return whether an interactive client is already attached to a session."""
    result = subprocess.run(
        tmux_argv(tmux_bin, "list-clients", "-t", "=" + session, "-F", CLIENT_CONTROL_MODE_FORMAT),
        capture_output=True,
        text=True,
        check=False,
        **tmux_env(tmux_bin),
    )
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or "tmux list-clients failed")
    return any(line.strip() == "0" for line in result.stdout.splitlines())


# --- where the backend runs -------------------------------------------------
# One place decides the host, and every Mac-only feature asks it. "Is this
# WSL" and "can this WSL reach Windows programs" are separate answers: a WSL
# distro with interop or Windows' PATH turned off is still WSL, and must fail
# with a reason rather than fall through to the Mac or plain-Linux path. The
# checks mirror orrery-telemetry's dashboard (server.py _is_wsl/_auto_terminal)
# so the two never disagree about which terminal opens.

WINDOWS_EXE_FALLBACKS = {
    "explorer.exe": "/mnt/c/Windows/explorer.exe",
    "cmd.exe": "/mnt/c/Windows/System32/cmd.exe",
}


def _sys_platform() -> str:
    return sys.platform


def _proc_version() -> str:
    try:
        with open("/proc/version", encoding="utf-8", errors="replace") as fh:
            return fh.read()
    except OSError:
        return ""


def is_wsl() -> bool:
    """True inside a WSL distro (the kernel string carries 'microsoft')."""
    return _sys_platform() == "linux" and "microsoft" in _proc_version().lower()


def wsl_distro() -> str:
    return os.environ.get("WSL_DISTRO_NAME", "").strip()


def windows_exe(name: str) -> str | None:
    """Path of a Windows program reachable from this WSL distro, or None."""
    found = shutil.which(name)
    if found:
        return found
    fallback = WINDOWS_EXE_FALLBACKS.get(name)
    if fallback and os.path.isfile(fallback):
        return fallback
    return None


def host_kind() -> str:
    """'mac', 'wsl' or 'linux'."""
    if _sys_platform() == "darwin":
        return "mac"
    return "wsl" if is_wsl() else "linux"


def wsl_terminal_problem() -> str | None:
    """Why a Windows Terminal tab cannot be opened from here, or None if it can."""
    if not wsl_distro():
        return "WSL_DISTRO_NAME is not set, so wsl.exe cannot be pointed back at this distro"
    if not shutil.which("wt.exe"):
        return "wt.exe (Windows Terminal) is not on PATH; install Windows Terminal or enable appendWindowsPath"
    return None


def host_platform() -> dict[str, Any]:
    """What the cockpit needs to know to label and route host features."""
    kind = host_kind()
    if kind == "wsl":
        problem = wsl_terminal_problem()
        terminal = {"kind": "wt", "label": "Windows Terminal",
                    "available": problem is None, "reason": problem}
        interop = bool(windows_exe("explorer.exe") or shutil.which("wslview") or windows_powershell())
    else:
        # Mac and plain Linux keep the Ghostty route they always had.
        terminal = {"kind": "ghostty", "label": "Ghostty",
                    "available": True, "reason": None}
        interop = False
    return {
        "host": kind,
        "distro": wsl_distro() if kind == "wsl" else None,
        "windows_interop": interop,
        "home_dir": str(Path.home()),
        "terminal": terminal,
        # The macOS pasteboard reader, or Windows PowerShell under WSL.
        "file_paste": kind == "mac" or (kind == "wsl" and windows_clipboard_problem() is None),
    }


async def serve_platform(request: web.Request) -> web.Response:
    return web.json_response(dict(host_platform(), pdfjs=bool(PDFJS_FILES)))


_windows_user_cache: list[str] = []


def windows_user() -> str:
    """The Windows account name under WSL (its /mnt/c/Users/<name> shows up
    in paths), or "" elsewhere or when interop does not answer."""
    if _windows_user_cache:
        return _windows_user_cache[0]
    name = ""
    cmd = windows_exe("cmd.exe") if host_kind() == "wsl" else None
    if cmd:
        try:
            done = subprocess.run([cmd, "/d", "/c", "echo %USERNAME%"], capture_output=True,
                                  text=True, timeout=3, cwd="/")
            value = done.stdout.strip()
            if done.returncode == 0 and value and "%" not in value:
                name = value
        except (OSError, subprocess.SubprocessError):
            name = ""
    _windows_user_cache.append(name)
    return name


def demo_identity() -> dict[str, Any]:
    """The names demo mode hides on screen: the user name from $HOME (and the
    login name, and the Windows account under WSL) and the host name. Only the
    cockpit's own page asks for this, and only in demo mode."""
    home = os.environ.get("HOME") or str(Path.home())
    users = [Path(home).name]
    with contextlib.suppress(Exception):
        import getpass
        users.append(getpass.getuser())
    users.append(windows_user())
    import socket
    full = socket.gethostname()
    hosts = [full, full.split(".", 1)[0]]
    return {
        "home": home,
        "users": [u for u in dict.fromkeys(users) if u],
        "hosts": [h for h in dict.fromkeys(hosts) if h and h not in ("localhost", "")],
    }


async def serve_identity(request: web.Request) -> web.Response:
    return web.json_response(demo_identity(), headers={"Cache-Control": "no-store"})


def shared_demo_state(prefs: dict[str, str]) -> dict[str, Any]:
    raw = prefs.get("orrery.demo.shared.v1")
    value = json.loads(raw) if raw is not None else {"version": 1, "on": False, "words": []}
    if (not isinstance(value, dict) or set(value) - {"hideLocations"} != {"version", "on", "words"}
            or type(value.get("hideLocations", False)) is not bool
            or type(value["version"]) is not int or value["version"] != 1
            or type(value["on"]) is not bool or not isinstance(value["words"], list)
            or any(not isinstance(word, str) or not 2 <= len(word) <= PREFS_MAX_VALUE for word in value["words"])):
        raise ValueError("invalid_demo_state")
    identity = demo_identity() if value["on"] else None
    return {"version": 1, "on": value["on"],
            "words": value["words"] if value["on"] else [],
            "identity": {key: identity[key] for key in ("users", "hosts")} if identity else None}


async def serve_shared_demo(request: web.Request) -> web.Response:
    try:
        state = shared_demo_state(read_prefs(PREFS_PATH))
    except (ValueError, TypeError):
        return web.json_response({"error": "demo_unavailable"}, status=503,
                                 headers={"Cache-Control": "no-store"})
    return web.json_response(state, headers={"Cache-Control": "no-store"})


def launch_ghostty(tmux_bin: str, session: str) -> None:
    """Launch a detached Ghostty client attached to the requested tmux session."""
    require_target(tmux_bin, "attach", session=session)
    subprocess.Popen(
        [GHOSTTY_BIN, f"--title={session}", "-e", *tmux_argv(tmux_bin, "attach", "-t", "=" + session)],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
        close_fds=True,
        **tmux_env(tmux_bin),
    )


WT_UNSAFE_SESSION_RE = re.compile(r"[;\s\"'`$\\]")


def launch_windows_terminal(tmux_bin: str, session: str) -> None:
    """Open a Windows Terminal tab that attaches back into this distro's tmux.

    wt.exe splits its own command line on ';' and the WSL interop re-quotes
    arguments, so a session name that either could reinterpret is refused
    with a reason instead of opening a tab that attaches to something else.
    """
    problem = wsl_terminal_problem()
    if problem:
        raise OSError(problem)
    if WT_UNSAFE_SESSION_RE.search(session):
        raise OSError(f"session name {session!r} cannot be passed through wt.exe")
    require_target(tmux_bin, "attach", session=session)
    run_opener([
        "wt.exe", "-w", "0", "new-tab", "--title", session,
        "wsl.exe", "-d", wsl_distro(), "--exec", "env", "-u", "TMUX", "-u", "TMUX_PANE",
        *tmux_argv(tmux_bin, "attach", "-t", "=" + session),
    ])


def launch_terminal(tmux_bin: str, session: str) -> None:
    """Open an interactive client on the session with the host's terminal."""
    if host_kind() == "wsl":
        launch_windows_terminal(tmux_bin, session)
    else:
        launch_ghostty(tmux_bin, session)


OPENER_WAIT_SECONDS = 5.0

# --- reaching Windows programs from WSL --------------------------------------
# A Windows program started from WSL talks back through the socket named in
# WSL_INTEROP (/run/WSL/<pid>_interop). A tmux server keeps the value from the
# terminal that started it; once that terminal closes, the socket is gone and
# every .exe fails with an interop error on stderr. explorer.exe's own exit
# status means nothing (it exits 1 after opening a window), so that stderr is
# the only sign — without reading it the cockpit said "opened" while nothing
# opened (2026-10-01 seminar, cockpit under WSL).
WSL_INTEROP_DIR = "/run/WSL"
BINFMT_DIR = "/proc/sys/fs/binfmt_misc"
WSL_INTEROP_FAILURE_RE = re.compile(
    r"UtilConnectToInteropServer|UtilBindVsockAnyPort|UtilAcceptVsock|"
    r"Exec format error|interop",
    re.IGNORECASE,
)


def _interop_socket_answers(path: str) -> bool:
    """A socket that accepts a connection right now. A socket file outlives
    the server that made it, so its existence proves nothing.

    WSL's init creates the interop socket as root before it drops to the
    user (and opens it to everyone), so root's is the normal owner; this
    user's is accepted too. Another user's, and a symlink, are not — the
    current value included."""
    try:
        info = os.lstat(path)
    except OSError:
        return False
    if not stat.S_ISSOCK(info.st_mode) or info.st_uid not in (0, os.getuid()):
        return False
    probe = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    probe.settimeout(0.5)
    try:
        probe.connect(path)
    except OSError:
        return False
    finally:
        probe.close()
    return True


def wsl_interop_env() -> dict[str, str]:
    """This process's environment with WSL_INTEROP naming a socket that answers.

    Kept when the current one answers, or when nothing better answers (WSL 1
    has no socket; a guess would not help). Otherwise the newest of this
    user's /run/WSL/*_interop sockets that accepts a connection is used. Any
    answering interop server can start a Windows program; whether it did is
    still judged by the program's own result (run_opener).
    """
    env = dict(os.environ)
    if _interop_socket_answers(env.get("WSL_INTEROP", "")):
        return env
    try:
        names = os.listdir(WSL_INTEROP_DIR)
    except OSError:
        return env
    candidates = []
    for name in names:
        path = os.path.join(WSL_INTEROP_DIR, name)
        if not name.endswith("_interop") or os.path.islink(path):
            continue
        with contextlib.suppress(OSError):
            candidates.append((os.stat(path).st_mtime, path))
    for _, path in sorted(candidates, reverse=True):
        if _interop_socket_answers(path):
            env["WSL_INTEROP"] = path
            break
    return env


def wsl_interop_problem() -> str | None:
    """Why this distro cannot run Windows programs at all, or None if it
    can (or if it cannot be told: binfmt_misc not readable)."""
    try:
        entries = os.listdir(BINFMT_DIR)
    except OSError:
        return None
    if not any(name.startswith("WSLInterop") for name in entries):
        return "Windows interop is turned off in this distro ([interop] enabled=false in /etc/wsl.conf)"
    return None


def run_opener(
    argv: list[str], *, trust_exit_status: bool = True, confirm: bool = False,
    input_data: bytes | None = None,
) -> None:
    """Run `open`/`xdg-open` and raise OSError if it reports a failure.

    The opener used to be fired and forgotten, so a backend that had lost its
    window-server session answered "opened" while nothing opened (2026-09-25:
    a sidecar left from 2026-09-18 ran `open` without effect; a fresh one
    worked). Waiting for the exit status turns that into a visible error.
    `open` returns within a second; if it has not, it is left running and the
    request is treated as delivered.

    explorer.exe exits 1 even when it opened the window, so for it only a
    failure to start at all is an error (``trust_exit_status=False``).
    explorer.exe hands the window over and returns at once; when it has not
    returned in time nothing says a window opened, so with ``confirm`` that
    is an error too, and the caller shows the path instead.
    """
    wsl = host_kind() == "wsl"
    proc = subprocess.Popen(
        argv,
        stdin=subprocess.PIPE if input_data is not None else subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        start_new_session=True,
        env=wsl_interop_env() if wsl else None,
    )
    try:
        _, err = proc.communicate(input=input_data, timeout=OPENER_WAIT_SECONDS)
    except subprocess.TimeoutExpired as exc:
        # Whatever it said before the wait ran out still counts.
        detail = (exc.stderr or b"").decode("utf-8", "replace").strip()
        if wsl and WSL_INTEROP_FAILURE_RE.search(detail):
            raise OSError(f"{argv[0]} did not start: {detail[:300]}") from None
        if confirm:
            raise OSError(
                f"{argv[0]} did not finish within {OPENER_WAIT_SECONDS:g} s; "
                "whether it opened is not confirmed"
            ) from None
        return
    detail = (err or b"").decode("utf-8", "replace").strip()
    failed = proc.returncode != 0 and trust_exit_status
    # A Windows program that never started says so on stderr, whatever its
    # exit status is trusted to mean.
    if wsl and proc.returncode != 0 and WSL_INTEROP_FAILURE_RE.search(detail):
        failed = True
    if failed:
        message = f"{argv[0]} exited {proc.returncode}" + (f": {detail[:300]}" if detail else "")
        print(f"[opener] {message}", file=sys.stderr, flush=True)
        raise OSError(message)


# The URL reaches PowerShell as literal UTF-8 on stdin, so quoting, percent
# escapes and query delimiters do not pass through a Windows command parser.
_WINDOWS_OPEN_URL_PS = """
if (([System.Diagnostics.Process]::GetCurrentProcess().SessionId -eq 0) -or
    (-not [Environment]::UserInteractive)) {
    throw 'The backend cannot reach the Windows desktop. Start it from Windows Terminal.'
}
[Console]::InputEncoding = [System.Text.UTF8Encoding]::new($false)
Start-Process -FilePath ([Console]::In.ReadToEnd()) -ErrorAction Stop
"""


def launch_url(url: str, *, use_wslview: bool = True) -> None:
    """Hand a web URL to the OS default browser (Windows' browser under WSL)."""
    kind = host_kind()
    if kind == "mac":
        run_opener(["open", url])
    elif kind == "wsl":
        if problem := wsl_interop_problem():
            raise OSError(problem)
        wslview = shutil.which("wslview") if use_wslview else None
        powershell = windows_powershell()
        if wslview:
            try:
                run_opener([wslview, url], confirm=True)
                return
            except OSError:
                if not powershell:
                    raise
        if not powershell:
            raise OSError("cannot open the Windows browser: neither wslview nor powershell.exe was found")
        command = base64.b64encode(_WINDOWS_OPEN_URL_PS.encode("utf-16-le")).decode("ascii")
        run_opener([powershell, "-NoProfile", "-NonInteractive", "-EncodedCommand", command],
                   input_data=url.encode("utf-8"), confirm=True)
    else:
        run_opener(["xdg-open", url])


async def open_url(request: web.Request) -> web.Response:
    """Open a http(s) link from a cockpit pane in the user's browser.

    The cockpit runs inside a Tauri webview where window.open() has no
    handler, so xterm's web-links addon posts the URL here instead. Only
    web schemes are accepted: this endpoint must never become a way to run
    `open` on arbitrary files or custom schemes.
    """
    try:
        payload = await request.json()
    except (json.JSONDecodeError, UnicodeDecodeError):
        return web.json_response(
            {"ok": False, "error": "body must be a JSON object"}, status=400
        )
    if not isinstance(payload, dict):
        return web.json_response(
            {"ok": False, "error": "body must be a JSON object"}, status=400
        )
    url = payload.get("url")
    if not isinstance(url, str) or not url or len(url) > 4096:
        return web.json_response({"ok": False, "error": "url is required"}, status=400)
    if any(ch.isspace() or ord(ch) < 32 for ch in url):
        return web.json_response({"ok": False, "error": "url contains whitespace"}, status=400)
    try:
        parts = urllib.parse.urlsplit(url)
    except ValueError:
        return web.json_response({"ok": False, "error": "invalid URL"}, status=400)
    if parts.scheme not in ("http", "https") or not parts.netloc:
        return web.json_response(
            {"ok": False, "error": "only http(s) URLs can be opened"}, status=400
        )
    try:
        await asyncio.to_thread(launch_url, url)
    except OSError as exc:
        return web.json_response(
            {"ok": False, "error": f"failed to open browser: {exc}"}, status=500
        )
    return web.json_response({"ok": True})


class RevealUnavailable(OSError):
    """The file manager could not be reached; `shown` is the path to show the
    person instead, spelled the way their file manager would take it."""

    def __init__(self, reason: str, shown: str) -> None:
        super().__init__(reason)
        self.shown = shown


# A directory that is a macOS bundle (.app and the like) is a program or a
# document to the system: `open` on it launches the app instead of showing the
# folder. Recognised by its suffix or, for one with an unusual name, by
# Contents/Info.plist. A bundle, and any symlink, is revealed (`open -R`),
# never opened; only a plain folder is opened.
MAC_BUNDLE_SUFFIXES = frozenset({
    ".app", ".appex", ".bundle", ".framework", ".plugin", ".kext", ".prefpane",
    ".saver", ".xpc", ".qlgenerator", ".mdimporter", ".component", ".action",
    ".workflow", ".pkg", ".mpkg", ".photoslibrary", ".musiclibrary", ".rtfd",
    ".playground", ".xcodeproj", ".xcworkspace", ".scptd", ".docset",
})


def is_mac_bundle(path: pathlib.Path) -> bool:
    if not path.is_dir():
        return False
    if path.suffix.lower() in MAC_BUNDLE_SUFFIXES:
        return True
    return (path / "Contents" / "Info.plist").is_file()


def reveal_in_finder(path: pathlib.Path) -> str:
    """Show a local path in the file manager: a plain folder opens; a file, a
    bundle or a symlink is revealed (selected in its folder), never launched."""
    kind = "dir" if path.is_dir() else "file"
    host = host_kind()
    if host == "mac":
        if kind == "dir" and (path.is_symlink() or is_mac_bundle(path.resolve())):
            kind = "bundle"
        argv = ["open", str(path)] if kind == "dir" else ["open", "-R", str(path)]
    elif host == "wsl":
        # /mnt/c/... becomes C:\..., a distro path \\wsl.localhost\<distro>\...
        target, unconverted = None, None
        try:
            target = windows_path(path)
        except OSError as exc:
            unconverted = str(exc)
        shown = target or str(path)
        explorer = windows_exe("explorer.exe")
        problem = wsl_interop_problem() or (
            None if explorer else "explorer.exe is not reachable from this WSL distro"
        )
        if problem:
            raise RevealUnavailable(problem, shown)
        if target is None:
            raise RevealUnavailable(unconverted or "wslpath gave no Windows path", shown)
        argv = [explorer, target] if kind == "dir" else [explorer, "/select,", target]
        try:
            run_opener(argv, trust_exit_status=False, confirm=True)
        except OSError as exc:
            raise RevealUnavailable(str(exc), shown) from exc
        return kind
    else:
        argv = ["xdg-open", str(path if kind == "dir" else path.parent)]
    run_opener(argv)
    return kind


def windows_path(path: pathlib.Path) -> str:
    """The Windows spelling of a WSL path (\\\\wsl.localhost\\... or C:\\...)."""
    try:
        done = subprocess.run(
            ["wslpath", "-w", str(path)],
            capture_output=True, text=True, timeout=OPENER_WAIT_SECONDS, check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise OSError(f"wslpath could not run: {exc}") from exc
    converted = done.stdout.strip()
    if done.returncode != 0 or not converted:
        raise OSError(f"wslpath -w failed: {done.stderr.strip()[:300] or done.returncode}")
    return converted


def regular_html(path: pathlib.Path) -> bool:
    return path.suffix.lower() == '.html' and not path.is_symlink() and path.is_file()


def open_pane_path(path: pathlib.Path) -> str:
    if not regular_html(path):
        return reveal_in_finder(path)
    if host_kind() == 'wsl':
        launch_url(windows_path(path), use_wslview=False)
    else:
        launch_url(str(path))
    return 'html'


# Claude Code shortens a long path to fit its pane, with one "…" standing for
# any run of characters — across folders too: "runs/The-fin-to-lim…/note.md"
# is runs/The-fin-to-limb-…-20261001T224253/draft/note.md. Clicked as printed
# it named nothing, so the cockpit answered "no such path" (2026-10-01
# seminar, a narrow pane under WSL).
#
# The "…" is read only when the text names nothing as it is. The search runs
# under the folder before the "…", never follows or returns a symlink (so it
# stays under that folder), and stops after ELLIPSIS_MAX_ENTRIES entries in
# all — the top folder's included, across every prefix a probe tries. A
# search cut short resolves nothing; several matches open nothing and are
# listed for the person to choose from.
ELLIPSIS = "\u2026"
ELLIPSIS_MAX_DEPTH = 6
ELLIPSIS_MAX_ENTRIES = 5000
SHOWN_PATH_MAX_LISTED = 5


class WalkBudget:
    """Directory entries an ellipsis search may still look at."""

    def __init__(self, entries: int | None = None) -> None:
        self.left = ELLIPSIS_MAX_ENTRIES if entries is None else entries
        self.exhausted = False

    def take(self) -> bool:
        if self.left <= 0:
            self.exhausted = True
            return False
        self.left -= 1
        return True


def shown_path_matches(
    text: str, budget: WalkBudget | None = None
) -> list[pathlib.Path] | None:
    """The existing paths ``text`` may name, reading one "…" as Claude Code's
    shortening when the text itself names nothing. None when the search ran
    out of budget: then nothing is known, not "no match"."""
    path = pathlib.Path(text).expanduser()
    if path.exists():
        return [path]
    if text.count(ELLIPSIS) != 1:
        return []
    head, tail = str(path).split(ELLIPSIS)
    base, _, prefix = head.rpartition("/")
    base = base or "/"
    if not tail or not os.path.isdir(base):
        return []
    budget = budget or WalkBudget()
    matches: list[pathlib.Path] = []
    pending = [(base, 0)]
    while pending:
        folder, depth = pending.pop()
        try:
            entries = os.scandir(folder)
        except OSError:
            continue
        with entries:
            for entry in entries:
                if not budget.take():
                    return None
                if depth == 0 and not entry.name.startswith(prefix):
                    continue
                try:
                    if entry.is_symlink():
                        continue
                    is_dir = entry.is_dir(follow_symlinks=False)
                except OSError:
                    continue
                if entry.path.endswith(tail) and len(entry.path) >= len(head) + len(tail):
                    matches.append(pathlib.Path(entry.path))
                if is_dir and depth < ELLIPSIS_MAX_DEPTH:
                    pending.append((entry.path, depth + 1))
    return sorted(matches)


def resolve_shown_path(text: str) -> pathlib.Path | None:
    """The one existing path ``text`` names, or None (nothing, several, or
    the search ran out)."""
    matches = shown_path_matches(text)
    return matches[0] if matches and len(matches) == 1 else None


def probe_shown_path(text: str, *, cwd: Path | None = None) -> tuple[str, list[pathlib.Path]] | None:
    """The longest leading part of ``text`` that names an existing path, with
    what it names. One budget covers every prefix tried."""
    if cwd is None and not text.startswith(("/", "~")):
        return None
    # Candidate ends: before any ASCII / ideographic space and before any
    # non-ASCII character (prose such as "…/logs はうまくいかない" follows a
    # path without a space), plus the end of the text. Longest first.
    ends = [
        i for i, ch in enumerate(text)
        if ch in " \u3000)]}>\"'`" or (cwd is None and not ch.isascii() and ch != ELLIPSIS)
    ]
    ends.append(len(text))
    seen: set[str] = set()
    budget = WalkBudget()
    for end in sorted(set(ends), reverse=True):
        candidate = text[:end].rstrip(" \u3000")
        stripped = candidate.rstrip(".,;:!?")
        if cwd is not None:
            # Use literal names before interpreting punctuation or :line:column.
            for name in (candidate, stripped, re.sub(r":[0-9]+(?::[0-9]+)?$", "", stripped)):
                if name in seen or not re.fullmatch(r"[^/:]+/[^/].*", name):
                    continue
                seen.add(name)
                path = cwd / name
                try:
                    if path.exists():
                        return stripped if name != candidate else candidate, [path]
                except OSError:
                    continue
            continue
        candidate = stripped
        if len(candidate) < 2 or candidate in seen:
            continue
        seen.add(candidate)
        try:
            matches = shown_path_matches(candidate, budget)
        except OSError:
            continue
        if matches is None:
            return None
        if matches:
            return candidate, matches
    return None


def longest_existing_path_prefix(text: str) -> str | None:
    """Return the longest space-delimited prefix of ``text`` that names an existing path.

    Pane output prints paths with spaces unquoted ("…/21_Coding Projects/orrery"),
    so the client cannot tell where the path ends. Try the whole text first, then
    drop one space-separated word at a time.
    """
    found = probe_shown_path(text)
    return found[0] if found else None


async def path_probe(request: web.Request) -> web.Response:
    """Tell the cockpit how much of a printed line is an existing local path."""
    try:
        payload = await request.json()
    except (json.JSONDecodeError, UnicodeDecodeError):
        return web.json_response({"ok": False, "error": "body must be a JSON object"}, status=400)
    text = payload.get("text") if isinstance(payload, dict) else None
    if not isinstance(text, str) or not text or len(text) > 4096 or "\x00" in text:
        return web.json_response({"ok": False, "error": "text is required"}, status=400)
    cwd = None
    relative = not text.startswith(("/", "~"))
    if relative:
        session, pane_id = payload.get("session"), payload.get("paneId")
        if not isinstance(session, str) or not isinstance(pane_id, str) or not session or not pane_id:
            return web.json_response({"ok": False, "error": "session and paneId are required"}, status=400)
        cwd = await pane_probe_cwd(request.app, session, pane_id)
    found = await asyncio.to_thread(probe_shown_path, text, cwd=cwd) if not relative or cwd else None
    if found is None:
        return web.json_response({"ok": False, "error": "no such path"}, status=404)
    shown, matches = found
    payload: dict[str, Any] = {"ok": True, "path": shown, "length": len(shown)}
    if len(matches) == 1:
        # The link opens what it was resolved to here, not whatever the text
        # resolves to by the time it is clicked.
        payload["resolved"] = str(matches[0])
    return web.json_response(payload)


def composer_pane_state(app, session, wire_pane):
    manager = app.get(BRIDGE_MANAGER_KEY)
    if manager is None:
        return None
    keys = {key for key, state in manager.states.items() if state.bridge.config.session == session}
    state = manager._find_attached_pane(keys, wire_pane)
    return state if state is not None and not state.bridge._closed else None


async def pane_probe_cwd(app: web.Application, session: str, wire_pane: str) -> Path | None:
    state = composer_pane_state(app, session, wire_pane)
    if state is None:
        return None
    bridge = state.bridge
    pane_id = wire_pane
    pane = bridge.panes[pane_id]
    try:
        result = await bridge.send_command([
            "display-message", "-p", "-t", pane_id,
            "#{session_id}\t#{window_id}\t#{pane_id}\t#{pane_current_path}",
        ], timeout=3)
    except (OSError, RuntimeError, asyncio.TimeoutError):
        return None
    if (not result or not result.ok or result.overflow or len(result.lines) != 1
            or composer_pane_state(app, session, wire_pane) is not state):
        return None
    fields = result.lines[0].split("\t", 3)
    if len(fields) != 4 or fields[:3] != [pane.session_id, pane.window_id, pane_id]:
        return None
    cwd = fields[3]
    return Path(cwd) if cwd.startswith("/") and not any(ch in cwd for ch in "\x00\r\n") else None


def attachment_source_version(info):
    seconds, nanos = divmod(info.st_ctime_ns, 1_000_000_000)
    return f'{info.st_dev}:{info.st_ino}:{info.st_size}:{seconds}:{nanos}'


def read_attachment_source(source, source_version=None):
    """Read a selected regular file, or return None above the desktop upload limit."""
    from mobile_file import MAX_FILE_BYTES

    try:
        fd = os.open(source, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
        with os.fdopen(fd, 'rb') as stream:
            info = os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode):
                raise ValueError('attachment_source_unreadable')
            if source_version is not None and source_version != attachment_source_version(info):
                dev, ino, size, seconds, nanos = map(int, source_version.split(':'))
                selected_ctime_ns = seconds * 1_000_000_000 + nanos
                # Allow xattr-only ctime changes; ordinary same-size saves advance mtime, but a restored mtime can pass.
                mismatch = next((field for field, changed in (
                    ('dev', dev != info.st_dev), ('ino', ino != info.st_ino), ('size', size != info.st_size),
                    ('ctime', nanos >= 1_000_000_000 or selected_ctime_ns > info.st_ctime_ns),
                    ('mtime', info.st_mtime_ns > selected_ctime_ns),
                ) if changed), None)
                if mismatch:
                    logging.warning("Attachment source mismatch: %s", mismatch)
                    raise ValueError('attachment_source_unreadable')
            if info.st_size > MAX_FILE_BYTES:
                if source_version is not None:
                    raise ValueError('file_too_large')
                return None
            raw = stream.read(MAX_FILE_BYTES + 1)
            if source_version is not None and (
                len(raw) != info.st_size or attachment_source_version(info) != attachment_source_version(os.fstat(stream.fileno()))
            ):
                logging.warning("Attachment source mismatch during read: length or file version")
                raise ValueError('attachment_source_unreadable')
    except OSError as error:
        raise ValueError('attachment_source_unreadable') from error
    return raw if len(raw) <= MAX_FILE_BYTES else None


def stage_prompt_attachment_path(workspace, source, *, label=None, source_version=None):
    """Copy a selected regular file within the desktop upload limit."""
    from mobile_attachment_store import store, valid_extension
    from mobile_image import save_image_bytes

    path = Path(source)
    raw = read_attachment_source(path, source_version)
    if raw is None:
        return None
    extension = path.suffix.lower().lstrip('.')
    if extension in {'jpg', 'jpeg', 'png', 'webp'}:
        return save_image_bytes(workspace, raw, label=label or path.name)
    return store(workspace, 'file', extension if valid_extension('file', extension) else '',
                 raw, label=label or path.name)


def valid_attachment_source(source):
    return (isinstance(source, str) and len(source) <= 4096 and source.startswith('/')
            and re.search(r'[\x00-\x1f\x7f-\x9f]', source) is None and '..' not in Path(source).parts)


ATTACHMENT_SOURCE_VERSION = re.compile(r'-?[0-9]{1,20}(?::[0-9]{1,20}){4}')


async def serve_sticker_reply_file(request: web.Request) -> web.Response:
    """The bytes of a file chosen on a sticker, for the page to send to another computer."""
    def refuse(error, status):
        return web.json_response({'ok': False, 'error': error}, status=status, headers={'Cache-Control': 'no-store'})

    try:
        data = json.loads(await request.content.read(16385)) if (request.content_length or 16385) <= 16384 else None
    except ValueError:
        data = None
    if (not isinstance(data, dict) or set(data) != {'path', 'sourceVersion'}
            or not valid_attachment_source(data['path']) or not isinstance(data['sourceVersion'], str)
            or not ATTACHMENT_SOURCE_VERSION.fullmatch(data['sourceVersion'])):
        return refuse('attachment_source_invalid', 400)
    try:
        raw = await asyncio.to_thread(read_attachment_source, data['path'], data['sourceVersion'])
    except ValueError as error:
        return refuse(str(error), 422)
    return web.Response(body=raw, content_type='application/octet-stream',
                        headers={'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff'})


async def serve_prompt_attachment(request: web.Request) -> web.Response:
    """Place a selected attachment in the bound pane's workspace."""
    from conversation_preview import attachment_root_path
    from mobile_file import MAX_FILE_BYTES, MAX_FILE_JSON, save_file
    from mobile_image import save_image
    from mobile_input import InputRefused, decode_json

    def reject(error, status, *, os_error=None):
        logging.warning("ORRERY attachment refused: reason=%s status=%d errno=%s",
                        error, status, getattr(os_error, 'errno', None))
        return web.json_response({'ok': False, 'error': error}, status=status,
                                 headers={'Cache-Control': 'no-store'})

    max_size = MAX_FILE_JSON
    size = request.content_length
    if size is None or size < 1 or size > max_size or request.headers.get('Content-Encoding'):
        return reject('invalid_attachment_size', 413)
    try:
        raw = await asyncio.wait_for(request.content.readexactly(size), timeout=20)
        data = decode_json(raw, max_bytes=max_size)
    except (InputRefused, asyncio.TimeoutError, asyncio.IncompleteReadError, OSError) as error:
        return reject('invalid_attachment', 400, os_error=error)
    kind, name, pane, instance = (data.get(key) for key in ('kind', 'session', 'paneId', 'incarnation'))
    expected = {'kind', 'session', 'paneId', 'incarnation', 'sourcePath' if kind == 'path' else 'data'}
    source = data.get('sourcePath')
    if kind == 'path' and 'sourceVersion' in data:
        version = data['sourceVersion']
        if not isinstance(version, str) or not ATTACHMENT_SOURCE_VERSION.fullmatch(version):
            return reject('attachment_source_invalid', 400)
        expected.add('sourceVersion')
    label = data.get('label')
    if 'label' in data:
        expected.add('label')
    if kind == 'file':
        expected.add('format')
    if (kind not in ('image', 'file', 'path') or set(data) != expected
            or not isinstance(name, str) or not re.fullmatch(r'[A-Za-z][A-Za-z0-9_-]{0,95}', name)
            or not isinstance(pane, str) or not re.fullmatch(r'%[0-9]+', pane)
            or not isinstance(instance, str) or not re.fullmatch(r'[a-f0-9]{32}', instance)
            or 'label' in data and (not isinstance(label, str) or len(label) > 256)):
        return reject('invalid_attachment_target', 400)
    if kind == 'path' and not valid_attachment_source(source):
        return reject('attachment_source_invalid', 400)

    state = composer_pane_state(request.app, name, pane)
    if state is None or state.bridge._incarnation != instance:
        return reject('attachment_target_changed', 409)
    try:
        cwd = await pane_probe_cwd(request.app, name, pane)
        workspace = attachment_root_path(str(cwd)) if cwd is not None else None
        if workspace is None:
            return reject('attachment_workspace_unavailable', 409)
        if kind == 'path':
            path = await asyncio.to_thread(stage_prompt_attachment_path, workspace, source, label=label,
                                           source_version=data.get('sourceVersion'))
        elif kind == 'image':
            path = await asyncio.to_thread(save_image, workspace, data['data'], label=label, max_bytes=MAX_FILE_BYTES)
        else:
            path = await asyncio.to_thread(save_file, workspace,
                                           {'format': data['format'], 'data': data['data']}, label=label)
        current = await pane_probe_cwd(request.app, name, pane)
        if (composer_pane_state(request.app, name, pane) is not state or current != cwd):
            return reject('attachment_target_changed', 409)
        if path is None:
            return web.json_response({'ok': True, 'path': source, 'original': True},
                                     headers={'Cache-Control': 'no-store'})
        relative = './' + Path(path).relative_to(workspace).as_posix()
    except ValueError as error:
        reason = str(error)
        if reason in {'file_empty', 'file_too_large', 'image_too_large', 'image_pixels_too_large',
                      'image_invalid', 'image_format_unsupported', 'image_decoder_unavailable',
                      'image_folder_full', 'file_folder_full', 'attachment_source_unreadable'}:
            return reject(reason, 422, os_error=error.__cause__)
        return reject('attachment_save_failed', 422)
    except PermissionError as error:
        return reject('attachment_workspace_unwritable', 422, os_error=error)
    except OSError as error:
        reason = 'attachment_workspace_full' if error.errno == errno.ENOSPC else 'attachment_save_failed'
        return reject(reason, 422, os_error=error)
    except TargetRefused:
        return reject('attachment_target_changed', 409)
    references = request.app.get(CONVERSATION_REFERENCES_KEY)
    if references is not None:
        references.remember_upload(name, relative, path)
    return web.json_response({'ok': True, 'path': relative}, headers={'Cache-Control': 'no-store'})


FILE_MANAGER_NAMES = {"mac": "Finder", "wsl": "Explorer", "linux": "the file manager"}


async def reveal_path(request: web.Request) -> web.Response:
    """Open a regular HTML file or reveal an existing absolute or home-relative path."""
    try:
        payload = await request.json()
    except (json.JSONDecodeError, UnicodeDecodeError):
        return web.json_response(
            {"ok": False, "error": "body must be a JSON object"}, status=400
        )
    if not isinstance(payload, dict):
        return web.json_response(
            {"ok": False, "error": "body must be a JSON object"}, status=400
        )
    raw = payload.get("path")
    if not isinstance(raw, str) or not raw or len(raw) > 4096 or "\x00" in raw:
        return web.json_response({"ok": False, "error": "path is required"}, status=400)
    # A path the probe already resolved is opened as it is: if it has gone,
    # a "…" in its name must not be read as a shortening and land elsewhere.
    literal = payload.get("literal") is True
    if not (raw.startswith("/") or raw.startswith("~")):
        return web.json_response(
            {"ok": False, "error": "path must be absolute or start with ~"}, status=400
        )
    if literal:
        exact = pathlib.Path(raw).expanduser()
        matches = [exact] if exact.exists() else []
    else:
        matches = await asyncio.to_thread(shown_path_matches, raw)
    if matches is None:
        return web.json_response(
            {"ok": False, "error": "too many entries to search; not opened"}, status=422
        )
    if not matches:
        return web.json_response({"ok": False, "error": "no such path"}, status=404)
    if len(matches) > 1:
        listed = [str(match) for match in matches[:SHOWN_PATH_MAX_LISTED]]
        return web.json_response(
            {
                "ok": False,
                "error": f"{len(matches)} paths match; not opened",
                "candidates": listed,
            },
            status=409,
        )
    path = matches[0]
    # A sticker's button promises the folder, also for a page.
    reveal = payload.get("reveal") is True
    manager = "the browser" if not reveal and regular_html(path) else FILE_MANAGER_NAMES.get(host_kind(), "the file manager")
    try:
        kind = await asyncio.to_thread(reveal_in_finder if reveal else open_pane_path, path)
    except RevealUnavailable as exc:
        # The cockpit shows `show` for the person to open by hand.
        return web.json_response(
            {"ok": False, "error": f"failed to open {manager}: {exc}", "show": exc.shown},
            status=500,
        )
    except OSError as exc:
        return web.json_response(
            {"ok": False, "error": f"failed to open {manager}: {exc}"}, status=500
        )
    return web.json_response({"ok": True, "kind": kind, "path": str(path)})


async def obsidian(request: web.Request) -> web.Response:
    """Say which notes a local Obsidian vault holds, where one named by another computer is, or open one."""
    try:
        payload = await request.json()
        if not isinstance(payload, dict) or len(payload) != 1:
            raise ValueError
        paths, note = payload.get("paths"), payload.get("open")
        if "paths" in payload and (not isinstance(paths, list) or len(paths) > 200):
            raise ValueError
        if not {"paths", "named", "open"} & set(payload):
            raise ValueError
    except ValueError:
        return web.json_response({"ok": False, "error": "invalid request"}, status=400)

    kind = host_kind()
    if "paths" in payload:
        def look():
            known = vault_notes.vaults(kind)
            return bool(known), [vault_notes.find_note(path, known) is not None for path in paths]
        available, notes = await asyncio.to_thread(look)
        return web.json_response({"ok": True, "available": available, "notes": notes},
                                 headers={"Cache-Control": "no-store"})

    if "named" in payload:
        path = await asyncio.to_thread(lambda: vault_notes.find_named(payload["named"], vault_notes.vaults(kind)))
        return web.json_response({"ok": True, "path": path}, headers={"Cache-Control": "no-store"})

    def open_note():
        found = vault_notes.find_note(note, vault_notes.vaults(kind))
        if found:
            launch_url(vault_notes.note_url(found), use_wslview=False)
        return found
    try:
        if not await asyncio.to_thread(open_note):
            return web.json_response({"ok": False, "error": "This note is not in a vault on this computer"}, status=404)
    except OSError as exc:
        return web.json_response({"ok": False, "error": f"failed to open Obsidian: {exc}"}, status=500)
    return web.json_response({"ok": True})


async def open_ghostty(request: web.Request) -> web.Response:
    try:
        payload = await request.json()
    except (json.JSONDecodeError, UnicodeDecodeError):
        return web.json_response(
            {"ok": False, "error": "body must be a JSON object"},
            status=400,
        )
    if not isinstance(payload, dict):
        return web.json_response(
            {"ok": False, "error": "body must be a JSON object"},
            status=400,
        )

    session = payload.get("session")
    if not isinstance(session, str) or not session:
        return web.json_response(
            {"ok": False, "error": "session is required"},
            status=400,
        )

    tmux_bin = request.app[TMUX_BIN_KEY]
    try:
        exists = await asyncio.to_thread(tmux_session_exists, tmux_bin, session)
    except OSError as exc:
        return web.json_response(
            {"ok": False, "error": f"tmux unavailable: {exc}"},
            status=500,
        )
    if not exists:
        return web.json_response(
            {"ok": False, "error": "unknown tmux session"},
            status=400,
        )

    try:
        already = await asyncio.to_thread(
            tmux_has_non_control_client,
            tmux_bin,
            session,
        )
    except (OSError, RuntimeError) as exc:
        return web.json_response(
            {"ok": False, "error": f"failed to inspect tmux clients: {exc}"},
            status=500,
        )
    if already:
        return web.json_response({"ok": True, "already": True})

    try:
        await asyncio.to_thread(launch_terminal, tmux_bin, session)
    except (OSError, TargetRefused) as exc:
        if isinstance(exc, TargetRefused):
            return web.json_response({"ok":False,"error":str(exc)}, status=409)
        label = host_platform()["terminal"]["label"]
        return web.json_response(
            {"ok": False, "error": f"failed to open {label}: {exc}"},
            status=500,
        )
    return web.json_response({"ok": True, "already": False})


async def serve_health(request: web.Request) -> web.Response:
    # Alive is all this asks: the small version route answers it. The full
    # roster (/api/agents) is about half a megabyte and about a second of the
    # dashboard's time, and the cockpit checks this often.
    http_session = request.app[HTTP_SESSION_KEY]
    try:
        async with http_session.get(
            DASHBOARD_URL + "/api/version",
            timeout=ClientTimeout(total=1),
        ):
            dashboard_online = True
    except (ClientError, asyncio.TimeoutError):
        dashboard_online = False
    runtime={'runtime_mode':'global' if os.environ.get('AGENTSTACK_RUNTIME_MODE')=='global' else 'legacy'}
    return web.json_response(
        {
            "backend": "ok",
            "boot": BACKEND_BOOT_ID,
            "listening_at": BACKEND_LISTENING_AT,
            "dashboard": dashboard_online,
            "root": BACKEND_ROOT,
            "commit": BACKEND_COMMIT,
            "runtime": runtime,
            "restart_guard": True,
        }
    )


def parse_mail_limit(request: web.Request, default: int) -> int:
    raw_limit = request.query.get("limit")
    if raw_limit is None:
        return default
    try:
        limit = int(raw_limit)
    except ValueError as exc:
        raise ValueError("limit must be an integer between 1 and 100") from exc
    if not 1 <= limit <= 100:
        raise ValueError("limit must be an integer between 1 and 100")
    return limit


def mail_excerpt(body_md: str | None) -> str:
    body = (body_md or "").strip()
    first_line = body.split("\n", 1)[0] if body else ""
    return BODY_HEAD_STRIP_RE.sub("", first_line).replace("`", "")[:120]


def mail_connection() -> sqlite3.Connection:
    connection = sqlite3.connect(f"file:{MAIL_DB}?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    return connection


SCOPE_PROJECT = "project"
SCOPE_INSTANCE = "instance"


@dataclass(frozen=True)
class MailScope:
    """How this cockpit names the one Mail project it may read.

    ``project`` keeps the historical human key. ``instance`` is the single-scope
    runtime: the key no longer exists, so the one project row is the scope.
    """

    mode: str = SCOPE_PROJECT
    project_key: str | None = None
    mail_instance_id: str | None = None


class MailScopeUnavailable(RuntimeError):
    """The configured Mail DB cannot prove the dashboard's reported scope."""


def parse_scope_mode(payload: Any) -> str:
    """Read scope_mode from a dashboard /api/version answer.

    Older Telemetry does not send the field; that answer means the historical
    project scope, never an error.
    """
    mode = payload.get("scope_mode") if isinstance(payload, dict) else None
    return SCOPE_INSTANCE if mode == SCOPE_INSTANCE else SCOPE_PROJECT


async def dashboard_scope_mode(request: web.Request) -> MailScope:
    shared = request.app.get(DASHBOARD_SCOPE_KEY)
    now = asyncio.get_running_loop().time()
    cached = shared.get("mode") if shared is not None else None
    if cached and now - cached[0] < DASHBOARD_SCOPE_SECONDS:
        return cached[1]

    async def fetch() -> MailScope:
        try:
            async with request.app[HTTP_SESSION_KEY].get(
                DASHBOARD_URL + "/api/version",
                timeout=ClientTimeout(total=DASHBOARD_SCOPE_TIMEOUT),
            ) as response:
                if response.status == 503:
                    error = await response.json()
                    if isinstance(error, dict) and error.get("error") == "mail_instance_scope_unavailable":
                        raise MailScopeUnavailable("mail_instance_scope_unavailable")
                if response.status != 200:
                    raise ValueError("scope_unavailable")
                payload = await response.json()
        except (ClientError, asyncio.TimeoutError, ValueError, TypeError):
            # No confirmed answer: answer as the historical scope and let the
            # next mail request ask again instead of pinning the guess.
            raise LookupError("scope_unknown") from None
        if parse_scope_mode(payload) == SCOPE_INSTANCE:
            return MailScope(mode=SCOPE_INSTANCE, mail_instance_id=payload.get("mail_instance_id"))
        return MailScope(mode=SCOPE_PROJECT)

    shared = {} if shared is None else shared
    refusals = shared.get("refusals", 0)
    try:
        scope = await fetch()
        if shared.get("refusals", 0) != refusals:
            raise LookupError("refused_meanwhile")
        shared["mode"] = (asyncio.get_running_loop().time(), scope)
    except MailScopeUnavailable:
        # Explicit instance-scope refusal is not an old dashboard response:
        # ask again next time, and read nothing until an instance is named.
        # Answers that were asked for before it no longer count.
        shared["refusals"] = shared.get("refusals", 0) + 1
        shared.pop("mode", None)
        scope = MailScope(mode=SCOPE_INSTANCE)
    except LookupError:
        # A dashboard that is restarting keeps the instance scope it answered last.
        return shared.get("instance") or MailScope(mode=SCOPE_PROJECT)
    shared["instance"] = scope if scope.mode == SCOPE_INSTANCE else None
    return scope


async def mail_scope(request: web.Request) -> MailScope | None:
    """The scope for this read; None means the historical key is missing."""
    scope = await dashboard_scope_mode(request)
    if scope.mode == SCOPE_INSTANCE:
        return scope
    if MAIL_PROJECT_KEY is None:
        return None
    return MailScope(mode=SCOPE_PROJECT, project_key=MAIL_PROJECT_KEY)


def mail_project_filter(
    connection: sqlite3.Connection, scope: MailScope
) -> tuple[str, tuple[Any, ...]]:
    """The SQL condition for one scope, and its parameters.

    Instance scope is resolved inside the same connection as the read. A
    database that does not hold exactly one project is refused instead of
    guessing one, so two projects can never be mixed into one feed.
    """
    if scope.mode == SCOPE_INSTANCE:
        # Match the advertised instance and cutover marker in the same read
        # snapshot as the message query, including after a cached version reply.
        if not scope.mail_instance_id:
            raise MailScopeUnavailable("mail_instance_scope_unavailable")
        try:
            connection.execute("BEGIN")
            identity = connection.execute(
                "SELECT instance_id FROM mail_instances WHERE id=1"
            ).fetchone()
            mode = connection.execute(
                "SELECT value FROM namespace_metadata WHERE key='scope_mode'"
            ).fetchone()
        except sqlite3.Error as exc:
            raise MailScopeUnavailable("mail_instance_scope_unavailable") from exc
        if (identity is None or identity[0] != scope.mail_instance_id
                or mode is None or mode[0] != SCOPE_INSTANCE):
            raise MailScopeUnavailable("mail_instance_scope_unavailable")
        ids = [int(row[0]) for row in connection.execute("SELECT id FROM projects LIMIT 2")]
        if len(ids) != 1:
            raise MailScopeUnavailable("scope_not_single_project")
        return "p.id = ?", (ids[0],)
    return "p.human_key = ?", (scope.project_key,)


def aggregate_mail_rows(
    rows: list[sqlite3.Row],
    *,
    include_body: bool = False,
) -> list[dict[str, Any]]:
    messages: dict[int, dict[str, Any]] = {}
    for row in rows:
        message_id = int(row["id"])
        message = messages.get(message_id)
        if message is None:
            message = {
                "id": message_id,
                "ts": row["ts"],
                "sender": row["sender"],
                "recipients": [],
                "subject": row["subject"] or "",
                "importance": (row["importance"] or "normal").lower(),
                "thread_id": row["thread_id"],
            }
            if include_body:
                message["body_md"] = row["body_md"] or ""
            else:
                message["excerpt"] = mail_excerpt(row["body_md"])
            messages[message_id] = message
        if row["recipient"] is not None:
            message["recipients"].append(
                {
                    "name": row["recipient"],
                    "kind": row["recipient_kind"],
                }
            )
    return list(messages.values())


def query_mail_recent(
    limit: int, agent: str | None, scope: MailScope | None = None
) -> list[dict[str, Any]]:
    scope = scope or MailScope(mode=SCOPE_PROJECT, project_key=MAIL_PROJECT_KEY)
    agent_filter = ""
    extra: list[Any] = []
    if agent:
        agent_filter = """
          AND (
              sa.name = ?
              OR EXISTS (
                  SELECT 1
                  FROM message_recipients filter_mr
                  JOIN agents filter_ra ON filter_ra.id = filter_mr.agent_id
                  WHERE filter_mr.message_id = m.id
                    AND filter_ra.name = ?
              )
          )
        """
        extra.extend((agent, agent))
    extra.append(limit)
    with contextlib.closing(mail_connection()) as connection:
        project_filter, project_params = mail_project_filter(connection, scope)
        params = [*project_params, *extra]
        rows = connection.execute(
            f"""
            WITH picked AS (
                SELECT m.id,
                       CAST(strftime('%s', m.created_ts) AS INTEGER) AS ts,
                       m.created_ts,
                       m.subject,
                       m.body_md,
                       m.importance,
                       m.thread_id,
                       sa.name AS sender
                FROM messages m
                JOIN projects p ON p.id = m.project_id
                JOIN agents sa ON sa.id = m.sender_id
                WHERE {project_filter}
                {agent_filter}
                ORDER BY m.created_ts DESC, m.id DESC
                LIMIT ?
            )
            SELECT picked.id,
                   picked.ts,
                   picked.subject,
                   picked.body_md,
                   picked.importance,
                   picked.thread_id,
                   picked.sender,
                   ra.name AS recipient,
                   mr.kind AS recipient_kind
            FROM picked
            LEFT JOIN message_recipients mr ON mr.message_id = picked.id
            LEFT JOIN agents ra ON ra.id = mr.agent_id
            ORDER BY picked.created_ts DESC,
                     picked.id DESC,
                     mr.kind,
                     ra.name
            """,
            params,
        ).fetchall()
    return aggregate_mail_rows(rows)


def query_mail_message(
    message_id: int, scope: MailScope | None = None
) -> dict[str, Any] | None:
    scope = scope or MailScope(mode=SCOPE_PROJECT, project_key=MAIL_PROJECT_KEY)
    with contextlib.closing(mail_connection()) as connection:
        project_filter, project_params = mail_project_filter(connection, scope)
        rows = connection.execute(
            f"""
            SELECT m.id,
                   CAST(strftime('%s', m.created_ts) AS INTEGER) AS ts,
                   m.subject,
                   m.body_md,
                   m.importance,
                   m.thread_id,
                   sa.name AS sender,
                   ra.name AS recipient,
                   mr.kind AS recipient_kind
            FROM messages m
            JOIN projects p ON p.id = m.project_id
            JOIN agents sa ON sa.id = m.sender_id
            LEFT JOIN message_recipients mr ON mr.message_id = m.id
            LEFT JOIN agents ra ON ra.id = mr.agent_id
            WHERE {project_filter}
              AND m.id = ?
            ORDER BY mr.kind, ra.name
            """,
            (*project_params, message_id),
        ).fetchall()
    messages = aggregate_mail_rows(rows, include_body=True)
    return messages[0] if messages else None


def query_mail_thread(
    thread_id: str, limit: int, scope: MailScope | None = None
) -> list[dict[str, Any]]:
    scope = scope or MailScope(mode=SCOPE_PROJECT, project_key=MAIL_PROJECT_KEY)
    with contextlib.closing(mail_connection()) as connection:
        project_filter, project_params = mail_project_filter(connection, scope)
        rows = connection.execute(
            f"""
            WITH picked AS (
                SELECT m.id,
                       CAST(strftime('%s', m.created_ts) AS INTEGER) AS ts,
                       m.created_ts,
                       m.subject,
                       m.body_md,
                       m.importance,
                       m.thread_id,
                       sa.name AS sender
                FROM messages m
                JOIN projects p ON p.id = m.project_id
                JOIN agents sa ON sa.id = m.sender_id
                WHERE {project_filter}
                  AND m.thread_id = ?
                ORDER BY m.created_ts ASC, m.id ASC
                LIMIT ?
            )
            SELECT picked.id,
                   picked.ts,
                   picked.subject,
                   picked.body_md,
                   picked.importance,
                   picked.thread_id,
                   picked.sender,
                   ra.name AS recipient,
                   mr.kind AS recipient_kind
            FROM picked
            LEFT JOIN message_recipients mr ON mr.message_id = picked.id
            LEFT JOIN agents ra ON ra.id = mr.agent_id
            ORDER BY picked.created_ts ASC,
                     picked.id ASC,
                     mr.kind,
                     ra.name
            """,
            (*project_params, thread_id, limit),
        ).fetchall()
    return aggregate_mail_rows(rows)


def mail_sqlite_error(exc: sqlite3.Error) -> web.Response:
    return web.json_response(
        {
            "ok": False,
            "error": f"{type(exc).__name__}: {exc}",
            "messages": [],
        }
    )


def mail_project_not_configured(*, include_messages: bool) -> web.Response:
    payload: dict[str, Any] = {
        "ok": False,
        "error": "project key not configured",
    }
    if include_messages:
        payload["messages"] = []
    return web.json_response(payload)


def mail_scope_unavailable(*, include_messages: bool, reason: str) -> web.Response:
    """Refuse reads when the local Mail DB cannot prove instance scope."""
    payload: dict[str, Any] = {
        "ok": False,
        "error": reason,
    }
    if include_messages:
        payload["messages"] = []
    return web.json_response(payload, status=409 if reason == "scope_not_single_project" else 503)


async def serve_mail_recent(request: web.Request) -> web.Response:
    try:
        limit = parse_mail_limit(request, 40)
    except ValueError as exc:
        return web.json_response({"ok": False, "error": str(exc)}, status=400)
    scope = await mail_scope(request)
    if scope is None:
        return mail_project_not_configured(include_messages=True)
    agent = request.query.get("agent") or None
    now = int(time.time())
    try:
        messages = await asyncio.to_thread(query_mail_recent, limit, agent, scope)
    except MailScopeUnavailable as exc:
        return mail_scope_unavailable(include_messages=True, reason=str(exc))
    except sqlite3.Error as exc:
        return mail_sqlite_error(exc)
    return web.json_response({"ok": True, "now": now, "messages": messages})


async def serve_mail_message(request: web.Request) -> web.Response:
    raw_message_id = request.query.get("id")
    try:
        message_id = int(raw_message_id or "")
    except ValueError:
        return web.json_response(
            {"ok": False, "error": "id must be an integer"},
            status=400,
        )
    scope = await mail_scope(request)
    if scope is None:
        return mail_project_not_configured(include_messages=False)
    try:
        message = await asyncio.to_thread(query_mail_message, message_id, scope)
    except MailScopeUnavailable as exc:
        return mail_scope_unavailable(include_messages=False, reason=str(exc))
    except sqlite3.Error as exc:
        return mail_sqlite_error(exc)
    if message is None:
        return web.json_response(
            {"ok": False, "error": "not found"},
            status=404,
        )
    return web.json_response({"ok": True, "message": message})


async def serve_mail_thread(request: web.Request) -> web.Response:
    thread_id = request.query.get("thread_id")
    if not thread_id:
        return web.json_response(
            {"ok": False, "error": "thread_id is required"},
            status=400,
        )
    try:
        limit = parse_mail_limit(request, 50)
    except ValueError as exc:
        return web.json_response({"ok": False, "error": str(exc)}, status=400)
    scope = await mail_scope(request)
    if scope is None:
        return mail_project_not_configured(include_messages=True)
    now = int(time.time())
    try:
        messages = await asyncio.to_thread(query_mail_thread, thread_id, limit, scope)
    except MailScopeUnavailable as exc:
        return mail_scope_unavailable(include_messages=True, reason=str(exc))
    except sqlite3.Error as exc:
        return mail_sqlite_error(exc)
    return web.json_response({"ok": True, "now": now, "messages": messages})


def portrait_stem(name: str, base: Path) -> str | None:
    if (base / f"{name}.png").is_file():
        return name

    lowered = name.lower()
    # Registered names and portrait files rarely agree on case (`ProOpus` vs
    # `proopus.png`); an exact-case miss used to fall through to initials.
    try:
        for entry in sorted(base.iterdir()):
            if entry.suffix == ".png" and entry.stem.lower() == lowered and entry.is_file():
                return entry.stem
    except OSError:
        pass
    for scientist in SCIENTIST_PORTRAITS:
        if lowered.endswith(scientist.lower()):
            stem = PORTRAIT_ALIASES.get(scientist, scientist)
            if (base / f"{stem}.png").is_file():
                return stem
            return None
    return None


def portrait_initials(name: str) -> str:
    """Use the first two word initials, or the first two characters of one word."""
    name = name.strip()
    words = re.sub(r"([A-Z])([A-Z][a-z])", r"\1 \2", name)
    words = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", words)
    parts = re.findall(r"[A-Za-z0-9]+", words)
    if len(parts) >= 2:
        return (parts[0][0] + parts[1][0]).upper()
    return (name[:2] or "??").upper()


def portrait_fallback(name: str, hi: bool) -> bytes:
    size = 256 if hi else 64
    initials = escape_html(portrait_initials(name))
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" '
        f'height="{size}" viewBox="0 0 64 64">'
        f'<rect width="64" height="64" fill="#0e1012"/>'
        f'<text x="32" y="32" fill="#c4c0b2" font-family="Menlo,monospace" '
        f'font-size="26" text-anchor="middle" dominant-baseline="central">'
        f"{initials}</text></svg>"
    ).encode()


async def serve_portrait(request: web.Request) -> web.StreamResponse:
    name = request.query.get("name", "")
    pixel = request.query.get("style") == "pixel"
    hi = request.query.get("hi", "0") in {"1", "true"}
    if not name or "/" in name or "\\" in name or name.startswith("."):
        raise web.HTTPNotFound(text="no portrait")

    bases = ([PORTRAIT_DIR_PX, PORTRAIT_DIR, PORTRAIT_DIR_HI] if pixel
             else [PORTRAIT_DIR_HI if hi else PORTRAIT_DIR])
    for base in bases:
        stem = portrait_stem(name, base)
        if stem is not None:
            return web.FileResponse(
                base / f"{stem}.png",
                headers={"Cache-Control": "public, max-age=3600"},
            )
    # Not a bundled face: the telemetry dashboard owns the operator's private
    # overlay and custom map (AGENTSTACK_PORTRAITS_DIR / _CUSTOM_PORTRAITS),
    # so a persistent bot registered there gets the same face here instead of
    # initials on one screen and a portrait on the other.
    # Mini and planetarium prefer pixel art, but a custom face need not have
    # a pixel variant. Resolve it through the same source as the roster.
    relayed = await relay_dashboard_portrait(request, name, hi and not pixel)
    if relayed is not None:
        return relayed
    return web.Response(
        body=portrait_fallback(name, hi and not pixel),
        content_type="image/svg+xml",
        headers={"Cache-Control": "no-store"},
    )


async def relay_dashboard_portrait(
    request: web.Request, name: str, hi: bool
) -> web.Response | None:
    """Return the dashboard's PNG for `name`, or None when it has none.

    The dashboard answers unknown names with its own initials SVG; only a PNG
    counts as a portrait here, so the cockpit's fallback stays local.
    """
    url = f"{DASHBOARD_URL}/portrait?name={quote(name)}"
    if hi:
        url += "&hi=1"
    http_session = request.app[HTTP_SESSION_KEY]
    try:
        async with http_session.get(url, timeout=ClientTimeout(total=3)) as response:
            if response.status != 200:
                return None
            content_type = response.headers.get("Content-Type", "")
            if not content_type.startswith("image/png"):
                return None
            body = await response.read()
    except (ClientError, asyncio.TimeoutError):
        return None
    return web.Response(
        body=body,
        content_type="image/png",
        headers={"Cache-Control": "public, max-age=3600"},
    )


def _warn_tmux_gone(tmux_bin: str, exc: OSError) -> None:
    """Never let a missing tmux masquerade as an empty session roster."""
    if isinstance(exc, FileNotFoundError):
        print(
            f"ORRERY: tmux disappeared at {tmux_bin} ({exc}). "
            "Reporting an empty roster, but this is NOT 'no sessions'.",
            file=sys.stderr,
            flush=True,
        )


async def serve_sessions(request: web.Request) -> web.Response:
    tmux_bin = request.app[TMUX_BIN_KEY]
    try:
        sessions = await asyncio.to_thread(list_tmux_sessions, tmux_bin)
    except TargetRefused as exc:
        return web.json_response({'ok':False,'error':str(exc)},status=503)
    except FileNotFoundError as exc:
        _warn_tmux_gone(tmux_bin, exc)
        # 503 rather than [] so the UI can tell "broken" from "idle".
        return web.json_response(
            {"error": "tmux_unavailable", "tmux_bin": str(tmux_bin), "detail": str(exc)},
            status=503,
        )
    except OSError:
        sessions = []
    return web.json_response(sessions)


SESSIONS_REFRESH_SECONDS = 5


def _session_list_message(tmux_bin, sessions: list[dict[str, Any]]) -> dict[str, Any]:
    message = {"type": "sessions", "sessions": sessions}
    if isinstance(tmux_bin, LegacyTargetBoundary) and tmux_bin.tmux_restarted:
        message["tmuxRestarted"] = True
    return message


async def _session_list_refresher(
    peer: WebSocketPeer,
    tmux_bin: str,
    initial: dict[str, Any],
) -> None:
    """Keep the client's session list fresh.

    The list is pushed once at connect; without this task a session created
    afterwards (e.g. a freshly spawned child agent) never becomes jumpable
    in an already-open cockpit.
    """
    last = initial
    while True:
        await asyncio.sleep(SESSIONS_REFRESH_SECONDS)
        try:
            sessions = await shared_session_list(tmux_bin)
        except (OSError,TargetRefused) as exc:
            _warn_tmux_gone(tmux_bin, exc)
            sessions = last["sessions"]
        message = _session_list_message(tmux_bin, sessions)
        if message != last:
            last = message
            await peer.send_json(message)


STICKER_BRIDGE_ROUTE = "/telemetry/sticker/display"
STICKER_MAIN_TOKEN_ROUTE = "/telemetry/sticker/main-token"
STICKER_BRIDGE_DESCRIPTOR = "sticker-bridge.json"
STICKER_BODY_LIMIT = 8192
STICKER_SHOWN_TIMEOUT = 3.0
STICKER_TOKEN_TTL = 60.0
STICKER_TOKEN_LIMIT = 8
# Only the pending delivery slot is bounded; displayed stickers never expire.
STICKER_INFLIGHT_TTL = 600.0
STICKER_NONCE_TTL = 600.0
STICKER_RECORD_LIMIT = 256
STICKER_NONCE_LIMIT = 512
# Desktop close steps the cockpit reports back; only these reach the log.
# Each stage accepts only these results, so no page text reaches the log.
# "accepted": the app took the request; the Mac removes the card afterwards.
STICKER_TRACE_RESULTS = {
    "hint-received": (), "close-enter": (), "recheck-closed": (),
    "close-invoke": ("accepted", "error", "unmatched", "deferred", "removed", "retry"),
    "scan-invoke": ("accepted",),
    "reconcile-error": ("error",),
    "emit-begin": (),
    "emit-done": ("ok", "error"),
    # Why the answer to another computer's sticker was not sent, and what differed.
    "peer-reply": ("invalid", "busy", "changed", "unavailable", "approval", "unknown", "refused"),
    "peer-changed": ("identity", "process"),
}
STICKER_WS_TYPES = frozenset({
    "sticker-sync", "sticker-trace",
    "sticker-register", "sticker-probe-result", "sticker-shown", "sticker-show-failed", "sticker-closed",
})
STICKER_WIN_DIR = REPO_ROOT / "app" / "sticker-win"


def _sticker_private_dir(*, create: bool) -> Path | None:
    """Return the owner-only runtime directory or None when it is not safe."""
    home = Path(os.path.expanduser(os.environ.get("AGENTSTACK_HOME") or "~/.agentstack"))
    runtime = home / "runtime"
    try:
        if home.is_symlink():
            return None
        home_stat = os.lstat(home)
        if (not stat.S_ISDIR(home_stat.st_mode) or home_stat.st_uid != os.getuid()
                or home_stat.st_mode & 0o022):
            return None
        if runtime.is_symlink():
            return None
        try:
            runtime_stat = os.lstat(runtime)
        except FileNotFoundError:
            if not create:
                return None
            runtime.mkdir(mode=0o700, parents=False)
            runtime_stat = os.lstat(runtime)
        if (not stat.S_ISDIR(runtime_stat.st_mode) or runtime_stat.st_uid != os.getuid()
                or runtime_stat.st_mode & 0o022):
            return None
        return runtime
    except OSError:
        return None


def _sticker_browser_request(request: web.Request) -> bool:
    if request.headers.get("Origin") is not None:
        return True
    return any(name.lower().startswith("sec-fetch-") for name in request.headers)


def _sticker_loopback_peer(request: web.Request) -> bool:
    return request.remote in ("127.0.0.1", "::1", "::ffff:127.0.0.1")


def _sticker_plain(value: Any, limit: int) -> bool:
    return (isinstance(value, str) and 1 <= len(value) <= limit
            and not any(ord(ch) < 32 or ord(ch) == 127 for ch in value))


@dataclass
class _StickerActive:
    peer: WebSocketPeer
    request: str
    nonce: str
    digest: str
    future: asyncio.Future
    expires_at: float
    timer: asyncio.TimerHandle | None = None
    sync: dict | None = None


SYNC_KIND = "sticker-sync-v1"


def _unique_fields(pairs):
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("duplicate field")
    return fields


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _sticker_trace(stage: str, key: Any = None, **fields) -> None:
    """One diagnostic line per desktop close step. Never card text or a secret."""
    tag = hashlib.sha256(_canonical(key).encode()).hexdigest()[:8] if _sync_key(key) else None
    record = dict(at=datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
                  stage=stage, key=tag, **fields)
    print("[orrery sticker] " + json.dumps(record, ensure_ascii=True), file=sys.stderr, flush=True)


def _peer_tag(peer) -> str:
    """Short socket id, to see whether the page that answered is the one told."""
    return format(id(peer) & 0xFFFFFF, "06x")


def _positive_id(value):
    return type(value) is int and 0 < value < 2**63


def _sync_key(key):
    return (isinstance(key, dict) and set(key) == {"origin_instance", "sender_id", "request_id"}
            and _positive_id(key["sender_id"])
            and isinstance(key["origin_instance"], str)
            and re.fullmatch(r"[A-Za-z0-9_-]{1,64}", key["origin_instance"])
            and isinstance(key["request_id"], str)
            and re.fullmatch(r"[A-Za-z0-9_-]{1,48}", key["request_id"]) is not None)


def _sync_metadata(value):
    return (isinstance(value, dict) and set(value) == {"key", "revision"}
            and _sync_key(value["key"]) and _positive_id(value["revision"]))


def _mail_sync_url():
    # Only the configured numeric loopback endpoint may receive signed requests.
    # The desktop app starts this backend without a shell, so a Mail port other
    # than the default is only recorded in the installed env.sh.
    env_sh = Path(os.path.expanduser(os.environ.get("AGENTSTACK_HOME") or "~/.agentstack")) / "env.sh"
    endpoint = urllib.parse.urlsplit(os.environ.get("AGENTSTACK_MCP_URL")
                                     or os.environ.get("MCP_URL")
                                     or installed_literal(env_sh, "AGENTSTACK_MCP_URL")
                                     or "http://127.0.0.1:18765/mcp")
    if (endpoint.scheme != "http" or endpoint.hostname not in ("127.0.0.1", "::1")
            or not endpoint.port or endpoint.username is not None or endpoint.query or endpoint.fragment):
        raise ValueError("invalid local Mail endpoint")
    return endpoint._replace(path="/telemetry/sticker/sync").geturl()


async def _mail_supports_sync():
    # Part 2A rejects a non-object before reading the descriptor or ledger.
    # An absent route, unexpected error or timeout keeps the legacy descriptor.
    try:
        async with ClientSession(timeout=ClientTimeout(total=.75), auto_decompress=False) as client:
            async with client.post(_mail_sync_url(), json=[], allow_redirects=False) as response:
                return (response.status == 400 and response.content_type == "application/json"
                        and response.content_length is not None and response.content_length <= 64
                        and await response.json() == {"code": 400})
    except (ClientError, OSError, ValueError, asyncio.TimeoutError):
        return False


async def _mail_sync(secret, generation, message):
    url = _mail_sync_url()
    body = dict(message, version=1, generation=generation, kind=SYNC_KIND,
                nonce=secrets.token_hex(16), expires=int(time.time()) + 5)

    def sign(fields):
        return hmac.digest(bytes.fromhex(secret), _canonical(fields).encode(), "sha256").hex()

    body["mac"] = sign(body)
    async with ClientSession(timeout=ClientTimeout(total=4), auto_decompress=False) as client:
        async with client.post(url, data=_canonical(body).encode(), allow_redirects=False,
                               headers={"Content-Type": "application/json", "Accept-Encoding": "identity"}) as res:
            raw = await res.content.readexactly(res.content_length) if (
                res.content_length is not None and 0 < res.content_length <= 2048) else b""
            reply = json.loads(raw.decode(), object_pairs_hook=_unique_fields)
            if not isinstance(reply, dict):
                raise ValueError
            mac = reply.pop("mac", None)
            if (not isinstance(mac, str) or not re.fullmatch("[0-9a-f]{64}", mac)
                    or not hmac.compare_digest(mac, sign(reply))
                    or set(reply) - {"code", "state", "kind", "generation", "nonce"}
                    or type(reply.get("code")) is not int or reply["code"] != res.status
                    or any(reply.get(k) != body[k] for k in ("kind", "generation", "nonce"))):
                raise ValueError
            return reply


class StickerBridge:
    """Signed displays and ledger receipts for the verified desktop main."""

    def __init__(self, port: int):
        self.port = int(port)
        self.boot = BACKEND_BOOT_ID
        self.generation: str | None = None
        self.secret: str | None = None
        self._mains: set[WebSocketPeer] = set()
        self._probe_clients: set[WebSocketPeer] = set()
        self._probe: tuple[str, asyncio.Future] | None = None
        self._tokens: collections.OrderedDict[str, float] = collections.OrderedDict()
        self._nonces: collections.OrderedDict[str, float] = collections.OrderedDict()
        self._active: _StickerActive | None = None
        self._records: collections.OrderedDict[str, dict[str, Any]] = collections.OrderedDict()
        self._resolved = collections.OrderedDict()
        self._sync_tasks = set()
        self._sync_enabled = False
        self._closed = False

    def remove_stale_descriptor(self) -> None:
        """Only a listener that bound this port can retire its previous descriptor."""
        if self._mains:
            return
        runtime = _sticker_private_dir(create=False)
        if runtime is None:
            return
        path = runtime / STICKER_BRIDGE_DESCRIPTOR
        try:
            info = os.lstat(path)
            if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid():
                return
            current = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(current, dict) and current.get("url") == self._descriptor_url():
                path.unlink()
        except (OSError, ValueError, RecursionError):
            return

    def _descriptor_url(self) -> str:
        return f"http://127.0.0.1:{self.port}{STICKER_BRIDGE_ROUTE}"

    @property
    def main_count(self) -> int:
        return len(self._mains)

    def mint_token(self) -> dict[str, Any]:
        now = time.monotonic()
        self._prune_tokens(now)
        while len(self._tokens) >= STICKER_TOKEN_LIMIT:
            self._tokens.popitem(last=False)
        token = secrets.token_hex(32)
        self._tokens[token] = now + STICKER_TOKEN_TTL
        return {"version": 1, "boot": self.boot, "token": token}

    def _prune_tokens(self, now: float) -> None:
        for token, expiry in list(self._tokens.items()):
            if expiry <= now:
                self._tokens.pop(token, None)

    def accept_nonce(self, nonce: str) -> bool:
        now = time.monotonic()
        while self._nonces:
            first, expiry = next(iter(self._nonces.items()))
            if expiry > now and len(self._nonces) < STICKER_NONCE_LIMIT:
                break
            self._nonces.pop(first, None)
        if nonce in self._nonces:
            return False
        self._nonces[nonce] = now + STICKER_NONCE_TTL
        return True

    def _remove_descriptor(self) -> None:
        runtime = _sticker_private_dir(create=False)
        if runtime is None:
            return
        path = runtime / STICKER_BRIDGE_DESCRIPTOR
        try:
            info = os.lstat(path)
            if (stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode)
                    or info.st_uid != os.getuid()):
                return
            current = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if not isinstance(current, dict) or current.get("generation") != self.generation:
            return
        with contextlib.suppress(OSError):
            path.unlink()

    def _write_descriptor(self) -> bool:
        runtime = _sticker_private_dir(create=True)
        if runtime is None or self.generation is None or self.secret is None:
            return False
        path = runtime / STICKER_BRIDGE_DESCRIPTOR
        if path.is_symlink():
            return False
        payload = {
            "version": 1,
            "generation": self.generation,
            "secret": self.secret,
            "url": self._descriptor_url(),
        }
        if self._sync_enabled:
            payload["sync"] = 1
        temp_path = None
        try:
            fd, temp_name = tempfile.mkstemp(prefix=".sticker-bridge-", dir=str(runtime))
            temp_path = Path(temp_name)
            os.fchmod(fd, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                json.dump(payload, stream, ensure_ascii=False, separators=(",", ":"))
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temp_path, path)
            temp_path = None
            return True
        except OSError:
            return False
        finally:
            if temp_path is not None:
                with contextlib.suppress(OSError):
                    temp_path.unlink()

    def _stop_probe(self) -> None:
        if self._probe and not self._probe[1].done():
            self._probe[1].set_result({"status": "app_offline"})
        self._probe = None

    async def probe(self) -> dict:
        if self._closed or len(self._mains) != 1:
            return {"status": "app_offline"}
        peer = next(iter(self._mains))
        if peer not in self._probe_clients:
            return {"idle_seconds": None}
        if self._probe:
            return await asyncio.shield(self._probe[1])
        nonce = secrets.token_hex(32)
        future = asyncio.get_running_loop().create_future()
        self._probe = (nonce, future)

        async def exchange():
            await peer.send_json({"type": "sticker-probe", "nonce": nonce})
            return await asyncio.shield(future)

        try:
            return await asyncio.wait_for(exchange(), timeout=0.5)
        except Exception:
            return {"status": "app_offline"}
        finally:
            if self._probe and self._probe[1] is future:
                self._stop_probe()

    def _refresh_descriptor(self) -> None:
        self._stop_probe()
        self._remove_descriptor()
        self.generation = None
        self.secret = None
        if len(self._mains) == 1:
            self.generation = secrets.token_hex(16)
            self.secret = secrets.token_hex(32)
            published = self._write_descriptor()
            _sticker_trace("descriptor", published=published, sync=self._sync_enabled)
            if not published:
                self.generation = None
                self.secret = None

    def _set_record_status(self, request: str, digest: str, status: str) -> None:
        record = self._records.get(request)
        if record is not None and record.get("digest") == digest:
            record["status"] = status

    def _clear_active(self, pending_status: str | None) -> None:
        active = self._active
        if active is None:
            return
        self._active = None
        if active.timer is not None:
            active.timer.cancel()
            active.timer = None
        if not active.future.done():
            status = pending_status or "unconfirmed"
            active.future.set_result(status)
            self._set_record_status(active.request, active.digest, status)

    def _expire_active(self, active: _StickerActive) -> None:
        if self._active is active:
            self._clear_active("unconfirmed")

    async def _refuse(self, peer: WebSocketPeer, reason: str) -> None:
        with contextlib.suppress(Exception):
            await asyncio.wait_for(
                peer.send_json({"type": "sticker-register-rejected", "reason": reason}), 1)

    async def register(self, peer: WebSocketPeer, payload: dict) -> None:
        if self._closed:
            return
        token = payload.get("token")
        boot = payload.get("boot")
        if isinstance(token, str) and isinstance(boot, str) and boot == self.boot:
            expiry = self._tokens.pop(token, None)
            if expiry is not None and time.monotonic() <= expiry and peer not in self._mains:
                enabled = await _mail_supports_sync()
                if self._closed:
                    return
                self._sync_enabled = enabled
                self._mains.add(peer)
                _sticker_trace("main-registered", peer=_peer_tag(peer), mains=len(self._mains))
                if payload.get("probe") is True:
                    self._probe_clients.add(peer)
                self._refresh_descriptor()
                with contextlib.suppress(Exception):
                    await asyncio.wait_for(
                        peer.send_json({"type": "sticker-registered", "boot": self.boot}), 1)
                return
        await self._refuse(peer, "invalid")

    def disconnect(self, peer: WebSocketPeer) -> None:
        if peer not in self._mains:
            return
        self._mains.discard(peer)
        _sticker_trace("main-gone", peer=_peer_tag(peer), mains=len(self._mains))
        self._probe_clients.discard(peer)
        active = self._active
        if active is not None and active.peer is peer:
            self._clear_active("unconfirmed")
        self._refresh_descriptor()

    def trace(self, peer, payload):
        stage, raw, result = payload.get("stage"), payload.get("key"), payload.get("result")
        if not isinstance(stage, str) or stage not in STICKER_TRACE_RESULTS:
            return
        try:
            key = json.loads(raw) if isinstance(raw, str) and len(raw) <= 512 else None
        except (ValueError, RecursionError):
            key = None
        fields = dict(peer=_peer_tag(peer))
        if isinstance(result, str) and result in STICKER_TRACE_RESULTS[stage]:
            fields["result"] = result
        ms = payload.get("ms")
        if type(ms) is int and 0 <= ms <= 600000:
            fields["ms"] = ms
        _sticker_trace("cockpit-" + stage, key, **fields)

    def mark_closed(self, key):
        self._resolved[_canonical(key)] = True
        while len(self._resolved) > STICKER_RECORD_LIMIT:
            self._resolved.popitem(last=False)

    async def sync(self, action, metadata, operation_id=None):
        if not self._sync_enabled:
            return "unknown"
        key = metadata["key"]
        message = dict(action=action, key=key)
        if action != "check":
            message.update(revision=metadata["revision"], operation_id=operation_id or str(uuid.uuid4()))
        generation = self.generation
        for _ in range(1 if action == "check" else 2):
            if not self.secret or generation != self.generation or len(self._mains) != 1:
                break
            if _canonical(key) in self._resolved:
                return "closed"
            try:
                reply = await _mail_sync(self.secret, generation, message)
            except (ClientError, OSError, EOFError, ValueError, RecursionError, asyncio.TimeoutError):
                continue
            if generation != self.generation:
                break
            if _canonical(key) in self._resolved:
                return "closed"
            if reply["code"] == 503:
                continue
            if reply["code"] in (200, 409) and reply.get("state") in ("dismissed", "replied"):
                self.mark_closed(key)
                return "closed"
            if reply["code"] == 409 and action != "check":
                # A revision or registration conflict is not proof of closure.
                return await self.sync("check", metadata)
            if action == "check" and reply["code"] == 200 and reply.get("state") == "pending":
                return "pending"
            break
        return "unknown"

    async def sync_request(self, peer, payload):
        started = time.monotonic()
        try:
            raw = payload.get("sync")
            action = payload.get("action")
            operation_id = payload.get("operation_id")
            if action != "check" and (not isinstance(operation_id, str) or not re.fullmatch(
                    r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}", operation_id)):
                _sticker_trace("sync-dropped", None, peer=_peer_tag(peer), reason="invalid-operation-id")
                return
            if not isinstance(raw, str) or len(raw) > 512 or action not in ("check", "reply", "dismiss"):
                _sticker_trace("sync-dropped", None, peer=_peer_tag(peer), reason="invalid-shape")
                return
            metadata = json.loads(raw, object_pairs_hook=_unique_fields)
            if not _sync_metadata(metadata):
                _sticker_trace("sync-dropped", None, peer=_peer_tag(peer), reason="invalid-metadata")
                return
            if self._mains != {peer}:
                _sticker_trace("sync-refused", metadata["key"], peer=_peer_tag(peer), mains=len(self._mains))
                return
            # The Mac helper confirms a bridge delivery through its native
            # socket. Reuse only the still-active, already checked display.
            active = self._active
            fast = bool(action == "check" and active and active.peer is peer and active.sync == metadata
                        and _canonical(metadata["key"]) not in self._resolved)
            if fast:
                status = "pending"
            else:
                status = await self.sync(action, metadata, operation_id)
            elapsed_ms = round((time.monotonic() - started) * 1000)
            if fast:
                _sticker_trace("sync-request", metadata["key"], peer=_peer_tag(peer),
                               action=action, status=status, result="fast", ms=elapsed_ms)
            elif status != "pending":  # Periodic rechecks of open cards stay quiet.
                _sticker_trace("sync-request", metadata["key"], peer=_peer_tag(peer),
                               action=action, status=status, ms=elapsed_ms)
            if peer in self._mains:
                await peer.send_json(dict(type="sticker-sync-result", ticket=payload.get("ticket"), status=status))
            else:
                _sticker_trace("sync-dropped", metadata["key"], peer=_peer_tag(peer),
                               reason="main-gone", ms=elapsed_ms)
        except (ValueError, RecursionError, ConnectionError) as error:
            _sticker_trace("sync-dropped", None, peer=_peer_tag(peer),
                           reason=type(error).__name__, ms=round((time.monotonic() - started) * 1000))
            return

    async def handle_ws(self, peer: WebSocketPeer, payload: dict) -> None:
        kind = payload.get("type")
        if kind == "sticker-register":
            await self.register(peer, payload)
            return
        if peer not in self._mains:
            return
        if kind == "sticker-trace":
            self.trace(peer, payload)
            return
        if kind == "sticker-sync":
            # Do not block delivery acknowledgments on a Mail round trip.
            if len(self._sync_tasks) < 32:
                task = asyncio.create_task(self.sync_request(peer, payload))
                self._sync_tasks.add(task)
                task.add_done_callback(self._sync_tasks.discard)
            else:
                _sticker_trace("sync-dropped", None, peer=_peer_tag(peer),
                               reason="task-limit", tasks=len(self._sync_tasks))
            return
        if kind == "sticker-probe-result":
            if not self._probe or payload.get("nonce") != self._probe[0]:
                return
            future = self._probe[1]
            if future.done():
                return
            idle = payload.get("idle_seconds")
            if payload.get("status") == "app_offline":
                future.set_result({"status": "app_offline"})
            elif "idle_seconds" in payload and (
                    idle is None or (type(idle) in (int, float) and 0 <= idle <= 4294967.295)):
                future.set_result({"idle_seconds": idle})
            return
        active = self._active
        request = payload.get("request")
        nonce = payload.get("nonce")
        if active is None or active.peer is not peer:
            return
        if request != active.request or nonce != active.nonce:
            return
        if kind == "sticker-shown":
            if not active.future.done():
                active.future.set_result("shown")
                self._set_record_status(active.request, active.digest, "shown")
            # The active slot only covers one in-flight delivery. A shown card
            # stays open in the native window while later stickers can arrive;
            # closing or expiry is handled by the window, not as a lock here.
            if self._active is active:
                self._active = None
                if active.timer is not None:
                    active.timer.cancel()
                    active.timer = None
        elif kind == "sticker-show-failed":
            # Keep an uncertain helper outcome idempotent, like a bridge timeout.
            self._clear_active("unconfirmed" if payload.get("error") == "unconfirmed" else "display_failed")
        elif kind == "sticker-closed":
            self._clear_active("display_failed" if not active.future.done() else None)

    async def deliver(self, body: dict, digest: str) -> str:
        if self._closed:
            return "app_offline"
        if not self._mains:
            return "app_offline"
        if len(self._mains) > 1:
            return "display_failed"
        request = body["request"]
        metadata = body.get("sync")
        if metadata:
            if await self.sync("check", metadata) != "pending":
                return "display_failed"
            request = "sync:" + hashlib.sha256(_canonical(metadata["key"]).encode()).hexdigest()
        record = self._records.get(request)
        if record is not None:
            if record.get("digest") != digest:
                return "id_conflict"
            status = record.get("status")
            if status in ("shown", "unconfirmed"):
                return status
            if status == "display_failed":
                record["status"] = None
        active = self._active
        if active is not None:
            if active.expires_at <= time.monotonic():
                self._clear_active("unconfirmed")
                active = None
            elif active.request == request and active.digest == digest:
                try:
                    return await asyncio.wait_for(
                        asyncio.shield(active.future), timeout=STICKER_SHOWN_TIMEOUT)
                except asyncio.TimeoutError:
                    return "unconfirmed"
            else:
                return "display_failed"
        peer = next(iter(self._mains))
        loop = asyncio.get_running_loop()
        future = loop.create_future()
        now = time.monotonic()
        active = _StickerActive(
            peer=peer, request=request, nonce=secrets.token_hex(32), digest=digest,
            future=future, expires_at=now + STICKER_INFLIGHT_TTL,
            sync=metadata,
        )
        self._active = active
        self._records[request] = {"digest": digest, "status": None}
        while len(self._records) > STICKER_RECORD_LIMIT:
            self._records.popitem(last=False)
        active.timer = loop.call_later(STICKER_INFLIGHT_TTL, self._expire_active, active)
        event = {
            "type": "sticker-display",
            "request": request,
            "nonce": active.nonce,
            "sender": body["sender"],
            "question": body["question"],
            "detail": body["detail"],
        }
        for key in ("created", "file"):
            if key in body:
                event[key] = body[key]
        if metadata:
            # Keep both Int64 fields out of JavaScript's floating-point JSON decoder.
            event["sync"] = _canonical(metadata)
            event["syncKey"] = _canonical(metadata["key"])
            event["syncOrigin"] = metadata["key"]["origin_instance"]
            if body["sender"]["id"] > 2**53 - 1:
                event["sender"] = dict(body["sender"], id=str(body["sender"]["id"]))
        try:
            await asyncio.wait_for(peer.send_json(event), timeout=1.0)
        except Exception:
            self._clear_active("app_offline")
            return "app_offline"
        try:
            result = await asyncio.wait_for(asyncio.shield(future), timeout=STICKER_SHOWN_TIMEOUT)
        except asyncio.TimeoutError:
            if not future.done():
                future.set_result("unconfirmed")
                self._set_record_status(active.request, active.digest, "unconfirmed")
            if self._active is active:
                self._clear_active(None)
            return "unconfirmed"
        if result == "display_failed" or result == "app_offline":
            if self._active is active:
                self._clear_active(result)
            return result
        return result

    def close(self) -> None:
        self._closed = True
        self._remove_descriptor()
        self.generation = None
        self.secret = None
        self._clear_active("app_offline")
        self._tokens.clear()
        self._stop_probe()
        self._probe_clients.clear()
        for task in self._sync_tasks:
            task.cancel()
        self._mains.clear()


STICKER_BRIDGE_KEY = web.AppKey("sticker_bridge", StickerBridge)


async def sticker_main_token(request: web.Request) -> web.Response:
    bridge = request.app[STICKER_BRIDGE_KEY]
    if _sticker_browser_request(request) or not _sticker_loopback_peer(request):
        return web.json_response({"status": "invalid"}, status=403)
    raw = await request.read()
    if len(raw) > 1024:
        return web.json_response({"status": "invalid"}, status=413)
    if raw.strip():
        try:
            payload = json.loads(raw)
        except ValueError:
            return web.json_response({"status": "invalid"})
        if not isinstance(payload, dict):
            return web.json_response({"status": "invalid"})
    return web.json_response(bridge.mint_token())


def _sticker_file(path) -> bool:
    """The rule of `valid_file_path` in the app, which refuses the whole sticker over a path."""
    if (not _sticker_plain(path, 1024) or not path.startswith("/")
            or len(path.encode("utf-8", "surrogatepass")) > 1024
            or any(0x7f <= ord(ch) < 0xa0 or 0xd800 <= ord(ch) < 0xe000 for ch in path)):
        return False
    parts = path.split("/")[1:]
    return parts[0].lower() not in ("", "volumes", "network", "net") and not {".", ".."} & set(parts)


async def sticker_display(request: web.Request) -> web.Response:
    bridge = request.app[STICKER_BRIDGE_KEY]
    if _sticker_browser_request(request) or not _sticker_loopback_peer(request):
        return web.json_response({"status": "invalid"}, status=403)
    raw = await request.read()
    if len(raw) > STICKER_BODY_LIMIT:
        return web.json_response({"status": "invalid"})
    try:
        body = json.loads(raw, object_pairs_hook=_unique_fields)
    except (ValueError, RecursionError):
        return web.json_response({"status": "invalid"})
    if not isinstance(body, dict):
        return web.json_response({"status": "invalid"})
    probe = body.get("kind") == "sticker-probe-v1"
    fields = {"version", "generation", "nonce", "expires", "mac"}
    closing = body.get("kind") == SYNC_KIND
    if closing:
        fields.update({"kind", "action", "key"})
        if body.get("action") != "close" or not _sync_key(body.get("key")):
            return web.json_response({"status": "invalid"})
    elif probe:
        fields.add("kind")
    else:
        fields.update({"sender", "request", "question", "detail"})
        if "created" in body:
            if type(body["created"]) is not int or not 0 < body["created"] <= 253402300799:
                return web.json_response({"status": "invalid"})
            fields.add("created")
        if "file" in body:
            if not _sticker_file(body["file"]):
                return web.json_response({"status": "invalid"})
            fields.add("file")
        if "sync" in body:
            if not _sync_metadata(body["sync"]):
                return web.json_response({"status": "invalid"})
            fields.add("sync")
    if set(body) != fields:
        return web.json_response({"status": "invalid"})
    if type(body.get("version")) is not int or body["version"] != 1:
        return web.json_response({"status": "invalid"})
    if not isinstance(body.get("generation"), str) or not body["generation"]:
        return web.json_response({"status": "invalid"})
    nonce = body.get("nonce")
    if not isinstance(nonce, str) or not re.fullmatch(r"[0-9a-fA-F]{32}", nonce):
        return web.json_response({"status": "invalid"})
    expires = body.get("expires")
    if type(expires) is not int:
        return web.json_response({"status": "invalid"})
    mac = body.get("mac")
    if not isinstance(mac, str) or not re.fullmatch(r"[0-9a-f]{64}", mac):
        return web.json_response({"status": "invalid"})
    if bridge.generation is None or bridge.secret is None:
        return web.json_response({"status": "app_offline"})
    if len(bridge._mains) > 1:
        if closing:
            _sticker_trace("close-rejected", reason="several-mains", mains=len(bridge._mains))
        return web.json_response({"status": "display_failed"})
    if body["generation"] != bridge.generation:
        if closing:  # Unverified input: no key.
            _sticker_trace("close-rejected", reason="generation")
        return web.json_response({"status": "invalid"})
    unsigned = {key: value for key, value in body.items() if key != "mac"}
    try:
        canonical = json.dumps(
            unsigned, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
        ).encode("utf-8")
    except (TypeError, ValueError):
        return web.json_response({"status": "invalid"})
    expected_mac = hmac.new(
        bytes.fromhex(bridge.secret), canonical, hashlib.sha256,
    ).hexdigest()
    if not hmac.compare_digest(mac, expected_mac):
        if closing:
            _sticker_trace("close-rejected", reason="signature")
        return web.json_response({"status": "invalid"})
    now = int(time.time())
    if not now <= expires <= now + (5 if closing or "sync" in body else 10):
        return web.json_response({"status": "invalid"})
    if (closing or "sync" in body) and nonce != nonce.lower():
        return web.json_response({"status": "invalid"})
    if not bridge.accept_nonce(nonce):
        return web.json_response({"status": "invalid"})
    if probe:
        return web.json_response(await bridge.probe())
    if closing:
        _sticker_trace("close-request", body["key"], mains=len(bridge._mains))
        bridge.mark_closed(body["key"])
        if len(bridge._mains) != 1:
            _sticker_trace("close-send", body["key"], result="no-single-main", mains=len(bridge._mains))
            return web.json_response({"status": "app_offline"})
        main = next(iter(bridge._mains))
        try:
            await asyncio.wait_for(main.send_json(
                {"type": "sticker-sync-close", "key": _canonical(body["key"])}), timeout=1)
        except (asyncio.TimeoutError, ConnectionError) as error:
            _sticker_trace("close-send", body["key"], peer=_peer_tag(main), result=type(error).__name__)
            return web.json_response({"status": "app_offline"})
        _sticker_trace("close-send", body["key"], peer=_peer_tag(main), result="sent")
        return web.json_response({"status": "closed"})
    sender = body.get("sender")
    if (not isinstance(sender, dict)
            or set(sender) not in ({"name", "id", "instance"}, {"name", "id", "instance", "peer_label"})
            or not _sticker_plain(sender.get("name"), 128)
            or type(sender.get("id")) is not int or sender["id"] < 0
            or type(sender.get("instance")) is not str
            or len(sender["instance"]) > 128
            or any(ord(ch) < 32 or ord(ch) == 127 for ch in sender["instance"])):
        return web.json_response({"status": "invalid"})
    if "peer_label" in sender and (
            sender["instance"] or "file" in body
            or not re.fullmatch(r"[A-Za-z0-9_-]{1,32}", sender["name"])
            or not isinstance(sender["peer_label"], str)
            or not re.fullmatch(r"[A-Za-z0-9_.:-]{1,80}", sender["peer_label"])):
        return web.json_response({"status": "invalid"})
    request_id = body.get("request")
    if "sync" in body:
        key = body["sync"]["key"]
        expected = key["request_id"]
        if "peer_label" in sender:
            route = [sender["peer_label"], sender["id"], expected]
            expected = "peer-" + hashlib.sha256(_canonical(route).encode()).hexdigest()
        elif sender["instance"] != key["origin_instance"]:
            return web.json_response({"status": "invalid"})
        if key["sender_id"] != sender["id"] or expected != request_id:
            return web.json_response({"status": "invalid"})
    if not _sticker_plain(request_id, 128) or request_id.strip() != request_id:
        return web.json_response({"status": "invalid"})
    question = body.get("question")
    if not _sticker_plain(question, 120) or not question.strip():
        return web.json_response({"status": "invalid"})
    detail = body.get("detail")
    if detail is not None and (not isinstance(detail, str) or len(detail) > 240 or "\x00" in detail):
        return web.json_response({"status": "invalid"})
    digest = hashlib.sha256(json.dumps(
        {"sender": sender, "request": request_id, "question": question, "detail": detail, "sync": body.get("sync")},
        sort_keys=True, separators=(",", ":"), ensure_ascii=False,
    ).encode("utf-8")).hexdigest()
    return web.json_response({"status": await bridge.deliver(body, digest)})


async def serve_sticker_win(request: web.Request) -> web.FileResponse:
    tail = request.match_info.get("tail", "")
    if not tail or tail.endswith("/"):
        tail += "index.html"
    if "\\" in tail or "\x00" in tail:
        raise web.HTTPNotFound()
    base = STICKER_WIN_DIR.resolve()
    target = (base / tail).resolve()
    try:
        target.relative_to(base)
        info = os.lstat(target)
    except (OSError, ValueError):
        raise web.HTTPNotFound() from None
    if stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode):
        raise web.HTTPNotFound()
    return web.FileResponse(target)


def _names_linked_pdf(note):
    """A link of a note that is open: the note's own token and the target as it is written there."""
    return (isinstance(note, dict) and set(note) == {'document','target','wiki'} and type(note['wiki']) is bool
            and isinstance(note['target'], str) and 0 < len(note['target']) <= 2000
            and isinstance(note['document'], str) and bool(re.fullmatch(r'[A-Za-z0-9_-]{32}', note['document'])))


async def websocket_handler(request: web.Request) -> web.WebSocketResponse:
    response = web.WebSocketResponse(heartbeat=30)
    activity = request.app.get(BACKEND_ACTIVITY_KEY) or BackendActivity()
    if not await activity.prepare_websocket(request, response):
        return response
    peer = WebSocketPeer(response)
    attached: set[str] = set()
    manager = request.app[BRIDGE_MANAGER_KEY]
    tmux_bin = request.app[TMUX_BIN_KEY]
    action_peers = request.app.get(SESSION_ACTION_PEERS_KEY)
    if action_peers is not None:
        action_peers.add(peer)
    sticker = request.app.get(STICKER_BRIDGE_KEY)
    legacy = isinstance(manager, SessionBridgeManager) and isinstance(tmux_bin, LegacyTargetBoundary)
    refresher: asyncio.Task[None] | None = None

    try:
        if legacy and not manager._legacy_peer_current(peer):
            await manager._close_restarted_peer(peer)
            return response
        try:
            sessions = await shared_session_list(tmux_bin)
        except OSError as exc:
            _warn_tmux_gone(tmux_bin, exc)
            sessions = []
        if legacy and not manager._legacy_peer_current(peer):
            await manager._close_restarted_peer(peer)
            return response
        initial = _session_list_message(tmux_bin, sessions)
        await peer.send_json(initial)
        refresher = asyncio.create_task(_session_list_refresher(peer, tmux_bin, initial))

        async for message in response:
            if message.type == WSMsgType.TEXT:
                try:
                    payload = json.loads(message.data)
                except json.JSONDecodeError:
                    await send_error(peer, None, "invalid JSON")
                    continue
                if not isinstance(payload, dict):
                    await send_error(peer, None, "message must be a JSON object")
                    continue
                try:
                    kind = payload.get('type')
                    if kind in STICKER_WS_TYPES and sticker is not None:
                        await sticker.handle_ws(peer, payload)
                    elif kind in ('attach', 'detach', 'refresh', 'approval-inspect'):
                        if kind == 'approval-inspect':
                            await manager.handle_message(peer, attached, payload, approval_request=request)
                        else:
                            await manager.handle_message(peer, attached, payload)
                    elif activity.draining:
                        if kind == 'approval-answer':
                            log_agent_action(kind, payload.get('session'), 'refused', 'backend-updating')
                        if isinstance(payload.get('inputAck'), str):
                            await peer.send_json(dict(type='input-ack', id=payload['inputAck'],
                                paneId=payload.get('paneId'), status='refused'))
                        elif kind != 'resize':
                            await send_error(peer, None, "Backend is updating. Try again shortly.")
                    else:
                        operation = 'send' if kind in {'submit-prompt', 'steer-prompt'} else 'terminal action'
                        with activity.track(operation):
                            if kind == 'approval-answer':
                                await manager.handle_message(peer, attached, payload, approval_request=request)
                            else:
                                await manager.handle_message(peer, attached, payload)
                except Exception as exc:
                    session = payload.get("session")
                    overflow = isinstance(exc, SnapshotOutputOverflow)
                    reason = (
                        str(exc) if overflow or isinstance(exc, TargetRefused)
                        else f"request failed: {type(exc).__name__} ({exc})"
                        if isinstance(exc, RuntimeError) and str(exc) in {
                            "terminal screen capture failed",
                            "terminal view changed during capture",
                            "terminal snapshot already in progress",
                        }
                        else f"request failed: {type(exc).__name__}"
                    )
                    if payload.get('type') == 'attach':
                        log_agent_action('attach', session, 'refused', reason)
                    await send_error(peer, session if isinstance(session, str) else None, reason,
                                     **({"code": "TERMINAL_SNAPSHOT_OVERFLOW"} if overflow else {}))
            elif message.type in {
                WSMsgType.CLOSE,
                WSMsgType.CLOSED,
                WSMsgType.ERROR,
            }:
                break
    finally:
        if sticker is not None:
            sticker.disconnect(peer)
        if action_peers is not None:
            action_peers.discard(peer)
        try:
            if refresher is not None:
                refresher.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await refresher
        finally:
            await manager.disconnect(peer, attached, activity=activity)
    return response


async def app_resources(app: web.Application):
    originals = paste_broker(app[CONVERSATION_REFERENCES_KEY]).store
    if originals.root.exists():
        with contextlib.suppress(OSError,paste.Refusal,ValueError):
            await asyncio.to_thread(originals.run)
    async with ClientSession(timeout=ClientTimeout(total=6)) as session:
        app[HTTP_SESSION_KEY] = session
        manager = app[BRIDGE_MANAGER_KEY] = SessionBridgeManager(
            app[TMUX_BIN_KEY], ink_store=app.get(CONVERSATION_REFERENCES_KEY))
        catalog = app[SPAWN_CATALOG_KEY] = SpawnCatalogCache(session, app[TMUX_BIN_KEY])
        try:
            await manager.start()
            catalog.refresh()
            yield
        finally:
            try:
                await catalog.close()
            finally:
                await manager.close()


@web.middleware
async def revalidate_static(request: web.Request, handler):
    """Make the browser re-check assets instead of guessing they are fresh.

    Without a Cache-Control header, a browser is free to invent a freshness
    lifetime from Last-Modified and serve a stale copy with no request at
    all. Edit orrery_view.css, reload, and see the old rendering — which is
    exactly what happened: the fix for the state glyphs was live in the repo
    and correct in a fresh tab, while the desktop app kept animating the old
    stylesheet (2026-08-06). ETag still answers most of these with a 304, so
    this costs a conditional request, not the payload.

    Responses that already carry a Cache-Control (portraits proxied from the
    dashboard) keep theirs.
    """
    response = await handler(request)
    if "Cache-Control" not in response.headers:
        response.headers["Cache-Control"] = "no-cache"
    response.headers["X-Orrery-Boot"] = BACKEND_BOOT_ID
    if request.path == "/telemetry/agents" and BACKEND_COMMIT:
        response.headers["X-Orrery-Commit"] = BACKEND_COMMIT
    return response


LOOPBACK_NAMES = ("127.0.0.1", "localhost", "[::1]")
DESKTOP_NOTIFY_PATHS = frozenset(("/api/desktop-notify", "/api/desktop-notify/events"))


def _local_port(request: web.Request) -> int | None:
    sockname = request.transport.get_extra_info("sockname") if request.transport else None
    if isinstance(sockname, tuple) and len(sockname) >= 2 and isinstance(sockname[1], int):
        return sockname[1]
    return None


def request_from_own_page(
    request: web.Request, *, allow_navigation: bool = True, strict_same_origin: bool = False,
) -> bool:
    """Accept only requests addressed to this loopback port by its own pages.

    The backend listens on 127.0.0.1 without credentials, so a web page from
    anywhere could otherwise reach it through the user's browser: open /ws
    and type into a pane, or read /telemetry/fs/dirs through DNS rebinding.
    The Host must name this loopback port (a rebound attacker name fails),
    and a browser-supplied Origin must be this same loopback origin
    (cross-site WebSocket and fetch fail). Local processes that send no
    Origin keep working, as the loopback trust model already allows them.

    A top-level navigation from another site is how a link opens cockpit.html,
    so that case is allowed for pages. API reads can start authenticated
    providers even when the referring site cannot read the answer.
    """
    port = _local_port(request)
    hosts = request.headers.getall("Host", [])
    if port is None or len(hosts) != 1:
        return False
    allowed = {f"{name}:{port}" for name in LOOPBACK_NAMES}
    if hosts[0].lower() not in allowed:
        return False
    origins = request.headers.getall("Origin", [])
    if strict_same_origin:
        sites = request.headers.getall("Sec-Fetch-Site", [])
        return (not sites or [site.lower() for site in sites] == ["same-origin"]) and (
            not origins or [origin.lower() for origin in origins] == [f"http://{hosts[0].lower()}"]
        )
    # An <img>/<script> tag on another site sends no Origin but does send
    # Sec-Fetch-Site.
    site = request.headers.get("Sec-Fetch-Site", "").lower()
    if site == "cross-site":
        mode = request.headers.get("Sec-Fetch-Mode", "").lower()
        if not allow_navigation or mode != "navigate":
            return False
    if not origins:
        return True
    return len(origins) == 1 and origins[0].lower() in {f"http://{host}" for host in allowed}


# /network/ also proxies API paths. Only the exact dashboard entry is a page.
PAGE_PATHS = frozenset(("/cockpit.html", "/tour.html", "/network", "/network/",
                        "/sticker-win/", "/sticker-win/index.html"))


@web.middleware
async def own_page_only(request: web.Request, handler):
    allow_navigation = request.path in PAGE_PATHS
    if not request_from_own_page(request, allow_navigation=allow_navigation):
        if request.path in ('/telemetry/conversation/pasted-image','/telemetry/conversation/ink'):
            return paste_error('forbidden')
        return web.json_response({"ok": False, "error": "request_denied"}, status=403)
    return await handler(request)


@web.middleware
async def json_writes_only(request: web.Request, handler):
    if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
        if (len(request.headers.getall("Content-Type", [])) != 1
                or request.content_type != "application/json"):
            if request.path in ('/telemetry/conversation/pasted-image','/telemetry/conversation/ink'):
                return paste_error('invalid_request')
            return web.json_response({"ok": False, "error": "json_required"}, status=415)
    return await handler(request)


PUBLIC_FILES = {"/" + name: name for name in (
    "voice_ui.js", "voice_scientists.js", "voice_worklet.js",
    "cockpit.html", "tour.html", "orbit.svg", "orbit-light.svg",
    "planetarium_replay.js", "planetarium_replay.css", "orrery_view.css", "mail_graph_effects.css", "mail_view.css", "goo_menu.css", "spawn_picker.css", "theme_light.css", "fonts.css",
    "tooltip.css",
    "cockpit_tour.css", "telemetry_light.css", "button_language.css",
    "button_language.js", "icons.js",
    "spawn_picker.js", "effort_slider.js", "spawn_catalog_loader.js", "spawn_speed.js",
    "hidden_mirror.js", "prefs_sync.js", "phone_qr.js", "phone_settings.js", "settings_rail.js",
    "protected_folders.js", "context_rotation.js",
    "unpushed_work.js",
    "machine_resources.js", "machine_resources.css",
    "theme_core.js", "theme_controller.js", "local_model_makers.js", "roster_descriptor.js", "roster_history.js", "roster_edit.js", "demo_mask.js",
    "demo_mode.js", "peer_fixture.js", "peer_agents.js", "orrery_view.js", "lineage_view.js", "mail_graph_effects.js", "mail_view.js", "goo_menu.js", "cockpit_tour.js",
    "cockpit_full_tour.js", "telemetry_light.js", "prompt_spring.js", "exit_dust.js", "prompt_composer.js", "model_switch.js", "prompt_recipients.js", "prompt_attachments.js",
    "tooltip.js", "vault_notes.js",
    "conversation_source.js", "far_rows.js", "conversation_view.js", "conversation_view.css", "conversation_preview.js", "conversation_reply.js",
    "conversation_file_pin.js",
    "file_tabs.js",
    "conversation_mesh.js", "conversation_mesh_worker.js",
    "pasted_image.js", "pasted_share.js", "conversation_motion.js", "conversation_comment_tools.js", "conversation_pdf_region.js", "conversation_ink.js", "conversation_image_region.js", "conversation_video_region.js", "conversation_pdf_speech.js", "conversation_quote_box.js",
    "conversation_document_changes.js", "conversation_workbook.js", "conversation_pdfjs.mjs", "conversation_html.js",
    "conversation_steps.js", "conversation_steps.css", "model_load.js",
    "conversation_mail.js", "conversation_speaker.js", "conversation_terminal.js", "conversation_markdown.js", "conversation_document.js",
    "conversation_document_quote.js", "conversation_find.js", "conversation_find.css",
    "reader_approval.js", "reader_approval.css", "reader_activity.js",
    "vendor/xterm-5.5.0/xterm.js", "vendor/xterm-5.5.0/xterm.css",
    "vendor/addon-fit-0.10.0/addon-fit.js",
    "vendor/addon-web-links-0.11.0/addon-web-links.js",
)}
PUBLIC_FILES.update({"/cockpit-assets/" + name: "assets/" + name for name in (
    "anthropic.svg", "openai.svg", "dot.svg", "muse.svg", "chatgpt.svg", "google.svg", "dsh.svg", "hermes.png",
    "opencode-go-dark.svg", "opencode-go-light.svg", *LOCAL_MAKER_ASSETS,
)})
# The web fonts ship with the checkout (bridge/fonts/): a font host that hangs
# blocks every script on the page, so the files are served like any other asset.
PUBLIC_FILES.update({
    "/" + path.relative_to(HERE).as_posix(): path.relative_to(HERE).as_posix()
    for path in (HERE / "fonts").rglob("*.woff2")
})


DSH_ASSET = "/assets/deepseek.svg"


async def serve_dsh_asset(request: web.Request) -> web.Response:
    response = await _forward_dashboard_request(request, URL(DASHBOARD_URL + DSH_ASSET),
                                                None, {}, target=DSH_ASSET, allow_redirects=False)
    if response.status == 200 and response.content_type != "image/svg+xml":
        raise web.HTTPBadGateway()
    return response


async def protect_page_frames(request: web.Request, response: web.StreamResponse):
    # FileResponse resolves its MIME type during prepare. NETWORK and floating
    # panes use relative URLs, even when the dashboard runs on another port.
    if response.content_type == "text/html":
        response.headers["X-Frame-Options"] = "SAMEORIGIN"
        response.headers.add("Content-Security-Policy", "frame-ancestors 'self'")


def _pdfjs_files():
    """Expose only the installed telemetry viewer's runtime assets."""
    if sys.platform != "linux":
        return {}
    root = Path(os.environ.get("AGENTSTACK_HOME") or "~/.agentstack").expanduser()
    vendor = root / "dashboard/mobile/vendor/pdfjs"
    modules = [vendor / name for name in ("pdf.min.mjs", "pdf.worker.min.mjs")]
    if vendor.is_symlink() or not all(p.is_file() and not p.is_symlink() for p in modules):
        return {}
    assets = modules + list(vendor.glob("cmaps/*.bcmap"))
    assets.extend(p for p in vendor.glob("standard_fonts/*") if p.suffix in {".pfb", ".ttf"})
    assets.extend(vendor / "wasm" / name for name in ("jbig2_nowasm_fallback.js", "openjpeg_nowasm_fallback.js"))
    return {"/pdfjs/" + p.relative_to(vendor).as_posix(): p for p in assets
            if re.fullmatch(r"[A-Za-z0-9_.-]+", p.name) and not p.parent.is_symlink()
            and p.is_file() and not p.is_symlink()}


PDFJS_FILES = _pdfjs_files()


async def serve_pdfjs(request: web.Request) -> web.FileResponse:
    path = PDFJS_FILES.get(request.path)
    if path is None:
        raise web.HTTPNotFound()
    mime = "text/javascript" if path.suffix in {".mjs", ".js"} else "application/octet-stream"
    return web.FileResponse(path, headers={"Content-Type": mime, "X-Content-Type-Options": "nosniff"})


async def serve_public_file(request: web.Request) -> web.FileResponse:
    return web.FileResponse(HERE / PUBLIC_FILES[request.path])


def create_app(tmux_bin: str = "tmux", *, mobile_input_enabled: bool = False,
               conversation_image_roots=(), conversation_workspace_roots=(),
               port: int | None = None, prewarm_voice: bool = False) -> web.Application:
    app = web.Application(middlewares=[own_page_only, json_writes_only, revalidate_static, track_backend_writes])
    app.on_response_prepare.append(protect_page_frames)
    app[BACKEND_ACTIVITY_KEY] = BackendActivity()
    app[SESSION_ACTION_PEERS_KEY] = set()
    app[STICKER_BRIDGE_KEY] = StickerBridge(
        port if port is not None else int(os.environ.get("PORT", DEFAULT_PORT)))
    app.on_shutdown.append(close_sticker_bridge)
    app.on_shutdown.append(close_backend_websockets)
    if isinstance(tmux_bin, LegacyTargetBoundary):
        app[TMUX_BIN_KEY] = tmux_bin
    elif os.environ.get('AGENTSTACK_RUNTIME_MODE') == 'fresh':
        raise TargetRefused('FRESH_HOST_PREPARATION_REQUIRED')
    else:
        app[TMUX_BIN_KEY] = LegacyTargetBoundary(tmux_bin)
    app[USAGE_CACHE_KEY] = UsageCache()
    app[USAGE_LOCKS_KEY] = {}
    app[PREFS_LOCK_KEY] = asyncio.Lock()
    rotation = app[ROTATION_KEY] = ContextRotation()
    rotation.configure(read_prefs())
    app[PROXY_INFLIGHT_KEY] = {}
    app[CONVERSATION_DASHBOARD_KEY] = {}
    app[DASHBOARD_SCOPE_KEY] = {}
    app[CONVERSATION_STATS_KEY] = collections.Counter()
    app[CODEX_SKILLS_KEY] = {}
    app[CODEX_SKILLS_LIMIT] = asyncio.Semaphore(2)
    app[CONVERSATION_UNCHANGED_KEY] = UnchangedPolls()
    app[CONVERSATION_REFERENCES_KEY] = ReferenceStore(image_roots=conversation_image_roots,
                                                    workspace_roots=conversation_workspace_roots)
    app.cleanup_ctx.append(app_resources)
    from mobile_input import InputCoordinator, MAIL_INSTANCE_ID, PaneResolver, install_routes
    from mobile_session import MobileSessions
    import mobile_access
    import protected_folders
    from session_actions import ACTIONS_KEY, SessionActions, dashboard_request, desktop_action, desktop_exit, mail_instance_key, same
    async def mobile_bridge(name):
        # Only a bridge already managed by the PC. No agent/session creation,
        # active-pane/name fallback or second transport for mobile operations.
        manager = app.get(BRIDGE_MANAGER_KEY)
        state = manager.states.get(name) if manager is not None else None
        return state.bridge if state is not None and not state.bridge._closed else None
    async def mobile_instance_identity():
        http_session = app.get(HTTP_SESSION_KEY)
        if http_session is None or not DASHBOARD_URL:
            return None
        try:
            async with http_session.get(
                DASHBOARD_URL + "/api/version",
                timeout=ClientTimeout(total=2),
                allow_redirects=False,
            ) as response:
                if response.status != 200:
                    return None
                payload = await response.json(content_type=None)
        except (ClientError, asyncio.TimeoutError, OSError, ValueError, TypeError):
            return None
        if not isinstance(payload, dict) or payload.get("scope_mode") != SCOPE_INSTANCE:
            return None
        instance_id = payload.get("mail_instance_id")
        if not isinstance(instance_id, str) or MAIL_INSTANCE_ID.fullmatch(instance_id) is None:
            return None
        return instance_id
    async def verify_mobile_instance_target(name, ref):
        if (not isinstance(ref, dict) or set(ref) != {"mail_instance_id", "mail_agent_id"}
                or not isinstance(ref["mail_instance_id"], str)
                or MAIL_INSTANCE_ID.fullmatch(ref["mail_instance_id"]) is None
                or type(ref["mail_agent_id"]) is not int or ref["mail_agent_id"] < 1):
            return False
        http_session = app.get(HTTP_SESSION_KEY)
        if http_session is None or not DASHBOARD_URL:
            return False
        try:
            async with http_session.get(
                DASHBOARD_URL + "/api/agents?scope=live",
                timeout=ClientTimeout(total=3),
                allow_redirects=False,
            ) as response:
                if response.status != 200:
                    return False
                payload = await response.json(content_type=None)
        except (ClientError, asyncio.TimeoutError, OSError, ValueError, TypeError):
            return False
        if not isinstance(payload, dict):
            return False
        if payload.get("scope") != "live" or payload.get("scope_mode") != SCOPE_INSTANCE:
            return False
        instance_id = mail_instance_key(ref["mail_instance_id"])
        if mail_instance_key(payload.get("mail_instance_id")) != instance_id:
            return False
        rows = payload.get("agents")
        if not isinstance(rows, list):
            return False
        matches = [row for row in rows if isinstance(row, dict) and row.get("name") == name]
        if len(matches) != 1:
            return False
        row = matches[0]
        observation = row.get("observation")
        if (row.get("running") is not True
                or row.get("retired") is True
                or row.get("retired_but_alive") is not False
                or row.get("category") in {"gone", "retired", "finished"}
                or not isinstance(observation, dict)
                or observation.get("state") != "observed"
                or row.get("mail_linked") is not True
                or mail_instance_key(row.get("mail_instance_id")) != instance_id
                or type(row.get("mail_agent_id")) is not int
                or row.get("mail_agent_id") != ref["mail_agent_id"]):
            return False
        pair = (instance_id, ref["mail_agent_id"])
        if sum(1 for item in rows if isinstance(item, dict)
               and (mail_instance_key(item.get("mail_instance_id")), item.get("mail_agent_id")) == pair) != 1:
            return False
        return True
    async def mobile_image_workspace(choice):
        # Pane indices can move or survive the original agent's pane. Check
        # this exact pane's current directory against the bound workspace.
        bridge=choice['bridge']
        from types import SimpleNamespace
        from conversation_preview import workspace, attachment_root_path
        request=SimpleNamespace(app=app)
        try:
            # Both binding reads share eight seconds. With three 3s pane
            # reads this leaves room inside the peer relay's 20s deadline.
            loop=asyncio.get_running_loop()
            deadline=loop.time()+8
            async with asyncio.timeout_at(deadline):
                row=await conversation_bound_row(request,choice['name'])
            # The binding route names no Mail agent. The coordinator checks this one against the live
            # roster before and after this read, so refuse here only a row that names another.
            if choice['ref'] and not same(row, choice['ref'], row.keys() & choice['ref'].keys()):return None
            with open_reader(row) as reader:
                root=workspace(reader,allow_home=True)
                if root is None:return None
                # Do not adopt a transcript that changed bindings while opened.
                async with asyncio.timeout_at(deadline):
                    current=await conversation_bound_row(request,choice['name'],loop.time())
                if conversation_binding(current)!=conversation_binding(row):return None
                reader.assert_identity()
                location=await bridge.send_command(['display-message','-p','-t',choice['pane_id'],
                                                   '#{pane_current_path}'],timeout=3)
                if (location is None or not location.ok or location.overflow or len(location.lines)!=1
                        or attachment_root_path(location.lines[0])!=root):return None
                return root
        except asyncio.TimeoutError:
            # A slow binding check is transient. Let the route report 503 for
            # both probes and uploads instead of caching a negative answer.
            raise
        except (HistoryUnavailable,PreviewUnavailable,OSError,ValueError,RuntimeError,ClientError):return None
    from types import SimpleNamespace
    async def session_dashboard(path, payload=None, *, timeout):
        return await dashboard_request(app[HTTP_SESSION_KEY], DASHBOARD_URL, log_agent_action,
                                       path, payload, timeout=timeout)
    actions = SessionActions(session_dashboard,
                             announce_restart=lambda event: announce_session_restart(app, event),
                             on_session_change=rotation.session_changed,
                             audit=log_agent_action)
    app[ACTIONS_KEY] = actions
    session_controls = MobileSessions(actions, lambda: coordinator.enabled,
                                     saved_generation=mobile_access.saved_send_generation)
    async def mobile_viewport(bridge, pane_id, cols, rows, holder):
        return await app[BRIDGE_MANAGER_KEY].remote_viewport(bridge, pane_id, cols, rows, holder)
    coordinator = install_routes(app, InputCoordinator(PaneResolver(app[TMUX_BIN_KEY]), mobile_bridge,
        viewport=mobile_viewport,audit=log_agent_action,
        enabled=mobile_input_enabled,image_workspace=mobile_image_workspace,
        approval_for=lambda bridge: approval_coordinator(SimpleNamespace(app=app),bridge),
        session_controls=session_controls,
        instance_identity=mobile_instance_identity,
        verify_instance_target=verify_mobile_instance_target, ink_store=app[CONVERSATION_REFERENCES_KEY]))
    mobile_access.install(app, coordinator, config_path=CONFIG_PATH)
    protected_folders.install(app)
    app.router.add_get("/telemetry/agents", proxy_dashboard)
    app.router.add_get(PREVIEW_PATH, context_rotation_preview)
    app.router.add_post("/telemetry/session-action", desktop_action)
    app.router.add_get("/telemetry/conversation", serve_conversation)
    app.router.add_get("/telemetry/conversation/stats", serve_conversation_stats)
    app.router.add_post('/telemetry/conversation/find', find_in_conversation)
    app.router.add_post('/telemetry/conversation/find-all', find_in_all_conversations)
    app.router.add_get('/telemetry/conversation/preview', serve_conversation_preview)
    app.router.add_post('/telemetry/conversation/html-document', conversation_html)
    app.router.add_get('/telemetry/conversation/diff', serve_conversation_diff)
    app.router.add_get('/telemetry/conversation/detail', serve_conversation_detail)
    app.router.add_post('/telemetry/conversation/path-image', preview_clicked_path)
    app.router.add_post('/telemetry/conversation/mail-path', preview_mail_path)
    app.router.add_get('/telemetry/conversation/markdown-media', preview_markdown_media)
    app.router.add_post('/telemetry/conversation/markdown-note', preview_markdown_note)
    app.router.add_post('/telemetry/conversation/pasted-image', pasted_request)
    app.router.add_post('/telemetry/conversation/ink', preview_ink)
    app.router.add_post('/telemetry/conversation/image-region', preview_image_region)
    app.router.add_post('/telemetry/conversation/path-probe', probe_conversation_paths)
    app.router.add_post('/telemetry/conversation/reveal', reveal_conversation_reference)
    app.router.add_get("/telemetry/messages", proxy_dashboard)
    app.router.add_get("/telemetry/agent-history", proxy_dashboard)
    app.router.add_get("/telemetry/graph", proxy_dashboard)
    app.router.add_post("/telemetry/spawn", proxy_spawn)
    app.router.add_post("/telemetry/open-ghostty", open_ghostty)
    app.router.add_post("/telemetry/open-url", open_url)
    app.router.add_post("/telemetry/reveal-path", reveal_path)
    app.router.add_post("/telemetry/obsidian", obsidian)
    app.router.add_post("/telemetry/path-probe", path_probe)
    app.router.add_get("/telemetry/health", serve_health)
    app.router.add_post(STICKER_MAIN_TOKEN_ROUTE, sticker_main_token)
    app.router.add_post(STICKER_BRIDGE_ROUTE, sticker_display)
    app.router.add_get("/sticker-win/{tail:.*}", serve_sticker_win)
    app.router.add_get("/telemetry/backend-operation", backend_operation)
    app.router.add_post(BACKEND_RESTART_ROUTE, backend_restart_guard)
    app.router.add_get("/telemetry/platform", serve_platform)
    app.router.add_get("/telemetry/identity", serve_identity)
    app.router.add_get("/telemetry/demo", serve_shared_demo)
    app.router.add_get("/telemetry/usage", serve_usage)
    app.router.add_get("/telemetry/prefs", serve_prefs)
    app.router.add_put("/telemetry/prefs", update_prefs)
    app.router.add_get("/telemetry/browser-prefs", proxy_browser_prefs, allow_head=False)
    app.router.add_post("/telemetry/browser-prefs", proxy_browser_prefs)
    app.router.add_get("/telemetry/mail/recent", serve_mail_recent)
    app.router.add_get("/telemetry/mail/message", serve_mail_message)
    app.router.add_get("/telemetry/mail/thread", serve_mail_thread)
    app.router.add_get("/telemetry/portrait", serve_portrait)
    app.router.add_get("/telemetry/sessions", serve_sessions)
    app.router.add_get(SPAWN_CATALOG_ROUTE, proxy_dashboard)
    app.router.add_get("/telemetry/connections", proxy_dashboard)
    app.router.add_post("/telemetry/connection-efforts", connection_efforts)
    app.router.add_get("/telemetry/spawn-workspace", proxy_dashboard)
    app.router.add_get("/telemetry/suggest-name", proxy_dashboard)
    app.router.add_get("/telemetry/spawn-status", proxy_dashboard)
    app.router.add_get("/telemetry/model-load", proxy_dashboard)
    app.router.add_get("/telemetry/peer-snapshot", proxy_dashboard)
    app.router.add_get("/telemetry/peer-style", proxy_peer_style)
    app.router.add_post("/telemetry/peer-style", proxy_peer_style)
    from voice_gateway import Gateway
    async def live_agent_names():
        return [item["session"] for item in await shared_session_list(app[TMUX_BIN_KEY])]
    voice = Gateway(request_from_own_page, app[BACKEND_ACTIVITY_KEY].prepare_websocket,
                    read_prefs=read_prefs, live_names=live_agent_names)
    if prewarm_voice:
        app.on_startup.append(voice.start_warm)
    app.on_shutdown.append(voice.close)
    app.router.add_get("/voice/status", voice.connect, allow_head=False)

    async def peer_voice(request):
        machine = request.match_info["machine"]
        tail = request.match_info["action"]
        path = f"{machine}/voice/{tail}"
        if (".." in machine or not PEER_RELAY_MACHINE_RE.fullmatch(machine)
                or request.raw_path != PEER_RELAY_PREFIX + path or not request.headers.get("Upgrade")):
            raise web.HTTPNotFound()
        return await voice.connect(request, relay_url=f"{DASHBOARD_URL}/api/peer-relay/{path}")

    app.router.add_get("/telemetry/peer-relay/{machine}/voice/{action:ws|status}", peer_voice, allow_head=False)
    app.router.add_get("/telemetry/peer-relay/{machine}/{tail:.+}", proxy_peer_relay, allow_head=True)
    app.router.add_post("/telemetry/peer-relay/{machine}/{tail:.+}", proxy_peer_relay)
    app.router.add_get("/telemetry/static/{name}", proxy_telemetry_static)
    app.router.add_get("/telemetry/skills", serve_skills)
    app.router.add_post("/telemetry/prompt-attachment", serve_prompt_attachment)
    app.router.add_post("/telemetry/sticker-reply-file", serve_sticker_reply_file)
    app.router.add_post("/telemetry/prompt-routing-failure", log_unrouted_prompt)
    app.router.add_get("/telemetry/clipboard/files", serve_clipboard_files)
    app.router.add_post("/telemetry/clipboard/attachments", serve_clipboard_attachments)
    app.router.add_get("/telemetry/fs/dirs", serve_fs_dirs)
    app.router.add_get("/telemetry/fs/dir-search", serve_fs_dir_search)
    app.router.add_route("*", "/network", proxy_dashboard_passthrough)
    app.router.add_route("*", "/network/{tail:.*}", proxy_dashboard_passthrough)
    app.router.add_post("/api/exit", desktop_exit)
    app.router.add_route("*", "/api/{tail:.*}", proxy_dashboard_passthrough)
    app.router.add_route("*", "/assets/{tail:.*}", proxy_dashboard_passthrough)
    app.router.add_get("/portrait", proxy_dashboard_passthrough)
    app.router.add_post("/voice/session", voice.issue)
    app.router.add_get("/voice/ws", voice.connect)
    may_watch = lambda request: _sticker_loopback_peer(request) and request_from_own_page(request, strict_same_origin=True)
    sound_output.add_to(app, may_watch)
    import voice_scientists
    voice_scientists.Pages().add_to(app.router)
    pdf_reading.Pages(_pdf_note_from_local_page, may_watch, lambda: voice.busy).add_to(app)
    app.router.add_get("/ws", websocket_handler)
    app.router.add_get("/telemetry/assets/deepseek.svg", serve_dsh_asset)
    app.router.add_get("/pdfjs/{asset:.+}", serve_pdfjs)
    for path in PUBLIC_FILES:
        app.router.add_get(path, serve_public_file)
    return app


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default=os.environ.get("HOST", DEFAULT_HOST))
    parser.add_argument(
        "--port",
        type=int,
        default=int(os.environ.get("PORT", DEFAULT_PORT)),
    )
    parser.add_argument("--tmux-bin", default=os.environ.get("TMUX_BIN", "tmux"))
    parser.add_argument('--conversation-image-root',action='append',default=[],metavar='DIRECTORY',
                        help='explicit additional raster-image root for recorded references only')
    parser.add_argument('--conversation-workspace-root',action='append',default=[],metavar='DIRECTORY',
                        help='explicit additional workspace root (e.g. a session moved to a new worktree)')
    mobile_terminal = USER_CONFIG.get('enable_mobile_terminal', False)
    if type(mobile_terminal) is not bool:
        parser.error('config enable_mobile_terminal must be JSON true or false')
    parser.add_argument('--enable-mobile-terminal', action='store_true', default=mobile_terminal,
                        help='opt in to mobile Terminal (config: enable_mobile_terminal); reader opt-in is also required')
    return parser.parse_args(argv)


def main(argv: list[str]) -> int:
    args = parse_args(argv)
    if args.host != DEFAULT_HOST:
        raise SystemExit("ORRERY backend is restricted to 127.0.0.1.")

    tmux_bin = resolve_tmux_bin(args.tmux_bin)
    print(f"ORRERY: tmux resolved to {tmux_bin}", flush=True)

    app = create_app(tmux_bin, mobile_input_enabled=args.enable_mobile_terminal,
                     conversation_image_roots=args.conversation_image_root,
                     conversation_workspace_roots=args.conversation_workspace_root,
                     port=args.port, prewarm_voice=True)
    with contextlib.suppress(KeyboardInterrupt):
        web.run_app(
            app,
            host=args.host,
            port=args.port,
            print=_record_when_listening(app),
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
