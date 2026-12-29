"""Use the same roster and catalog inputs across the Cockpit permission surfaces."""

from itertools import product
import json
from pathlib import Path
import sys

import pytest

from test_cockpit_tour import tour_browser

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from session_actions import setting, valid_action


# OpenCode Go is a provider with dsh and Hermes routes. The picker also accepts
# harness IDs directly from the catalog, so exercise an additional OpenCode route.
ROUTES = (
    ("claude", "claude-code", "claude"),
    ("codex", "codex-cli", "codex"),
    ("gemini", "antigravity", "antigravity"),
    ("deepseek", "dsh", "dsh"),
    ("deepseek", "hermes", "hermes"),
    ("opencode-go", "dsh", "dsh"),
    ("opencode-go", "hermes", "hermes"),
    ("local-fixture", "opencode", "opencode"),
)
BROWSER = {"off": "Off", "temporary": "Temporary", "personal": "My Browser", "ego": "ego lite"}
COMPUTER = {"off": "Off", "view": "View", "control": "Control"}
OFF_TITLE = (
    "Off. This status covers only tools provided by ORRERY. "
    "It excludes programs run directly from the shell."
)
BROWSER_TITLES = {**BROWSER, "off": OFF_TITLE}
COMPUTER_TITLES = {**COMPUTER, "off": OFF_TITLE}
CAPABILITIES = {
    "advertised": (list(BROWSER), list(COMPUTER)),
    "limited": (["off", "temporary"], ["off", "view"]),
    "observed": (list(BROWSER), list(COMPUTER)),
}


def matrix(harness, program):
    browser_observations = [
        (mode, value)
        for mode in [*BROWSER, None]
        for value in ([None, mode != "off"] if mode else [None, False, True])
    ]
    for capability, (mode, enabled), computer in product(
        CAPABILITIES, browser_observations, [*COMPUTER, None]
    ):
        browsers, computers = CAPABILITIES[capability]
        row = dict(
            name="FixtureAgent", program=program, harness_kind=harness,
            running=True, category="agent", act_state="wait",
            browser_mode=mode, browser_use=enabled, computer_use=computer, permission_batch=True,
        )
        if capability != "observed":
            browser = dict(value=enabled, can_change=True, action="restart", options=browsers)
            screen = dict(can_change=True, action="restart", options=computers)
            if capability == "advertised":
                browser["mode"] = mode
                screen["value"] = computer
            else:
                browser.update(options=[*browsers, "ego"], unavailable={"ego": {"reason": "Unavailable here"}})
            row["permission_controls"] = dict(browser_use=browser, computer_use=screen)
        yield dict(row=row, capability=capability, browsers=browsers, computers=computers)


@pytest.fixture
def permission_browser_data():
    def response(payload):
        return ("application/json", json.dumps(payload).encode())

    public = {"id": "fixture-public", "name": "Fixture Public"}
    statuses = {
        harness: {"state": "approval", "reason": f"Fixture check for {harness}."}
        for _, harness, _ in ROUTES
    }
    return {"oc-settings-peer-preview": "1"}, None, {
        "/api/version": response({"api": 75}),
        "/telemetry/browser-prefs": response({"personal_browser": "chrome", "public_profile": public}),
        "/telemetry/spawn-catalog?refresh=1": response({
            "browser": {"personal": {
                "id": "chrome", "choices": [{"id": "chrome"}], "status_by_harness": statuses,
            }},
        }),
        "/api/browser-profiles": response({"profiles": [public]}),
    }


