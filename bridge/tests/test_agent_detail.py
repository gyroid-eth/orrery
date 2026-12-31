"""Check the hover card's presentation against the telemetry field contract."""

import html
import json
from pathlib import Path
import re
import subprocess

import pytest


SOURCE = (Path(__file__).resolve().parents[1] / "cockpit.html").read_text(encoding="utf-8")
RENDERER = SOURCE.split("const AGENT_DETAIL_HARNESSES=", 1)[1].split("function positionAgentDetail(", 1)[0]
ESCAPE = re.search(r"^function esc\(s\).*", SOURCE, re.MULTILINE).group()


def render(agent, home="/home/fixture", api=45, mini=False):
    script = (
        ESCAPE + "\nconst switchableAgent=()=>null;const AGENT_DETAIL_HARNESSES=" + RENDERER
        + f"process.stdout.write(agentDetailHTML(agentDetailModel({json.dumps(agent)}, {json.dumps(home)}, [], {api})"
        + (", true" if mini else "") + "));"
    )
    return subprocess.run(["node", "-e", script], check=True, capture_output=True, text=True, timeout=10).stdout


OFF_HELP = ('This status covers only tools provided by ORRERY. '
            'It excludes programs run directly from the shell.')


@pytest.mark.parametrize("mini", [False, True])
def test_fast_is_beside_the_running_codex_effort_only(mini):
    agent = {"name": "CopperFixture", "program": "codex-cli", "running": True, "harness_kind": "codex",
             "speed_live": True, "speed": "fast", "session_action_revision": "a" * 64,
             "effort_live": True, "efforts": ["low", "high"]}
    for speed, pressed, label in (("fast", "true", "Fast"), ("standard", "false", "Fast"), (None, "mixed", "Fast ?")):
        markup = render(agent | {"speed": speed}, mini=mini)
        button = re.search(r'<button type="button" class="live-fast"[^>]*aria-pressed="(\w+)"[^>]*>.*?</svg>([^<]*)</button>',
                           markup, re.DOTALL)
        assert button and button.groups() == (pressed, label)
        assert 'title="Fast may use more of your usage limit."' in button[0]
        assert markup.index("effort-detail-host") < markup.index("data-live-fast")
    for change in ({"speed_live": False}, {"running": False}, {"harness_kind": "claude"},
                   {"session_action_revision": None}):
        assert "data-live-fast" not in render(agent | change, mini=mini)


def test_card_displays_current_values_and_permission_controls():
    markup = render({
        "name": "FixtureAgent", "annot": {"role": "画像 <確認>"}, "parent_state": "child",
        "parent_agent": "FixtureParent", "computer_use": "off", "browser_use": False,
        "model_id": "fixture-model-id", "harness_kind": "codex", "effort": "xhigh",
        "category": "retired", "running": False, "history_binding": "bound",
        "history_session_id": "01234567-1234-1234-1234-012345678901", "resume_capability": "ready",
        "ctx_window_tokens": 262144, "ctx_used": 0, "cwd": "/home/fixture/long directory/project",
    })
    expected_labels = (
        "Role: 画像 <確認>", "Parent: FixtureParent",
        "Model: fixture-model-id", "Harness: Codex CLI", "Effort: xhigh",
        "Context window: 262,144 tokens, 0% used", "Working directory: /home/fixture/long directory/project",
    )
    decoded = html.unescape(markup)
    for label in expected_labels:
        assert f'title="{label}" aria-label="{label}"' in decoded
    assert "画像 &lt;確認&gt;" in markup
    assert 'data-computer="off" aria-pressed="true"' in markup
    assert 'data-computer="control" aria-pressed="false"' in markup
    assert f'aria-label="Computer use: Off. {OFF_HELP}" title="Computer use: Off. {OFF_HELP}" data-tip' in markup
    assert 'role="switch" aria-checked="false"' in markup
    assert f'aria-label="Browser use: Off. {OFF_HELP}" title="Browser use: Off. {OFF_HELP}"' in markup
    assert 'class="agent-detail-switch"' in markup
    assert "<strong>0%</strong>" in markup
    assert "~/<wbr>long directory/<wbr>project" in markup
    assert ' disabled' not in markup


