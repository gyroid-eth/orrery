"""Isolated desktop reconciliation with an ephemeral signed Mail endpoint."""
import asyncio
import hashlib
import json
import shlex
import shutil
import subprocess
import time
import uuid

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from test_sticker_delivery import BRIDGE, FakePeer, register_main, secrets_hex, sign, signed_body
import orrery_backend as ob


KEY = dict(origin_instance="instance-1", sender_id=12, request_id="req-1")
SYNC = dict(key=KEY, revision=2**63-1)


@pytest.fixture(autouse=True)
def isolated_mail(monkeypatch):
    monkeypatch.setenv("AGENTSTACK_MCP_URL", "disabled:")


@pytest.mark.parametrize("supported", [False, True])
def test_registration_negotiates_descriptor_once(monkeypatch, tmp_path, supported):
    monkeypatch.setenv("AGENTSTACK_HOME", str(tmp_path))

    async def scenario():
        probes = []
        async def endpoint(request):
            probes.append(await request.json())
            return web.json_response({"code":400},status=400) if supported else web.Response(status=404)

        app = web.Application()
        app.router.add_post("/telemetry/sticker/sync", endpoint)
        async with TestServer(app) as server:
            monkeypatch.setenv("AGENTSTACK_MCP_URL",str(server.make_url("/mcp")))
            bridge = ob.StickerBridge(1234)
            peer = FakePeer()
            await bridge.register(peer,bridge.mint_token())
            descriptor = json.loads((tmp_path/"runtime/sticker-bridge.json").read_text())
            expected = {"version","secret","url","generation"}
            if supported:
                expected.add("sync")
                assert descriptor["sync"] == 1
            assert set(descriptor) == expected
            # Both descriptors must still accept legacy, unsynchronized cards.
            display = signed_body(descriptor)
            task = asyncio.create_task(bridge.deliver(display,"fixture"))
            async with asyncio.timeout(2):
                while peer.sent[-1]["type"] != "sticker-display":
                    await asyncio.sleep(.005)
            event = peer.sent[-1]
            assert "sync" not in event
            await bridge.handle_ws(peer,dict(type="sticker-shown",request=event["request"],nonce=event["nonce"]))
            assert await task == "shown"
            assert probes == [[]]
            bridge.close()
    asyncio.run(scenario())


@pytest.mark.parametrize("environment", [None, "AGENTSTACK_MCP_URL", "MCP_URL"])
def test_registration_finds_the_installed_mail_endpoint(monkeypatch, tmp_path, environment):
    monkeypatch.setenv("AGENTSTACK_HOME", str(tmp_path))
    monkeypatch.delenv("AGENTSTACK_MCP_URL")
    monkeypatch.delenv("MCP_URL", raising=False)

    async def scenario():
        probes = []

        def mail(label):
            async def endpoint(request):
                probes.append(label)
                return web.json_response({"code":400},status=400)

            app = web.Application()
            app.router.add_post("/telemetry/sticker/sync", endpoint)
            return TestServer(app)

        async with mail("env.sh") as installed, mail("environment") as explicit:
            url = str(installed.make_url("/mcp"))
            (tmp_path/"env.sh").write_text("export AGENTSTACK_MCP_URL="+shlex.quote(url)+"\n")
            if environment:
                monkeypatch.setenv(environment, str(explicit.make_url("/mcp")))
            bridge = ob.StickerBridge(1234)
            await bridge.register(FakePeer(), bridge.mint_token())
            descriptor = json.loads((tmp_path/"runtime/sticker-bridge.json").read_text())
            assert descriptor["sync"] == 1
            assert probes == ["environment" if environment else "env.sh"]
            bridge.close()

    asyncio.run(scenario())


@pytest.mark.parametrize("env_sh", [
    None,
    "export AGENTSTACK_PORT=8770\n",
    "# export AGENTSTACK_MCP_URL=http://127.0.0.1:9/mcp\n",
    "export AGENTSTACK_MCP_URL='unterminated\n",
])
def test_mail_endpoint_default_without_an_installed_value(monkeypatch, tmp_path, env_sh):
    monkeypatch.setenv("AGENTSTACK_HOME", str(tmp_path))
    monkeypatch.delenv("AGENTSTACK_MCP_URL")
    monkeypatch.delenv("MCP_URL", raising=False)
    if env_sh is not None:
        (tmp_path/"env.sh").write_text(env_sh)
    assert ob._mail_sync_url() == "http://127.0.0.1:18765/telemetry/sticker/sync"


