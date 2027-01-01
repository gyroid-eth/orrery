"""A Fast choice belongs to one New agent request, never to the saved draft."""
import asyncio
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from multidict import CIMultiDict
from yarl import URL

from test_cockpit_tour import tour_browser  # noqa: F401

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import orrery_backend as ob  # noqa: E402


def test_models_refresh_does_not_replace_the_full_catalog(monkeypatch):
    calls = []

    async def read(*, fresh):
        calls.append(("full", fresh))
        return (b'{"naming":{},"dirs":[]}', 200, "application/json"), None

    async def fetch(session, path, url, tmux):
        calls.append((path, url))
        return b'{"providers":[]}', 200, "application/json"

    monkeypatch.setattr(ob, "fetch_proxied", fetch)
    monkeypatch.setattr(ob, "DASHBOARD_URL", "http://localhost:8123")
    app = {ob.HTTP_SESSION_KEY: None, ob.TMUX_BIN_KEY: None,
           ob.SPAWN_CATALOG_KEY: SimpleNamespace(read=read)}

    def ask(query, site="same-origin"):
        request = SimpleNamespace(
            app=app, path=ob.SPAWN_CATALOG_ROUTE, query=URL("?" + query).query,
            transport=SimpleNamespace(get_extra_info=lambda _: ("localhost", 8100)),
            headers=CIMultiDict({"Host": "localhost:8100", "Sec-Fetch-Site": site}))
        return asyncio.run(ob.proxy_dashboard(request))

    full = ask("").body
    assert "dirs" in json.loads(full) and ask("refresh=1").body == full
    models = "view=models&refresh=1"
    assert json.loads(ask(models).body) == {"providers": []}
    assert ask(models, "same-site").status == 403
    assert ask("").body == full
    assert calls == [("full", False), ("full", True),
                     (ob.SPAWN_CATALOG_ROUTE, ob.DASHBOARD_URL + "/api/spawn-names?" + models),
                     ("full", False)]


# All responses are local values. The ordinary listing deliberately disagrees
# with the refresh, and only the full response contains names and folders.
PICKER = r"""
const codex={id:'codex',label:'Codex',program:'codex-cli',
  models:[{id:'fixture-one',default:true},{id:'fixture-two'}],
  harnesses:[{id:'codex-cli',available:true,default:true}],
  model_efforts:{'fixture-one':['low','high'],'fixture-two':[]},
  model_effort_defaults:{'fixture-one':'high'},
  model_speeds:{'fixture-one':['standard','fast'],'fixture-two':[]},
  model_speed_defaults:{'fixture-one':'fast','fixture-two':''}};
const catalog={api:85,providers:[codex,{id:'claude',label:'Claude',models:[{id:'fixture-one'}]}],
  dirs:[{path:'/workspace'}],naming:{scientists:['Curie'],adjectives:['Quiet'],taken:[]}};
const updated=structuredClone(codex);
updated.model_speed_defaults['fixture-one']='standard';
const posts=[],reads=[],remote=[];
const reply=(data,status=200)=>({ok:status===200,status,json:async()=>structuredClone(data)});
let models=async()=>reply({providers:[updated]}), stale=false;
let launch=()=>reply({ok:false,error:'Fixture refusal.'},400),status=()=>reply({state:'ready'});
window.fetch=async(url,options={})=>{
  if(url==='/telemetry/spawn-catalog'){
    const r=reply(catalog);
    if(stale)r.headers=new Headers({'X-Orrery-Catalog-State':'stale'});
    return r;
  }
  if(url.startsWith('/telemetry/spawn-catalog?')){reads.push(url);return models();}
  if(url.startsWith('/telemetry/fs/dirs'))return reply({path:'/workspace',home:'/workspace',dirs:[]});
  if(url==='/telemetry/spawn'){posts.push(JSON.parse(options.body));return launch();}
  if(url.startsWith('/telemetry/spawn-status?'))return status();
  if(url==='/telemetry/peer-relay/other/view/spawn'){
    if(options.method==='POST'){remote.push(JSON.parse(options.body));return reply({error:'Fixture refusal.'},400);}
    return reply({catalog:'a'.repeat(32),directories:[{path:'/other'}],models:[{
      provider:'codex',model:'fixture-one',default:true,harnesses:[{id:'codex-cli',default:true}]}]});
  }
  throw Error('Unexpected fixture request: '+url);
};
peerLatestSnapshot={configured:true,machines:[{id:'here',isLocal:true,name:'Here'},
  {id:'other',slug:'other',name:'Other',connection:{state:'connected'}}]};
const box=document.querySelector('#railSpeed');
const visible=()=>Boolean(box&&box.getClientRects().length&&getComputedStyle(box).visibility!=='hidden');
const hint=()=>box?.title||'';
const value=()=>spawnPayloadFromForm().speed??'omitted';
const pick=family=>providerTabs.querySelector('[data-family="'+family+'"]').click();
const click=()=>box?.click();
const submit=()=>submitSpawn(new Event('submit',{cancelable:true}));
const settle=()=>new Promise(resolve=>setTimeout(resolve,0));
async function show(){
  openSpawnModal({task:'Review the fixture'});
  await loadSpawnCatalog();
  spawnModelButton.click();
  if(selProvider!=='codex')pick('codex');
  await settle();
}
"""


