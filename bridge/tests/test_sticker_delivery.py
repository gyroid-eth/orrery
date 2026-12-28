"""Offline tests for the Windows sticker bridge and its signed HTTP entry."""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import os
import sys
import time
from pathlib import Path

import pytest

BRIDGE = Path(__file__).resolve().parents[1]
if str(BRIDGE) not in sys.path:
    sys.path.insert(0, str(BRIDGE))

from test_conversation_review_regressions import cockpit  # noqa: E402,F401


@pytest.fixture(autouse=True)
def isolated_mail(monkeypatch):
    import orrery_backend as ob
    async def supported():
        return True
    monkeypatch.setattr(ob, "_mail_supports_sync", supported)


class FakePeer:
    def __init__(self):
        self.sent: list[dict] = []

    async def send_json(self, payload):
        self.sent.append(payload)


def signed_body(descriptor, *, request="req-1", question="Question?", detail="Detail",
                sender=None, nonce=None, expires=None, generation=None):
    body = {
        "version": 1,
        "generation": generation if generation is not None else descriptor["generation"],
        "nonce": nonce if nonce is not None else secrets_hex(16),
        "expires": expires if expires is not None else int(time.time()) + 5,
        "sender": sender or {"name": "Example", "id": 12, "instance": "instance-1"},
        "request": request,
        "question": question,
        "detail": detail,
    }
    return sign(descriptor, body)


def sign(descriptor, body):
    canonical = json.dumps(body, sort_keys=True, separators=(",", ":"),
                           ensure_ascii=False).encode("utf-8")
    body["mac"] = hmac.new(bytes.fromhex(descriptor["secret"]), canonical,
                           hashlib.sha256).hexdigest()
    return body


def secrets_hex(n):
    import secrets
    return secrets.token_hex(n)


def read_descriptor(path: Path) -> dict:
    info = os.lstat(path)
    assert info.st_mode & 0o777 == 0o600
    return json.loads(path.read_text(encoding="utf-8"))


async def register_main(app, token_payload, peer=None):
    import orrery_backend as ob
    bridge = app[ob.STICKER_BRIDGE_KEY]
    peer = peer or FakePeer()
    await bridge.register(peer, {"type": "sticker-register", "boot": token_payload["boot"],
                                 "token": token_payload["token"]})
    return peer


@pytest.mark.parametrize("peer_id", [0, 27])
def test_registration_descriptor_and_http_auth(monkeypatch, tmp_path, peer_id):
    from aiohttp.test_utils import TestClient, TestServer
    import orrery_backend as ob

    home = tmp_path / "home"
    home.mkdir(mode=0o700)
    monkeypatch.setenv("AGENTSTACK_HOME", str(home))

    async def scenario():
        app = ob.create_app("tmux", port=8791)
        app.cleanup_ctx.clear()
        app[ob.HTTP_SESSION_KEY] = None
        descriptor_path = home / "runtime" / "sticker-bridge.json"
        async with TestClient(TestServer(app, host="127.0.0.1")) as client:
            # Transfer to the WS connection over HTTP and reject browser callers.
            async with client.post("/telemetry/sticker/main-token", json={}) as resp:
                assert resp.status == 200
                token = await resp.json()
            async with client.post("/telemetry/sticker/main-token", json={},
                                   headers={"Origin": "http://127.0.0.1:8791"}) as resp:
                assert resp.status == 403
            assert token["version"] == 1 and token["boot"] == ob.BACKEND_BOOT_ID
            assert len(token["token"]) == 64
            assert not descriptor_path.exists()

            peer = await register_main(app, token)
            assert app[ob.STICKER_BRIDGE_KEY].main_count == 1
            assert peer.sent[-1]["type"] == "sticker-registered"
            descriptor = read_descriptor(descriptor_path)
            assert set(descriptor) == {"version", "generation", "secret", "url", "sync"}
            assert descriptor["sync"] == 1
            assert descriptor["version"] == 1
            assert descriptor["url"] == "http://127.0.0.1:8791/telemetry/sticker/display"
            # A token is single-use and a missing one is refused.
            other = FakePeer()
            await app[ob.STICKER_BRIDGE_KEY].register(other, {"type": "sticker-register",
                                                         "boot": token["boot"], "token": token["token"]})
            assert other.sent[-1] == {"type": "sticker-register-rejected", "reason": "invalid"}

            # Browser-origin and wrong-key requests never reach the display path.
            body = signed_body(descriptor)
            del body["mac"]
            # A path the app would refuse the whole sticker for, or one from another computer.
            peer_sender = {"name": "Example", "id": 12, "instance": "", "peer_label": "lab"}
            for wrong in ({"file": "plan.md"}, {"file": "/work/../plan.md"}, {"file": "/net/plan.md"}, {"file": "//lab/plan.md"},
                          {"file": "/" + "図" * 400}, {"file": "/a\u0085"}, {"file": "/work/plan.md", "sender": peer_sender, "nonce": "e" * 32}):
                async with client.post("/telemetry/sticker/display", json=sign(descriptor, dict(body, **wrong))) as resp:
                    assert (await resp.json()) == {"status": "invalid"}, wrong
            body = sign(descriptor, dict(body, created=1797809100, file="/work/図 1/plan.md"))
            async with client.post("/telemetry/sticker/display", json=body,
                                   headers={"Origin": "http://127.0.0.1:8791"}) as resp:
                assert resp.status == 403
            tampered = dict(body, question="Changed?")
            async with client.post("/telemetry/sticker/display", json=tampered) as resp:
                assert (await resp.json()) == {"status": "invalid"}
            async with client.post("/telemetry/sticker/display",
                                   json={**body, "extra": True}) as resp:
                assert (await resp.json()) == {"status": "invalid"}

            # A valid request is delivered; ack on the same connection returns shown.
            async def shown():
                task = asyncio.create_task(client.post("/telemetry/sticker/display", json=body))
                while True:
                    await asyncio.sleep(0.01)
                    event = next((m for m in peer.sent if m.get("type") == "sticker-display"), None)
                    if event:
                        break
                assert event["request"] == "req-1"
                assert event["created"] == 1797809100 and event["file"] == "/work/図 1/plan.md"
                assert event["sender"] == {"name": "Example", "id": 12, "instance": "instance-1"}
                assert not {"seconds", "expiresAt"} & set(event)
                await app[ob.STICKER_BRIDGE_KEY].handle_ws(peer, {
                    "type": "sticker-shown", "request": "req-1", "nonce": event["nonce"]})
                response = await task
                return response
            async with await shown() as resp:
                assert (await resp.json()) == {"status": "shown"}

            # Same id, same content does not display again; different content conflicts.
            before = len([m for m in peer.sent if m.get("type") == "sticker-display"])
            async with client.post("/telemetry/sticker/display",
                                   json=signed_body(descriptor)) as resp:
                assert (await resp.json()) == {"status": "shown"}
            assert len([m for m in peer.sent if m.get("type") == "sticker-display"]) == before
            async with client.post("/telemetry/sticker/display",
                                   json=signed_body(descriptor, question="Other?")) as resp:
                assert (await resp.json()) == {"status": "id_conflict"}

            # Closing clears the active card, so a new request can display.
            await app[ob.STICKER_BRIDGE_KEY].handle_ws(peer, {
                "type": "sticker-closed", "request": "req-1",
                "nonce": peer.sent[-1].get("nonce", "")})
            sender = {"name": "Example", "id": peer_id, "instance": "", "peer_label": "lab"}
            next_body = signed_body(descriptor, request="req-2", sender=sender)
            for invalid in [dict(next_body, sender=dict(sender, peer_label="other")),
                            signed_body(descriptor, sender=dict(sender, peer_label="a@b")),
                            signed_body(descriptor, sender=dict(sender, id=-1)),
                            signed_body(descriptor, sender=dict(sender, id=True)),
                            signed_body(descriptor, sender=dict(sender, instance="local")),
                            signed_body(descriptor, sender=dict(sender, file="sample"))]:
                async with client.post("/telemetry/sticker/display", json=invalid) as resp:
                    assert (await resp.json()) == {"status": "invalid"}
            task = asyncio.create_task(client.post("/telemetry/sticker/display", json=next_body))
            while True:
                await asyncio.sleep(0.01)
                event = next((m for m in peer.sent
                              if m.get("type") == "sticker-display" and m.get("request") == "req-2"), None)
                if event:
                    break
            await app[ob.STICKER_BRIDGE_KEY].handle_ws(peer, {
                "type": "sticker-shown", "request": "req-2", "nonce": event["nonce"]})
            assert event["sender"] == sender
            async with await task as resp:
                assert (await resp.json()) == {"status": "shown"}

            # Replayed nonce and stale generation are invalid.
            replayed = signed_body(descriptor, request="req-3", nonce=body["nonce"])
            async with client.post("/telemetry/sticker/display", json=replayed) as resp:
                assert (await resp.json()) == {"status": "invalid"}
            stale = signed_body(descriptor, request="req-4", generation="old")
            async with client.post("/telemetry/sticker/display", json=stale) as resp:
                assert (await resp.json()) == {"status": "invalid"}

            # Disconnect removes the descriptor and stops deliveries.
            app[ob.STICKER_BRIDGE_KEY].disconnect(peer)
            assert not descriptor_path.exists()
            async with client.post("/telemetry/sticker/display",
                                   json=signed_body(descriptor, request="req-5")) as resp:
                assert (await resp.json()) == {"status": "app_offline"}


    asyncio.run(scenario())


