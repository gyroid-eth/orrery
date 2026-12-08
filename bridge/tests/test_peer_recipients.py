"""Contract tests for the composer's multi-machine recipient picker.

Covers the typed party-key identity used by the synthetic peer preview, the
same-name disambiguation required before selection (P1-2), stale/pending
address markers, the remote send guard, and the desktop/phone chip layout.
All data is synthetic; no live delivery or peer transport is involved.
"""
from __future__ import annotations

import base64
import json
import os
import shutil
import subprocess
import time
from pathlib import Path

import pytest

BRIDGE = Path(__file__).resolve().parents[1]
MODULE = BRIDGE / "prompt_recipients.js"
FIXTURE = BRIDGE / "peer_fixture.js"
COCKPIT = BRIDGE / "cockpit.html"
NODE = shutil.which("node")

from test_conversation_review_regressions import cockpit, stable_roster  # noqa: E402


def run_node(script: str):
    """Run a script with window aliased to the Node global and the fixture loaded."""
    if not NODE:
        pytest.skip("node is not installed")
    prelude = (
        "globalThis.window=globalThis;\n"
        "globalThis.localStorage={_d:{},getItem(k){return this._d[k]??null;},"
        "setItem(k,v){this._d[k]=String(v);},removeItem(k){delete this._d[k];}};\n"
        f"require({json.dumps(str(FIXTURE))});\n"
        f"require({json.dumps(str(MODULE))});\n"
    )
    result = subprocess.run([NODE, "-e", prelude + script], text=True, capture_output=True, timeout=30)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def test_module_is_wired_to_the_peer_fixture_without_changing_the_local_path():
    source = MODULE.read_text(encoding="utf-8")
    html = COCKPIT.read_text(encoding="utf-8")
    assert "getPeerFixture:()=>window.OrreryPeerFixture||null" in html
    assert "getPeerFixture" in source
    assert "hasRemote" in source and "selectedParties" in source and "setParty" in source
    assert "oc:peer-send-draft" in source
    assert "recipientNotices" in source and "peerSendRefusal" in source
    # The remove control stays icon-only, with a name for assistive technology.
    assert "remove.textContent='\\u00d7'" in source
    assert "remove.setAttribute('aria-label',remove.title)" in source


def test_disabled_preview_returns_only_the_original_local_agents():
    data = run_node(
        """
        const R=window.OrreryPromptRecipients;
        const locals=[{name:'Atlas',role:'Release planner'},{name:'Beacon',role:'Coordinator'}];
        const candidates=R.buildCandidates(locals,window.OrreryPeerFixture);
        console.log(JSON.stringify({
          sameLength:candidates.length===locals.length,
          sameObjects:candidates.every((agent,i)=>agent===locals[i]),
          enabled:window.OrreryPeerFixture.isEnabled(),
          hasRemote:typeof R.mount==='function',
        }));
        """
    )
    assert data == {"sameLength": True, "sameObjects": True, "enabled": False, "hasRemote": True}


def test_candidates_use_typed_party_keys_filter_private_machines_and_disambiguate_locals():
    data = run_node(
        """
        const F=window.OrreryPeerFixture,R=window.OrreryPromptRecipients;
        F.setEnabled(true);
        const locals=[
          {name:'Atlas',running:true,role:'Release planner',mail_instance_id:'inst-studio-01',mail_agent_id:101},
          {name:'Beacon',running:true,role:'Coordinator',mail_instance_id:'inst-studio-01',mail_agent_id:102},
          {name:'HorizonPlannerAlpha',running:true,role:'Long-horizon scheduler',mail_instance_id:'inst-studio-01',mail_agent_id:103},
        ];
        const c=R.buildCandidates(locals,F);
        const atlas=c.filter(agent=>agent.name==='Atlas');
        const horizon=c.filter(agent=>agent.name==='HorizonPlannerAlpha');
        const out={
          count:c.length,
          keys:c.map(agent=>agent.party_key),
          names:c.map(agent=>agent.name),
          machines:c.map(agent=>agent.machine_name),
          privateLeaked:c.some(agent=>agent.name==='VaultWatcher'||agent.machine_name==='PrivateLab'),
          atlas:atlas.map(agent=>({key:agent.party_key,local:agent.isLocal,glyph:agent.machine_glyph,
            machine:agent.machine_name,show:agent.recipientLabel.showMachine,display:agent.recipientLabel.display})),
          horizon:horizon.map(agent=>({key:agent.party_key,local:agent.isLocal,glyph:agent.machine_glyph,
            machine:agent.machine_name,show:agent.recipientLabel.showMachine,display:agent.recipientLabel.display})),
          beacon: c.filter(agent=>agent.name==='Beacon').map(agent=>agent.recipientLabel.showMachine),
          readyForComposer:c.map(agent=>({party_key:agent.party_key,party:agent.party,name:agent.name,
            machine_name:agent.machine_name,isLocal:agent.isLocal})),
        };
        console.log(JSON.stringify(out));
        """
    )
    assert data["count"] == 8
    assert len(set(data["keys"])) == data["count"]
    assert data["privateLeaked"] is False
    assert "v1:inst-studio-01:101" in data["keys"]
    assert "v1:inst-workstation-02:201" in data["keys"]
    # Both Atlas entries are visible, and the local one gains the machine badge.
    assert [a["local"] for a in data["atlas"]] == [True, False]
    assert [a["machine"] for a in data["atlas"]] == ["Studio", "Workstation"]
    assert all(a["show"] for a in data["atlas"])
    assert [a["display"] for a in data["atlas"]] == ["Atlas (Studio)", "Atlas (Workstation)"]
    # The same rule applies to the long-name collision, which also has an expired address.
    assert [a["machine"] for a in data["horizon"]] == ["Studio", "Cluster"]
    assert all(a["show"] for a in data["horizon"])
    assert data["beacon"] == [False]
    assert all(item["party_key"].startswith("v1:") for item in data["readyForComposer"])
    assert all(item["machine_name"] for item in data["readyForComposer"])


def test_pending_expired_and_stale_markers_are_symbol_plus_text():
    data = run_node(
        """
        const F=window.OrreryPeerFixture,R=window.OrreryPromptRecipients;
        F.setEnabled(true);
        const c=R.buildCandidates([],F);
        const by=(name,machine)=>c.find(agent=>agent.name===name&&agent.machine_name===machine);
        const pending=by('Delta','Workstation');
        const expired=by('HorizonPlannerAlpha','Cluster');
        const stale=by('Echo','Cluster');
        console.log(JSON.stringify({
          pending:{text:R.noticeText(pending),notices:R.recipientNotices(pending)},
          expired:{text:R.noticeText(expired),notices:R.recipientNotices(expired)},
          stale:{text:R.noticeText(stale),notices:R.recipientNotices(stale)},
          confirmed:R.noticeText(by('Atlas','Workstation'),{includeConfirmed:true}),
          local:R.noticeText(c.find(agent=>agent.name==='Atlas'&&agent.isLocal)),
        }));
        """
    )
    assert data["pending"]["text"] == "! Address pending"
    assert data["expired"]["text"] == "× Address expired · ~ Directory stale"
    assert data["stale"]["text"] == "~ Directory stale"
    assert data["confirmed"] == "✓ Address confirmed"
    assert data["local"] == ""
    for notice in data["pending"]["notices"] + data["expired"]["notices"] + data["stale"]["notices"]:
        assert notice["symbol"] and notice["text"] and notice["aria"]


def test_remote_send_guard_rejects_every_unsupported_draft_shape():
    data = run_node(
        """
        const F=window.OrreryPeerFixture,R=window.OrreryPromptRecipients;
        F.setEnabled(true);
        const c=R.buildCandidates([],F);
        const confirmed=c.find(agent=>agent.name==='Cipher'&&agent.machine_name==='Workstation');
        const pending=c.find(agent=>agent.name==='Delta');
        const expired=c.find(agent=>agent.name==='HorizonPlannerAlpha'&&agent.machine_name==='Cluster');
        const local={name:'Atlas',isLocal:true};
        console.log(JSON.stringify({
          confirmed:R.peerSendRefusal({recipients:[confirmed],text:'Hello'}),
          multiple:R.peerSendRefusal({recipients:[confirmed,expired],text:'Hello'}),
          mixed:R.peerSendRefusal({recipients:[local,confirmed],text:'Hello'}),
          mixedAttachment:R.peerSendRefusal({recipients:[local,confirmed],text:'Hello',attachments:['a.png']}),
          localOnly:R.peerSendRefusal({recipients:[local],text:'Hello'}),
          attachment:R.peerSendRefusal({recipients:[confirmed],text:'Hello',attachments:['a.png']}),
          quote:R.peerSendRefusal({recipients:[confirmed],text:'Hello',documentQuote:{id:'q'}}),
          slash:R.peerSendRefusal({recipients:[confirmed],text:'/status'}),
          pending:R.peerSendRefusal({recipients:[pending],text:'Hello'}),
          expired:R.peerSendRefusal({recipients:[expired],text:'Hello'}),
        }));
        """
    )
    assert data["confirmed"] == data["multiple"] == data["mixed"] == ""
    for key in ("mixedAttachment", "localOnly", "attachment", "quote", "slash", "pending", "expired"):
        assert "Draft kept." in data[key], key
    assert data["mixedAttachment"] == data["attachment"]
    assert "Attachments are not supported" in data["attachment"]
    assert "Document quotes" in data["quote"]
    assert "Slash commands" in data["slash"]
    assert "Waiting for address confirmation" in data["pending"]
    assert "expired" in data["expired"]


def test_recipient_prefix_and_query_parsing_keep_their_local_contract():
    data = run_node(
        """
        const R=window.OrreryPromptRecipients;
        console.log(JSON.stringify({
          prefix:R.recipientPrefix('visible',['Atlas','Beacon'],'Atlas','Hello'),
          slash:R.recipientPrefix('visible',['Atlas','Beacon'],'Atlas','/status'),
          hidden:R.recipientPrefix('hidden',['Atlas','Beacon'],'Atlas','Hello'),
          query:R.queryAt('Ask @Atl',8,8),
          file:R.queryAt('@docs/sample.md',5,5),
        }));
        """
    )
    assert data["prefix"].startswith("Also sent to Beacon.")
    assert data["slash"] == "" and data["hidden"] == ""
    assert data["query"] == {"start": 4, "end": 8, "word": "atl"}
    assert data["file"] is None


def select_remote(js, wait, name: str, machine: str):
    js("promptRecipients.set([]);promptInput.focus();")
    js(f"promptInput.value='Ask @{name}';promptInput.setSelectionRange(promptInput.value.length,promptInput.value.length);promptInput.dispatchEvent(new Event('input'))")
    wait("document.querySelectorAll('.prompt-mention-row').length>0")
    js(f"""const row=[...document.querySelectorAll('.prompt-mention-row')]
        .find(node=>node.dataset.remote==='1'&&node.dataset.machine==={json.dumps(machine)});
      if(!row)throw new Error('remote row missing');row.click();""")
    wait("promptRecipients.selectedParties().some(party=>party.isLocal===false)")