def test_unsupported_agents_explain_why_controls_are_disabled():
    base = {"name": "FixtureAgent", "category": "retired", "running": False, "parent_state": "child",
            "harness_kind": "claude", "history_binding": "bound", "browser_use": True,
            "history_session_id": "01234567-1234-1234-1234-012345678901", "resume_capability": "ready"}
    for fields, reason in [
        ({"lifecycle": "persistent"}, "Persistent agent"),
        ({"parent_state": "top"}, "Standalone agent"),
        ({"surface": "codex-app"}, "Codex App"),
        ({"harness_kind": "dsh"}, "Requires a Claude Code or Codex CLI child"),
        ({"harness_kind": "hermes"}, "Requires a Claude Code or Codex CLI child"),
        ({"category": "agent", "running": True, "history_binding": "pending"}, "No verified child conversation"),
        ({"category": "finished"}, "Exit this agent first"),
        ({"resume_mode": "conversation_only"}, "Conversation-only resume has no saved permissions"),
        ({"history_binding": "unbound"}, "No verified child conversation"),
        ({"running": False, "resume_capability": "no_history"}, "Conversation cannot be resumed"),
    ]:
        markup = render(base | fields)
        assert 'data-computer' not in markup and 'data-browser' not in markup
        assert f'title="Browser use: On ({reason})"' in markup
        assert f'>{reason}</small>' in markup
    assert 'title="Browser use: On (Requires Telemetry API 45)"' in render(base, api=44)


def test_running_child_can_change_permissions_even_when_resume_is_not_required_yet():
    markup = render({
        "name": "FixtureAgent", "category": "agent", "running": True, "parent_state": "child",
        "harness_kind": "codex", "history_binding": "bound", "browser_use": False,
        "history_session_id": "01234567-1234-1234-1234-012345678901", "resume_capability": "not_required",
    })
    assert f'aria-label="Browser use: Off. {OFF_HELP}" title="Browser use: Off. {OFF_HELP}"' in markup
    assert ' disabled' not in markup


def test_antigravity_card_discloses_launch_permissions_and_a_reason_for_unknown():
    markup = render({
        "name": "FixtureAgent", "category": "agent", "running": True, "parent_state": "top",
        "harness_kind": "antigravity", "computer_use": "view", "browser_use": None,
        "browser_use_reason": "Antigravity browser mode was not recorded",
    }, api=53)
    assert 'title="Harness: Antigravity"' in markup
    assert 'data-computer' not in markup
    assert '<span>View</span>' in markup
    assert 'Browser use: Unknown (Antigravity browser mode was not recorded)' in markup


def test_antigravity_card_labels_the_relay_and_the_recorded_browser_separately():
    markup = render({
        "name": "FixtureAgent", "category": "agent", "running": True, "parent_state": "top",
        "harness_kind": "antigravity", "computer_use": "view", "computer_use_source": "relay",
        "browser_use": False, "browser_use_source": "launch",
    }, api=53)
    assert 'aria-label="Computer use: View (Current screen relay)"' in markup
    assert f'aria-label="Browser use: Off (ORRERY launch selection). {OFF_HELP}"' in markup


def test_api46_permission_reason_is_rendered_as_text():
    markup = render({
        "name": "FixtureAgent", "category": "agent", "running": True, "parent_state": "top",
        "harness_kind": "claude", "browser_use": True, "permission_resume_supported": False,
        "permission_resume_reason": 'Missing "settings" <details>',
    }, api=46)
    assert 'title="Browser use: On (Missing &quot;settings&quot; &lt;details&gt;)"' in markup
    assert 'data-computer' not in markup and 'data-browser' not in markup


def test_permission_controls_can_offer_only_one_action_and_keep_display_evidence():
    agent = {
        "name": "FixtureAgent", "running": True, "harness_kind": "dsh",
        "computer_use": "off", "browser_use": True,
        "permission_controls": {
            "computer_use": {"value": "view", "source": "relay", "can_change": True, "action": "restart"},
            "browser_use": {"value": False, "source": "launch", "can_change": False,
                            "change_reason": "Browser needs human setup"},
        },
    }
    markup = render(agent, api=54)
    assert 'data-computer="view" aria-pressed="true"' in markup
    assert 'data-browser' not in markup
    assert 'Browser needs human setup</small>' in markup
    assert f'title="Browser use: Off (ORRERY launch selection). {OFF_HELP}"' in markup


def test_off_scope_on_both_mode_buttons_and_read_only_cards():
    agent = dict(name="FixtureAgent", running=True, harness_kind="codex",
                 computer_use="off", browser_use=False)
    for mini in (False, True):
        for editable in (False, True):
            controls = {key: dict(value=value, action="restart", can_change=editable,
                                  change_reason="Read only", options=["off", other]) for key, value, other in (
                ("computer_use", "off", "view"), ("browser_use", False, "temporary"))}
            markup = render(dict(agent, permission_controls=controls), api=54, mini=mini)
            for label in ("Computer use", "Browser use"):
                reason = "" if editable else " (Read only)"
                title = f"{label}: Off{reason}. {OFF_HELP}"
                assert f'title="{title}" aria-label="{title}"' in markup
                assert (f'aria-label="{title}" title="{title}" data-tip' in markup) == editable
            assert OFF_HELP not in re.sub("<[^>]*>", "", markup)