def test_timeout_failure_and_two_mains(monkeypatch, tmp_path):
    import orrery_backend as ob

    home = tmp_path / "home"
    home.mkdir(mode=0o700)
    monkeypatch.setenv("AGENTSTACK_HOME", str(home))
    monkeypatch.setattr(ob, "STICKER_SHOWN_TIMEOUT", 0.05)

    async def scenario():
        bridge = ob.StickerBridge(8791)
        token = bridge.mint_token()
        peer = FakePeer()
        await bridge.register(peer, {"type": "sticker-register", "boot": token["boot"],
                                     "token": token["token"]})
        descriptor = read_descriptor(home / "runtime" / "sticker-bridge.json")
        body = signed_body(descriptor, request="timeout-1")
        status = await bridge.deliver(body, "digest-1")
        assert status == "unconfirmed"
        # A late ack does not change the Mail result.
        event = peer.sent[-1]
        await bridge.handle_ws(peer, {"type": "sticker-shown", "request": "timeout-1",
                                      "nonce": event["nonce"]})
        assert bridge.deliver
        # Closing the unconfirmed card releases the active slot.
        await bridge.handle_ws(peer, {"type": "sticker-closed", "request": "timeout-1",
                                      "nonce": event["nonce"]})
        # Second main removes the descriptor and refuses delivery.
        token2 = bridge.mint_token()
        other = FakePeer()
        await bridge.register(other, {"type": "sticker-register", "boot": token2["boot"],
                                      "token": token2["token"]})
        assert not (home / "runtime" / "sticker-bridge.json").exists()
        assert await bridge.deliver(signed_body(descriptor, request="two-1"), "digest-2") == "display_failed"
        bridge.disconnect(other)
        assert (home / "runtime" / "sticker-bridge.json").exists()
        # Showed failure resolves and releases the active slot.
        new_descriptor = read_descriptor(home / "runtime" / "sticker-bridge.json")
        task = asyncio.create_task(bridge.deliver(
            signed_body(new_descriptor, request="fail-1"), "digest-3"))
        while not any(m.get("request") == "fail-1" for m in peer.sent):
            await asyncio.sleep(0.01)
        shown = next(m for m in peer.sent if m.get("request") == "fail-1")
        await bridge.handle_ws(peer, {"type": "sticker-show-failed", "request": "fail-1",
                                      "nonce": shown["nonce"]})
        assert await task == "display_failed"
        uncertain = signed_body(new_descriptor, request="uncertain")
        task = asyncio.create_task(bridge.deliver(uncertain, "digest-4"))
        await asyncio.sleep(0)
        await bridge.handle_ws(peer, {"type": "sticker-show-failed", "request": "uncertain",
                                      "nonce": bridge._active.nonce, "error": "unconfirmed"})
        assert await task == "unconfirmed"
        count = len(peer.sent)
        assert await bridge.deliver(uncertain, "digest-4") == "unconfirmed"
        assert len(peer.sent) == count
        assert (home / "runtime" / "sticker-bridge.json").exists()
        bridge.close()
        assert not (home / "runtime" / "sticker-bridge.json").exists()

    asyncio.run(scenario())


def test_unbound_backend_preserves_registered_main(tmp_path, monkeypatch):
    import orrery_backend as ob

    monkeypatch.setenv("AGENTSTACK_HOME", str(tmp_path))
    path = tmp_path / "runtime" / "sticker-bridge.json"

    async def scenario():
        owner = ob.StickerBridge(12345)
        try:
            await owner.register(FakePeer(), owner.mint_token())
            published = read_descriptor(path)
            assert published["sync"] == 1
            # create_app also runs in tests and before a duplicate launch
            # discovers the port is already in use.
            other = ob.create_app("tmux", port=owner.port)
            other[ob.STICKER_BRIDGE_KEY].close()
            assert owner.main_count == 1 and path.exists()
            assert read_descriptor(path) == published
        finally:
            owner.close()
        assert not path.exists()

    asyncio.run(scenario())


def test_stale_descriptor_is_removed_only_after_binding_its_port(tmp_path, monkeypatch):
    from aiohttp import web
    import orrery_backend as ob

    home = tmp_path / "home"
    runtime = home / "runtime"
    runtime.mkdir(parents=True, mode=0o700)
    home.chmod(0o700)
    stale = runtime / "sticker-bridge.json"
    stale.write_text(json.dumps({"version": 1, "generation": "old", "secret": "00" * 32,
                                 "url": "http://127.0.0.1:8791/telemetry/sticker/display"}),
                     encoding="utf-8")
    stale.chmod(0o600)
    monkeypatch.setenv("AGENTSTACK_HOME", str(home))
    monkeypatch.setattr(ob.cockpit_service, "write_service_record", lambda **_: None)

    def announce(port):
        app = web.Application()
        app[ob.STICKER_BRIDGE_KEY] = ob.StickerBridge(port)
        return ob._record_when_listening(app)

    listen = announce(8791)
    assert stale.exists()
    announce(12345)("listening")
    assert stale.exists()
    listen("listening")
    assert not stale.exists()
    # A symlink at the descriptor path is never followed or removed.
    target = runtime / "target.json"
    target.write_text("keep", encoding="utf-8")
    stale.symlink_to(target)
    announce(8791)("listening")
    assert stale.is_symlink() and target.exists()


