"""Contract tests for the multi-machine Mail cards and drawer.

The tests exercise the presentation helpers in `bridge/mail_view.js` directly
in Node with the synthetic fixture, then check the static wiring that connects
those helpers to the card list, the drawer, the attention filter, and the
phone sheet. No live Mail, PeerBridge, or delivery endpoint is used.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

BRIDGE = Path(__file__).resolve().parents[1]
MAIL = BRIDGE / "mail_view.js"
CSS = BRIDGE / "mail_view.css"
FIXTURE = BRIDGE / "peer_fixture.js"
NODE = shutil.which("node")

START = "/* ── peer Mail presentation helpers"
END = "/* ── end peer Mail presentation helpers"

HARNESS = r"""
const F = require(FIXTURE_PATH);
global.localStorage = {
  getItem(key){ return key === F.STORAGE_KEYS.enabled ? '1' : null; },
  setItem(){}, removeItem(){},
};
const E = value => String(value == null ? '' : value).replace(/[&<>"']/g,
  c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const text = value => value == null ? '' : String(value);
const OrreryIcons = {markup: name => iconEnabled ? '<svg data-icon="' + name + '"></svg>' : ''};
let iconEnabled = true;
const confirmingPeers = new Set();
const peerActionNotices = new Map();
let peerAgentsCache = [];
const peerPartyByName = new Map();
global.window = {OrreryPeerFixture: F};
function normalizeMessage(raw){
  if(!raw || raw.id == null) return null;
  return {
    id: raw.id, key: String(raw.id), ts: Number(raw.ts) || 0,
    sender: text(raw.sender),
    recipients: (Array.isArray(raw.recipients) ? raw.recipients : []).map(value => {
      const recipient = {name: text(value.name || value.recipient), kind: text(value.kind) || 'to'};
      for(const key of ['party','party_key','qualified_name','machine_id','machine_name',
        'machine_slug','machine_glyph','machine_glyph_id','isLocal']){
        if(Object.hasOwn(value, key)) recipient[key] = value[key];
      }
      return recipient;
    }),
    subject: text(raw.subject), excerpt: text(raw.excerpt),
    importance: text(raw.importance), thread: text(raw.thread_id),
    body_md: Object.hasOwn(raw, 'body_md') ? text(raw.body_md) : null,
  };
}
BLOCK
function loadParties(snapshot){
  peerAgentsCache = (snapshot.agents || []).filter(agent => agent && agent.shareable !== false);
  peerPartyByName.clear();
  for(const agent of peerAgentsCache){
    if(!peerPartyByName.has(agent.name)) peerPartyByName.set(agent.name, []);
    peerPartyByName.get(agent.name).push(agent);
  }
}
function messageFor(raw){ return peerMessageFromRaw(raw); }
function statusFor(raw){
  const message = messageFor(raw);
  const info = peerStatusInfo(message);
  return {message, info, chip: deliveryChip(info)};
}
function buttonsFor(html){
  const found = [];
  const pattern = /<button([^>]*)>(.*?)<\/button>/gs;
  let match;
  while((match = pattern.exec(html))){
    found.push({attrs: match[1], inner: match[2]});
  }
  return found;
}
const visible = F.visibleSnapshot({enabled: true});
loadParties(visible);
const hidden = F.rawFixture({enabled: true, includeHidden: true});
const out = {};

out.visibleIds = visible.messages.map(message => message.id);
out.status = {};
for(const raw of visible.messages){
  const {message, info, chip} = statusFor(raw);
  out.status[raw.id] = {
    code: info.code,
    label: info.label,
    symbol: info.symbol,
    icon: info.icon,
    pattern: info.badge_pattern,
    closed: info.code === 'delivery_unknown' && info.resolutionState === 'closed',
    aria: info.ariaLabel,
    chip,
    hasIcon: chip.includes('mail-delivery-icon') && chip.includes('data-icon="' + info.icon + '"'),
    hasSymbol: chip.includes('mail-delivery-symbol'),
    hasPattern: chip.includes('data-delivery-pattern="' + info.badge_pattern + '"'),
  };
}
iconEnabled = false;
out.fallbackStatus = {};
for(const raw of visible.messages){
  const {info, chip} = statusFor(raw);
  out.fallbackStatus[raw.id] = {
    code: info.code,
    symbol: info.symbol,
    chip,
    hasIcon: chip.includes('mail-delivery-icon'),
    hasSymbol: chip.includes('mail-delivery-symbol'),
  };
}
iconEnabled = true;

out.actions = {};
for(const raw of visible.messages){
  const {message, info} = statusFor(raw);
  const html = peerActionsMarkup(info, message);
  out.actions[raw.id] = {
    ids: [...html.matchAll(/data-peer-action="([^"]+)"/g)].map(match => match[1]),
    buttons: buttonsFor(html),
    html,
  };
}
const failedRaw = hidden.messages.find(message => message.id === 'syn-mail-08');
const failedNoProofRaw = Object.assign({}, failedRaw, {unattempted_proven: false});
out.actions.failedWithoutProof = {
  ids: [...peerActionsMarkup(peerStatusInfo(messageFor(failedNoProofRaw)), messageFor(failedNoProofRaw))
    .matchAll(/data-peer-action="([^"]+)"/g)].map(match => match[1]),
};
out.rows = {};
out.details = {};
for(const raw of visible.messages){
  const {message, info} = statusFor(raw);
  out.rows[raw.id] = peerDeliveryRow(info, message);
  out.details[raw.id] = peerDeliveryDetail(info, message);
}
out.rows.failedWithoutProof = peerDeliveryRow(peerStatusInfo(messageFor(failedNoProofRaw)), messageFor(failedNoProofRaw));
out.details.failedWithoutProof = peerDeliveryDetail(peerStatusInfo(messageFor(failedNoProofRaw)), messageFor(failedNoProofRaw));
confirmingPeers.add('syn-mail-08');
const confirmHtml = peerActionsMarkup(peerStatusInfo(messageFor(failedRaw)), messageFor(failedRaw));
out.confirm = {
  ids: [...confirmHtml.matchAll(/data-peer-action="([^"]+)"/g)].map(match => match[1]),
  buttons: buttonsFor(confirmHtml),
  text: confirmHtml.replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ').trim(),
};

out.attentionIds = peerAttentionMessages(visible).map(message => message.id);
out.attentionKeys = [...peerAttentionKeys(visible)];
out.private = {
  visibleLeak: peerVisibleMessages(hidden).filter(message => message.shareable === false).length,
  converted: peerMessageFromRaw(hidden.messages.find(message => message.shareable === false)),
  names: [...new Set(peerVisibleMessages(hidden).map(message => message.sender))],
};

const atlas = visible.agents.filter(agent => agent.name === 'Atlas');
out.atlasLabels = atlas.map(agent => {
  const label = peerPartyLabel(agent);
  return {
    display: label.display,
    aria: label.ariaLabel,
    glyph: label.glyph,
    machineName: label.machineName,
    text: peerPartyText(agent.name, agent),
  };
});
out.atlasGroupKeys = atlas.map(agent => peerGroupKey({recipient: 'Atlas', recipientParty: agent}));

const firstRaw = visible.messages.find(message => message.id === 'syn-mail-01');
const first = messageFor(firstRaw);
const thirdRaw = visible.messages.find(message => message.id === 'syn-mail-03');
out.conversion = {
  key: first.key,
  thread: first.thread,
  senderParty: first.senderParty.party_key,
  recipientParty: first.recipients[0].party_key,
  bodyPresent: typeof first.body_md === 'string' && first.body_md.length > 0,
};
out.helperNulls = {
  statusOnLocal: peerStatusInfo({peer: null}),
  visibleOnNull: peerVisibleMessages(null),
  attentionOnNull: peerAttentionMessages(null),
};
out.nameOnlyIsolation = {
  cipherWithoutParty: peerPartyForName('Cipher', null),
  cipherPlainRecipient: peerPartyForName('Cipher', {name: 'Cipher', kind: 'to'}),
  cipherPlainText: peerPartyText('Cipher', null),
  atlasWithoutParty: peerPartyForName('Atlas', null),
  localMsgIsPeer: isPeerMessage(normalizeMessage({
    id: 801, sender: 'Cipher', recipients: ['Atlas'], subject: 'Local note', excerpt: 'Plain', ts: 2000000200,
  })),
  syntheticMsgIsPeer: isPeerMessage(first),
  explicitRemoteParty: peerPartyForName('Cipher', thirdRaw.recipients[0])?.party_key || null,
};
console.log(JSON.stringify(out));
"""


def helper_source() -> str:
    source = MAIL.read_text(encoding="utf-8")
    start = source.index(START)
    end = source.index(END, start)
    return source[start:end]


def run_harness() -> dict:
    if not NODE:
        pytest.skip("node is not installed")
    script = (
        "const FIXTURE_PATH = " + json.dumps(str(FIXTURE)) + ";\n"
        + HARNESS.replace("BLOCK", helper_source())
    )
    result = subprocess.run([NODE, "-e", script], text=True, capture_output=True, timeout=30)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


@pytest.fixture(scope="module")
def rendered() -> dict:
    return run_harness()


def test_delivery_states_are_icon_or_fallback_symbol_pattern_label_and_aria(rendered):
    expected = {
        "syn-mail-05": ("queued", "Queued", "◷", "latest", "dashed"),
        "syn-mail-06": ("delivery_unknown", "Delivery unknown", "?", "warning", "dotted"),
        "syn-mail-07": ("delivery_unknown", "Delivery unknown (closed)", "?", "warning", "dotted"),
        "syn-mail-08": ("failed", "Failed", "✕", "close", "solid-heavy"),
        "syn-mail-09": ("expired", "Expired", "⊘", "minus", "double"),
        "syn-mail-01": ("delivered", "Delivered", "✓", "select", "solid"),
    }
    for message_id, (code, label, symbol, icon, pattern) in expected.items():
        item = rendered["status"][message_id]
        assert (item["code"], item["label"], item["symbol"], item["icon"], item["pattern"]) == (
            code, label, symbol, icon, pattern
        )
        # When SVG icon markup is available, emit only .mail-delivery-icon (never both).
        assert item["hasIcon"] is True and item["hasSymbol"] is False and item["hasPattern"] is True, item
        assert label in item["aria"]
        if item["closed"]:
            assert "REF-0007" in item["chip"]
            assert "Delivery unknown (closed)" in item["chip"]
        # When SVG icon markup is empty, fall back to .mail-delivery-symbol only.
        fallback = rendered["fallbackStatus"][message_id]
        assert fallback["hasIcon"] is False and fallback["hasSymbol"] is True, fallback
        assert symbol in fallback["chip"]

    codes = {item["code"] for item in rendered["status"].values()}
    assert codes == {"queued", "delivery_unknown", "failed", "expired", "delivered"}
    assert rendered["status"]["syn-mail-07"]["closed"] is True


def test_only_the_state_specific_icon_actions_are_offered(rendered):
    assert rendered["actions"]["syn-mail-05"]["ids"] == []          # queued: no resend
    assert rendered["actions"]["syn-mail-06"]["ids"] == ["check_receipt", "close_incident"]
    assert rendered["actions"]["syn-mail-07"]["ids"] == []          # closed: reference only
    assert rendered["actions"]["syn-mail-08"]["ids"] == ["new_delivery_confirm"]
    assert rendered["actions"]["syn-mail-09"]["ids"] == ["new_delivery_confirm"]
    assert rendered["actions"]["syn-mail-01"]["ids"] == []  # delivered: detail only, no action
    assert rendered["actions"]["failedWithoutProof"]["ids"] == []
    assert rendered["confirm"]["ids"] == ["new_delivery_confirm_commit", "new_delivery_cancel"]
    assert "new ID" in rendered["confirm"]["text"]


def test_icon_action_buttons_keep_title_aria_and_touch_hint(rendered):
    for message_id, action in rendered["actions"].items():
        for button in action.get("buttons", []):
            attrs = button["attrs"]
            assert "title=" in attrs
            assert "aria-label=" in attrs
            assert "data-touch-hint=" in attrs
            assert "data-icon=" in attrs
            # Icon-only: the button contains the SVG mark and no text label.
            assert "<svg" in button["inner"]
            assert not re.search(r">\s*[A-Za-z]", button["inner"])
        if action.get("ids"):
            assert "data-peer-id=" in action["buttons"][0]["attrs"]


def test_attention_count_matches_needs_attention_and_excludes_closed_and_delivered(rendered):
    assert rendered["attentionIds"] == [
        "syn-mail-05", "syn-mail-06", "syn-mail-08", "syn-mail-09", "syn-mail-11",
    ]
    assert rendered["attentionKeys"] == [
        "peer:syn-mail-05", "peer:syn-mail-06", "peer:syn-mail-08", "peer:syn-mail-09", "peer:syn-mail-11",
    ]
    assert "syn-mail-07" not in rendered["attentionIds"]
    assert "syn-mail-01" not in rendered["attentionIds"]
    assert "syn-mail-02" not in rendered["attentionIds"]


def test_non_shareable_mail_never_reaches_the_visible_model(rendered):
    assert "syn-mail-10" not in rendered["visibleIds"]
    assert rendered["private"]["visibleLeak"] == 0
    assert rendered["private"]["converted"] is None
    assert "VaultWatcher" not in rendered["private"]["names"]


def test_remote_parties_keep_machine_name_and_unique_group_key(rendered):
    labels = rendered["atlasLabels"]
    assert len(labels) == 2
    machines = {label["machineName"] for label in labels}
    assert machines == {"Studio", "Workstation"}
    glyphs = {label["glyph"] for label in labels}
    assert glyphs == {""}
    for label in labels:
        assert label["machineName"] in label["display"]
        assert label["glyph"] == "" and not label["display"].startswith(" ")
        assert label["machineName"] in label["aria"]
        assert label["machineName"] in label["text"]
    assert len(set(rendered["atlasGroupKeys"])) == 2
    assert all(key.startswith("party:") for key in rendered["atlasGroupKeys"])


def test_fixture_mail_conversion_keeps_typed_parties_and_thread(rendered):
    conversion = rendered["conversion"]
    assert conversion["key"] == "peer:syn-mail-01"
    assert conversion["thread"] == "inst-studio-01:thr-atlas-sync"
    assert conversion["senderParty"] == "v1:inst-studio-01:101"
    assert conversion["recipientParty"] == "v1:inst-workstation-02:201"
    assert conversion["bodyPresent"] is True
    assert rendered["helperNulls"] == {
        "statusOnLocal": None, "visibleOnNull": [], "attentionOnNull": [],
    }
    assert rendered["nameOnlyIsolation"] == {
        "cipherWithoutParty": None,
        "cipherPlainRecipient": None,
        "cipherPlainText": "Cipher",
        "atlasWithoutParty": None,
        "localMsgIsPeer": False,
        "syntheticMsgIsPeer": True,
        "explicitRemoteParty": "v1:inst-workstation-02:202",
    }


def test_list_rows_show_only_states_that_still_need_an_action(rendered):
    for message_id, row in rendered["rows"].items():
        status = rendered["status"].get(message_id)
        if message_id == "failedWithoutProof":
            assert row == "", row
            continue
        if status["code"] == "queued":
            assert "mail-delivery" in row and "data-peer-action=" not in row, (message_id, row)
            continue
        if status["code"] == "delivered" or status["closed"]:
            assert row == "", (message_id, status, row)
            continue
        assert "mail-delivery" in row and "data-peer-action=" in row, (message_id, row)
        assert "data-peer-action=\"reply\"" not in row
    # Delivered keeps the chip in the opened detail, but never the Reply action.
    delivered = rendered["details"]["syn-mail-01"]
    assert "Delivered" in delivered and "mail-delivery" in delivered
    assert "data-peer-action=\"reply\"" not in delivered
    for detail in rendered["details"].values():
        assert "data-peer-action=\"reply\"" not in detail


def test_static_wiring_for_cards_drawer_filter_and_open_mail_event():
    source = MAIL.read_text(encoding="utf-8")
    required = [
        "visibleSnapshot()",
        "deliveryStatusInfo",
        "needsAttention",
        "applySyntheticAction",
        "addEventListener('oc:peer-open-mail'",
        "Pending & Needs attention",
        "mail-attention-count",
        "mail-phone-launcher",
        "mail-phone-close",
        "data-peer-action",
        "data-delivery-pattern",
        "data-touch-hint",
        "check_receipt",
        "close_incident",
        "new_delivery_confirm",
        "mail-delivery-row",
    ]
    for token in required:
        assert token in source, token
    assert "PrivateLab" not in source
    assert "PEER_ACTION_SPECS" in source
    assert "PEER_ACTION_SPECS.resend" not in source
    assert "action:'resend'" not in source
    assert "function partyIdentity" in source
    assert "messageSenderIdentity" in source
    assert "recipientId!==assignment.senderId" in source
    assert "event.detail?.party" in source
    assert "message.peer?.synthetic===true" in source


def test_stylesheet_has_non_colour_patterns_and_phone_rules():
    stylesheet = CSS.read_text(encoding="utf-8")
    for pattern in ("dashed", "dotted", "solid-heavy", "double", "solid"):
        assert '[data-delivery-pattern="' + pattern + '"]' in stylesheet
    for token in (
        ".mail-machine-glyph",
        ".mail-machine-name",
        ".mail-delivery-symbol",
        ".mail-delivery-icon",
        ".mail-delivery-label",
        ".mail-attention-badge",
        ".mail-phone-launcher",
        "max-width:1000px",
        "max-width:680px",
        "pointer:coarse",
    ):
        assert token in stylesheet, token
    assert "@media (max-width:640px)" in stylesheet


def test_mail_view_parses_as_javascript():
    if not NODE:
        pytest.skip("node is not installed")
    result = subprocess.run([NODE, "--check", str(MAIL)], text=True, capture_output=True)
    assert result.returncode == 0, result.stderr


LIVE_HARNESS = r"""
const F = require(FIXTURE_PATH);
global.localStorage = {
  getItem(){ return null; }, setItem(){}, removeItem(){},
};
const E = value => String(value == null ? '' : value);
const text = value => value == null ? '' : String(value);
const OrreryIcons = {markup: () => ''};
const confirmingPeers = new Set();
const peerActionNotices = new Map();
let peerAgentsCache = [];
const peerPartyByName = new Map();
global.window = {
  OrreryPeerFixture: F,
  OC: {peer: {localMachineName: () => 'Desktop'}, agents: () => [{name: 'Beta'}]},
};
function normalizeMessage(raw){
  if(!raw || raw.id == null) return null;
  return {
    id: raw.id, key: String(raw.id), ts: Number(raw.ts) || 0,
    sender: text(raw.sender),
    recipients: (Array.isArray(raw.recipients) ? raw.recipients : []).map(value => {
      const recipient = {name: text(value.name || value.recipient), kind: text(value.kind) || 'to'};
      for(const key of ['party','party_key','qualified_name','machine_id','machine_name',
        'machine_slug','machine_glyph','machine_glyph_id','isLocal']){
        if(Object.hasOwn(value, key)) recipient[key] = value[key];
      }
      return recipient;
    }),
    subject: text(raw.subject), excerpt: text(raw.excerpt),
    importance: text(raw.importance), thread: text(raw.thread_id),
    body_md: Object.hasOwn(raw, 'body_md') ? text(raw.body_md) : null,
  };
}
BLOCK
function loadParties(snapshot){
  peerAgentsCache = (snapshot.agents || []).filter(agent => agent && agent.shareable !== false);
  peerPartyByName.clear();
  for(const agent of peerAgentsCache){
    if(!peerPartyByName.has(agent.name)) peerPartyByName.set(agent.name, []);
    peerPartyByName.get(agent.name).push(agent);
  }
}
const party = (instance, id, name, machine, local) => ({
  party: {v: 1, mail_instance_id: instance, agent_id: id},
  party_key: 'v1:' + instance + ':' + id,
  name,
  qualified_name: name + '@' + machine.toLowerCase(),
  machine_id: instance,
  machine_name: machine,
  machine_slug: machine.toLowerCase(),
  isLocal: local,
  shareable: true,
});
const alpha = party('peer-laptop', '11', 'Alpha', 'Laptop', false);
const beta = party('peer-desktop', '21', 'Beta', 'Desktop', true);
// The rows /api/peer-snapshot actually returns: sender_party instead of
// sender, created_ts instead of ts, and only a subject (no body).
F.setLiveSnapshot({
  configured: true,
  machines: [
    {id: 'peer-laptop', mail_instance_id: 'peer-laptop', name: 'Laptop', slug: 'laptop',
      isLocal: false, shareable: true, glyph: '▲', glyph_id: 'triangle', pattern_id: 'dashed'},
    {id: 'peer-desktop', mail_instance_id: 'peer-desktop', name: 'Desktop', slug: 'desktop',
      isLocal: true, shareable: true, glyph: '◆', glyph_id: 'diamond', pattern_id: 'solid'},
  ],
  agents: [alpha, beta],
  messages: [
    {id: 'peer-edge-laptop-1-Beta', delivery_state: 'delivered', resolution_state: 'resolved',
      shareable: true, synthetic: false, subject: 'Build is green',
      created_ts: 1765000100, delivered_at: 1765000100,
      sender_party: alpha, recipients: [beta]},
    {id: 'peer-edge-desktop-2-Alpha', delivery_state: 'delivered', resolution_state: 'resolved',
      shareable: true, synthetic: false, subject: 'Checks finished',
      created_ts: 1765000200, delivered_at: 1765000200,
      sender_party: beta, recipients: [alpha]},
  ],
});
const live = F.visibleSnapshot({enabled: true});
loadParties(live);
const drawerClasses = new Set();
const host = {
  textContent: '',
  classList: {
    toggle(name, on){ if(on) drawerClasses.add(name); else drawerClasses.delete(name); },
    remove(name){ drawerClasses.delete(name); },
    add(name){ drawerClasses.add(name); },
  },
};
const drawerBody = {querySelector: selector => selector === '.mail-md' ? host : null};
let paintedBody = null, observingPaths = false;
function loadCockpitMarkdown(){ return Promise.reject(new Error('not needed for this row')); }
DRAWER_BLOCK
const liveMessages = live.messages.map(peerMessageFromRaw);
const out = {live: liveMessages.map(message => ({
  sender: message.sender,
  ts: message.ts,
  recipients: message.recipients.map(recipient => recipient.name),
  subject: message.subject,
  excerpt: message.excerpt,
  body_md: message.body_md,
  senderParty: message.senderParty && message.senderParty.party_key,
}))};
renderDrawerBody(liveMessages[0]);
out.noBodyDrawer = {
  subject: liveMessages[0].subject,
  body: host.textContent,
  subjectCount: host.textContent.split(liveMessages[0].subject).length - 1,
  empty: drawerClasses.has('md-empty'),
};
F.clearLiveSnapshot();
const syntheticRaw = F.rawFixture({enabled: true, includeHidden: true})
  .messages.find(message => message.id === 'syn-mail-01');
const synthetic = peerMessageFromRaw(syntheticRaw);
out.synthetic = {sender: synthetic.sender, body: synthetic.body_md, excerpt: synthetic.excerpt};
renderDrawerBody(synthetic);
out.syntheticDrawer = {body: host.textContent, matchesBody: host.textContent === synthetic.body_md};
console.log(JSON.stringify(out));
"""


def test_live_peer_snapshot_rows_keep_sender_time_and_a_single_subject():
    """A live peer-snapshot row names sender/body differently from the fixture.

    Selecting one agent on another machine filters the live snapshot, whose
    rows use `sender_party.name`, `created_ts`, and only a subject. They used to
    render as "Unknown sender" and open as "No message text". The subject now
    appears once, as the drawer heading; the body area stays empty.
    """
    if not NODE:
        pytest.skip("node is not installed")
    source = MAIL.read_text(encoding="utf-8")
    drawer_start = source.index("function renderDrawerBody(message){")
    drawer_end = source.index("function replyHtml(message", drawer_start)
    script = (
        "const FIXTURE_PATH = " + json.dumps(str(FIXTURE)) + ";\n"
        + LIVE_HARNESS.replace("DRAWER_BLOCK", source[drawer_start:drawer_end])
                      .replace("BLOCK", helper_source())
    )
    result = subprocess.run([NODE, "-e", script], text=True, capture_output=True, timeout=30)
    assert result.returncode == 0, result.stderr
    data = json.loads(result.stdout)
    assert data["live"] == [
        {
            "sender": "Alpha",
            "ts": 1765000100,
            "recipients": ["Beta"],
            "subject": "Build is green",
            "excerpt": "Build is green",
            "body_md": None,
            "senderParty": "v1:peer-laptop:11",
        },
        {
            "sender": "Beta",
            "ts": 1765000200,
            "recipients": ["Alpha"],
            "subject": "Checks finished",
            "excerpt": "Checks finished",
            "body_md": None,
            "senderParty": "v1:peer-desktop:21",
        },
    ]
    assert data["noBodyDrawer"] == {
        "subject": "Build is green",
        "body": "",
        "subjectCount": 0,
        "empty": True,
    }
    assert data["synthetic"]["sender"] == "Atlas"
    assert data["synthetic"]["body"]
    assert data["synthetic"]["excerpt"]
    assert data["syntheticDrawer"] == {
        "body": data["synthetic"]["body"],
        "matchesBody": True,
    }


from test_conversation_review_regressions import cockpit, stable_roster  # noqa: E402


def test_peer_mail_open_drawer_refreshes_same_id_body(cockpit):
    js, wait, *_ = cockpit
    stable_roster(js)
    js("""OrreryPeerFixture.resetSyntheticState();OrreryPeerFixture.setEnabled(true);""")
    wait("""Array.from(document.querySelectorAll('#mail .mail-request'))
      .some(row=>row.querySelector('.mail-subject')?.textContent==='Verify release build checksums')""")
    js("""Array.from(document.querySelectorAll('#mail .mail-request'))
      .find(row=>row.querySelector('.mail-subject')?.textContent==='Verify release build checksums')
      .querySelector('.mail-row-open').click()""")
    wait("""document.querySelector('.maildrawer .drawer-body .mail-md')?.textContent.includes('Please run the verification suite')""")

    result = js("""(()=>{
      document.dispatchEvent(new CustomEvent('oc:agents',{detail:{agents:currentAgents}}));
      const snapshot=OrreryPeerFixture.peekSnapshot(), old=snapshot.messages.find(message=>message.id==='syn-mail-01');
      const messages=snapshot.messages.map(message=>message===old
        ?{...message,body_md:'Replacement fixture body.'}:message);
      document.dispatchEvent(new CustomEvent('oc:peer-preview-data',{detail:{snapshot:{...snapshot,messages}}}));
      const drawer=document.querySelector('.maildrawer');
      return {subject:drawer.querySelector('h2').textContent,body:drawer.querySelector('.mail-md').textContent};
    })()""")
    assert result == {
        'subject': 'Verify release build checksums',
        'body': 'Replacement fixture body.',
    }

def test_browser_peer_mail_regressions_remote_buttons_drawer_actions_and_cleanup(cockpit):
    """Integrated real-browser regression test covering P1-3, P1-4, P1-5, P2-1, P2-3, P2-5."""
    js, wait, client, _, _ = cockpit
    stable_roster(js)
    js("""rosterAnnotationEpoch++;currentAgents=[
        {name:'Atlas',running:true,program:'claude-code',category:'agent',annot:{role:'Release planner'},mail_instance_id:'inst-studio-01',mail_agent_id:101},
        {name:'Beacon',running:true,program:'codex',category:'agent',annot:{role:'Coordinator'},mail_instance_id:'inst-studio-01',mail_agent_id:102},
        {name:'HorizonPlannerAlpha',running:true,program:'claude-code',category:'agent',annot:{role:'Long-horizon scheduler'},mail_instance_id:'inst-studio-01',mail_agent_id:103}];
      for(const [i,name] of ['Atlas','Beacon','HorizonPlannerAlpha'].entries())createPane(name,{paneId:'%'+(950+i),windowId:'@'+(950+i),width:80,height:20});
      setActive('%950');
      document.dispatchEvent(new CustomEvent('oc:agents',{detail:{agents:currentAgents}}));
      OrreryPeerFixture.resetSyntheticState();
      OrreryPeerFixture.setEnabled(true);""")
    wait("document.querySelectorAll('#mail .mail-request').length>=5")

    # P1-3: Remote Atlas opens its peer pane, never the local Reader for the
    # same-named local Atlas.
    p1_3 = js("""(() => {
      window.__readerOpens = [];
      const origOpen = conversationView.open.bind(conversationView);
      conversationView.open = name => { window.__readerOpens.push(name); return origOpen(name); };
      const remoteBtn = document.querySelector('#mail button.mail-peer[data-party-key="v1:inst-workstation-02:201"]');
      const localBtn = document.querySelector('#mail button.mail-peer[data-party-key="v1:inst-studio-01:101"]');
      const remoteInfo = {
        remoteAttr: remoteBtn?.dataset.peerRemote,
        aria: remoteBtn?.getAttribute('aria-label') || '',
        hasReaderClass: remoteBtn?.classList.contains('reader-agent-link'),
      };
      remoteBtn.click();
      const opensAfterRemote = window.__readerOpens.slice();
      const remoteTabs = [...document.querySelectorAll('.remote-session')].map(el => el.dataset.session);
      const mailAfter = OrreryMail.state();
      const filterLabel = document.querySelector('.mail-clear-filter span')?.textContent || '';
      const localInfo = {
        remoteAttr: localBtn?.dataset.peerRemote || '',
        aria: localBtn?.getAttribute('aria-label') || '',
        hasReaderClass: localBtn?.classList.contains('reader-agent-link'),
      };
      return { remoteInfo, opensAfterRemote, remoteTabs, mailAfter, filterLabel, localInfo };
    })()""")
    assert p1_3["remoteInfo"]["remoteAttr"] == "1"
    assert "Open the reader" not in p1_3["remoteInfo"]["aria"]
    assert "Open pane" in p1_3["remoteInfo"]["aria"]
    assert "Open Mail" not in p1_3["remoteInfo"]["aria"]
    assert p1_3["remoteInfo"]["hasReaderClass"] is True
    assert p1_3["opensAfterRemote"] == []
    assert p1_3["remoteTabs"] == ["Atlas@workstation"]
    assert p1_3["mailAfter"]["filterActive"] is True
    assert p1_3["mailAfter"]["peerParty"]["key"] == "v1:inst-workstation-02:201"
    assert p1_3["filterLabel"] == "Atlas (Workstation)"
    assert "Open the reader" in p1_3["localInfo"]["aria"]
    assert p1_3["localInfo"]["hasReaderClass"] is True

    # P2-1: Open Mail switches away from Atlas drawer to multi-thread Echo list AND reopens closed single-thread drawer.
    js("""(() => {
      const snap = OrreryPeerFixture.visibleSnapshot();
      window.__p21Atlas = snap.agents.find(a => a.party_key === 'v1:inst-workstation-02:201');
      window.__p21Echo = snap.agents.find(a => a.party_key === 'v1:inst-cluster-03:301');
      OC.peer.openMailForParty(window.__p21Atlas);
    })()""")
    wait("!document.querySelector('.maildrawer').hidden")
    # Close Atlas drawer, wait for close animation, then click Open Mail for Atlas again -> must reopen.
    js("document.querySelector('.maildrawer [data-action=\"close\"]').click();")
    wait("document.querySelector('.maildrawer').hidden")
    js("OC.peer.openMailForParty(window.__p21Atlas);")
    wait("!document.querySelector('.maildrawer').hidden")
    # While Atlas drawer is open, click Open Mail for Echo (2 threads) -> Atlas drawer must close.
    js("OC.peer.openMailForParty(window.__p21Echo);")
    wait("document.querySelector('.maildrawer').hidden")
    p2_1 = js("""(() => {
      const echoParty = OrreryMail.state().peerParty;
      const echoCards = document.querySelectorAll('#mail .mail-request').length;
      document.querySelector('.mail-clear-filter')?.click();
      return { echoParty, echoCards };
    })()""")
    assert p2_1["echoParty"] == {"key": "v1:inst-cluster-03:301", "name": "Echo"}
    assert p2_1["echoCards"] == 2

    # P2-3: Check receipt shows visible NOT_OBSERVED notice; syn-mail-11 succeeds on new_delivery_confirm; syn-mail-08 still rejects.
    p2_3 = js("""(() => {
      document.querySelector('[data-peer-action="check_receipt"][data-peer-id="syn-mail-06"]').click();
      const receiptNotice = [...document.querySelectorAll('.mail-delivery-notice')].map(el => el.textContent).join(' | ');
      // Confirm new delivery on syn-mail-11 (confirmed Cipher) -> creates new Queued delivery ID.
      document.querySelector('[data-peer-action="new_delivery_confirm"][data-peer-id="syn-mail-11"]').click();
      document.querySelector('[data-peer-action="new_delivery_confirm_commit"][data-peer-id="syn-mail-11"]').click();
      const created = OrreryPeerFixture.visibleSnapshot().messages.find(m => m.id === 'syn-mail-101');
      const createdNotice = [...document.querySelectorAll('.mail-delivery-notice')].map(el => el.textContent).join(' | ');
      // Confirm new delivery on syn-mail-08 (pending Delta) -> still refused.
      document.querySelector('[data-peer-action="new_delivery_confirm"][data-peer-id="syn-mail-08"]').click();
      document.querySelector('[data-peer-action="new_delivery_confirm_commit"][data-peer-id="syn-mail-08"]').click();
      const refusedNotice = [...document.querySelectorAll('.mail-delivery-notice')].map(el => el.textContent).join(' | ');
      return {
        receiptNotice,
        created: created ? { id: created.id, ref: created.reference_id, state: created.delivery_state } : null,
        createdNotice,
        refusedNotice,
      };
    })()""")
    assert "NOT_OBSERVED" in p2_3["receiptNotice"]
    assert p2_3["created"] == {"id": "syn-mail-101", "ref": "REF-0101", "state": "queued"}
    assert "REF-0101" in p2_3["createdNotice"]
    assert "Address confirmation is pending" in p2_3["refusedNotice"]

    # P1-4: Filtering Echo + selecting remote recipient then turning preview OFF cleans up Mail, Agents, and Recipients.
    p1_4 = js("""(() => {
      const echo = OrreryPeerFixture.visibleSnapshot().agents.find(a => a.party_key === 'v1:inst-cluster-03:301');
      OC.peer.openMailForParty(echo);
      const beforeRows = document.querySelectorAll('[data-peer-synthetic="1"]').length;
      const beforeFilter = OrreryMail.state().activeFilter;
      // Simulate prefs_sync receiving OFF (writes raw localStorage + dispatches oc:prefs-changed + oc:peer-preview-changed).
      localStorage.setItem('oc-settings-peer-preview', '0');
      document.dispatchEvent(new CustomEvent('oc:prefs-changed', { detail: { keys: ['oc-settings-peer-preview'] } }));
      document.dispatchEvent(new CustomEvent('oc:peer-preview-changed', { detail: { enabled: false, source: 'prefs_sync' } }));
      return {
        beforeRows,
        beforeFilter,
        afterRows: document.querySelectorAll('[data-peer-synthetic="1"]').length,
        afterBadges: document.querySelectorAll('[data-peer-local-badge="1"]').length,
        afterStyles: Boolean(document.getElementById('peer-agents-styles')),
        afterMailState: OrreryMail.state(),
        afterAttentionHidden: document.querySelector('.mail-attention-badge').hidden,
        afterHasRemote: promptRecipients.hasRemote(),
        afterReplyCtx: promptRecipients.getReplyContext(),
      };
    })()""")
    assert p1_4["beforeRows"] == 5
    assert p1_4["beforeFilter"] == "Echo"
    assert p1_4["afterRows"] == 0
    assert p1_4["afterBadges"] == 0
    assert p1_4["afterStyles"] is False
    assert p1_4["afterMailState"]["activeFilter"] == ""
    assert p1_4["afterMailState"]["peerParty"] is None
    assert p1_4["afterMailState"]["filterActive"] is False
    assert p1_4["afterAttentionHidden"] is True
    assert p1_4["afterHasRemote"] is False
    assert p1_4["afterReplyCtx"] is None

    # P2-5: Normal Live oc:mail-route omits recipientObjects / senderParty when preview is OFF.
    p2_5 = js("""(() => {
      document.dispatchEvent(new CustomEvent('oc:mail', { detail: { messages: [
        { id: 701, thread_id: 'live-701', sender: 'Atlas', recipients: ['Beacon'], subject: 'Live route check', excerpt: 'Plain', ts: 2000000100 }
      ] } }));
      let captured = null;
      const onRoute = e => { captured = e.detail; };
      document.addEventListener('oc:mail-route', onRoute);
      const btn = [...document.querySelectorAll('#mail .mail-request')]
        .find(el => el.querySelector('.mail-subject')?.textContent === 'Live route check')
        ?.querySelector('.mail-row-open');
      btn.focus();
      document.removeEventListener('oc:mail-route', onRoute);
      return captured;
    })()""")
    assert p2_5 == {"sender": "Atlas", "recipients": ["Beacon"]}


def test_browser_real_local_mail_isolation_and_cross_tab_filter_menu_cleanup(cockpit):
    """Real-browser regression tests for P1-5 and P2-3."""
    js, wait, client, _, _ = cockpit
    stable_roster(js)
    js("""rosterAnnotationEpoch++;currentAgents=[
        {name:'Atlas',running:true,program:'claude-code',category:'agent',annot:{role:'Release planner'},mail_instance_id:'inst-studio-01',mail_agent_id:101},
        {name:'Beacon',running:true,program:'codex',category:'agent',annot:{role:'Coordinator'},mail_instance_id:'inst-studio-01',mail_agent_id:102},
        {name:'Cipher',running:true,program:'codex',category:'agent',annot:{role:'Local reviewer'}}];
      for(const [i,name] of ['Atlas','Beacon','Cipher'].entries())createPane(name,{paneId:'%'+(970+i),windowId:'@'+(970+i),width:80,height:20});
      setActive('%970');
      document.dispatchEvent(new CustomEvent('oc:agents',{detail:{agents:currentAgents}}));
      OrreryPeerFixture.resetSyntheticState();
      OrreryPeerFixture.setEnabled(true);
      document.querySelector('.mail-filter-summary button').click();""")
    wait("document.querySelectorAll('#mail .mail-request').length>=5")

    # P1-5: Real local Mail from Cipher must NEVER resolve to synthetic Workstation Cipher.
    p1_5 = js("""(() => {
      window.__p15ReaderJumps = [];
      const origJump = jumpToSessionTarget;
      jumpToSessionTarget = function(target, opts){
        window.__p15ReaderJumps.push({ target, reader: Boolean(opts && opts.reader) });
        return origJump.apply(this, arguments);
      };
      document.dispatchEvent(new CustomEvent('oc:mail', { detail: { messages: [
        { id: 801, thread_id: 'local-cipher-801', sender: 'Cipher', recipients: ['Beacon'], subject: 'Local Cipher check', excerpt: 'Plain local body', ts: 2000000200 }
      ] } }));
      const localCard = [...document.querySelectorAll('#mail .mail-request')]
        .find(el => el.querySelector('.mail-subject')?.textContent === 'Local Cipher check');
      const localCipherBtn = [...localCard.querySelectorAll('button.mail-peer')]
        .find(btn => btn.textContent.includes('Cipher'));
      const localInfo = {
        text: localCipherBtn.textContent,
        remoteAttr: localCipherBtn.dataset.peerRemote || '',
        partyKey: localCipherBtn.dataset.partyKey || '',
        hasReaderClass: localCipherBtn.classList.contains('reader-agent-link'),
        aria: localCipherBtn.getAttribute('aria-label') || '',
      };
      localCipherBtn.click();
      const jumpsAfterLocal = window.__p15ReaderJumps.slice();
      const peerPartyAfterLocal = OrreryMail.state().peerParty;

      // The synthetic Cipher card opens the synthetic peer pane, like the
      // left roster, and points Mail at that party instead of local Cipher.
      const syntheticBtn = document.querySelector('#mail button.mail-peer[data-party-key="v1:inst-workstation-02:202"]');
      const syntheticInfo = {
        text: syntheticBtn?.textContent || '',
        remoteAttr: syntheticBtn?.dataset.peerRemote || '',
        partyKey: syntheticBtn?.dataset.partyKey || '',
        hasReaderClass: Boolean(syntheticBtn?.classList.contains('reader-agent-link')),
        aria: syntheticBtn?.getAttribute('aria-label') || '',
      };
      syntheticBtn.click();
      const jumpsAfterSynthetic = window.__p15ReaderJumps.slice();
      const peerPartyAfterSynthetic = OrreryMail.state().peerParty;
      const filterLabelAfterSynthetic = document.querySelector('.mail-clear-filter span')?.textContent || '';
      const remoteTabsAfterSynthetic = [...document.querySelectorAll('.remote-session')].map(el => el.dataset.session);
      document.querySelector('.mail-clear-filter')?.click();
      return {
        localInfo, jumpsAfterLocal, peerPartyAfterLocal,
        syntheticInfo, jumpsAfterSynthetic, peerPartyAfterSynthetic,
        filterLabelAfterSynthetic, remoteTabsAfterSynthetic,
      };
    })()""")
    assert "Workstation" not in p1_5["localInfo"]["text"]
    assert p1_5["localInfo"]["remoteAttr"] == ""
    assert p1_5["localInfo"]["partyKey"] == ""
    assert p1_5["localInfo"]["hasReaderClass"] is True
    assert p1_5["localInfo"]["aria"] == "Open Cipher Reader"
    assert p1_5["jumpsAfterLocal"] == [{"target": "Cipher", "reader": True}]
    assert p1_5["peerPartyAfterLocal"] is None
    assert "Workstation" in p1_5["syntheticInfo"]["text"]
    assert p1_5["syntheticInfo"]["remoteAttr"] == "1"
    assert p1_5["syntheticInfo"]["partyKey"] == "v1:inst-workstation-02:202"
    assert p1_5["syntheticInfo"]["hasReaderClass"] is True
    assert p1_5["syntheticInfo"]["aria"] == "Cipher on Workstation, remote machine. Open pane"
    assert p1_5["jumpsAfterSynthetic"] == [{"target": "Cipher", "reader": True}]
    assert p1_5["peerPartyAfterSynthetic"]["key"] == "v1:inst-workstation-02:202"
    assert p1_5["filterLabelAfterSynthetic"] == "Cipher (Workstation)"
    assert p1_5["remoteTabsAfterSynthetic"] == ["Cipher@workstation"]

    # P2-3 (a): Open Mail filter menu immediately drops synthetic items and closes on cross-tab storage OFF.
    p2_3_storage = js("""(() => {
      OrreryMail.openFilterPanel();
      const beforeOpen = OrreryMail.filterOpen();
      const beforeLabels = [...document.querySelectorAll('#mailFilters button')].map(b => b.textContent);
      localStorage.setItem('oc-settings-peer-preview', '0');
      window.dispatchEvent(new StorageEvent('storage', {
        key: 'oc-settings-peer-preview', oldValue: '1', newValue: '0',
      }));
      const afterOpen = OrreryMail.filterOpen();
      const afterLabels = [...document.querySelectorAll('#mailFilters button')].map(b => b.textContent);
      OrreryMail.openFilterPanel();
      const reopenedLabels = [...document.querySelectorAll('#mailFilters button')].map(b => b.textContent);
      OrreryMail.closeFilterPanel();
      return { beforeOpen, beforeLabels, afterOpen, afterLabels, reopenedLabels };
    })()""")
    assert p2_3_storage["beforeOpen"] is True
    assert any(label.startswith("Pending & Needs attention") for label in p2_3_storage["beforeLabels"])
    assert "Echo" in p2_3_storage["beforeLabels"]
    assert p2_3_storage["afterOpen"] is False
    assert not any(label.startswith("Pending & Needs attention") for label in p2_3_storage["afterLabels"])
    assert "Echo" not in p2_3_storage["afterLabels"]
    assert not any(label.startswith("Pending & Needs attention") for label in p2_3_storage["reopenedLabels"])
    assert "Echo" not in p2_3_storage["reopenedLabels"]

    # P2-3 (b): Open Mail filter menu immediately drops synthetic items and closes on prefs_sync OFF.
    p2_3_prefs = js("""(() => {
      OrreryPeerFixture.setEnabled(true);
      OrreryMail.openFilterPanel();
      const beforeLabels = [...document.querySelectorAll('#mailFilters button')].map(b => b.textContent);
      localStorage.setItem('oc-settings-peer-preview', '0');
      document.dispatchEvent(new CustomEvent('oc:prefs-changed', { detail: { keys: ['oc-settings-peer-preview'] } }));
      document.dispatchEvent(new CustomEvent('oc:peer-preview-changed', { detail: { enabled: false, source: 'prefs_sync' } }));
      const afterOpen = OrreryMail.filterOpen();
      const afterLabels = [...document.querySelectorAll('#mailFilters button')].map(b => b.textContent);
      return { beforeLabels, afterOpen, afterLabels };
    })()""")
    assert any(label.startswith("Pending & Needs attention") for label in p2_3_prefs["beforeLabels"])
    assert "Echo" in p2_3_prefs["beforeLabels"]
    assert p2_3_prefs["afterOpen"] is False
    assert not any(label.startswith("Pending & Needs attention") for label in p2_3_prefs["afterLabels"])
    assert "Echo" not in p2_3_prefs["afterLabels"]


def test_browser_delivery_badges_single_visual_mark_and_single_action_svg(cockpit):
    """Real Cockpit check: attention rows keep one visual mark and one action SVG."""
    js, wait, _, _, _ = cockpit
    stable_roster(js)
    js("""OrreryPeerFixture.resetSyntheticState();
      OrreryPeerFixture.setEnabled(true);
      if(window.OrreryButtonLanguage)window.OrreryButtonLanguage.upgrade();""")
    wait("document.querySelectorAll('#mail .mail-delivery').length>=4")

    card_check = js("""(() => {
      if(window.OrreryButtonLanguage)window.OrreryButtonLanguage.upgrade();
      const badges = [...document.querySelectorAll('#mail .mail-delivery')].map(el => ({
        state: el.getAttribute('data-delivery-state'),
        label: el.querySelector('.mail-delivery-label')?.textContent || '',
        symbolCount: el.querySelectorAll('.mail-delivery-symbol').length,
        iconCount: el.querySelectorAll('.mail-delivery-icon').length,
        markCount: el.querySelectorAll('.mail-delivery-symbol, .mail-delivery-icon').length,
        svgCount: el.querySelectorAll('svg').length,
      }));
      const actions = [...document.querySelectorAll('#mail .mail-peer-action')].map(btn => ({
        action: btn.getAttribute('data-peer-action'),
        iconReady: btn.getAttribute('data-icon-ready'),
        svgCount: btn.querySelectorAll('svg').length,
      }));
      return { badges, actions };
    })()""")

    expected_labels = {
        "Queued",
        "Delivery unknown",
        "Failed",
        "Expired",
    }
    observed_labels = {b["label"] for b in card_check["badges"]}
    assert expected_labels.issubset(observed_labels), observed_labels
    duplicate_symbols = ("\u2715", "?", "\u25F7", "\u2298", "\u2713")
    for badge in card_check["badges"]:
        assert badge["markCount"] == 1, badge
        assert not (badge["symbolCount"] and badge["iconCount"]), badge
        assert badge["svgCount"] <= 1, badge
        assert badge["svgCount"] == badge["iconCount"], badge
        for sym in duplicate_symbols:
            assert sym not in badge["label"], badge

    assert len(card_check["actions"]) >= 3
    for btn in card_check["actions"]:
        assert btn["iconReady"] == "1", btn
        assert btn["svgCount"] == 1, btn

    # Delivered Mail carries no delivery row and no Reply action in the list.
    delivered_row = js("""(() => {
      const card=[...document.querySelectorAll('#mail .mail-request')]
        .find(el => el.querySelector('.mail-subject')?.textContent === 'Verify release build checksums');
      return {hasDelivery: Boolean(card?.querySelector('.mail-delivery')),
        hasAction: Boolean(card?.querySelector('[data-peer-action]')),
        hasReply: Boolean(document.querySelector('#mail [data-peer-action=\"reply\"]'))};
    })()""")
    assert delivered_row == {"hasDelivery": False, "hasAction": False, "hasReply": False}, delivered_row
    assert js("!document.querySelector('#mail [data-peer-action=\"reply\"]')")

    # Open the detail drawer for a delivery_unknown card and verify badge + action buttons inside the drawer too.
    js("""(() => {
      const target = [...document.querySelectorAll('#mail .mail-request')]
        .find(el => el.querySelector('.mail-delivery[data-delivery-state="delivery_unknown"]'));
      target.querySelector('.mail-row-open').click();
    })()""")
    wait("!document.querySelector('.maildrawer').hidden")
    drawer_check = js("""(() => {
      if(window.OrreryButtonLanguage)window.OrreryButtonLanguage.upgrade();
      const drawer = document.querySelector('.maildrawer');
      const badges = [...drawer.querySelectorAll('.mail-delivery')].map(el => ({
        state: el.getAttribute('data-delivery-state'),
        label: el.querySelector('.mail-delivery-label')?.textContent || '',
        symbolCount: el.querySelectorAll('.mail-delivery-symbol').length,
        iconCount: el.querySelectorAll('.mail-delivery-icon').length,
        markCount: el.querySelectorAll('.mail-delivery-symbol, .mail-delivery-icon').length,
        svgCount: el.querySelectorAll('svg').length,
      }));
      const actions = [...drawer.querySelectorAll('.mail-peer-action')].map(btn => ({
        action: btn.getAttribute('data-peer-action'),
        iconReady: btn.getAttribute('data-icon-ready'),
        svgCount: btn.querySelectorAll('svg').length,
      }));
      return { badges, actions };
    })()""")
    assert len(drawer_check["badges"]) >= 1
    for badge in drawer_check["badges"]:
        assert badge["markCount"] == 1, badge
        assert badge["svgCount"] <= 1, badge
        for sym in duplicate_symbols:
            assert sym not in badge["label"], badge
    assert len(drawer_check["actions"]) >= 1
    for btn in drawer_check["actions"]:
        assert btn["iconReady"] == "1", btn
        assert btn["svgCount"] == 1, btn


def test_browser_local_machine_name_matches_graph_for_live_and_empty_cockpit(cockpit):
    """Real Cockpit check: Mail cards, drawer, and groups match the Mini Graph local cloud name."""
    js, wait, _, _, _ = cockpit
    stable_roster(js)

    # Phase 1: zero live agents -> Mini Graph falls back to "Studio" and Mail stays consistent with "Studio".
    js("""rosterAnnotationEpoch++;
      liveRosterAgents=[];
      currentAgents=[];
      renderRoster();
      OrreryPeerFixture.resetSyntheticState();
      OrreryPeerFixture.setEnabled(true);
      document.getElementById('orrery')?.removeAttribute('hidden');""")
    wait("document.querySelectorAll('#orrery .peer-cloud').length===3 && document.querySelectorAll('#mail .mail-request').length>=5")

    empty_state = js("""(() => {
      const localCloud = document.querySelector('#orrery .peer-cloud[data-local="1"]');
      const localMachines = [...document.querySelectorAll('#mail .mail-request .mail-machine-name')].map(el => el.textContent);
      // Open a delivered thread involving a synthetic local party.
      const card = [...document.querySelectorAll('#mail .mail-request')]
        .find(el => el.querySelector('.mail-subject')?.textContent === 'Verify release build checksums');
      card.querySelector('.mail-row-open').click();
      const drawerMachines = [...document.querySelectorAll('.maildrawer .mail-machine-name')].map(el => el.textContent);
      const routeMachines = [...document.querySelectorAll('#mailSelectedRoute .mail-machine-name')].map(el => el.textContent);
      return {
        cloudName: localCloud?.dataset.machineName || '',
        localMachines,
        drawerMachines,
        routeMachines,
      };
    })()""")
    assert empty_state["cloudName"] == "Studio"
    assert "(Studio)" in empty_state["localMachines"]
    assert "(This machine)" not in empty_state["localMachines"]
    assert "(Studio)" in empty_state["drawerMachines"]
    assert "(This machine)" not in empty_state["drawerMachines"]
    assert "(Studio)" in empty_state["routeMachines"]

    # Phase 2: live agents arrive asynchronously while preview and drawer are already open ->
    # Mini Graph switches to "This machine" and Mail drawer, selected route, cards, groups, filter, and reply re-sync.
    js("""rosterAnnotationEpoch++;
      liveRosterAgents=[
        {name:'CoordinatorAlpha',running:true,act_state:'work',program:'claude-code',category:'agent',annot:{role:'Coordinator'}},
        {name:'WorkerBeta',running:true,act_state:'wait',parent_agent:'CoordinatorAlpha',program:'codex',category:'agent',annot:{role:'Worker'}},
        {name:'Atlas',running:true,act_state:'wait',program:'claude-code',category:'agent',annot:{role:'Release planner'}}];
      renderRoster();""")
    wait("document.querySelector('#orrery .peer-cloud[data-local=\"1\"]')?.dataset.machineName==='This machine'")

    live_drawer = js("""(() => {
      const localCloud = document.querySelector('#orrery .peer-cloud[data-local="1"]');
      const drawerText = document.querySelector('.maildrawer')?.textContent || '';
      const drawerMachines = [...document.querySelectorAll('.maildrawer .mail-machine-name')].map(el => el.textContent);
      const routeMachines = [...document.querySelectorAll('#mailSelectedRoute .mail-machine-name')].map(el => el.textContent);
      const localBtn = document.querySelector('.maildrawer button.mail-peer[data-party-key="v1:inst-studio-01:101"]');
      const localAria = localBtn?.getAttribute('aria-label') || '';
      document.querySelector('.maildrawer [data-action="close"]').click();
      return {
        cloudName: localCloud?.dataset.machineName || '',
        drawerText,
        drawerMachines,
        routeMachines,
        localPartyKey: localBtn?.dataset.partyKey || '',
        localAria,
      };
    })()""")
    assert live_drawer["cloudName"] == "This machine"
    assert "(This machine)" in live_drawer["drawerMachines"]
    assert "(Studio)" not in live_drawer["drawerMachines"]
    assert "Studio" not in live_drawer["drawerText"]
    assert "(This machine)" in live_drawer["routeMachines"]
    assert "(Studio)" not in live_drawer["routeMachines"]
    assert live_drawer["localPartyKey"] == "v1:inst-studio-01:101"
    assert "This machine" in live_drawer["localAria"]
    assert "Studio" not in live_drawer["localAria"]

    wait("document.querySelector('.maildrawer').hidden")
    live_cards = js("""(() => {
      const timelineMachines = [...document.querySelectorAll('#mail .mail-request .mail-machine-name')].map(el => el.textContent);
      const timelineText = document.querySelector('#mail .mailcards')?.textContent || '';
      const localCardBtn = document.querySelector('#mail .mail-request button.mail-peer[data-party-key="v1:inst-studio-01:101"]');
      const localCardAria = localCardBtn?.getAttribute('aria-label') || '';
      // Check recipient-grouped mode as well.
      OrreryMail.toggleOrder();
      const groupMachines = [...document.querySelectorAll('#mail .mail-assignee-name .mail-machine-name, #mail .mail-request .mail-machine-name')].map(el => el.textContent);
      const groupText = document.querySelector('#mail .mailcards')?.textContent || '';
      OrreryMail.toggleOrder();
      // Check pair filter summary label.
      document.dispatchEvent(new CustomEvent('oc:filter-mail-pair', {
        detail: { a: 'Atlas', b: 'Atlas', aKey: 'v1:inst-studio-01:101', bKey: 'v1:inst-workstation-02:201' },
      }));
      const filterSummaryText = document.querySelector('.mail-clear-filter span')?.textContent || '';
      document.querySelector('.mail-clear-filter')?.click();
      OrreryPeerFixture.setEnabled(false);
      return {
        timelineMachines,
        timelineText,
        localCardPartyKey: localCardBtn?.dataset.partyKey || '',
        localCardAria,
        groupMachines,
        groupText,
        filterSummaryText,
      };
    })()""")
    assert "(This machine)" in live_cards["timelineMachines"]
    assert "(Studio)" not in live_cards["timelineMachines"]
    assert "Studio" not in live_cards["timelineText"]
    assert "PrivateLab" not in live_cards["timelineText"]
    assert live_cards["localCardPartyKey"] == "v1:inst-studio-01:101"
    assert "This machine" in live_cards["localCardAria"]
    assert "Studio" not in live_cards["localCardAria"]
    assert "(This machine)" in live_cards["groupMachines"]
    assert "(Studio)" not in live_cards["groupMachines"]
    assert "Studio" not in live_cards["groupText"]
    assert "This machine" in live_cards["filterSummaryText"]
    assert "Studio" not in live_cards["filterSummaryText"]


def test_reader_and_mail_recipients_keep_their_labels_and_targets(cockpit):
    js, wait, _, _, _ = cockpit
    stable_roster(js)
    js("""rosterAnnotationEpoch++;
      currentAgents = [{name:'Atlas',running:true,category:'agent',program:'claude-code',
                        mail_instance_id:'inst-studio-01',mail_agent_id:101}];
      localStorage.setItem('oc-term-conversation-enabled','1');
      OrreryPeerFixture.resetSyntheticState();
      OrreryPeerFixture.setEnabled(true);
      document.dispatchEvent(new CustomEvent('oc:agents',{detail:{agents:currentAgents}}));""")
    wait("""document.querySelector('#mail button.mail-peer[data-party-key="v1:inst-studio-01:101"]') &&
            document.querySelector('#mail button.mail-peer[data-party-key="v1:inst-workstation-02:201"]')""")
    result = js("""(async () => {
      await loadCockpitAsset('script','src','conversation_mail.js');
      const reader = document.createElement('article');
      OrreryConversationMail.render({
        ts:'2026-12-09T12:00:00Z',
        mail:[{direction:'sent',recipients:['Atlas','Unknown','Atlas@workstation'],subject:'Fixture'}],
      },reader,{
        name:'Fixture',
        configureAgentButton:(button,name) => {
          button.dataset.delivery='CC';
          OC.configureReaderAgentButton(button,name);
        },
      });
      const localMail=()=>document.querySelector('#mail button.mail-peer[data-party-key="v1:inst-studio-01:101"]');
      const remoteMail=()=>document.querySelector('#mail button.mail-peer[data-party-key="v1:inst-workstation-02:201"]');
      for(const button of [localMail(),remoteMail()])button.dataset.delivery='CC';
      const refresh=()=>document.dispatchEvent(new CustomEvent('oc:agents',{detail:{agents:currentAgents}}));
      refresh();
      const labelWrites=new MutationObserver(()=>{});
      for(const button of [localMail(),remoteMail()]){
        labelWrites.observe(button,{attributes:true,attributeFilter:['title','aria-label']});
      }
      refresh();
      const redundantWrites=labelWrites.takeRecords().length;
      labelWrites.disconnect();

      const calls=[];
      let paneAvailable=true;
      activeSession=()=>null;
      selectAgent=()=>{};
      jumpToSessionTarget=(name,options)=>calls.push([options.reader?'reader':'terminal',name]);
      openRemoteAgentTab=agent=>{calls.push(['pane',agent.party_key]);return paneAvailable;};
      openPeerMailForParty=party=>calls.push(['mail',party.party_key]);
      const inspect=(button,click=true)=>{
        const info={title:button.title,aria:button.getAttribute('aria-label'),disabled:button.disabled};
        if(click)button.click();
        return info;
      };
      const filtered=[];
      document.addEventListener('oc:filter-agent',e=>{if(e.detail?.openMail)filtered.push(e.detail.agent);});
      const readerRecipients=[...reader.querySelectorAll('.conversation-mail-recipients button')];
      const buttons=[
        inspect(readerRecipients[0]),
        inspect(readerRecipients[1],false),
        inspect(readerRecipients[2]),
        inspect(localMail()),
        inspect(remoteMail()),
      ];
      paneAvailable=false;
      remoteMail().click();
      readerRecipients[1].click();
      return {buttons,calls,filtered,redundantWrites};
    })()""")
    assert result["redundantWrites"] == 0
    assert result["filtered"] == ["Unknown"]
    remote_key = "v1:inst-workstation-02:201"
    assert result["buttons"] == [
        {"title": "Open Atlas Reader · CC", "aria": "Open Atlas Reader", "disabled": False},
        {"title": "Unknown · Not running · Open Mail · CC", "aria": "Unknown · Not running · Open Mail", "disabled": False},
        {"title": "Atlas@workstation · Open pane · CC", "aria": "Atlas@workstation · Open pane", "disabled": False},
        {"title": "Atlas on This machine, this machine. Open the reader · CC",
         "aria": "Atlas on This machine, this machine. Open the reader", "disabled": False},
        {"title": "Atlas on Workstation, remote machine. Open pane · CC",
         "aria": "Atlas on Workstation, remote machine. Open pane", "disabled": False},
    ]
    assert result["calls"] == [
        ["reader", "Atlas"], ["pane", remote_key], ["reader", "Atlas"],
        ["pane", remote_key], ["pane", remote_key], ["mail", remote_key],
    ]


@pytest.mark.parametrize("cockpit,route", [
    (False, "cross"), (False, "same"), (False, "local"), ("reply-demo", "fallback"),
    (False, "later"), (False, "boundary"), (False, "duplicate"),
    (False, "replaced"), (False, "removed"),
], indirect=["cockpit"])
def test_live_mail_body(cockpit, route):
    js, wait, *_ = cockpit
    stable_roster(js)
    js("""(() => {
      const route = """ + json.dumps(route) + """;
      const sender = {name:'Alpha', machine_id:'peer-east', isLocal:false};
      const target = {name:'Beta', machine_id:'peer-west', isLocal:route==='local'};
      if(route==='same') sender.machine_id=target.machine_id;
      const recipients = [target];
      if(route==='fallback') recipients.unshift({name:'Gamma',machine_id:'peer-north',isLocal:false});
      const machines = ['east','west','north'].map(slug=>({slug,id:'peer-'+slug,
        name:slug,isLocal:slug==='west'&&target.isLocal}));
      const subject='Release review', ts=Math.floor(Date.now()/1000);
      const row={id:'peer-edge-west-42-Beta',synthetic:false,shareable:true,
        delivery_state:'delivered',resolution_state:'resolved',created_ts:ts,
        sender_party:sender,recipients,subject};
      window.sample={configured:true,machines,agents:[sender,...recipients],messages:[row]};
      window.reads=[]; window.offline=route==='cross';
      const original=window.fetch;
      const body='**Checks passed.** Ready for review.'+(route==='fallback'?' Fixture Person':'');
      const event={key:'chosen',source:route==='same'?'Alpha':'Alpha@EAST',target:'Beta',event_at:route==='later'?ts+120:ts};
      window.fetch=async(url,options)=>{
        const path=String(url);
        if(path.includes('/telemetry/peer-snapshot'))return Response.json(sample);
        if(path==='/telemetry/mail/message?id=42'){
          reads.push(path);return Response.json({message:{id:42,subject,body_md:body}});
        }
        if(!path.includes('/peer-relay/')||!path.includes('/view/m'))return original(url,options);
        reads.push(path);
        if(offline||path.includes('/north/'))return new Response(null,{status:503});
        if(path.includes('/view/mail?')){
          if(route==='boundary')return Response.json({events:[event],next_cursor:'next'});
          if(route==='later')return Response.json({events:[event]});
          return Response.json({events:[{...event,key:'other'},event]});
        }
        if(path.includes('mode=subject'))return new Response(null,{status:404});
        if(path.includes('event=other'))return Response.json({
          event:{...event,key:'other'},subject:route==='duplicate'?subject:'Unrelated',body:'Other body'});
        if(route==='replaced'||route==='removed')await new Promise(resolve=>window.finishRead=resolve);
        return Response.json({event,subject,body,body_truncated:route==='same'});
      };
      OrreryPeerFixture.setEnabled(true);
      OrreryPeerFixture.setLiveSnapshot(sample);
      window.openSample=()=>document.querySelector('.mail-request').click();
      window.closeSample=()=>document.querySelector('.maildrawer [data-action=close]').click();
    })()""")
    wait("document.querySelector('.mail-subject')?.textContent==='Release review'")
    assert js("reads.length") == 0
    js("openSample()")
    if route in ("later", "boundary", "duplicate"):
        expected = {"later": 2, "boundary": 1, "duplicate": 3}[route]
        wait(f"reads.length>={expected}")
        assert js("reads.length") == expected
        assert js("document.querySelector('.drawer-body').textContent.includes('Delivered')")
        assert not js("document.querySelector('.mail-md').textContent")
        return
    if route in ("replaced", "removed"):
        wait("typeof window.finishRead==='function'")
        if route == "removed":
            js("sample.messages=[]")
        else:
            js("sample.messages[0].recipients[0].party_key='v1:west:99'")
        js("OrreryPeerFixture.setLiveSnapshot(sample);finishRead()")
        if route == "removed":
            wait("document.querySelector('.maildrawer').hidden")
        else:
            assert not js("document.querySelector('.mail-md').textContent")
            js("closeSample();openSample()")
            wait("reads.length===6")
        return
    if route == "cross":
        wait("reads.length===1&&document.querySelector('.drawer-body').textContent.includes('Delivered')")
        assert not js("document.querySelector('.mail-md').textContent")
        js("closeSample();offline=false;openSample()")
    wait("document.querySelector('.mail-md strong')?.textContent==='Checks passed.'")
    reads = js("reads")
    if route == "local":
        assert reads == ["/telemetry/mail/message?id=42"]
    else:
        sender = "Alpha" if route == "same" else "Alpha%40east"
        assert reads[-3] == f"/telemetry/peer-relay/west/view/mail?window=day&a={sender}&b=Beta&direction=forward"
        assert reads[-2].endswith("event=other")
        assert reads[-1].endswith("event=chosen")
    if route == "same":
        assert js("document.querySelector('.drawer-body').textContent.includes('Message truncated.')")
    if route == "fallback":
        assert "/north/" in reads[0]
        wait("OrreryDemo.on&&!document.querySelector('.mail-md').textContent.includes('Fixture Person')")
    js("sample.messages[0].last_checked_at=123;OrreryPeerFixture.setLiveSnapshot(sample)")
    assert js("document.querySelector('.mail-md').textContent.includes('Checks passed.')")
    js("closeSample();openSample()")
    wait("document.querySelector('.mail-md strong')?.textContent==='Checks passed.'")
    assert js("reads") == reads
