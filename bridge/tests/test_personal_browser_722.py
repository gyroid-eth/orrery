"""API 72 browser preference relay, cache invalidation, and Cockpit integration."""

import asyncio
import json
from types import SimpleNamespace

import pytest
from aiohttp import ClientSession, web
from aiohttp.test_utils import TestClient, TestServer

from test_cockpit_tour import tour_browser  # noqa: F401
from test_mobile_session import NAME, roster_row
from test_spawn_catalog_retry import ob
import session_actions


def test_preference_aliases_enforce_browser_origin_and_invalidate_only_on_save(monkeypatch):
    async def run():
        upstream = web.Application()
        calls = []

        async def prefs(request):
            body = await request.json() if request.method == "POST" else {}
            calls.append((request.method, request.headers.get("Origin"), body))
            return web.json_response({"ok": True, "personal_browser": body.get("personal_browser", "chrome")})

        upstream.router.add_get("/api/browser-prefs", prefs)
        upstream.router.add_post("/api/browser-prefs", prefs)
        async with TestServer(upstream) as target, ClientSession() as http:
            monkeypatch.setattr(ob, "DASHBOARD_URL", str(target.make_url("")).rstrip("/"))
            app = web.Application()
            app[ob.HTTP_SESSION_KEY] = http
            invalidations = []
            app[ob.SPAWN_CATALOG_KEY] = SimpleNamespace(invalidate=lambda: invalidations.append(True))
            app.router.add_route("*", "/telemetry/browser-prefs", ob.proxy_browser_prefs)
            app.router.add_route("*", "/api/{tail:.*}", ob.proxy_dashboard_passthrough)
            async with TestClient(TestServer(app)) as client:
                desktop = str(client.make_url("")).rstrip("/")
                for route in ("/telemetry/browser-prefs", "/api/browser-prefs"):
                    denied = await client.post(route, json={"personal_browser": "brave"},
                                               headers={"Origin": "http://external.test"})
                    assert denied.status == 403
                    denied = await client.post(route, data="personal_browser=brave",
                                               headers={"Origin": desktop, "Sec-Fetch-Site": "same-origin"})
                    assert denied.status == 415
                    response = await client.get(route)
                    assert (await response.json())["personal_browser"] == "chrome"
                saved = await client.post("/telemetry/browser-prefs", json={"personal_browser": "brave"},
                                          headers={"Origin": desktop, "Sec-Fetch-Site": "same-origin"})
                assert (await saved.json())["personal_browser"] == "brave"
                assert calls == [("GET", None, {}), ("GET", None, {}),
                                 ("POST", None, {"personal_browser": "brave"})]
                assert invalidations == [True]

    asyncio.run(run())


def test_browser_prefs_does_not_follow_upstream_redirects(monkeypatch):
    async def run():
        redirected = []
        destination = web.Application()

        async def unexpected(request):
            redirected.append(request.method)
            return web.json_response({"ok": True})

        destination.router.add_route("*", "/elsewhere", unexpected)
        async with TestServer(destination) as other, ClientSession() as http:
            upstream = web.Application()

            async def redirect(_):
                return web.Response(status=307, headers={"Location": str(other.make_url("/elsewhere"))})

            upstream.router.add_route("*", "/api/browser-prefs", redirect)
            async with TestServer(upstream) as target:
                monkeypatch.setattr(ob, "DASHBOARD_URL", str(target.make_url("")).rstrip("/"))
                app = web.Application()
                app[ob.HTTP_SESSION_KEY] = http
                invalidations = []
                app[ob.SPAWN_CATALOG_KEY] = SimpleNamespace(invalidate=lambda: invalidations.append(True))
                app.router.add_route("*", "/telemetry/browser-prefs", ob.proxy_browser_prefs)
                app.router.add_route("*", "/api/{tail:.*}", ob.proxy_dashboard_passthrough)
                async with TestClient(TestServer(app)) as client:
                    for route in ("/telemetry/browser-prefs", "/api/browser-prefs"):
                        read = await client.get(route)
                        write = await client.post(route, json={"personal_browser": "brave"})
                        assert (read.status, write.status) == (307, 307)
                        assert "Location" not in read.headers and "Location" not in write.headers
                assert redirected == invalidations == []

    asyncio.run(run())