def test_api54_keeps_legacy_values_read_only_without_a_server_verdict():
    markup = render({
        "name": "FixtureAgent", "running": True, "harness_kind": "codex",
        "category": "agent", "parent_state": "child", "history_binding": "bound",
        "history_session_id": "known", "computer_use": "control",
    }, api=54)
    assert 'data-computer' not in markup
    assert '<span>Control</span>' in markup
    assert '>Permission information unavailable</small>' in markup


def test_api54_shows_the_browser_choices_in_order_and_marks_the_current_mode():
    markup = render({
        "name": "FixtureAgent", "running": True, "harness_kind": "codex",
        "permission_controls": {
            "browser_use": {"value": True, "mode": "temporary", "options": ["temporary", "off"],
                            "can_change": True, "action": "restart"},
        },
    }, api=54)
    assert markup.index('data-browser="off"') < markup.index('data-browser="temporary"') < markup.index('data-browser="personal"')
    assert 'data-browser="temporary" aria-pressed="true"' in markup
    assert 'aria-label="Browser use: Temporary" title="Browser use: Temporary"' in markup and '>Temp</button>' in markup
    assert 'title="Browser use: My Browser (unavailable for this agent)" disabled' in markup
    assert 'role="switch"' not in markup


def test_wsl_browser_install_command_is_visible_when_temporary_mode_is_unavailable():
    markup = render({
        "name": "FixtureAgent", "running": True, "harness_kind": "antigravity",
        "permission_controls": {
            "browser_use": {"value": False, "mode": "off", "options": ["off", "personal"],
                            "can_change": True, "action": "restart",
                            "unavailable": {"temporary": {
                                "reason": "Temporary Chrome needs Chrome or Chromium installed inside WSL.",
                                "instruction": "Download the official Debian package.",
                                "command": "sudo apt install ./google-chrome-stable_current_amd64.deb",
                            }}},
        },
    }, api=58)
    assert 'title="Browser use: Temporary (Temporary Chrome needs Chrome or Chromium installed inside WSL.)" disabled' in markup
    assert '<small class="agent-detail-observed-reason">Temporary Chrome needs Chrome or Chromium installed inside WSL.' in markup
    assert '<code>sudo apt install ./google-chrome-stable_current_amd64.deb</code>' in markup


def test_live_process_observations_show_unknown_and_reason_without_controls():
    agent = {
        "name": "FixtureAgent", "running": True, "harness_kind": "claude",
        "permission_source": "process", "computer_use": None, "browser_use": True,
        "computer_use_reason": "Screen relay mode could not be verified",
    }
    markup = render(agent, api=52)
    assert 'aria-label="Computer use: Unknown (Screen relay mode could not be verified)"' in markup
    assert '<small>Screen relay mode could not be verified</small>' in markup
    assert 'aria-label="Browser use: On (' in markup
    assert 'data-browser' not in markup and 'data-computer' not in markup


def test_shared_unknown_reason_appears_once_visibly():
    reason = "Agent process could not be verified"
    markup = render({
        "name": "FixtureAgent", "running": True, "harness_kind": "codex",
        "permission_source": "process", "computer_use_reason": reason, "browser_use_reason": reason,
    }, api=52)
    assert markup.count(">Unknown</span>") == 2
    assert markup.count(f'>{reason}</small>') == 1


def test_unknown_fields_leave_no_rows_and_legacy_fields_never_render():
    markup = render({
        "name": "LegacyAgent", "cwd": None, "model_id": None, "effort": None,
        "ctx_window_tokens": None, "computer_use": None, "browser_use": None, "parent_state": None,
        "parent_agent": "Old parent", "live": "Old pane title", "instruction": {"subject": "Old mail"},
        "mail_active": 2, "observed_active": 2, "created": 2, "cmd": "Old runtime", "deliv": 4,
        "program": "codex", "model": "Old model", "ctx_window": "200K",
        "descriptor": {"primary": "Old description", "provenance": "Old source", "quality": "Old quality"},
    })
    assert markup.strip() == '<div class="agent-detail-name" id="agentDetailName">LegacyAgent</div>'


def test_known_context_fields_render_independently_and_home_matches_on_a_path_boundary():
    partial = render({"name": "FixtureAgent", "parent_state": "top", "ctx_used": 27,
                      "cwd": "/home/fixture-other/project", "browser_use": True})
    assert 'agent-detail-identity' not in partial
    assert 'aria-label="Browser use: On (Standalone agent)"' in partial
    assert 'aria-label="Context window: 27% used"' in partial
    assert "tokens" not in partial
    assert "/<wbr>home/<wbr>fixture-other/<wbr>project" in partial
    assert "~" not in partial
    capacity_only = render({"name": "FixtureAgent", "ctx_window_tokens": 1000000, "cwd": "/home/fixture"})
    assert 'aria-label="Context window: 1,000,000 tokens"' in capacity_only
    assert "<span>1M</span>" in capacity_only
    assert "agent-detail-meter" not in capacity_only
    assert 'class="agent-detail-value agent-detail-directory">~</span>' in capacity_only


