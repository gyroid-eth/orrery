"""The Morph Header's past-agent search and one-click Resume (2026-11-29).

The cockpit's live poll stays ``?scope=live``. A period pill other than Live
asks the dashboard's existing ``GET /api/agents?days=7|30|all`` through the
proxy, and the pure decisions (period -> query, which rows are past, sort
order, resume wording and the jump body) live in ``roster_history.js`` so
they can be checked without a browser.

Run from bridge/: ``python -m pytest -n 1 tests/test_roster_history.py``.
"""
from __future__ import annotations

import asyncio
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

BRIDGE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(BRIDGE))
import orrery_backend as ob  # noqa: E402
from test_proxy_coalesce import FakeDashboard, run  # noqa: E402

NODE = shutil.which("node")
MODULE = BRIDGE / "roster_history.js"
COCKPIT = (BRIDGE / "cockpit.html").read_text(encoding="utf-8")


def call(name, *args):
    if NODE is None:
        pytest.skip("node is not installed")
    script = ("const h=require(" + json.dumps(str(MODULE)) + ");"
              f"process.stdout.write(JSON.stringify(h.{name}(...{json.dumps(list(args))})));")
    done = subprocess.run([NODE, "-e", script], capture_output=True, text=True, timeout=15)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


# ------------------------------------------------------------- pure decisions

@pytest.mark.parametrize("period,query", [
    ("live", None),
    ("7d", "/telemetry/agents?days=7"),
    ("30d", "/telemetry/agents?days=30"),
    ("all", "/telemetry/agents?days=all"),
])
def test_each_period_names_its_dashboard_query(period, query):
    assert call("query", period) == query


@pytest.mark.parametrize("value", ["", "7", "30", "ALL", "yesterday", None, 7])
def test_a_value_the_dashboard_does_not_know_never_becomes_a_days_query(value):
    assert call("query", value) is None
    assert call("period", value) == "live"


def test_ready_and_verification_required_are_the_only_resumable_rows():
    assert call("resumeInfo", {"resume_capability": "ready"}) == {
        "resumable": True, "label": "Resume", "reason": "", "conversationOnly": False, "note": ""}
    assert call("resumeInfo", {"resume_capability": "verification_required"})["label"] == "Verify & Resume"
    conversation = call("resumeInfo", {"resume_capability": "ready", "resume_mode": "conversation_only"})
    assert conversation["label"] == "Resume (no Mail)"
    assert conversation["note"] == "Mail will be unavailable"
    assert call("resumeInfo", {"resume_capability": "not_required"})["resumable"] is False


@pytest.mark.parametrize("code,reason", [
    ("no_history", "No saved conversation"),
    ("cwd_missing", "Working folder is gone"),
    ("retention_expired", "Retention window expired"),
    ("purged", "Conversation was purged"),
    ("credential_missing", "Owner credential is missing"),
    ("unsupported_provider", "This harness cannot resume"),
    ("something_new", "Cannot resume this conversation"),
])
def test_an_unavailable_row_says_why(code, reason):
    info = call("resumeInfo", {"resume_capability": code})
    assert (info["resumable"], info["reason"]) == (False, reason)


def test_past_rows_are_stopped_history_only_sorted_by_recency_and_skip_live_names():
    agents = [
        {"name": "LiveOne", "category": "agent", "running": True, "observed_active": 999},
        {"name": "Old", "category": "gone", "observed_active": 10},
        {"name": "Middle", "category": "finished", "observed_active": 20},
        {"name": "Newest", "category": "retired", "observed_active": 30},
        {"name": "AlsoLive", "category": "finished", "running": True, "observed_active": 100},
        {"name": "Warmup", "category": "warmup", "observed_active": 100},
    ]
    rows = call("rows", agents, {"liveNames": ["LiveOne"], "query": ""})
    assert [row["name"] for row in rows] == ["Newest", "Middle", "Old"]


def test_a_past_row_matches_name_role_and_working_folder():
    agents = [
        {"name": "QuietKepler", "category": "gone", "cwd": "/work/atlas", "observed_active": 1},
        {"name": "LoudCurie", "category": "gone", "cwd": "/work/bench", "observed_active": 2,
         "annot": {"role": "Microscope calibration"}},
    ]
    by_name = call("rows", agents, {"query": "kepler"})
    by_role = call("rows", agents, {"query": "microscope"})
    by_cwd = call("rows", agents, {"query": "atlas"})
    assert [row["name"] for row in by_name] == ["QuietKepler"]
    assert [row["name"] for row in by_role] == ["LoudCurie"]
    assert [row["name"] for row in by_cwd] == ["QuietKepler"]


