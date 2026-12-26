"""Real-page checks for the remote left-rail row and its shared hover card.

Serves bridge/ with local JSON fixtures only: no orrery_backend.py, no tmux,
no live port. The browser is a throwaway headless Chromium.
"""
from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import tempfile
import threading
import time
import urllib.request
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from tools.browser_startup import chrome_command

BRIDGE = Path(__file__).resolve().parents[1]
CHROMIUM = (
    os.environ.get("ORRERY_CHROME")
    or shutil.which("chromium")
    or shutil.which("chromium-browser")
    or shutil.which("google-chrome")
)

LOCAL_AGENTS = [
    {
        "name": "HorizonPlannerAlpha",
        "program": "claude-code",
        "provider": "anthropic",
        "model": "claude-sonnet-4-6",
        "model_id": "claude-sonnet-4-6",
        "running": True,
        "category": "agent",
        "state": "run",
        "act_state": "work",
        "task": "Coordinate the release review",
        "cwd": "/workspace/release",
        "created": int(time.time()) - 600,
        "ctx_used": 62,
        "ctx_window_tokens": 200000,
        "harness_kind": "claude",
        "history_binding": "bound",
        "history_session_id": "fixture-1",
        "computer_use": "view",
        "browser_use": False,
        "browser_mode": "off",
        "permission_controls": {
          "computer_use": {"value": "view", "source": "launch", "can_change": True,
                           "action": "restart", "options": ["off", "view", "control"], "unavailable": {}},
          "browser_use": {"value": False, "mode": "off", "source": "launch", "can_change": True,
                          "action": "restart", "options": ["off", "temporary", "personal"], "unavailable": {}}},
        "efforts": ["low", "medium", "high"], "effort": "high", "effort_default": "medium",
        "effort_live": True, "effort_source": "harness",
        "decode_tps": 48, "decode_avg_tps": 48, "decode_source": "stream",
        "decode_at": int(time.time()), "decode_active": True,
        "annot": {"role": "Release coordination and verification lead"},
    },
    {
        "name": "Beacon",
        "program": "codex-cli",
        "provider": "openai",
        "model": "gpt-6-codex",
        "model_id": "gpt-6-codex",
        "running": True,
        "category": "agent",
        "state": "run",
        "act_state": "wait",
        "task": "Check keyboard shortcuts",
        "cwd": "/workspace/release",
        "created": int(time.time()) - 500,
        "ctx_used": 38,
        "ctx_window_tokens": 200000,
        "harness_kind": "codex",
        "history_binding": "bound",
        "history_session_id": "fixture-2",
        "annot": {"role": "Keyboard review"},
    },
]

PEER_SNAPSHOT = {
    "configured": True,
    "synthetic": False,
    "machines": [
        {"id": "inst-local", "mail_instance_id": "inst-local", "name": "Studio", "slug": "studio",
         "glyph": "\u25C6", "tone_token": "local", "isLocal": True, "shareable": True},
        {"id": "inst-remote", "mail_instance_id": "inst-remote", "peer_id": "remotenode", "name": "RemoteNode", "slug": "remotenode",
         "glyph": "\u25B2", "tone_token": "peer-a", "isLocal": False, "shareable": True,
         "connection": {"state": "connected"}},
    ],
    "agents": [
        {"mail_instance_id": "inst-remote", "agent_id": "11", "name": "WorkerAlphaLongRemote",
         "isLocal": False, "shareable": True, "synthetic": False, "running": True, "act_state": "work",
         "category": "agent", "provider": "anthropic", "model": "claude-sonnet-4-6",
         "model_id": "claude-sonnet-4-6", "harness_kind": "claude",
         "ctx_used": 48, "ctx_window": 200000, "ctx_window_tokens": 200000,
         "cwd": "/workspace/remote", "parent_state": "child", "parent_agent": "Coordinator",
         "history_binding": "bound", "history_session_id": "remote-history-1",
         "efforts": ["low", "medium", "high"], "effort": "high", "effort_default": "medium",
         "effort_live": True, "effort_source": "harness",
         "computer_use": "view", "browser_use": False, "browser_mode": "off",
         "permission_controls": {
           "computer_use": {"value": "view", "source": "launch", "can_change": True,
                            "action": "restart", "options": ["off", "view", "control"], "unavailable": {}},
           "browser_use": {"value": False, "mode": "off", "source": "launch", "can_change": True,
                           "action": "restart", "options": ["off", "temporary", "personal"], "unavailable": {}}},
         "decode_tps": 48, "decode_avg_tps": 48, "decode_source": "stream",
         "decode_at": int(time.time()), "decode_active": True, "agent_role_task": True,
         "annot": {"role": "Release coordination and verification lead"},
         "address_confirmation": {"status": "confirmed"}},
    ],
    "messages": [],
}


class _FixtureHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(BRIDGE), **kwargs)

    def log_message(self, *_):
        pass

    def _json(self, payload, status=200):
        raw = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_PUT(self):
        length = int(self.headers.get("Content-Length") or 0)
        if length:
            self.rfile.read(length)
        self._json({"rev": 1, "prefs": {}})

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        if length:
            self.rfile.read(length)
        self._json({"ok": True})

    def do_GET(self):
        path = urlsplit(self.path).path
        if path in ("/telemetry/agents", "/api/agents"):
            return self._json({"ok": True, "agents": LOCAL_AGENTS})
        if path in ("/telemetry/peer-snapshot", "/api/peer-snapshot"):
            return self._json(PEER_SNAPSHOT)
        if path == "/api/peer-style":
            return self._json({"configured": False, "machine": None, "style": None, "auto_style": None})
        if path in ("/api/graph", "/telemetry/graph"):
            return self._json({"nodes": [], "links": [], "spawn": []})
        if path in ("/api/messages-since", "/telemetry/mail/recent"):
            return self._json({"messages": []})
        if path == "/api/annotations":
            return self._json({"annotations": {}})
        if path == "/api/version":
            return self._json({"ok": True, "api": 72, "effort_change": True, "session_action_revision": True})
        if path == "/telemetry/prefs":
            return self._json({"rev": 1, "prefs": {}})
        if path == "/telemetry/identity":
            return self._json({"users": ["fixture-user"], "hosts": ["fixture-host"]})
        if path == "/telemetry/static/network_graph.css":
            raw = b"/* fixture */\n"
            self.send_response(200)
            self.send_header("Content-Type", "text/css")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            return
        if path == "/local_model_makers.js":
            raw = b"window.OrreryLocalModelMakers = window.OrreryLocalModelMakers || {};\n"
            self.send_response(200)
            self.send_header("Content-Type", "application/javascript")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            return
        if path.startswith(("/telemetry/", "/api/")):
            return self._json({"ok": False, "error": "fixture"})
        return super().do_GET()


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


