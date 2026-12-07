"""Contract tests for the synthetic multi-machine UI preview module and hooks.

Verifies:
- Machine, remote agent, and remote Mail schemas and typed party keys.
- Same-name recipient disambiguation (short and long names across machines).
- Remote agent action restriction (open/send Mail only; no local controls).
- All five delivery states, unknown-delivery transition rules, and graph counting.
- Privacy filtering of non-shareable machines from visible lists and counts.
- Strict scoping: disabled by default and never leaked into standard Demo mode.
- Cockpit hook wiring, preference sync keys, and static asset registration.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

BRIDGE = Path(__file__).resolve().parents[1]
FIXTURE = BRIDGE / "peer_fixture.js"
PEER_AGENTS = BRIDGE / "peer_agents.js"
COCKPIT = BRIDGE / "cockpit.html"
PREFS_SYNC = BRIDGE / "prefs_sync.js"
NODE = shutil.which("node")

sys.path.insert(0, str(BRIDGE))
import orrery_backend as ob  # noqa: E402


def run_node(script: str):
    if not NODE:
        pytest.skip("node is not installed")
    full = "const F = require(" + json.dumps(str(FIXTURE)) + ");\n" + script
    result = subprocess.run([NODE, "-e", full], text=True, capture_output=True, timeout=20)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def test_disabled_by_default_and_never_leaks_into_standard_demo():
    data = run_node(
        """
        const emptyStore = { getItem: () => null, setItem() {}, removeItem() {} };
        const enabledStore = {
          getItem: k => (k === F.STORAGE_KEYS.enabled ? '1' : null),
          setItem() {},
          removeItem() {},
        };
        global.OrreryDemo = { on: true };
        const out = {
          defaultEnabled: F.isEnabled({ storage: emptyStore, search: '' }),
          defaultSnap: F.visibleSnapshot({ storage: emptyStore, search: '' }),
          demoEnabled: F.isEnabled({ storage: emptyStore, search: '?demo=1' }),
          demoSnap: F.visibleSnapshot({ storage: emptyStore, search: '?demo=1' }),
          demoAction: F.applySyntheticAction('check_receipt', { id: 'syn-mail-06' }, { storage: emptyStore, search: '?demo=1' }),
          overrideOff: F.isEnabled({ storage: enabledStore, search: '?demo=1&peer_preview=0' }),
          explicitQueryOn: F.isEnabled({ storage: emptyStore, search: '?peer_preview=1' }),
          explicitToggleOn: F.isEnabled({ storage: enabledStore, search: '' }),
        };
        console.log(JSON.stringify(out));
        """
    )
    assert data["defaultEnabled"] is False
    assert data["defaultSnap"] is None
    assert data["demoEnabled"] is False
    assert data["demoSnap"] is None
    assert data["demoAction"] == {"ok": False, "reason": "preview_disabled"}
    assert data["overrideOff"] is False
    assert data["explicitQueryOn"] is True
    assert data["explicitToggleOn"] is True


def test_schema_machines_agents_messages_and_non_shareable_privacy():
    data = run_node(
        """
        const vis = F.visibleSnapshot({ enabled: true });
        const raw = F.rawFixture({ includeHidden: true });
        vis.machines[0].name = 'MUTATED';
        const visAgain = F.visibleSnapshot({ enabled: true });
        console.log(JSON.stringify({
          version: vis.version,
          synthetic: vis.synthetic,
          visMachines: vis.machines.map(m => ({ id: m.id, name: m.name, glyph: m.glyph, isLocal: m.isLocal, shareable: m.shareable })),
          visAgainFirstMachine: visAgain.machines[0].name,
          rawMachineIds: raw.machines.map(m => m.id),
          visAgentKeys: vis.agents.map(a => a.party_key),
          rawAgentNames: raw.agents.map(a => a.name),
          visMessageIds: vis.messages.map(m => m.id),
          rawMessageIds: raw.messages.map(m => m.id),
          summary: vis.summary,
        }));
        """
    )
    assert data["version"] == 1
    assert data["synthetic"] is True
    assert data["visAgainFirstMachine"] == "Studio"  # deep-cloned snapshot
    vis_ids = [m["id"] for m in data["visMachines"]]
    assert "inst-privatelab-04" in data["rawMachineIds"]
    assert "inst-privatelab-04" not in vis_ids
    assert all(m["shareable"] is True for m in data["visMachines"])
    assert len({m["glyph"] for m in data["visMachines"]}) == len(data["visMachines"])
    assert "VaultWatcher" in data["rawAgentNames"]
    assert all("privatelab" not in k for k in data["visAgentKeys"])
    assert "syn-mail-10" in data["rawMessageIds"]
    assert "syn-mail-10" not in data["visMessageIds"]
    assert data["summary"]["machineCount"] == 3
    assert data["summary"]["remoteMachineCount"] == 2
    assert data["summary"]["agentCount"] == 8


def test_same_name_disambiguation_and_remote_action_restrictions():
    data = run_node(
        """
        const vis = F.visibleSnapshot({ enabled: true });
        const localAtlas = vis.agents.find(a => a.name === 'Atlas' && a.isLocal);
        const remoteAtlas = vis.agents.find(a => a.name === 'Atlas' && !a.isLocal);
        const localHorizon = vis.agents.find(a => a.name === 'HorizonPlannerAlpha' && a.isLocal);
        const remoteHorizon = vis.agents.find(a => a.name === 'HorizonPlannerAlpha' && !a.isLocal);
        const beacon = vis.agents.find(a => a.name === 'Beacon');
        console.log(JSON.stringify({
          sameAtlas: F.sameParty(localAtlas, remoteAtlas),
          sameAtlasSelf: F.sameParty(remoteAtlas, remoteAtlas.party),
          atlasCollision: F.hasNameCollision('Atlas', vis.agents),
          horizonCollision: F.hasNameCollision('HorizonPlannerAlpha', vis.agents),
          beaconCollision: F.hasNameCollision('Beacon', vis.agents),
          localAtlasLabel: F.formatRecipientLabel(localAtlas, { agents: vis.agents }),
          remoteAtlasLabel: F.formatRecipientLabel(remoteAtlas, { agents: vis.agents }),
          localHorizonLabel: F.formatRecipientLabel(localHorizon, { agents: vis.agents }),
          remoteHorizonLabel: F.formatRecipientLabel(remoteHorizon, { agents: vis.agents }),
          beaconOnCollision: F.formatRecipientLabel(beacon, { agents: vis.agents, localBadge: 'on-collision' }),
          beaconAlways: F.formatRecipientLabel(beacon, { agents: vis.agents, localBadge: 'always' }),
          remoteAllowed: F.ALLOWED_REMOTE_AGENT_ACTIONS.map(act => [act, F.isActionAllowedForAgent(remoteAtlas, act)]),
          remoteForbidden: F.FORBIDDEN_REMOTE_AGENT_ACTIONS.map(act => [act, F.isActionAllowedForAgent(remoteAtlas, act)]),
          localTerminalAllowed: F.isActionAllowedForAgent(localAtlas, 'terminal'),
        }));
        """
    )
    assert data["sameAtlas"] is False
    assert data["sameAtlasSelf"] is True
    assert data["atlasCollision"] is True
    assert data["horizonCollision"] is True
    assert data["beaconCollision"] is False
    assert data["localAtlasLabel"]["showMachine"] is True
    assert data["localAtlasLabel"]["machineName"] == "Studio"
    assert "Studio" in data["localAtlasLabel"]["ariaLabel"]
    assert data["remoteAtlasLabel"]["showMachine"] is True
    assert data["remoteAtlasLabel"]["machineName"] == "Workstation"
    assert data["remoteAtlasLabel"]["qualified"] == "Atlas@workstation"
    assert "Workstation" in data["remoteAtlasLabel"]["ariaLabel"]
    assert data["localHorizonLabel"]["showMachine"] is True
    assert data["remoteHorizonLabel"]["showMachine"] is True
    assert data["beaconOnCollision"]["showMachine"] is False
    assert data["beaconAlways"]["showMachine"] is True
    assert all(allowed for _, allowed in data["remoteAllowed"])
    assert all(not allowed for _, allowed in data["remoteForbidden"])
    assert data["localTerminalAllowed"] is True


def test_five_delivery_states_transitions_graph_and_attention_counts():
    data = run_node(
        """
        const vis = F.visibleSnapshot({ enabled: true });
        const byState = {};
        for (const msg of vis.messages) {
          byState[msg.delivery_state] = (byState[msg.delivery_state] || 0) + 1;
        }
        const infos = Object.fromEntries(vis.messages.map(m => [m.id, F.deliveryStatusInfo(m)]));
        const transitions = {
          unknownNotObserved: F.canTransitionDelivery('delivery_unknown', 'query_not_observed'),
          unknownExpired: F.canTransitionDelivery('delivery_unknown', 'query_expired'),
          unknownRevoked: F.canTransitionDelivery('delivery_unknown', 'peer_revoked'),
          unknownClose: F.canTransitionDelivery('delivery_unknown', 'operator_close'),
          unknownReceipt: F.canTransitionDelivery('delivery_unknown', 'receipt_verified'),
          unknownBadFail: F.canTransitionDelivery('delivery_unknown', 'unattempted_failed'),
          queuedAttempt: F.canTransitionDelivery('queued', 'attempt_started'),
          queuedFail: F.canTransitionDelivery('queued', 'unattempted_failed'),
          queuedExpire: F.canTransitionDelivery('queued', 'unattempted_expired'),
          failedImmutable: F.canTransitionDelivery('failed', 'receipt_verified'),
        };
        const stateVisuals = Object.values(F.DELIVERY_STATES).map(s => ({
          code: s.code, label: s.label, symbol: s.symbol, icon: s.icon, pattern: s.badge_pattern
        }));
        const graphCount = vis.messages.filter(F.countsInGraph).length;
        const attentionIds = vis.messages.filter(F.needsAttention).map(m => m.id);
        console.log(JSON.stringify({ byState, infos, transitions, stateVisuals, graphCount, attentionIds, summary: vis.summary }));
        """
    )
    assert set(data["byState"].keys()) == {"queued", "delivery_unknown", "failed", "expired", "delivered"}
    # Non-color-only differentiation: every state has its own distinct symbol and label.
    assert len({s["symbol"] for s in data["stateVisuals"]}) == 5
    assert len({s["label"] for s in data["stateVisuals"]}) == 5
    assert len({s["pattern"] for s in data["stateVisuals"]}) == 5

    # Queued has no manual resend action and does not count in Graph.
    assert data["infos"]["syn-mail-05"]["allowedActions"] == []
    assert data["infos"]["syn-mail-05"]["countsInGraph"] is False
    assert data["infos"]["syn-mail-05"]["inAttention"] is True

    # Delivery unknown (open) vs (closed).
    assert data["infos"]["syn-mail-06"]["allowedActions"] == ["check_receipt", "close_incident"]
    assert data["infos"]["syn-mail-06"]["inAttention"] is True
    assert data["infos"]["syn-mail-06"]["countsInGraph"] is False
    assert data["infos"]["syn-mail-07"]["label"] == "Delivery unknown (closed)"
    assert data["infos"]["syn-mail-07"]["inAttention"] is False
    assert data["infos"]["syn-mail-07"]["referenceId"] == "REF-0007"

    # Failed / Expired with unattempted_proven open new-delivery confirmation only.
    assert data["infos"]["syn-mail-08"]["allowedActions"] == ["new_delivery_confirm"]
    assert data["infos"]["syn-mail-09"]["allowedActions"] == ["new_delivery_confirm"]
    assert data["infos"]["syn-mail-08"]["countsInGraph"] is False
    assert data["infos"]["syn-mail-09"]["countsInGraph"] is False

    # Only shareable delivered messages count toward Graph.
    assert data["graphCount"] == 4
    assert "syn-mail-07" not in data["attentionIds"]
    assert data["attentionIds"] == ["syn-mail-05", "syn-mail-06", "syn-mail-08", "syn-mail-09", "syn-mail-11"]
    assert data["summary"]["attentionCount"] == 5
    assert data["summary"]["unknownOpenCount"] == 1
    assert data["summary"]["unknownClosedCount"] == 1

    # State transitions enforce unknown-delivery persistence.
    assert data["transitions"]["unknownNotObserved"]["nextState"] == "delivery_unknown"
    assert data["transitions"]["unknownExpired"]["nextState"] == "delivery_unknown"
    assert data["transitions"]["unknownRevoked"]["nextState"] == "delivery_unknown"
    assert data["transitions"]["unknownClose"] == {"allowed": True, "nextState": "delivery_unknown", "resolutionState": "closed"}
    assert data["transitions"]["unknownReceipt"] == {"allowed": True, "nextState": "delivered", "resolutionState": "resolved"}
    assert data["transitions"]["unknownBadFail"]["allowed"] is False
    assert data["transitions"]["queuedAttempt"]["nextState"] == "delivery_unknown"
    assert data["transitions"]["queuedFail"]["nextState"] == "failed"
    assert data["transitions"]["queuedExpire"]["nextState"] == "expired"
    assert data["transitions"]["failedImmutable"]["allowed"] is False


def test_synthetic_in_memory_actions_and_draft_guards():
    data = run_node(
        """
        F.resetSyntheticState();
        const opts = { enabled: true };
        const vis = F.visibleSnapshot(opts);
        const remoteAtlas = vis.agents.find(a => a.name === 'Atlas' && !a.isLocal);
        const pendingDelta = vis.agents.find(a => a.name === 'Delta');
        const expiredHorizon = vis.agents.find(a => a.name === 'HorizonPlannerAlpha' && !a.isLocal);

        const checkReadOnly = F.applySyntheticAction('check_receipt', { id: 'syn-mail-06' }, opts);
        const closeUnknown = F.applySyntheticAction('close_incident', { id: 'syn-mail-06', reason: 'Verified offline' }, opts);
        const resendNeedsConfirm = F.applySyntheticAction('new_delivery_confirm', { recipient: remoteAtlas, text: 'Retry text' }, opts);
        const sendWithAttachment = F.applySyntheticAction('send_draft', { recipient: remoteAtlas, text: 'Hi', attachments: ['a.png'] }, opts);
        const sendPending = F.applySyntheticAction('send_draft', { recipient: pendingDelta, text: 'Hi' }, opts);
        const sendExpired = F.applySyntheticAction('send_draft', { recipient: expiredHorizon, text: 'Hi' }, opts);
        const sendConfirmed = F.applySyntheticAction('send_draft', { recipient: remoteAtlas, text: 'Confirmed synthetic note' }, opts);
        const btn = F.iconButtonAttrs({ action: 'check_receipt', label: 'Check receipt', description: 'Read-only status query', icon: 'search' });
        F.resetSyntheticState();
        console.log(JSON.stringify({
          checkReadOnly: { ok: checkReadOnly.ok, readOnly: checkReadOnly.readOnly, state: checkReadOnly.message.delivery_state },
          closeUnknown: { ok: closeUnknown.ok, state: closeUnknown.message.delivery_state, res: closeUnknown.message.resolution_state },
          resendNeedsConfirm,
          sendWithAttachment,
          sendPending,
          sendExpired,
          sendConfirmed: { ok: sendConfirmed.ok, state: sendConfirmed.message.delivery_state, ref: sendConfirmed.message.reference_id },
          btn,
        }));
        """
    )
    assert data["checkReadOnly"] == {"ok": True, "readOnly": True, "state": "delivery_unknown"}
    assert data["closeUnknown"] == {"ok": True, "state": "delivery_unknown", "res": "closed"}
    assert data["resendNeedsConfirm"] == {"ok": False, "reason": "confirmation_required"}
    assert data["sendWithAttachment"] == {"ok": False, "reason": "attachments_unsupported_for_remote", "keepDraft": True}
    assert data["sendPending"] == {"ok": False, "reason": "address_confirmation_pending", "keepDraft": True}
    assert data["sendExpired"] == {"ok": False, "reason": "address_confirmation_expired", "keepDraft": True}
    assert data["sendConfirmed"]["ok"] is True
    assert data["sendConfirmed"]["state"] == "queued"
    assert data["btn"]["title"] == "Check receipt"
    assert "Read-only status query" in data["btn"]["aria-label"]
    assert data["btn"]["data-touch-hint"] == "Read-only status query"


def test_counts_in_graph_excludes_missing_shareable_and_reply_preserves_context():
    data = run_node(
        """
        F.resetSyntheticState();
        const opts = { enabled: true };
        const vis = F.visibleSnapshot(opts);
        const cipher = vis.agents.find(a => a.name === 'Cipher');
        const beacon = vis.agents.find(a => a.name === 'Beacon');
        const syn03 = vis.messages.find(m => m.id === 'syn-mail-03');
        const syn11 = vis.messages.find(m => m.id === 'syn-mail-11');

        const missingShareable = { id: 'x1', delivery_state: 'delivered' };
        const nullShareable = { id: 'x2', delivery_state: 'delivered', shareable: null };
        const trueShareable = { id: 'x3', delivery_state: 'delivered', shareable: true };

        const reply = F.applySyntheticAction('send_draft', {
          recipient: cipher,
          text: 'Parser boundary fix verified.',
          thread_key: syn03.thread_key,
          reply_to: syn03.id,
          subject: 'Re: ' + syn03.subject,
          sender_party: beacon,
        }, opts);

        const resendOk = F.applySyntheticAction('new_delivery_confirm', {
          confirmed: true,
          recipient: syn11.recipients[0].party,
          recipientKey: syn11.recipients[0].party_key,
          sender_party: syn11.sender_party,
          subject: syn11.subject,
          body_md: syn11.body_md,
          thread_key: syn11.thread_key,
        }, opts);

        F.resetSyntheticState();
        console.log(JSON.stringify({
          missingShareable: F.countsInGraph(missingShareable),
          nullShareable: F.countsInGraph(nullShareable),
          trueShareable: F.countsInGraph(trueShareable),
          reply: reply.ok ? {
            sender: reply.message.sender,
            senderKey: reply.message.sender_party.party_key,
            recipientKey: reply.message.recipients[0].party_key,
            threadId: reply.message.thread_key.origin_thread_id,
            replyTo: reply.message.reply_to,
            subject: reply.message.subject,
            state: reply.message.delivery_state,
          } : reply,
          resendOk: resendOk.ok ? {
            id: resendOk.message.id,
            ref: resendOk.message.reference_id,
            origRef: syn11.reference_id,
            sender: resendOk.message.sender,
            threadId: resendOk.message.thread_key.origin_thread_id,
            state: resendOk.message.delivery_state,
          } : resendOk,
        }));
        """
    )
    assert data["missingShareable"] is False
    assert data["nullShareable"] is False
    assert data["trueShareable"] is True
    assert data["reply"] == {
        "sender": "Beacon",
        "senderKey": "v1:inst-studio-01:102",
        "recipientKey": "v1:inst-workstation-02:202",
        "threadId": "thr-review-cipher",
        "replyTo": "syn-mail-03",
        "subject": "Re: Review parser boundary cases",
        "state": "queued",
    }
    assert data["resendOk"]["state"] == "queued"
    assert data["resendOk"]["ref"] != data["resendOk"]["origRef"]
    assert data["resendOk"]["sender"] == "Beacon"
    assert data["resendOk"]["threadId"] == "thr-failed-cipher"


def test_cockpit_hooks_prefs_sync_and_static_asset_registration():
    html = COCKPIT.read_text(encoding="utf-8")
    assert '<script src="peer_fixture.js"></script>' in html
    assert '<script src="peer_agents.js"></script>' in html
    assert '<div id="peerPreviewSettings"></div>' in html
    assert "registerAgentsRenderer:" in html
    assert "getPeerFixture:()=>window.OrreryPeerFixture||null" in html
    assert "openMailForParty:" in html
    assert "composeMailToParty:" in html
    assert "/peer_fixture.js" in ob.PUBLIC_FILES
    assert "/peer_agents.js" in ob.PUBLIC_FILES
    assert PEER_AGENTS.is_file()

    keys = run_node("console.log(JSON.stringify(Object.values(F.STORAGE_KEYS)));")
    prefs_sync = PREFS_SYNC.read_text(encoding="utf-8")
    sync_re = re.search(r"var SYNC_RE=(/.*?/);", prefs_sync)
    assert sync_re, "SYNC_RE not found in prefs_sync.js"
    for key in keys:
        assert ob.prefs_key_ok(key), key
        assert key.startswith("oc-settings-peer-"), key


def test_peer_preview_settings_help_copy_is_clear_for_live_and_demo():
    source = FIXTURE.read_text(encoding="utf-8")
    expected = "Off by default. Uses live peer rosters when Peer Mail is configured."
    assert "Off in standard live and Demo sessions." not in source
    assert "Shows synthetic agents only; nothing is sent to other machines." not in source
    assert expected in source
    data = run_node(
        """
        class FakeEl {
          constructor(tag) {
            this.tagName = tag;
            this.className = '';
            this.textContent = '';
            this.children = [];
            this.attrs = {};
            this.hidden = false;
            this.disabled = false;
            this.checked = false;
            this.value = '';
            this.isConnected = true;
            this.ownerDocument = doc;
          }
          setAttribute(k, v) { this.attrs[k] = String(v); }
          addEventListener() {}
          append(...nodes) { this.children.push(...nodes); }
          replaceChildren(...nodes) { this.children = [...nodes]; }
          findAll(pred) {
            const out = pred(this) ? [this] : [];
            for (const c of this.children) {
              if (c && typeof c.findAll === 'function') out.push(...c.findAll(pred));
            }
            return out;
          }
        }
        const doc = {
          createElement: tag => new FakeEl(tag),
          addEventListener() {},
          removeEventListener() {},
          dispatchEvent() {},
        };
        const desktopHost = new FakeEl('div');
        F.mountSettingsControls(desktopHost);
        const phoneHost = new FakeEl('div');
        F.mountPhoneToggle(phoneHost);
        const firstDesktopHelp = desktopHost.children[0].findAll(n => n.className === 'settings-help')[0].textContent;
        const phoneHelp = phoneHost.children[0].findAll(n => n.className === 'settings-help')[0].textContent;
        console.log(JSON.stringify({
          hostAttr: desktopHost.attrs['data-settings-rows-host'],
          firstDesktopHelp,
          phoneHelp,
        }));
        """
    )
    assert data["hostAttr"] == "peer-preview"
    assert expected in data["firstDesktopHelp"]
    assert "Off in standard live and Demo sessions." not in data["firstDesktopHelp"]
    assert "Off in standard live and Demo sessions." not in data["phoneHelp"]