def test_the_working_folder_is_shortened_for_the_row_but_keeps_its_end():
    assert call("shortenCwd", "/home/fixture/work/atlas", "/home/fixture") == "~/…/atlas"
    assert call("shortenCwd", "/home/fixture/atlas", "/home/fixture") == "~/atlas"
    assert call("shortenCwd", "/home/fixture", "/home/fixture") == "~"
    assert call("shortenCwd", "", "/home/fixture") == ""


def test_the_model_and_harness_use_parentheses_instead_of_a_middle_dot():
    assert call("modelLabel", {"model_id": "gpt-fixture"}, "Codex CLI") == "gpt-fixture (Codex CLI)"
    assert call("modelLabel", {"model": "claude-fixture"}, "") == "claude-fixture"
    assert call("modelLabel", {"program": "codex"}, "") == "codex"
    assert call("modelLabel", {}, "") == "Model not recorded"


def test_reviewed_labels_are_not_forced_to_uppercase():
    for selector in (".roster-past-head", ".past-resume", ".bulk-count", ".bulk-exit"):
        block = re.search(re.escape(selector) + r"\{(.*?)\}", COCKPIT, re.DOTALL).group(1)
        assert "uppercase" not in block, selector


def test_an_open_header_is_one_rounded_panel_and_hides_the_plus():
    panel = re.search(r"\.roster-head\.is-open\{(.*?)\}", COCKPIT, re.DOTALL).group(1)
    assert "border-radius:11px" in panel
    assert "background:var(--panel-2)" in panel
    assert "setHidden(newAgentBtn,rosterLayer!=='normal')" in COCKPIT
    assert 'id="rosterHead" aria-label="Agents"' in COCKPIT
    assert 'aria-label="ORRERY Mail"' in COCKPIT
    assert "rosterTitle" not in COCKPIT


def test_resume_posts_only_the_session_and_open_false():
    assert call("jumpBody", "QuietKepler") == {"session": "QuietKepler", "open": False}


# ------------------------------------------------------------ proxy (days)

def test_days_is_forwarded_for_the_three_values_the_dashboard_knows():
    dash = FakeDashboard(delay=0)

    async def scenario(get, *_):
        return [await get(f"/telemetry/agents?days={days}") for days in ("7", "30", "all")]
    answers = run(scenario, dash)
    assert [status for status, _ in answers] == [200, 200, 200]
    assert [path for path in dash.asked if path.startswith("/api/agents")] == [
        "/api/agents?days=7", "/api/agents?days=30", "/api/agents?days=all"]


@pytest.mark.parametrize("query", [
    "days=1", "days=", "days=7d", "days=ALL", "days=all%20", "days=7&days=30",
])
def test_a_days_value_outside_7_30_all_is_refused_before_the_dashboard(query):
    dash = FakeDashboard(delay=0)

    async def scenario(get, *_):
        return await get("/telemetry/agents?" + query)
    status, payload = run(scenario, dash)
    assert status == 400
    assert payload.get("ok") is not True
    assert dash.asked == []


def test_each_period_is_a_separate_shared_request():
    dash = FakeDashboard(delay=0.2)

    async def scenario(get, *_):
        return await asyncio.gather(get("/telemetry/agents?days=7"),
                                    get("/telemetry/agents?days=7"),
                                    get("/telemetry/agents?days=30"))
    answers = run(scenario, dash)
    assert all(status == 200 for status, _ in answers)
    assert sorted(path for path in dash.asked if path.startswith("/api/agents")) == [
        "/api/agents?days=30", "/api/agents?days=7"]


def test_the_three_second_poll_still_asks_only_for_live_and_never_days():
    poll = re.search(r"async function pollAgents\(\)\{.*?\n\}", COCKPIT, re.DOTALL).group(0)
    assert "fetch('/telemetry/agents?scope=live'" in poll
    assert "days=" not in poll


def test_the_proxy_allows_days_only_next_to_scope():
    assert ob.PROXY_ROUTES["/telemetry/agents"] == ("/api/agents", ("scope", "days"))


# --------------------------------------------------------------- header shape

def test_the_header_is_three_icons_and_a_hidden_close_button():
    tag = re.search(r'<button[^>]*id="newAgentBtn"[^>]*>.*?</button>', COCKPIT, re.DOTALL).group(0)
    assert 'aria-label="New agent"' in tag and 'title="New agent"' in tag
    assert re.sub(r"<[^>]+>", "", tag).strip() == ""
    assert re.search(r'id="rosterCloseBtn"[^>]*hidden', COCKPIT)
    assert re.findall(r'<button[^>]*data-period="([^"]+)"', COCKPIT) == ["live", "7d", "30d", "all"]


def test_the_past_rows_post_through_the_shared_jump_body():
    assert "fetch('/api/jump',{method:'POST'" in COCKPIT
    assert "body:JSON.stringify(RosterHistory.jumpBody(name))" in COCKPIT
    assert "pastRequest.abort()" in COCKPIT
