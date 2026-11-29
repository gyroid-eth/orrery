import json
import time

import pytest

from test_cockpit_tour import tour_browser


CATALOG = {
    "providers": [
        {"id": "claude", "program": "claude-code", "models": [{"id": "claude-fixture"}]},
        {"id": "codex", "program": "codex", "models": [{"id": "gpt-default"}, {"id": "gpt-review"}],
         "efforts": ["low", "high"], "effort_default": "low"},
    ],
    "dirs": [{"path": "/workspace"}],
    "naming": {"scientists": ["Curie"], "adjectives": ["Quiet"], "taken": []},
}

BOOTSTRAP = """
window.fixtureLaunchState='failed';
const fetchOriginal=window.fetch.bind(window);
window.fetch=(input,options)=>{
  const url=new URL(typeof input==='string'?input:input.url,location.href);
  let data;
  switch(url.pathname){
    case '/telemetry/spawn-catalog': data=CATALOG;break;
    case '/telemetry/suggest-name': data={adjectives:window.fixtureAdjectives??['Quiet']};break;
    case '/telemetry/fs/dirs': data={path:'/workspace',home:'/workspace',dirs:[]};break;
    case '/telemetry/spawn': data={ok:true,pending:true,child_name:'QuietCurie',
      worktree_notice:window.fixtureWorktreeNotice};break;
    case '/telemetry/spawn-status': data={ok:true,state:window.fixtureLaunchState,error:'Fixture failure'};break;
    default:return fetchOriginal(input,options);
  }
  return Promise.resolve(Response.json(data));
};
""".replace("CATALOG", json.dumps(CATALOG))

FILL = """(async()=>{
  const enter=(control,value)=>{
    control.value=value;
    control.dispatchEvent(new Event('input',{bubbles:true}));
  };
  openSpawnModal();
  await loadSpawnCatalog();
  enter(spawnTask,'Review the plan');
  spawnNameButton.click();
  agentStrip.querySelector('[data-scientist=Curie]').click();
  enter(spawnAdjective,'Quiet');
  enter(spawnRole,'Reviewer');
  spawnModelButton.click();
  providerTabs.querySelector('[data-family=codex]').click();
  modelChoices.querySelector('[value=gpt-review]').click();
  const effort=effortChoices.querySelector('input[type=range]');
  enter(effort,effort.max);
  chooseSpawnDir('/workspace/review');
  spawnComputerUse.click();
  return spawnPayloadFromForm();
})()"""

REOPEN = """(async()=>{openSpawnModal();await loadSpawnCatalog();return spawnPayloadFromForm();})()"""


def reload_with_fixture(client, evaluate, source=BOOTSTRAP):
    client.call("Page.addScriptToEvaluateOnNewDocument", source=source)
    client.call("Page.reload")
    for _ in range(100):
        if evaluate("typeof openSpawnModal==='function'&&document.readyState==='complete'"):
            return
        time.sleep(.05)
    raise AssertionError("Cockpit did not reload")


def test_adjectives_come_from_the_launch_name_check_instead_of_the_cached_catalog(tour_browser):
    _, evaluate = tour_browser
    evaluate(BOOTSTRAP)
    result = evaluate("""(async()=>{
      window.fixtureAdjectives=['Ready'];
      openSpawnModal();await loadSpawnCatalog();
      spawnNameButton.click();agentStrip.querySelector('[data-scientist=Curie]').click();
      await refreshSpawnAdjectives(true);
      return {name:composedName(),suggestions:[...adjOptions.options].map(option=>option.value)};
    })()""")
    assert result == {"name": "ReadyCurie", "suggestions": ["Ready"]}
    result = evaluate("""(async()=>{
      window.fixtureAdjectives=['Calm'];
      await refreshSpawnAdjectives(true);
      return {name:composedName(),suggestions:[...adjOptions.options].map(option=>option.value)};
    })()""")
    assert result == {"name": "CalmCurie", "suggestions": ["Calm"]}