def test_missing_cua_driver_disables_view_and_control_with_the_reason():
    reason = "cua-driver is not defined; add it to ~/.claude.json or choose Off (docs/computer-use.md)"
    markup = render({
        "name": "FixtureAgent", "running": True, "harness_kind": "claude",
        "computer_use": "off",
        "permission_controls": {
            "computer_use": {"value": "off", "can_change": True, "action": "restart",
                             "unavailable": {"view": {"reason": reason}, "control": {"reason": reason}}},
        },
    }, api=54)
    assert 'data-computer="off" aria-pressed="true"' in markup
    assert 'data-computer="view" aria-pressed="false"' in markup and 'disabled' in markup
    assert f'title="Computer use: View ({reason})" disabled' in markup
    shared = f'<small class="agent-detail-observed-reason">View / Control: {reason}</small>'
    assert markup.count(shared) == 1
    assert '<small class="agent-detail-observed-reason">View: ' not in markup
    assert '<small class="agent-detail-observed-reason">Control: ' not in markup


def test_mini_dock_reuses_the_effort_slider_for_dsh():
    agent = {"name": "FixtureAgent", "model_id": "m", "harness_kind": "dsh",
             "efforts": ["low", "medium", "high"], "effort": "high",
             "effort_default": "medium", "effort_live": True}
    mini = render(agent, mini=True)
    assert "agent-detail-dock-heading" in mini
    assert "effort-detail-host" in mini
    assert 'class="agent-detail-value agent-detail-effort"' not in mini
    assert "effort-detail-host" in render(agent)


def test_mini_dock_keeps_the_non_dsh_effort_text():
    agent = {"name": "FixtureAgent", "model_id": "m", "harness_kind": "codex", "effort": "xhigh"}
    mini = render(agent, mini=True)
    assert 'class="agent-detail-value agent-detail-effort"' in mini
    assert "Effort: xhigh" in mini
    assert "effort-detail-host" not in mini


COMMIT_HELPER = '''
let calls=[];
const effortControllers=new Map();
const effortBusy=new Set();
function reset(state){
  effortControllers.set('A',{name:'A',views:new Set(),saved:state.saved,
    requested:state.requested,value:state.value,source:'observed',live:true});
  calls=[];
}
const currentAgentNamed=()=>({name:'A',efforts:['low','medium','high'],effort:'medium',effort_live:true});
let permissionApi=45;
async function loadPermissionApi(){return 45;}
async function effortChangeAvailable(){return true;}
async function postBulkAgentAction(op,payload){calls.push(payload.value);return {value:payload.value,pending:false};}
function syncEffortViews(){}
function effortExpected(agent){return {};}
const OrreryDemo={mask:x=>x};
function showToast(){}
'''

COMMIT_RUNNER = '''
(async()=>{
  const out=[];
  reset({saved:'medium',requested:'medium',value:'high'});
  await commitEffort('A','high');
  out.push(['release',calls.slice()]);
  reset({saved:'high',requested:'high',value:null});
  await commitEffort('A',null);
  out.push(['reset',calls.slice()]);
  reset({saved:'medium',requested:'high',value:'medium'});
  await commitEffort('A','medium');
  out.push(['pending-revert',calls.slice()]);
  reset({saved:'medium',requested:'medium',value:'medium'});
  await commitEffort('A','medium');
  out.push(['same-requested',calls.slice()]);
  reset({saved:'medium',requested:'medium',value:'high'});
  await commitEffort('A','high');
  out.push(['drag',calls.slice()]);
  process.stdout.write(JSON.stringify(out));
})();
'''


def test_effort_release_reset_and_pending_revert_send_once():
    commit = "async function commitEffort(" + SOURCE.split("async function commitEffort(", 1)[1].split(
        "\nfunction ", 1)[0]
    script = COMMIT_HELPER + commit + COMMIT_RUNNER
    out = subprocess.run(["node", "-e", script], check=True, capture_output=True, text=True, timeout=10).stdout
    calls = dict(json.loads(out))
    assert calls["release"] == ["high"]
    assert calls["reset"] == [None]
    assert calls["pending-revert"] == ["medium"]
    assert calls["same-requested"] == []
    assert calls["drag"] == ["high"]


