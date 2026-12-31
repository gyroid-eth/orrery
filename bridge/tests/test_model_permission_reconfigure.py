"""One reviewed restart, over the desktop and Reader boundaries."""
import asyncio
import json
from pathlib import Path
import sys

from aiohttp import ClientSession, test_utils, web
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import session_actions as actions
from mobile_session import MobileSessions, valid
from test_conversation_submissions import cockpit, prepare  # noqa: F401


CHECK = dict(check_only=True, reconfigure=dict(access="full", model="next"))
NAME = "FixtureAgent"


class Dashboard:
    def __init__(self, running=True):
        self.row = dict(name=NAME, history_session_id="test-history", history_binding="bound",
                        session_action_revision="f"*64, parent_state="top", harness_kind="claude",
                        running=running, category="agent" if running else "gone", act_state="wait",
                        permission_resume_supported=True, reconfigure_v1=dict(enabled=True, controls={
                            "access": dict(value="normal", options=["normal", "full"], can_change=True)}))
        if not running:
            del self.row["session_action_revision"]
        self.version = dict(api=86, reconfigure_v1=True)
        self.calls = []
        self.proof = "p"*32
        self.service = actions.SessionActions(self)

    async def __call__(self, path, payload=None, **kw):
        if path.startswith("/api/agents"):
            return dict(agents=[self.row.copy()])
        if path == "/api/version":
            return self.version
        self.calls.append((path, payload))
        if path == "/api/exit":
            assert payload["operation"] == "o"*32 and not payload["interrupt"]
            return dict(ok=True, stop_proof=self.proof)
        assert path == "/api/jump"
        p = payload["permission"]
        assert payload["expected_start"] == (self.row["session_action_revision"] if self.row["running"] else "stopped")
        if payload["check_only"]:
            return dict(ok=True, review="r"*32, expires_in=90, expands=["access"],
                        before={"access":"normal"}, after={"access":"full"},
                        action="restart" if self.row["running"] else "resume")
        assert p["review"] == "r"*32
        if self.row["running"]:
            if "operation" not in p:
                return dict(ok=True, operation="o"*32)
            assert p["stop_proof"] == "p"*32
        return dict(ok=True, action="resumed")

    def run(self, value):
        return asyncio.run(self.service.run(NAME, "reconfigure", value, api=86, desktop_expected=self.row))


@pytest.mark.parametrize("running", [True, False])
def test_once(running):
    d = Dashboard(running)
    result = d.run(CHECK)
    assert result["ok"] and "r"*32 not in str(result)
    commit = dict(CHECK, check_only=False, review=result["review"])
    assert d.run(commit)["ok"]
    assert not d.run(commit)["ok"]
    assert [p for p, _ in d.calls] == (["/api/jump", "/api/jump", "/api/exit", "/api/jump"]
                                        if running else ["/api/jump"]*2)


@pytest.mark.parametrize("case", ["child", "old", "busy", "unrecorded", "expired", "different", "proof"])
def test_fail_closed(case):
    d = Dashboard()
    commit = dict(CHECK, check_only=False, review=d.run(CHECK)["review"])
    if case == "child":
        d.row["parent_state"] = "child"
    elif case == "old":
        d.version["api"] = 85
    elif case == "busy":
        d.row["act_state"] = "working"
    elif case == "unrecorded":
        del d.row["history_session_id"]
    elif case == "expired":
        d.service.reviews[NAME] = (0, *d.service.reviews[NAME][1:])
    elif case == "different":
        commit["reconfigure"] = {"access":"full"}
    else:
        d.proof = None
    assert not d.run(commit)["ok"]
    if case == "proof":
        assert not d.run(CHECK)["ok"] and d.calls[-1][0] == "/api/exit"
    else:
        assert len(d.calls) == 1