MATRIX_SCRIPT = """(input => {
  const [provider, harness, cases] = input;
  permissionApi=75;permissionApiCheckedAt=performance.now();
  const machines=[
    {id:'local',name:'Studio',isLocal:true},
    {id:'remote',name:'Remote',slug:'remote',isLocal:false,peer_id:'remote',
      connection:{state:'connected'}}
  ];
  const peer = window.OrreryPeerFixture;
  peer.setLiveOnly(true);
  OrreryPeerAgents.setMachineOpen('remote',true);
  const visible = choices => choices.filter(([, button]) => !button.hidden).map(([mode]) => mode);
  const selected = (group, key) => [...group.querySelectorAll(`[data-${key}][aria-pressed="true"]`)].map(
    button => button.dataset[key]);
  const enabled = (group, key) => [...group.querySelectorAll(`[data-${key}]:not(:disabled)`)].map(
    button => button.dataset[key]).filter(Boolean);
  const permissions = () => Object.fromEntries(['browser', 'computer'].map(key => {
    const label = key === 'browser' ? 'Browser use: ' : 'Computer use: ';
    const group = agentDetail.querySelector(`.agent-detail-item[title^="${label}"]`);
    const state = group?.querySelector('.current,.agent-detail-modes-unknown,.agent-detail-value > span');
    return [key, {
      title: group?.title.slice(label.length).replace(' (Permission information unavailable)', '') ?? null,
      text: state?.textContent ?? null,
      selected: group ? selected(group, key) : [],
      enabled: group ? enabled(group, key) : []
    }];
  }));
  const selector = select => ({
    value: select.value, label: select.selectedOptions[0]?.label ?? null,
    enabled: [...select.options].filter(option=>option.value&&!option.disabled).map(option=>option.value)
  });
  const readDialog = () => {
    const trigger = [...agentDetail.querySelectorAll('[data-computer]:not(:disabled)')]
      .find(button=>button.getAttribute('aria-pressed')==='false');
    trigger?.click();
    if(!permissionConfirm.open)return null;
    const result = {browser:selector(permissionBrowser), computer:selector(permissionComputer)};
    permissionConfirm.querySelector('[value="cancel"]').click();
    return result;
  };
  return cases.map(({row, browsers, computers}) => {
    liveRosterAgents=[row];
    renderRoster();
    const tile = tiles.get(row.name);
    tile.dispatchEvent(new FocusEvent('focusin'));
    const local = permissions();
    const dialog = readDialog();
    const roster = tile.querySelector('.cname').textContent;
    // Keep the identity stable through snapshots so permission-only updates
    // exercise the same reconciliation as a real remote roster poll.
    peer.setLiveSnapshot({machines, agents:[
      {...row, name:'FixturePeer', mail_instance_id:'remote', agent_id:'2', isLocal:false}
    ]});
    const remote = rosterEl.querySelector('[data-peer-machine-id="remote"] .peer-agent');
    remote?.dispatchEvent(new FocusEvent('focusin'));
    const peerCard = remote ? permissions() : null;
    const peerDialog = remote ? readDialog() : null;
    const peerRow = remote?.querySelector('.cname')?.textContent ?? null;
    hideAgentDetail(detailAnchor,true);
    spawnCatalog={api:75,providers:[{id:provider,relayed:provider==='opencode-go'}],
      browser_modes:{[spawnBrowserKeyFor(harness)]:browsers},
      computer_modes:computers};
    selProvider=provider;selHarness=harness;
    renderSpawnTools();
    spawnBrowserMode=row.browser_mode;
    spawnBrowserChosen=row.browser_mode!==null;
    spawnBrowserAuth='public';
    spawnComputerMode=row.computer_use || 'off';
    renderSpawnTools();
    const tools=spawnToolOptions().tools;
    const spawn={
      browser:spawnBrowserUse.dataset.browserMode, computer:spawnComputerUse.dataset.computerMode,
      browsers:visible(spawnBrowserChoices), computers:visible(spawnComputerChoices),
      browserPayload:tools?.browser_mode ?? null, computerPayload:tools?.screen?.access ?? null,
    };
    return {local, dialog, roster, peerCard, peerDialog, peerRow, spawn};
  });
  function spawnBrowserKeyFor(harness){
    return provider==='gemini'?'antigravity':SpawnPicker.harnessKey(harness);
  }
})"""

SETTINGS_SCRIPT = """(async()=>{
  const settings=document.getElementById('settingsPopover');
  settings.dispatchEvent(new Event('oc:browser-settings-active'));
  for(let attempt=0;attempt<100&&document.getElementById('browserEgoSettings').hidden;attempt++){
    await new Promise(resolve=>setTimeout(resolve,20));
  }
  return {
    personal:document.getElementById('personalBrowserSelect').value,
    publicProfile:document.getElementById('browserPublicProfile').value,
    ego:document.querySelector('#browserEgoSettings .settings-row-name').textContent,
    readiness:document.getElementById('browserSettingsReadiness').textContent,
  };
})()"""