def test_sticker_win_static_delivery(tmp_path, monkeypatch):
    from aiohttp.test_utils import TestClient, TestServer
    import orrery_backend as ob

    win = tmp_path / "sticker-win"
    win.mkdir()
    (win / "index.html").write_text("<html>sticker</html>", encoding="utf-8")
    (win / "stickers.js").write_text("/* js */", encoding="utf-8")
    outside = tmp_path / "secret.txt"
    outside.write_text("secret", encoding="utf-8")
    (win / "link.txt").symlink_to(outside)
    monkeypatch.setattr(ob, "STICKER_WIN_DIR", win)
    home = tmp_path / "home"
    home.mkdir(mode=0o700)
    monkeypatch.setenv("AGENTSTACK_HOME", str(home))

    async def scenario():
        app = ob.create_app("tmux")
        app.cleanup_ctx.clear()
        app[ob.HTTP_SESSION_KEY] = None
        async with TestClient(TestServer(app, host="127.0.0.1")) as client:
            async with client.get("/sticker-win/") as resp:
                assert resp.status == 200
                assert await resp.text() == "<html>sticker</html>"
            async with client.get("/sticker-win/stickers.js") as resp:
                assert resp.status == 200
            for path in ("/sticker-win/../secret.txt", "/sticker-win/%2e%2e/secret.txt",
                         "/sticker-win/link.txt", "/sticker-win/missing"):
                async with client.get(path) as resp:
                    assert resp.status == 404, path

    asyncio.run(scenario())


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__]))


def test_windows_sticker_creation_label():
    import shutil
    import subprocess

    if not shutil.which("node"):
        pytest.skip("requires Node.js")
    source = (Path(__file__).parents[2] / "app/sticker-win/stickers.js").read_text()
    start = source.index("function stickerCreatedLabel(")
    subprocess.run(["node", "-e", source[start:source.index("function updateCardHeading(", start)] + """
        const assert = require('node:assert/strict');
        assert.equal(stickerCreatedLabel(1797809100), '12/21 08:25');
        assert.equal(stickerCreatedLabel(0), '');
        assert.equal(stickerCreatedLabel(undefined), '');
        assert.equal(stickerCreatedLabel(null), '');
    """], check=True)