def run_picker(tour_browser, body):
    _, evaluate = tour_browser
    return evaluate("(async()=>{\n" + PICKER + body + "\n})()")


@pytest.mark.parametrize("initial,changed", [("standard", "fast"), ("fast", "standard")])
def test_only_a_change_overrides_the_default(tour_browser, initial, changed):
    result = run_picker(tour_browser, "updated.model_speed_defaults['fixture-one']=" + json.dumps(initial) + ";" + """
      await show();
      const before=spawnPayloadFromForm(),checked=box?.checked,notice=hint();
      const follows=(a,b)=>Boolean(a&&b&&(a.compareDocumentPosition(b)&Node.DOCUMENT_POSITION_FOLLOWING));
      const layout=visible()&&follows(spawnModelButton,box)&&follows(box,spawnSubmit);
      click();const selected=spawnPayloadFromForm();
      click();const restored=spawnPayloadFromForm();
      click();await submit();
      return {reads,before,checked,notice,layout,selected,restored,posts,
        names:spawnCatalog.naming.scientists,dir:spawnCatalog.dirs[0].path,draft:readSpawnDraft()};
    """)
    assert result["posts"][0].get("speed") == changed
    assert result["reads"] == ["/telemetry/spawn-catalog?view=models&refresh=1"]
    assert result["checked"] == (initial == "fast")
    assert "usage limit" in result["notice"]
    assert result["layout"]
    assert result["before"] == result["restored"]
    assert "speed" not in result["before"] and result["before"]["effort"] == "high"
    assert result["selected"] == {**result["before"], "speed": changed}
    assert result["posts"] == [{**result["selected"], "async": True}]
    assert result["names"] == ["Curie"] and result["dir"] == "/workspace"
    assert '"speed"' not in result["draft"]


def test_restore_only_the_previous_full_task_in_an_empty_editor(tour_browser):
    result = run_picker(tour_browser, """
      await show(); dismissSpawnSheet();
      launch=()=>reply({ok:true,child_name:'QuietCurie'});
      railAccess.click(); await submit();
      openSpawnModal(); await loadSpawnCatalog(); await settle();
      document.querySelector('[popovertarget="railOptions"]').click();
      const available=!!spawnRestoreTask.offsetWidth;
      spawnTask.value='New draft'; spawnRestoreTask.click();
      const fresh=spawnTask.value;
      spawnTask.value=''; spawnTask.dispatchEvent(new Event('input'));
      spawnRestoreTask.click();
      return [available,fresh,spawnTask.value,railFull,spawnRestoreTask.hidden];
    """)
    assert result == [True, 'New draft', 'Review the fixture', False, True]