def _catalog(browser, state):
    status = {"state": state, "reason": state if state != "ready" else "",
              "unavailable": state != "ready"}
    return {"providers": [], "browser": {"personal": {"id": browser,
            "status_by_harness": {"claude-code": status}}}}


def test_interop_reuses_only_the_same_browsers_verified_state():
    previous = _catalog("chrome", "ready")
    changed = _catalog("brave", "interop")
    assert ob._retain_catalog_probe_results(changed, previous) is True
    assert changed["browser"]["personal"]["status_by_harness"]["claude-code"]["state"] == "interop"
    same = _catalog("chrome", "interop")
    assert ob._retain_catalog_probe_results(same, previous) is True
    assert same["browser"]["personal"]["status_by_harness"]["claude-code"]["state"] == "ready"


def test_save_fences_an_inflight_catalog_request(monkeypatch):
    async def run():
        entered, finish = asyncio.Event(), asyncio.Event()
        calls = 0

        async def fetch(*_):
            nonlocal calls
            calls += 1
            browser = "chrome" if calls == 1 else "brave"
            if calls == 1:
                entered.set()
                await finish.wait()
            return json.dumps(_catalog(browser, "ready")).encode(), 200, "application/json"

        monkeypatch.setattr(ob, "fetch_proxied", fetch)
        cache = ob.SpawnCatalogCache(None, None)
        try:
            before = asyncio.create_task(cache.read())
            await entered.wait()
            cache.invalidate()
            finish.set()
            (raw, status, _), state = await before
            assert status == 200 and state is None and calls == 2
            assert json.loads(raw)["browser"]["personal"]["id"] == "brave"
        finally:
            await cache.close()

    asyncio.run(run())


def test_settings_can_refresh_readiness_before_catalog_ttl(monkeypatch):
    async def run():
        states = iter(("stopped", "ready"))

        async def fetch(*_):
            return json.dumps(_catalog("brave", next(states))).encode(), 200, "application/json"

        monkeypatch.setattr(ob, "fetch_proxied", fetch)
        cache = ob.SpawnCatalogCache(None, None, clock=lambda: 1.0)
        try:
            (old, _, _), _ = await cache.read()
            (cached, _, _), _ = await cache.read()
            (refreshed, _, _), _ = await cache.read(fresh=True)
            assert cached == old
            assert json.loads(refreshed)["browser"]["personal"]["status_by_harness"]["claude-code"]["state"] == "ready"
        finally:
            await cache.close()

    asyncio.run(run())


def test_permission_action_only_accepts_explicit_brand_on_api72():
    async def run():
        app = web.Application()
        calls = []

        async def record(*args, **options):
            calls.append((args, options))
            return {"ok": True}

        app[session_actions.ACTIONS_KEY] = SimpleNamespace(run=record)
        app.router.add_post("/telemetry/session-action", session_actions.desktop_action)
        old = {"session": "FixtureCurie", "action": "browser_mode", "value": "personal",
               "api": 71, "expected": {}}
        async with TestClient(TestServer(app)) as client:
            response = await client.post("/telemetry/session-action", json=old)
            assert response.status == 200
            for patch in ({"personal_browser": "brave"}, {"api": 72, "personal_browser": "browser/path"},
                          {"api": 72, "personal_browser": "chrome", "value": "temporary"}):
                response = await client.post("/telemetry/session-action", json={**old, **patch})
                assert response.status == 409
            response = await client.post("/telemetry/session-action",
                                         json={**old, "api": 72, "personal_browser": "brave"})
            assert response.status == 200
        assert "personal_browser" not in calls[0][1]
        assert calls[1][1]["personal_browser"] == "brave"
        assert len(calls) == 2

    asyncio.run(run())