def test_confirmed_live_effort_update_rearms_the_old_detent():
    info = "function effortInfoOf(" + SOURCE.split("function effortInfoOf(", 1)[1].split(
        "\nfunction ", 1)[0]
    controller = "function effortController(" + SOURCE.split("function effortController(", 1)[1].split(
        "\nfunction ", 1)[0]
    commit = "async function commitEffort(" + SOURCE.split("async function commitEffort(", 1)[1].split(
        "\nfunction ", 1)[0]
    runner = '''
(async()=>{
  effortControllers.set('A',{name:'A',views:new Set(),saved:'medium',requested:'medium',
    value:'medium',source:'observed',live:true});
  effortController({name:'A',efforts:['low','medium','high'],effort:'high',
    effort_live:true,effort_source:'observed'});
  const baseline=effortControllers.get('A').requested;
  effortControllers.get('A').value='medium';
  await commitEffort('A','medium');
  process.stdout.write(JSON.stringify({baseline,calls}));
})();
'''
    out = subprocess.run(["node", "-e", COMMIT_HELPER + info + controller + commit + runner],
                         check=True, capture_output=True, text=True, timeout=10).stdout
    result = json.loads(out)
    assert result["baseline"] == "high"
    assert result["calls"] == ["medium"]


def run_effort_card(scenario):
    post = SOURCE[SOURCE.index("async function postBulkAgentAction("):SOURCE.index("function sessionExitBody(")]
    effort = SOURCE[SOURCE.index("const effortControllers="):SOURCE.index("function decodeRingValues(")]
    script = "const AGENT_DETAIL_HARNESSES=" + RENDERER + post + effort + """
let now=100,limited=false;
const performance={now:()=>now},calls=[],toasts=[],permissionApi=72;
const agent={name:'A',efforts:['low','medium','high'],effort:'medium',effort_live:true,
  effort_source:'observed',session_action_revision:'a'.repeat(64)};
const currentAgentNamed=()=>agent,OrreryDemo={mask:x=>x};
function showToast(message){toasts.push(message);}
effortChangeSupported=true;
async function fetch(url,options){
  const {value}=JSON.parse(options.body);
  calls.push(value);
  if(limited)return Response.json({ok:false,error:'Too Many Requests'},
    {status:429,headers:{'Retry-After':'5'}});
  return Response.json({ok:true,pending:true,value});
}
function roster(fields={}){
  return effortController(agentDetailModel({...agent,...fields}));
}
async function choose(value){
  const state=effortControllers.get('A');
  state.value=value;
  state.editingUntil=now+2500;
  await commitEffort('A',value);
}
(async()=>{
  const state=roster();
""" + scenario + """
})();
"""
    return json.loads(subprocess.run(["node", "-e", script], check=True, capture_output=True,
                                     text=True, timeout=10).stdout)


def test_pending_effort_survives_stale_roster_for_same_launch():
    result = run_effort_card("""
  await choose('high');
  now+=17000;
  roster();
  const snapshot=[state.requested,state.value,state.source];
  await choose('high');
  now+=3000;
  console.log(JSON.stringify({calls,snapshot,expired:roster().requested}));
""")
    assert result["calls"] == ["high"]
    assert result["snapshot"] == ["high", "high", "pending"]
    assert result["expired"] == "medium"


def test_pending_effort_accepts_confirmation_other_changes_and_new_launch():
    result = run_effort_card("""
  await choose('high');
  const confirmed=roster({effort:'high'}).saved;
  const reverted=roster().requested;
  await choose('high');
  const other=roster({effort:'low'}).requested;
  await choose('high');
  agent.session_action_revision='b'.repeat(64);
  const restarted=roster({effort:'low'}).requested;
  await choose('high');
  console.log(JSON.stringify({confirmed,reverted,other,restarted,calls}));
""")
    assert result == {"confirmed": "high", "reverted": "medium", "other": "low", "restarted": "low",
                      "calls": ["high"] * 4}


def test_effort_retry_after_blocks_only_until_manual_retry():
    result = run_effort_card("""
  limited=true;
  await choose('high');
  now+=2100;
  await choose('low');
  const restored=state.value;
  now+=2900;
  const beforeRetry=calls.slice();
  limited=false;
  await choose('high');
  console.log(JSON.stringify({calls,toasts,restored,beforeRetry}));
""")
    assert result["beforeRetry"] == ["high"]
    assert result["restored"] == "medium"
    assert "Too Many Requests" in result["toasts"][0] and "5s" in result["toasts"][0]
    assert "3s" in result["toasts"][1]
    assert result["calls"] == ["high", "high"]