def test_cockpit_sticker_delivery_and_reply(monkeypatch):
    import shutil
    import subprocess
    import unittest

    if not shutil.which("node"):
        raise unittest.SkipTest("requires Node.js")
    html = (BRIDGE / "cockpit.html").read_text(encoding="utf-8")
    start = "const stickerRecords=new Map();"
    end = "function readRemoteEntryBase64(file){"
    code = html[html.index("function peerStickerRoute("):html.index(end, html.index(start))]
    script = r"""
const assert=require('node:assert/strict');
const sent=[],invokes=[],replyCalls=[];
const saved=new Map(),sessionStorage={setItem:(k,v)=>saved.set(k,v),getItem:k=>saved.get(k),removeItem:k=>saved.delete(k)};
const agents={
  Example:{name:'Example',mail_instance_id:'instance-a',mail_agent_id:12,agent_id:12,provider:'codex'},
  Example2:{name:'Example2',mail_instance_id:'instance-a',mail_agent_id:13,agent_id:13,provider:'openai'},
};
let socket={readyState:1,send:data=>sent.push(JSON.parse(data))};
const pins={Example:'pin-Example',Example2:'pin-Example2'};
const location={search:''};
const OrreryDemo={on:false,mask:text=>'masked:'+text,parseWords:v=>String(v||'').split(',').filter(Boolean),
  storedWords:()=>[],storedLocations:()=>false};
let fetchMode='ok';
async function fetch(path){
  assert.equal(path,'/telemetry/identity');
  if(fetchMode==='fail')return {ok:false};
  return {ok:true,json:async()=>({users:['person'],hosts:['machine']})};
}
let probeResult=null,uncertain=false;
function appInvoke(){return async (name,args)=>{
  if(name==='sticker_probe'){
    if(!probeResult)throw Error('unsupported');
    return probeResult;
  }
  invokes.push([name,args]);
  if(name==='sticker_registration_token')return {boot:'boot-1',token:'token-1'};
  if(name==='sticker_show'&&uncertain)return {status:'unconfirmed'};
  if(name==='sticker_show')return {requestId:args.request.requestId,status:'shown',windowLabel:'stack'};
  if(name==='sticker_reply_result')return null;
};}
function currentAgentNamed(name){return agents[name]||null;}
function providerPresentation(agent){return {provider:{asset:agent&&agent.provider==='openai'?'openai':'openai'}};}
async function sendStickerReply(req){
  replyCalls.push(req);
  if(req.pin===undefined)return {status:'ready',pin:pins[req.session],face:'face-'+req.session};
  return {status:'accepted'};
}
const nonce=c=>c.repeat(64);
const iid=c=>'s'+c.repeat(32);
const lastShow=()=>invokes.filter(([name])=>name==='sticker_show').at(-1)[1].request;
""" + code + r"""
(async()=>{
  // Registration syncs Demo as an object (false when off) and sends the token.
  await registerStickerMain(socket);
  assert.deepEqual(invokes[0],['sticker_demo',{demo:{active:false,blocked:false,users:[],hosts:[],words:[],hideLocations:false}}]);
  assert.deepEqual(sent[0],{type:'sticker-register',probe:true,boot:'boot-1',token:'token-1'});
  await receiveStickerProbe({nonce:nonce('a')});
  assert.deepEqual(sent.pop(),{type:'sticker-probe-result',nonce:nonce('a'),idle_seconds:null});
  probeResult={idle_seconds:1.25,extra:'discard'};
  await receiveStickerProbe({nonce:nonce('b')});
  assert.deepEqual(sent.pop(),{type:'sticker-probe-result',nonce:nonce('b'),idle_seconds:1.25});
  probeResult={status:'app_offline'};
  await receiveStickerProbe({nonce:nonce('c')});
  assert.deepEqual(sent.pop(),{type:'sticker-probe-result',nonce:nonce('c'),status:'app_offline'});
  // Unknown sender and bad nonce never call the native window.
  await receiveStickerDisplay({request:'r0',nonce:nonce('a'),
    sender:{name:'Other',id:1,instance:'instance-a'},question:'Q?',detail:null,seconds:600});
  assert.equal(sent.at(-1).type,'sticker-show-failed');
  // Normal display captures the pin at presentation and acks with the Mail id.
  await receiveStickerDisplay({request:'r1',nonce:nonce('b'),
    sender:{name:'Example',id:12,instance:'instance-a'},question:'Question?',detail:'Detail',created:1797809100,file:'/work/plan.md',seconds:600});
  assert.equal(replyCalls[0].session,'Example');
  assert.equal(replyCalls[0].pin,undefined);
  const show=lastShow();
  assert.equal(show.requestId,iid('b'));
  assert.equal(show.agent,'Example');
  assert.equal(show.title,'Example');
  assert.equal(show.attachmentsEnabled,false);
  assert.equal('seconds' in show,false);
  assert.equal(show.face,'face-Example');
  const eventTime=show.items[0].eventTime;
  assert.equal(new Date(eventTime).toISOString(),eventTime);
  assert.deepEqual(show.items,[{id:iid('b'),text:'Question?',detail:'Detail',created:1797809100,file:'/work/plan.md',eventID:'sticker:moment:v1',eventTime}]);
  assert.deepEqual(sent.at(-1),{type:'sticker-shown',request:'r1',nonce:nonce('b')});
  // Reply uses the display-scoped id and the pinned destination; attachments
  // are refused and keep the draft.
  const before=replyCalls.length;
  assert.equal(await receiveStickerReply({requestId:iid('b'),id:iid('b'),text:'Yes',files:[{path:'/x'}]}),'invalid');
  assert.equal(replyCalls.length,before);
  assert.equal(await receiveStickerReply({requestId:iid('b'),id:iid('b'),text:'Yes',files:[]}),'accepted');
  const call=replyCalls.at(-1);
  assert.equal(call.session,'Example');
  assert.equal(call.pin,'pin-Example');
  assert.equal(call.question,'Question?');
  assert.equal(call.text,'Yes');
  assert.deepEqual(call.files,[]);
  assert.deepEqual(invokes.at(-1),['sticker_reply_result',{requestId:iid('b'),id:iid('b'),status:'accepted'}]);
  // Close clears the record and still tells the backend the Mail request id.
  receiveStickerClosed({requestId:iid('b'),id:iid('b'),reason:'dismissed'});
  assert.deepEqual(sent.at(-1),{type:'sticker-closed',request:'r1',nonce:nonce('b')});
  assert.equal(await receiveStickerReply({requestId:iid('b'),id:iid('b'),text:'Late',files:[]}),'unavailable');
  // No pin at presentation means the reply is unavailable, not re-pinned on send.
  pins.Example=null;
  await receiveStickerDisplay({request:'r2',nonce:nonce('c'),
    sender:{name:'Example',id:12,instance:'instance-a'},question:'Second?',detail:null,seconds:600});
  assert.equal(lastShow().requestId,iid('c'));
  const count=replyCalls.length;
  assert.equal(await receiveStickerReply({requestId:iid('c'),id:iid('c'),text:'Hi',files:[]}),'unavailable');
  assert.equal(replyCalls.length,count);
  receiveStickerClosed({requestId:iid('c'),id:iid('c'),reason:'expired'});
  pins.Example='pin-Example';
  // Demo passes the original text plus mask metadata and a display name.
  OrreryDemo.on=true;
  const syncKey='{"origin_instance":"instance-a","request_id":"req3","sender_id":12}';
  const sync='{"key":'+syncKey+',"revision":9223372036854775807}';
  await receiveStickerDisplay({request:'r3',nonce:nonce('d'),sync,syncKey,
    sender:{name:'Example',id:12,instance:'instance-a'},question:'Ask Example?',detail:null,seconds:600});
  const demoShow=lastShow();
  assert.equal(demoShow.sync,sync);
  assert.ok(!JSON.stringify(demoShow.items).includes('origin_instance'));
  assert.equal(demoShow.requestId,iid('d'));
  assert.equal(demoShow.agent,'Example');
  assert.equal(demoShow.title,'masked:Example');
  assert.equal(demoShow.displayAgent,'masked:Example');
  assert.equal(demoShow.items[0].text,'Ask Example?');
  assert.equal(demoShow.items[0].eventID,'sticker:moment:v1');
  assert.ok(Number.isFinite(Date.parse(demoShow.items[0].eventTime)));
  assert.deepEqual(demoShow.mask,{active:true,blocked:false,users:['person'],hosts:['machine'],
    words:[],hideLocations:false});
  receiveStickerClosed({requestId:iid('d'),id:iid('d'),reason:'dismissed'});
  for(const program of ['claude','codex','dsh','hermes','agy']){
    agents.Example.program=program;
    for(const demo of [true,false]){
      OrreryDemo.on=demo;
      await receiveStickerDisplay({request:'r3',nonce:nonce('d'),sync,syncKey,
        sender:{name:'Example',id:12,instance:'instance-a'},question:'Review?',detail:null});
      assert.equal(lastShow().sync,sync);
      assert.equal(lastShow().title,demo?'masked:Example':'Example');
      receiveStickerClosed({requestId:iid('d'),id:iid('d'),reason:'dismissed'});
    }
  }
  delete agents.Example.program;
  for(const demo of [true,false]){
    OrreryDemo.on=demo;
    const instance='instance-a',id='9223372036854775807';
    const key='{"origin_instance":"instance-a","request_id":"wide","sender_id":'+id+'}';
    const beforeWide=replyCalls.length;
    await receiveStickerDisplay({request:'wide',nonce:nonce('d'),sync:'{"key":'+key+',"revision":1}',syncKey:key,
      sender:{name:'Example',id,instance},question:'Review?',detail:null});
    const wide=lastShow();
    assert.equal(wide.replyReady,false);
    assert.equal(wide.items[0].forwardedFrom,'Sticker@local');
    assert.equal(wide.title,demo?'masked:Sticker@local':'Sticker@local');
    assert.ok(!JSON.stringify([wide.title,wide.items]).includes(instance));
    assert.equal(replyCalls.length,beforeWide);
    receiveStickerClosed({requestId:iid('d'),id:iid('d'),reason:'dismissed'});
    // The file is not shown. The card says so when the words leave room for it.
    for(const [words,shown] of [['Pick one: A | B','This sticker cannot open its file. Pick one: A | B'],
        [null,'This sticker cannot open its file.'],['Pick one: '+'a'.repeat(196)+' | B',null]]){
      await receiveStickerDisplay({request:'wide',nonce:nonce('d'),sync:'{"key":'+key+',"revision":1}',syncKey:key,
        sender:{name:'Example',id,instance},question:'Review?',detail:words,file:'/work/plan.md'});
      const item=lastShow().items[0];
      assert.equal('file' in item,false);
      assert.equal(item.detail,shown??words);
      receiveStickerClosed({requestId:iid('d'),id:iid('d'),reason:'dismissed'});
    }
  }
  OrreryDemo.on=true;
  // If the identity cannot be loaded, Demo falls back to pre-masked text.
  fetchMode='fail';
  await receiveStickerDisplay({request:'r4',nonce:nonce('e'),
    sender:{name:'Example',id:12,instance:'instance-a'},question:'Ask Example?',detail:'Detail',seconds:600});
  const fallback=lastShow();
  assert.deepEqual(fallback.mask,{active:true,blocked:true,users:[],hosts:[],words:[],
    hideLocations:false});
  assert.equal(fallback.displayAgent,'masked:Example');
  assert.equal(fallback.items[0].text,'masked:Ask Example?');
  assert.equal(fallback.items[0].detail,'masked:Detail');
  receiveStickerClosed({requestId:iid('e'),id:iid('e'),reason:'dismissed'});
  const replyCount=replyCalls.length;
  await receiveStickerDisplay({request:'verified',nonce:nonce('9'),
    sender:{name:'Example',id:0,instance:'',peer_label:'lab'},question:'Peer?'});
  assert.equal(lastShow().title,'masked:Example@lab');
  assert.equal(lastShow().items[0].forwardedFrom,'Example@lab');
  assert.equal(lastShow().verifiedPeer,true);
  assert.equal(lastShow().agent,null);
  assert.equal(lastShow().replyReady,false);
  assert.equal(await stickerRecords.get(iid('9')).peerPin,null);
  assert.equal(replyCalls.length,replyCount);
  uncertain=true;
  await receiveStickerDisplay({request:'uncertain',nonce:nonce('8'),
    sender:{name:'Example',id:0,instance:'',peer_label:'lab'},question:'Peer?'});
  assert.equal(sent.at(-1).error,'unconfirmed');
  uncertain=false;
  // A slow proof must not delay display or optimistically enable an editor.
  let resolveProof;
  peerStickerPin=()=>new Promise(resolve=>{resolveProof=resolve});
  const showPeer=c=>receiveStickerDisplay({request:'peer'+c,nonce:nonce(c),
    sender:{name:'Example',id:3,instance:'',peer_label:'lab'},question:'Peer?'});
  const ready=()=>invokes.filter(([name])=>name==='sticker_peer_ready');
  await showPeer('6');
  assert.equal(sent.at(-1).type,'sticker-shown');
  assert.equal(lastShow().replyReady,false);
  resolveProof(null);
  await new Promise(setImmediate);
  assert.equal(ready().length,0);
  await showPeer('7');
  peerStickerRoute=()=>({identity:'original'});
  resolveProof({identity:'original',pin:'proof'});
  await new Promise(setImmediate);
  assert.deepEqual(ready(),[['sticker_peer_ready',{requestId:iid('7')}]]);
  stickerRecords.clear();
  const restored=stickerReplyRecord({requestId:iid('7')});
  assert.deepEqual(restored.peerPin,{identity:'original',pin:'proof'});
  assert.equal(restored.question,'Peer?');
  assert.equal(restored.peerSender,'Example@lab');
  assert.equal(stickerReplyRecord({requestId:iid('7')}),restored);
  receiveStickerClosed({requestId:iid('6')});
  receiveStickerClosed({requestId:iid('7')});
  assert.equal(stickerReplyRecord({requestId:iid('7')}),null);
  const write=sessionStorage.setItem;
  sessionStorage.setItem=()=>{throw Error('storage full')};
  await showPeer('8');
  resolveProof({identity:'original',pin:'proof'});
  await new Promise(setImmediate);
  assert.equal(ready().length,1);
  sessionStorage.setItem=write;
  receiveStickerClosed({requestId:iid('8')});
  // Same name and id from another Mail instance is a peer display: no local
  // pin, face, reply destination or local Reader.
  OrreryDemo.on=false;
  fetchMode='ok';
  const beforePeer=replyCalls.length;
  await receiveStickerDisplay({request:'r5',nonce:nonce('f'),
    sender:{name:'Example',id:12,instance:'instance-other'},question:'Peer?',detail:'Detail',seconds:600});
  const peerShow=lastShow();
  assert.equal(peerShow.requestId,iid('f'));
  assert.equal(peerShow.agent,null);
  assert.equal(peerShow.title,'Example@instance-other');
  assert.equal(peerShow.replyReady,false);
  assert.equal(peerShow.attachmentsEnabled,false);
  assert.equal('face' in peerShow,false);
  assert.deepEqual(peerShow.items,[{id:iid('f'),text:'Peer?',detail:'Detail',
    forwardedFrom:'Example@instance-other'}]);
  assert.equal('provider' in peerShow,false);
  assert.equal('forwardedProvider' in peerShow.items[0],false);
  assert.equal(replyCalls.length,beforePeer);
  assert.deepEqual(sent.at(-1),{type:'sticker-shown',request:'r5',nonce:nonce('f')});
  assert.equal(await receiveStickerReply({requestId:iid('f'),id:iid('f'),text:'No',files:[]}),'unavailable');
  assert.equal(replyCalls.length,beforePeer);
  receiveStickerClosed({requestId:iid('f'),id:iid('f'),reason:'dismissed'});
  // The same Mail request id from two senders gets distinct display ids, so
  // both display and each reply stays with its own sender.
  await receiveStickerDisplay({request:'same',nonce:nonce('1'),
    sender:{name:'Example',id:12,instance:'instance-a'},question:'Old?',detail:null,seconds:600});
  await receiveStickerDisplay({request:'same',nonce:nonce('2'),
    sender:{name:'Example2',id:13,instance:'instance-a'},question:'New?',detail:null,seconds:600});
  const shown=invokes.filter(([name])=>name==='sticker_show').slice(-2).map(([,a])=>a.request);
  assert.equal(shown[0].requestId,iid('1'));
  assert.equal(shown[1].requestId,iid('2'));
  assert.notEqual(shown[0].requestId,shown[1].requestId);
  assert.equal(await receiveStickerReply({requestId:iid('1'),id:iid('1'),text:'Old reply',files:[]}),'accepted');
  assert.equal(replyCalls.at(-1).session,'Example');
  assert.equal(replyCalls.at(-1).pin,'pin-Example');
  assert.equal(await receiveStickerReply({requestId:iid('2'),id:iid('2'),text:'New reply',files:[]}),'accepted');
  assert.equal(replyCalls.at(-1).session,'Example2');
  assert.equal(replyCalls.at(-1).pin,'pin-Example2');
  receiveStickerClosed({requestId:iid('1'),id:iid('1'),reason:'dismissed'});
  assert.deepEqual(sent.at(-1),{type:'sticker-closed',request:'same',nonce:nonce('1')});
  // Demo sync sends the mask object, and fail-closed blocked when identity fails.
  OrreryDemo.on=true;
  fetchMode='ok';
  await registerStickerMain(socket);
  assert.deepEqual(invokes.filter(([name])=>name==='sticker_demo').at(-1)[1].demo,
    {active:true,blocked:false,users:['person'],hosts:['machine'],words:[],hideLocations:false});
  fetchMode='fail';
  await registerStickerMain(socket);
  assert.deepEqual(invokes.filter(([name])=>name==='sticker_demo').at(-1)[1].demo,
    {active:true,blocked:true,users:[],hosts:[],words:[],hideLocations:false});
})().catch(error=>{console.error(error);process.exitCode=1});
"""
    result = subprocess.run(["node", "-e", script], text=True, capture_output=True, timeout=20)
    assert result.returncode == 0, result.stderr