def test_rail_resets_and_legacy_peer_cannot_receive_access(tour_browser):
    result = run_picker(tour_browser, """
      await show();
      dismissSpawnSheet();
      const link=railAccess.querySelector('.lock-link');
      const speedIcon=railSpeed.querySelector('svg');
      if(!link.getClientRects().length||getComputedStyle(speedIcon).fill!=='none')throw Error('Expected locked and standard');
      railSpeed.click();
      railAccess.click();
      if(link.getClientRects().length||getComputedStyle(speedIcon).fill==='none')throw Error('Expected unlocked and Fast');
      if(railSpeed.getBoundingClientRect().right>=railAccess.getBoundingClientRect().left)throw Error('Joined toggles');
      const full=spawnPayloadFromForm();
      saveSpawnDraft();
      const draft=readSpawnDraft();
      chooseSpawnMachine('other');await settle();
      const legacy=[railAccess.disabled,railAccess.title,railAccess.getAttribute('aria-pressed')];
      spawnRemoteCatalog.full_access=true;
      renderRemoteSpawnTools();railAccess.click();
      await submit();
      const after=railAccess.getAttribute('aria-pressed');
      chooseSpawnMachine('');await loadSpawnCatalog();await settle();
      const local=spawnPayloadFromForm();
      railAccess.click();document.querySelector('#railReset').click();
      return {full,draft,legacy,remote,after,local,reset:railAccess.getAttribute('aria-pressed')};
    """)
    assert result['full']['access_mode'] == 'full' and result['full']['standalone']
    assert not result['full'].get('parent') and 'access_mode' not in result['draft']
    assert result['legacy'] == [True, 'This machine does not support Full access.', 'false']
    assert result['remote'][0]['access_mode'] == 'full'
    assert result['after'] == result['reset'] == 'false'
    assert 'access_mode' not in result['local']


def test_unknown_default_and_unavailable_model_are_distinct(tour_browser):
    result = run_picker(tour_browser, """
      updated.model_speed_defaults['fixture-one']='';
      await show();
      const mixed=box?.indeterminate,values=[value()];
      for(let i=0;i<3;i++){click();values.push(value());}
      const positions=()=>[railAccess,spawnSubmit].map(el=>el.getBoundingClientRect().x);
      const before=positions();
      click();
      modelChoices.querySelector('[value="fixture-two"]').click();
      if(JSON.stringify(before)!==JSON.stringify(positions()))throw Error('Launch controls moved');
      const payload=spawnPayloadFromForm();
      if(['fast','speed','service_tier'].some(k=>k in payload))throw Error('Stale speed');
      click();
      return {mixed,values,visible:visible(),disabled:box?.disabled,hint:hint(),other:value(),effort:effortRow.hidden};
    """)
    assert result["values"] == ["omitted", "fast", "standard", "omitted"]
    assert result["mixed"] and not result["visible"] and result["disabled"] and result["effort"]
    assert "unavailable" in result["hint"] and result["other"] == "omitted"


def test_older_catalog_gets_no_speed_request_or_field(tour_browser):
    result = run_picker(tour_browser, """
      delete codex.model_speeds;delete codex.model_speed_defaults;
      codex.model_service_tiers={'fixture-one':[{id:'priority',name:'Fast'}]};
      await show();click();await submit();return {reads,posts};
    """)
    assert result["reads"] == []
    assert len(result["posts"]) == 1 and result["posts"][0]["effort"] == "high"
    assert not {"speed", "service_tier"} & result["posts"][0].keys()


@pytest.mark.parametrize("mode", ["offline", "incomplete", "stale"])
def test_no_fallback_to_cached_fast_when_refresh_fails(tour_browser, mode):
    result = run_picker(tour_browser, "const mode=" + json.dumps(mode) + ";" + """
      if(mode==='offline')models=async()=>reply({},503);
      if(mode==='incomplete')delete updated.model_speed_defaults['fixture-one'];
      if(mode==='stale')stale=true;
      await show();click();const disabled=box?.disabled,reason=hint();
      await submit();closeSpawnModal();
      return {reads,posts,disabled,reason};
    """)
    assert len(result["reads"]) == (0 if mode == "stale" else 1)
    assert len(result["posts"]) == 1 and result["posts"][0]["model"] == "fixture-one"
    assert "speed" not in result["posts"][0] and result["posts"][0]["effort"] == "high"
    assert result["disabled"]
    assert ("unavailable" if mode == "stale" else "Could not check") in result["reason"]