def test_remote_chip_keeps_machine_name_and_uses_the_typed_party_key(cockpit):
    js, wait, client, _, _ = cockpit
    stable_roster(js)
    js("""rosterAnnotationEpoch++;currentAgents=[
        {name:'Atlas',running:true,program:'claude-code',category:'agent',annot:{role:'Release planner'},mail_instance_id:'inst-studio-01',mail_agent_id:101},
        {name:'Beacon',running:true,program:'codex',category:'agent',annot:{role:'Coordinator'},mail_instance_id:'inst-studio-01',mail_agent_id:102},
        {name:'HorizonPlannerAlpha',running:true,program:'claude-code',category:'agent',annot:{role:'Long-horizon scheduler'},mail_instance_id:'inst-studio-01',mail_agent_id:103}];
      for(const [i,name] of ['Atlas','Beacon','HorizonPlannerAlpha'].entries())createPane(name,{paneId:'%'+(920+i),windowId:'@'+(920+i),width:80,height:20});
      setActive('%920');localStorage.setItem('oc-settings-peer-preview','1');""")
    wait("OrreryPeerFixture.isEnabled()")
    js("promptInput.focus();promptInput.value='Find @Atlas';promptInput.setSelectionRange(promptInput.value.length,promptInput.value.length);promptInput.dispatchEvent(new Event('input'))")
    wait("document.querySelectorAll('.prompt-mention-row').length>=2")
    rows = js("""[...document.querySelectorAll('.prompt-mention-row')].map(row=>({
        key:row.dataset.partyKey,remote:row.dataset.remote,
        name:row.querySelector('.prompt-mention-name').textContent,
        machine:row.querySelector('.prompt-mention-machine').textContent,
        machineHidden:row.querySelector('.prompt-mention-machine').hidden}))""")
    atlas = [row for row in rows if row["name"] == "Atlas"]
    assert {row["machine"] for row in atlas} == {"This machine", "Workstation"}
    assert all(not row["machineHidden"] for row in atlas)
    js("""[...document.querySelectorAll('.prompt-mention-row')].find(row=>row.dataset.partyKey==='v1:inst-workstation-02:201').click()""")
    wait("promptRecipients.hasRemote()")
    selected = js("promptRecipients.selectedParties()")
    assert selected[0]["party_key"] == "v1:inst-workstation-02:201"
    assert selected[0]["machine_name"] == "Workstation"
    assert selected[0]["address_confirmation"]["status"] == "confirmed"
    chip = js("""({
        name:document.querySelector('.prompt-party-name').textContent,
        machine:document.querySelector('.prompt-party-machine').textContent,
        title:document.querySelector('.prompt-party-chip').title,
        countHidden:document.querySelector('.prompt-chosen .prompt-target').hidden})""")
    assert chip["name"] == "Atlas"
    assert chip["machine"] == "Workstation"
    assert "Workstation" in chip["title"]
    assert chip["countHidden"] is True


def test_single_remote_send_checks_address_and_confirmation(cockpit):
    js, wait, client, _, _ = cockpit
    stable_roster(js)
    js("""rosterAnnotationEpoch++;currentAgents=[
        {name:'Atlas',running:true,program:'claude-code',category:'agent',annot:{role:'Release planner'},mail_instance_id:'inst-studio-01',mail_agent_id:101},
        {name:'Beacon',running:true,program:'codex',category:'agent',annot:{role:'Coordinator'},mail_instance_id:'inst-studio-01',mail_agent_id:102}];
      for(const [i,name] of ['Atlas','Beacon'].entries())createPane(name,{paneId:'%'+(930+i),windowId:'@'+(930+i),width:80,height:20});
      setActive('%930');localStorage.setItem('oc-settings-peer-preview','1');""")
    wait("OrreryPeerFixture.isEnabled()")
    # A pending address is selected but the draft is kept and explained.
    js("""var party=OrreryPeerFixture.visibleSnapshot().agents.find(agent=>agent.name==='Delta');
      promptRecipients.setParty(party);promptInput.value='Pending draft';promptInput.dispatchEvent(new Event('input'));promptSendBtn.click();""")
    assert js("promptInput.value") == "Pending draft"
    notice = js("document.querySelector('.prompt-peer-notice').textContent")
    assert "Waiting for address confirmation" in notice
    assert js("promptRecipients.hasRemote()") is True
    # A confirmed single recipient opens a confirmation step first; cancel keeps draft; confirm queues.
    js("""promptRecipients.set([]);var party=OrreryPeerFixture.visibleSnapshot().agents.find(agent=>agent.name==='Cipher');
      promptRecipients.setParty(party);promptInput.focus();promptInput.value='Confirmed synthetic note';promptInput.dispatchEvent(new Event('input'));promptSendBtn.click();""")
    wait("!document.querySelector('.prompt-peer-confirm').hidden")
    confirm_ui = js("""({
      draft: promptInput.value,
      text: document.querySelector('.prompt-peer-confirm').textContent,
      hasConfirm: Boolean(document.querySelector('[data-peer-send-confirm="confirm"]')),
      hasCancel: Boolean(document.querySelector('[data-peer-send-confirm="cancel"]')),
      queuedCount: OrreryPeerFixture.visibleSnapshot().messages.filter(m=>m.body_md==='Confirmed synthetic note').length,
    })""")
    assert confirm_ui["draft"] == "Confirmed synthetic note"
    assert "Workstation" in confirm_ui["text"]
    assert "Address confirmed" in confirm_ui["text"]
    assert confirm_ui["hasConfirm"] and confirm_ui["hasCancel"]
    assert confirm_ui["queuedCount"] == 0
    # Cancel keeps draft and recipient without queuing.
    js("document.querySelector('[data-peer-send-confirm=\"cancel\"]').click();")
    assert js("document.querySelector('.prompt-peer-confirm').hidden") is True
    assert js("promptInput.value") == "Confirmed synthetic note"
    assert js("promptRecipients.hasRemote()") is True
    # Send again and confirm queues the synthetic Mail.
    js("promptSendBtn.click();")
    wait("!document.querySelector('.prompt-peer-confirm').hidden")
    js("document.querySelector('[data-peer-send-confirm=\"confirm\"]').click();")
    wait("promptInput.value===''")
    assert js("promptRecipients.selectedParties().length") == 0
    assert js("toastEl.textContent") == "Sent to Cipher@workstation"


@pytest.mark.parametrize('cluster_agent', ['Echo', 'HorizonPlannerAlpha'])
def test_select_sends_local_and_two_peer_recipients_and_keeps_only_failures(cockpit, cluster_agent):
    js, wait, client, _, _ = cockpit
    client.call('Network.setBlockedURLs', urls=['*/telemetry/usage*'])
    stable_roster(js)
    js("""rosterAnnotationEpoch++;liveRosterAgents=[
        {name:'Beacon',running:true,program:'codex',category:'agent',mail_instance_id:'inst-studio-01',mail_agent_id:102}];
      renderRoster();createPane('Beacon',{paneId:'%931',windowId:'@931',width:80,height:20});setActive('%931');
      window.localSubmissions=[];window.send=packet=>{
        if(packet.type==='submit-prompt'){
          localSubmissions.push(packet.data);
          queueMicrotask(()=>handle({type:'input-ack',paneId:packet.paneId,id:packet.inputAck,status:'accepted'}));
        }
        return true;
      };
      OrreryPeerFixture.resetSyntheticState();OrreryPeerFixture.setEnabled(true);""")
    wait("document.querySelector('[data-peer-machine-toggle=inst-cluster-03]')!==null")
    js("""document.querySelectorAll('[data-peer-machine-toggle]').forEach(button=>{
        if(button.getAttribute('aria-expanded')==='false')button.click();
      });document.getElementById('rosterSelectBtn').click();
      document.querySelector('#roster [data-agent=Beacon]').click();""")
    for key in ('v1:inst-workstation-02:202', f'v1:inst-cluster-03:{301 if cluster_agent == "Echo" else 302}'):
        js(f"document.querySelector('[data-peer-party-key={json.dumps(key)}]').click()")
    assert js("document.getElementById('rosterBulkCount').textContent") == '3 selected'
    assert js("document.getElementById('rosterBulkMessage').disabled") is False
    js("""document.getElementById('rosterBulkMessage').click();
      promptInput.value='Review the fixture checklist';promptInput.dispatchEvent(new Event('input'));promptSendBtn.click();""")
    wait("!document.querySelector('.prompt-peer-confirm').hidden")
    assert js("promptRecipients.names") == ['Beacon', 'Cipher', cluster_agent]
    assert js("localSubmissions.length") == 0
    js("document.querySelector('[data-peer-send-confirm=confirm]').click()")
    wait("!promptBusy&&toastEl.textContent.startsWith('Sent to Beacon, Cipher@workstation')")
    assert js("localSubmissions.length") == 1
    if cluster_agent == 'Echo':
        assert js("toastEl.textContent") == 'Sent to Beacon, Cipher@workstation, Echo@cluster'
        assert js("promptInput.value") == ''
        assert js("promptRecipients.names") == []
    else:
        assert 'HorizonPlannerAlpha@cluster (Address confirmation expired' in js("toastEl.textContent")
        assert js("promptRecipients.names") == [cluster_agent]
        assert js("promptInput.value") == 'Review the fixture checklist'
        assert js("JSON.parse(localStorage.getItem(PROMPT_PEER_DRAFT_KEY)).recipients.map(p=>p.name)") == [cluster_agent]


def test_remote_draft_isolation_reply_context_and_preview_off_cleanup(cockpit):
    js, wait, client, _, _ = cockpit
    stable_roster(js)
    js("""rosterAnnotationEpoch++;currentAgents=[
        {name:'Atlas',running:true,program:'claude-code',category:'agent',annot:{role:'Release planner'},mail_instance_id:'inst-studio-01',mail_agent_id:101},
        {name:'Beacon',running:true,program:'codex',category:'agent',annot:{role:'Coordinator'},mail_instance_id:'inst-studio-01',mail_agent_id:102}];
      for(const [i,name] of ['Atlas','Beacon'].entries())createPane(name,{paneId:'%'+(935+i),windowId:'@'+(935+i),width:80,height:20});
      setActive('%935');
      OrreryPeerFixture.resetSyntheticState();
      OrreryPeerFixture.setEnabled(true);""")
    wait("OrreryPeerFixture.isEnabled()")

    # P1-1: Remote draft for Workstation Atlas must NEVER pollute local draft/recipient storage.
    js("""var remoteAtlas=OrreryPeerFixture.visibleSnapshot().agents.find(a=>a.name==='Atlas'&&a.isLocal===false);
      promptRecipients.setParty(remoteAtlas);
      promptInput.value='Workstation-only build note';
      promptInput.dispatchEvent(new Event('input'));""")
    storage = js("""({
      localDraft: localStorage.getItem('oc-prompt-draft'),
      localRecipients: localStorage.getItem('oc-prompt-draft:recipients'),
      peerDraft: JSON.parse(localStorage.getItem('oc-prompt-draft:peer-draft') || 'null'),
      pinsSize: promptRecipientPins.size,
    })""")
    assert storage["localDraft"] is None
    assert storage["localRecipients"] is None
    assert storage["pinsSize"] == 0
    assert storage["peerDraft"]["text"] == "Workstation-only build note"
    assert storage["peerDraft"]["recipients"][0]["party_key"] == "v1:inst-workstation-02:201"

    # P1-4: Turning preview OFF clears remote chip, confirm bar, and remote draft without leaking to local.
    js("promptSendBtn.click();")
    wait("!document.querySelector('.prompt-peer-confirm').hidden")
    js("OrreryPeerFixture.setEnabled(false);")
    after_off = js("""({
      enabled: OrreryPeerFixture.isEnabled(),
      hasRemote: promptRecipients.hasRemote(),
      selected: promptRecipients.selectedParties(),
      chosenHidden: document.querySelector('.prompt-chosen').hidden,
      confirmHidden: document.querySelector('.prompt-peer-confirm').hidden,
      draft: promptInput.value,
      localDraft: localStorage.getItem('oc-prompt-draft'),
      localRecipients: localStorage.getItem('oc-prompt-draft:recipients'),
    })""")
    assert after_off["enabled"] is False
    assert after_off["hasRemote"] is False
    assert after_off["selected"] == []
    assert after_off["chosenHidden"] is True
    assert after_off["confirmHidden"] is True
    assert after_off["draft"] == ""
    assert after_off["localDraft"] is None
    assert after_off["localRecipients"] is None

    # P1-2: Reply on syn-mail-03 preserves thread_key, reply_to, subject, and sender Beacon.
    js("OrreryPeerFixture.setEnabled(true);")
    wait("document.querySelector('[data-peer-action=\"reply\"][data-peer-id=\"syn-mail-03\"]')!==null")
    js("""document.querySelector('[data-peer-action="reply"][data-peer-id="syn-mail-03"]').click();""")
    reply_ctx = js("promptRecipients.getReplyContext()")
    assert reply_ctx["thread_key"]["origin_thread_id"] == "thr-review-cipher"
    assert reply_ctx["reply_to"] == "syn-mail-03"
    assert reply_ctx["subject"] == "Re: Review parser boundary cases"
    assert reply_ctx["sender_party"]["name"] == "Beacon"

    js("""promptInput.value='Parser edge cases verified';
      promptInput.dispatchEvent(new Event('input'));
      promptSendBtn.click();""")
    wait("!document.querySelector('.prompt-peer-confirm').hidden")
    js("document.querySelector('[data-peer-send-confirm=\"confirm\"]').click();")
    wait("promptInput.value===''")
    sent = js("""OrreryPeerFixture.visibleSnapshot().messages.find(m=>m.body_md==='Parser edge cases verified')""")
    assert sent["sender"] == "Beacon"
    assert sent["sender_party"]["party_key"] == "v1:inst-studio-01:102"
    assert sent["recipients"][0]["party_key"] == "v1:inst-workstation-02:202"
    assert sent["thread_key"]["origin_thread_id"] == "thr-review-cipher"
    assert sent["reply_to"] == "syn-mail-03"
    assert sent["subject"] == "Re: Review parser boundary cases"
    assert js("promptRecipients.getReplyContext()") is None

    # Normal remote compose clears replyContext.
    js("""var cipher=OrreryPeerFixture.visibleSnapshot().agents.find(a=>a.name==='Cipher');
      OC.peer.composeMailToParty(cipher);""")
    assert js("promptRecipients.getReplyContext()") is None
    js("OrreryPeerFixture.resetSyntheticState();OrreryPeerFixture.setEnabled(false);")