def test_decode_row_shows_current_and_average_only_when_known():
    import time as _time
    base = {"name": "FixtureAgent", "model_id": "m", "harness_kind": "dsh",
            "decode_tps": 112.4, "decode_at": _time.time(), "decode_active": True}
    request = html.unescape(render(dict(
        base, decode_avg_tps=98.2, decode_source="request", decode_active=False)))
    assert "decode 112 tok/s · avg 98" in request
    assert "average 98 over recent requests" in request
    assert "(last," in request and "agent-detail-decode is-idle" in request
    slow = html.unescape(render(dict(
        base, decode_tps=0.2, decode_avg_tps=0.1, decode_source="request")))
    assert "decode 0.2 tok/s · avg 0.1" in slow
    assert "average 0.1 over recent requests" in slow
    assert "one request" in request and "estimated" not in request
    stream = html.unescape(render(dict(
        base, decode_avg_tps=98.2, decode_source="stream", decode_estimated=True)))
    assert "decode 112 tok/s · avg 98" in stream
    assert "average 98 since launch" in stream
    assert "stream" in stream and "estimated" in stream
    assert "(live · estimated," in stream and "agent-detail-decode is-idle" not in stream
    no_average = html.unescape(render(dict(
        base, decode_avg_tps=None, decode_source="request")))
    assert "decode 112 tok/s" in no_average and "avg" not in no_average
    assert "decode " not in html.unescape(render({"name": "FixtureAgent", "model_id": "m"}))
    assert "decode " not in html.unescape(render(dict(
        base, decode_tps=0, decode_avg_tps=None, decode_source="stream",
        decode_active=False)))


def test_decode_ring_scale_clamps_and_rejects_invalid_rates():
    scale = "function decodeRingValues(" + SOURCE.split("function decodeRingValues(", 1)[1].split(
        "function paintDecode", 1)[0]
    script = (
        scale + "\nconst rates=[1,4,10,16,25,50,100,200,256,800,1024,2048,undefined,null,'4',0,-1,NaN,Infinity];"
        "process.stdout.write(JSON.stringify(rates.map(decodeRingValues)));"
    )
    out = subprocess.run(["node", "-e", script], check=True, capture_output=True, text=True, timeout=10).stdout
    assert json.loads(out) == [
        {"spin": spin, "glow": glow} for spin, glow in [
            ("4.60s", "0.040"), ("4.60s", "0.040"), ("3.70s", "0.106"),
            ("3.23s", "0.140"), ("2.79s", "0.172"), ("2.11s", "0.222"),
            ("1.43s", "0.272"), ("0.74s", "0.322"), ("0.50s", "0.340"),
            ("0.50s", "0.340"), ("0.50s", "0.340"), ("0.50s", "0.340"),
        ]
    ] + [None] * 7


def _render_with_refusal(agent, refusal, api=54):
    """Render the card after a refused change was recorded for the agent."""
    script = (
        ESCAPE + "\nconst AGENT_DETAIL_HARNESSES=" + RENDERER
        + f"permissionRefusals.set(permissionRefusalKey({json.dumps(agent)}),{json.dumps(refusal)});"
        + f"process.stdout.write(agentDetailHTML(agentDetailModel({json.dumps(agent)},"
        + f"{json.dumps('/home/fixture')}, [], {api})));"
    )
    return subprocess.run(["node", "-e", script], check=True, capture_output=True, text=True, timeout=10).stdout


def test_unknown_permission_values_show_unknown_not_a_selected_off():
    # A shell-launched child has no saved selection: value/source are null.
    agent = {
        "name": "FixtureAgent", "running": True, "harness_kind": "claude",
        "permission_controls": {
            "computer_use": {"value": None, "source": None, "can_change": True, "action": "restart"},
            "browser_use": {"value": None, "mode": None, "source": None, "can_change": True,
                            "action": "restart", "options": ["off", "temporary", "personal"]},
        },
    }
    markup = render(agent, api=54)
    # No mode is marked current, and both fields say Unknown out loud.
    assert 'aria-pressed="true"' not in markup
    assert markup.count('class="agent-detail-modes-unknown"') == 2
    assert markup.count('>Unknown</span>') == 2
    assert 'aria-label="Computer use: Unknown"' in markup
    assert 'aria-label="Browser use: Unknown"' in markup
    # The choice buttons stay available so the operator can still change them.
    assert 'data-computer="off"' in markup and 'data-computer="view"' in markup
    assert 'data-browser="off"' in markup and 'data-browser="personal"' in markup


def test_refused_permission_change_keeps_the_reason_on_the_card():
    agent = {
        "name": "FixtureAgent", "running": True, "harness_kind": "claude",
        "permission_controls": {
            "computer_use": {"value": "off", "source": "launch", "can_change": True, "action": "restart"},
        },
    }
    refusal = "Permission change refused · The agent is working. Try again when it is waiting for input."
    markup = _render_with_refusal(agent, refusal)
    assert 'class="agent-detail-refusal"' in markup
    assert f'>{refusal}</small>' in markup
    # Without a recorded refusal the card keeps its ordinary reasons only.
    assert 'class="agent-detail-refusal"' not in render(agent, api=54)


