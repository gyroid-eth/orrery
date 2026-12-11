"""Tests for shared telemetry CSS, Settings Machines & Hover card, auto-enable peers, and B4 503 maintenance mode."""
from __future__ import annotations

import asyncio
import contextlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import pytest

BRIDGE = Path(__file__).resolve().parents[1]
if str(BRIDGE) not in sys.path:
    sys.path.insert(0, str(BRIDGE))

NODE = shutil.which("node")
from test_cockpit_portrait_fallback_and_crew_counts import CHROMIUM, _fixture_cockpit_app, _launch_chromium


def test_shared_telemetry_network_graph_css_proxy_and_deduplication(monkeypatch):
    from aiohttp import ClientSession, web
    from aiohttp.test_utils import TestClient, TestServer
    import orrery_backend as ob

    html = (BRIDGE / "cockpit.html").read_text(encoding="utf-8")
    assert '<link rel="stylesheet" href="/telemetry/static/network_graph.css">' in html
    assert ".miniorrery.telemetry-physics{touch-action:none;user-select:none;cursor:grab}" in html
    assert ".miniorrery.telemetry-physics.is-panning{cursor:grabbing}" in html
    for removed in (
        ".miniorrery.telemetry-physics .node .node-halo",
        ".miniorrery.telemetry-physics .node .ctx-arc",
        ".miniorrery.telemetry-physics .node .motion-ring",
        ".miniorrery.telemetry-physics .node .annot-pill",
        ".miniorrery.telemetry-physics .node .provider-badge",
        ".miniorrery.telemetry-physics .edge-count",
    ):
        assert removed not in html, removed

    css_payload = ":is(#net, .miniorrery.telemetry-physics) .node .ring { stroke: #f2b65a; }\n"

    async def scenario():
        async def serve_css(_r):
            return web.Response(text=css_payload, content_type="text/css")

        dash_app = web.Application()
        dash_app.router.add_get("/network_graph.css", serve_css)
        dash_runner = web.AppRunner(dash_app, access_log=None)
        await dash_runner.setup()
        dash_site = web.TCPSite(dash_runner, "127.0.0.1", 0)
        await dash_site.start()
        dash_port = dash_site._server.sockets[0].getsockname()[1]
        monkeypatch.setattr(ob, "DASHBOARD_URL", f"http://127.0.0.1:{dash_port}")

        app = ob.create_app("tmux")
        app.cleanup_ctx.clear()
        app[ob.HTTP_SESSION_KEY] = ClientSession()
        try:
            async with TestClient(TestServer(app, host="127.0.0.1")) as client:
                async with client.get("/telemetry/static/network_graph.css") as resp:
                    assert resp.status == 200
                    assert resp.headers.get("Content-Type", "").startswith("text/css")
                    assert await resp.text() == css_payload

                async with client.get("/telemetry/static/other.css") as resp:
                    assert resp.status == 404
        finally:
            await app[ob.HTTP_SESSION_KEY].close()
            await dash_runner.cleanup()

    asyncio.run(scenario())