PARTIAL_CATALOG_SCRIPT = """(()=>{
  selProvider='local-fixture';selHarness='opencode';
  spawnCatalog={providers:[{id:selProvider}],computer_modes:['off','view']};
  renderSpawnTools();
  spawnComputerMode='view';
  renderSpawnTools();
  const withoutBrowser={
    computerVisible:!spawnTools.hidden&&!spawnComputerUse.hidden,
    browserHidden:spawnBrowserUse.hidden,
    tools:spawnToolOptions().tools,
  };
  spawnCatalog.browser_modes={opencode:[]};
  renderSpawnTools();
  const emptyBrowser={
    label:spawnBrowserUse.getAttribute('aria-label'),
    disabled:spawnBrowserUse.getAttribute('aria-disabled'),
    selected:spawnBrowserChoices.some(([, button])=>button.getAttribute('aria-pressed')==='true'),
  };
  spawnCatalog.browser_modes.opencode=['ego'];
  renderSpawnTools();
  return {withoutBrowser, emptyBrowser, onlyEgo:spawnBrowserUse.dataset.browserMode};
})()"""


def sample_matrix(evaluate):
    for provider, program, harness in ROUTES:
        cases = list(matrix(harness, program))
        results = evaluate(f"{MATRIX_SCRIPT}({json.dumps([provider, program, cases])})")
        yield provider, program, list(zip(cases, results, strict=True))


@pytest.mark.parametrize("tour_browser", ["permission_browser_data"], indirect=True)
def test_browser_only_confirmation_shows_current_ego_lite(tour_browser):
    _, evaluate = tour_browser
    dialog = evaluate("""(()=>{
      document.querySelectorAll('.flight-close').forEach(button=>button.click());
      permissionApi=75;permissionApiCheckedAt=performance.now();
      liveRosterAgents=[{
        name:'FixtureAgent',program:'codex-cli',harness_kind:'codex',running:true,category:'agent',
        browser_mode:'ego',browser_use:true,permission_controls:{
          browser_use:{can_change:true,action:'restart',options:['off','temporary']}
        }
      }];
      renderRoster();
      tiles.get('FixtureAgent').dispatchEvent(new FocusEvent('focusin'));
      agentDetail.querySelector('[data-browser="temporary"]').click();
      return {
        open:permissionConfirm.open, computerHidden:permissionComputer.parentElement.hidden,
        target:permissionBrowser.value, choices:[...permissionBrowser.options].map(option=>option.value),
        message:permissionConfirm.querySelector('#permissionMessage').textContent,
      };
    })()""")
    assert dialog["open"] and dialog["computerHidden"]
    assert dialog["target"] == "temporary"
    assert dialog["choices"] == ["", "off", "temporary"]
    assert "Current browser setting is ego lite." in dialog["message"]


@pytest.mark.parametrize("tour_browser", ["permission_browser_data"], indirect=True)
def test_cockpit_permission_matrix(tour_browser):
    _, evaluate = tour_browser
    evaluate("document.querySelectorAll('.flight-close').forEach(button=>button.click())")
    settings = evaluate(SETTINGS_SCRIPT)
    assert settings["personal"] == "chrome"
    assert settings["publicProfile"] == "fixture-public"
    assert settings["ego"] == "ego lite profiles"

    for provider, program, cases in sample_matrix(evaluate):
        assert f"Fixture check for {program}." in settings["readiness"]
        for case, result in cases:
            row = case["row"]
            mode, enabled, computer = row["browser_mode"], row["browser_use"], row["computer_use"]
            key = (provider, program, case["capability"], mode, enabled, computer)
            browsers, computers = case["browsers"], case["computers"]
            editable = case["capability"] != "observed"
            browser_mode = mode or ("off" if enabled is False else None)
            browser_label = BROWSER.get(browser_mode, "On" if enabled else "Unknown")
            assert result["roster"] == "FixtureAgent" and result["peerRow"] == "FixturePeer", key
            assert result["peerCard"] == result["local"], key
            assert result["peerDialog"] == result["dialog"], key
            assert result["local"] == {
                "browser": {
                    "title": BROWSER_TITLES.get(browser_mode, browser_label),
                    "text": "Temp" if editable and browser_mode == "temporary" else browser_label,
                    "selected": [browser_mode] if editable and browser_mode else [],
                    "enabled": browsers if editable else [],
                },
                "computer": {
                    "title": COMPUTER_TITLES.get(computer, "Unknown"),
                    "text": COMPUTER.get(computer, "Unknown"),
                    "selected": [computer] if editable and computer else [],
                    "enabled": computers if editable else [],
                },
            }, key
            if editable:
                assert result["dialog"]["browser"] == {
                    "value": browser_mode or "", "label": BROWSER.get(browser_mode, "No change"),
                    "enabled": browsers,
                }, key
                assert result["dialog"]["computer"]["enabled"] == computers, key
            else:
                assert result["dialog"] is None, key
            spawn_browser = mode if mode in browsers else "off" if mode else (
                "personal" if "personal" in browsers and provider != "opencode-go" else "off"
            )
            spawn_computer = computer if computer in computers else "off"
            assert result["spawn"] == {
                "browser": spawn_browser, "computer": spawn_computer,
                "browsers": browsers, "computers": computers, "browserPayload": spawn_browser,
                "computerPayload": {"view": "read", "control": "operate"}.get(spawn_computer),
            }, key
            backend = setting(row, "browser_use")
            assert backend["value"] == (browser_mode or ("on" if enabled else None)), key
            if editable:
                available = [item for item in backend["options"] if item not in backend["unavailable"]]
                assert available == browsers, key
                assert setting(row, "computer_use")["options"] == computers, key
                assert all(valid_action("browser_mode", item) for item in available), key

    partial = evaluate(PARTIAL_CATALOG_SCRIPT)
    assert partial["withoutBrowser"] == {
        "computerVisible": True, "browserHidden": True, "tools": {"screen": {"access": "read"}},
    }
    assert partial["emptyBrowser"]["label"].startswith("Browser: Unavailable")
    assert partial["emptyBrowser"]["disabled"] == "true"
    assert partial["emptyBrowser"]["selected"] is False
    assert partial["onlyEgo"] == "ego"