def test_refusal_is_keyed_by_identity_not_display_name():
    # A local agent and a remote peer can share a display name. Each refusal
    # is keyed by the agent's identity (partyKey for the peer, conversation id
    # for the local agent), so neither card borrows the other's reason.
    local = {
        "name": "SharedName", "running": True, "harness_kind": "claude",
        "history_session_id": "01234567-1234-1234-1234-012345678901",
        "permission_controls": {
            "computer_use": {"value": "off", "source": "launch", "can_change": True, "action": "restart"},
        },
    }
    remote = {
        "name": "SharedName", "running": True, "harness_kind": "claude",
        "party_key": "v1:instance-1:42",
        "permission_controls": {
            "computer_use": {"value": "off", "source": "launch", "can_change": True, "action": "restart"},
        },
    }
    local_refusal = "Permission change refused · Local machine refused"
    remote_refusal = "Permission change refused · Remote machine refused"
    script = (
        ESCAPE + "\nconst AGENT_DETAIL_HARNESSES=" + RENDERER
        + f"permissionRefusals.set(permissionRefusalKey({json.dumps(local)}),{json.dumps(local_refusal)});"
        + f"permissionRefusals.set(permissionRefusalKey({json.dumps(remote)}),{json.dumps(remote_refusal)});"
        + f"process.stdout.write(agentDetailHTML(agentDetailModel({json.dumps(local)},"
        + f"{json.dumps('/home/fixture')}, [], 54))"
        + f"+'\\n'+agentDetailHTML(agentDetailModel({json.dumps(remote)},"
        + f"{json.dumps('/home/fixture')}, [], 54)));"
    )
    markup = subprocess.run(["node", "-e", script], check=True, capture_output=True, text=True, timeout=10).stdout
    assert f'>{local_refusal}</small>' in markup
    assert f'>{remote_refusal}</small>' in markup
    # Each card carries only its own refusal, never the namesake's.
    assert markup.count(local_refusal) == 1
    assert markup.count(remote_refusal) == 1


CHANGE_HELPER = SOURCE[SOURCE.index("function permissionExpected("):SOURCE.index("function paintSwitchChoice(")] + '''
const permissionRefusals=new Map();
function permissionRefusalKey(agent){
  if(!agent)return '';
  const raw=agent.raw||agent;
  const partyKey=raw.party_key||raw.partyKey||agent.partyKey||'';
  if(partyKey)return 'party:'+String(partyKey);
  return 'agent:'+String(agent.history_session_id||raw.history_session_id||agent.name||raw.name||'');
}
let permissionChangeBusy=false,bulkActionBusy=null,permissionApi=54;
let __refuse=false;
const pendingAgentAction=()=> '';
const agentPermissionSetting=()=>({mode:null,value:'off',action:'restart',reason:'',options:['off','view','control']});
const updateRosterBulkUI=()=>{};
const OrreryDemo={mask:x=>x};
const sessionGroups=new Map();
const permissionRestarts=new Map();
const refreshAgentActionDisplay=()=>{};
const showAgentDetail=()=>{};
const showToast=()=>{};
const toastEl={classList:{add(){},remove(){}}};
const detailAnchor=null;
const beginBackendOperation=async()=>()=>{};
const loadPermissionApi=async()=>72;
const currentAgentNamed=()=>({name:'A',running:true});
const activityOf=()=>0;
const samePermissionConversation=()=>true;
const fetchBrowserSettings=async()=>({});
const isCockpitBrowserId=()=>true;
const reconnectPermissionRestartTab=()=>{};
const finishPermissionRestart=()=>{};
async function postBulkAgentAction(action,body){
  if(__refuse){const error=new Error('The agent is working. Wait for its input prompt and try Exit again.');error.stage='exit';throw error;}
  return {ok:true,result:'restarted'};
}
'''


def test_refused_change_records_the_reason_and_success_clears_it():
    # Both helpers live between the effort controls and the peer branch.
    change = "function permissionRefusalReason(" + SOURCE.split(
        "function permissionRefusalReason(", 1)[1].split(
        "async function changePeerPermission(", 1)[0]
    runner = '''
(async()=>{
  const original={name:'A',running:true};
  __refuse=true;
  await changeAgentPermission(original,'computer_use','view');
  const refused=permissionRefusals.get(permissionRefusalKey(original))||null;
  __refuse=false;
  await changeAgentPermission(original,'computer_use','view');
  const accepted=permissionRefusals.get(permissionRefusalKey(original))||null;
  process.stdout.write(JSON.stringify({refused,accepted}));
})();
'''
    out = subprocess.run(["node", "-e", CHANGE_HELPER + change + runner],
                         check=True, capture_output=True, text=True, timeout=10).stdout
    result = json.loads(out)
    assert result["refused"] == "Permission change refused · The agent is working. Try again when it is waiting for input."
    assert result["accepted"] is None