def test_new_agent_draft_survives_dismissal_and_reload(tour_browser):
    client, evaluate = tour_browser
    evaluate(BOOTSTRAP)
    draft = evaluate(FILL)
    assert (draft["name"], draft["role"], draft["model"], draft["effort"], draft["dir"]) == (
        "QuietCurie", "Reviewer", "gpt-review", "high", "/workspace/review"
    )
    for action in (
        "spawnOverlay.dispatchEvent(new MouseEvent('mousedown',{bubbles:true}))",
        "dispatchEvent(new KeyboardEvent('keydown',{key:'Escape'}))",
    ):
        evaluate(action)
        assert not evaluate("spawnOverlay.classList.contains('on')")
        assert evaluate(REOPEN) == draft

    reload_with_fixture(client, evaluate)
    assert evaluate(REOPEN) == draft
    assert evaluate("!OrreryPrefs.synced(SPAWN_DRAFT_KEY)")


def test_launch_shows_the_worktree_reason_from_the_server(tour_browser):
    _, evaluate = tour_browser
    evaluate(BOOTSTRAP)
    evaluate(FILL)
    assert evaluate("""(async()=>{
      window.fixtureLaunchState='ready';
      window.fixtureWorktreeNotice='Delegated Antigravity agents use a worktree to store their managed .agents settings.';
      await submitSpawn({preventDefault(){}});
      return toastEl.textContent;
    })()""") == "QuietCurie is ready · Delegated Antigravity agents use a worktree to store their managed .agents settings."


def test_discard_button_clears_saved_draft_and_resets_form(tour_browser):
    _, evaluate = tour_browser
    evaluate(BOOTSTRAP)
    evaluate(FILL)
    result = evaluate("""(async()=>{
      spawnDiscardDraft.click();
      await new Promise(resolve=>setTimeout(resolve,20));
      return {stored:localStorage.getItem(SPAWN_DRAFT_KEY),open:spawnOverlay.classList.contains('on'),
        hidden:spawnDiscardDraft.hidden,payload:spawnPayloadFromForm()};
    })()""")
    assert result["stored"] is None and result["open"] and result["hidden"]
    assert result["payload"]["task"] == "" and result["payload"]["name"] is None
    assert result["payload"]["model"] == "claude-fixture"


@pytest.mark.parametrize(("state", "legacy", "expected"), [
    ("off", False, "off"), ("view", False, "view"),
    (False, True, "off"), (True, True, "control"),
])
def test_catalog_refresh_preserves_screen_choice_independently_of_browser(tour_browser, state, legacy, expected):
    _, evaluate = tour_browser
    evaluate(BOOTSTRAP)
    result = evaluate("""(async()=>{
      const state=STATE,legacy=LEGACY,fetchFixture=window.fetch;
      const catalog={...CATALOG,computer_modes:['off','view','control'],
        browser_modes:{'claude-code':['off','temporary','personal']}};
      window.fetch=(input,options)=>new URL(input,location.href).pathname==='/telemetry/spawn-catalog'
        ?Promise.resolve(Response.json(catalog)):fetchFixture(input,options);
      writeSpawnDraft(JSON.stringify({task:'Fixture task',selection:{
        family:'claude',provider:'claude',model:'claude-fixture',harness:'claude-code',
        tools:[legacy?state:false,false],computerMode:legacy?null:state,browserMode:'temporary',
      }}));
      openSpawnModal();
      await loadSpawnCatalog();
      const before=spawnPayloadFromForm().tools;
      catalog.browser_modes={'claude-code':['off','personal']};
      await loadSpawnCatalog();
      const after=spawnPayloadFromForm().tools;
      catalog.computer_modes=['off','control'];
      await loadSpawnCatalog();
      return {before,after,narrowed:spawnPayloadFromForm().tools};
    })()""".replace("CATALOG", json.dumps(CATALOG)).replace("STATE", json.dumps(state))
                      .replace("LEGACY", json.dumps(legacy)))
    choice = {"off": None, "view": {"access": "read"}, "control": {"access": "operate"}}[expected]
    assert result["before"].get("screen") == result["after"].get("screen") == choice
    assert result["before"]["browser_mode"] == "temporary" and result["after"]["browser_mode"] == "off"
    assert result["narrowed"].get("screen") == (choice if expected == "control" else None)