class _CDP:
    def __init__(self, ws_url: str):
        import websockets.sync.client as ws_sync

        self.ws = ws_sync.connect(ws_url, max_size=16 * 1024 * 1024)
        self.seq = 0

    def call(self, method: str, **params):
        self.seq += 1
        request_id = self.seq
        self.ws.send(json.dumps({"id": request_id, "method": method, "params": params}))
        while True:
            message = json.loads(self.ws.recv(timeout=20))
            if message.get("id") == request_id:
                if "error" in message:
                    raise RuntimeError(message["error"])
                return message.get("result", {})

    def eval(self, expression: str):
        result = self.call("Runtime.evaluate", expression=expression, awaitPromise=True, returnByValue=True)
        assert "exceptionDetails" not in result, result["exceptionDetails"]
        return result.get("result", {}).get("value")

    def close(self):
        self.ws.close()


def _launch_chromium():
    port = _free_port()
    user_dir = tempfile.mkdtemp(prefix="orrery-peer-row-")
    proc = subprocess.Popen(
        chrome_command(CHROMIUM, user_dir, port, window_size="1280,900"),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    deadline = time.time() + 15
    ws_url = None
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/json", timeout=1) as reply:
                targets = json.loads(reply.read())
            page = next((item for item in targets if item.get("type") == "page" and item.get("webSocketDebuggerUrl")), None)
            if page:
                ws_url = page["webSocketDebuggerUrl"]
                break
        except Exception:
            time.sleep(0.15)
    if not ws_url:
        proc.kill()
        shutil.rmtree(user_dir, ignore_errors=True)
        raise RuntimeError("chromium did not start")
    cdp = _CDP(ws_url)
    cdp.call("Page.enable")
    cdp.call("Runtime.enable")
    return proc, cdp, user_dir


@pytest.mark.skipif(not CHROMIUM, reason="set ORRERY_CHROME or install chromium")
def test_remote_left_rail_row_and_hover_card_use_the_local_components():
    server = ThreadingHTTPServer(("127.0.0.1", 0), _FixtureHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    proc, cdp, user_dir = _launch_chromium()
    try:
        cdp.call("Page.navigate", url=f"http://127.0.0.1:{server.server_address[1]}/cockpit.html")
        deadline = time.time() + 20
        while time.time() < deadline:
            try:
                ready = cdp.eval(
                    "Boolean(window.OC && document.querySelector('.agent[data-name=\"HorizonPlannerAlpha\"]')"
                    " && document.querySelector('[data-peer-machine-group=\"1\"]'))"
                )
            except Exception:
                ready = False
            if ready:
                break
            time.sleep(0.2)
        else:
            raise AssertionError("cockpit did not render the local and remote rows")
        cdp.eval(
            """(async () => { const response = await fetch('/telemetry/peer-snapshot');
              const snapshot = await response.json();
              OrreryPeerFixture.setLiveSnapshot(snapshot);
              syncPeerAgentsRoster(currentAgents);
              return true; })()"""
        )
        time.sleep(0.5)
        cdp.eval("document.querySelector('.grid').style.setProperty('--roster-width','340px')")
        cdp.eval(
            """(() => { const group = document.querySelector('[data-peer-machine-group="1"]');
              const button = group && group.querySelector('button');
              if (group && group.getAttribute('data-peer-open') !== '1' && button) button.click();
              return true; })()"""
        )
        time.sleep(0.7)

        def hover(selector: str) -> dict:
            rect = cdp.eval(
                f"""(() => {{ const row = document.querySelector({json.dumps(selector)});
                  if (!row) return null; const box = row.getBoundingClientRect();
                  return {{x: box.left + box.width / 2, y: box.top + box.height / 2}}; }})()"""
            )
            assert rect, f"missing row {selector}"
            cdp.call("Input.dispatchMouseEvent", type="mouseMoved", x=rect["x"], y=rect["y"], buttons=0)
            cdp.eval("new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(() => resolve(true))))")
            time.sleep(0.3)
            return cdp.eval(
                """(() => {
                  const card = document.getElementById('agentDetail');
                  const name = card.querySelector('.agent-detail-name');
                  const role = card.querySelector('.agent-detail-identity .agent-detail-role');
                  const model = card.querySelector('.agent-detail-model');
                  const context = card.querySelector('.agent-detail-context');
                  return {
                    hidden: card.hidden,
                    className: card.className,
                    name: name ? name.textContent : null,
                    role: role ? role.textContent : null,
                    model: model ? model.textContent : null,
                    context: context ? context.textContent : null,
                    permissions: Boolean(card.querySelector('.agent-detail-permissions')),
                    harness: Boolean(card.querySelector('.agent-detail-harness')),
                    effort: Boolean(card.querySelector('.agent-detail-effort')),
                    decode: card.querySelector('.agent-detail-decode')?.textContent || '',
                    directory: Boolean(card.querySelector('.agent-detail-directory')),
                    text: card.textContent || '',
                  };
                })()"""
            )

        def geometry() -> dict:
            return cdp.eval(
                """(() => {
                  const local = document.querySelector('.agent[data-name="HorizonPlannerAlpha"]');
                  const remote = [...document.querySelectorAll('.agent.peer-agent')]
                    .find(row => (row.querySelector('.cname')?.textContent || '') === 'WorkerAlphaLongRemote');
                  const box = element => {
                    if (!element) return null;
                    const rect = element.getBoundingClientRect();
                    const style = getComputedStyle(element);
                    return {width: rect.width, height: rect.height, left: rect.left, top: rect.top,
                      opacity: style.opacity, whiteSpace: style.whiteSpace};
                  };
                  const row = element => ({
                    row: box(element),
                    medal: box(element.querySelector('.medal')),
                    name: { ...box(element.querySelector('.cname')),
                      text: element.querySelector('.cname')?.textContent || '',
                      scrollWidth: element.querySelector('.cname')?.scrollWidth || 0,
                      clientWidth: element.querySelector('.cname')?.clientWidth || 0 },
                    role: { ...box(element.querySelector('.roster-role')),
                      text: element.querySelector('.roster-role')?.textContent || '' },
                    copy: box(element.querySelector('.name-copy')),
                    edit: box(element.querySelector('.roster-edit-toggle')),
                    separate: Boolean(element.querySelector('.peer-body,.peer-crow,.peer-name,.peer-role,.peer-trail')),
                  });
                  return {local: row(local), remote: row(remote)};
                })()"""
            )

        cdp.call("Input.dispatchMouseEvent", type="mouseMoved", x=1000, y=400, buttons=0)
        time.sleep(0.4)
        metrics = geometry()
        local, remote = metrics["local"], metrics["remote"]

        assert remote["separate"] is False
        for row in (local, remote):
            assert row["name"]["text"] in {"HorizonPlannerAlpha", "WorkerAlphaLongRemote"}
            assert row["name"]["scrollWidth"] <= row["name"]["clientWidth"] + 1
            assert row["role"]["text"] == "Release coordination and verification lead"
            assert row["role"]["whiteSpace"] == "nowrap"
            assert row["role"]["height"] <= 20
        local_offset = local["medal"]["top"] - local["row"]["top"]
        remote_offset = remote["medal"]["top"] - remote["row"]["top"]
        assert abs(local["row"]["height"] - remote["row"]["height"]) <= 1
        assert abs(local_offset - remote_offset) <= 0.5
        assert abs(local["row"]["width"] - remote["row"]["width"]) <= 0.5
        for kind in ("copy", "edit"):
            assert float(remote[kind]["opacity"]) == float(local[kind]["opacity"])
            assert abs(local[kind]["height"] - remote[kind]["height"]) <= 0.5

        # The remote row opens the same agent-detail component as a local row.
        local_card = hover('.agent[data-name="HorizonPlannerAlpha"]')
        assert local_card["hidden"] is False
        assert local_card["className"] == "agent-detail"
        assert local_card["name"] == "HorizonPlannerAlpha"
        assert local_card["permissions"] is True
        assert local_card["harness"] is True and local_card["effort"] is True
        assert local_card["directory"] is True
        assert "decode 48 tok/s · avg 48" in local_card["decode"]
        assert cdp.eval("Boolean(document.querySelector('#agentDetail [data-computer]'))")
        assert cdp.eval("Boolean(document.querySelector('#agentDetail [data-browser]'))")

        cdp.call("Input.dispatchMouseEvent", type="mouseMoved", x=1000, y=400, buttons=0)
        time.sleep(0.4)
        remote_card = hover('.agent.peer-agent[data-peer-machine-id="inst-remote"]')
        assert remote_card["hidden"] is False
        assert remote_card["className"] == "agent-detail"
        assert remote_card["name"] == "WorkerAlphaLongRemote"
        assert remote_card["role"] == "Release coordination and verification lead"
        assert remote_card["model"] == "claude-sonnet-4-6"
        assert "48%" in remote_card["context"]
        # Values only the peer can expose are absent, not painted as blanks.
        assert remote_card["permissions"] is True
        assert remote_card["harness"] is True
        assert remote_card["effort"] is True
        assert remote_card["directory"] is True
        assert "Claude Code" in remote_card["text"]
        assert cdp.eval("Boolean(document.querySelector('#agentDetail [data-computer]'))")
        assert cdp.eval("Boolean(document.querySelector('#agentDetail [data-browser]'))")
        assert "decode 48 tok/s · avg 48" in remote_card["decode"]
        ring = cdp.eval(
            """(() => { const row=[...document.querySelectorAll('.agent.peer-agent')]
                .find(item=>item.getAttribute('data-peer-machine-id')==='inst-remote');
              const node=document.querySelector('.mini-agent[data-agent="WorkerAlphaLongRemote"]');
              return {row:getComputedStyle(row).getPropertyValue('--decode-spin'),
                graph:node?getComputedStyle(node).getPropertyValue('--decode-spin'):null}; })()"""
        )
        assert ring["row"].strip(), ring
        assert ring["graph"] is None or ring["graph"].strip(), ring

        # Hovering reveals the same copy and edit controls as a local row.
        assert cdp.eval(
            """(() => { const row = [...document.querySelectorAll('.agent.peer-agent')]
                .find(item => item.getAttribute('data-peer-machine-id') === 'inst-remote');
              const buttons = [...row.querySelectorAll('.name-copy,.roster-edit-toggle')];
              return buttons.length === 2 && buttons.every(button => getComputedStyle(button).opacity === '1')
                && !row.querySelector('[data-peer-action]'); })()"""
        )

        # The right edge reads copy, role edit, pin; the pin is the last key.
        assert cdp.eval(
            """(() => { const row = [...document.querySelectorAll('.agent.peer-agent')]
                .find(item => item.getAttribute('data-peer-machine-id') === 'inst-remote');
              const keys = [...row.querySelector('.crow1').querySelectorAll('.name-copy,.roster-edit-toggle,.pin-toggle')]
                .map(button => ['name-copy','roster-edit-toggle','pin-toggle'].find(name => button.classList.contains(name)));
              return keys.join(',') === 'name-copy,roster-edit-toggle,pin-toggle'
                && row.querySelector('.crow1').lastElementChild.classList.contains('pin-toggle'); })()"""
        )

        # At a narrow rail the role still stays on one line in both rows.
        cdp.eval("document.querySelector('.grid').style.setProperty('--roster-width','260px')")
        time.sleep(0.4)
        narrow = geometry()
        for row in (narrow["local"], narrow["remote"]):
            assert row["role"]["whiteSpace"] == "nowrap"
            assert row["role"]["height"] <= 20

        # The remote card drives the peer's own session controls, not a local
        # lookup. Intercept the relay calls and check the actions it sends.
        actions = cdp.eval(
            """(async () => {
              const realFetch=window.fetch.bind(window);
              window.__peerActions=[]; window.__rolePosts=[];
              const json=(value,status=200)=>new Response(JSON.stringify(value),{status,headers:{'Content-Type':'application/json'}});
              window.fetch=async (input,options={})=>{
                const url=String(input), body=options.body?JSON.parse(options.body):null;
                if(url.endsWith('/view/terminal')&&(!options.method||options.method==='GET'))
                  return json({enabled:true,epoch:'a'.repeat(32),contract:'orrery-mobile-pane-v1',supported:'legacy-managed-pane',session_controls:true});
                if(url.endsWith('/view/terminal/targets'))
                  return json({targets:[{choice:'b'.repeat(32),name:'WorkerAlphaLongRemote',pane_label:'pane'}]});
                if(url.endsWith('/view/terminal/preview'))
                  return json({target:{revision:'c'.repeat(64)},text:'remote preview'});
                if(url.endsWith('/view/terminal/session')){
                  window.__peerActions.push(body);
                  if(body.action==='view')return json({ok:true,ticket:'d'.repeat(32),can_exit:true,can_resume:true,
                    controls:{computer_use:{value:'view',action:'restart',reason:'',observation:'',options:['off','view','control'],unavailable:{}},
                              browser_use:{value:false,mode:'off',action:'restart',reason:'',observation:'',options:['off','temporary','personal'],unavailable:{}}}});
                  if(body.action==='exit')return json({ok:true,result:'exited',stopped:true});
                  if(body.action==='effort')return json({ok:true,result:'effort',value:body.value,pending:false});
                  return json({ok:true,result:'resumed',warning:''});
                }
                if(url.includes('/api/agent-role')){
                  window.__rolePosts.push(body);
                  return json({ok:true,annot:{role:body.role,task:body.task}});
                }
                return realFetch(input,options);
              };
              document.querySelector('.agent.peer-agent .roster-edit-toggle').click();
              for(let i=0;i<40&&!document.querySelector('.roster-edit');i++)await new Promise(r=>setTimeout(r,50));
              const form=document.querySelector('.roster-edit');
              const taskField=form?.querySelector('.roster-edit-task-field');
              const taskShown=Boolean(taskField&&!taskField.hidden);
              let taskStatus='';
              if(taskShown){
                form.querySelector('.roster-edit-role').value='Remote reviewer';
                form.querySelector('.roster-edit-task').value='Remote task text';
                form.dispatchEvent(new Event('submit',{bubbles:true,cancelable:true}));
                for(let i=0;i<40&&!window.__rolePosts.length;i++)await new Promise(r=>setTimeout(r,50));
                taskStatus=form.querySelector('.roster-edit-status')?.textContent||'';
              }
              document.querySelector('.roster-edit-cancel')?.click();
              const row=[...document.querySelectorAll('.agent.peer-agent')]
                .find(item=>item.getAttribute('data-peer-machine-id')==='inst-remote');
              showAgentDetail(row);
              for(let i=0;i<20&&!detailAnchor?.__ocPeerModel;i++)await new Promise(r=>setTimeout(r,50));
              window.__peer=detailAnchor?.__ocPeerModel;
              await commitEffort(window.__peer.name,'medium');
              await changePeerPermission(window.__peer,'computer_use','off');
              await rebootPeerAgent(window.__peer);
              return {taskShown,taskStatus,taskPosts:window.__rolePosts,actions:window.__peerActions,
                peerName:window.__peer.name};
            })()"""
        )
        assert actions["taskShown"] is True, actions
        assert actions["taskPosts"], actions
        # The remote machine refuses a save that does not say whose role it is.
        assert actions["taskPosts"][0].get("name") == actions["peerName"], actions
        assert actions["taskPosts"] and actions["taskPosts"][0]["task"] == "Remote task text", actions
        sent = actions["actions"]
        assert any(item["action"] == "effort" and item["value"] == "medium" for item in sent), sent
        assert any(item["action"] == "computer_use" and item["value"] == "off" for item in sent), sent
        assert [item["action"] for item in sent if item["action"] in {"exit", "resume"}] == ["exit", "resume"], sent

        # A cached roster from an offline machine must not keep decoding or
        # rotating: the same snapshot loses both the card row and the ring.
        offline = cdp.eval(
            """(async () => {
              const snapshot=OrreryPeerFixture.visibleSnapshot();
              snapshot.machines.find(m=>m.id==='inst-remote').connection.state='stale';
              OrreryPeerFixture.setLiveSnapshot(snapshot);
              syncPeerAgentsRoster(currentAgents);
              await new Promise(r=>setTimeout(r,120));
              const row=[...document.querySelectorAll('.agent.peer-agent')]
                .find(item=>item.getAttribute('data-peer-machine-id')==='inst-remote');
              showAgentDetail(row);
              await new Promise(r=>setTimeout(r,80));
              return {working:row.classList.contains('working'),spin:getComputedStyle(row).getPropertyValue('--decode-spin'),
                decode:Boolean(document.querySelector('.agent-detail-decode'))};
            })()"""
        )
        assert offline == {"working": False, "spin": "", "decode": False}, offline
    finally:
        try:
            cdp.call("Browser.close")
        except Exception:
            pass
        cdp.close()
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()
        shutil.rmtree(user_dir, ignore_errors=True)
        server.shutdown()

_TELEMETRY_CORE_STUB = r"""
(() => {
  window.OrreryNetworkCore = {
    defaults: {NSIZE: 13, L: 110, LWMUL: 1, KR: 2600, GR: 0.012, KS: 0.012},
    parameters: {},
    createDefs() {},
    mergePeerSnapshot(nodes, edges, spawn, snapshot) {
      const machines = new Map((snapshot.machines || []).map(m => [m.id || m.mail_instance_id, m]));
      const merged = (snapshot.agents || []).map(agent => {
        const machine = machines.get(agent.machine_id || agent.mail_instance_id) || {};
        const isRemote = agent.isLocal === false;
        return {
          name: isRemote ? `${agent.name}@${machine.slug || 'peer'}` : agent.name,
          displayName: agent.name,
          isRemote,
          party_key: agent.party_key,
          machineId: machine.id || '',
          machineName: machine.name || '',
          machineTone: machine.tone_token || (isRemote ? 'peer-a' : 'local'),
          ctxUsed: Number(agent.ctx_used) <= 100 ? Number(agent.ctx_used) : 0,
          // The real network core only needs these for drawing. The full
          // snapshot agent remains available by party key for the hover card.
          _agent: {
            name: agent.name,
            model: agent.model,
            ctx_used: agent.ctx_used,
            ctx_window: agent.ctx_window,
            isLocal: !isRemote,
          },
        };
      });
      return {active: true, nodes: merged, edges: edges.slice(), spawn: spawn.slice()};
    },
    buildElements(svg, gmap, _els, _spawn, opts) {
      const elements = {node: new Map(), edge: [], badge: []};
      for (const [name, node] of gmap) {
        const group = opts.render(name, node);
        svg.appendChild(group);
        elements.node.set(name, {grp: group});
      }
      return elements;
    },
    paint() {},
    fit(gmap, dims) {
      let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
      for (const node of gmap.values()) {
        minX = Math.min(minX, node.x); maxX = Math.max(maxX, node.x);
        minY = Math.min(minY, node.y); maxY = Math.max(maxY, node.y);
      }
      if (!Number.isFinite(minX)) return {k: 1, vx: 0, vy: 0};
      const pad = 46, width = dims.w || 345, height = dims.h || 200;
      const k = Math.max(0.22, Math.min(0.8,
        Math.min(width / (maxX - minX + pad * 2), height / (maxY - minY + pad * 2))));
      return {k, vx: (minX + maxX) / 2 - width / (2 * k), vy: (minY + maxY) / 2 - height / (2 * k)};
    },
    step() { return 1; },
    separateNodes() { return 0; },
    collectMachines() { return null; },
  };
  window.OrreryNetworkNode = {
    render(name, node) {
      const ns = 'http://www.w3.org/2000/svg';
      const group = document.createElementNS(ns, 'g');
      group.setAttribute('class', 'node');
      group.setAttribute('transform', `translate(${node.x || 0} ${node.y || 0})`);
      const dot = document.createElementNS(ns, 'circle');
      dot.setAttribute('class', 'dot');
      dot.setAttribute('cx', '0'); dot.setAttribute('cy', '0'); dot.setAttribute('r', '11');
      const text = document.createElementNS(ns, 'text');
      text.textContent = name;
      group.append(dot, text);
      return group;
    },
  };
})();
"""


@pytest.mark.skipif(not CHROMIUM, reason="set ORRERY_CHROME or install chromium")
def test_remote_telemetry_card_matches_local_map_and_roster_model():
    server = ThreadingHTTPServer(("127.0.0.1", 0), _FixtureHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    proc, cdp, user_dir = _launch_chromium()
    try:
        cdp.call("Page.addScriptToEvaluateOnNewDocument", source=_TELEMETRY_CORE_STUB)
        cdp.call("Page.navigate", url=f"http://127.0.0.1:{server.server_address[1]}/cockpit.html")
        deadline = time.time() + 25
        while time.time() < deadline:
            try:
                ready = cdp.eval(
                    "Boolean(window.OC && document.querySelector('.agent[data-name=\"HorizonPlannerAlpha\"]')"
                    " && document.querySelector('[data-peer-machine-group=\"1\"]'))"
                )
            except Exception:
                ready = False
            if ready:
                break
            time.sleep(0.2)
        else:
            raise AssertionError("cockpit did not render the local and remote rows")
        cdp.eval(
            """(async () => { const response = await fetch('/telemetry/peer-snapshot');
              const snapshot = await response.json();
              OrreryPeerFixture.setLiveSnapshot(snapshot);
              syncPeerAgentsRoster(currentAgents);
              OC.setMiniView('telemetry');
              OC.setMiniNetworkDepth(2);
              return true; })()"""
        )
        deadline = time.time() + 20
        while time.time() < deadline:
            try:
                ready = cdp.eval(
                    "Boolean(document.querySelector('#orrery .mini-agent[data-agent=\"HorizonPlannerAlpha\"]')"
                    " && document.querySelector('#orrery .mini-agent[data-agent=\"WorkerAlphaLongRemote\"]'))"
                )
            except Exception:
                ready = False
            if ready:
                break
            time.sleep(0.2)
        else:
            raise AssertionError("the telemetry map did not render the local and remote nodes")
        cdp.eval(
            """(() => { const group = document.querySelector('[data-peer-machine-group="1"]');
              const button = group && group.querySelector('button');
              if (group && group.getAttribute('data-peer-open') !== '1' && button) button.click();
              return true; })()"""
        )
        time.sleep(0.5)

        state = cdp.eval(
            """(async () => {
              const readCard = () => {
                const card = document.getElementById('agentDetail');
                const text = selector => (card.querySelector(selector)?.textContent || '').trim();
                return {
                  name: text('.agent-detail-name'),
                  role: text('.agent-detail-role'),
                  model: text('.agent-detail-model'),
                  harness: text('.agent-detail-harness'),
                  folder: text('.agent-detail-directory'),
                  effort: Boolean(card.querySelector('.agent-detail-effort .effort-control')),
                  effortValue: (card.querySelector('.effort-control .effort-compact-word')?.textContent || '').trim(),
                  permissions: Boolean(card.querySelector('.agent-detail-permissions')),
                  context: text('.agent-detail-context'),
                  decode: text('.agent-detail-decode'),
                  dockHeading: Boolean(card.querySelector('.agent-detail-dock-heading')),
                };
              };
              const readModel = () => {
                const model = detailAnchor && detailAnchor.__ocPeerModel;
                if (!model) return null;
                return {
                  name: model.name, role: model.role, model: model.model,
                  tokens: model.tokens, used: model.used, directory: model.directory,
                  cwd: model.cwd, parent: model.parent || null,
                  rawName: model.raw && model.raw.name,
                  harness: model.raw && model.raw.harness_kind,
                  efforts: model.raw && model.raw.efforts,
                };
              };
              const hoverMap = async name => {
                const node = document.querySelector('#orrery .mini-agent[data-agent="' + name + '"]');
                node.dispatchEvent(new MouseEvent('mouseenter', {bubbles: false}));
                await new Promise(resolve => setTimeout(resolve, 200));
                return {card: readCard(), model: readModel()};
              };
              const local = await hoverMap('HorizonPlannerAlpha');
              agentDetail.hidden = true;
              const remote = await hoverMap('WorkerAlphaLongRemote');
              const row = [...document.querySelectorAll('.agent.peer-agent[data-peer-machine-id="inst-remote"]')]
                .find(item => (item.querySelector('.cname')?.textContent || '') === 'WorkerAlphaLongRemote');
              agentDetail.hidden = true;
              showAgentDetail(row);
              await new Promise(resolve => setTimeout(resolve, 300));
              const roster = {card: readCard(), model: readModel()};
              agentDetail.hidden = true;
              return {local, remote, roster};
            })()"""
        )

        local, remote, roster = state["local"], state["remote"], state["roster"]
        assert local["card"]["name"] == "HorizonPlannerAlpha", local
        assert remote["card"]["name"] == "WorkerAlphaLongRemote", remote
        # The map's remote card has the same mini layout and controls as its
        # local node, including the effort slider. No width/layout fork.
        for key in ("role", "model", "harness", "effort", "effortValue",
                    "permissions", "context", "decode", "dockHeading"):
            assert local["card"][key] == remote["card"][key], (key, local, remote)
        assert local["card"]["folder"] and remote["card"]["folder"], (local, remote)
        assert local["card"]["effort"] is True, local
        assert local["card"]["context"] == "" and remote["card"]["context"] == "", (local, remote)
        # The left list opens the full card; its shared fields and the peer
        # model are exactly what the map's dock now uses.
        for key in ("name", "role", "model", "harness", "folder", "effort",
                    "effortValue", "permissions"):
            assert roster["card"][key] == remote["card"][key], (key, roster, remote)
        assert roster["model"] == remote["model"], (roster["model"], remote["model"])
        assert remote["model"]["harness"] == "claude", remote["model"]
        assert remote["model"]["efforts"] == ["low", "medium", "high"], remote["model"]

        drag = cdp.eval(
            """(async () => {
              const wait = ms => new Promise(resolve => setTimeout(resolve, ms));
              const probe = async (name, bump) => {
                const node = document.querySelector('#orrery .mini-agent[data-agent="' + name + '"]');
                if (!node) return {error: 'node missing', name};
                node.dispatchEvent(new MouseEvent('mouseenter', {bubbles: false}));
                await wait(250);
                const control = agentDetail.querySelector('.effort-control');
                const range = agentDetail.querySelector('.effort-range');
                if (!control || !range) return {error: 'slider missing', name, hidden: agentDetail.hidden};
                range.focus();
                control.setAttribute('data-effort-dragging', '');
                const sigBefore = node.dataset.telemetrySig || '';
                bump();
                await wait(50);
                document.dispatchEvent(new CustomEvent('oc:mini-view',
                  {detail: {mode: 'telemetry', depth: 2, mailLinks: 'keep'}}));
                await wait(350);
                const nextControl = agentDetail.querySelector('.effort-control');
                const nextRange = agentDetail.querySelector('.effort-range');
                const liveNode = document.querySelector('#orrery .mini-agent[data-agent="' + name + '"]');
                return {
                  name,
                  sameControl: nextControl === control,
                  sameRange: nextRange === range,
                  dragging: Boolean(nextControl && nextControl.hasAttribute('data-effort-dragging')),
                  cancelled: Boolean(nextControl && nextControl.hasAttribute('data-effort-cancelled')),
                  focused: document.activeElement === nextRange,
                  hidden: agentDetail.hidden,
                  redrew: Boolean(liveNode && sigBefore && liveNode.dataset.telemetrySig !== sigBefore),
                };
              };
              const local = await probe('HorizonPlannerAlpha', () => {
                const agent = currentAgents.find(item => item.name === 'HorizonPlannerAlpha');
                agent.ctx_used = Number(agent.ctx_used) + 1;
              });
              const localControl = agentDetail.querySelector('.effort-control');
              if (localControl) localControl.removeAttribute('data-effort-dragging');
              agentDetail.hidden = true;
              const remote = await probe('WorkerAlphaLongRemote', () => {
                const snapshot = OrreryPeerFixture.visibleSnapshot();
                const agent = snapshot.agents.find(item => item.name === 'WorkerAlphaLongRemote');
                agent.ctx_used = Number(agent.ctx_used) + 1;
                OrreryPeerFixture.setLiveSnapshot(snapshot);
                syncPeerAgentsRoster(currentAgents);
              });
              return {local, remote};
            })()"""
        )
        for node in ("local", "remote"):
            result = drag[node]
            assert not result.get("error"), result
            assert result["redrew"] is True, result
            assert result["sameControl"] is True and result["sameRange"] is True, result
            assert result["dragging"] is True and result["cancelled"] is False, result
            assert result["focused"] is True and result["hidden"] is False, result
        for key in ("sameControl", "sameRange", "dragging", "cancelled", "focused", "hidden", "redrew"):
            assert drag["remote"][key] == drag["local"][key], (key, drag)
    finally:
        try:
            cdp.call("Browser.close")
        except Exception:
            pass
        cdp.close()
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()
        shutil.rmtree(user_dir, ignore_errors=True)
        server.shutdown()


@pytest.mark.skipif(not CHROMIUM, reason="set ORRERY_CHROME or install chromium")
def test_remote_hover_card_matches_between_lineage_and_telemetry():
    server = ThreadingHTTPServer(("127.0.0.1", 0), _FixtureHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    proc, cdp, user_dir = _launch_chromium()
    remote = "WorkerAlphaLongRemote"

    def wait(expression):
        deadline = time.monotonic() + 7
        while time.monotonic() < deadline:
            if value := cdp.eval(expression):
                return value
            time.sleep(0.05)
        pytest.fail(expression)

    def hover(scope, name, enabled=True, stationary=False):
        cdp.call("Input.dispatchMouseEvent", type="mouseMoved", x=8, y=8)
        wait("agentDetail.hidden")
        node = json.dumps(f'{scope} .mini-agent[data-agent="{name}"]')
        point = wait(f"""(() => {{
          const node = document.querySelector({node});
          const r = node?.querySelector('.orrery-hit,.telemetry-hit')?.getBoundingClientRect();
          const x = r && (r.left + r.right)/2, y = r && (r.top + r.bottom)/2;
          return r?.width && node.contains(document.elementFromPoint(x,y)) && {{x,y}};
        }})()""")
        if stationary:
            cdp.eval(f"document.querySelector({node}).style.translate='0 -2000px'")
            cdp.call("Input.dispatchMouseEvent", type="mouseMoved", **point)
            cdp.eval(f"document.querySelector({node}).style.translate=''")
            cdp.call("Input.dispatchMouseEvent", type="mouseMoved", **point)
            wait(f"document.querySelector({node}).matches(':hover')")
            assert cdp.eval("agentDetail.hidden"), scope
            point["x"] += 1
        cdp.call("Input.dispatchMouseEvent", type="mouseMoved", **point)
        if not enabled:
            time.sleep(0.2)
            assert cdp.eval("agentDetail.hidden"), scope
            return None
        return wait(f"""(() => {{
          if (agentDetail.hidden || agentDetail.querySelector('.agent-detail-name')?.textContent.trim() !== {json.dumps(name)}) return false;
          const r = agentDetail.getBoundingClientRect();
          if (!agentDetail.contains(document.elementFromPoint(r.left+r.width/2, r.top+r.height/2))) return false;
          return agentDetail.innerText.trim();
        }})()""")

    try:
        cdp.call("Page.addScriptToEvaluateOnNewDocument", source=_TELEMETRY_CORE_STUB + """
          localStorage.setItem('oc-first-flight-v1', '{"seen":true,"open":false}');
        """)
        cdp.call("Page.navigate", url=f"http://127.0.0.1:{server.server_port}/cockpit.html")
        wait("window.OC && currentAgents.some(a => a.name === 'HorizonPlannerAlpha')")
        cdp.eval("""(async () => {
          OrreryPeerFixture.setLiveSnapshot(await (await fetch('/telemetry/peer-snapshot')).json());
          syncPeerAgentsRoster(currentAgents); OC.setMiniView('orrery');
          await loadPermissionApi();
        })()""")
        local = hover("#orrery", "HorizonPlannerAlpha")
        cdp.eval("OC.setMiniView('telemetry')")
        reference = hover("#orrery", remote, stationary=True)
        # The stub has no physics paint step, so both nodes share a centre.
        cdp.eval(f"""document.querySelector('#orrery .mini-agent[data-agent="{remote}"]').style.translate='0 -2000px'""")
        hover("#orrery", "HorizonPlannerAlpha", stationary=True)
        cdp.eval("OC.setMiniView('orrery')")
        assert hover("#orrery", remote) == reference
        assert cdp.eval("document.dispatchEvent(new Event('oc:agent-action')); !agentDetail.hidden")
        assert hover("#orrery", "HorizonPlannerAlpha") == local
        cdp.eval("OrreryRail.openPlanetarium()")
        assert hover("#planetariumOverlay", remote, stationary=True) == reference
        cdp.eval("document.getElementById('hoverCardToggle').click()")
        hover("#planetariumOverlay", remote, enabled=False)
        cdp.eval("OrreryRail.closePlanetarium()")
        hover("#orrery", remote, enabled=False)
        cdp.eval("OC.setMiniView('telemetry')")
        hover("#orrery", remote, enabled=False)
    finally:
        cdp.close()
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
        shutil.rmtree(user_dir, ignore_errors=True)
        server.shutdown()
        server.server_close()


@pytest.mark.skipif(not CHROMIUM, reason="set ORRERY_CHROME or install chromium")
def test_remote_hover_card_closes_after_the_row_is_replaced_or_clicked():
    server = ThreadingHTTPServer(("127.0.0.1", 0), _FixtureHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    proc, cdp, user_dir = _launch_chromium()
    row = '.agent.peer-agent[data-peer-machine-id="inst-remote"]'
    try:
        cdp.call("Page.navigate", url=f"http://127.0.0.1:{server.server_address[1]}/cockpit.html")
        deadline = time.time() + 20
        while time.time() < deadline:
            try:
                if cdp.eval("Boolean(window.OC && document.querySelector('[data-peer-machine-group=\"1\"]'))"):
                    break
            except Exception:
                pass
            time.sleep(0.2)
        else:
            raise AssertionError("cockpit did not render the remote machine")
        cdp.eval(
            """(() => { const group = document.querySelector('[data-peer-machine-group="1"]');
              if (group.getAttribute('data-peer-open') !== '1') group.querySelector('button').click();
              return true; })()"""
        )
        time.sleep(0.7)

        def move(x, y, wait=0.5):
            cdp.call("Input.dispatchMouseEvent", type="mouseMoved", x=x, y=y, buttons=0)
            time.sleep(wait)

        def closed():
            """True when the card closes soon (the bug left it open for good)."""
            deadline = time.time() + 2
            while time.time() < deadline:
                if cdp.eval("document.getElementById('agentDetail').hidden"):
                    return True
                time.sleep(0.05)
            return False

        def hover_row():
            move(1000, 400)
            box = cdp.eval(
                f"""(() => {{ const box = document.querySelector({json.dumps(row)}).getBoundingClientRect();
                  return {{x: box.left + box.width / 2, y: box.top + box.height / 2}}; }})()"""
            )
            move(box["x"], box["y"], 0.3)
            assert cdp.eval("document.getElementById('agentDetail').hidden") is False
            return box

        def replace_row(context_used):
            """A newer snapshot changes the row, so the renderer builds a new element."""
            return (
                f"""(() => {{ const old = document.querySelector({json.dumps(row)});
                  const snapshot = {json.dumps(PEER_SNAPSHOT)};
                  snapshot.agents[0].ctx_used = {context_used};
                  OrreryPeerFixture.setLiveSnapshot(snapshot);
                  syncPeerAgentsRoster(currentAgents);
                  return !old.isConnected; }})()"""
            )

        # The anchor row is replaced and no leave ever reaches it. The pointer
        # stays away, so Chrome has no boundary event to send either.
        move(1000, 400)
        cdp.eval(f"document.querySelector({json.dumps(row)}).dispatchEvent(new MouseEvent('mouseenter'))")
        assert cdp.eval("document.getElementById('agentDetail').hidden") is False
        assert cdp.eval(replace_row(50)) is True
        assert closed()

        # The row is replaced under the pointer and the pointer leaves at once.
        hover_row()
        assert cdp.eval(replace_row(51)) is True
        move(1000, 400, 0)
        assert closed()

        # Replaced while the pointer rests on it: the card follows the new row
        # instead of jumping to the page corner, then closes on leave.
        hover_row()
        top = cdp.eval("document.getElementById('agentDetail').getBoundingClientRect().top")
        assert cdp.eval(replace_row(53)) is True
        cdp.eval("renderRoster()")
        time.sleep(0.4)
        assert cdp.eval("document.getElementById('agentDetail').hidden") is False
        assert abs(cdp.eval("document.getElementById('agentDetail').getBoundingClientRect().top") - top) <= 2
        move(1000, 400, 0)
        assert closed()

        # A mouse click leaves focus on the row; that must not pin the card.
        box = hover_row()
        for kind in ("mousePressed", "mouseReleased"):
            cdp.call("Input.dispatchMouseEvent", type=kind, x=box["x"], y=box["y"], button="left", clickCount=1)
        time.sleep(0.3)
        move(1000, 400, 0)
        assert closed()
    finally:
        cdp.close()
        proc.kill()
        proc.wait(timeout=10)
        shutil.rmtree(user_dir, ignore_errors=True)
        server.shutdown()
        server.server_close()


@pytest.fixture
def local_rows():
    if not CHROMIUM:
        pytest.skip("set ORRERY_CHROME or install chromium")
    server = ThreadingHTTPServer(("127.0.0.1", 0), _FixtureHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    proc, cdp, user_dir = _launch_chromium()
    try:
        cdp.call("Page.navigate", url=f"http://127.0.0.1:{server.server_address[1]}/cockpit.html")
        deadline = time.time() + 20
        while time.time() < deadline:
            if cdp.eval("document.querySelectorAll('.agent[data-agent]').length >= 2"):
                break
            time.sleep(0.1)
        else:
            pytest.fail("local rows did not render")
        time.sleep(0.7)
        yield cdp
    finally:
        cdp.close()
        proc.kill()
        proc.wait(timeout=10)
        shutil.rmtree(user_dir, ignore_errors=True)
        server.shutdown()
        server.server_close()


def test_local_reorder_does_not_reopen_mouse_dismissed_card(local_rows):
    cdp = local_rows
    point = cdp.eval("""(() => {
      const row = document.querySelectorAll('.agent[data-agent]')[1];
      const box = row.getBoundingClientRect();
      return {x:box.left+box.width/2, y:box.top+box.height/2};
    })()""")
    cdp.call("Input.dispatchMouseEvent", type="mouseMoved", **point)
    for kind in ("mousePressed", "mouseReleased"):
        cdp.call("Input.dispatchMouseEvent", type=kind, **point, button="left", clickCount=1)
    assert cdp.eval("!agentDetail.hidden")
    cdp.call("Input.dispatchMouseEvent", type="mouseMoved", x=1000, y=400)
    time.sleep(0.5)
    assert cdp.eval("agentDetail.hidden && !document.querySelector('.agent:hover')")
    assert cdp.eval("""(() => {
      const row = document.activeElement;
      if (!row.matches('.agent.working') || !row.previousElementSibling) return false;
      pinnedAgents.add(row.dataset.agent);
      reorderRoster(currentAgents);
      return row === document.activeElement && row === rosterEl.querySelector('.agent');
    })()""")
    assert cdp.eval("agentDetail.hidden")


def test_row_under_stationary_mouse_waits_for_motion(local_rows):
    cdp = local_rows
    settle = 'new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(done)))'
    point = cdp.eval("""(() => {
      window.firstRow = rosterEl.querySelector('.agent[data-agent]');
      const r=firstRow.getBoundingClientRect();
      setRosterSelectMode(true);
      for(const agent of currentAgents)toggleBulkAgent(agent.name);
      return {x:Math.round(r.left+r.width/2),y:Math.round(r.top+10)};
    })()""")
    cdp.eval(settle)
    cdp.call("Input.dispatchMouseEvent", type="mouseMoved", **point)
    assert cdp.eval("!rosterBulkBar.hidden && !firstRow.matches(':hover') && agentDetail.hidden")
    cdp.eval("setRosterSelectMode(false);" + settle)
    assert cdp.eval("firstRow.matches(':hover')")
    assert cdp.eval("agentDetail.hidden")
    cdp.call("Input.dispatchMouseEvent", type="mouseMoved", x=point['x']+1, y=point['y'])
    assert cdp.eval("detailAnchor===firstRow && !agentDetail.hidden")
    cdp.call("Input.dispatchKeyEvent", type="keyDown", key="Escape")
    cdp.call("Input.dispatchMouseEvent", type="mouseMoved", x=point['x']+2, y=point['y'])
    assert cdp.eval("agentDetail.hidden")

    # Reordering under the same point must not open the newly pinned row.
    cdp.eval("""window.nextRow=rosterEl.querySelectorAll('.agent[data-agent]')[1];
      pinnedAgents.add(nextRow.dataset.agent);reorderRoster(currentAgents);
      railMoves.get(nextRow)?.finished.then(()=>true)""")
    cdp.eval(settle)
    assert cdp.eval("nextRow.matches(':hover') && agentDetail.hidden")

    # A real Tab into that row still opens the card without mouse movement.
    cdp.eval("""const beforeRow=document.createElement('button');
      nextRow.before(beforeRow);beforeRow.focus({preventScroll:true})""")
    for kind in ("keyDown", "keyUp"):
        cdp.call("Input.dispatchKeyEvent", type=kind, key="Tab", code="Tab", windowsVirtualKeyCode=9)
    assert cdp.eval("document.activeElement===nextRow && detailAnchor===nextRow && !agentDetail.hidden")


def test_return_to_same_row_coordinates_after_leaving_window(local_rows):
    cdp = local_rows
    point = cdp.eval("""(() => {
      const r=rosterEl.querySelector('.agent[data-agent]').getBoundingClientRect();
      return {x:Math.round(r.left+70),y:Math.round(r.top+18)};
    })()""")
    cdp.call("Input.dispatchMouseEvent", type="mouseMoved", **point)
    assert cdp.eval("!agentDetail.hidden")
    cdp.call("Input.dispatchMouseEvent", type="mouseMoved", x=-20, y=point["y"])
    time.sleep(0.5)
    assert cdp.eval("agentDetail.hidden")
    cdp.call("Input.dispatchMouseEvent", type="mouseMoved", **point)
    assert cdp.eval("!agentDetail.hidden")