def test_remote_preview_off_clears_attachments_and_blocks_local_resend(cockpit):
    """P1-1: Clearing a remote draft on preview OFF also clears attachments and disables local send."""
    js, wait, client, _, _ = cockpit
    stable_roster(js)
    js("""rosterAnnotationEpoch++;currentAgents=[
        {name:'Atlas',running:true,act_state:'wait',program:'claude-code',category:'agent',annot:{role:'Release planner'},mail_instance_id:'inst-studio-01',mail_agent_id:101}];
      createPane('Atlas',{paneId:'%961',windowId:'@961',width:80,height:20});
      setActive('%961');
      OrreryPeerFixture.resetSyntheticState();
      OrreryPeerFixture.setEnabled(true);""")
    wait("OrreryPeerFixture.isEnabled()")

    res = js("""(() => {
      window.__localSendCalls = 0;
      const origSendPrepared = sendPreparedPrompt;
      sendPreparedPrompt = function(...args){ window.__localSendCalls++; return origSendPrepared.apply(this, args); };
      const remoteAtlas = OrreryPeerFixture.visibleSnapshot().agents.find(a => a.name === 'Atlas' && a.isLocal === false);
      promptRecipients.setParty(remoteAtlas);
      promptInput.value = 'Remote note with attachment';
      promptInput.dispatchEvent(new Event('input'));
      promptFiles.add([new File(['attachment payload'], 'build.log', { type: 'text/plain' })]);
      promptSendBtn.click();
      const refusedToast = toastEl.textContent;
      const beforeOff = {
        files: promptFiles.entries.length,
        draft: promptInput.value,
        hasRemote: promptRecipients.hasRemote(),
      };
      OrreryPeerFixture.setEnabled(false);
      const afterOff = {
        files: promptFiles.entries.length,
        filesListHidden: document.getElementById('promptFiles').hidden,
        draft: promptInput.value,
        hasRemote: promptRecipients.hasRemote(),
        sendDisabled: promptSendBtn.disabled,
      };
      promptSendBtn.click();
      sendPrompt();
      return { refusedToast, beforeOff, afterOff, localSendCalls: window.__localSendCalls };
    })()""")
    assert "Attachments are not supported" in res["refusedToast"]
    assert res["beforeOff"] == {"files": 1, "draft": "Remote note with attachment", "hasRemote": True}
    assert res["afterOff"] == {
        "files": 0,
        "filesListHidden": True,
        "draft": "",
        "hasRemote": False,
        "sendDisabled": True,
    }
    assert res["localSendCalls"] == 0


def test_local_draft_restore_never_resolves_to_remote_synthetic_candidate(cockpit):
    """P1-2: Name-only local draft restore keeps local Atlas even when currentAgents is empty on reload."""
    js, wait, client, _, _ = cockpit
    stable_roster(js)
    js("""rosterAnnotationEpoch++;currentAgents=[
        {name:'Atlas',running:true,act_state:'wait',program:'claude-code',category:'agent',annot:{role:'Release planner'},mail_instance_id:'inst-studio-01',mail_agent_id:101}];
      createPane('Atlas',{paneId:'%962',windowId:'@962',width:80,height:20});
      setActive('%962');
      OrreryPeerFixture.resetSyntheticState();
      OrreryPeerFixture.setEnabled(true);
      promptRecipients.set(['Atlas']);
      promptInput.value = 'Local Atlas reload draft';
      promptInput.dispatchEvent(new Event('input'));""")
    saved = js("""({
      draft: localStorage.getItem('oc-prompt-draft'),
      recipients: JSON.parse(localStorage.getItem('oc-prompt-draft:recipients') || '[]'),
      peerDraft: localStorage.getItem('oc-prompt-draft:peer-draft'),
      hasRemote: promptRecipients.hasRemote(),
    })""")
    assert saved["draft"] == "Local Atlas reload draft"
    assert saved["recipients"][0]["name"] == "Atlas"
    assert saved["peerDraft"] is None
    assert saved["hasRemote"] is False

    # Reload the page while preview is ON and /telemetry/agents returns [] (currentAgents empty).
    client.call("Page.removeScriptToEvaluateOnNewDocument", identifier=js.storage_bootstrap)
    client.call("Page.reload")
    wait("document.readyState!=='loading'&&typeof promptRecipients==='object'&&typeof OrreryPeerFixture==='object'&&OrreryPeerFixture.isEnabled()")
    restored = js("""({
      agentsCount: currentAgents.length,
      hasRemote: promptRecipients.hasRemote(),
      selected: promptRecipients.selectedParties(),
      pins: [...promptRecipientPins.keys()],
      draft: promptInput.value,
      localDraft: localStorage.getItem('oc-prompt-draft'),
      localRecipients: JSON.parse(localStorage.getItem('oc-prompt-draft:recipients') || '[]'),
      peerDraft: localStorage.getItem('oc-prompt-draft:peer-draft'),
    })""")
    assert restored["agentsCount"] == 0
    assert restored["hasRemote"] is False
    assert restored["selected"][0]["name"] == "Atlas"
    assert restored["selected"][0]["isLocal"] is True
    assert restored["selected"][0]["party_key"] == "local:Atlas"
    assert restored["pins"] == ["Atlas"]
    assert restored["draft"] == "Local Atlas reload draft"
    assert restored["localDraft"] == "Local Atlas reload draft"
    assert restored["localRecipients"][0]["name"] == "Atlas"
    assert restored["peerDraft"] is None

    # Even if remote Atlas was previously selected, set(['Atlas']) must never reuse the remote entry.
    reselect = js("""(() => {
      const remoteAtlas = OrreryPeerFixture.visibleSnapshot().agents.find(a => a.name === 'Atlas' && a.isLocal === false);
      promptRecipients.setParty(remoteAtlas);
      const wasRemote = promptRecipients.hasRemote();
      promptRecipients.set(['Atlas']);
      return {
        wasRemote,
        nowRemote: promptRecipients.hasRemote(),
        selected: promptRecipients.selectedParties(),
      };
    })()""")
    assert reselect["wasRemote"] is True
    assert reselect["nowRemote"] is False
    assert reselect["selected"][0]["isLocal"] is True
    assert reselect["selected"][0]["party_key"] == "local:Atlas"
    js("OrreryPeerFixture.setEnabled(false);")