def test_websocket_registers_verified_main_and_disconnect_removes_descriptor(monkeypatch, tmp_path):
    from aiohttp import web
    from aiohttp.test_utils import TestClient, TestServer
    import orrery_backend as ob

    home = tmp_path / "home"
    home.mkdir(mode=0o700)
    monkeypatch.setenv("AGENTSTACK_HOME", str(home))

    async def session_list(_tmux):
        return []

    class Manager:
        async def handle_message(self, *_args, **_kwargs):
            return None

        async def disconnect(self, *_args, **_kwargs):
            return None

    async def scenario():
        app = web.Application()
        app[ob.BACKEND_ACTIVITY_KEY] = ob.BackendActivity()
        app[ob.SESSION_ACTION_PEERS_KEY] = set()
        app[ob.STICKER_BRIDGE_KEY] = ob.StickerBridge(8791)
        app[ob.BRIDGE_MANAGER_KEY] = Manager()
        app[ob.TMUX_BIN_KEY] = ob.LegacyTargetBoundary("tmux")
        app.router.add_get("/ws", ob.websocket_handler)
        monkeypatch.setattr(ob, "shared_session_list", session_list)
        descriptor = home / "runtime" / "sticker-bridge.json"
        async with TestClient(TestServer(app, host="127.0.0.1")) as client:
            token = app[ob.STICKER_BRIDGE_KEY].mint_token()
            async with client.ws_connect("/ws") as ws:
                first = await ws.receive_json()
                assert first["type"] == "sessions"
                await ws.send_json({"type": "sticker-register", "boot": token["boot"],
                                    "token": token["token"]})
                registered = await ws.receive_json()
                assert registered == {"type": "sticker-registered",
                                      "boot": token["boot"]}
                assert descriptor.exists()
                assert app[ob.STICKER_BRIDGE_KEY].main_count == 1
            # Give the server handler a moment to run its finally block.
            for _ in range(100):
                if not descriptor.exists():
                    break
                await asyncio.sleep(0.01)
            assert not descriptor.exists()
            assert app[ob.STICKER_BRIDGE_KEY].main_count == 0
        app[ob.STICKER_BRIDGE_KEY].close()

    asyncio.run(scenario())


async def _wait_display(peer, request):
    for _ in range(100):
        event = next((m for m in peer.sent
                      if m.get("type") == "sticker-display" and m.get("request") == request), None)
        if event:
            return event
        await asyncio.sleep(0.01)
    raise AssertionError("display event was not delivered")