def test_signed_sync(monkeypatch, tmp_path):
    monkeypatch.setenv("AGENTSTACK_HOME", str(tmp_path))

    async def scenario():
        app = ob.create_app("tmux", port=0)
        app.cleanup_ctx.clear()
        app[ob.HTTP_SESSION_KEY] = None
        bridge = app[ob.STICKER_BRIDGE_KEY]
        calls = []
        state = "pending"
        wrong = None

        async def mail(request):
            assert request.content_type == "application/json" and 0 < request.content_length <= 2048
            assert not request.query and not {"origin", "transfer-encoding", "sec-fetch-site"} & {
                k.lower() for k in request.headers}
            data = await request.json()
            if data == []:
                return web.json_response({"code":400},status=400)
            mac = data.pop("mac")
            assert sign(desc, data)["mac"] == mac
            assert data["generation"] == desc["generation"] and data["kind"] == "sticker-sync-v1"
            assert data["version"] == 1 and 0 <= data["expires"] - int(time.time()) <= 5
            assert data["key"] == KEY
            fields = {"version","kind","generation","action","key","nonce","mac","expires"}
            if data["action"] != "check":
                fields.update(("operation_id","revision"))
                assert data["revision"] == SYNC["revision"]
                assert uuid.UUID(data["operation_id"]).version == 4
            assert set(data) == fields
            calls.append(data)
            result = dict(kind=data["kind"], generation=data["generation"], nonce=data["nonce"],
                          code=200, state=state)
            if wrong:
                result[wrong] = "wrong"
            sign(desc, result)
            if wrong == "mac":
                result["mac"] = "0"*64
            return web.json_response(result)

        ledger = web.Application()
        ledger.router.add_post("/telemetry/sticker/sync", mail)
        async with TestServer(ledger) as server, TestClient(TestServer(app)) as client:
            monkeypatch.setenv("AGENTSTACK_MCP_URL", str(server.make_url("/mcp")))
            peer = await register_main(app, bridge.mint_token())
            desc = dict(generation=bridge.generation, secret=bridge.secret)
            for wrong in ("mac", "generation", "nonce", "code", "kind"):
                assert await bridge.sync("check", SYNC) == "unknown"
            wrong = None
            calls.clear()

            async def post(body):
                async with client.post(ob.STICKER_BRIDGE_ROUTE, json=body) as res:
                    assert res.status == 200
                    return (await res.json())["status"]

            def close(**kwargs):
                fields = dict(version=1,kind=ob.SYNC_KIND,action="close",key=KEY,
                              generation=bridge.generation,nonce=secrets_hex(16),expires=int(time.time())+5)
                fields.update(kwargs)
                return sign(desc,fields)

            def display(metadata=SYNC):
                body = signed_body(desc)
                del body["mac"]
                return sign(desc,dict(body,sync=metadata))

            for bad in (close(question="extra"),close(generation="old"),close(expires=0),
                        close(key=dict(KEY,sender_id=True)),dict(close(),mac="0"*64),
                        display(dict(SYNC,revision=0)),display(dict(SYNC,key=dict(KEY,sender_id=13))),
                        display(dict(SYNC,key=dict(KEY,origin_instance="other")))):
                assert await post(bad) == "invalid"
            assert not calls
            task = asyncio.create_task(post(display()))
            async with asyncio.timeout(3):
                while peer.sent[-1]["type"] != "sticker-display":
                    await asyncio.sleep(.005)
            event = peer.sent[-1]
            assert json.loads(event["sync"]) == SYNC
            await bridge.sync_request(peer,dict(action="check",sync=event["sync"],ticket="helper"))
            assert peer.sent[-1]["status"] == "pending" and len(calls) == 1
            await bridge.handle_ws(peer,dict(type="sticker-shown",request=event["request"],nonce=event["nonce"]))
            assert await task == "shown"
            for other in (dict(KEY,origin_instance="other"),dict(KEY,sender_id=13),dict(KEY,request_id="other")):
                assert await post(close(key=other)) == "closed"
                assert json.loads(peer.sent[-1]["key"]) == other
            assert await bridge.sync("check",SYNC) == "pending"
            signed = close()
            assert await post(signed) == "closed"
            assert await post(signed) == "invalid"
            assert await post(close()) == "closed"
            assert await post(display()) == "display_failed"
            assert [c["action"] for c in calls] == ["check","check"]

            for action, state in (("reply","replied"),("dismiss","dismissed")):
                bridge._resolved.clear()
                calls.clear()
                await bridge.handle_ws(FakePeer(),dict(type="sticker-sync",action=action,sync=event["sync"]))
                assert not calls
                operation_id = str(uuid.uuid4())
                await bridge.handle_ws(peer,dict(type="sticker-sync",action=action,sync=event["sync"],operation_id=operation_id))
                await asyncio.gather(*bridge._sync_tasks)
                assert calls[0]["operation_id"] == operation_id
                assert [c["action"] for c in calls] == [action]
                assert peer.sent[-1]["status"] == "closed"

            bridge._resolved.clear()
            wrong = "nonce"
            calls.clear()
            operation_id = str(uuid.uuid4())
            receipt = dict(type="sticker-sync",action="reply",sync=event["sync"],operation_id=operation_id)
            await bridge.sync_request(peer,receipt)
            assert peer.sent[-1]["status"] == "unknown"
            assert len(calls) == 2 and calls[0]["operation_id"] == calls[1]["operation_id"]
            assert calls[0]["nonce"] != calls[1]["nonce"]
            bridge.disconnect(peer)
            await bridge.handle_ws(peer,receipt)
            assert len(calls) == 2
            wrong, state = None, "replied"
            replacement = await register_main(app,bridge.mint_token())
            desc = dict(generation=bridge.generation,secret=bridge.secret)
            await bridge.sync_request(replacement,receipt)
            assert replacement.sent[-1]["status"] == "closed"
            assert [c["operation_id"] for c in calls] == [operation_id]*3
            assert calls[-1]["generation"] != calls[0]["generation"]
            assert len({c["nonce"] for c in calls}) == len({c["mac"] for c in calls}) == 3

    asyncio.run(scenario())


