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
const OrreryIcons = {markup: name => '<svg data-icon="' + name + '"></svg>'};
const confirmingPeers = new Set();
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
    hasIcon: chip.includes('data-icon="' + info.icon + '"'),
    hasSymbol: chip.includes('mail-delivery-symbol'),
    hasPattern: chip.includes('data-delivery-pattern="' + info.badge_pattern + '"'),
  };
}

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
const reply = peerReplyParty(firstRaw);
const secondRaw = visible.messages.find(message => message.id === 'syn-mail-02');
const inboundReply = peerReplyParty(secondRaw);
out.conversion = {
  key: first.key,
  thread: first.thread,
  senderParty: first.senderParty.party_key,
  recipientParty: first.recipients[0].party_key,
  bodyPresent: typeof first.body_md === 'string' && first.body_md.length > 0,
  reply: reply && {
    name: reply.name,
    machine: reply.machine_name,
    thread: reply.thread_key && reply.thread_key.origin_thread_id,
    replyTo: reply.reply_to,
  },
  inboundReply: inboundReply && {
    name: inboundReply.name,
    machine: inboundReply.machine_name,
    thread: inboundReply.thread_key && inboundReply.thread_key.origin_thread_id,
    replyTo: inboundReply.reply_to,
  },
};
out.helperNulls = {
  statusOnLocal: peerStatusInfo({peer: null}),
  visibleOnNull: peerVisibleMessages(null),
  attentionOnNull: peerAttentionMessages(null),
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


def test_delivery_states_are_symbol_icon_pattern_label_and_aria(rendered):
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
        assert item["hasIcon"] and item["hasSymbol"] and item["hasPattern"], item
        assert label in item["aria"]
        if item["closed"]:
            assert "REF-0007" in item["chip"]
            assert "Delivery unknown (closed)" in item["chip"]
        else:
            assert symbol in item["chip"]

    codes = {item["code"] for item in rendered["status"].values()}
    assert codes == {"queued", "delivery_unknown", "failed", "expired", "delivered"}
    assert rendered["status"]["syn-mail-07"]["closed"] is True


def test_only_the_state_specific_icon_actions_are_offered(rendered):
    assert rendered["actions"]["syn-mail-05"]["ids"] == []          # queued: no resend
    assert rendered["actions"]["syn-mail-06"]["ids"] == ["check_receipt", "close_incident"]
    assert rendered["actions"]["syn-mail-07"]["ids"] == []          # closed: reference only
    assert rendered["actions"]["syn-mail-08"]["ids"] == ["new_delivery_confirm"]
    assert rendered["actions"]["syn-mail-09"]["ids"] == ["new_delivery_confirm"]
    assert rendered["actions"]["syn-mail-01"]["ids"] == ["reply"]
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
        "syn-mail-05", "syn-mail-06", "syn-mail-08", "syn-mail-09",
    ]
    assert rendered["attentionKeys"] == [
        "peer:syn-mail-05", "peer:syn-mail-06", "peer:syn-mail-08", "peer:syn-mail-09",
    ]
    assert "syn-mail-07" not in rendered["attentionIds"]
    assert "syn-mail-01" not in rendered["attentionIds"]
    assert "syn-mail-02" not in rendered["attentionIds"]


def test_non_shareable_mail_never_reaches_the_visible_model(rendered):
    assert "syn-mail-10" not in rendered["visibleIds"]
    assert rendered["private"]["visibleLeak"] == 0
    assert rendered["private"]["converted"] is None
    assert "VaultWatcher" not in rendered["private"]["names"]


def test_remote_parties_keep_glyph_machine_name_and_unique_group_key(rendered):
    labels = rendered["atlasLabels"]
    assert len(labels) == 2
    machines = {label["machineName"] for label in labels}
    assert machines == {"Studio", "Workstation"}
    glyphs = {label["glyph"] for label in labels}
    assert glyphs == {"◆", "▲"}
    for label in labels:
        assert label["machineName"] in label["display"]
        assert label["glyph"] in label["display"]
        assert label["machineName"] in label["aria"]
        assert label["machineName"] in label["text"]
    assert len(set(rendered["atlasGroupKeys"])) == 2
    assert all(key.startswith("party:") for key in rendered["atlasGroupKeys"])


def test_fixture_mail_conversion_keeps_typed_parties_thread_and_reply_target(rendered):
    conversion = rendered["conversion"]
    assert conversion["key"] == "peer:syn-mail-01"
    assert conversion["thread"] == "inst-studio-01:thr-atlas-sync"
    assert conversion["senderParty"] == "v1:inst-studio-01:101"
    assert conversion["recipientParty"] == "v1:inst-workstation-02:201"
    assert conversion["bodyPresent"] is True
    reply = conversion["reply"]
    assert reply["name"] == "Atlas"
    assert reply["machine"] == "Workstation"
    assert reply["thread"] == "thr-atlas-sync"
    assert reply["replyTo"] == "syn-mail-01"
    inbound = conversion["inboundReply"]
    assert inbound["name"] == "Atlas"
    assert inbound["machine"] == "Workstation"
    assert inbound["thread"] == "thr-atlas-sync"
    assert inbound["replyTo"] == "syn-mail-02"
    assert rendered["helperNulls"] == {
        "statusOnLocal": None, "visibleOnNull": [], "attentionOnNull": [],
    }


def test_static_wiring_for_cards_drawer_filter_and_open_mail_event():
    source = MAIL.read_text(encoding="utf-8")
    required = [
        "visibleSnapshot()",
        "deliveryStatusInfo",
        "needsAttention",
        "applySyntheticAction",
        "composeMailToParty",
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
        "reply",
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