def test_synthetic_remote_send_history_escape_confirm_revalidation_and_same_page_restore(cockpit):
    """Covers P1-3, P1-4, P2-1, and P2-2 in the real Chromium cockpit."""
    js, wait, client, _, _ = cockpit
    stable_roster(js)
    js("""rosterAnnotationEpoch++;currentAgents=[
        {name:'Atlas',running:true,act_state:'work',program:'claude-code',category:'agent',annot:{role:'Release planner'},mail_instance_id:'inst-studio-01',mail_agent_id:101},
        {name:'Beacon',running:true,act_state:'wait',program:'codex',category:'agent',annot:{role:'Coordinator'},mail_instance_id:'inst-studio-01',mail_agent_id:102}];
      for(const [i,name] of ['Atlas','Beacon'].entries())createPane(name,{paneId:'%'+(965+i),windowId:'@'+(965+i),width:80,height:20});
      setActive('%965');
      localStorage.setItem('oc-prompt-history', JSON.stringify(['Local prior prompt']));
      promptHistory = ['Local prior prompt'];
      histIndex = -1; histDraft = '';
      OrreryPeerFixture.resetSyntheticState();
      OrreryPeerFixture.setEnabled(true);""")
    wait("OrreryPeerFixture.isEnabled()")

    # P1-4: Escape while remote recipient is selected never interrupts the active local terminal.
    p1_4 = js("""(() => {
      window.__interruptCalls = [];
      const origReq = requestComposerInput;
      requestComposerInput = function(target, message, onLate){
        if(message && message.type === 'interrupt') window.__interruptCalls.push(target.session);
        return origReq.apply(this, arguments);
      };
      const cipher = OrreryPeerFixture.visibleSnapshot().agents.find(a => a.name === 'Cipher');
      promptRecipients.setParty(cipher);
      promptInput.focus();
      promptInput.value = 'Remote escape check';
      promptInput.dispatchEvent(new Event('input'));
      promptSendBtn.click();
      const confirmWasOpen = !document.querySelector('.prompt-peer-confirm').hidden;
      // First Escape closes the confirm bar.
      promptInput.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true }));
      const confirmAfterFirstEsc = document.querySelector('.prompt-peer-confirm').hidden;
      // Second Escape with menus & confirm bar closed must be a no-op (no interrupt).
      promptInput.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true }));
      // Direct sendInterrupt() while remote recipient is selected must also be blocked.
      sendInterrupt();
      return {
        confirmWasOpen,
        confirmAfterFirstEsc,
        interrupts: window.__interruptCalls.slice(),
      };
    })()""")
    assert p1_4 == {
        "confirmWasOpen": True,
        "confirmAfterFirstEsc": True,
        "interrupts": [],
    }

    # P2-1: Opening confirm bar then attaching a file, editing text, or changing recipient invalidates it;
    # Confirm click re-validates live draft/attachments/slash commands without sending or clearing attachments.
    p2_1 = js("""(() => {
      const snap = OrreryPeerFixture.visibleSnapshot();
      const cipher = snap.agents.find(a => a.name === 'Cipher');
      const remoteAtlas = snap.agents.find(a => a.name === 'Atlas' && a.isLocal === false);
      const beforeCount = snap.messages.length;

      // (a) Attaching a file closes the open confirm bar immediately.
      promptRecipients.setParty(cipher);
      promptInput.value = 'Check release artifacts';
      promptInput.dispatchEvent(new Event('input'));
      promptSendBtn.click();
      const openBeforeFile = !document.querySelector('.prompt-peer-confirm').hidden;
      promptFiles.add([new File(['log'], 'check.txt', { type: 'text/plain' })]);
      const closedAfterFile = document.querySelector('.prompt-peer-confirm').hidden;
      const filesKeptAfterClose = promptFiles.entries.length;
      promptFiles.clear();

      // (b) Editing text closes the open confirm bar immediately.
      promptSendBtn.click();
      const openBeforeEdit = !document.querySelector('.prompt-peer-confirm').hidden;
      promptInput.value = 'Edited release check';
      promptInput.dispatchEvent(new Event('input'));
      const closedAfterEdit = document.querySelector('.prompt-peer-confirm').hidden;

      // (c) Changing recipient closes the open confirm bar immediately.
      promptSendBtn.click();
      const openBeforeRecipient = !document.querySelector('.prompt-peer-confirm').hidden;
      promptRecipients.setParty(remoteAtlas);
      const closedAfterRecipient = document.querySelector('.prompt-peer-confirm').hidden;

      // (d) Direct mutation to a slash command without input event is caught on Confirm click.
      promptRecipients.setParty(cipher);
      promptInput.value = 'Plain remote note';
      promptInput.dispatchEvent(new Event('input'));
      promptSendBtn.click();
      promptInput.value = '/status';
      document.querySelector('[data-peer-send-confirm="confirm"]').click();
      const slashNotice = document.querySelector('.prompt-peer-notice').textContent;
      const slashDraftKept = promptInput.value;
      const slashConfirmHidden = document.querySelector('.prompt-peer-confirm').hidden;

      // (e) Confirm click with a live document quote is refused without clearing draft.
      const prevReply = readerReply;
      promptInput.value = 'Quoted remote note';
      promptInput.dispatchEvent(new Event('input'));
      promptSendBtn.click();
      readerReply = { document: { kind: 'document', path: 'README.md', text: 'quoted' }, hasReference: true, clear(){} };
      document.querySelector('[data-peer-send-confirm="confirm"]').click();
      const quoteNotice = document.querySelector('.prompt-peer-notice').textContent;
      const quoteDraftKept = promptInput.value;
      readerReply = prevReply;

      const afterCount = OrreryPeerFixture.visibleSnapshot().messages.length;
      return {
        openBeforeFile, closedAfterFile, filesKeptAfterClose,
        openBeforeEdit, closedAfterEdit,
        openBeforeRecipient, closedAfterRecipient,
        slashNotice, slashDraftKept, slashConfirmHidden,
        quoteNotice, quoteDraftKept,
        queuedDelta: afterCount - beforeCount,
      };
    })()""")
    assert p2_1["openBeforeFile"] is True
    assert p2_1["closedAfterFile"] is True
    assert p2_1["filesKeptAfterClose"] == 1
    assert p2_1["openBeforeEdit"] is True
    assert p2_1["closedAfterEdit"] is True
    assert p2_1["openBeforeRecipient"] is True
    assert p2_1["closedAfterRecipient"] is True
    assert "Slash commands" in p2_1["slashNotice"]
    assert p2_1["slashDraftKept"] == "/status"
    assert p2_1["slashConfirmHidden"] is True
    assert "Document quotes" in p2_1["quoteNotice"]
    assert p2_1["quoteDraftKept"] == "Quoted remote note"
    assert p2_1["queuedDelta"] == 0

    # P2-2: Same-page OFF -> ON restores oc-prompt-draft:peer-draft (party_key, text, replyContext)
    # when composer is empty, while keeping OFF isolation intact.
    js("document.querySelector('.mail-clear-filter')?.click();")
    wait("document.querySelector('[data-peer-action=\"reply\"][data-peer-id=\"syn-mail-03\"]')!==null")
    p2_2 = js("""(() => {
      document.querySelector('[data-peer-action="reply"][data-peer-id="syn-mail-03"]').click();
      promptInput.value = 'Unsent remote reply draft';
      promptInput.dispatchEvent(new Event('input'));
      OrreryPeerFixture.setEnabled(false);
      const whileOff = {
        draft: promptInput.value,
        hasRemote: promptRecipients.hasRemote(),
        localDraft: localStorage.getItem('oc-prompt-draft'),
        peerDraftExists: Boolean(localStorage.getItem('oc-prompt-draft:peer-draft')),
        restoreWhileOff: restorePeerDraftIfEmpty(),
      };
      OrreryPeerFixture.setEnabled(true);
      const afterReOn = {
        draft: promptInput.value,
        hasRemote: promptRecipients.hasRemote(),
        partyKey: promptRecipients.selectedParties()[0]?.party_key || '',
        replyTo: promptRecipients.getReplyContext()?.reply_to || '',
        threadId: promptRecipients.getReplyContext()?.thread_key?.origin_thread_id || '',
        peerDraft: JSON.parse(localStorage.getItem('oc-prompt-draft:peer-draft') || 'null'),
      };
      return { whileOff, afterReOn };
    })()""")
    assert p2_2["whileOff"] == {
        "draft": "",
        "hasRemote": False,
        "localDraft": None,
        "peerDraftExists": True,
        "restoreWhileOff": False,
    }
    assert p2_2["afterReOn"]["draft"] == "Unsent remote reply draft"
    assert p2_2["afterReOn"]["hasRemote"] is True
    assert p2_2["afterReOn"]["partyKey"] == "v1:inst-workstation-02:202"
    assert p2_2["afterReOn"]["replyTo"] == "syn-mail-03"
    assert p2_2["afterReOn"]["threadId"] == "thr-review-cipher"
    assert p2_2["afterReOn"]["peerDraft"]["text"] == "Unsent remote reply draft"

    # P1-3: Confirming synthetic remote Mail send does NOT add text to oc-prompt-history.
    js("promptSendBtn.click();")
    wait("!document.querySelector('.prompt-peer-confirm').hidden")
    js("document.querySelector('[data-peer-send-confirm=\"confirm\"]').click();")
    wait("promptInput.value===''")
    p1_3 = js("""(() => {
      const historyStored = JSON.parse(localStorage.getItem('oc-prompt-history') || '[]');
      const historyMem = promptHistory.slice();
      OrreryPeerFixture.setEnabled(false);
      promptInput.focus();
      promptInput.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowUp', bubbles: true, cancelable: true }));
      return {
        historyStored,
        historyMem,
        recalledOnArrowUp: promptInput.value,
      };
    })()""")
    assert p1_3["historyStored"] == ["Local prior prompt"]
    assert p1_3["historyMem"] == ["Local prior prompt"]
    assert p1_3["recalledOnArrowUp"] == "Local prior prompt"
    js("promptInput.value='';saveDraft();OrreryPeerFixture.resetSyntheticState();")


def test_in_flight_async_clipboard_paste_is_discarded_after_preview_off(cockpit):
    """An async clipboard paste started for a remote draft must not appear in local composer after preview OFF."""
    js, wait, client, _, _ = cockpit
    stable_roster(js)
    js("""rosterAnnotationEpoch++;currentAgents=[
        {name:'Atlas',running:true,act_state:'wait',program:'claude-code',category:'agent',annot:{role:'Release planner'},mail_instance_id:'inst-studio-01',mail_agent_id:101}];
      createPane('Atlas',{paneId:'%970',windowId:'@970',width:80,height:20});
      setActive('%970');
      hostPlatform={...hostPlatform,host:'mac',file_paste:true};
      OrreryPeerFixture.resetSyntheticState();
      OrreryPeerFixture.setEnabled(true);""")
    wait("OrreryPeerFixture.isEnabled()")

    js("""(() => {
      window.__delayedClipboardResolvers = [];
      window.__capturedLocalSends = [];
      window.__origFetch = window.fetch;
      window.fetch = (url, options) => {
        const path = new URL(url, location.href).pathname;
        if (path === '/telemetry/clipboard/attachments') {
          return new Promise((resolve, reject) => {
            window.__delayedClipboardResolvers.push({ resolve, reject });
          });
        }
        return window.__origFetch(url, options);
      };
      const origSendPrepared = sendPreparedPrompt;
      sendPreparedPrompt = function(records, draft, compose, stillValid, entries, explicit, documentQuote, steerTarget) {
        window.__capturedLocalSends.push({
          recipients: records.map(r => r.name),
          draft,
          entriesCount: entries.length,
        });
        return Promise.resolve();
      };
      const remoteAtlas = OrreryPeerFixture.visibleSnapshot().agents.find(a => a.name === 'Atlas' && a.isLocal === false);
      promptRecipients.setParty(remoteAtlas);
      promptInput.focus();
      promptInput.value = 'Remote note before paste';
      promptInput.dispatchEvent(new Event('input'));
      const dt = new DataTransfer();
      dt.setData('text/uri-list', 'file:///fixture/sample-image.png');
      const pasteEvent = new ClipboardEvent('paste', { clipboardData: dt, bubbles: true, cancelable: true });
      promptInput.dispatchEvent(pasteEvent);
    })()""")
    wait("promptFiles.pending && window.__delayedClipboardResolvers.length === 1")

    # Turn preview OFF before the async clipboard read finishes.
    after_off = js("""(() => {
      OrreryPeerFixture.setEnabled(false);
      return {
        pending: promptFiles.pending,
        filesCount: promptFiles.entries.length,
        draft: promptInput.value,
        hasRemote: promptRecipients.hasRemote(),
        filesHidden: document.getElementById('promptFiles').hidden,
      };
    })()""")
    assert after_off == {
        "pending": False,
        "filesCount": 0,
        "draft": "",
        "hasRemote": False,
        "filesHidden": True,
    }

    # Resolve the stale clipboard read after preview OFF and verify nothing leaks to local composer or local send.
    js("""(() => {
      window.__cardRefreshCount = 0;
      const origRefresh = promptCard.refresh;
      promptCard.refresh = function(...args) {
        window.__cardRefreshCount++;
        return origRefresh.apply(this, args);
      };
      window.__delayedClipboardResolvers[0].resolve(Response.json({
        attachments: [{
          name: 'stale-clipboard.png',
          type: 'image/png',
          data: 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aX1sAAAAASUVORK5CYII=',
        }],
        paths: ['/fixture/stale-note.txt'],
      }));
      window.__lateSettled = false;
      setTimeout(() => { window.__lateSettled = true; }, 60);
    })()""")
    wait("window.__lateSettled === true")

    after_resolve = js("""(() => {
      const stateBeforeSend = {
        pending: promptFiles.pending,
        filesCount: promptFiles.entries.length,
        filesHidden: document.getElementById('promptFiles').hidden,
        refreshCountDuringStaleResolve: window.__cardRefreshCount,
      };
      promptInput.value = 'Local message after preview off';
      promptInput.dispatchEvent(new Event('input'));
      sendPrompt();
      return {
        stateBeforeSend,
        localSends: window.__capturedLocalSends.slice(),
      };
    })()""")
    assert after_resolve["stateBeforeSend"] == {
        "pending": False,
        "filesCount": 0,
        "filesHidden": True,
        "refreshCountDuringStaleResolve": 0,
    }
    assert after_resolve["localSends"] == [{
        "recipients": ["Atlas"],
        "draft": "Local message after preview off",
        "entriesCount": 0,
    }]