def test_peer_route_and_generation(monkeypatch, tmp_path):
    async def supported():
        return True
    monkeypatch.setattr(ob,"_mail_supports_sync",supported)
    monkeypatch.setenv("AGENTSTACK_HOME", str(tmp_path))

    async def scenario():
        app = ob.create_app("tmux", port=0)
        app.cleanup_ctx.clear()
        app[ob.HTTP_SESSION_KEY] = None
        bridge = app[ob.STICKER_BRIDGE_KEY]
        key = dict(KEY, sender_id=2**63-1)
        sender = dict(name="Example", id=key["sender_id"], instance="", peer_label="lab")
        route = json.dumps(["lab", sender["id"], key["request_id"]], separators=(",",":"))
        request = "peer-" + hashlib.sha256(route.encode()).hexdigest()
        metadata = dict(SYNC,key=key)
        calls = []

        async def mail(secret, generation, message):
            calls.append(message)
            return dict(code=200,state="pending" if len(calls)==1 else "replied")

        monkeypatch.setattr(ob,"_mail_sync",mail)
        async with TestClient(TestServer(app)) as client:
            peer = await register_main(app,bridge.mint_token())
            desc = dict(generation=bridge.generation,secret=bridge.secret)

            async def post(route):
                body = signed_body(desc,request=route,sender=sender)
                del body["mac"]
                async with client.post(ob.STICKER_BRIDGE_ROUTE,json=sign(desc,dict(body,sync=metadata))) as res:
                    return (await res.json())["status"]

            assert await post(key["request_id"]) == "invalid"
            assert not calls
            task = asyncio.create_task(post(request))
            async with asyncio.timeout(2):
                while peer.sent[-1]["type"] != "sticker-display":
                    await asyncio.sleep(.005)
            display = peer.sent[-1]
            assert display["sender"]["id"] == str(key["sender_id"])
            assert json.loads(display["sync"]) == metadata
            await bridge.handle_ws(peer,dict(type="sticker-shown",request=display["request"],nonce=display["nonce"]))
            assert await task == "shown"
            bridge.disconnect(peer)
            new_peer = await register_main(app,bridge.mint_token())
            assert bridge.generation != desc["generation"]
            await bridge.handle_ws(new_peer,dict(type="sticker-sync",action="check",sync=display["sync"]))
            await asyncio.gather(*bridge._sync_tasks)
            assert new_peer.sent[-1]["status"] == "closed"
            assert calls == [dict(action="check",key=key)]*2

    asyncio.run(scenario())


