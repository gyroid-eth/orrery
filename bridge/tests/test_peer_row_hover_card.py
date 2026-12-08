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
        [
            CHROMIUM, "--headless=new", "--disable-gpu", "--no-sandbox",
            "--use-mock-keychain", "--password-store=basic",
            f"--remote-debugging-port={port}", f"--user-data-dir={user_dir}",
            "--window-size=1280,900", "about:blank",
        ],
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

        # The mini-graph dock is the same small hover card, not a second
        # full-width assembly. Check the shared labels/order and widths both
        # in the normal rail and in a deliberately wide right pane.
        def mini_point():
            return cdp.eval(
                """(async () => {
                  const node=document.querySelector('#orrery .mini-agent[data-agent="WorkerAlphaLongRemote"]');
                  if(!node)return null;
                  node.scrollIntoView({block:'nearest',inline:'nearest'});
                  await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));
                  const hit=node.querySelector('.orrery-hit');
                  const rect=(hit||node).getBoundingClientRect();
                  return {x:rect.left+rect.width/2,y:rect.top+rect.height/2};
                })()"""
            )

        def mini_dock():
            return cdp.eval(
                """(() => {
                  const card=document.getElementById('agentDetail');
                  const control=card.querySelector('.effort-control');
                  const portrait=card.querySelector('.agent-detail-dock-portrait .conversation-avatar');
                  return {hidden:card.hidden,labels:[...card.querySelectorAll('.agent-detail-dock-label')]
                    .map(label=>label.textContent),width:card.getBoundingClientRect().width,
                    slider:control?control.getBoundingClientRect().width:0,
                    name:card.querySelector('.agent-detail-name')?.textContent||'',
                    model:card.querySelector('.agent-detail-model')?.textContent||'',
                    parts:{model:Boolean(card.querySelector('.agent-detail-model')),
                      harness:Boolean(card.querySelector('.agent-detail-harness')),
                      directory:Boolean(card.querySelector('.agent-detail-directory')),
                      decode:Boolean(card.querySelector('.agent-detail-decode')),
                      context:Boolean(card.querySelector('.agent-detail-context')),
                      permissions:Boolean(card.querySelector('.agent-detail-permissions'))},
                    permissionsDisplay:getComputedStyle(card.querySelector('.agent-detail-permissions')).display,
                    text:card.textContent||'',portrait:Boolean(portrait),
                    docked:card.previousElementSibling.id==='mailGraphDivider'};
                })()"""
            )

        point=mini_point(); assert point
        cdp.eval("""(()=>{const node=document.querySelector('#orrery .mini-agent[data-agent=\"WorkerAlphaLongRemote\"]');
          node.dispatchEvent(new MouseEvent('mouseenter',{bubbles:false}));return true;})()""")
        time.sleep(.4)
        normal=mini_dock()
        assert normal["hidden"] is False and normal["docked"] is True
        assert normal["labels"] == [] and normal["permissionsDisplay"] == "flex", normal
        assert normal["parts"] == {'model': True, 'harness': True, 'directory': True,
                                   'decode': True, 'context': True, 'permissions': True}, normal
        assert normal["name"] == "WorkerAlphaLongRemote" and normal["model"] == "claude-sonnet-4-6"
        assert normal["portrait"] is True
        assert normal["width"] <= 390 and normal["slider"] <= normal["width"], normal
        assert "decode 48 tok/s · avg 48" in normal["text"]
        assert cdp.eval("Boolean(document.querySelector('#agentDetail [data-computer]'))")

        cdp.call("Emulation.setDeviceMetricsOverride", width=1600, height=900,
                 deviceScaleFactor=1, mobile=False)
        cdp.eval("document.querySelector('.grid').style.setProperty('--mail-width','900px')")
        time.sleep(.4)
        point=mini_point(); assert point
        cdp.eval("""(()=>{const node=document.querySelector('#orrery .mini-agent[data-agent=\"WorkerAlphaLongRemote\"]');
          node.dispatchEvent(new MouseEvent('mouseenter',{bubbles:false}));return true;})()""")
        time.sleep(.4)
        wide=mini_dock()
        assert wide["labels"] == [] and wide["permissionsDisplay"] == "flex", wide
        assert wide["width"] <= 390 and wide["slider"] <= wide["width"], wide
        assert wide["width"] >= 300, wide
        cdp.eval("document.querySelector('.grid').style.removeProperty('--mail-width')")
        cdp.call("Emulation.setDeviceMetricsOverride", width=1280, height=900,
                 deviceScaleFactor=1, mobile=False)
        cdp.eval("(()=>{const node=document.querySelector('#orrery .mini-agent[data-agent=\"WorkerAlphaLongRemote\"]');"
                 "node&&node.dispatchEvent(new MouseEvent('mouseleave',{bubbles:false}));"
                 "detailAnchor=null;agentDetail.hidden=true;return true;})()")
        cdp.call("Input.dispatchMouseEvent", type="mouseMoved", x=1000, y=400, buttons=0)
        time.sleep(.4)

        # Hovering reveals the same copy and edit controls as a local row.
        hover('.agent.peer-agent[data-peer-machine-id="inst-remote"]')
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
              return {taskShown,taskStatus,taskPosts:window.__rolePosts,actions:window.__peerActions};
            })()"""
        )
        assert actions["taskShown"] is True, actions
        assert actions["taskPosts"], actions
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