def test_choice_follows_neither_model_nor_harness_nor_draft(tour_browser):
    data = run_picker(tour_browser, """
      codex.harnesses.push({id:'hermes',available:true});
      updated.model_speeds['fixture-two']=['standard','fast'];
      updated.model_speed_defaults['fixture-two']='fast';
      await show();click();const first=value();
      modelChoices.querySelector('[value="fixture-two"]').click();
      const second=[value(),box?.checked,effortRow.hidden];
      click();modelChoices.querySelector('[value="fixture-one"]').click();
      const again=value();
      click();spawnHarnesses.querySelector('[data-harness="hermes"]').click();
      const harness=[value(),visible()];
      spawnHarnesses.querySelector('[data-harness="codex-cli"]').click();
      const restored=value();
      click();pick('claude');const other=[value(),visible()];pick('codex');
      click();saveSpawnDraft();closeSpawnModal();await show();
      return {first,second,again,harness,restored,other,reopen:[value(),box?.checked],reads};
    """)
    assert data["first"] == "fast"
    assert data["second"] == ["omitted", True, True]
    assert data["again"] == data["restored"] == "omitted"
    assert data["harness"] == data["other"] == data["reopen"] == ["omitted", False]
    assert len(data["reads"]) == 2


def test_a_late_local_reply_cannot_win_after_a_remote_round_trip(tour_browser):
    result = run_picker(tour_browser, """
      let release;
      models=()=>new Promise(resolve=>{release=resolve;});
      await show();click();const pending=value();
      chooseSpawnMachine('other');await settle();await submit();
      models=async()=>reply({providers:[updated]});
      chooseSpawnMachine('');await loadSpawnCatalog();await settle();
      click();const selected=value();
      release?.(reply({providers:[codex]}));await settle();
      return {pending,remote,selected,after:value(),reads};
    """)
    assert result["pending"] == "omitted"
    assert len(result["remote"]) == 1 and "speed" not in result["remote"][0]
    assert result["selected"] == result["after"] == "fast"
    assert len(result["reads"]) == 2


def test_running_agent_switch_never_refreshes_or_uses_speed(tour_browser):
    result = run_picker(tour_browser, """
      const agent={name:'Fixture',running:true,act_state:'wait',program:'codex-cli',provider:'openai',model_id:'fixture-one'};
      spawnSwitch={session:agent.name,original:structuredClone(agent),changes:{},open:false,remote:false,
        model:agent.model_id,effort:agent.effort,harness:SpawnPicker.harnessKey(agent.program),family:switchAgentFamily(agent)};
      await show();click();return {reads,visible:visible(),picked:switchChoice()?.value};
    """)
    assert result["reads"] == [] and not result["visible"]
    assert result["picked"]["model"] == "fixture-one" and "speed" not in result["picked"]


def test_refresh_invalidates_an_explicit_choice_before_post(tour_browser):
    result = run_picker(tour_browser, """
      await show();click();const first=value();
      stale=true;await loadSpawnCatalog();
      const inactive=box?.disabled;
      await submit();const notice=spawnProblem;closeSpawnModal();
      return {first,inactive,notice,posts,reads};
    """)
    assert result["posts"] == [] and result["first"] == "fast"
    assert result["inactive"] and "Choose again" in result["notice"] and len(result["reads"]) == 1


def test_expired_selection_is_not_silently_submitted_as_default(tour_browser):
    result = run_picker(tour_browser, """
      await show();click();
      const now=Date.now;
      try{
        Date.now=()=>now()+301000;
        await submit();
        return {posts,notice:spawnProblem,reads};
      }finally{Date.now=now;}
    """)
    assert result["posts"] == [] and len(result["reads"]) == 1
    assert "Choose again" in result["notice"]


@pytest.mark.parametrize("pending", [False, True])
def test_expiry_is_reported_once_without_automatic_resubmission(tour_browser, pending):
    result = run_picker(tour_browser, "const pending=" + json.dumps(pending) + ";" + """
      const failure={stage:'settings',code:'speed_catalog_stale',
        text:'The speed choices expired. Refresh the model list and select again.'};
      launch=()=>pending?reply({ok:true,pending:true,child_name:'QuietCurie'}):reply({ok:false,failure},400);
      status=()=>reply({ok:false,state:'failed',failure});
      await show();click();await submit();await settle();
      return {posts,reads,notice:pending?toastEl.textContent:spawnProblem,
        recovered:recoverSpawnDraft(),visible:spawnOverlay.classList.contains('on'),selected:value()};
    """)
    assert "expired" in result["notice"] and "select again" in result["notice"]
    assert len(result["posts"]) == len(result["reads"]) == 1
    assert result["posts"][0]["speed"] == "fast" and result["selected"] == "omitted"
    assert result["visible"] != pending
    assert json.loads(result["recovered"])["task"] == "Review the fixture"