def test_close_wins_over_delayed_check(monkeypatch, tmp_path):
    async def supported():
        return True
    monkeypatch.setattr(ob,"_mail_supports_sync",supported)
    monkeypatch.setenv("AGENTSTACK_HOME", str(tmp_path))

    async def scenario():
        bridge = ob.StickerBridge(0)
        peer = FakePeer()
        await bridge.register(peer, dict(bridge.mint_token(),type="sticker-register"))

        async def delayed(secret, generation, message):
            bridge.mark_closed(message["key"])
            return dict(code=200,state="pending")

        monkeypatch.setattr(ob,"_mail_sync",delayed)
        assert await bridge.sync("check",SYNC) == "closed"
        bridge._resolved.clear()
        actions = []

        async def conflict(secret, generation, message):
            actions.append(message["action"])
            return dict(code=409) if len(actions) == 1 else dict(code=200,state="dismissed")

        monkeypatch.setattr(ob,"_mail_sync",conflict)
        assert await bridge.sync("reply",SYNC) == "closed"
        assert actions == ["reply","check"]
        bridge.close()

    asyncio.run(scenario())


def test_signed_close_removes_windows_card_after_missed_eval(monkeypatch, tmp_path):
    """Real signed bridge, cockpit and rendered stack. Stub the Tauri IPC boundary."""
    from tools.browser_startup import chrome_command, chrome_page, find_chrome
    from tools.theme_axis_browser_test import _WebSocket

    chrome = find_chrome()
    if not chrome:
        pytest.skip("requires Chromium")
    monkeypatch.setenv("AGENTSTACK_HOME", str(tmp_path))

    async def supported():
        return True

    monkeypatch.setattr(ob, "_mail_supports_sync", supported)

    async def send_close():
        bridge = ob.StickerBridge(0)
        peer = FakePeer()
        await bridge.register(peer, dict(bridge.mint_token(), type="sticker-register"))
        app = web.Application()
        app[ob.STICKER_BRIDGE_KEY] = bridge
        app.router.add_post(ob.STICKER_BRIDGE_ROUTE, ob.sticker_display)
        desc = json.loads((tmp_path / "runtime/sticker-bridge.json").read_text())
        body = sign(desc, dict(version=1, generation=desc["generation"], nonce=secrets_hex(16),
                               expires=int(time.time()) + 5, kind=ob.SYNC_KIND,
                               action="close", key=KEY))
        async with TestClient(TestServer(app)) as client:
            response = await client.post(ob.STICKER_BRIDGE_ROUTE, json=body)
            assert response.status == 200
        bridge.close()
        assert peer.sent[-1]["type"] == "sticker-sync-close"
        return peer.sent[-1]["key"]

    key = asyncio.run(send_close())
    html = (BRIDGE / "cockpit.html").read_text()
    code = html[html.index("const stickerChecks="):html.index("async function registerStickerMain(")]
    view = BRIDGE.parent / "app/sticker-win/stickers.js"
    dismiss = (BRIDGE.parent / "app/src-tauri/src/dismiss-synced-card.js").read_text()
    script = f"""
document.body.innerHTML='<div id="sticker-root"></div>';
{view.read_text()}
const hint={json.dumps(key)}, expected={json.dumps(ob._canonical(KEY))};
const dismiss={dismiss};
{code}
""" + r"""
const stickerRecords=new Map(), results=[];
const socket={readyState:1,send(raw){
  const m=JSON.parse(raw);
  if(m.stage==='close-invoke')results.push(m.result);
}};
const ui=window.OrreryStickers;
const count=()=>document.querySelector('.sticker-header-title').dataset.count;
ui.render({oneList:true,items:[{id:'legacy',text:'same'},{id:'r2:0',text:'same'}]});
const before=count();
// Lose the first UI update, then let the native script use the real renderer.
const original=ui.dismissCard;
ui.dismissCard=()=>{ui.dismissCard=original;};
let routed=true;
function appInvoke(){return async (command,{action,key})=>{
  if(command!=='sticker_sync'||action!=='close'||key!==expected)throw Error('bad command');
  if(!routed)return [{outcome:'unmatched'}];
  if(!dismiss('r2:0'))return [{outcome:'retry'}];
  routed=false;
  return [{outcome:'removed'}];
};}
(async()=>{
  await closeSyncedSticker(hint);
  const after=count();
  const ids=[...document.querySelectorAll('.sticker-card')].map(c=>c.dataset.id);
  await closeSyncedSticker(hint);
  return [before,after,ids,results];
})();
"""
    profile = tmp_path / "profile"
    profile.mkdir()
    with chrome_page(chrome_command(chrome, profile, 0), profile, 0) as page:
        client = _WebSocket(page["webSocketDebuggerUrl"])
        try:
            result = client.call("Runtime.evaluate", expression=script, awaitPromise=True, returnByValue=True)
        finally:
            client.socket.close()
    assert "exceptionDetails" not in result, result.get("exceptionDetails")
    assert result["result"]["value"] == ["2", "1", ["legacy"], ["retry", "removed", "unmatched"]]