@pytest.mark.parametrize("tour_browser", ["permission_browser_data"], indirect=True)
def test_approval_selector_review_and_launch_payload(tour_browser):
    _, evaluate = tour_browser
    result = evaluate("""(async()=>{
      document.querySelectorAll('.flight-close').forEach(button=>button.click());
      permissionApi=83;permissionApiCheckedAt=performance.now();
      const writes=[];
      await permissionApiRequest;
      permissionApi=83;backendGuardSupported=false;
      const realFetch=window.fetch;
      window.fetch=async (url,opts)=>{
        if(url==='/api/version')return {ok:true,json:async()=>({api:83})};
        if(url==='/telemetry/session-action'){
          writes.push(JSON.parse(opts.body));
          return {ok:false,json:async()=>({ok:false,error:'Fixture refused'})};
        }
        return realFetch(url,opts);
      };
      const row={name:'Fixture',model_id:'FixtureModel',harness_kind:'dsh',program:'dsh',category:'agent',running:true,
        approval_mode:'workspace-write',history_binding:'bound',history_session_id:'fixture',
        session_action_revision:'a'.repeat(64),permission_controls:{approval_mode:{
          can_change:true,action:'restart',value:'workspace-write',options:['workspace-write','danger-full-access']}}};
      liveRosterAgents=[row];renderRoster();
      const tile=tiles.get(row.name);
      tile.dispatchEvent(new FocusEvent('focusin'));
      const choose=value=>{
        const selector=agentDetail.querySelector('[data-native-approval]');
        selector.value=value;selector.dispatchEvent(new Event('change',{bubbles:true}));
      };
      choose('danger-full-access');
      const review=agentDetail.querySelector('.native-approval').textContent;
      agentDetail.querySelector('[data-cancel-access]').click();
      const before=writes.length;
      choose('danger-full-access');
      const confirm=agentDetail.querySelector('[data-confirm-access]');
      confirm.click();confirm.click();
      await new Promise(requestAnimationFrame);
      permissionRefusals.clear();
      liveRosterAgents=[row];renderRoster();
      row.approval_mode='danger-full-access';
      row.permission_controls.approval_mode={can_change:true,action:'restart',
        value:'danger-full-access',options:['workspace-write','danger-full-access']};
      showAgentDetail(tiles.get(row.name));
      choose('workspace-write');
      await new Promise(requestAnimationFrame);
      window.fetch=realFetch;
      renderRoster();
      const title=tiles.get(row.name).querySelector('.roster-model').title;
      const peer=window.OrreryPeerFixture;
      peer.setLiveOnly(true);
      OrreryPeerAgents.setMachineOpen('remote',true);
      peer.setLiveSnapshot({machines:[{id:'local',isLocal:true,name:'Local'},
        {id:'remote',name:'Remote',slug:'remote',isLocal:false,peer_id:'remote',connection:{state:'connected'}}],
        agents:[{...row,name:'FixturePeer',mail_instance_id:'remote',agent_id:'2',isLocal:false}]});
      const remote=rosterEl.querySelector('[data-peer-machine-id="remote"] .peer-agent');
      remote.dispatchEvent(new FocusEvent('focusin'));
      const peerReadOnly=agentDetail.textContent.includes('Current Full access')&&
        !agentDetail.querySelector('[data-native-approval]')&&remote.querySelector('.roster-model').title.includes('danger-full-access');
      spawnCatalog={api:83,providers:[{id:'deepseek',models:[]}],dsh_approval_default:'danger-full-access'};
      selProvider='deepseek';selHarness='dsh';renderSpawnTools();
      const first=spawnForm.elements.policy.value;
      railAccess.click();
      const full=spawnPayloadFromForm();
      if(full.access_mode!=='full'||full.dsh_approval_mode||!full.standalone)throw Error('Invalid full launch');
      railAccess.click();
      spawnForm.elements.policy.value='auto-review';
      const choice=spawnPayloadFromForm().dsh_approval_mode;
      selHarness='hermes';renderSpawnTools();
      spawnMachineSlug='remote';
      spawnRemoteCatalog={models:[{harnesses:[{key:'dsh',id:'dsh'}]}]};
      spawnRemoteModel=0;renderRemoteSpawnTools();
      const warning=railAccess.title;
      spawnRemoteCatalog.dsh_approval_default='workspace-write';renderRemoteSpawnTools();
      return {warning,known:railAccess.title,review,before,writes,first,choice,title,peerReadOnly,hidden:dshPolicy.hidden};
    })()""")
    assert "Current Workspace" in result["review"]
    assert result["before"] == 0
    assert "danger-full-access" in result["title"] and result["peerReadOnly"]
    assert "may use Full access" in result["warning"]
    assert "Remote default: Workspace" in result["known"]
    assert [(b["session"], b["action"], b["value"], b.get("confirmed")) for b in result["writes"]] == [
        ("Fixture", "approval_mode", "danger-full-access", True),
        ("Fixture", "approval_mode", "workspace-write", None),
    ]
    assert result["first"] == "workspace-write" and result["choice"] == "auto-review"
    assert result["hidden"]