def test_next_sticker_after_shown_is_delivered_without_closing_first(monkeypatch, tmp_path):
    import orrery_backend as ob

    home = tmp_path / "home"
    home.mkdir(mode=0o700)
    monkeypatch.setenv("AGENTSTACK_HOME", str(home))

    async def scenario():
        bridge = ob.StickerBridge(8791)
        token = bridge.mint_token()
        peer = FakePeer()
        await bridge.register(peer, {"type": "sticker-register", "boot": token["boot"],
                                     "token": token["token"]})
        descriptor = read_descriptor(home / "runtime" / "sticker-bridge.json")
        first_body = signed_body(descriptor, request="first", question="First?")
        first = asyncio.create_task(bridge.deliver(first_body, "digest-first"))
        first_event = await _wait_display(peer, "first")
        await bridge.handle_ws(peer, {"type": "sticker-shown", "request": "first",
                                      "nonce": first_event["nonce"]})
        assert await first == "shown"
        # No sticker-closed: a second request with a new id displays and is shown.
        second_body = signed_body(descriptor, request="second", question="Second?")
        second = asyncio.create_task(bridge.deliver(second_body, "digest-second"))
        second_event = await _wait_display(peer, "second")
        assert second_event["nonce"] != first_event["nonce"]
        # A late ack for the first id cannot resolve the second request.
        await bridge.handle_ws(peer, {"type": "sticker-shown", "request": "first",
                                      "nonce": first_event["nonce"]})
        await asyncio.sleep(0.02)
        assert not second.done()
        await bridge.handle_ws(peer, {"type": "sticker-shown", "request": "second",
                                      "nonce": second_event["nonce"]})
        assert await second == "shown"
        bridge.close()

    asyncio.run(scenario())


def test_same_request_id_after_shown_is_idempotent_without_redisplay(monkeypatch, tmp_path):
    import orrery_backend as ob

    home = tmp_path / "home"
    home.mkdir(mode=0o700)
    monkeypatch.setenv("AGENTSTACK_HOME", str(home))

    async def scenario():
        bridge = ob.StickerBridge(8791)
        token = bridge.mint_token()
        peer = FakePeer()
        await bridge.register(peer, {"type": "sticker-register", "boot": token["boot"],
                                     "token": token["token"]})
        descriptor = read_descriptor(home / "runtime" / "sticker-bridge.json")
        body = signed_body(descriptor, request="same", question="Same?")
        first = asyncio.create_task(bridge.deliver(body, "digest-same"))
        event = await _wait_display(peer, "same")
        await bridge.handle_ws(peer, {"type": "sticker-shown", "request": "same",
                                      "nonce": event["nonce"]})
        assert await first == "shown"
        displays = len([m for m in peer.sent if m.get("type") == "sticker-display"])
        assert await bridge.deliver(signed_body(descriptor, request="same",
                                                question="Same?"), "digest-same") == "shown"
        assert len([m for m in peer.sent if m.get("type") == "sticker-display"]) == displays
        assert await bridge.deliver(signed_body(descriptor, request="same",
                                                question="Changed?"), "digest-changed") == "id_conflict"
        assert len([m for m in peer.sent if m.get("type") == "sticker-display"]) == displays
        bridge.close()

    asyncio.run(scenario())

    asyncio.run(scenario())


def test_display_event_has_no_expiry_and_shown_releases_slot(monkeypatch, tmp_path):
    import orrery_backend as ob

    home = tmp_path / "home"
    home.mkdir(mode=0o700)
    monkeypatch.setenv("AGENTSTACK_HOME", str(home))

    async def scenario():
        bridge = ob.StickerBridge(8791)
        token = bridge.mint_token()
        peer = FakePeer()
        await bridge.register(peer, {"type": "sticker-register", "boot": token["boot"],
                                     "token": token["token"]})
        descriptor = read_descriptor(home / "runtime" / "sticker-bridge.json")
        task = asyncio.create_task(bridge.deliver(
            signed_body(descriptor, request="no-expiry"), "digest-no-expiry"))
        event = await _wait_display(peer, "no-expiry")
        assert not {"seconds", "expiresAt", "expires"} & set(event)
        await bridge.handle_ws(peer, {"type": "sticker-shown", "request": "no-expiry",
                                      "nonce": event["nonce"]})
        assert await task == "shown"
        # Only the pending delivery slot was bounded; no expiry timer stays
        # attached to the displayed card and another request can arrive.
        assert bridge._active is None
        bridge.close()

    asyncio.run(scenario())


def test_signed_screen_probe(monkeypatch, tmp_path):
    from aiohttp.test_utils import TestClient, TestServer
    import orrery_backend as ob

    monkeypatch.setenv("AGENTSTACK_HOME", str(tmp_path))

    async def scenario():
        app = ob.create_app("tmux", port=12345)
        app.cleanup_ctx.clear()
        app[ob.HTTP_SESSION_KEY] = None
        bridge = app[ob.STICKER_BRIDGE_KEY]
        async with TestClient(TestServer(app)) as client:
            old = await register_main(app, bridge.mint_token())
            assert await bridge.probe() == {"idle_seconds": None}
            bridge.disconnect(old)
            peer = FakePeer()
            await bridge.register(peer, {**bridge.mint_token(), "probe": True})
            descriptor = read_descriptor(tmp_path / "runtime" / "sticker-bridge.json")

            def signed(**updates):
                return sign(descriptor, {
                    "version": 1, "kind": "sticker-probe-v1",
                    "generation": descriptor["generation"], "nonce": secrets_hex(16),
                    "expires": int(time.time()) + 5, **updates,
                })

            async def post(body):
                async with client.post(ob.STICKER_BRIDGE_ROUTE, json=body) as response:
                    return await response.json()

            body = signed()
            for invalid in ({**body, "mac": "0" * 64}, signed(expires=0),
                            signed(generation="stale"), signed(extra=True)):
                assert await post(invalid) == {"status": "invalid"}
            assert len(peer.sent) == 1

            pending = asyncio.create_task(post(body))
            async with asyncio.timeout(2):
                while len(peer.sent) == 1:
                    await asyncio.sleep(0.001)
            event = peer.sent[-1]
            assert event["type"] == "sticker-probe"
            reply = {"type": "sticker-probe-result", "nonce": event["nonce"],
                     "idle_seconds": 2.75, "extra": "discard"}
            await bridge.handle_ws(old, reply)
            await bridge.handle_ws(peer, {**reply, "nonce": "wrong"})
            for value in (-1, True, float("nan"), float("inf"), "3"):
                await bridge.handle_ws(peer, {**reply, "idle_seconds": value})
            assert not bridge._probe[1].done()
            concurrent = asyncio.create_task(bridge.probe())
            await asyncio.sleep(0)
            await bridge.handle_ws(peer, reply)
            assert await pending == {"idle_seconds": 2.75}
            assert await concurrent == {"idle_seconds": 2.75}
            assert len(peer.sent) == 2
            assert await post(body) == {"status": "invalid"}
            locked = asyncio.create_task(bridge.probe())
            while len(peer.sent) < 3 and not locked.done():
                await asyncio.sleep(0.001)
            await bridge.handle_ws(peer, reply)
            await bridge.handle_ws(peer, {"type": "sticker-probe-result",
                                          "nonce": peer.sent[-1]["nonce"],
                                          "status": "app_offline"})
            assert await locked == {"status": "app_offline"}
            assert await post(signed()) == {"status": "app_offline"}
            assert bridge._probe is None
            task = asyncio.create_task(bridge.probe())
            await asyncio.sleep(0)
            bridge.disconnect(peer)
            assert await task == {"status": "app_offline"}

    asyncio.run(scenario())