@pytest.mark.parametrize("auth", ["public", "login"])
def test_mobile_ego_without_profile_id(auth):
    d = Dashboard()
    d.row["reconfigure_v1"]["controls"]["browser_mode"] = dict(
        value="off", options=["off", "ego"], can_change=True)
    value = dict(check_only=True, reconfigure=dict(browser_mode="ego", browser_auth=auth))
    assert valid(dict(action="reconfigure", ticket="a"*32, value=value))
    assert not actions.valid_reconfigure(value)
    assert not actions.valid_reconfigure(dict(check_only=True, reconfigure={"browser_mode":"ego"}), mobile=True)

    async def resolve(path, payload=None, **options):
        response = await d(path, payload, **options)
        if path == "/api/jump":
            assert payload["permission"]["reconfigure"] == value["reconfigure"]
            response["after"] = dict(browser_mode="ego", browser_auth=auth, browser_profile="private-id")
        return response

    d.service.dashboard = resolve
    result = asyncio.run(d.service.run(NAME, "reconfigure", value, original=d.row,
                                       api=86, review_scope=("reader", "ticket")))
    assert result["ok"] and result["after"] == value["reconfigure"]


def test_mobile_reader():
    async def run():
        d = Dashboard()
        reader = MobileSessions(d.service, lambda: True, saved_generation=lambda owner: 1)
        async def call(payload):
            assert valid(payload)
            return await reader.request(payload, ("phone", "reader"), managed_send=True)
        view = await call(dict(action="view", name=NAME))
        assert view["reconfigure_v1"]["enabled"]
        request = dict(action="reconfigure", ticket=view["ticket"], value=CHECK)
        result = await call(request)
        request["value"] = dict(CHECK, check_only=False, review=result["review"])
        assert await call(request) == dict(ok=True, action="resumed")
        assert not (await call(request))["ok"]
    asyncio.run(run())


def test_desktop_origin_and_operator(tmp_path, monkeypatch):
    home = tmp_path.resolve()
    home.chmod(0o700)
    monkeypatch.setenv("AGENTSTACK_HOME", str(home))
    runtime = home / "runtime"
    runtime.mkdir(mode=0o700)
    file = runtime / "http-operator.json"
    async def run():
        d = Dashboard()
        app = web.Application()
        app[actions.ACTIONS_KEY] = d.service
        app.router.add_post("/session", actions.desktop_action)
        async with test_utils.TestClient(test_utils.TestServer(app)) as client:
            body = dict(action="reconfigure", session=NAME, api=86, value=CHECK,
                        expected={k:v for k,v in d.row.items() if k in actions.TARGET})
            headers = {"Origin":str(client.make_url("/")).rstrip("/"), "Sec-Fetch-Site":"same-origin"}
            assert (await client.post("/session", json=body)).status == 403
            assert (await client.post("/session", json=body, headers=headers)).status == 200
        seen = []
        async def jump(request):
            seen.append(request.headers.get("Authorization"))
            return web.json_response(dict(ok=True))
        server = web.Application()
        server.router.add_post("/api/jump", jump)
        async with test_utils.TestServer(server) as upstream, ClientSession() as session:
            origin = str(upstream.make_url("/")).rstrip("/")
            async def post(payload):
                await actions.dashboard_request(session, origin, None, "/api/jump", payload, timeout=2)
            payload = d.calls[0][1]
            with pytest.raises(actions.Refused):
                await post(payload)
            file.write_text(json.dumps(dict(kind="orrery-http-operator-v1", capability="x"*43)))
            file.chmod(0o644)
            with pytest.raises(actions.Refused):
                await post(payload)
            file.chmod(0o600)
            await post(payload)
            await post({"session":NAME})
            assert seen == ["Bearer "+"x"*43, None]
    asyncio.run(run())


