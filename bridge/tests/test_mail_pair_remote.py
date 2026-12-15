"""A cross-machine Mail edge also reads the other machine's edge messages.

A sent copy is stored on the receiving machine, not the sender. The existing
peer relay already exposes the dashboard's `/api/edge-messages`; selecting the
edge merges that machine's two-way history with the local feed.
"""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

BRIDGE = Path(__file__).resolve().parents[1]
MAIL = BRIDGE / "mail_view.js"
NODE = shutil.which("node")
START = "/* ── remote pair Mail helpers"
END = "/* ── end remote pair Mail helpers"

from test_conversation_review_regressions import cockpit, stable_roster  # noqa: E402


HARNESS = r"""
const fs = require('fs');
const source = fs.readFileSync(process.argv[1], 'utf8');
const start = source.indexOf(START);
const end = source.indexOf(END, start);
if (start < 0 || end < 0) throw new Error('remote pair helper block is missing');
const text = value => value == null ? '' : String(value);
function isRemotePeerParty(party){ return Boolean(party && party.isLocal === false); }
eval(source.slice(start, end));

const local = {name: 'ProOpus', qualified_name: 'ProOpus@pro', machine_slug: 'pro', isLocal: true};
const remote = {name: 'WinOpus', qualified_name: 'WinOpus@wsl', machine_slug: 'wsl', isLocal: false};
const otherRemote = {name: 'Gamma', qualified_name: 'Gamma@cluster', machine_slug: 'cluster', isLocal: false};
const converted = remotePairMessage({
  id: 5, ts_unix: 1790000200, ts: '2026-09-22T00:03:20Z', sender: 'ProOpus@pro',
  recipient: 'WinOpus', subject: 'Sent copy', body: 'Outbound body', kind: 'to',
}, 'wsl');
console.log(JSON.stringify({
  local: remotePairQuery(local, remote),
  remote: remotePairQuery(remote, local),
  remoteRemote: remotePairQuery(remote, otherRemote),
  converted,
}));
"""


def test_remote_pair_names_and_message_conversion_use_the_remote_mailbox():
    if not NODE:
        pytest.skip("node is not installed")
    script = (HARNESS.replace("START", json.dumps(START))
              .replace("END", json.dumps(END)))
    result = subprocess.run([NODE, "-e", script, str(MAIL)], text=True,
                            capture_output=True, timeout=30)
    assert result.returncode == 0, result.stderr
    data = json.loads(result.stdout)
    assert data["local"] is None
    assert data["remote"] == {"machine": "wsl", "a": "WinOpus", "b": "ProOpus@pro"}
    assert data["remoteRemote"] == {"machine": "wsl", "a": "WinOpus", "b": "Gamma@cluster"}
    assert data["converted"] == {
        "id": "pair:wsl:5",
        "ts": 1790000200,
        "sender": "ProOpus@pro",
        "recipients": [{"name": "WinOpus", "kind": "to"}],
        "subject": "Sent copy",
        "excerpt": "Outbound body",
        "thread_id": None,
        "body_md": "Outbound body",
    }


def test_selected_cross_machine_edge_merges_the_other_machines_mail(cockpit):
    js, wait, _client, _requests, _enable = cockpit
    stable_roster(js)
    js("OrreryPeerFixture.setEnabled(true)")
    wait("OrreryMail.state().peerEnabled")
    read = js("""(() => {
      const realFetch = window.fetch;
      window.__pairRelay = [];
      window.fetch = (url, options) => {
        const target = String(url);
        if (target.includes('/telemetry/peer-relay/wsl/api/edge-messages')) {
          window.__pairRelay.push(target);
          return Promise.resolve(new Response(JSON.stringify({ok: true, count: 1, messages: [
            {id: 501, ts_unix: 1790000200, sender: 'PairLocal@pro', recipient: 'PairRemote',
             subject: 'Sent copy from wsl', body: 'Outbound body', importance: 'normal',
             thread_id: null, kind: 'to'},
          ]}), {status: 200, headers: {'Content-Type': 'application/json'}}));
        }
        return realFetch(url, options);
      };
      document.dispatchEvent(new CustomEvent('oc:mail', {detail: {messages: [
        {id: 9002, ts: 1790000101, sender: 'PairRemote@wsl',
         recipients: [{name: 'PairLocal', kind: 'to'}], subject: 'Received on pro',
         excerpt: 'Remote to local', importance: 'normal', thread_id: null},
      ]}}));
      document.dispatchEvent(new CustomEvent('oc:filter-mail-pair', {detail: {
        a: 'PairLocal', b: 'PairRemote', aKey: 'v1:pro:1', bKey: 'v1:wsl:2',
        aParty: {key: 'v1:pro:1', name: 'PairLocal', qualified_name: 'PairLocal@pro',
          machine_slug: 'pro', machine_name: 'pro', isLocal: true,
          party: {v: 1, mail_instance_id: 'pro', agent_id: '1'}},
        bParty: {key: 'v1:wsl:2', name: 'PairRemote', qualified_name: 'PairRemote@wsl',
          machine_slug: 'wsl', machine_name: 'wsl', isLocal: false,
          party: {v: 1, mail_instance_id: 'wsl', agent_id: '2'}},
      }}));
      return true;
    })()""")
    assert read is True
    wait("document.querySelector('#mail .mailcards').textContent.includes('Sent copy from wsl')"
         "&&document.querySelector('#mail .mailcards').textContent.includes('Received on pro')")
    result = js("""({
      requests: window.__pairRelay,
      text: document.querySelector('#mail .mailcards').textContent,
    })""")
    assert result["requests"] == [
        "/telemetry/peer-relay/wsl/api/edge-messages?a=PairRemote&b=PairLocal%40pro&limit=100"
    ]
    assert "Sent copy from wsl" in result["text"]
    assert "Received on pro" in result["text"]