@pytest.mark.parametrize("instance", ["a"*32, "abcdef01-2345-4678-9abc-def012345678"])
def test_peer_sticker_reply_pins_and_refusals(instance):
    import shutil
    import subprocess

    if not shutil.which("node"):
        pytest.skip("requires Node.js")
    html = (BRIDGE / "cockpit.html").read_text(encoding="utf-8")

    def part(start, end):
        pos = html.index(start)
        return html[pos:html.index(end, pos)]

    code = "\n".join([
        part("function peerStickerTarget(", "async function openPeerStickerReader("),
        part("function validStickerFiles(", "// Resolve only from the authenticated display."),
        part("function peerStickerRoute(", "const stickerMaskOff="),
        part("function macStickerBindings(", "// Cards last checked"),
        part("async function acquireRemoteTerminalSession(", "async function uploadRemoteAttachments("),
        part("function withReference(", "function clearDeliveredDraft("),
        part("async function relayRemotePrompt(", "async function sendRemoteTabPrompt("),
        part("function remoteTextRefusal(", "async function relayRemoteBatch("),
    ])
    script = r"""
const assert=require('node:assert/strict');
const instance='""" + instance + r"""';
const machine={peer_id:'Lab',id:'peer-Lab',mail_instance_id:instance,slug:'lab',isLocal:false,
  connection:{state:'connected',directory_stale:false}};
const agent={name:'Example',peer_id:'Lab',machine_id:machine.id,mail_instance_id:instance,isLocal:false,agent_id:'3',running:true};
const soloSession=false,remoteTabs=new Map();
const disk=new Map(),localStorage={getItem:k=>disk.get(k)??null,setItem:(k,v)=>disk.set(k,v)};
let peerSnapshotPending=0,peerSnapshotCurrent=true,peerSnapshotSettled=false;
const peerLatestSnapshot={configured:true,machines:[machine],agents:[agent]};
const window={OrreryPeerFixture:{isEnabled:()=>true}},document={hidden:false};
const remoteTabKeyOf=()=> 'Example@lab',remoteMachineRecordFor=()=>({offline:false});
const programForRecord=()=> 'codex',trackPrompt=()=>({publish(){},cancel(){}});
const stickerTrace=()=>{};
const calls=[];
let supported='fresh-managed-pane',targetId=3,drift='';
let revision='first',legacy=false,ambiguous=false,disconnect=false,commits=0,prepared='';
async function fetch(url,opts){
  const op=url.split('/').pop();
  calls.push(op);
  if(op==='targets')assert.deepEqual(JSON.parse(opts.body),{epoch:'epoch',name:'Example',
    mail_instance_id:instance,mail_agent_id:3});
  const target={name:'Example',choice:'pane',revision,mail_instance_id:instance,mail_agent_id:targetId};
  const payload={terminal:{enabled:true,epoch:'epoch',supported},
    targets:{epoch:'epoch',targets:ambiguous?[target,target]:[target],truncated:false},
    preview:{epoch:'epoch',target},prepare:{epoch:'epoch',target,state:'prepared',confirmation:'ok',intent:'send'},
    commit:{state:'accepted'}}[op];
  if(op===drift){
    if(op==='targets')payload.epoch='other';
    else target.mail_agent_id++;
  }
  if(op==='prepare'){
    payload.text=prepared=JSON.parse(opts.body).text;
    if(disconnect)machine.connection.state='offline';
    if(legacy)return {status:404,ok:false,json:async()=>null};
  }
  if(op==='commit')commits++;
  return {ok:true,status:200,json:async()=>payload};
}
""" + code + r"""
(async()=>{
  const p={requestId:'display',peerSender:'Example@Lab',question:'Original?'};
  for(const invalid of [machine.id,'peer-wsl',instance.toUpperCase(),instance.slice(1),instance+'0','g'+instance.slice(1),'legacy']){
    machine.mail_instance_id=agent.mail_instance_id=invalid;
    assert.equal(await peerStickerPin(p.peerSender,3),null);
  }
  assert.equal(peerStickerTarget({peerSender:p.peerSender}).agent,agent);
  machine.mail_instance_id=agent.mail_instance_id=instance;
  assert.equal(await peerStickerPin(p.peerSender,3,'other'),null);
  agent.machine_id=instance;
  assert.equal(await peerStickerPin(p.peerSender,3),null);
  agent.machine_id=machine.id;
  assert.equal(await peerStickerPin(p.peerSender,0),null);
  agent.agent_id='4';
  assert.equal(await peerStickerPin(p.peerSender,3),null);
  assert.deepEqual(calls,[]);
  agent.agent_id='3';
  supported='legacy-managed-pane';
  await assert.rejects(peerStickerPin(p.peerSender,3));
  assert.deepEqual(calls.splice(0),['terminal']);
  supported='fresh-managed-pane';
  targetId=4;
  await assert.rejects(peerStickerPin(p.peerSender,3));
  assert.deepEqual(calls.splice(0),['terminal','targets']);
  targetId=3;
  for(drift of ['targets','preview'])await assert.rejects(peerStickerPin(p.peerSender,3));
  drift='';
  const record={...p,verifiedPeer:true,senderId:3,peerPin:peerStickerPin(p.peerSender,3)};
  stickerRecords.set(p.requestId,record);
  const {pin,status}=await macPeerStickerReply(p);
  assert.equal(status,'ready');
  assert(!JSON.stringify([...disk]).includes(p.question));
  // The native card outlives the cockpit. A new socket probes without a draft.
  stickerRecords.clear();
  assert.equal((await macPeerStickerReply(p)).pin,pin);
  stickerRecords.clear(); // Same socket after a WebView reload goes straight to submit.
  const submit=async fields=>(await macPeerStickerReply({...p,pin,text:'One\nTwo',files:[],...fields})).status;
  assert.equal(await submit({peerSender:'Example@lab'}),'unavailable');
  assert.equal(await submit({question:'Changed?'}),'unavailable');
  assert.equal(await submit({files:[{path:'private'}]}),'invalid');
  agent.agent_id='4';
  assert.equal(await submit(),'unavailable');
  agent.agent_id='3';
  revision='replacement';
  assert.equal(await submit(),'changed');
  revision='first';
  ambiguous=true;
  assert.equal(await submit(),'unavailable');
  ambiguous=false;
  legacy=true;
  assert.equal(await submit(),'refused');
  legacy=false;
  drift='prepare';
  assert.equal(await submit(),'refused');
  drift='';
  disconnect=true;
  assert.equal(await submit(),'refused');
  assert.equal(await submit(),'unavailable');
  disconnect=false;
  machine.connection.state='connected';
  // During a poll the page still holds the old roster. A sender that restarted
  // under the same name is refused by what its own computer reports.
  peerSnapshotPending=1;peerSnapshotCurrent=false;peerSnapshotSettled=true;
  targetId=4;
  assert.equal(await submit(),'unavailable');
  targetId=3;
  revision='replacement';
  assert.equal(await submit(),'changed');
  revision='first';
  drift='prepare';
  assert.equal(await submit(),'refused');
  drift='';
  assert.equal(commits,0);
  assert.equal(await submit(),'accepted');
  peerSnapshotPending=0;peerSnapshotCurrent=true;
  assert.equal(prepared,'[Sticker] Original?\n\nOne\nTwo');
  stickerRecords.clear();
  assert.equal(await submit(),'unavailable');
  assert.equal(commits,1);
  // legacy-managed-pane + instance_identity: true works with Demo OFF and Demo ON,
  // while legacy-managed-pane without instance_identity stays blocked.
  calls.length=0;
  supported='legacy-managed-pane';
  let instanceIdentity=false;
  const baseFetch=fetch;
  fetch=async(url,opts)=>{
    const op=url.split('/').pop();
    if(op==='terminal'){
      assert.equal(opts?.headers?.['X-ORRERY-Mobile-Instance-Identity'],'1');
      calls.push(op);
      return {ok:true,status:200,json:async()=>({enabled:true,epoch:'epoch',supported,
        ...(instanceIdentity?{instance_identity:true}:{})})};
    }
    if(op==='targets'){
      assert.equal(opts?.headers?.['X-ORRERY-Mobile-Instance-Identity'],'1');
    }
    return baseFetch(url,opts);
  };
  await assert.rejects(peerStickerPin(p.peerSender,3));
  assert.deepEqual(calls.splice(0),['terminal']);
  instanceIdentity=true;
  const legacyRecord={...p,requestId:'legacy-inst-off',verifiedPeer:true,senderId:3,peerPin:peerStickerPin(p.peerSender,3)};
  stickerRecords.set(legacyRecord.requestId,legacyRecord);
  const legacyProbe=await macPeerStickerReply(legacyRecord);
  assert.equal(legacyProbe.status,'ready');
  assert.equal((await macPeerStickerReply({...legacyRecord,pin:legacyProbe.pin,text:'Legacy reply',files:[]})).status,'accepted');
  assert.equal(prepared,'[Sticker] Original?\n\nLegacy reply');
  assert.equal(commits,2);
  // Demo mode ON masks display while keeping real peer sticker direct reply working.
  const demoRecord={...p,requestId:'legacy-inst-demo',verifiedPeer:true,senderId:3,displayQuestion:'Masked?',
    peerPin:peerStickerPin(p.peerSender,3)};
  stickerRecords.set(demoRecord.requestId,demoRecord);
  const demoProbe=await macPeerStickerReply({...demoRecord,question:'Masked?'});
  assert.equal(demoProbe.status,'ready');
  stickerRecords.clear();
  assert.equal((await macPeerStickerReply({...demoRecord,question:'Masked?',pin:demoProbe.pin,text:'Real reply text',files:[]})).status,'accepted');
  assert.equal(prepared,'[Sticker] Original?\n\nReal reply text');
  assert.equal(commits,3);
})().catch(error=>{console.error(error);process.exitCode=1});
"""
    subprocess.run(["node", "-e", script], check=True, timeout=10)