def test_shared_restart_success_clears_the_refusal():
    # A restart another cockpit finishes successfully must clear the refusal
    # this cockpit recorded, so the stale reason does not outlive the change.
    shared = "function finishSharedPermissionRestart(" + SOURCE.split(
        "function finishSharedPermissionRestart(", 1)[1].split(
        "\nfunction ", 1)[0]
    runner = '''
const original={name:'A',running:true,history_session_id:'01234567-1234-1234-1234-012345678901'};
const key=permissionRefusalKey(original);
const reason='Permission change refused · The agent is working. Try again when it is waiting for input.';
permissionRefusals.set(key,reason);
permissionRestarts.set('A',{original,shared:true,operation:'restart'});
finishSharedPermissionRestart('A','restart','restarted');
const cleared=permissionRefusals.get(key)||null;
permissionRefusals.set(key,reason);
permissionRestarts.set('A',{original,shared:true,operation:'restart'});
finishSharedPermissionRestart('A','restart','refused');
const kept=permissionRefusals.get(key)||null;
process.stdout.write(JSON.stringify({cleared,kept}));
'''
    out = subprocess.run(["node", "-e", CHANGE_HELPER + shared + runner],
                         check=True, capture_output=True, text=True, timeout=10).stdout
    result = json.loads(out)
    assert result["cleared"] is None
    assert result["kept"] == "Permission change refused · The agent is working. Try again when it is waiting for input."


def test_same_value_restart_refusal_says_restart_not_permission_change():
    # Restarting "in the same conversation with its current permissions" is not
    # a permission change; a refusal of that restart says "Restart refused".
    change = "function permissionRefusalReason(" + SOURCE.split(
        "function permissionRefusalReason(", 1)[1].split(
        "async function changePeerPermission(", 1)[0]
    runner = '''
(async()=>{
  const original={name:'A',running:true};
  __refuse=true;
  await changeAgentPermission(original,'computer_use','off',true);
  const sameValue=permissionRefusals.get(permissionRefusalKey(original))||null;
  await changeAgentPermission(original,'computer_use','view',false);
  const changed=permissionRefusals.get(permissionRefusalKey(original))||null;
  process.stdout.write(JSON.stringify({sameValue,changed}));
})();
'''
    out = subprocess.run(["node", "-e", CHANGE_HELPER + change + runner],
                         check=True, capture_output=True, text=True, timeout=10).stdout
    result = json.loads(out)
    assert result["sameValue"] == "Restart refused · The agent is working. Try again when it is waiting for input."
    assert result["changed"] == "Permission change refused · The agent is working. Try again when it is waiting for input."


def test_refusal_wording_replaces_only_the_working_exit_reason():
    mapping = "function permissionRefusalReason(" + SOURCE.split(
        "function permissionRefusalReason(", 1)[1].split(
        "async function changeAgentPermission(", 1)[0]
    runner = '''
process.stdout.write(JSON.stringify([
  permissionRefusalReason('The agent is working. Wait for its input prompt and try Exit again.'),
  permissionRefusalReason('The agent is busy. Wait for its input prompt and try again.'),
  permissionRefusalReason('The agent input is in use. Try Exit again.'),
  permissionRefusalReason('The agent has an unsent draft. Clear it and try again.'),
  permissionRefusalReason(''),
]));
'''
    out = subprocess.run(["node", "-e", mapping + runner],
                         check=True, capture_output=True, text=True, timeout=10).stdout
    assert json.loads(out) == [
        "The agent is working. Try again when it is waiting for input.",
        "The agent is working. Try again when it is waiting for input.",
        "The agent input is in use. Try Exit again.",
        "The agent has an unsent draft. Clear it and try again.",
        "",
    ]


def test_dsh_pressure_overflow_keeps_label_but_bounds_meter():
    row = dict(name="Local", harness_kind="dsh", ctx_used=136, ctx_window="33K", ctx_window_tokens=33000)
    card = render(row)
    assert "<strong>136%</strong>" in card and "width:100%" in card
    assert "width:136%" not in card
    for change in (dict(harness_kind="codex"), dict(ctx_window=33000), dict(ctx_window=None),
                   dict(ctx_window="not a size"), dict(ctx_used=44000)):
        assert "% used" not in render({**row, **change})


def test_native_approval_uses_launch_labels_and_requires_verified_live_controls():
    agent = dict(name="Fixture", harness_kind="dsh", running=True, history_binding="bound",
                 history_session_id="fixture", session_action_revision="a"*64, approval_mode="workspace-write",
                 permission_controls={"approval_mode":dict(value="workspace-write", can_change=True,
                     action="restart", options=["workspace-write", "danger-full-access"])})
    for mini in (False, True):
        card = render(agent, api=83, mini=mini)
        assert "Current Workspace" in card and "Full access" in card
        assert 'title="danger-full-access"' in card
        assert "data-native-approval" not in render(agent, api=82, mini=mini)
        assert "data-native-approval" not in render(dict(agent, running=False), api=83, mini=mini)
        for mode, label in [("local", "Local terminal"), ("inherit", "Follows profile")]:
            card = render(dict(agent, harness_kind="hermes", approval_mode=mode), api=83, mini=mini)
            assert label in card and "limits are not verified" in card and "data-native-approval" not in card