def test_peer_style_proxy_bounds_origin_and_errors(monkeypatch):
    from aiohttp import ClientSession, web
    from aiohttp.test_utils import TestClient, TestServer
    import orrery_backend as ob

    recorded: list[dict] = []
    style_state = {"emoji": None, "color": None}

    async def handle_peer_style(request: web.Request) -> web.Response:
        body = await request.read()
        recorded.append(
            {
                "method": request.method,
                "origin": request.headers.get("Origin"),
                "content_type": request.headers.get("Content-Type"),
                "body": body.decode("utf-8") if body else "",
            }
        )
        if request.method == "GET":
            return web.json_response(
                {
                    "configured": True,
                    "machine": "LocalBox",
                    "style": {
                        "glyph": style_state["emoji"] or "\u25C6",
                        "emoji": style_state["emoji"],
                        "color": style_state["color"] or "#f2b65a",
                    },
                    "auto_style": {"glyph": "\u25C6", "color": "#f2b65a"},
                }
            )
        payload = json.loads(body.decode("utf-8"))
        if "emoji" in payload:
            style_state["emoji"] = payload["emoji"]
        if "color" in payload:
            style_state["color"] = payload["color"]
        return web.json_response(
            {
                "ok": True,
                "style": {
                    "glyph": style_state["emoji"] or "\u25C6",
                    "emoji": style_state["emoji"],
                    "color": style_state["color"] or "#f2b65a",
                },
                "auto_style": {"glyph": "\u25C6", "color": "#f2b65a"},
            }
        )

    async def scenario():
        dash_app = web.Application()
        dash_app.router.add_get("/api/peer-style", handle_peer_style)
        dash_app.router.add_post("/api/peer-style", handle_peer_style)
        dash_runner = web.AppRunner(dash_app, access_log=None)
        await dash_runner.setup()
        dash_site = web.TCPSite(dash_runner, "127.0.0.1", 0)
        await dash_site.start()
        dash_port = dash_site._server.sockets[0].getsockname()[1]
        dash_url = f"http://127.0.0.1:{dash_port}"
        monkeypatch.setattr(ob, "DASHBOARD_URL", dash_url)

        app = ob.create_app("tmux")
        app.cleanup_ctx.clear()
        app[ob.HTTP_SESSION_KEY] = ClientSession()
        try:
            async with TestClient(TestServer(app, host="127.0.0.1")) as client:
                async with client.get("/telemetry/peer-style") as resp:
                    assert resp.status == 200
                    data = await resp.json()
                    assert data["configured"] is True
                    assert data["machine"] == "LocalBox"
                    assert recorded[-1]["origin"] == dash_url

                async with client.post(
                    "/telemetry/peer-style",
                    json={"emoji": "🧭", "color": "#68b6d6"},
                ) as resp:
                    assert resp.status == 200
                    data = await resp.json()
                    assert data["ok"] is True
                    assert data["style"]["emoji"] == "🧭"
                    assert data["style"]["color"] == "#68b6d6"
                    assert recorded[-1]["origin"] == dash_url

                # A linked machine's override travels with the peer label.
                async with client.post(
                    "/telemetry/peer-style",
                    json={"peer": "WSL", "color": "#63c98a"},
                ) as resp:
                    assert resp.status == 200
                    assert json.loads(recorded[-1]["body"]) == {
                        "peer": "WSL",
                        "color": "#63c98a",
                    }
                    assert recorded[-1]["origin"] == dash_url

                # >4 KiB JSON rejected with 413 without reaching upstream
                before = len(recorded)
                oversized = json.dumps({"color": "#68b6d6", "pad": "x" * 5000}).encode("utf-8")
                async with client.post(
                    "/telemetry/peer-style",
                    data=oversized,
                    headers={"Content-Type": "application/json"},
                ) as resp:
                    assert resp.status == 413
                assert len(recorded) == before

                # Non-object JSON rejected with 400
                async with client.post(
                    "/telemetry/peer-style",
                    data=b"[1, 2, 3]",
                    headers={"Content-Type": "application/json"},
                ) as resp:
                    assert resp.status == 400
                assert len(recorded) == before

                # Cross-origin POST rejected with 403
                async with client.post(
                    "/telemetry/peer-style",
                    json={"color": "#68b6d6"},
                    headers={"Origin": "https://evil.example"},
                ) as resp:
                    assert resp.status == 403
                assert len(recorded) == before
        finally:
            await app[ob.HTTP_SESSION_KEY].close()
            await dash_runner.cleanup()

    asyncio.run(scenario())