@pytest.mark.parametrize("browser", ["brave", None], ids=["new-selection", "recorded-browser"])
def test_managed_browser_restart_keeps_the_same_id_before_and_after_exit(browser):
    async def run():
        active = roster_row(options=("off", "temporary"))
        stopped = roster_row(running=False, options=("off", "temporary"))
        if browser is None:
            for row in (active, stopped):
                row["browser_mode"] = "personal"
                row["permission_controls"]["browser_use"].update(value=True, mode="personal")
        calls = []
        exited = False

        async def dashboard(path, payload=None, *, timeout):
            nonlocal exited
            if path == f"/api/agents?name={NAME}":
                return {"agents": [stopped if exited else active]}
            if path == "/api/exit":
                exited = True
                return {"ok": True}
            assert path == "/api/jump"
            calls.append(payload)
            return ({"ok": True, "action": "validated"} if payload.get("check_only")
                    else {"ok": True, "action": "resumed", "tools_changed": True})

        service = session_actions.SessionActions(dashboard)
        result = await service.run(NAME, "browser_mode", "personal", api=72, personal_browser=browser)
        assert result["result"] == "restarted"
        assert calls[0]["check_only"] is True and "check_only" not in calls[1]
        expected = {"history_session_id": "fixture-history", "browser_mode": "personal"}
        if browser:
            expected["personal_browser"] = browser
        assert calls[0]["permission"] == calls[1]["permission"] == expected

    asyncio.run(run())


def test_cockpit_launch_uses_displayed_browser_and_settings_link(tour_browser):
    _, evaluate = tour_browser
    result = evaluate("""(async()=>{
      const status={state:'approval',reason:'Choose Allow in Brave Browser for /Users/mira/private and https://hidden.test.',unavailable:false};
      const catalog={runtime_mode:'legacy',providers:[{id:'claude',label:'Claude',models:[{
        id:'claude-sonnet-5',label:'Sonnet',harnesses:[{id:'claude-code',label:'Claude Code',available:true,default:true}]
      }]}],dirs:[{path:'/fixture',label:'Fixture'}],naming:{taken:[],scientists:[],adjectives:[]},
        browser_modes:{'claude-code':['off','temporary','personal']},
        browser:{personal:{id:'brave',choices:[{id:'chrome'},{id:'brave'},{id:'edge'}],
          status_by_harness:{'claude-code':status}}}};
      const oldFetch=window.fetch.bind(window);
      let savedId='brave';
      window.fetch=(url,options)=>{
        if(String(url).startsWith('/telemetry/spawn-catalog'))return Promise.resolve(new Response(JSON.stringify(catalog)));
        if(url==='/telemetry/browser-prefs'){
          if(options?.method==='POST'){
            const patch=JSON.parse(options.body);
            savedId=patch.personal_browser;catalog.browser.personal.id=savedId;
            catalog.browser.personal.status_by_harness['claude-code']={
              state:'stopped',reason:'Start Edge at /Users/mira/workspace/private.',unavailable:true
            };
          }
          return Promise.resolve(new Response(JSON.stringify({
            ok:true,personal_browser:savedId,public_profile:null,
            login_profiles:[{id:'fixture-login',name:'Private Fixture'}]
          })));
        }
        if(url==='/api/browser-profiles')return Promise.resolve(new Response(JSON.stringify({profiles:[
          {id:'fixture-login',name:'Private Fixture'},{id:'fixture-guest',name:'Guest'}
        ]})));
        return oldFetch(url,options);
      };
      const prevDemoOn=OrreryDemo.on,prevDemoMask=OrreryDemo.mask;
      OrreryDemo.on=true;
      OrreryDemo.mask=OrreryDemoMask.create({users:['mira'],hosts:[],hideLocations:false}).mask;
      try {
      openSpawnModal();
      await loadSpawnCatalog();
      selProvider='claude';selHarness='claude-code';selModel='claude-sonnet-5';
      spawnBrowserMode='personal';spawnBrowserChosen=true;
      renderSpawnTools();updateSpawnAvailability();
      const workspace='/Users/mira/workspace/FixtureTeam';
      spawnDirPath=workspace;renderSpawnDirPath();
      renderSpawnDirCrumbs(workspace);
      renderSpawnDirResults([{path:workspace,label:'FixtureTeam'}]);
      const first={payload:spawnToolOptions().tools,notice:spawnStatus.textContent,
        title:spawnBrowserUse.title,link:!spawnBrowserSettings.hidden,
        folder:[spawnDirSelected.textContent,spawnDirButton.title,spawnDirButton.getAttribute('aria-label')],
        folderPicker:dirCrumbs.outerHTML+spawnDirResults.outerHTML,
        storedPath:spawnDirPath,strictLocations:OrreryDemo.storedLocations()};
      const ready=document.getElementById('browserSettingsReadiness');
      const feedback=document.getElementById('browserSettingsStatus');
      const popover=document.getElementById('settingsPopover');
      async function waitFor(check){
        for(let i=0;i<40&&!check();i++)await new Promise(resolve=>setTimeout(resolve,50));
      }
      spawnBrowserSettings.click();
      await waitFor(()=>ready.dataset.approval==='true');
      const rail=document.querySelector('[data-settings-block="browser"]');
      const second={active:rail.dataset.active,selected:document.getElementById('personalBrowserSelect').value,
        profile:document.querySelector('#browserLoginProfiles li span')?.textContent,
        modalClosed:!spawnOverlay.classList.contains('on'),readiness:ready.textContent};
      const select=document.getElementById('personalBrowserSelect');
      select.value='edge';select.dispatchEvent(new Event('change',{bubbles:true}));
      await waitFor(()=>feedback.textContent==='Saved.'&&ready.textContent.includes('Open the selected browser'));
      const afterSave={feedback:feedback.textContent,readiness:ready.textContent};
      popover.hidePopover();
      catalog.browser.personal.status_by_harness['claude-code']={state:'ready',reason:'',unavailable:false};
      popover.showPopover();
      await waitFor(()=>ready.textContent.includes('Ready for remote debugging'));
      const afterReopen={readiness:ready.textContent,selected:select.value};
      popover.hidePopover();
      openSpawnModal();
      await loadSpawnCatalog();
      renderSpawnTools();
      const refreshed=spawnManagedBrowser()?.id;
      delete catalog.browser.personal;
      spawnCatalog=catalog;spawnBrowserMode='personal';spawnBrowserChosen=true;
      renderSpawnTools();updateSpawnAvailability();
      const legacy={payload:spawnToolOptions().tools,link:!spawnBrowserSettings.hidden};
      return {first,second,afterSave,afterReopen,refreshed,legacy};
      } finally {
        OrreryDemo.on=prevDemoOn;
        OrreryDemo.mask=prevDemoMask;
      }
    })()""")
    assert result["first"]["payload"] == {
        "browser_mode": "personal", "personal_browser": "brave", "mcp": ["cua-driver"],
    }
    assert result["first"]["link"] and "Choose Allow" in result["first"]["notice"]
    assert "Brave Browser" in result["first"]["title"]
    assert "/Users/mira" not in result["first"]["notice"] and "hidden.test" not in result["first"]["title"]
    assert result["first"]["strictLocations"] is False
    assert result["first"]["folder"] == ["Workspace"] * 3
    assert "FixtureTeam" in result["first"]["folderPicker"] and "/Users/mira" not in result["first"]["folderPicker"]
    assert result["first"]["storedPath"] == "/Users/mira/workspace/FixtureTeam"
    assert result["second"] == {"active": "true", "selected": "brave", "profile": "[profile 1]",
                                "modalClosed": True, "readiness": "Choose Allow when the browser asks to debug."}
    assert result["afterSave"] == {"feedback": "Saved.", "readiness": "Open the selected browser."}
    assert result["afterReopen"] == {"readiness": "Ready for remote debugging.", "selected": "edge"}
    assert result["refreshed"] == "edge"
    assert "personal_browser" not in result["legacy"]["payload"] and not result["legacy"]["link"]