def test_keyboard_insert_and_enter_keeps_remote_confirm_bar_open_and_focused(cockpit):
    """Trusted keyboard text input followed by Enter keeps the remote confirm bar open and focused on Confirm."""
    js, wait, client, _, _ = cockpit
    stable_roster(js)
    js("""rosterAnnotationEpoch++;currentAgents=[
        {name:'Atlas',running:true,act_state:'wait',program:'claude-code',category:'agent',annot:{role:'Release planner'},mail_instance_id:'inst-studio-01',mail_agent_id:101}];
      createPane('Atlas',{paneId:'%971',windowId:'@971',width:80,height:20});
      setActive('%971');
      OrreryPeerFixture.resetSyntheticState();
      OrreryPeerFixture.setEnabled(true);
      const remoteAtlas = OrreryPeerFixture.visibleSnapshot().agents.find(a => a.name === 'Atlas' && a.isLocal === false);
      promptRecipients.setParty(remoteAtlas);
      promptInput.value = '';
      promptInput.focus();
      window.__inputChangeEvents = 0;
      promptInput.addEventListener('change', () => { window.__inputChangeEvents++; });""")
    wait("OrreryPeerFixture.isEnabled() && document.activeElement === promptInput")

    def press_enter():
        client.call(
            "Input.dispatchKeyEvent",
            type="rawKeyDown",
            key="Enter",
            code="Enter",
            windowsVirtualKeyCode=13,
            nativeVirtualKeyCode=13,
        )
        client.call(
            "Input.dispatchKeyEvent",
            type="char",
            text="\r",
            key="Enter",
            code="Enter",
            windowsVirtualKeyCode=13,
            nativeVirtualKeyCode=13,
        )
        client.call(
            "Input.dispatchKeyEvent",
            type="keyUp",
            key="Enter",
            code="Enter",
            windowsVirtualKeyCode=13,
            nativeVirtualKeyCode=13,
        )

    client.call("Input.insertText", text="Keyboard remote release note")
    wait("promptInput.value === 'Keyboard remote release note'")
    press_enter()
    wait("!document.querySelector('.prompt-peer-confirm').hidden")

    state_after_enter = js("""(() => {
      const confirmBtn = document.querySelector('[data-peer-send-confirm="confirm"]');
      return {
        confirmHidden: document.querySelector('.prompt-peer-confirm').hidden,
        activeIsConfirm: document.activeElement === confirmBtn,
        activeTag: document.activeElement ? document.activeElement.tagName : '',
        draft: promptInput.value,
        changeEvents: window.__inputChangeEvents,
        queuedCount: OrreryPeerFixture.visibleSnapshot().messages.filter(m => m.body_md === 'Keyboard remote release note').length,
      };
    })()""")
    assert state_after_enter == {
        "confirmHidden": False,
        "activeIsConfirm": True,
        "activeTag": "BUTTON",
        "draft": "Keyboard remote release note",
        "changeEvents": 1,
        "queuedCount": 0,
    }

    # A value-changing change event (without input) still closes the confirm bar.
    changed_without_input = js("""(() => {
      promptInput.value = 'Keyboard remote release note (modified)';
      promptInput.dispatchEvent(new Event('change', { bubbles: true }));
      const closed = document.querySelector('.prompt-peer-confirm').hidden;
      promptInput.value = 'Keyboard remote release note';
      promptInput.dispatchEvent(new Event('input'));
      promptInput.focus();
      return closed;
    })()""")
    assert changed_without_input is True
    press_enter()
    wait("!document.querySelector('.prompt-peer-confirm').hidden")

    # Attaching a file while confirm bar is open still closes it immediately.
    after_attach = js("""(() => {
      promptFiles.add([new File(['note'], 'note.txt', { type: 'text/plain' })]);
      const hidden = document.querySelector('.prompt-peer-confirm').hidden;
      promptFiles.clear();
      promptInput.focus();
      return { hidden };
    })()""")
    assert after_attach == {"hidden": True}

    # Re-open confirm bar with Enter, then edit text via CDP insertText -> confirm bar closes.
    press_enter()
    wait("!document.querySelector('.prompt-peer-confirm').hidden")
    js("promptInput.focus();promptInput.setSelectionRange(promptInput.value.length,promptInput.value.length);")
    client.call("Input.insertText", text=" updated")
    wait("promptInput.value === 'Keyboard remote release note updated'")
    assert js("document.querySelector('.prompt-peer-confirm').hidden") is True

    # Press Enter to open confirm bar again, then press Enter on the focused Confirm button to send.
    press_enter()
    wait("!document.querySelector('.prompt-peer-confirm').hidden")
    assert js("document.activeElement === document.querySelector('[data-peer-send-confirm=\"confirm\"]')") is True
    press_enter()
    wait("promptInput.value === ''")
    sent = js("""({
      selectedCount: promptRecipients.selectedParties().length,
      confirmHidden: document.querySelector('.prompt-peer-confirm').hidden,
      queued: OrreryPeerFixture.visibleSnapshot().messages.filter(m => m.body_md === 'Keyboard remote release note updated').map(m => ({
        body: m.body_md,
        recipientKey: m.recipients && m.recipients[0] ? m.recipients[0].party_key : '',
      })),
    })""")
    assert sent["selectedCount"] == 0
    assert sent["confirmHidden"] is True
    assert sent["queued"] == [{
        "body": "Keyboard remote release note updated",
        "recipientKey": "v1:inst-workstation-02:201",
    }]
    js("OrreryPeerFixture.resetSyntheticState();OrreryPeerFixture.setEnabled(false);")


def test_remote_draft_preserved_across_local_edit_and_mixed_recipient_restore(cockpit):
    """Unrestored remote drafts survive local edits on re-enable, and mixed local+remote drafts restore cleanly."""
    js, wait, client, _, _ = cockpit
    stable_roster(js)
    js("""rosterAnnotationEpoch++;currentAgents=[
        {name:'Atlas',running:true,act_state:'wait',program:'claude-code',category:'agent',annot:{role:'Release planner'},mail_instance_id:'inst-studio-01',mail_agent_id:101},
        {name:'Beacon',running:true,act_state:'wait',program:'codex',category:'agent',annot:{role:'Coordinator'},mail_instance_id:'inst-studio-01',mail_agent_id:102}];
      for(const [i,name] of ['Atlas','Beacon'].entries())createPane(name,{paneId:'%'+(972+i),windowId:'@'+(972+i),width:80,height:20});
      setActive('%972');
      OrreryPeerFixture.resetSyntheticState();
      OrreryPeerFixture.setEnabled(true);""")
    wait("OrreryPeerFixture.isEnabled()")

    # Part A: Remote draft -> OFF -> local draft -> ON keeps local draft AND preserves oc-prompt-draft:peer-draft.
    part_a = js("""(() => {
      const remoteAtlas = OrreryPeerFixture.visibleSnapshot().agents.find(a => a.name === 'Atlas' && a.isLocal === false);
      promptRecipients.setParty(remoteAtlas);
      promptInput.value = 'Stashed remote plan';
      promptInput.dispatchEvent(new Event('input'));

      OrreryPeerFixture.setEnabled(false);
      promptRecipients.set(['Beacon']);
      promptInput.value = 'Local work in progress';
      promptInput.dispatchEvent(new Event('input'));

      OrreryPeerFixture.setEnabled(true);
      const afterReOn = {
        draft: promptInput.value,
        hasRemote: promptRecipients.hasRemote(),
        names: promptRecipients.names,
        peerDraft: JSON.parse(localStorage.getItem('oc-prompt-draft:peer-draft') || 'null'),
      };

      // Editing local draft while preview is ON still must not erase the stashed remote draft.
      promptInput.value = 'Local work updated';
      promptInput.dispatchEvent(new Event('input'));
      const afterLocalEdit = JSON.parse(localStorage.getItem('oc-prompt-draft:peer-draft') || 'null');

      // Clearing local draft and toggling OFF -> ON restores the stashed remote draft.
      promptRecipients.set([]);
      promptInput.value = '';
      promptInput.dispatchEvent(new Event('input'));
      const afterLocalClear = JSON.parse(localStorage.getItem('oc-prompt-draft:peer-draft') || 'null');
      OrreryPeerFixture.setEnabled(false);
      OrreryPeerFixture.setEnabled(true);
      const afterRestore = {
        draft: promptInput.value,
        hasRemote: promptRecipients.hasRemote(),
        partyKey: promptRecipients.selectedParties()[0]?.party_key || '',
      };
      return { afterReOn, afterLocalEdit, afterLocalClear, afterRestore };
    })()""")
    assert part_a["afterReOn"]["draft"] == "Local work in progress"
    assert part_a["afterReOn"]["hasRemote"] is False
    assert part_a["afterReOn"]["names"] == ["Beacon"]
    assert part_a["afterReOn"]["peerDraft"]["text"] == "Stashed remote plan"
    assert part_a["afterReOn"]["peerDraft"]["recipients"][0]["party_key"] == "v1:inst-workstation-02:201"
    assert part_a["afterLocalEdit"]["text"] == "Stashed remote plan"
    assert part_a["afterLocalClear"]["text"] == "Stashed remote plan"
    assert part_a["afterRestore"] == {
        "draft": "Stashed remote plan",
        "hasRemote": True,
        "partyKey": "v1:inst-workstation-02:201",
    }

    # Same flow ending with an empty reload while preview ON also restores the stashed remote draft.
    js("""OrreryPeerFixture.setEnabled(false);
      promptInput.value = 'Temporary local draft';
      promptInput.dispatchEvent(new Event('input'));
      OrreryPeerFixture.setEnabled(true);
      promptInput.value = '';
      promptInput.dispatchEvent(new Event('input'));""")
    client.call("Page.removeScriptToEvaluateOnNewDocument", identifier=js.storage_bootstrap)
    client.call("Page.reload")
    wait("document.readyState!=='loading'&&typeof promptRecipients==='object'&&typeof OrreryPeerFixture==='object'&&OrreryPeerFixture.isEnabled()")
    reloaded_a = js("""({
      draft: promptInput.value,
      hasRemote: promptRecipients.hasRemote(),
      partyKey: promptRecipients.selectedParties()[0]?.party_key || '',
    })""")
    assert reloaded_a == {
        "draft": "Stashed remote plan",
        "hasRemote": True,
        "partyKey": "v1:inst-workstation-02:201",
    }

    # Explicitly discarding the restored remote draft removes oc-prompt-draft:peer-draft.
    js("promptRecipients.set([]);promptInput.value='';promptInput.dispatchEvent(new Event('input'));")
    assert js("localStorage.getItem('oc-prompt-draft:peer-draft')") is None

    # Part B: Mixed (local + remote) recipients draft kept while awaiting confirmation, survives OFF -> ON and reload,
    # and never leaks into the normal composer on an OFF reload.
    stable_roster(js)
    js("""rosterAnnotationEpoch++;currentAgents=[
        {name:'Atlas',running:true,act_state:'wait',program:'claude-code',category:'agent',annot:{role:'Release planner'},mail_instance_id:'inst-studio-01',mail_agent_id:101},
        {name:'Beacon',running:true,act_state:'wait',program:'codex',category:'agent',annot:{role:'Coordinator'},mail_instance_id:'inst-studio-01',mail_agent_id:102}];
      for(const [i,name] of ['Atlas','Beacon'].entries())createPane(name,{paneId:'%'+(975+i),windowId:'@'+(975+i),width:80,height:20});
      setActive('%975');""")
    mixed_create = js("""(() => {
      const snap = OrreryPeerFixture.visibleSnapshot();
      const cipher = snap.agents.find(a => a.name === 'Cipher' && a.isLocal === false);
      promptRecipients.set(['Atlas', cipher]);
      promptRecipients.setReplyContext({
        thread_key: { origin_thread_id: 'thr-mixed-check' },
        reply_to: 'syn-mail-03',
        subject: 'Re: Mixed draft thread',
      });
      promptInput.value = 'Mixed audience draft';
      promptInput.dispatchEvent(new Event('input'));
      promptSendBtn.click();
      const confirmOpen = !document.querySelector('.prompt-peer-confirm').hidden;
      const savedBeforeOff = JSON.parse(localStorage.getItem('oc-prompt-draft:peer-draft') || 'null');
      OrreryPeerFixture.setEnabled(false);
      const whileOff = {
        draft: promptInput.value,
        selected: promptRecipients.selectedParties(),
        pinsSize: promptRecipientPins.size,
        localDraft: localStorage.getItem('oc-prompt-draft'),
        localRecipients: localStorage.getItem('oc-prompt-draft:recipients'),
        peerDraft: JSON.parse(localStorage.getItem('oc-prompt-draft:peer-draft') || 'null'),
      };
      return { confirmOpen, savedBeforeOff, whileOff };
    })()""")
    assert mixed_create["confirmOpen"] is True
    assert [(r["name"], r["isLocal"], r["party_key"]) for r in mixed_create["savedBeforeOff"]["recipients"]] == [
        ("Atlas", True, "v1:inst-studio-01:101"),
        ("Cipher", False, "v1:inst-workstation-02:202"),
    ]
    assert mixed_create["whileOff"]["draft"] == ""
    assert mixed_create["whileOff"]["selected"] == []
    assert mixed_create["whileOff"]["pinsSize"] == 0
    assert mixed_create["whileOff"]["localDraft"] is None
    assert mixed_create["whileOff"]["localRecipients"] is None
    assert mixed_create["whileOff"]["peerDraft"]["text"] == "Mixed audience draft"

    # Reload while preview is OFF: mixed draft must NOT leak into the normal composer.
    client.call("Page.reload")
    wait("document.readyState!=='loading'&&typeof promptRecipients==='object'&&typeof OrreryPeerFixture==='object'&&!OrreryPeerFixture.isEnabled()")
    off_reload = js("""({
      enabled: OrreryPeerFixture.isEnabled(),
      draft: promptInput.value,
      selected: promptRecipients.selectedParties(),
      pinsSize: promptRecipientPins.size,
      localDraft: localStorage.getItem('oc-prompt-draft'),
      localRecipients: localStorage.getItem('oc-prompt-draft:recipients'),
      peerDraft: JSON.parse(localStorage.getItem('oc-prompt-draft:peer-draft') || 'null'),
    })""")
    assert off_reload["enabled"] is False
    assert off_reload["draft"] == ""
    assert off_reload["selected"] == []
    assert off_reload["pinsSize"] == 0
    assert off_reload["localDraft"] is None
    assert off_reload["localRecipients"] is None
    assert off_reload["peerDraft"]["text"] == "Mixed audience draft"

    # Turn preview ON (same-page OFF -> ON): mixed recipients + text + storage key all restore cleanly.
    js("OrreryPeerFixture.setEnabled(true);")
    wait("OrreryPeerFixture.isEnabled() && promptRecipients.hasRemote()")
    same_page_on = js("""({
      draft: promptInput.value,
      selected: promptRecipients.selectedParties().map(p => ({ name: p.name, isLocal: p.isLocal, party_key: p.party_key })),
      replyTo: promptRecipients.getReplyContext()?.reply_to || '',
      threadId: promptRecipients.getReplyContext()?.thread_key?.origin_thread_id || '',
      peerDraft: JSON.parse(localStorage.getItem('oc-prompt-draft:peer-draft') || 'null'),
    })""")
    assert same_page_on["draft"] == "Mixed audience draft"
    assert same_page_on["selected"] == [
        {"name": "Atlas", "isLocal": True, "party_key": "v1:inst-studio-01:101"},
        {"name": "Cipher", "isLocal": False, "party_key": "v1:inst-workstation-02:202"},
    ]
    assert same_page_on["replyTo"] == "syn-mail-03"
    assert same_page_on["threadId"] == "thr-mixed-check"
    assert same_page_on["peerDraft"]["text"] == "Mixed audience draft"
    assert len(same_page_on["peerDraft"]["recipients"]) == 2

    # Reload while preview is ON: mixed recipients + text + replyContext + storage key still restore cleanly.
    client.call("Page.reload")
    wait("document.readyState!=='loading'&&typeof promptRecipients==='object'&&typeof OrreryPeerFixture==='object'&&OrreryPeerFixture.isEnabled()")
    on_reload = js("""({
      draft: promptInput.value,
      hasRemote: promptRecipients.hasRemote(),
      selected: promptRecipients.selectedParties().map(p => ({ name: p.name, isLocal: p.isLocal, party_key: p.party_key })),
      replyTo: promptRecipients.getReplyContext()?.reply_to || '',
      threadId: promptRecipients.getReplyContext()?.thread_key?.origin_thread_id || '',
      peerDraft: JSON.parse(localStorage.getItem('oc-prompt-draft:peer-draft') || 'null'),
    })""")
    assert on_reload["draft"] == "Mixed audience draft"
    assert on_reload["hasRemote"] is True
    assert on_reload["selected"] == [
        {"name": "Atlas", "isLocal": True, "party_key": "v1:inst-studio-01:101"},
        {"name": "Cipher", "isLocal": False, "party_key": "v1:inst-workstation-02:202"},
    ]
    assert on_reload["replyTo"] == "syn-mail-03"
    assert on_reload["threadId"] == "thr-mixed-check"
    assert on_reload["peerDraft"]["text"] == "Mixed audience draft"
    assert len(on_reload["peerDraft"]["recipients"]) == 2
    js("promptRecipients.set([]);promptInput.value='';promptInput.dispatchEvent(new Event('input'));OrreryPeerFixture.resetSyntheticState();OrreryPeerFixture.setEnabled(false);")