def test_cutover_maintenance_503_sentinel(tmp_path, monkeypatch):
    from aiohttp import ClientSession, web
    from aiohttp.test_utils import TestClient, TestServer
    import orrery_backend as ob

    agentstack_home = tmp_path / "agentstack-home"
    runtime_dir = agentstack_home / "runtime"
    runtime_dir.mkdir(parents=True)
    sentinel = runtime_dir / "cutover-maintenance.json"
    monkeypatch.setenv("AGENTSTACK_HOME", str(agentstack_home))

    async def scenario():
        app = ob.create_app("tmux")
        app.cleanup_ctx.clear()
        app[ob.HTTP_SESSION_KEY] = ClientSession()
        prefs_file = tmp_path / "prefs.json"
        orig_read_prefs = ob.read_prefs
        orig_write_prefs = ob.write_prefs
        orig_prefs_response = ob.prefs_response
        monkeypatch.setattr(ob, "PREFS_PATH", prefs_file)
        monkeypatch.setattr(ob, "read_prefs", lambda _p=prefs_file: orig_read_prefs(prefs_file))
        monkeypatch.setattr(ob, "write_prefs", lambda v: orig_write_prefs(v, prefs_file))
        monkeypatch.setattr(ob, "prefs_response", lambda: orig_prefs_response(prefs_file))
        try:
            async with TestClient(TestServer(app, host="127.0.0.1")) as client:
                # 1. Missing sentinel -> normal 200
                assert ob._cutover_maintenance_active() is False
                async with client.put("/telemetry/prefs", json={"set": {"oc-settings-hover-card": "1"}}) as resp:
                    assert resp.status == 200

                # 2. Active 0600 sentinel -> writes return 503 with Retry-After: 5; GET still 200
                sentinel.write_text(json.dumps({"active": True}), encoding="utf-8")
                os.chmod(sentinel, 0o600)
                assert ob._cutover_maintenance_active() is True
                async with client.put("/telemetry/prefs", json={"set": {"oc-settings-hover-card": "0"}}) as resp:
                    assert resp.status == 503
                    assert resp.headers.get("Retry-After") == "5"
                    assert await resp.json() == {
                        "ok": False,
                        "error": "Scope cutover maintenance in progress. Try again shortly.",
                    }
                async with client.get("/telemetry/prefs") as resp:
                    assert resp.status == 200

                # 3. Inactive sentinel -> normal 200
                sentinel.write_text(json.dumps({"active": False}), encoding="utf-8")
                assert ob._cutover_maintenance_active() is False
                async with client.put("/telemetry/prefs", json={"set": {"oc-settings-hover-card": "0"}}) as resp:
                    assert resp.status == 200

                # 4. Symlink sentinel -> refused (inactive) -> normal 200
                real_target = tmp_path / "real-maintenance.json"
                real_target.write_text(json.dumps({"active": True}), encoding="utf-8")
                sentinel.unlink()
                sentinel.symlink_to(real_target)
                assert ob._cutover_maintenance_active() is False
                async with client.put("/telemetry/prefs", json={"set": {"oc-settings-hover-card": "1"}}) as resp:
                    assert resp.status == 200

                # 5. Removed sentinel -> normal 200
                sentinel.unlink()
                assert ob._cutover_maintenance_active() is False
                async with client.put("/telemetry/prefs", json={"set": {"oc-settings-hover-card": "1"}}) as resp:
                    assert resp.status == 200
        finally:
            await app[ob.HTTP_SESSION_KEY].close()

    asyncio.run(scenario())