def test_browser_settings_link_needs_the_browser_button_or_a_chosen_mode(tour_browser):
    _, evaluate = tour_browser
    result = evaluate("""(async()=>{
      const catalog={runtime_mode:'legacy',providers:[{id:'claude',label:'Claude',models:[{
        id:'claude-sonnet-5',label:'Sonnet',harnesses:[{id:'claude-code',label:'Claude Code',available:true,default:true}]
      }]}],dirs:[{path:'/fixture',label:'Fixture'}],naming:{taken:[],scientists:[],adjectives:[]},
        browser_modes:{'claude-code':['off','temporary','personal']},
        browser:{personal:{id:'brave',choices:[{id:'chrome'},{id:'brave'}],
          status_by_harness:{'claude-code':{state:'ready',reason:'',unavailable:false}}}}};
      const oldFetch=window.fetch.bind(window);
      window.fetch=url=>String(url).startsWith('/telemetry/spawn-catalog')
        ?Promise.resolve(new Response(JSON.stringify(catalog))):oldFetch(url);
      const shown=()=>!spawnBrowserSettings.hidden;
      const wait=ms=>new Promise(resolve=>setTimeout(resolve,ms));
      openSpawnModal();
      await loadSpawnCatalog();
      selProvider='claude';selHarness='claude-code';selModel='claude-sonnet-5';
      renderSpawnTools();updateSpawnAvailability();
      const initial=shown();
      spawnBrowserUse.dispatchEvent(new PointerEvent('pointerenter'));
      const hovered=shown();
      spawnBrowserUse.dispatchEvent(new PointerEvent('pointerleave'));
      spawnBrowserSettings.dispatchEvent(new PointerEvent('pointerenter'));
      await wait(450);
      const travelled=shown();
      spawnBrowserSettings.dispatchEvent(new PointerEvent('pointerleave'));
      await wait(450);
      const left=shown();
      spawnBrowserSettings.dispatchEvent(new PointerEvent('pointerenter'));
      spawnBrowserSettings.focus({preventScroll:true});
      spawnBrowserSettings.blur();
      spawnBrowserSettings.dispatchEvent(new PointerEvent('pointerleave'));
      await wait(450);
      spawnBrowserMode='temporary';spawnBrowserChosen=true;updateSpawnAvailability();
      const temporary=shown();
      spawnBrowserMenu.showPopover();updateSpawnAvailability();
      const expanded=shown();
      spawnBrowserMenu.hidePopover();
      spawnBrowserMode='personal';updateSpawnAvailability();
      const personal=shown();
      spawnBrowserMode='ego';updateSpawnAvailability();
      const ego=shown();
      spawnBrowserMode='off';updateSpawnAvailability();
      const chosenOff=shown();
      return {initial,hovered,travelled,left,temporary,expanded,personal,ego,chosenOff};
    })()""")
    assert result == {"initial": False, "hovered": True, "travelled": True,
                      "left": False, "temporary": False, "expanded": True,
                      "personal": True, "ego": True, "chosenOff": False}