def open_picker(cockpit):
    js, wait, client = prepare(cockpit, "claude")
    js("""{
    const models=['claude-opus-5-6','claude-fable-5-2','claude-sonnet-5-6','claude-haiku-5-5']
      .map((id,i)=>({id,display_name:id,default:!i,efforts:['low','high','max'],
        harnesses:[{id:'claude-code',available:true,default:true}]}));
    const reply=data=>new Response(JSON.stringify(data));
    window.requestsSeen=[];
    window.fetch=(real=>async(url,...args)=>{
      if(String(url)==='/api/version')return reply({api:86,runtime_mode:'legacy',reconfigure_v1:true});
      if(String(url)==='/telemetry/spawn-catalog')return reply({dirs:[],naming:{adjectives:[],scientists:[],taken:[]},
        providers:[{id:'claude',label:'Claude',models}]});
      if(String(url)!=='/telemetry/session-action')return real(url,...args);
      const request=JSON.parse(args[0].body);requestsSeen.push(request);
      return reply({ok:true,before:{access:'normal'},after:{access:'full'},expands:['access'],review:'fixture'});
    })(window.fetch);
    const control=(...options)=>({value:options[0],options,can_change:true});
    Object.assign(currentAgentNamed(activeSession()),{history_session_id:'fixture-history',running:true,act_state:'wait',
      provider:'anthropic',harness_kind:'claude',model_id:models[0].id,effort:'high',parent_state:'top',
      reconfigure_v1:{enabled:true,controls:{access:control('normal','full'),browser_mode:control('off','temporary','personal','ego'),
      computer_use:control('off','view','control')}}});
    window.hit=selector=>{document.querySelector(selector).click();return 0;};
    openModelSwitch(activeSession(),document.querySelector('.scr-head .pane-heading'));}0""")
    wait("spawnSwitch?.supported&&selModel&&!!swPanel.querySelector('.sw-fold')")
    return js, wait, client


def test_review_defaults_to_cancel(cockpit):
    js, wait, client = open_picker(cockpit)
    assert js("spawnSwitchUse.disabled")
    js("hit('.sw-fold');hit('[data-control=access]');hit('.sw-options button:last-child')")
    assert js("spawnSwitchUse.textContent") == "Review changes"
    js("hit('#spawnSwitchUse')")
    wait("!swReview.hidden")
    assert js("document.activeElement.textContent") == "Cancel"
    js("swReview.querySelector('button:last-child').focus()")
    client.call("Input.dispatchKeyEvent", type="keyDown", key="Enter", code="Enter", windowsVirtualKeyCode=13)
    assert js("requestsSeen.map(r=>r.value.check_only)") == [True]
    js("hit('#switchReview button')")
    assert js("swReview.hidden && spawnSwitch.changes.access==='full'")
    js("promptInput.value='unsent draft';backendGuardSupported=false;hit('#spawnSwitchUse')")
    wait("!swReview.hidden")
    js("hit('#switchReview button:last-child')")
    wait("requestsSeen.length===3")
    assert js("requestsSeen[2].value") == {"reconfigure":{"access":"full"}, "review":"fixture", "check_only":False}
    assert js("promptInput.value") == "unsent draft"


def test_relay_requires_managed_send_and_bearer(tmp_path, monkeypatch):
    import mobile_input
    home = tmp_path.resolve()
    home.chmod(0o700)
    monkeypatch.setenv("AGENTSTACK_HOME", str(home))
    runtime = home / "runtime"
    runtime.mkdir(mode=0o700)
    file = runtime / "http-operator.json"
    file.write_text(json.dumps(dict(kind="orrery-http-operator-v1", capability="x"*43)))
    file.chmod(0o600)

    class Coordinator:
        async def request(self, operation, payload, **options):
            assert operation == "session" and options["managed_send"]
            return {"ok":True}

    async def run():
        app = web.Application()
        mobile_input.install_routes(app, Coordinator())
        async with test_utils.TestClient(test_utils.TestServer(app)) as client:
            headers = {"Origin":str(client.make_url("/")).rstrip("/"),
                       "X-ORRERY-Mobile-Contract":mobile_input.CONTRACT,
                       "X-ORRERY-Mobile-Reconfigure":"1"}
            async def post():
                response = await client.post("/_mobile/terminal/session", headers=headers,
                                             json={"action":"reconfigure"})
                return response.status
            assert await post() == 403
            headers["X-ORRERY-Mobile-Managed-Send"] = "1"
            assert await post() == 403
            headers["Authorization"] = "Bearer "+"y"*43
            assert await post() == 403
            headers["Authorization"] = "Bearer "+"x"*43
            assert await post() == 200
    asyncio.run(run())