def test_async_live_agents_resync_mention_candidates_chips_and_reply_context_to_this_machine(cockpit):
    """Real Cockpit check: async oc:agents transition from 0 -> live updates @ picker, chips, and reply context from Studio to This machine."""
    js, wait, _, _, _ = cockpit
    stable_roster(js)
    js("""rosterAnnotationEpoch++;
      liveRosterAgents=[];
      currentAgents=[];
      renderRoster();
      OrreryPeerFixture.resetSyntheticState();
      OrreryPeerFixture.setEnabled(true);""")
    wait("OrreryPeerFixture.isEnabled() && document.querySelector('[data-peer-action=\"reply\"][data-peer-id=\"syn-mail-03\"]')!==null")

    before = js("""(() => {
      const snap = OrreryPeerFixture.visibleSnapshot();
      const localAtlas = snap.agents.find(a => a.party_key === 'v1:inst-studio-01:101');
      const remoteCipher = snap.agents.find(a => a.party_key === 'v1:inst-workstation-02:202');
      promptRecipients.set([localAtlas, remoteCipher]);
      const chipMachines = [...document.querySelectorAll('.prompt-party-machine')].map(el => el.textContent);
      // Also open @Atlas mention picker while local machine is still Studio fallback.
      promptInput.focus();
      promptInput.value = 'Check @Atlas';
      promptInput.setSelectionRange(promptInput.value.length, promptInput.value.length);
      promptInput.dispatchEvent(new Event('input'));
      return { localMachine: OC.peer.localMachineName(), chipMachines };
    })()""")
    assert before["localMachine"] == "Studio"
    assert "Studio" in before["chipMachines"]

    # Live local agents arrive asynchronously while chips and @ picker are open.
    js("""rosterAnnotationEpoch++;
      liveRosterAgents=[
        {name:'Atlas',running:true,act_state:'work',program:'claude-code',category:'agent',annot:{role:'Release planner'},mail_instance_id:'inst-studio-01',mail_agent_id:101},
        {name:'Beacon',running:true,act_state:'wait',program:'codex',category:'agent',annot:{role:'Coordinator'},mail_instance_id:'inst-studio-01',mail_agent_id:102}];
      renderRoster();""")
    wait("OC.peer.localMachineName()==='This machine'")

    after = js("""(() => {
      const chipMachines = [...document.querySelectorAll('.prompt-party-machine')].map(el => el.textContent);
      const selected = promptRecipients.selectedParties().map(p => ({
        key: p.party_key, machine: p.machine_name, isLocal: p.isLocal,
      }));
      const mentionRows = [...document.querySelectorAll('.prompt-mention-row')].map(row => ({
        key: row.dataset.partyKey,
        machine: row.querySelector('.prompt-mention-machine')?.textContent || '',
        datasetMachine: row.dataset.machine || '',
      }));
      // Click reply on a delivered card and open the confirm bar.
      document.querySelector('[data-peer-action="reply"][data-peer-id="syn-mail-03"]').click();
      const replyCtx = promptRecipients.getReplyContext();
      promptInput.value = 'Ready for confirmation';
      promptInput.dispatchEvent(new Event('input'));
      promptSendBtn.click();
      const confirmText = document.querySelector('.prompt-peer-confirm')?.textContent || '';
      promptRecipients.clearPendingConfirm();
      promptRecipients.set([]);
      promptInput.value = '';
      promptInput.dispatchEvent(new Event('input'));
      OrreryPeerFixture.setEnabled(false);
      return { chipMachines, selected, mentionRows, replyCtx, confirmText };
    })()""")
    assert "This machine" in after["chipMachines"]
    assert "Studio" not in after["chipMachines"]
    assert after["selected"][0] == {"key": "v1:inst-studio-01:101", "machine": "This machine", "isLocal": True}
    local_mention = next(r for r in after["mentionRows"] if r["key"] == "v1:inst-studio-01:101")
    assert local_mention["machine"] == "This machine"
    assert local_mention["datasetMachine"] == "This machine"
    assert all("Studio" not in r["machine"] for r in after["mentionRows"])
    assert after["replyCtx"]["sender_party"]["party_key"] == "v1:inst-studio-01:102"
    assert after["replyCtx"]["sender_party"]["machine_name"] == "This machine"
    assert "Studio" not in after["confirmText"]


def _screenshot(client, path: Path):
    result = client.call("Page.captureScreenshot", format="png")
    path.write_bytes(base64.b64decode(result["data"]))
    return path


@pytest.mark.skipif(not os.environ.get("ORRERY_PEER_SHOTS"), reason="screenshot capture is opt-in")
def test_peer_recipient_desktop_and_phone_screenshots(cockpit):
    js, wait, client, _, _ = cockpit
    stable_roster(js)
    js("""rosterAnnotationEpoch++;currentAgents=[
        {name:'Atlas',running:true,program:'claude-code',category:'agent',annot:{role:'Release planner'},mail_instance_id:'inst-studio-01',mail_agent_id:101},
        {name:'Beacon',running:true,program:'codex',category:'agent',annot:{role:'Coordinator'},mail_instance_id:'inst-studio-01',mail_agent_id:102},
        {name:'HorizonPlannerAlpha',running:true,program:'claude-code',category:'agent',annot:{role:'Long-horizon scheduler'},mail_instance_id:'inst-studio-01',mail_agent_id:103}];
      for(const [i,name] of ['Atlas','Beacon','HorizonPlannerAlpha'].entries())createPane(name,{paneId:'%'+(940+i),windowId:'@'+(940+i),width:80,height:20});
      setActive('%940');localStorage.setItem('oc-settings-peer-preview','1');""")
    wait("OrreryPeerFixture.isEnabled()")
    select_remote(js, wait, "HorizonPlannerAlpha", "Cluster")
    js("promptInput.value='Summarize the release @At';promptInput.setSelectionRange(promptInput.value.length,promptInput.value.length);promptInput.dispatchEvent(new Event('input'))")
    wait("document.querySelectorAll('.prompt-mention-row[data-party-key=\"v1:inst-workstation-02:201\"]').length===1")
    time.sleep(.45)
    desktop = _screenshot(client, Path("/tmp/stage1-recipients-desktop.png"))
    client.call("Emulation.setDeviceMetricsOverride", width=390, height=844, deviceScaleFactor=1, mobile=True)
    js("promptInput.focus();promptInput.value='Summarize the release @At';promptInput.setSelectionRange(promptInput.value.length,promptInput.value.length);promptInput.dispatchEvent(new Event('input'))")
    wait("document.querySelectorAll('.prompt-mention-row[data-party-key=\"v1:inst-workstation-02:201\"]').length===1")
    time.sleep(.45)
    phone = _screenshot(client, Path("/tmp/stage1-recipients-phone.png"))
    # The narrowest supported phone width must keep the machine pill visible
    # while the long agent name wraps inside its own chip.
    client.call("Emulation.setDeviceMetricsOverride", width=320, height=700, deviceScaleFactor=1, mobile=True)
    js("promptInput.focus();promptInput.value='Summarize the release @At';promptInput.setSelectionRange(promptInput.value.length,promptInput.value.length);promptInput.dispatchEvent(new Event('input'))")
    wait("document.querySelectorAll('.prompt-mention-row[data-party-key=\"v1:inst-workstation-02:201\"]').length===1")
    time.sleep(.35)
    narrow = js("""(()=>{const chip=document.querySelector('.prompt-party-chip');
      const machine=document.querySelector('.prompt-party-machine');
      const name=document.querySelector('.prompt-party-name');
      const box=machine.getBoundingClientRect();
      return {machine:machine.textContent,machineWidth:box.width,machineHeight:box.height,
        nameWidth:name.getBoundingClientRect().width,chipHeight:chip.getBoundingClientRect().height,
        viewport:innerWidth};})()""")
    assert narrow["machine"] == "Cluster"
    assert narrow["machineWidth"] > 20 and narrow["machineHeight"] > 0
    assert narrow["nameWidth"] > 60 and narrow["viewport"] == 320
    phone_narrow = _screenshot(client, Path("/tmp/stage1-recipients-phone-narrow.png"))
    print("peer recipient screenshots:", desktop, phone, phone_narrow,
          "narrow chip:", narrow)
    assert desktop.is_file() and phone.is_file() and phone_narrow.is_file()