def test_wsl_draft_requires_a_saved_managed_screen_choice(tour_browser):
    _, evaluate = tour_browser
    evaluate(BOOTSTRAP)
    result = evaluate("""(async()=>{
      const fetchFixture=window.fetch;
      const catalog={...CATALOG,computer_use:true,computer_use_transport:'orrery-screen'};
      window.fetch=(input,options)=>new URL(input,location.href).pathname==='/telemetry/spawn-catalog'
        ?Promise.resolve(Response.json(catalog)):fetchFixture(input,options);
      writeSpawnDraft(JSON.stringify({task:'Fixture task',selection:{
        family:'claude',provider:'claude',model:'claude-fixture',harness:'claude-code',
        tools:[true,true],computerMode:'control',browserMode:'personal',
      }}));
      openSpawnModal();
      await loadSpawnCatalog();
      const oldDraft=spawnPayloadFromForm().tools;
      spawnComputerUse.click();
      const chosen=spawnPayloadFromForm().tools;
      closeSpawnModal();openSpawnModal();
      await loadSpawnCatalog();
      return {oldDraft,chosen,reopened:spawnPayloadFromForm().tools};
    })()""".replace("CATALOG", json.dumps(CATALOG)))
    assert result["oldDraft"] == {"browser": {}}
    assert result["chosen"] == result["reopened"] == {
        "browser": {}, "screen": {"server": "orrery-screen", "access": "operate"},
    }


@pytest.mark.parametrize("manual", [False, True])
def test_reopened_draft_rechecks_automatic_browser_mode_but_keeps_an_explicit_choice(tour_browser, manual):
    _, evaluate = tour_browser
    evaluate(BOOTSTRAP)
    result = evaluate("""(async()=>{
      const fetchFixture=window.fetch, manual=MANUAL, key='claude-code';
      const catalog={...CATALOG,browser_modes:{[key]:['off','temporary','personal']},
        personal_browser_status:{[key]:{reason:'Cannot check Chrome.',unavailable:false}}};
      window.fetch=(input,options)=>new URL(input,location.href).pathname==='/telemetry/spawn-catalog'
        ?Promise.resolve(Response.json(catalog)):fetchFixture(input,options);
      openSpawnModal();
      await loadSpawnCatalog();
      spawnTask.value='Fixture task';
      spawnTask.dispatchEvent(new Event('input'));
      if(manual)spawnBrowserChoices.find(([mode])=>mode==='off')[1].click();
      const saved=JSON.parse(readSpawnDraft()).selection;
      closeSpawnModal();
      delete catalog.personal_browser_status;
      openSpawnModal();
      await loadSpawnCatalog();
      return {saved:saved.browserMode,choice:saved.browserChosen,restored:spawnPayloadFromForm().tools.browser_mode};
    })()""".replace("CATALOG", json.dumps(CATALOG)).replace("MANUAL", json.dumps(manual)))
    assert result == {'saved': 'off' if manual else 'temporary', 'choice': manual,
                      'restored': 'off' if manual else 'personal'}


def test_restored_task_stays_masked_in_demo_mode(tour_browser):
    client, evaluate = tour_browser
    evaluate(BOOTSTRAP)
    evaluate(FILL)
    evaluate("""spawnTask.value='Review on FixtureHost';
      spawnTask.dispatchEvent(new Event('input',{bubbles:true}));""")
    reload_with_fixture(client, evaluate, BOOTSTRAP + """
      window.OrreryDemoBootstrap={on:true,words:[],identity:{users:[],hosts:['FixtureHost']}};
    """)
    evaluate("OrreryDemo.ready.then(()=>true)")
    assert evaluate(REOPEN)["task"] == "Review on FixtureHost"
    result = evaluate("""({mode:document.documentElement.dataset.demo,
      visible:spawnTask.__demoOverlay?.textContent})""")
    assert result["mode"] == "on"
    assert "Review on" in result["visible"] and "FixtureHost" not in result["visible"]