def test_close_steps_leave_one_line_each(monkeypatch, tmp_path, capsys):
    async def supported():
        return True
    monkeypatch.setattr(ob,"_mail_supports_sync",supported)
    monkeypatch.setenv("AGENTSTACK_HOME", str(tmp_path))

    async def scenario():
        bridge = ob.StickerBridge(0)
        peer = FakePeer()
        await bridge.register(peer, dict(bridge.mint_token(),type="sticker-register"))
        app = web.Application()
        app[ob.STICKER_BRIDGE_KEY] = bridge
        app.router.add_post(ob.STICKER_BRIDGE_ROUTE, ob.sticker_display)
        descriptor = json.loads((tmp_path/"runtime/sticker-bridge.json").read_text())
        async with TestClient(TestServer(app)) as client:
            def close(generation=descriptor["generation"]):
                return sign(descriptor, dict(version=1, generation=generation, nonce=secrets_hex(16),
                                             expires=int(time.time())+5, kind=ob.SYNC_KIND,
                                             action="close", key=KEY))
            assert '"stage": "main-registered"' in capsys.readouterr().err
            forged = dict(close(), mac="0" * 64)
            for body in (close("stale"), forged, close()):
                await client.post(ob.STICKER_BRIDGE_ROUTE, json=body)
        assert peer.sent[-1]["type"] == "sticker-sync-close"
        text = peer.sent[-1]["key"]
        free = "dummy-secret /private/path\nsecond line " + "x" * 500
        for stage, result in (("close-invoke", free), ("close-enter", "accepted"),
                              ("close-invoke", "error"), ("close-invoke", "retry"),
                              ("close-invoke", "removed"), ("close-invoke", "unmatched")):
            await bridge.handle_ws(peer, dict(type="sticker-trace", stage=stage, key=text,
                                              result=result))
        await bridge.handle_ws(peer, dict(type="sticker-trace", stage="other", key=text))
        await bridge.handle_ws(FakePeer(), dict(type="sticker-trace", stage="close-enter", key=text))
        await bridge.sync_request(peer, dict(action="check", sync=json.dumps(SYNC), ticket="t"))
        bridge.disconnect(peer)
        logged = capsys.readouterr().err
        rows = [json.loads(line.split("[orrery sticker] ", 1)[1])
                for line in logged.splitlines() if line.startswith("[orrery sticker] ")]
        assert [(r["stage"], r.get("result", r.get("reason"))) for r in rows] == [
            ("close-rejected", "generation"), ("close-rejected", "signature"),
            ("close-request", None), ("close-send", "sent"), ("cockpit-close-invoke", None),
            ("cockpit-close-enter", None), ("cockpit-close-invoke", "error"),
            ("cockpit-close-invoke", "retry"), ("cockpit-close-invoke", "removed"),
            ("cockpit-close-invoke", "unmatched"),
            ("sync-request", None), ("main-gone", None)]
        assert rows[0]["key"] is None and rows[1]["key"] is None
        assert len({r["key"] for r in rows[2:-1]}) == 1 and len(rows[2]["key"]) == 8
        assert len({r["peer"] for r in rows[3:]}) == 1
        assert rows[-2]["status"] == "closed"
        assert "dummy-secret" not in logged and "private" not in logged and "xxxx" not in logged
        assert KEY["origin_instance"] not in logged and descriptor["secret"] not in logged
        bridge.close()

    asyncio.run(scenario())