def test_live_remote_parties_send_through_the_relay(cockpit):
    """Live peers use the terminal relay and report each recipient's outcome."""
    js, wait, client, _, _ = cockpit
    stable_roster(js)
    time.sleep(.4)
    js(r"""window.__liveSnapshot={configured:true,machines:[
        {id:'m-local',slug:'studio',name:'Studio',isLocal:true,shareable:true},
        {id:'m-remote',slug:'workstation',name:'Workstation',isLocal:false,shareable:true},
      ],agents:[
        {name:'Atlas',agent_id:101,mail_agent_id:101,mail_instance_id:'inst-studio-01',machine_id:'m-local',
         isLocal:true,shareable:true,program:'claude-code',running:true,act_state:'wait',
         address_confirmation:{status:'local',confirmation_id:null,expires_at:null,receive_approved:true,wake_approved:true}},
        {name:'Cipher',agent_id:201,mail_agent_id:201,mail_instance_id:'inst-remote-01',machine_id:'m-remote',
         isLocal:false,shareable:true,program:'codex',running:true,act_state:'wait',
         address_confirmation:{status:'confirmed',confirmation_id:'c',expires_at:null,receive_approved:true,wake_approved:true}},
        {name:'Quill',agent_id:202,mail_agent_id:202,mail_instance_id:'inst-remote-01',machine_id:'m-remote',
         isLocal:false,shareable:true,program:'hermes',running:true,act_state:'wait'},
      ],messages:[]};
      window.__relay=[];
      window.__mode='ok';
      const liveFetch=window.fetch;
      window.fetch=async function(url,opts={}){
        const text=String(url);
        const reply=(value,status=200)=>new Response(JSON.stringify(value),{status,headers:{'Content-Type':'application/json'}});
        const validText=value=>{
          if(typeof value!=='string'||!value.trim())return false;
          if(new TextEncoder().encode(value).length>4096)return false;
          const forbidden='\u2028\u2029\u061c\u200e\u200f\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069';
          for(const char of value){const cp=char.codePointAt(0);
            if(cp!==10&&(cp<=0x1f||(cp>=0x7f&&cp<=0x9f)||(cp>=0xd800&&cp<=0xdfff)||forbidden.includes(char)))return false;}
          return true;
        };
        if(text.startsWith('/telemetry/peer-snapshot'))return reply(window.__liveSnapshot);
        if(text.startsWith('/telemetry/prompt-attachment'))return reply({path:'./.orrery-input-files/aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa.txt'});
        const m=text.match(/\/telemetry\/peer-relay\/([^/]+)\/(.+)$/);
        if(!m)return liveFetch(url,opts);
        const body=opts.body?JSON.parse(opts.body):null;
        window.__relay.push({machine:m[1],tail:m[2],method:opts.method||'GET',body});
        if(m[2]==='view/terminal'){
          if((opts.method||'GET')==='POST')return reply({error:'not_found'},404);
          if(window.__mode==='slow')await new Promise(resolve=>setTimeout(resolve,250));
          if(window.__mode==='preflight')return reply({error:'mobile_relay_unavailable'},503);
          if(window.__mode==='nocap')return reply({});
          return reply({epoch:'e1',supported:'fresh-managed-pane'});
        }
        if(m[2]==='view/terminal/targets')return reply({targets:[{choice:'c1'}]});
        if(m[2]==='view/terminal/preview')return reply({target:{revision:'r1'},text:''});
        if(m[2]==='view/terminal/prepare'){
          if(!validText(body&&body.text))return reply({error:'input_unavailable'},503);
          return reply({intent:'i1',confirmation:'ok'});
        }
        if(m[2]==='view/terminal/file')return reply({path:'./.orrery-input-files/bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb.txt'});
        if(m[2]==='view/terminal/commit'){
          if(window.__mode==='commitfail')return reply({state:'refused',error:'editor-not-empty'});
          return reply({ok:true,state:'accepted'});
        }
        return reply({});
      };
      OrreryPeerFixture.setLiveSnapshot(window.__liveSnapshot);
      OrreryPeerFixture.setEnabled(true);
      window.__remoteCipher=()=>OrreryPromptRecipients.buildCandidates(currentAgents||[],OrreryPeerFixture)
        .find(a=>a.name==='Cipher'&&a.isLocal===false);""")
    wait("OrreryPeerFixture.isLiveMode()")

    # A single live remote recipient still takes the relay path and says "Sent to".
    js("""(() => {
      var remote=window.__remoteCipher();
      promptRecipients.set([remote]);
      promptInput.value='Live remote note';
      promptInput.dispatchEvent(new Event('input'));
      sendPrompt();
    })()""")
    wait("promptInput.value===''&&!promptBusy")
    first = js("""({toast:toastEl.textContent,selected:promptRecipients.selectedParties().length,
      commits:window.__relay.filter(r=>r.tail==='view/terminal/commit').length})""")
    assert first["selected"] == 0
    assert first["commits"] == 1
    assert first["toast"] == "Sent to Cipher@workstation"

    # One local plus two peers on one machine: one local submit and two relay commits.
    js("""rosterAnnotationEpoch++;currentAgents=[
        {name:'Atlas',running:true,act_state:'wait',program:'claude-code',category:'agent',annot:{role:'Release planner'},mail_instance_id:'inst-studio-01',mail_agent_id:101}];
      createPane('Atlas',{paneId:'%970',windowId:'@970',width:80,height:20});
      setActive('%970');
      window.packets=[];
      window.send=function(packet){packets.push(packet);
        if(packet.type==='submit-prompt')queueMicrotask(()=>handle({type:'input-ack',paneId:packet.paneId,id:packet.inputAck,status:'accepted'}));
        return true;};""")
    js("""(() => {
      const remotes=OrreryPeerFixture.visibleSnapshot().agents.filter(agent=>agent.isLocal===false);
      promptRecipients.set(['Atlas',...remotes]);
      window.__mixedPin=promptRecipientPins.get('Atlas');
      promptInput.value='Live mixed note';
      promptInput.dispatchEvent(new Event('input'));
      sendPrompt();
    })()""")
    wait("!promptBusy&&promptInput.value===''&&window.__relay.filter(r=>r.tail==='view/terminal/commit').length===3")
    mixed = js("""({toast:toastEl.textContent,selected:promptRecipients.selectedParties().length,
      packets:packets.map(p=>({type:p.type,data:p.data})),
      prepares:window.__relay.filter(r=>r.tail==='view/terminal/prepare').slice(-2)
        .map(r=>r.body.text),
      pin:window.__mixedPin,
      commits:window.__relay.filter(r=>r.tail==='view/terminal/commit').length})""")
    assert mixed["selected"] == 0
    assert [p["type"] for p in mixed["packets"]].count("submit-prompt") == 1
    assert mixed["commits"] == 3
    assert mixed["toast"] == 'Sent to Atlas, Cipher@workstation, Quill@workstation'
    assert js("window.__relay.filter(r=>r.tail==='view/terminal/targets').map(r=>r.body.name)") == [
        'Cipher', 'Cipher', 'Quill',
    ]
    assert mixed["pin"]["mail_instance_id"] == "inst-studio-01"
    local_text = [p["data"] for p in mixed["packets"] if p["type"] == "submit-prompt"][0]
    assert "Also addressed to Cipher@workstation, Quill@workstation" in local_text
    # Both remote recipients name the local agent and the other remote one.
    assert mixed["prepares"] == [
        "Also addressed to Atlas@studio, Quill@workstation. You can contact each other via ORRERY Mail.\n\nLive mixed note",
        "Also addressed to Atlas@studio, Cipher@workstation. You can contact each other via ORRERY Mail.\n\nLive mixed note",
    ]

    # Two local recipients and one remote: each destination gets every other
    # address, with local agents qualified for the remote recipient.
    js("""(() => {
      currentAgents.push({name:'Beacon',running:true,program:'codex',category:'agent',
        mail_instance_id:'inst-studio-01',mail_agent_id:102,created:2});
      createPane('Beacon',{paneId:'%971',windowId:'@971',width:80,height:20});
      window.__packetsBefore=packets.length;
      window.__commitsBefore=window.__relay.filter(r=>r.tail==='view/terminal/commit').length;
      window.__preparesBefore=window.__relay.filter(r=>r.tail==='view/terminal/prepare').length;
      promptRecipients.set(['Atlas','Beacon',window.__remoteCipher()]);
      promptInput.value='Two locals note';
      promptInput.dispatchEvent(new Event('input'));
      sendPrompt();
    })()""")
    wait("!promptBusy&&promptInput.value===''&&window.__relay.filter(r=>r.tail==='view/terminal/commit').length===window.__commitsBefore+1")
    two_locals = js("""({packets:window.__packetsBefore,
      prepared:window.__relay.filter(r=>r.tail==='view/terminal/prepare').slice(window.__preparesBefore)
        .map(r=>r.body.text),
      locals:packets.slice(window.__packetsBefore).map(p=>({type:p.type,data:p.data})),
      toast:toastEl.textContent})""")
    assert two_locals["packets"] == js("window.__packetsBefore")
    assert two_locals["prepared"] == [
        "Also addressed to Atlas@studio, Beacon@studio. You can contact each other via ORRERY Mail.\n\nTwo locals note",
    ]
    assert [p["type"] for p in two_locals["locals"]].count("submit-prompt") == 2
    local_texts = [p["data"] for p in two_locals["locals"] if p["type"] == "submit-prompt"]
    assert "Also addressed to Beacon, Cipher@workstation" in local_texts[0]
    assert "Also addressed to Atlas, Cipher@workstation" in local_texts[1]
    assert two_locals["toast"] == 'Sent to Atlas, Beacon, Cipher@workstation'

    # Preflight refusal leaves only the remote recipient to retry.
    js("""window.__mode='preflight';
      promptRecipients.set(['Atlas',window.__remoteCipher()]);
      promptInput.value='Preflight refused note';
      promptInput.dispatchEvent(new Event('input'));
      window.__toastBefore=toastEl.textContent;
      window.__packetsBefore=packets.length;
      window.__commitsBefore=window.__relay.filter(r=>r.tail==='view/terminal/commit').length;
      sendPrompt();""")
    wait("toastEl.textContent!==window.__toastBefore&&toastEl.textContent.includes('Not sent to')")
    preflight = js("""({draft:promptInput.value,selected:promptRecipients.selectedParties().length,
      packets:packets.length,commits:window.__relay.filter(r=>r.tail==='view/terminal/commit').length,
      toast:toastEl.textContent})""")
    assert preflight["draft"] == "Preflight refused note"
    assert preflight["selected"] == 1
    assert preflight["packets"] == js("window.__packetsBefore") + 1
    assert preflight["commits"] == js("window.__commitsBefore")
    assert 'Sent to Atlas' in preflight['toast'] and 'Not sent to Cipher@workstation' in preflight['toast']

    # An incompatible capability leaves local delivery available.
    js("""window.__mode='nocap';
      promptRecipients.set(['Atlas',window.__remoteCipher()]);
      promptInput.value='No capability note';promptInput.dispatchEvent(new Event('input'));
      window.__packetsBefore=packets.length;
      window.__commitsBefore=window.__relay.filter(r=>r.tail==='view/terminal/commit').length;
      sendPrompt();""")
    wait("!promptBusy&&toastEl.textContent.includes('remote terminal is no longer available')")
    direct = js("""({draft:promptInput.value,selected:promptRecipients.selectedParties().length,
      packets:packets.length,commits:window.__relay.filter(r=>r.tail==='view/terminal/commit').length})""")
    assert direct["draft"] == "No capability note" and direct["selected"] == 1
    assert direct["packets"] == js("window.__packetsBefore") + 1
    assert direct["commits"] == js("window.__commitsBefore")

    # An unavailable local terminal leaves remote delivery available.
    js("""window.__mode='ok';window.__realResolve=resolveComposerTarget;
      resolveComposerTarget=async(record,connection)=>record.name==='Atlas'?null:window.__realResolve(record,connection);
      promptRecipients.set(['Atlas',window.__remoteCipher()]);
      promptInput.value='Local missing note';promptInput.dispatchEvent(new Event('input'));
      window.__packetsBefore=packets.length;
      window.__commitsBefore=window.__relay.filter(r=>r.tail==='view/terminal/commit').length;
      sendPrompt();""")
    wait("!promptBusy&&toastEl.textContent.includes('Terminal unavailable')")
    missing = js("""({draft:promptInput.value,selected:promptRecipients.selectedParties().length,
      packets:packets.length,commits:window.__relay.filter(r=>r.tail==='view/terminal/commit').length})""")
    assert missing["draft"] == "Local missing note" and missing["selected"] == 1
    assert missing["packets"] == js("window.__packetsBefore")
    assert missing["commits"] == js("window.__commitsBefore") + 1
    js("resolveComposerTarget=window.__realResolve")

    # A tab is invalid for the remote relay, while the local composer accepts it.
    js("""window.__mode='ok';
      promptRecipients.set(['Atlas',window.__remoteCipher()]);
      promptInput.value='Tab'+String.fromCharCode(9)+'here';promptInput.dispatchEvent(new Event('input'));
      window.__packetsBefore=packets.length;
      window.__commitsBefore=window.__relay.filter(r=>r.tail==='view/terminal/commit').length;
      sendPrompt();""")
    wait("!promptBusy&&toastEl.textContent.includes('tabs or other control characters')")
    tabbed = js("""({draft:promptInput.value,selected:promptRecipients.selectedParties().length,
      packets:packets.length,commits:window.__relay.filter(r=>r.tail==='view/terminal/commit').length})""")
    assert tabbed["draft"] == "Tab\there" and tabbed["selected"] == 1
    assert tabbed["packets"] == js("window.__packetsBefore") + 1
    assert tabbed["commits"] == js("window.__commitsBefore")

    # Three lines reach the remote as-is and the local prefix lists the remote.
    js("""window.__mode='ok';
      promptRecipients.set(['Atlas',window.__remoteCipher()]);
      promptInput.value=['Line one','Line two','Line three'].join(String.fromCharCode(10));
      promptInput.dispatchEvent(new Event('input'));
      window.__packetsBefore=packets.length;
      window.__commitsBefore=window.__relay.filter(r=>r.tail==='view/terminal/commit').length;
      sendPrompt();""")
    wait("!promptBusy&&promptInput.value===''&&window.__relay.filter(r=>r.tail==='view/terminal/commit').length===window.__commitsBefore+1")
    multiline = js("""({relay:window.__relay,packets:packets.map(p=>({type:p.type,data:p.data})),
      toast:toastEl.textContent,packetsCount:packets.length})""")
    remote_text = next(item["body"].get("text","") for item in reversed(multiline["relay"])
                       if item["tail"]=="view/terminal/prepare")
    local_text = next(item["data"] for item in reversed(multiline["packets"])
                      if item["type"]=="submit-prompt")
    assert remote_text == "Also addressed to Atlas@studio. You can contact each other via ORRERY Mail.\n\nLine one\nLine two\nLine three"
    assert "Also addressed to Cipher@workstation" in local_text
    assert local_text.count("\n") >= 3
    assert multiline["packetsCount"] == js("window.__packetsBefore") + 1

    # A refused remote commit explains why. Retry targets only the remote pane.
    js("""window.__mode='commitfail';
      promptRecipients.set(['Atlas',window.__remoteCipher()]);
      promptInput.value='Commit fail note';
      promptInput.dispatchEvent(new Event('input'));
      window.__packetsBefore=packets.length;
      window.__commitsBefore=window.__relay.filter(r=>r.tail==='view/terminal/commit').length;
      sendPrompt();""")
    wait("!promptBusy&&window.__relay.filter(r=>r.tail==='view/terminal/commit').length===window.__commitsBefore+1&&promptInput.value==='Commit fail note'")
    failed = js("""({draft:promptInput.value,
      recipients:promptRecipients.selectedParties().map(p=>({name:p.name,local:p.isLocal!==false})),
      packets:packets.length,toast:toastEl.textContent})""")
    assert failed["draft"] == "Commit fail note"
    assert failed["recipients"] == [{"name": "Cipher", "local": False}]
    assert failed["packets"] == js("window.__packetsBefore") + 1
    assert "Sent to Atlas" in failed["toast"] and "Draft kept." in failed["toast"]
    assert "terminal message box already contains a draft" in failed["toast"]

    js("""window.__mode='ok';
      window.__packetsBefore=packets.length;
      window.__commitsBefore=window.__relay.filter(r=>r.tail==='view/terminal/commit').length;
      sendPrompt();""")
    wait("!promptBusy&&promptInput.value===''")
    retry = js("({packets:packets.length,commits:window.__relay.filter(r=>r.tail==='view/terminal/commit').length,toast:toastEl.textContent})")
    assert retry["packets"] == js("window.__packetsBefore")
    assert retry["commits"] == js("window.__commitsBefore") + 1
    assert retry["toast"] == "Sent to Cipher@workstation"

    # Slow preflight: two Enters still send once.
    js("""window.__mode='slow';
      var remote=window.__remoteCipher();
      promptRecipients.set([]);promptRecipients.set(['Atlas',remote]);
      promptInput.value='Double enter note';promptInput.dispatchEvent(new Event('input'));
      window.__commitsBefore=window.__relay.filter(r=>r.tail==='view/terminal/commit').length;
      window.__packetsBefore=packets.length;
      sendPrompt();sendPrompt();""")
    wait("!promptBusy&&promptInput.value===''")
    double = js("""({packets:packets.length,commits:window.__relay.filter(r=>r.tail==='view/terminal/commit').length,
      toast:toastEl.textContent})""")
    assert double["commits"] == js("window.__commitsBefore") + 1
    assert double["packets"] == js("window.__packetsBefore") + 1
    assert "Cipher@workstation" in double["toast"] and "Atlas" in double["toast"]

    # A local exception is a failed local recipient, not a silent success.
    js("""window.__mode='ok';
      window.__realBackend=beginBackendOperation;
      beginBackendOperation=async()=>{throw new Error('fixture failure')};
      var remote=window.__remoteCipher();
      promptRecipients.set([]);promptRecipients.set(['Atlas',remote]);
      promptInput.value='Local exception note';promptInput.dispatchEvent(new Event('input'));
      window.__commitsBefore=window.__relay.filter(r=>r.tail==='view/terminal/commit').length;
      window.__packetsBefore=packets.length;
      sendPrompt();""")
    wait("!promptBusy&&toastEl.textContent.includes('Not sent to Atlas')")
    exception = js("""({draft:promptInput.value,
      recipients:promptRecipients.selectedParties().map(p=>p.name),
      packets:packets.length,toast:toastEl.textContent})""")
    assert exception["draft"] == "Local exception note"
    assert exception["recipients"] == ["Atlas"]
    assert exception["packets"] == js("window.__packetsBefore")
    assert js("window.__relay.filter(r=>r.tail==='view/terminal/commit').length") == js("window.__commitsBefore") + 1
    js("beginBackendOperation=window.__realBackend")

    # The guard's "send as typed" bypasses both the local and the remote warning.
    js("""window.__mode='ok';
      var remote=window.__remoteCipher();
      promptRecipients.set([]);promptRecipients.set(['Atlas',remote]);
      promptInput.value='/logout';promptInput.dispatchEvent(new Event('input'));
      window.__commitsBefore=window.__relay.filter(r=>r.tail==='view/terminal/commit').length;
      window.__packetsBefore=packets.length;
      sendPrompt();""")
    wait("!sendGuard.hidden")
    js("sendGuardRaw.click()")
    wait("!promptBusy&&promptInput.value===''")
    bypass = js("""({packets:packets.length,commits:window.__relay.filter(r=>r.tail==='view/terminal/commit').length,
      toast:toastEl.textContent})""")
    assert bypass["packets"] == js("window.__packetsBefore") + 1
    assert bypass["commits"] == js("window.__commitsBefore") + 1
    assert "Cipher@workstation" in bypass["toast"] and "Atlas" in bypass["toast"]

    # References and attachments reach the remote; the local prefix lists it.
    js("""window.__mode='ok';window.__relay=[];packets.length=0;
      readerReply={compose:()=>'',guard:()=>()=>true,version:1,
        document:{agent:'Atlas',path:'/doc.md',heading:'',text:'quoted text'},
        clear:()=>{readerReply=null;}};
      var remote=window.__remoteCipher();
      promptRecipients.set([]);promptRecipients.set(['Atlas',remote]);
      promptInput.value='Mixed attach note';promptInput.dispatchEvent(new Event('input'));
      promptFiles.add([new File(['payload'],'build.log',{type:'text/plain'})]);""")
    wait("!promptFiles.pending")
    js("sendPrompt()")
    wait("!promptBusy&&promptInput.value===''&&promptFiles.entries.length===0")
    attached = js("""({relay:window.__relay,packets:packets.map(p=>({type:p.type,data:p.data})),
      entries:promptFiles.entries.length,quote:readerReply&&readerReply.document?true:false})""")
    remote_text = next(item["body"].get("text","") for item in attached["relay"]
                       if item["tail"]=="view/terminal/prepare")
    local_text = next(item["data"] for item in attached["packets"] if item["type"]=="submit-prompt")
    assert "Reference: Atlas" in remote_text and "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb" in remote_text
    assert "Also addressed to Atlas@studio" in remote_text
    assert "Reference: Atlas" in local_text and "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa" in local_text
    assert attached["entries"] == 0 and attached["quote"] is False

    # Attachment-only success clears the attachment even when the body is empty.
    js("""window.__mode='ok';readerReply=null;
      promptFiles.clear();
      var remote=window.__remoteCipher();
      promptRecipients.set([]);promptRecipients.set(['Atlas',remote]);
      promptInput.value='';promptInput.dispatchEvent(new Event('input'));
      promptFiles.add([new File(['payload'],'only.log',{type:'text/plain'})]);""")
    wait("!promptFiles.pending")
    js("sendPrompt()")
    wait("!promptBusy&&promptFiles.entries.length===0")
    only = js("""({entries:promptFiles.entries.length,draft:promptInput.value,
      toast:toastEl.textContent})""")
    assert only["entries"] == 0 and only["draft"] == ""
    assert "Cipher@workstation" in only["toast"] and "Atlas" in only["toast"]