EGO_CARD_SETUP = """(async()=>{
  document.querySelectorAll('.flight-close').forEach(button=>button.click());
  permissionApi=84;permissionApiCheckedAt=performance.now();
  const control={can_change:true,action:'restart'};
  liveRosterAgents=[{
    name:'FixtureAgent',program:'dsh',harness_kind:'dsh',running:true,category:'agent',
    browser_mode:'temporary',computer_use:'off',permission_batch:true,permission_controls:{
      browser_use:{...control,options:['off','temporary','personal','ego']},computer_use:control
    }
  }];
  renderRoster();
  tiles.get('FixtureAgent').dispatchEvent(new FocusEvent('focusin'));
  const profiles={public_profile:{id:'Default'},login_profiles:LOGINS};
  let reads=0;
  fetchBrowserSettings=async()=>{reads++;return profiles;};
  agentDetail.querySelector('[data-browser="ego"]').click();
  await pendingPermissionChange.loading;
"""

EGO_CARD = EGO_CARD_SETUP.replace("LOGINS", "[{id:'Profile 1'},{id:'Profile 2'}]") + """
  const blocked=permissionApply.disabled;
  permissionEgo.querySelector('[data-ego-auth="public"]').click();
  const publicReady=!permissionApply.disabled;
  permissionEgo.querySelector('[data-ego-auth="login"]').click();
  permissionComputer.value='control';
  const select=permissionEgo.querySelector('select');
  select.value='Profile 2';
  select.dispatchEvent(new Event('change',{bubbles:true}));
  return [blocked,publicReady,permissionApply.disabled,select.selectedOptions[0].textContent,reads];
})()"""