def test_downgrade_cannot_reuse_full_access_review():
    d = Dashboard()
    control = d.row["reconfigure_v1"]["controls"]["access"]
    control["value"] = "full"
    change = dict(check_only=True, reconfigure={"access":"normal"})
    checked = d.run(change)
    commit = dict(change, check_only=False, review=checked["review"])
    assert d.run(commit)["ok"]
    d.row["session_action_revision"] = "a"*64
    control["value"] = "normal"
    assert not d.run(commit)["ok"]
    assert len(d.calls) == 4


def test_lost_response_is_not_replayed():
    d = Dashboard()

    async def lost(path, payload=None, **options):
        response = await d(path, payload, **options)
        if response.get("action") == "resumed":
            raise TimeoutError
        return response

    d.service.dashboard = lost
    review = d.run(CHECK)["review"]
    assert d.run(dict(CHECK, check_only=False, review=review))["resume_confirmation_pending"]
    assert not d.run(CHECK)["ok"]
    assert len(d.calls) == 4


@pytest.mark.parametrize("phase", ["reserve", "exit", "resume"])
def test_unknown_blocks_other_actions_until_new_launch(phase):
    d = Dashboard()

    async def lost(path, payload=None, **kw):
        result = await d(path, payload, **kw)
        if {"reserve":"operation", "exit":"stop_proof", "resume":"action"}[phase] in result and (
                payload and not payload.get("check_only")):
            raise TimeoutError
        return result

    d.service.dashboard = lost
    review = d.run(CHECK)["review"]
    result = d.run(dict(CHECK, check_only=False, review=review))
    assert result["resume_confirmation_pending"] and not result["stopped"]
    count = len(d.calls)
    for action in ("switch", "resume"):
        if action == "resume":
            d.row.update(running=False, category="gone", resume_capability="ready")
            del d.row["session_action_revision"]
        refused = asyncio.run(d.service.run(NAME, action, {}))
        assert not refused["ok"] and refused["resume_confirmation_pending"]
    assert len(d.calls) == count
    d.row.update(running=True, category="agent", session_action_revision="b"*64)
    assert d.run(CHECK)["ok"]
    assert NAME not in d.service.unconfirmed
    assert len(d.calls) == count + 1 and d.calls[-1][1]["check_only"]


@pytest.mark.parametrize("running", [False, True])
def test_expiry_needs_confirmed_state(running):
    d = Dashboard()
    d.proof = None
    review = d.run(CHECK)["review"]
    assert d.run(dict(CHECK, check_only=False, review=review))["resume_confirmation_pending"]
    sid, revision, _ = d.service.unconfirmed[NAME]
    d.service.unconfirmed[NAME] = (sid, revision, 0)
    if running:
        d.row["act_state"] = "unknown"
    else:
        del d.row["session_action_revision"]
        d.row.update(running=False, category="gone", resume_capability="verification_required")
    assert d.run(CHECK)["resume_confirmation_pending"]
    d.row.update(act_state="wait", resume_capability="ready", resume_in_progress_at="pending")
    assert d.run(CHECK)["resume_confirmation_pending"]
    del d.row["resume_in_progress_at"]
    assert d.run(CHECK)["ok"]
    assert NAME not in d.service.unconfirmed
    assert len(d.calls) == 4 and d.calls[-1][1]["check_only"]


def test_mobile_pending_is_preserved():
    async def run():
        d = Dashboard(False)

        async def pending(path, payload=None, **kw):
            result = await d(path, payload, **kw)
            if result.get("action") == "resumed":
                return dict(ok=False, error="Confirm launch", resume_confirmation_pending=True)
            return result

        d.service.dashboard = pending
        reader = MobileSessions(d.service, lambda: True, saved_generation=lambda owner: 1)

        async def call(payload):
            return await reader.request(payload, ("phone", "reader"), managed_send=True)

        view = await call(dict(action="view", name=NAME))
        request = dict(action="reconfigure", ticket=view["ticket"], value=CHECK)
        checked = await call(request)
        request["value"] = dict(CHECK, check_only=False, review=checked["review"])
        result = await call(request)
        assert result == dict(ok=False, error="Confirm launch", stopped=False, resume_confirmation_pending=True)
        assert not (await call(request))["ok"] and len(d.calls) == 2
    asyncio.run(run())