@pytest.mark.parametrize("local", [True, False])
def test_edge_summary_yields_to_mailbox_row_but_keeps_resends(cockpit, local):
    js, wait, *_ = cockpit
    stable_roster(js)
    js("""(() => {
      const origin = {name:'Alpha', machine_id:'peer-origin', isLocal:!LOCAL};
      const target = {name:'Beta', machine_id:'peer-desk-two', isLocal:LOCAL};
      window.addMail = id => document.dispatchEvent(new CustomEvent('oc:mail', {detail:{messages:[
        {id:LOCAL?id:'pair:desk-two:'+id, ts:1790000101, sender:'Alpha@origin',
         recipient:'Beta', subject:'Same subject', excerpt:'Mailbox text '+id}
      ]}}));
      window.countRows = () => [...document.querySelectorAll('#mail .mail-subject')]
        .filter(el=>el.textContent==='Same subject').length;
      const snapshot = {
        configured:true, machines:[{id:'peer-origin',slug:'origin',isLocal:!LOCAL},
          {id:'peer-desk-two',slug:'desk-two',isLocal:LOCAL}],
        agents:[origin,target], messages:[{
          id:'peer-edge-desk-two-42-Beta', synthetic:false, shareable:true,
          delivery_state:'delivered', resolution_state:'resolved', created_ts:1790000101,
          sender_party:origin, recipients:[target], subject:'Same subject'
        }]
      };
      const realFetch = window.fetch;
      window.fetch = (url, options) => String(url).includes('/telemetry/peer-snapshot')
        ? Promise.resolve(Response.json(snapshot)) : realFetch(url, options);
      OrreryPeerFixture.setEnabled(true);
    })()""".replace("LOCAL", json.dumps(local)))
    wait("countRows()===1")
    js("addMail(42)")
    wait("document.querySelector('#mail').textContent.includes('Mailbox text 42')")
    assert js("countRows()") == 1
    js("addMail(43)")
    wait("document.querySelector('#mail').textContent.includes('Mailbox text 43')")
    assert js("countRows()") == 2


def test_reselecting_the_same_edge_refetches_new_remote_mail(cockpit):
    js, wait, _client, _requests, _enable = cockpit
    stable_roster(js)
    js("OrreryPeerFixture.setEnabled(true)")
    wait("OrreryMail.state().peerEnabled")
    js("""(() => {
      const realFetch = window.fetch;
      window.__pairRelay = [];
      window.fetch = (url, options) => {
        const target = String(url);
        if (target.includes('/telemetry/peer-relay/wsl/api/edge-messages')) {
          window.__pairRelay.push(target);
          const batch = window.__pairRelay.length;
          return Promise.resolve(new Response(JSON.stringify({ok: true, count: 1, messages: [
            {id: 600 + batch, ts_unix: 1790000200 + batch, sender: 'PairLocal@pro',
             recipient: 'PairRemote', subject: 'Remote batch ' + batch, body: 'New outbound body',
             importance: 'normal', thread_id: null, kind: 'to'},
          ]}), {status: 200, headers: {'Content-Type': 'application/json'}}));
        }
        return realFetch(url, options);
      };
      window.__selectPair = () => document.dispatchEvent(new CustomEvent('oc:filter-mail-pair', {detail: {
        a: 'PairLocal', b: 'PairRemote', aKey: 'v1:pro:1', bKey: 'v1:wsl:2',
        aParty: {key: 'v1:pro:1', name: 'PairLocal', qualified_name: 'PairLocal@pro',
          machine_slug: 'pro', machine_name: 'pro', isLocal: true,
          party: {v: 1, mail_instance_id: 'pro', agent_id: '1'}},
        bParty: {key: 'v1:wsl:2', name: 'PairRemote', qualified_name: 'PairRemote@wsl',
          machine_slug: 'wsl', machine_name: 'wsl', isLocal: false,
          party: {v: 1, mail_instance_id: 'wsl', agent_id: '2'}},
      }}));
      window.__selectPair();
    })()""")
    wait("document.querySelector('#mail .mailcards').textContent.includes('Remote batch 1')")
    js("window.__selectPair()")
    wait("document.querySelector('#mail .mailcards').textContent.includes('Remote batch 2')")
    result = js("""({
      requests: window.__pairRelay,
      text: document.querySelector('#mail .mailcards').textContent,
    })""")
    assert len(result["requests"]) == 2
    assert result["requests"][0] == result["requests"][1]
    assert "Remote batch 1" in result["text"] and "Remote batch 2" in result["text"]
