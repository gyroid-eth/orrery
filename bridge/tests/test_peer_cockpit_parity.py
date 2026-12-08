"""Two-machine cockpit parity: Select, Mail links, and peer Exit.

The fixture is the same isolated mTLS pair as
``test_remote_terminal_browser.py``: a local tmux pane, a local Telemetry
dashboard, and a peer mobile relay.  Nothing here reaches a live port; the
browser blocks 8770/8781/8791/9443 and every server binds 127.0.0.1:0.

The pinned Telemetry contract checkout can predate the relay allowance for
``/view/terminal/session``.  The product change ships with the Telemetry PR,
so this test adds the one allowlisted tail to the in-process fixture only.
"""
from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
import threading
from pathlib import Path

import pytest
from aiohttp import ClientSession, web
from aiohttp.test_utils import TestServer

BRIDGE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(BRIDGE))

from test_peer_relay_cockpit import CHROMIUM, _free_port  # noqa: E402
from test_prompt_submission_e2e import FixturePaneResolver, receive  # noqa: E402
from test_remote_terminal_browser import remote_editor, telemetry_fixture  # noqa: E402
from tools.browser_startup import wait_for_page  # noqa: E402
from tools.docs_media.browser import Camera, CDP  # noqa: E402
import mobile_access  # noqa: E402
import orrery_backend as backend  # noqa: E402