def test_api71_ego_login_profiles_remain_visible_and_can_be_edited_individually(tour_browser):
    _, evaluate = tour_browser
    result = evaluate("""(async()=>{
      const profiles=[{id:'fixture-a',name:'First'},{id:'fixture-b',name:'Second'},
        {id:'fixture-c',name:'Third'},{id:'fixture-public',name:'Public'}];
      let prefs={version:2,public_profile:profiles[3],login_profiles:profiles.slice(0,2)};
      const writes=[];
      let allowSave=true;
      const oldFetch=window.fetch.bind(window);
      window.fetch=(url,options)=>{
        const response=data=>Promise.resolve(new Response(JSON.stringify(data)));
        if(url==='/api/version')return response({api:71,runtime_mode:'legacy'});
        if(String(url).startsWith('/telemetry/spawn-catalog'))return response({providers:[],browser:{ego:{}}});
        if(url==='/api/browser-profiles')return response({profiles});
        if(url==='/telemetry/browser-prefs'){
          if(options?.method==='POST'){
            if(!allowSave)return Promise.resolve(new Response('not found',{status:404}));
            const patch=JSON.parse(options.body);writes.push(patch);prefs={...prefs,...patch};
          }
          return response({ok:true,...prefs});
        }
        return oldFetch(url,options);
      };
      const api=await loadPermissionApi(true);
      const popover=document.getElementById('settingsPopover');
      const visibleNames=()=>[...document.querySelectorAll('#browserLoginProfiles li span')].map(el=>el.textContent);
      const choose=document.getElementById('browserLoginProfile');
      const add=document.getElementById('browserLoginAdd');
      popover.showPopover();
      popover.dispatchEvent(new CustomEvent('oc:settings-select',{detail:'browser'}));
      for(let i=0;i<40&&visibleNames().length!==2;i++)await new Promise(resolve=>setTimeout(resolve,50));
      const initial={ego:!document.getElementById('browserEgoSettings').hidden,
        managed:!document.getElementById('personalBrowserSetting').hidden,names:visibleNames()};
      choose.value='fixture-c';choose.dispatchEvent(new Event('change'));
      add.click();
      document.querySelector('#browserLoginProfiles li button').click();
      choose.value='';choose.dispatchEvent(new Event('change'));
      const beforeSave={writes:writes.length,names:visibleNames(),noCandidate:add.disabled};
      document.getElementById('browserEgoSave').click();
      const feedback=document.getElementById('browserEgoStatus');
      for(let i=0;i<40&&feedback.textContent!=='Saved.';i++)
        await new Promise(resolve=>setTimeout(resolve,50));
      const names=visibleNames();
      allowSave=false;
      document.querySelector('#browserLoginProfiles li button').click();
      document.getElementById('browserEgoSave').click();
      for(let i=0;i<40&&feedback.textContent==='Saving…';i++)
        await new Promise(resolve=>setTimeout(resolve,50));
      return {api,initial,beforeSave,writes,names,unavailable:feedback.textContent,
        stored:prefs.login_profiles.map(profile=>profile.name)};
    })()""")
    assert result["api"] == 71
    assert result["initial"] == {"ego": True, "managed": False, "names": ["First", "Second"]}
    assert result["beforeSave"] == {"writes": 0, "names": ["Second", "Third"], "noCandidate": True}
    assert result["writes"] == [{
        "public_profile": {"id": "fixture-public", "name": "Public"},
        "login_profiles": [{"id": "fixture-b", "name": "Second"}, {"id": "fixture-c", "name": "Third"}],
    }]
    assert result["names"] == ["Second", "Third"]
    assert result["unavailable"] == "This Telemetry build cannot save Browser settings."
    assert result["stored"] == ["Second", "Third"]