def test_conversation_mail_card_uses_machine_color_and_emoji():
    if not NODE:
        pytest.skip("node is not installed")
    script = f"""
    const fs = require('fs');
    const vm = require('vm');
    function makeEl(tag){{
      const attrs = {{}};
      const props = {{}};
      const el = {{
        tagName: String(tag).toUpperCase(),
        className: '',
        children: [],
        dataset: {{}},
        style: {{
          setProperty(k, v){{ props[k] = String(v); }},
          removeProperty(k){{ delete props[k]; }},
          getPropertyValue(k){{ return props[k] || ''; }},
        }},
        classList: {{
          add(...c){{ const s = new Set(el.className.split(/\\s+/).filter(Boolean)); c.forEach(x=>s.add(x)); el.className = [...s].join(' '); }},
          remove(...c){{ const s = new Set(el.className.split(/\\s+/).filter(Boolean)); c.forEach(x=>s.delete(x)); el.className = [...s].join(' '); }},
          toggle(c, on){{ if (on) this.add(c); else this.remove(c); }},
          contains(c){{ return el.className.split(/\\s+/).includes(c); }},
        }},
        setAttribute(k, v){{ attrs[k] = String(v); }},
        getAttribute(k){{ return Object.prototype.hasOwnProperty.call(attrs, k) ? attrs[k] : null; }},
        append(...items){{ for (const x of items) this.appendChild(typeof x === 'string' ? {{ textContent: x }} : x); }},
        appendChild(c){{ this.children.push(c); c.parentNode = this; return c; }},
        prepend(c){{ this.children.unshift(c); c.parentNode = this; return c; }},
        addEventListener(){{}},
        remove(){{}},
        querySelectorAll(sel){{
          const out = [];
          const cls = sel.startsWith('.') ? sel.slice(1) : null;
          function walk(n){{
            for (const c of (n.children || [])){{
              if (cls && (c.className || '').split(/\\s+/).includes(cls)) out.push(c);
              walk(c);
            }}
          }}
          walk(this);
          return out;
        }},
        querySelector(sel){{ return this.querySelectorAll(sel)[0] || null; }},
        closest(){{ return null; }},
        matches(){{ return false; }},
        getBoundingClientRect(){{ return {{ width: 0, height: 0, left: 0, top: 0, bottom: 0 }}; }},
      }};
      return el;
    }}
    const doc = {{ createElement: makeEl, createTextNode: t => ({{ textContent: String(t) }}) }};
    const sandbox = {{
      window: {{
        document: doc,
        OrreryPeerFixture: {{
          visibleSnapshot: () => ({{
            machines: [
              {{ id: 'inst-b', name: 'RemoteHost', slug: 'remote-host', glyph: '\\u25B2', emoji: '🦊', color: '#e87f9a', tone_token: 'peer-a', isLocal: false }},
            ],
          }}),
        }},
      }},
      document: doc,
      getComputedStyle: () => ({{ columnGap: '0' }}),
      requestAnimationFrame: fn => fn(),
    }};
    sandbox.window.window = sandbox.window;
    vm.runInNewContext(fs.readFileSync({json.dumps(str(BRIDGE / "conversation_mail.js"))}, 'utf8'), sandbox);
    const article = makeEl('article');
    sandbox.window.OrreryConversationMail.render({{
      ts: '2026-12-07T02:00:00Z',
      mail: [{{ direction: 'received', sender: 'Alpha@remote-host', recipients: ['Beta'], subject: 'Hi', importance: 'normal', coverage: 'complete', body: 'Hello' }}],
    }}, article, {{ name: 'Beta' }});
    const badge = article.querySelector('.conversation-mail-machine');
    const glyph = article.querySelector('.conversation-mail-machine-glyph');
    console.log(JSON.stringify({{
      glyph: glyph && glyph.textContent,
      cloudInk: badge && badge.style.getPropertyValue('--cloud-ink'),
      cloudRgb: badge && badge.style.getPropertyValue('--cloud-rgb'),
      ringColor: badge && badge.style.getPropertyValue('--peer-ring-color'),
    }}));
    """
    res = subprocess.run([NODE, "-e", script], text=True, capture_output=True, timeout=15)
    assert res.returncode == 0, res.stderr
    out = json.loads(res.stdout)
    assert out == {
        "glyph": "🦊",
        "cloudInk": "#e87f9a",
        "cloudRgb": "232, 127, 154",
        "ringColor": "#e87f9a",
    }


