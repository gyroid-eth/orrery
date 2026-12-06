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
    assert [a["display"] for a in data["atlas"]] == ["◆ Atlas (Studio)", "▲ Atlas (Workstation)"]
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
          localOnly:R.peerSendRefusal({recipients:[local],text:'Hello'}),
          attachment:R.peerSendRefusal({recipients:[confirmed],text:'Hello',attachments:['a.png']}),
          quote:R.peerSendRefusal({recipients:[confirmed],text:'Hello',documentQuote:{id:'q'}}),
          slash:R.peerSendRefusal({recipients:[confirmed],text:'/status'}),
          pending:R.peerSendRefusal({recipients:[pending],text:'Hello'}),
          expired:R.peerSendRefusal({recipients:[expired],text:'Hello'}),
        }));
        """
    )
    assert data["confirmed"] == ""
    for key in ("multiple", "mixed", "localOnly", "attachment", "quote", "slash", "pending", "expired"):
        assert "Draft kept." in data[key], key
    assert "single remote recipient" in data["multiple"]
    assert "remote recipient" in data["mixed"]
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
    assert {row["machine"] for row in atlas} == {"◆ Studio", "▲ Workstation"}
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
    assert chip["machine"] == "▲ Workstation"
    assert "Workstation" in chip["title"]
    assert chip["countHidden"] is True


def test_remote_send_is_guarded_for_pending_multiple_and_delivered_addresses(cockpit):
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
    # Two remote recipients are likewise refused.
    js("""promptRecipients.set([]);var party=OrreryPeerFixture.visibleSnapshot().agents.find(agent=>agent.name==='Cipher');
      promptRecipients.setParty(party);promptInput.focus();
      promptInput.value='Ask @Echo';promptInput.setSelectionRange(promptInput.value.length,promptInput.value.length);promptInput.dispatchEvent(new Event('input'));""")
    wait("document.querySelectorAll('.prompt-mention-row').length>0")
    js("""[...document.querySelectorAll('.prompt-mention-row')].find(row=>row.dataset.machine==='Cluster').click();
      promptInput.value='Two remote drafts';promptInput.dispatchEvent(new Event('input'));promptSendBtn.click();""")
    assert js("promptInput.value") == "Two remote drafts"
    assert "single remote recipient" in js("toastEl.textContent")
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
    assert "▲ Workstation" in confirm_ui["text"]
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
    assert "Queued synthetic Mail for Cipher@workstation" in js("toastEl.textContent")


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
    assert narrow["machine"] == "● Cluster"
    assert narrow["machineWidth"] > 20 and narrow["machineHeight"] > 0
    assert narrow["nameWidth"] > 60 and narrow["viewport"] == 320
    phone_narrow = _screenshot(client, Path("/tmp/stage1-recipients-phone-narrow.png"))
    print("peer recipient screenshots:", desktop, phone, phone_narrow,
          "narrow chip:", narrow)
    assert desktop.is_file() and phone.is_file() and phone_narrow.is_file()