def test_peer_sticker_pin_survives_a_roster_poll_and_a_slow_relay():
    import shutil
    import subprocess

    if not shutil.which("node"):
        pytest.skip("requires Node.js")
    html = (BRIDGE / "cockpit.html").read_text(encoding="utf-8")

    def part(start, end):
        pos = html.index(start)
        return html[pos:html.index(end, pos)]

    code = (part("function peerStickerTarget(", "async function openPeerStickerReader(")
            + part("function peerStickerRoute(", "const stickerMaskOff="))
    subprocess.run(["node", "-e", r"""
const assert=require('node:assert/strict');
const instance='a'.repeat(32);
const machine={peer_id:'Lab',id:'peer-Lab',mail_instance_id:instance,slug:'lab',isLocal:false,
  connection:{state:'connected',directory_stale:false}};
const agent={name:'Example',peer_id:'Lab',machine_id:machine.id,mail_instance_id:instance,isLocal:false,agent_id:3,running:true};
const soloSession=false,remoteTabs=new Map(),toasts=[];
let peerSnapshotPending=1,peerSnapshotCurrent=false,peerSnapshotSettled=true;
const peerLatestSnapshot={configured:true,machines:[machine],agents:[agent]};
const window={OrreryPeerFixture:{isEnabled:()=>true}},document={hidden:false};
const remoteTabKeyOf=()=>'Example@lab',remoteMachineRecordFor=()=>({offline:false}),programForRecord=()=>'codex';
const showToast=text=>toasts.push(text);
let now=0,tries=0,failures=0,code='';
Date.now=()=>now;
globalThis.setTimeout=(fn,ms)=>{now+=ms;queueMicrotask(fn);};
const limit={aborted:false};
AbortSignal.timeout=ms=>{assert.ok(ms<30000);return limit;};
async function acquireRemoteTerminalSession(tab,steer,signal,options){
  tries++;assert.equal(signal,limit);assert.equal(options.signedAgentId,3);
  if(failures-->0)throw Object.assign(Error('relay'),{code});
  return {mode:'mobile_input',epoch:'epoch',revision:'first'};
}
""" + code + r"""
const record={requestId:'r',peerSender:'Example@Lab',question:'Q?',verifiedPeer:true,senderId:3,syncOrigin:instance};
stickerRecords.set('r',record);
const pin=()=>{now=tries=0;return awaitPeerStickerPin(record);};
(async()=>{
  // A roster poll in flight neither hides the editor nor weakens Reader's check.
  assert.ok((await pin()).pin);assert.equal(tries,1);
  assert.match(peerStickerTarget({peerSender:'Example@Lab'}).error,/updating/);
  // A roster that was not current before the poll is still refused.
  peerSnapshotSettled=false;assert.equal(peerStickerRoute('Example@Lab',3),null);peerSnapshotSettled=true;
  // A slow relay is asked again.
  failures=3;assert.ok((await pin()).pin);assert.equal(tries,4);
  assert.deepEqual(toasts,[]);
  // Another agent or another Mail instance never gets a pin, and it ends in time.
  agent.agent_id=4;assert.equal(await pin(),null);assert.equal(tries,0);assert.ok(now<=25500);agent.agent_id=3;
  agent.mail_instance_id=machine.mail_instance_id='b'.repeat(32);
  assert.equal(await pin(),null);assert.equal(tries,0);
  agent.mail_instance_id=machine.mail_instance_id=instance;
  assert.match(toasts.at(-1),/could not be verified.*phone stickers/);
  // A computer that forbids input is not asked repeatedly.
  failures=1;code='input_disabled';assert.equal(await pin(),null);assert.equal(tries,1);
  assert.match(toasts.at(-1),/input is off/);
  assert.equal(toasts.length,3);
  // A computer without Phone access is retried, then named as the cause.
  failures=99;code='mobile_relay_unavailable';assert.equal(await pin(),null);assert.ok(tries>1);
  assert.equal(toasts.pop(),'Replies need Phone access on the sending computer. Answer in Reader.');
  // Only once per computer.
  failures=99;assert.equal(await pin(),null);assert.equal(toasts.length,3);
  // A closed card stops the retries without a message.
  stickerRecords.clear();failures=9;code='';assert.equal(await pin(),null);assert.equal(tries,1);
  assert.equal(toasts.length,3);
})().catch(error=>{console.error(error);process.exitCode=1});
"""], check=True, timeout=10)


def test_a_refused_registration_is_tried_once_more_with_a_fresh_token(cockpit):
    js, wait, *_ = cockpit
    wait("typeof registerStickerMain==='function'&&typeof handle==='function'")
    js("""clearTimeout(reconnectTimer);scheduleReconnect=()=>{};window.sent=[];window.tokens=0;
      window.fake=()=>({readyState:WebSocket.OPEN,send(raw){sent.push(JSON.parse(raw));},close(){}});
      appInvoke=()=>async name=>name==='sticker_registration_token'?{boot:'boot-1',token:'token-'+(++tokens)}:null;
      socket=fake();void registerStickerMain(socket);""")
    wait('sent.length===1')
    js("handle({type:'sticker-register-rejected',reason:'invalid'})")
    wait('sent.length===2')
    assert js('sent.map(m=>[m.type,m.token])') == [['sticker-register', 'token-1'], ['sticker-register', 'token-2']]
    # A backend that keeps refusing is not asked again on this connection.
    js("handle({type:'sticker-register-rejected',reason:'invalid'})")
    time.sleep(.2)
    assert js('sent.length') == 2
    js("socket=fake();handle({type:'sticker-register-rejected',reason:'invalid'})")
    wait('sent.length===3')