@pytest.mark.parametrize("demo", [False, True])
def test_ego_card_and_route_changes(tour_browser, demo):
    _, evaluate = tour_browser
    evaluate(f"OrreryDemo.on={json.dumps(demo)}")
    assert evaluate(EGO_CARD) == [True, True, False, "[profile 2]" if demo else "Profile 2", 1]
    sent = evaluate("""(async()=>{
      let sent,operation;
      beginBackendOperation=async()=>()=>{};
      loadPermissionApi=async()=>84;
      postBulkAgentAction=async(path,body)=>{sent={path,...body};return {ok:true};};
      const change=changeAgentPermission;
      changeAgentPermission=(...args)=>{operation=change(...args);};
      permissionApply.click();
      await operation;
      return sent;
    })()""")
    assert sent["path"] == "session-action" and sent["action"] == "permissions"
    assert sent["value"] == {"computer_use": "control", "browser_mode": "ego"}
    assert sent["browser_auth"] == "login" and sent["browser_profile"] == "Profile 2"
    assert evaluate("""(()=>{
      const browsers=['off','temporary','personal','ego'],computers=['off','view','control'];
      const routes=['claude-code','codex','dsh','hermes','antigravity'];
      spawnCatalog={providers:[],computer_modes:computers,browser:{login_profiles:[{id:'Profile 1'},{id:'Profile 2'}]},
        browser_modes:Object.fromEntries(routes.map(h=>[h,browsers]))};
      let count=0;
      for(const harness of routes)for(const browser of browsers)for(const computer of computers){
        selProvider='source';selHarness='codex';renderSpawnTools();
        spawnComputerChosen=spawnBrowserChosen=true;
        spawnComputerMode=computer;spawnBrowserMode=browser;
        spawnBrowserAuth='login';spawnBrowserProfile='Profile 2';
        selProvider=harness==='antigravity'?'gemini':'target';selHarness=harness;renderSpawnTools();
        const tools=spawnToolOptions().tools;
        const screen=computer==='off'? !('screen' in tools):
          tools.screen?.access===(computer==='view'?'read':'operate');
        if(!screen||tools.browser_mode!==browser||spawnComputerUse.dataset.computerMode!==computer||
            (browser==='ego'&&(tools.browser_auth!=='login'||tools.browser_profile!=='Profile 2')))return [harness,browser,computer];
        count++;
      }
      return count;
    })()""") == 60


def test_tool_choices_fall_back_on_limited_or_relayed_routes(tour_browser):
    _, evaluate = tour_browser
    result = evaluate("""(()=>{
      const modes=['off','temporary','ego'];
      spawnCatalog={providers:[{id:'relay',relayed:true}],computer_modes:['off','control'],
        browser_modes:{codex:modes,dsh:modes,hermes:['off','temporary']}};
      function switchTo(provider,harness){
        selProvider='source';selHarness='codex';renderSpawnTools();
        spawnComputerChosen=spawnBrowserChosen=true;
        spawnComputerMode='control';spawnBrowserMode='ego';spawnBrowserAuth='public';
        selProvider=provider;selHarness=harness;renderSpawnTools();
        const draft=spawnDraftSelection();
        return [draft.computerChosen===true,draft.computerMode,draft.browserMode,draft.browserAuth];
      }
      return [switchTo('local','dsh'),switchTo('local','hermes'),switchTo('relay','dsh')];
    })()""")
    assert result == [[True, "control", "ego", "public"], [True, "control", "off", ""],
                      [False, "off", "off", ""]]


@pytest.mark.parametrize("auth,expected", [("public", "Default"), ("login", "Profile 1")])
def test_confirm_and_spawn_pin_single_profile(tour_browser, auth, expected):
    _, evaluate = tour_browser
    script = EGO_CARD_SETUP.replace("LOGINS", "[{id:'Profile 1'}]")
    sent = evaluate(script + """
      let sent;
      changeAgentPermission=(agent,key,value,same,confirmed,ego)=>{sent=ego;};
      permissionEgo.querySelector('[data-ego-auth="AUTH"]').click();
      permissionApply.click();
      return sent;
    })()""".replace("AUTH", auth))
    assert sent == {"browser_auth": auth, "browser_profile": expected}
    result = evaluate("""(()=>{
      selProvider='local';selHarness='dsh';selModel='model';
      spawnCatalog={providers:[{id:'local',program:'dsh',models:[{id:'model'}]}],
        browser_modes:{dsh:['off','ego']},
        browser:{public_profile:{id:'Default'},login_profiles:[{id:'Profile 1'}]}};
      spawnTask.value='Test';renderSpawnTools();
      spawnBrowserChosen=true;spawnBrowserMode='ego';spawnBrowserAuth='AUTH';
      renderSpawnTools();updateSpawnAvailability();
      const before=spawnToolOptions().tools;
      spawnCatalog.browser={public_profile:{id:'Other'},login_profiles:[{id:'Other'}]};
      renderSpawnTools();updateSpawnAvailability();
      const stale=[spawnSubmit.disabled,spawnBrowserProfile,spawnStatus.textContent];
      spawnEgoAuth.querySelector('[data-ego-auth="AUTH"]').click();
      return [before,stale,spawnToolOptions().tools.browser_profile];
    })()""".replace("AUTH", auth))
    assert result[0]["browser_profile"] == expected
    assert result[1][:2] == [True, expected] and "profile changed" in result[1][2]
    assert result[2] == "Other"