def test_failed_background_launch_restores_draft_after_reload(tour_browser):
    client, evaluate = tour_browser
    evaluate(BOOTSTRAP)
    original = evaluate(FILL)
    failure = evaluate("""(async()=>{
      await submitSpawn(new Event('submit'));
      return {toast:toastEl.textContent,open:spawnOverlay.classList.contains('on')};
    })()""")
    assert "Fixture failure" in failure["toast"] and not failure["open"]
    reload_with_fixture(client, evaluate)
    assert evaluate(REOPEN) == original
    evaluate("""(async()=>{
      fixtureLaunchState='ready';
      await submitSpawn(new Event('submit'));
    })()""")
    assert evaluate("localStorage.getItem(SPAWN_DRAFT_KEY)") is None
    assert not evaluate("spawnOverlay.classList.contains('on')")
    assert evaluate("(openSpawnModal(),spawnTask.value)") == ""


def test_codex_browser_preflight_reason_is_visible_from_the_first_spawn_status(tour_browser):
    _, evaluate = tour_browser
    evaluate(BOOTSTRAP)
    evaluate(FILL)
    result = evaluate("""(async()=>{
      const route=window.fetch,queries=[];
      window.fetch=(input,options)=>{
        if(!input.startsWith('/telemetry/spawn-status?'))return route(input,options);
        queries.push(input);
        return Promise.resolve(Response.json({ok:true,state:'failed',error:'The selected tools could not be applied.',
          detail:"child_resume: tools.browser for a Codex child needs the user's chrome-devtools MCP server in config.toml\\n"
            +"unrelated diagnostic must stay out of the toast"}));
      };
      spawnBrowserUse.click();
      const notice=spawnStatus.textContent;
      await submitSpawn(new Event('submit'));
      return {queries,notice,toast:toastEl.textContent,open:spawnOverlay.classList.contains('on')};
    })()""")
    assert result["queries"] == ["/telemetry/spawn-status?name=QuietCurie"]
    assert result["toast"] == f'Launch failed (QuietCurie) · {result["notice"]}'
    assert "chrome-devtools" in result["toast"] and "config.toml" in result["toast"]
    assert not result["open"] and evaluate(REOPEN)["task"] == "Review the plan"


GIT_TEXT = "Git could not read the working folder's repository. Check the Git installation on the computer."


@pytest.mark.parametrize("failure, shown", [
    ({"stage": "workspace", "code": "git_metadata", "text": GIT_TEXT, "registration_retained": False},
     f"Working folder: {GIT_TEXT}"),
    ({"stage": "workspace", "code": "git_metadata", "text": GIT_TEXT, "registration_retained": True},
     f"Working folder: {GIT_TEXT} Its registration remains; check the agent list before retrying."),
    ({"stage": "launcher", "code": "launcher_exit", "registration_retained": True, "cleanup_incomplete": True,
      "text": "The launcher stopped (exit status 1). Details are in dashboard/logs/spawn.log on the computer."},
     "Launcher: The launcher stopped (exit status 1). Details are in dashboard/logs/spawn.log on the computer. "
     "Cleanup did not finish; check the agent list before retrying."),
    ({"stage": "workspace", "reason": "private launcher output", "log": "/fixture/private/workspace.log"},
     "Working folder: No cause was recorded. See dashboard/logs/spawn.log on the computer."),
])
def test_telemetry_failure_stage_and_cause_replace_the_exit_status(tour_browser, failure, shown):
    _, evaluate = tour_browser
    evaluate(BOOTSTRAP)
    evaluate(FILL)
    result = evaluate("""(async failure=>{
      const route=window.fetch;
      window.fetch=(input,options)=>{
        if(!input.startsWith('/telemetry/spawn-status?'))return route(input,options);
        return Promise.resolve(Response.json({ok:true,state:'failed',failure,
          error:"spawn launcher exited with status 1; child registration 'QuietCurie' remains",
          detail:'private launcher output must stay out of the toast'}));
      };
      await submitSpawn(new Event('submit'));
      return toastEl.textContent;
    })(""" + json.dumps(failure) + ")")
    assert result == f"Launch failed (QuietCurie) · {shown}"