def _exercise(url, tmp_path, state):
    port = _free_port()
    log = tmp_path / "chromium.log"
    proc = None
    page = None
    with log.open("wb") as output:
        proc = subprocess.Popen(
            [
                CHROMIUM, "--headless=new", "--no-sandbox", "--disable-background-networking",
                "--disable-component-update", "--disable-gpu", "--use-mock-keychain", "--password-store=basic",
                f"--remote-debugging-port={port}", f"--user-data-dir={tmp_path / 'browser'}", "about:blank",
            ],
            stdout=output,
            stderr=subprocess.STDOUT,
        )
    try:
        page = CDP(wait_for_page(proc, port, log)["webSocketDebuggerUrl"])
        camera = Camera(page, (1600, 1000), False)
        page.call("Network.setBlockedURLs", urls=["*/telemetry/usage*", *[
            f"*://127.0.0.1:{p}/*" for p in (8765, 8770, 8781, 8791, 9443)
        ]])
        page.call(
            "Page.addScriptToEvaluateOnNewDocument",
            source="""
                localStorage.setItem('oc-term-default-view','terminal');
                localStorage.setItem('oc-first-flight-v1','{"seen":true,"open":false}');
            """,
        )
        camera.open(url, "document.querySelector('#roster .agent')")
        camera.wait("document.querySelectorAll('#roster .agent').length >= 2")
        camera.click('[data-peer-machine-toggle="inst-b"]')
        camera.wait(
            "document.querySelector('[data-peer-machine-id=\"inst-b\"]').getAttribute('data-peer-open')==='1'"
        )

        # Select a peer row: it now carries the same bulk checkbox as a local row.
        assert camera.js("Boolean(document.querySelector('.peer-agent > .bulk-check'))")
        camera.click("#rosterSelectBtn")
        camera.wait("document.querySelector('.roster').classList.contains('select-mode')")
        camera.click(".peer-agent")
        camera.wait("document.querySelectorAll('.peer-agent.bulk-selected').length===1")
        selected = camera.js(
            """({
                count: document.getElementById('rosterBulkCount').textContent,
                messageDisabled: document.getElementById('rosterBulkMessage').disabled,
                messageTitle: document.getElementById('rosterBulkMessage').title,
                exitDisabled: document.getElementById('rosterBulkExit').disabled,
                exitConfirm: document.getElementById('rosterBulkExit').dataset.confirm,
                selectMode: document.querySelector('.roster').classList.contains('select-mode'),
            })"""
        )
        assert selected == {
            "count": "1 selected",
            "messageDisabled": False,
            "messageTitle": "Message selected agents",
            "exitDisabled": False,
            "exitConfirm": "Confirm Exit (1)",
            "selectMode": True,
        }

        # Message turns the selected party into a remote recipient chip.
        camera.click("#rosterBulkMessage")
        camera.wait("Boolean(document.querySelector('.prompt-party-chip'))")
        message = camera.js(
            """({
                chip: document.querySelector('.prompt-party-chip .prompt-party-name')?.textContent || '',
                machine: document.querySelector('.prompt-party-chip .prompt-party-machine')?.textContent || '',
                machineHidden: document.querySelector('.prompt-party-chip .prompt-party-machine')?.hidden,
                count: document.getElementById('rosterBulkCount')?.textContent || '',
            })"""
        )
        assert message["chip"] == "Fixture"
        assert message["machine"] == "node-b"
        assert message["machineHidden"] is False
        camera.js("promptRecipients.set([])")

        # Exit asks the peer for a scoped ticket, then uses it once.
        camera.click("#rosterSelectBtn")
        camera.wait("document.querySelector('.roster').classList.contains('select-mode')")
        camera.click(".peer-agent")
        camera.wait("document.querySelectorAll('.peer-agent.bulk-selected').length===1")
        camera.click("#rosterBulkExit")
        camera.click("#rosterBulkExit")
        camera.wait("toastEl.textContent.includes('BULK EXIT')")
        exited = camera.js(
            """({
                toast: toastEl.textContent,
                selected: document.querySelectorAll('.peer-agent.bulk-selected').length,
                barHidden: document.getElementById('rosterBulkBar').hidden,
                selectMode: document.querySelector('.roster').classList.contains('select-mode'),
            })"""
        )
        assert exited == {
            "toast": "BULK EXIT · 1 accepted",
            "selected": 0,
            "barHidden": True,
            "selectMode": False,
        }

        # A local Mail name and a remote one must point Mail at the agent and
        # open its pane; the remote name must not silently become a Mail-open
        # action. Record the events each click emits and compare the two.
        camera.js("if(OrreryMail.state().timeline)OrreryMail.toggleOrder();")
        camera.wait(
            "Boolean(document.querySelector('#mail .mail-assignee-peer[data-party-key=\"v1:inst-b:2\"]')"
            " && document.querySelector('#mail .mail-request button.mail-peer[data-party-key=\"v1:inst-b:2\"]')"
            " && document.querySelector('#mail .mail-request button.mail-peer[data-party-key=\"v1:inst-a:1\"]'))"
        )
        labels = camera.js(
            """(() => {
                const read = button => ({
                    disabled: button.disabled,
                    title: button.title,
                    aria: button.getAttribute('aria-label') || '',
                    remote: button.dataset.peerRemote || '',
                    party: button.dataset.partyKey || '',
                });
                return {
                    heading: read(document.querySelector('#mail .mail-assignee-peer[data-party-key="v1:inst-b:2"]')),
                    remote: read(document.querySelector('#mail .mail-request button.mail-peer[data-party-key="v1:inst-b:2"]')),
                };
            })()"""
        )
        for button in labels.values():
            assert button["disabled"] is False
            assert "Open pane" in button["title"]
            assert "Open pane" in button["aria"]
            assert "Open Mail" not in button["title"]
            assert button["remote"] == "1"
            assert button["party"] == "v1:inst-b:2"
        camera.js(
            """(() => {
                window.__mailEvents = [];
                for(const type of ['oc:filter-agent','oc:focus-agent']){
                    document.addEventListener(type, event => {
                        const detail = event.detail || {};
                        const party = detail.party || null;
                        window.__mailEvents.push({
                            type,
                            agent: detail.agent || '',
                            name: detail.name || '',
                            partyKey: party ? (party.party_key || party.partyKey ||
                                (party.mail_instance_id != null && party.agent_id != null
                                    ? 'v1:' + party.mail_instance_id + ':' + party.agent_id : '')) : '',
                            isRemote: detail.isRemote === true,
                        });
                    });
                }
                window.__clickMailName = async selector => {
                    window.__mailEvents = [];
                    document.querySelector(selector).click();
                    await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
                    return {
                        events: window.__mailEvents.slice(),
                        mail: OrreryMail.state(),
                        active: typeof activeSession === 'function' ? activeSession() : null,
                        remoteTabs: [...document.querySelectorAll('.remote-session')].map(el => el.dataset.session),
                        readerOpen: Boolean(document.querySelector('.conversation-panel:not([hidden])')),
                    };
                };
            })()"""
        )
        camera.js(
            """window.__clickMailName('#mail .mail-request button.mail-peer[data-party-key="v1:inst-a:1"]')"""
        )
        camera.wait(
            "activeSession()==='Fixture' && Boolean(document.querySelector('.conversation-panel:not([hidden])'))"
        )
        local = camera.js(
            """({
                events: window.__mailEvents.slice(),
                mail: OrreryMail.state(),
                active: activeSession(),
                readerOpen: Boolean(document.querySelector('.conversation-panel:not([hidden])')),
            })"""
        )
        remote = camera.js(
            """window.__clickMailName('#mail .mail-request button.mail-peer[data-party-key="v1:inst-b:2"]')"""
        )
        camera.wait("Boolean(document.querySelector('.remote-session[data-session=\"Fixture@node-b\"]'))")
        remote = camera.js(
            """({
                events: window.__mailEvents.slice(),
                mail: OrreryMail.state(),
                active: activeSession(),
                remoteTabs: [...document.querySelectorAll('.remote-session')].map(el => el.dataset.session),
            })"""
        )

        assert local["active"] == "Fixture" and local["readerOpen"] is True
        assert remote["active"] == "Fixture@node-b"
        assert remote["remoteTabs"] == ["Fixture@node-b"]
        assert local["mail"]["filterActive"] is True
        assert remote["mail"]["filterActive"] is True
        assert local["mail"]["activeFilter"] == "Fixture"
        assert remote["mail"]["peerParty"]["key"] == "v1:inst-b:2"
        local_events = [event["type"] for event in local["events"]]
        remote_events = [event["type"] for event in remote["events"]]
        assert local_events == remote_events == ["oc:filter-agent", "oc:focus-agent"]
        assert any(
            event["type"] == "oc:filter-agent" and event["agent"] == "Fixture"
            for event in local["events"]
        )
        assert any(
            event["type"] == "oc:focus-agent" and event["name"] == "Fixture"
            for event in local["events"]
        )
        assert any(
            event["type"] == "oc:filter-agent" and event["partyKey"] == "v1:inst-b:2"
            for event in remote["events"]
        )
        assert any(
            event["type"] == "oc:focus-agent" and event["name"] == "Fixture@node-b"
            for event in remote["events"]
        )

        tab = camera.js(
            """({
                tabs: [...document.querySelectorAll('.remote-session')].map(el => el.dataset.session),
                name: document.getElementById('scrName').textContent,
                machine: document.getElementById('scrMachine').textContent,
                machineHidden: document.getElementById('scrMachine').hidden,
            })"""
        )
        assert tab["tabs"] == ["Fixture@node-b"]
        assert tab["name"] == "Fixture"
        assert tab["machine"] == "node-b"
        assert tab["machineHidden"] is False

        camera.shot().save(tmp_path / "peer-parity.png")
        state["observed"] = {"selected": selected, "message": message, "exited": exited, "tab": tab}
        return state["observed"]
    finally:
        if page is not None:
            page.socket.close()
        if proc is not None and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5)