@pytest.mark.skipif(not CHROMIUM, reason="set ORRERY_CHROME or install chromium")
def test_cockpit_settings_machines_hover_card_and_auto_enable_peers(tmp_path, monkeypatch):
    from aiohttp import web

    style_state = {"emoji": None, "color": None}
    peer_colors: dict[str, str] = {}
    snapshot_state = {"configured": True}
    style_posts: list[dict] = []

    def current_snapshot():
        if not snapshot_state["configured"]:
            return {"configured": False}
        return {
            "configured": True,
            "synthetic": False,
            "machines": [
                {
                    "id": "inst-a",
                    "mail_instance_id": "inst-a",
                    "name": "LocalBox",
                    "slug": "local-box",
                    "glyph": style_state["emoji"] or "\u25C6",
                    "emoji": style_state["emoji"],
                    "color": style_state["color"] or "#f2b65a",
                    "tone_token": "local",
                    "isLocal": True,
                    "shareable": True,
                },
                {
                    "id": "inst-b",
                    "mail_instance_id": "inst-b",
                    "name": "WSL",
                    "slug": "wsl",
                    "peer_id": "WSL",
                    "glyph": "\u25B2",
                    "emoji": "🚀",
                    "color": peer_colors.get("WSL", "#b48ef0"),
                    "color_override": "WSL" in peer_colors,
                    "tone_token": "peer-a",
                    "isLocal": False,
                    "shareable": True,
                    "connection": {"state": "connected"},
                },
            ],
            "agents": [
                {
                    "mail_instance_id": "inst-a",
                    "agent_id": "1",
                    "name": "Alpha",
                    "isLocal": True,
                    "shareable": True,
                    "running": True,
                    "act_state": "wait",
                },
                {
                    "mail_instance_id": "inst-b",
                    "agent_id": "2",
                    "name": "Alpha",
                    "isLocal": False,
                    "shareable": True,
                    "running": True,
                    "act_state": "work",
                    "program": "codex-cli",
                    "provider": "openai",
                    "address_confirmation": {"status": "confirmed"},
                },
            ],
            "messages": [],
        }

    ready_event = threading.Event()
    loop_holder: dict = {}

    def server_thread():
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        loop_holder["loop"] = loop

        async def dash_agents(_r):
            return web.json_response(
                {
                    "ok": True,
                    "agents": [
                        {
                            "name": "Alpha",
                            "running": True,
                            "act_state": "wait",
                            "program": "codex-cli",
                            "provider": "openai",
                            "model": "codex-default",
                            "annot": {"role": "Lead"},
                        }
                    ],
                }
            )

        async def dash_peer_style(request: web.Request):
            if request.method == "POST":
                payload = await request.json()
                style_posts.append(payload)
                if "peer" in payload:
                    if payload.get("color"):
                        peer_colors[str(payload["peer"])] = payload["color"]
                    else:
                        peer_colors.pop(str(payload["peer"]), None)
                    return web.json_response(
                        {"ok": True, "peer": payload["peer"], "color": payload.get("color")}
                    )
                if "emoji" in payload:
                    style_state["emoji"] = payload["emoji"]
                if "color" in payload:
                    style_state["color"] = payload["color"]
                return web.json_response(
                    {
                        "ok": True,
                        "style": {
                            "glyph": style_state["emoji"] or "\u25C6",
                            "emoji": style_state["emoji"],
                            "color": style_state["color"] or "#f2b65a",
                        },
                        "auto_style": {"glyph": "\u25C6", "color": "#f2b65a"},
                    }
                )
            return web.json_response(
                {
                    "configured": snapshot_state["configured"],
                    "machine": "LocalBox" if snapshot_state["configured"] else None,
                    "style": (
                        {
                            "glyph": style_state["emoji"] or "\u25C6",
                            "emoji": style_state["emoji"],
                            "color": style_state["color"] or "#f2b65a",
                        }
                        if snapshot_state["configured"]
                        else None
                    ),
                    "auto_style": {"glyph": "\u25C6", "color": "#f2b65a"} if snapshot_state["configured"] else None,
                    "peer_colors": dict(peer_colors),
                }
            )

        async def start():
            async def dash_peer_snapshot(_r):
                return web.json_response(current_snapshot())

            async def dash_graph(_r):
                return web.json_response({"nodes": [{"name": "Alpha", "running": True}], "links": [], "spawn": []})

            async def dash_messages(_r):
                return web.json_response({"messages": []})

            async def dash_annotations(_r):
                return web.json_response({"annotations": {}})

            async def dash_version(_r):
                return web.json_response({"ok": True, "api": 36})

            async def dash_css(_r):
                return web.Response(text="/* shared graph css */\n", content_type="text/css")

            dash_app = web.Application()
            dash_app.router.add_get("/api/agents", dash_agents)
            dash_app.router.add_get("/api/peer-snapshot", dash_peer_snapshot)
            dash_app.router.add_get("/api/peer-style", dash_peer_style)
            dash_app.router.add_post("/api/peer-style", dash_peer_style)
            dash_app.router.add_get("/api/graph", dash_graph)
            dash_app.router.add_get("/api/messages-since", dash_messages)
            dash_app.router.add_get("/api/annotations", dash_annotations)
            dash_app.router.add_get("/api/version", dash_version)
            dash_app.router.add_get("/network_graph.css", dash_css)
            dash_runner = web.AppRunner(dash_app, access_log=None)
            await dash_runner.setup()
            dash_site = web.TCPSite(dash_runner, "127.0.0.1", 0)
            await dash_site.start()
            dash_port = dash_site._server.sockets[0].getsockname()[1]

            backend_app, session = _fixture_cockpit_app(
                tmp_path, monkeypatch, f"http://127.0.0.1:{dash_port}",
            )
            backend_runner = web.AppRunner(backend_app, access_log=None)
            await backend_runner.setup()
            backend_site = web.TCPSite(backend_runner, "127.0.0.1", 0)
            await backend_site.start()
            loop_holder["backend_port"] = backend_site._server.sockets[0].getsockname()[1]
            loop_holder["stop"] = (session, backend_runner, dash_runner)
            ready_event.set()

        loop.run_until_complete(start())
        try:
            loop.run_forever()
        finally:
            session, backend_runner, dash_runner = loop_holder["stop"]
            loop.run_until_complete(session.close())
            loop.run_until_complete(backend_runner.cleanup())
            loop.run_until_complete(dash_runner.cleanup())
            loop.close()

    t = threading.Thread(target=server_thread, daemon=True)
    t.start()
    assert ready_event.wait(timeout=10)
    base_url = f"http://127.0.0.1:{loop_holder['backend_port']}"

    user_dir = tempfile.mkdtemp(prefix="orrery-settings-machines-")
    with contextlib.ExitStack() as stack:
        stack.callback(shutil.rmtree, user_dir, ignore_errors=True)
        stack.callback(t.join, timeout=5)
        stack.callback(loop_holder["loop"].call_soon_threadsafe, loop_holder["loop"].stop)
        cdp = stack.enter_context(_launch_chromium(user_dir, window_size="1280,820"))
        # 1. Navigate WITHOUT ?peer_preview=1 -> auto-enables because configured=true!
        cdp.call("Page.navigate", url=f"{base_url}/cockpit.html")
        deadline = time.time() + 15
        while time.time() < deadline:
            ready = cdp.eval(
                "document.readyState === 'complete' && Boolean(window.OC && window.OC.peer"
                " && document.querySelector('[data-peer-machine-toggle=\"inst-b\"]')"
                " && document.querySelector('.agent[data-name=\"Alpha\"]:not([data-peer-remote=\"1\"])')"
                " && document.querySelector('#orrery .peer-agent'))"
            )
            if ready:
                break
            time.sleep(0.1)
        else:
            raise AssertionError("Cockpit did not render the local roster and auto-enabled peer graph")

        auto_state = cdp.eval(
            """(() => ({
              peerEnabled: window.OC.peer.enabled(),
              hasRemoteGroup: Boolean(document.querySelector('[data-peer-machine-toggle="inst-b"]')),
              remoteEmoji: document.querySelector('[data-peer-machine-toggle="inst-b"] .peer-machine-glyph')?.textContent,
              hasMiniPeerNode: Boolean(document.querySelector('#orrery .peer-agent')),
              hoverCardsDefault: window.OC.hoverCardsEnabled(),
            }))()"""
        )
        assert auto_state["peerEnabled"] is True
        assert auto_state["hasRemoteGroup"] is True
        assert auto_state["remoteEmoji"] == "🚀"
        assert auto_state["hasMiniPeerNode"] is True
        assert auto_state["hoverCardsDefault"] is True

        # 2. Hover card toggle: default ON opens agentDetail, turning OFF prevents agentDetail while keeping title/aria-label
        hover_res = cdp.eval(
            """(async () => {
              const row = document.querySelector('.agent[data-name="Alpha"]:not([data-peer-remote="1"])');
              row.dispatchEvent(new MouseEvent('mouseenter', { bubbles: false }));
              await new Promise(r => setTimeout(r, 80));
              const openWhenOn = !document.getElementById('agentDetail').hidden;

              document.getElementById('settingsPopover').showPopover();
              const toggle = document.getElementById('hoverCardToggle');
              const checkedBefore = toggle.checked;
              toggle.checked = false;
              toggle.dispatchEvent(new Event('change', { bubbles: true }));
              await new Promise(r => setTimeout(r, 40));

              row.dispatchEvent(new MouseEvent('mouseenter', { bubbles: false }));
              await new Promise(r => setTimeout(r, 80));
              const openWhenOff = !document.getElementById('agentDetail').hidden;

              const miniNode = document.querySelector('#orrery .orrery-agent[data-agent="Alpha"]');
              if (miniNode) miniNode.dispatchEvent(new MouseEvent('mouseenter', { bubbles: false }));
              await new Promise(r => setTimeout(r, 80));
              const miniOpenWhenOff = !document.getElementById('agentDetail').hidden;

              return {
                openWhenOn,
                checkedBefore,
                hoverEnabledAfter: window.OC.hoverCardsEnabled(),
                storedPref: localStorage.getItem('oc-settings-hover-card'),
                openWhenOff,
                miniOpenWhenOff,
                rowHasTitle: Boolean(row.querySelector('[title]')?.getAttribute('title')),
                rowHasAria: Boolean(row.querySelector('[aria-label]')?.getAttribute('aria-label')),
                miniHasAria: Boolean(miniNode?.getAttribute('aria-label')),
              };
            })()"""
        )
        assert hover_res["openWhenOn"] is True, hover_res
        assert hover_res["checkedBefore"] is True, hover_res
        assert hover_res["hoverEnabledAfter"] is False, hover_res
        assert hover_res["storedPref"] == "0", hover_res
        assert hover_res["openWhenOff"] is False, hover_res
        assert hover_res["miniOpenWhenOff"] is False, hover_res
        assert hover_res["rowHasTitle"] is True, hover_res
        assert hover_res["rowHasAria"] is True, hover_res
        assert hover_res["miniHasAria"] is True, hover_res

        # 3. Settings Machines section: swatches, custom color, emoji input, Reset to auto, read-only remote row
        machines_res = cdp.eval(
            """(async () => {
              const waitFor = async (label, ready) => {
                const deadline = performance.now() + 3000;
                while (!ready()) {
                  if (performance.now() >= deadline) throw new Error('Timed out waiting for ' + label);
                  await new Promise(requestAnimationFrame);
                }
              };
              document.querySelector('.settings-rail-item[data-block="orrery"]').click();
              const host = document.getElementById('peerMachinesSettings');
              await waitFor('machine settings', () => !host.hidden && peerStyleLoaded);
              const swatches = [...host.querySelectorAll('.peer-machines-swatches [data-peer-swatch]')].map(b => b.dataset.peerSwatch);
              const remoteRow = host.querySelector('.peer-machine-remote-row');
              const localBadge = () => document.querySelector('.agent[data-name="Alpha"] .peer-local-badge');

              // Click cyan swatch and set emoji
              host.querySelector('[data-peer-swatch="#68b6d6"]').click();
              await waitFor('saved color', () => !peerStyleBusy && peerStyleState.style.color === '#68b6d6');
              const emojiInput = document.getElementById('peerMachineEmoji');
              emojiInput.value = '🧭';
              emojiInput.dispatchEvent(new Event('change', { bubbles: true }));
              await waitFor('saved emoji on the badge', () => !peerStyleBusy && localBadge()?.textContent.includes('🧭'));

              const localBadgeText = localBadge()?.textContent || '';
              const localBadgeColor = localBadge()?.style.getPropertyValue('--cloud-ink') || '';

              document.getElementById('peerStyleReset').click();
              await waitFor('reset badge', () => !peerStyleBusy && localBadge() && !localBadge().textContent.includes('🧭'));
              const afterResetGlyph = document.querySelector('.agent[data-name="Alpha"] .peer-local-badge-glyph')?.textContent || '';

              return {
                hostHidden: host.hidden,
                swatches,
                remoteTitle: remoteRow?.getAttribute('title'),
                remoteName: remoteRow?.querySelector('.peer-machine-remote-name')?.textContent,
                remoteGlyph: remoteRow?.querySelector('.peer-machine-remote-glyph')?.textContent,
                localBadgeText,
                localBadgeColor,
                afterResetGlyph,
              };
            })()"""
        )
        assert machines_res["hostHidden"] is False, machines_res
        assert machines_res["swatches"] == ["#f2b65a", "#68b6d6", "#b48ef0", "#63c98a", "#e87f9a"]
        assert machines_res["remoteTitle"] == "WSL color on this machine"
        assert machines_res["remoteName"] == "WSL"
        assert machines_res["remoteGlyph"] == "🚀"
        assert "🧭" in machines_res["localBadgeText"]
        assert machines_res["localBadgeColor"] == "#68b6d6"
        # Machines are shown by color: Reset to auto removes the custom emoji,
        # and no default shape glyph is drawn in its place.
        assert machines_res["afterResetGlyph"] == ""
        assert {"color": "#68b6d6"} in style_posts
        assert {"emoji": "🧭"} in style_posts
        assert {"emoji": None, "color": None} in style_posts

        # 3b. Linked-machine rows edit this machine's override: same swatches
        # and color input, reset only while color_override is true. The peer
        # label comes from peer_id, so "WSL" must not become its slug "wsl".
        remote_res = cdp.eval(
            """(async () => {
              const waitFor = async (label, ready) => {
                const deadline = performance.now() + 4000;
                while (!ready()) {
                  if (performance.now() >= deadline) throw new Error('Timed out waiting for ' + label);
                  await new Promise(requestAnimationFrame);
                }
              };
              const host = document.getElementById('peerMachinesSettings');
              const row = () => host.querySelector('.peer-machine-remote-row');
              const rowColor = () => row()?.style.getPropertyValue('--cloud-ink') || '';
              const remoteSwatches = [...row().querySelectorAll('.peer-machine-remote-swatches [data-peer-swatch]')]
                .map(b => b.dataset.peerSwatch);
              const hasPicker = Boolean(row().querySelector('input[type="color"]'));
              const initialColor = rowColor();
              const resetBefore = row().querySelector('[data-peer-reset]');

              row().querySelector('[data-peer-swatch="#63c98a"]').click();
              await waitFor('remote swatch save', () => !peerStyleBusy && rowColor() === '#63c98a');
              const resetAfter = row().querySelector('[data-peer-reset]');
              const swatchPressed = row().querySelector('[data-peer-swatch="#63c98a"]').getAttribute('aria-pressed');

              const picker = row().querySelector('input[type="color"]');
              picker.value = '#e87f9a';
              picker.dispatchEvent(new Event('change', { bubbles: true }));
              await waitFor('remote custom color', () => !peerStyleBusy && rowColor() === '#e87f9a');

              row().querySelector('[data-peer-reset]').click();
              await waitFor('remote reset', () => !peerStyleBusy && rowColor() === '#b48ef0'
                && !row().querySelector('[data-peer-reset]'));

              return {
                remoteSwatches,
                hasPicker,
                initialColor,
                resetBefore: Boolean(resetBefore),
                resetAfter: Boolean(resetAfter),
                resetTitle: resetAfter?.getAttribute('title'),
                resetAria: resetAfter?.getAttribute('aria-label'),
                swatchPressed,
                finalColor: rowColor(),
                resetAfterReset: Boolean(row().querySelector('[data-peer-reset]')),
                help: [...host.querySelectorAll('.settings-help')].map(e => e.textContent).join(' '),
              };
            })()"""
        )
        assert remote_res["remoteSwatches"] == ["#f2b65a", "#68b6d6", "#b48ef0", "#63c98a", "#e87f9a"], remote_res
        assert remote_res["hasPicker"] is True, remote_res
        assert remote_res["initialColor"] == "#b48ef0", remote_res
        assert remote_res["resetBefore"] is False, remote_res
        assert remote_res["resetAfter"] is True, remote_res
        assert remote_res["resetTitle"] == "Reset WSL color to automatic", remote_res
        assert remote_res["resetAria"] == "Reset WSL color to automatic", remote_res
        assert remote_res["swatchPressed"] == "true", remote_res
        assert remote_res["finalColor"] == "#b48ef0", remote_res
        assert remote_res["resetAfterReset"] is False, remote_res
        assert "Linked machines' colors apply only on this machine." in remote_res["help"], remote_res
        assert {"peer": "WSL", "color": "#63c98a"} in style_posts
        assert {"peer": "WSL", "color": "#e87f9a"} in style_posts
        assert {"peer": "WSL", "color": None} in style_posts

        # 4. Configured=false keeps zero remote machines
        snapshot_state["configured"] = False
        unconfigured = cdp.eval(
            """(async () => {
              localStorage.removeItem('oc-settings-peer-preview');
              await pollPeerSnapshot();
              await new Promise(r => setTimeout(r, 120));
              return {
                remoteGroups: document.querySelectorAll('[data-peer-machine-group="1"]').length,
                machinesHidden: document.getElementById('peerMachinesSettings').hidden,
              };
            })()"""
        )
        assert unconfigured == {"remoteGroups": 0, "machinesHidden": True}