def test_immediate_refusal_shows_the_public_reason_not_the_launcher_error(tour_browser):
    _, evaluate = tour_browser
    evaluate(BOOTSTRAP)
    evaluate(FILL)
    toast = evaluate("""(async()=>{
      const route=window.fetch;
      window.fetch=(input,options)=>input==='/telemetry/spawn'
        ?Promise.resolve(Response.json({ok:false,error:'dir does not exist: /fixture/home/private-folder',
            failure:{stage:'settings',code:'launch_folder',registration_retained:false,
                     text:'The launch folder cannot be used. Choose another folder.'}},{status:400}))
        :route(input,options);
      await submitSpawn(new Event('submit'));
      return spawnProblem;
    })()""")
    # An immediate refusal is shown on the form, not as a toast.
    assert toast == "Launch settings: The launch folder cannot be used. Choose another folder."


@pytest.mark.parametrize("verdict", ["timeout", "ready"])
def test_previous_launch_does_not_interrupt_the_next_draft(tour_browser, verdict):
    client, evaluate = tour_browser
    client.call("Emulation.setEmulatedMedia", features=[dict(name="prefers-reduced-motion", value="reduce")])
    evaluate(BOOTSTRAP)
    evaluate(FILL)
    result = evaluate("""(async()=>{
      const originalFetch=window.fetch,originalNow=Date.now;
      let replyStatus,offset=0;
      const requestStarted=new Promise(resolve=>{
        window.fetch=(input,options)=>{
          if(input==='/telemetry/spawn')return Promise.resolve(Response.json({
            ok:true,pending:true,child_name:'QuietCurie',verdict_deadline_seconds:170}));
          if(input.startsWith('/telemetry/spawn-status?')){
            return new Promise(reply=>{replyStatus=reply;resolve();});
          }
          return originalFetch(input,options);
        };
      });
      Date.now=()=>originalNow()+offset;
      const box=()=>{const {x,y}=spawnSubmit.getBoundingClientRect();return [x,y];};
      try{
        const completion=submitSpawn(new Event('submit'));
        await requestStarted;
        const closed=!spawnOverlay.classList.contains('on');
        openSpawnModal();await loadSpawnCatalog();
        await new Promise(r=>setTimeout(r,160));
        const editable=!spawnTask.readOnly&&spawnTask.value==='';
        spawnTask.value='A different draft';
        spawnTask.dispatchEvent(new Event('input',{bubbles:true}));
        spawnNameButton.focus();
        const before=box(),draft=localStorage.getItem(SPAWN_DRAFT_KEY),focusBefore=document.activeElement.id;
        offset=170001;
        replyStatus(Response.json({ok:true,state:VERDICT==='ready'?'ready':'launching'}));
        await completion;
        return {closed,editable,before,after:box(),status:spawnStatus.textContent,toast:toastEl.textContent,
          open:spawnOverlay.classList.contains('on'),focusBefore,focusAfter:document.activeElement.id,
          preserved:localStorage.getItem(SPAWN_DRAFT_KEY)===draft,canSubmit:!spawnSubmit.disabled};
      }finally{window.fetch=originalFetch;Date.now=originalNow;}
    })()""".replace("VERDICT", json.dumps(verdict)))
    assert result["closed"] and result["editable"] and result["open"]
    assert result["focusBefore"] == result["focusAfter"] == "spawnNameButton", result
    assert result["preserved"] and result["canSubmit"]
    assert result["before"] == result["after"]
    assert "No launch result" not in result["status"]
    if verdict == "timeout":
        assert "Launch failed (QuietCurie)" in result["toast"]
        assert "No launch result after 170s" in result["toast"]
    else:
        assert result["toast"] == "QuietCurie is ready"