@pytest.mark.asyncio
@pytest.mark.skipif(not CHROMIUM, reason="set ORRERY_CHROME or install Chromium")
async def test_peer_agent_select_message_exit_and_mail_link(tmp_path, monkeypatch):
    root = os.environ.get("ORRERY_TELEMETRY_ROOT")
    if not root:
        pytest.skip("ORRERY_TELEMETRY_ROOT points at the Telemetry peer-relay checkout")
    for key in list(os.environ):
        if key.startswith(("AGENTSTACK_", "MCP_AGENT_")) or key in (
            "TMUX", "TMUX_PANE", "AGENT_NAME", "PARENT_AGENT",
        ):
            monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("AGENTSTACK_HOME", str(tmp_path))
    monkeypatch.setenv("ORRERY_HISTORY_DIR", str(tmp_path / "history"))
    monkeypatch.setattr(backend, "DASHBOARD_URL", "http://127.0.0.1:1")
    monkeypatch.setattr(backend, "CONFIG_PATH", tmp_path / "config.json")

    async def fixture_mail_recent(request):
        # Peer Mail comes from the snapshot below; this test never opens a Mail DB.
        return web.json_response({"ok": True, "now": 1765000000, "messages": []})

    monkeypatch.setattr(backend, "serve_mail_recent", fixture_mail_recent)
    prefs_path = tmp_path / "prefs.json"
    read_prefs, write_prefs, prefs_response = backend.read_prefs, backend.write_prefs, backend.prefs_response
    monkeypatch.setattr(backend, "read_prefs", lambda path=prefs_path: read_prefs(prefs_path))
    monkeypatch.setattr(backend, "write_prefs", lambda prefs: write_prefs(prefs, prefs_path))
    monkeypatch.setattr(backend, "prefs_response", lambda path=prefs_path: prefs_response(prefs_path))
    monkeypatch.syspath_prepend(root)
    fixture = telemetry_fixture(Path(root))
    from dashboard import mobile_relay
    from dashboard import server as dash_server
    import agentstack_mail.peer_mail as peer_mail

    # See the module docstring: the in-process fixture simulates the
    # Telemetry-side allowance that ships in the companion PR.
    monkeypatch.setattr(
        dash_server, "_PEER_RELAY_ALLOWED_POST_PATHS",
        dash_server._PEER_RELAY_ALLOWED_POST_PATHS | {"/view/terminal/session"},
    )
    monkeypatch.setattr(
        peer_mail, "RELAY_ALLOWED_POST_PATHS",
        peer_mail.RELAY_ALLOWED_POST_PATHS | {"/view/terminal/session"},
    )

    state = {"exited": False, "relay_posts": []}
    with remote_editor(tmp_path, False) as (boundary, call, entered):
        adapter = backend.create_app(boundary, mobile_input_enabled=True)
        adapter[mobile_access.INPUT_KEY].resolver = FixturePaneResolver(call)
        async with TestServer(adapter, host="127.0.0.1") as remote, ClientSession() as client:
            async with client.ws_connect(remote.make_url("/ws")) as ws:
                await ws.send_json({"type": "attach", "session": "Fixture"})
                await receive(ws, "reset")

                def start_relay(*, expected_host, expected_origin, expected_login):
                    config = mobile_relay.Config(
                        expected_login, expected_origin,
                        listen_port=_free_port(), upstream_port=_free_port(),
                        cockpit_port=remote.port, input_enabled=True, phone_policy_reviewed=True,
                    )
                    relay_server = mobile_relay.make_server(config, test_port=0)
                    threading.Thread(target=relay_server.serve_forever, daemon=True).start()
                    return relay_server, []

                monkeypatch.setattr(fixture, "_start_mock_mobile_relay", start_relay)
                stack = await asyncio.to_thread(fixture._make_bridge_stack, tmp_path, monkeypatch)
                try:
                    dashboard_port = stack["dash_httpd"].server_port
                    roster = {
                        "configured": True,
                        "machines": [
                            {"id": "inst-a", "slug": "node-a", "name": "node-a", "isLocal": True},
                            {"id": "inst-b", "slug": "node-b", "name": "node-b", "peer_label": "node-b",
                             "isLocal": False, "connection": {"state": "connected"}},
                        ],
                        "agents": [
                            {"mail_instance_id": "inst-b", "agent_id": "2", "name": "Fixture",
                             "isLocal": False, "shareable": True, "running": True, "act_state": "work",
                             "program": "claude-code"},
                        ],
                        "messages": [
                            {
                                "id": "parity-mail-1", "ts": 1765000000, "created_ts": 1765000000,
                                "shareable": True, "delivery_state": "delivered",
                                "subject": "Fixture parity message",
                                "body_md": "Fixture parity body.",
                                "sender_party": {
                                    "name": "Fixture", "isLocal": True,
                                    "party_key": "v1:inst-a:1",
                                    "mail_instance_id": "inst-a", "agent_id": "1",
                                    "machine_id": "inst-a", "machine_slug": "node-a",
                                    "machine_name": "node-a",
                                },
                                "recipients": [
                                    {
                                        "name": "Fixture", "isLocal": False,
                                        "party_key": "v1:inst-b:2",
                                        "mail_instance_id": "inst-b", "agent_id": "2",
                                        "machine_id": "inst-b", "machine_slug": "node-b",
                                        "machine_name": "node-b",
                                    },
                                ],
                            },
                        ],
                    }

                    async def forward(request):
                        if request.path == "/api/peer-snapshot":
                            return web.json_response(roster)
                        if request.path == "/api/exit":
                            state["exited"] = True
                            return web.json_response({"ok": True, "result": "exited", "stopped": True})
                        if request.path == "/api/agents":
                            if state["exited"]:
                                return web.json_response(
                                    {"agents": [], "messages": [], "nodes": [], "links": []}
                                )
                            local = {
                                "name": "Fixture", "program": "claude-code", "running": True,
                                "history_binding": "bound", "act_state": "work", "cwd": "/fixture/work",
                                "annot": {"role": "Local role"}, "category": "agent",
                                # The mobile session contract only offers Exit for a verified launch.
                                "session_action_revision": "a" * 64,
                            }
                            return web.json_response(
                                {"agents": [local], "messages": [], "nodes": [], "links": []}
                            )
                        if not request.path.startswith("/api/peer-relay/"):
                            return web.json_response(
                                {"agents": [], "messages": [], "nodes": [], "links": []}
                            )
                        body = await request.read()
                        if request.path.endswith("/view/terminal/session"):
                            state["relay_posts"].append(json.loads(body) if body else None)
                        headers = {"Content-Type": "application/json"} if body else {}
                        async with client.request(
                            request.method,
                            f"http://127.0.0.1:{dashboard_port}{request.rel_url}",
                            data=body or None,
                            headers=headers,
                        ) as response:
                            payload = await response.read()
                            return web.Response(
                                status=response.status, body=payload,
                                content_type=response.content_type,
                            )

                    dashboard = web.Application()
                    dashboard.router.add_route("*", "/{tail:.*}", forward)
                    async with TestServer(dashboard, host="127.0.0.1") as local:
                        monkeypatch.setattr(backend, "DASHBOARD_URL", str(local.make_url("/")).rstrip("/"))
                        desktop = backend.create_app(boundary)
                        async with TestServer(desktop, host="127.0.0.1") as cockpit:
                            observed = await asyncio.to_thread(
                                _exercise,
                                str(cockpit.make_url("/cockpit.html?peer_preview=1")),
                                tmp_path,
                                state,
                            )
                finally:
                    await asyncio.to_thread(fixture._teardown_bridge_stack, stack)

    assert state["exited"] is True
    assert [post.get("action") for post in state["relay_posts"]] == ["view", "exit"]
    assert state["relay_posts"][0]["name"] == "Fixture"
    assert isinstance(state["relay_posts"][1].get("ticket"), str) and state["relay_posts"][1]["ticket"]
    (tmp_path / "peer-parity.json").write_text(json.dumps(observed, indent=2), encoding="utf-8")