def test_local_pins_keep_the_selected_identity_after_a_same_name_swap(cockpit):
    """A selected local keeps its pin when a same-named agent replaces it."""
    js, wait, client, _, _ = cockpit
    stable_roster(js)
    js("""currentAgents=[
      {name:'Atlas',running:true,program:'claude-code',mail_instance_id:'inst-studio-01',mail_agent_id:101,created:1},
      {name:'Beacon',running:true,program:'codex',mail_instance_id:'inst-studio-01',mail_agent_id:102,created:2}];
      promptRecipients.set(['Atlas']);""")
    wait("promptRecipientPins.size===1")
    first = js("promptRecipientPins.get('Atlas')")
    assert first["mail_agent_id"] == 101 and first["created"] == 1
    js("""currentAgents=[
      {name:'Atlas',running:true,program:'claude-code',mail_instance_id:'inst-studio-01',mail_agent_id:999,created:9},
      {name:'Beacon',running:true,program:'codex',mail_instance_id:'inst-studio-01',mail_agent_id:102,created:2}];
      promptRecipients.set(['Atlas','Beacon']);""")
    after = js("promptRecipientPins.get('Atlas')")
    assert after["mail_agent_id"] == 101 and after["created"] == 1
    assert js("promptRecipientPins.get('Beacon').mail_agent_id") == 102


def test_remote_relay_refusal_names_a_known_code_and_says_when_no_reason():
    """The relay only sends an error code; never invent prose from its body."""
    import re

    page = COCKPIT.read_text(encoding="utf-8")
    constants = re.search(r"^const REMOTE_RELAY_CODE_REASONS=\{.*?^\};", page, re.M | re.S).group()
    function = re.search(r"^function remoteRelayErrorMessage\([^\n]*\).*?^\}", page, re.M | re.S).group()
    result = run_node(constants + "\n" + function + r"""
      const tab={machineName:'Workstation',name:'Cipher'};
      console.log(JSON.stringify({
        reason: remoteRelayErrorMessage('refused',409,tab,
          {ok:false,state:'refused',error:'refused',reason:'The input box already has a draft.'}),
        message: remoteRelayErrorMessage('refused',409,tab,
          {ok:false,state:'refused',error:'refused',message:'Agent is working'}),
        busy: remoteRelayErrorMessage('input_busy',409,tab,{error:'input_busy'}),
        silent: remoteRelayErrorMessage('refused',409,tab,{ok:false,state:'refused',error:'refused'}),
        unknown: remoteRelayErrorMessage('odd_code',409,tab,{error:'odd_code'}),
      }));
    """)
    assert result["reason"] == "Remote relay on Workstation refused without a reason in its response."
    assert result["message"] == result["reason"]
    assert "still processing another input" in result["busy"]
    assert result["silent"] == result["reason"]
    assert result["unknown"] == "Remote relay error (odd_code)."