def test_two_launches_can_be_pending_and_recover_their_own_drafts(tour_browser):
    _, evaluate = tour_browser
    evaluate(BOOTSTRAP)
    evaluate(FILL)
    result = evaluate("""(async()=>{
      const originalFetch=window.fetch, replies=new Map();
      let statusRequested;
      window.fetch=(input,options)=>{
        if(input==='/telemetry/spawn'){
          const {name}=JSON.parse(options.body);
          return Promise.resolve(Response.json({ok:true,pending:true,child_name:name}));
        }
        if(input.startsWith('/telemetry/spawn-status?')){
          const name=new URL(input,location.href).searchParams.get('name');
          return new Promise(resolve=>{replies.set(name,resolve);statusRequested();});
        }
        return originalFetch(input,options);
      };
      const start=async()=>{
        const requested=new Promise(resolve=>{statusRequested=resolve;});
        const completion=submitSpawn(new Event('submit'));
        await Promise.race([requested,completion]);
        return {completion,closed:!spawnOverlay.classList.contains('on')};
      };
      const first=await start();
      await FILL_FORM;
      spawnTask.value='Check the tests';
      spawnAdjective.value='Bold';spawnAdjective.dispatchEvent(new Event('input'));
      const second=await start();
      const pending=[...pendingSpawnRows.children].map(row=>[row.dataset.spawnName,row.querySelector('.roster-runtime').textContent]);
      if(!replies.has('BoldCurie'))throw new Error(JSON.stringify({pending,problem:spawnStatus.textContent}));
      replies.get('BoldCurie')(Response.json({ok:true,state:'failed',error:'Second failed'}));
      await second.completion;
      replies.get('QuietCurie')(Response.json({ok:true,state:'failed',error:'First failed'}));
      await first.completion;
      openSpawnModal();await loadSpawnCatalog();
      const secondTask=spawnTask.value;
      spawnDiscardDraft.click();closeSpawnModal();openSpawnModal();await loadSpawnCatalog();
      return {closed:first.closed&&second.closed,pending,remaining:pendingSpawnRows.children.length,
        secondTask,firstTask:spawnTask.value};
    })()""".replace("FILL_FORM", FILL))
    assert result == {"closed": True, "pending": [["QuietCurie", "Starting…"],
                                                   ["BoldCurie", "Starting…"]], "remaining": 0,
                      "secondTask": "Check the tests", "firstTask": "Review the plan"}


@pytest.mark.parametrize("width", [1600, 390])
def test_rejected_launch_error_wraps_below_the_button(tour_browser, width):
    client, evaluate = tour_browser
    client.call("Emulation.setDeviceMetricsOverride", width=width, height=844, deviceScaleFactor=1, mobile=False)
    client.call("Emulation.setEmulatedMedia", features=[dict(name="prefers-reduced-motion", value="reduce")])
    evaluate(BOOTSTRAP)
    evaluate(FILL)
    result = evaluate("""(async()=>{
      const originalFetch=window.fetch;
      window.fetch=(input,options)=>input==='/telemetry/spawn'
        ?Promise.resolve(Response.json({ok:false,error:'The launcher reported a configuration problem. '.repeat(5)}, {status:400}))
        :originalFetch(input,options);
      const box=()=>{const {x,y,bottom}=spawnSubmit.getBoundingClientRect();return {x,y,bottom};};
      const before=box();
      await submitSpawn(new Event('submit'));
      const status=spawnStatus.getBoundingClientRect();
      return {before,after:box(),statusTop:status.top,statusHeight:status.height,status:spawnStatus.textContent};
    })()""")
    assert result["before"] == result["after"]
    assert result["statusTop"] >= result["after"]["bottom"]
    assert result["statusHeight"] > 20 and "configuration problem" in result["status"]