@pytest.mark.skipif(not shutil.which("node"), reason="requires Node.js")
def test_windows_failed_dismiss_keeps_card_without_a_connection():
    js = (BRIDGE.parent / "app/sticker-win/stickers.js").read_text()
    code = js[js.index("let closeNative = null;"):js.index("function toggleFold()")]
    subprocess.run(["node", "-e", code + r"""
const assert=require('node:assert/strict');
const state={items:[{id:'card'}]},runtime={},errors=[];
const voice=null; // The extracted dismiss handler runs without active dictation.
const getRuntime=()=>runtime;
const setFileUnavailable=(id,message)=>errors.push([id,message]);
let attempts=0;
closeNative=async id=>{attempts++;throw Error('receipt storage unavailable')};
(async()=>{
  for(let n=1;n<=2;n++){
    dismissCard('card');
    dismissCard('card');
    await new Promise(setImmediate);
    assert.equal(attempts,n);
    assert.equal(runtime.closing,false);
    assert.deepEqual(state.items,[{id:'card'}]);
    assert.deepEqual(errors.pop(),['card','Could not dismiss. Try again.']);
  }
})().catch(e=>{console.error(e);process.exit(1)});
"""], check=True)


@pytest.mark.skipif(not shutil.which("node"), reason="requires Node.js")
@pytest.mark.parametrize("platform", ["windows", "mac"])
def test_a_failed_report_is_sent_again(platform):
    html = (BRIDGE / "cockpit.html").read_text()
    code = html[html.index("const stickerChecks="):html.index("async function registerStickerMain(")]
    code += html[html.index("const attemptedStickerReceipts="):html.index("function readRemoteEntryBase64(")]
    subprocess.run(["node","-e",code+r"""
const assert=require('node:assert/strict'), crypto=require('node:crypto');
const mac=process.argv[1]==='mac',WebSocket={OPEN:1},stickerRecords=new Map(),sent=[],commands=[];
const sync='{"key":{"origin_instance":"example","sender_id":7,"request_id":"a"},"revision":1}';
// A virtual clock. The page's own 9.5 s answer limit is not under test.
let now=0,serial=0;const timers=new Map();
globalThis.setTimeout=(f,ms)=>{timers.set(++serial,{at:now+ms,f});return serial;};
globalThis.clearTimeout=id=>timers.delete(id);
globalThis.addEventListener=()=>{};
const settle=()=>new Promise(setImmediate);
async function pass(ms){
  for(const end=now+ms;;){
    await settle();
    const next=[...timers].filter(t=>t[1].at<=end).sort((a,b)=>a[1].at-b[1].at)[0];
    if(!next){now=end;return;}
    timers.delete(next[0]);now=next[1].at;await next[1].f();
  }
}
let status='unknown',receipts=[];
const connect=()=>({readyState:1,send(raw){
  const m=JSON.parse(raw);
  if(m.type==='sticker-trace')return;
  assert.deepEqual(Object.keys(m).sort(),['action','operation_id','sync','ticket','type']);
  sent.push([now,m.operation_id]);stickerChecks.get(m.ticket)(status);
}});
let socket=connect();
function stickerReplyRecord(){return null;}
// The Mac's list holds the receipts and reports each one through the page.
const macReports=async()=>{for(const r of [...receipts])
  if(await stickerSync(r.action,r.sync,r.operation_id)==='closed')receipts=receipts.filter(x=>x!==r);};
function appInvoke(){return async(command,args)=>{
  assert.equal(command,'sticker_sync');commands.push(args.action);
  if(args.action==='scan'){if(mac){void macReports();return null;}return [];}
  if(mac)throw Error('invalid sticker action');
  if(args.action==='receipts')return receipts.slice();
  if(args.action==='ack')receipts=receipts.filter(r=>r.operation_id!==args.key);
};}
const answer=()=>{receipts.push({action:'reply',sync,operation_id:crypto.randomUUID()});
  return mac?macReports():receiveStickerClosed({reason:'sync'});};
(async()=>{
  // Nothing is left over: no timer and no work.
  status='closed';await answer();await pass(3600e3);
  assert.equal(sent.length,1);assert.equal(timers.size,0);commands.length=0;
  // Mail restarts: the report goes out half a minute later, once.
  status='unknown';await answer();assert.equal(sent.length,2);
  status='closed';await pass(29e3);assert.equal(sent.length,2);
  await pass(2e3);assert.equal(sent.length,3);assert.equal(sent[1][1],sent[2][1]);
  assert.equal(receipts.length,0);await pass(3600e3);assert.equal(sent.length,3);assert.equal(timers.size,0);
  // The other machine sleeps for ten hours: few attempts, one timer.
  status='unknown';sent.length=0;await answer();const start=now;
  await pass(10*3600e3);
  assert.ok(sent.length>=20&&sent.length<=30,String(sent.length));assert.equal(timers.size,1);
  assert.equal(new Set(sent.map(x=>x[1])).size,1);
  assert.deepEqual(sent.slice(0,4).map(x=>(x[0]-start)/1000),[0,30,90,210]);
  // It wakes: the report arrives within half an hour, and the next failure starts at 30 s again.
  status='closed';await pass(1800e3);assert.equal(receipts.length,0);assert.equal(timers.size,0);
  status='unknown';sent.length=0;await answer();await pass(31e3);assert.equal(sent.length,2);
  // While disconnected nothing is sent. The next connection sends it.
  socket.readyState=3;await pass(3600e3);assert.equal(sent.length,2);assert.equal(timers.size,0);
  status='closed';socket=connect();await reconcileStickers(socket);await settle();
  assert.equal(sent.length,3);assert.equal(receipts.length,0);assert.equal(timers.size,0);
})().catch(e=>{console.error(e);process.exit(1)});
""", platform], check=True)