def test_api72_permission_does_not_depend_on_the_spawn_catalog(tour_browser):
    _, evaluate = tour_browser
    agent = roster_row(running=False)
    result = evaluate("""(async()=>{
      const agent=AGENT;
      currentAgents=[agent];
      backendGuardSupported=false;
      const prefs={managed_personal_browser:false,personal_browser:'edge'};
      let catalogReads=0,prefsReads=0;
      const writes=[];
      const oldFetch=window.fetch.bind(window);
      window.fetch=(url,options)=>{
        const response=data=>Promise.resolve(new Response(JSON.stringify(data)));
        if(url==='/api/version')return response({api:72,runtime_mode:'legacy'});
        if(String(url).startsWith('/telemetry/spawn-catalog')){
          catalogReads++;
          return Promise.resolve(new Response('Catalog unavailable',{status:503}));
        }
        if(url==='/telemetry/browser-prefs'){
          prefsReads++;
          return response(prefs);
        }
        if(url==='/telemetry/session-action'){
          writes.push(JSON.parse(options.body));
          return response({ok:true});
        }
        return oldFetch(url,options);
      };
      await changeAgentPermission(agent,'browser_use','personal');
      prefs.managed_personal_browser=true;
      await changeAgentPermission(agent,'browser_use','personal');
      const invalidSelections=[];
      for(const id of ['invalid-browser',['edge']]){
        prefs.personal_browser=id;
        const before=writes.length;
        await changeAgentPermission(agent,'browser_use','personal');
        invalidSelections.push({attempted:writes.length!==before,notice:toastEl.textContent});
      }
      const malformedCatalog={browser:{personal:{id:['edge'],choices:[{id:['edge']},{id:'chrome'}]}}};
      return {writes,catalogReads,prefsReads,invalidSelections,
        malformedChoices:managedPersonalChoices(malformedCatalog).map(choice=>choice.id),
        malformedSelection:advertisedPersonalBrowser(malformedCatalog)};
    })()""".replace("AGENT", json.dumps(agent, ensure_ascii=True)))
    writes = result["writes"]
    assert result["catalogReads"] == 0 and result["prefsReads"] == 4
    assert len(writes) == 2
    assert writes[0]["api"] == writes[1]["api"] == 72
    assert writes[0]["action"] == writes[1]["action"] == "browser_mode"
    assert writes[0]["value"] == writes[1]["value"] == "personal"
    assert "personal_browser" not in writes[0]
    assert writes[1]["personal_browser"] == "edge"
    for rejected in result["invalidSelections"]:
        assert rejected["attempted"] is False
        assert "Choose My Browser in Settings first" in rejected["notice"]
    assert result["malformedChoices"] == ["chrome"]
    assert result["malformedSelection"] is None