@pytest.mark.skipif(not shutil.which("node"), reason="requires Node.js")
def test_cockpit_reconnect_and_native_actions():
    html = (BRIDGE / "cockpit.html").read_text()
    code = html[html.index("const stickerChecks="):html.index("async function registerStickerMain(")]
    code += html[html.index("const attemptedStickerReceipts="):html.index("function readRemoteEntryBase64(")]
    subprocess.run(["node","-e",code+r"""
const assert=require('node:assert/strict'), crypto=require('node:crypto');
const WebSocket={OPEN:1},stickerRecords=new Map(),actions=[],commands=[];
const disk=new Map(),localStorage={getItem:k=>disk.get(k)??null,setItem:(k,v)=>disk.set(k,v)};
const sync='{"key":{"origin_instance":"example","sender_id":9223372036854775807,"request_id":"a"},"revision":1}';
const key=sync.slice(7,sync.indexOf(',"revision"'));
const operations=[];
const traces=[];
let socket={readyState:1,send(raw){
  const m=JSON.parse(raw);
  if(m.type==='sticker-trace'){traces.push([m.stage,m.result]);return;}
  assert.equal(m.sync,sync);actions.push(m.action);
  if(m.action!=='check')operations.push(m.operation_id);
  stickerChecks.get(m.ticket)(status);
}};
function stickerReplyRecord(){return null;}
let refuse=0,miss=0,focus;
globalThis.addEventListener=(name,handler)=>{assert.equal(name,'focus');focus=handler;};
function appInvoke(){return async (command,args)=>{
  assert.equal(command,'sticker_sync');commands.push(args.action);
  if(args.action==='close'&&refuse){refuse--;throw Error('/private/path dummy-secret');}
  if(args.action==='close'&&miss){miss--;return [{outcome:'retry'}];}
  if(args.action==='scan')return [{key,sync}];
  if(args.action==='receipts')return receipts.slice();
  if(args.action==='ack'){receipts=receipts.filter(r=>r.operation_id!==args.key);return [];}
  assert.equal(args.key,key);
};}
let status='pending',receipts=[];
(async()=>{
  await reconcileStickers(socket);
  status='closed';await reconcileStickers(socket);
  status='pending';await reconcileStickers(socket);
  assert.deepEqual(commands,['scan','receipts','restore','scan','receipts','close','scan','receipts']);
  assert.deepEqual(traces,[['scan-invoke','accepted'],['scan-invoke','accepted'],['close-enter',undefined],
    ['close-invoke','accepted'],['scan-invoke','accepted']]);
  for(const reason of ['reply','dismiss','closed','dismissed'])receiveStickerClosed({reason,sync});
  assert.deepEqual(actions,['check','check','check']);
  const ids=[crypto.randomUUID(),crypto.randomUUID()];
  receipts.push({action:'reply',sync,operation_id:ids[0]},{action:'dismiss',sync,operation_id:ids[1]});
  socket.readyState=3;
  await receiveStickerClosed({reason:'sync'});
  assert.equal(operations.length,0);
  socket={...socket,readyState:1};
  status='unknown';
  await receiveStickerClosed({reason:'sync'});
  await receiveStickerClosed({reason:'sync'});
  assert.deepEqual(actions,['check','check','check','reply','dismiss']);
  assert.equal(receipts.length,2);
  socket={...socket};status='closed';
  await reconcileStickers(socket);
  assert.deepEqual(operations,[...ids,...ids]);
  assert.equal(receipts.length,0);
  assert.equal(stickerChecks.size,0);
  // A helper can learn the answer without receiving the close event.
  const reordered='{"sender_id":9223372036854775807,"request_id":"a","origin_instance":"example"}';
  for(const action of ['check','reply','dismiss']){
    macStickerBindings(rows=>rows.set('open',{syncKey:key.replace('"a"','"b"')}).set('done',{syncKey:reordered}));
    assert.equal(await stickerSync(action,sync,ids[0]),'closed');
    assert.deepEqual([...macStickerBindings().keys()],['open']);
  }
  // A lost close hint: the periodic check closes, and only closes.
  commands.length=0;watchedStickers.clear();traces.length=0;
  status='pending';await stickerSync('check',sync);
  // Swift may order the key fields differently: still one entry.
  watchSticker('{"revision":1,"key":{"request_id":"a","sender_id":9223372036854775807,"origin_instance":"example"}}');
  assert.equal(watchedStickers.size,1);
  watchSticker(sync);
  await recheckStickers();
  assert.deepEqual(commands,[]);
  status='unknown';await recheckStickers();
  assert.equal(watchedStickers.size,1);
  // The app refuses once: the card stays watched and the next run closes it.
  status='closed';refuse=1;await recheckStickers();
  assert.equal(watchedStickers.size,1);
  assert.notEqual(stickerRecheckTimer,null);
  focus(); // Too soon after the last run.
  assert.equal(stickerRecheck,null);
  stickerRecheckAt=0;focus();await stickerRecheck;
  await recheckStickers();
  assert.deepEqual(commands,['close','close']);
  assert.deepEqual(traces.filter(t=>t[0]==='close-invoke').map(t=>t[1]),['error','accepted']);
  assert.equal(watchedStickers.size,0);
  assert.equal(stickerRecheckTimer,null);
  // A delivered hint also ends the watch.
  status='pending';await stickerSync('check',sync);
  await closeSyncedSticker(key);
  assert.equal(watchedStickers.size,0);
  // A scan on a fresh connection can encounter an already closed card.
  status='closed';miss=2;commands.length=0;
  await reconcileStickers(socket);
  assert.deepEqual(commands,['scan','receipts','close','close']);
  assert.equal(watchedStickers.size,1);
  await recheckStickers();
  assert.equal(watchedStickers.size,0);
})().catch(e=>{console.error(e);process.exit(1)});
"""], check=True)
