"""Exercise the same event reducer used by the full-screen prototype."""
from pathlib import Path
import shutil
import subprocess

import pytest
from test_cockpit_tour import tour_browser


@pytest.mark.skipif(not shutil.which("node"), reason="requires Node")
def test_replay_restores_topology_filters_and_ask_state_on_rewind():
    source = Path(__file__).parents[1] / "planetarium_replay.js"
    subprocess.run(["node", "--input-type=module", "-"], check=True, text=True,
                   input=source.read_text() + r"""
import assert from 'node:assert/strict';
const replay = timeline({
  range:{start_ts:10,end_ts:100},initial_state:{alive_agents:['Arc']},
  agents:{Arc:{inception_ts:5},Flux:{inception_ts:20}},
  events:[
    {ts:20,kind:'spawn',sender:'Arc',recipient:'Flux'},
    {ts:40,kind:'mail_sent',sender:'Arc',recipient:'Flux',subject:'Test'},
    {ts:42,kind:'mail_recv',sender:'Echo',recipient:'Flux'},
    {ts:45,kind:'ask_start',agent:'Flux'},
    {ts:48,kind:'ask_end',agent:'Flux'},
    {ts:50,kind:'retire',agent:'Flux'},
    {ts:55,kind:'exit',agent:'Arc'}
  ]
}, [{ts:40,kind:'mail_sent',from:'Arc',to:'Flux',subject:'Test'}],new Set(['Arc','Flux']));
assert.deepEqual([...replay.alive.keys()],['Arc']);
replay.advance(45,false);
assert.equal(replay.parents.size,1);
assert.equal(replay.links.size,2);
assert.equal(replay.links.get('Arc|Flux').count,1);
assert(replay.asks.has('Flux'));
replay.advance(55,false);
assert.deepEqual([...replay.alive.keys()],['Echo']);
assert.equal(replay.links.size,0);
assert.equal(replay.asks.size,0);
replay.advance(42,true);
assert.deepEqual([...replay.alive.keys()],['Arc','Flux']);
assert.equal(replay.current.ts,40);
assert.equal(replay.links.size,1);
replay.advance(11,true);
assert.equal(replay.alive.size,1);
assert.equal(replay.parents.size,0);
""")


def test_direct_contacts_are_batched_and_cannot_return_on_late_mail():
    if not shutil.which("node"):
        pytest.skip("requires Node")
    source = Path(__file__).parents[1] / "planetarium_replay.js"
    subprocess.run(["node", "--input-type=module", "-"], check=True, text=True,
                   input=source.read_text() + r"""
import assert from 'node:assert/strict';
const data={name:'Hub',inception_ts:2,range:{start_ts:5,end_ts:100},events:[
  {ts:10,kind:'mail_sent',sender:'Hub',recipient:'Arc'},
  {ts:25,kind:'spawn',sender:'Hub',recipient:'Arc'},
  {ts:42,kind:'mail_sent',sender:'Hub',recipient:'Arc'},
  {ts:60,kind:'mail_recv',sender:'Arc',recipient:'Hub'},
  {ts:70,kind:'mail_recv',sender:'Arc@east',recipient:'Hub'},
  {ts:80,kind:'exit',agent:'Hub'},
  {ts:81,kind:'ask_start',agent:'Hub'},
  {ts:90,kind:'mail_sent',sender:'Hub',recipient:'Arc'}
]};
const targets=new Set(['Hub']),requests=[];
const contacts=await counterpartHistory(data,async url=>{
  requests.push(url);
  return {name:'Arc',inception_ts:20,retired_ts:42,events:[
    {ts:30,kind:'mail_sent',sender:'Arc',recipient:'Other'}
  ]};
},()=>false,[],targets);
assert.deepEqual(requests,['agent-history?names=Arc']);
const r=timeline(data,[],targets,contacts.agents);
r.advance(15,false);assert.deepEqual([...r.alive.keys()],['Hub']);
r.advance(30,false);assert.equal(r.parents.size,1);
r.advance(42,false);assert.deepEqual([...r.alive.keys()],['Hub']);
r.advance(95,false);assert.deepEqual([...r.alive.keys()],['Arc@east']);
assert.equal(r.asks.size+r.links.size+r.parents.size,0);
r.advance(30,false);assert.deepEqual([...r.alive.keys()],['Hub','Arc']);
r.advance(60,false);assert.deepEqual([...r.alive.keys()],['Hub']);
""")


@pytest.mark.parametrize("local_count,other_count,retired_count", [(8, 126, 112), (6, 189, 180)])
@pytest.mark.parametrize("failure", [0, 1, 2])
def test_now_matches_current_graph_after_replay(tour_browser, local_count, other_count, retired_count, failure):
    """Mac and WSL payload shapes. Change the live roster while paused."""
    _, evaluate = tour_browser
    result = evaluate(r"""(async (locals,others,retired,failure)=>{
      const {mount}=await import('./planetarium_replay.js');
      const panel=document.createElement('section');
      panel.innerHTML='<div class="planetarium-head"><button class="lineage-close"></button></div><svg></svg>';
      document.body.append(panel);
      const names=Array.from({length:locals},(_,i)=>'Core'+i);
      const contacts=Array.from({length:others},(_,i)=>'Leaf'+i);
      const agents=names.map(name=>({name,running:true,isLocal:true}));
      const sim={gmap:new Map()};
      const original=window.fetch,requests=[];
      const live=[...names,'Core0@east'];
      const stats=names=>Object.fromEntries(names.map(n=>[n,{inception_ts:1}]));
      window.fetch=async (url,options)=>{
        if(url!=='/telemetry/peer-snapshot'&&!String(url).startsWith('/telemetry/agent-history?'))
          return original(url,options);
        requests.push(url);
        if(failure && requests.length===failure+1)return {ok:false,status:504};
        const data=url.endsWith('peer-snapshot')?{agents,messages:[{
            sender_party:agents[0],recipients:[{name:'Peer',isLocal:false,machine_id:'east'}],created_ts:65
          }]}:
          url.includes('include_pane_states')?{
            ok:true,range:{start_ts:5,end_ts:105},agents:stats(names),
            events:contacts.map(recipient=>({kind:'mail_sent',sender:names[0],recipient,ts:30}))
          }:{ok:true,agents:Object.fromEntries(contacts.map((n,i)=>[n,
            {inception_ts:20,retired_ts:i<retired?50:null}]))};
        return {ok:true,json:async()=>data};
      };
      let replay,shown;
      function refresh(){
        const graph=replay.graph()||{nodes:live.map(name=>({name,running:true}))};
        if(!replay.active())replay.project(graph);
        shown=graph.nodes.map(a=>a.name).sort();
      }
      try{
        replay=mount({panel,svg:panel.querySelector('svg'),local:()=>agents,sim,refresh,
          record:(_,opts)=>opts,clearMail(){},reduced:()=>true});
        await new Promise(resolve=>setTimeout(resolve,0));
        const play=panel.querySelector('[aria-label=Replay]');
        if(failure){
          await play.onclick();
          if(replay.active()||play.disabled||play.ariaLabel!=='Replay')return {cachedFailure:true};
        }
        await play.onclick();play.click();
        const track=panel.querySelector('.pr-track');
        const seek=v=>{track.value=v;track.oninput();return shown;};
        const during=seek(250000).length;
        const estimated=seek(300000).length;
        const after=seek(600000).length;
        live.splice(1,1,'NewArrival');
        const final=seek(1000000);
        const rewind=seek(250000).length;
        return {during,estimated,after,final,live:live.sort(),rewind,requests:requests.length};
      }finally{window.fetch=original;replay?.dispose();panel.remove();}
    })(""" + f"{local_count},{other_count},{retired_count},{failure})")
    assert not result.get("cachedFailure")
    assert result["during"] == result["rewind"] == local_count + other_count
    assert result["estimated"] == local_count + retired_count
    assert result["after"] == local_count + 1  # Peer arrived at t=65.
    assert result["final"] == result["live"]
    assert result["requests"] == 3 + failure


def test_activity_peak_controls_stay_on_one_line_and_reuse_loaded_history(tour_browser):
    _, evaluate = tour_browser
    result = evaluate(r"""(async()=>{
      const {mount}=await import('./planetarium_replay.js');
      const panel=document.createElement('section');
      panel.className='planetarium-panel';
      panel.style.cssText='width:360px!important;height:620px;position:fixed;inset:0;z-index:9999';
      panel.innerHTML='<div class="planetarium-head"><span>Planetarium</span><button class="lineage-close"></button></div><svg style="flex:1"></svg>';
      document.body.append(panel);
      const agents=[{name:'Arc',running:true},{name:'Leaf',running:true}];
      const original=window.fetch,calls=[];
      window.fetch=async url=>{
        if(!String(url).startsWith('/telemetry/'))return original(url);
        calls.push(url);
        return {ok:true,json:async()=>url.endsWith('peer-snapshot')?{agents}:{
          ok:true,range:{start_ts:5,end_ts:105},agents:{Arc:{inception_ts:1},Leaf:{inception_ts:2}},
          events:Array.from({length:320},(_,i)=>({
            kind:'mail_sent',sender:'Arc',recipient:'Leaf',subject:'Message '+i,ts:30
          }))
        }};
      };
      const replay=mount({panel,svg:panel.querySelector('svg'),local:()=>agents,sim:{gmap:new Map()},
        refresh(){},record:(_,opts)=>opts,clearMail(){},reduced:()=>true});
      const find=s=>panel.querySelector(s);
      const click=name=>find('[aria-label="'+name+'"]').click();
      try{
        const css=[...document.querySelectorAll('link')].find(l=>l.href.endsWith('planetarium_replay.css'));
        if(!css.sheet)await new Promise(resolve=>css.onload=resolve);
        await find('[aria-label=Replay]').onclick();
        click('Pause');
        const track=find('.pr-track');
        track.value=250001;track.oninput();
        const bounds=()=>['.pr-axis','.pr-needle'].map(s=>{
          const r=find(s).getBoundingClientRect();return [r.left,r.top,r.width];
        });
        const before=bounds();
        track.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',bubbles:true}));
        const details=!find('.pr-peak').hidden && panel.querySelectorAll('.pr-event').length;
        const below=!!find('.pr-below');
        const after=bounds(),position=track.value;
        replay.dismiss();
        click('Playback speed');click('Play at 60×');
        const rate=find('.pr-multiplier').textContent;
        click('Graph and replay settings');
        const visible=!find('.pr-tools').hidden;
        click('Group only');replay.dismiss();
        const rect=s=>find(s).getBoundingClientRect();
        const aligned=Math.abs(rect('.pr-line button').left-rect('.planetarium-head span').left)<1 &&
          Math.abs(rect('[aria-label="Playback speed"]').right-rect('.lineage-close').right)<1;
        return {details,below,before,after,position,rate,visible,aligned,bars:panel.querySelectorAll('.pr-wave i').length,
          line:rect('.pr-line').height,inputs:panel.querySelectorAll('input[type=range]').length,
          calls:calls.length,closed:find('.pr-peak').hidden&&find('.pr-tools').hidden};
      }finally{window.fetch=original;replay.dispose();panel.remove();}
    })()""")
    assert result["details"] == 320
    assert result["below"] and result["before"] == result["after"]
    assert result["position"] == "250001"
    assert result["rate"] == "60×"
    assert result["visible"] and result["closed"] and result["aligned"]
    assert 1 < result["bars"] <= 240
    assert result["line"] <= 44
    assert result["inputs"] == 1
    assert result["calls"] == 2


def test_peak_avoids_portraits_detached_names_and_roles(tour_browser):
    _, evaluate = tour_browser
    result = evaluate(r"""(async()=>{
      const {mount}=await import('./planetarium_replay.js');
      const panel=document.createElement('section');
      panel.className='planetarium-panel';
      panel.style.cssText='width:1100px!important;height:650px;position:fixed;inset:0;z-index:9999';
      panel.innerHTML='<div class="planetarium-head"><button class="lineage-close"></button></div>'+
        '<svg style="flex:1;min-height:0"></svg>';
      document.body.append(panel);
      const find=s=>panel.querySelector(s);
      const svg=find('svg'),original=window.fetch,agents=[{name:'Arc',running:true}];
      window.fetch=async url=>!String(url).startsWith('/telemetry/')?original(url):{
        ok:true,json:async()=>url.endsWith('peer-snapshot')?{agents}:{
          ok:true,range:{start_ts:0,end_ts:100},name:'Arc',inception_ts:1,
          events:[{kind:'ask_start',ts:25,agent:'Arc'}]
        }
      };
      const replay=mount({panel,svg,local:()=>agents,sim:{gmap:new Map()},
        refresh(){},clearMail(){},reduced:()=>true});
      try{
        const css=[...document.querySelectorAll('link')].find(l=>l.href.endsWith('planetarium_replay.css'));
        if(!css.sheet)await new Promise(resolve=>css.onload=resolve);
        await find('[aria-label=Replay]').onclick();
        find('[aria-label=Pause]').click();
        const track=find('.pr-track'),peak=find('.pr-peak');
        const show=()=>{
          track.value=250000;track.oninput();
          track.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',bubbles:true}));
          return peak.classList.contains('pr-below')?'below':peak.offsetLeft===0?'left':'right';
        };
        const positions=[show()];
        const y=svg.clientHeight-75;
        for(const attr of ['data-telemetry-node="Arc"','data-label-for="Arc"','class="annot-lab"']){
          svg.innerHTML='<rect '+attr+' x="90" y="'+y+'" width="90" height="20"/>';
          positions.push(show());
        }
        svg.insertAdjacentHTML('beforeend','<rect data-label-for="Leaf" x="980" y="'+y+'" width="70" height="20"/>');
        positions.push(show());
        return positions;
      }finally{replay.dispose();window.fetch=original;panel.remove();}
    })()""")
    assert result == ["left", "right", "right", "right", "below"]


@pytest.mark.skipif(not shutil.which("node"), reason="requires Node")
def test_node_actions_jump_unless_viewing_history():
    view = (Path(__file__).parents[1] / "orrery_view.js").read_text()
    activate = view[view.index("function activateTelemetryNode("):view.index("function syncTelemetryDragFocus(")]
    bind = view[view.index("function bindTelemetryNodeActions("):view.index("function telemetryNodeSelected(")]
    subprocess.run(["node", "--input-type=module", "-"], check=True, text=True, input=activate + bind + """
import assert from 'node:assert/strict';
const calls=[], telemetrySim={gmap:new Map([['A',{name:'A'}],['B',{name:'B',isRemote:true}]])};
const activateAgent=()=>calls.push('local'), activatePeerAgent=()=>calls.push('peer');
for(const state of ['mini','before','history','now']){
  globalThis.replay=state==='mini'?null:{active:()=>state==='history',select:()=>calls.push('select')};
  for(const name of ['A','B']){
    const events={};
    bindTelemetryNodeActions({addEventListener:(k,f)=>events[k]=f},name);
    events.click({stopPropagation(){}});
    events.keydown({key:'Enter',preventDefault(){}});
    const expected=state==='history'?'select':name==='A'?'local':'peer';
    assert.deepEqual(calls.splice(0),[expected,expected],state);
  }
}
""")


@pytest.mark.skipif(not shutil.which("node"), reason="requires Node")
@pytest.mark.parametrize('action', ['pause', 'hide'])
def test_stopping_replay_discards_flights_and_backlog(action):
    source = (Path(__file__).parents[1] / "planetarium_replay.js").read_text()
    controls = source[source.index("  function stop()"):source.index("  function apply(")]
    start = source[source.index("  async function start()"):source.index("  window.addEventListener('keydown'")]
    hide = source[source.index("  document.addEventListener('visibilitychange'"):source.index("  read();")]
    subprocess.run(["node", "--input-type=module", "-", action], check=True, text=True,
                   input="""const signal={}, document={hidden:true,addEventListener(_,fn){this.hide=fn}};
""" + controls + start + hide + """
import assert from 'node:assert/strict';
function cancelAnimationFrame(){}
function hidePanels(){}
function paint(){}
let intent=0,frame=1,loading=null,held=false,run={atNow:false},clears=0;
const hold=2000, flights=[], clearMail=()=>clears++;
function deliver(){return new Promise(resolve=>flights.push(resolve));}
pending.push(...Array(40).fill({}));
drain();
assert.equal(flights.length,6);
if(process.argv[2]==='pause')await start();
else document.hide();
flights.slice().forEach(resolve=>resolve());
await Promise.resolve();
assert.equal(flights.length,6);
assert.equal(pending.length,0);
assert.equal(clears,1);
run.atNow=true;
document.hide();
run=null;
document.hide();
assert.equal(clears,1);
""")


def test_changing_selection_aborts_history_only(tour_browser):
    _, evaluate = tour_browser
    assert evaluate(r"""(async()=>{
      const {mount}=await import('./planetarium_replay.js');
      const panel=document.createElement('section');
      panel.innerHTML='<div class="planetarium-head"><button class="lineage-close"></button></div><svg></svg>';
      document.body.append(panel);
      const original=window.fetch, signals=[], agent={name:'Arc',running:true};
      let replay;
      try{
        window.fetch=(url,options)=>{
          if(url!=='/telemetry/peer-snapshot'&&!String(url).startsWith('/telemetry/agent-history?'))
            return original(url,options);
          const {signal}=options;
          signals.push(signal);
          return new Promise((_,reject)=>signal.addEventListener('abort',()=>reject(signal.reason)));
        };
        replay=mount({panel,svg:panel.querySelector('svg'),local:()=>[agent],sim:{gmap:new Map()},refresh(){}});
        const play=panel.querySelector('[aria-label=Replay]');
        const loading=play.onclick();
        replay.select(agent);
        if(!signals[1]?.aborted)return false;
        await loading;
        return !signals[0].aborted&&!play.disabled&&!replay.active();
      }finally{window.fetch=original;replay?.dispose();panel.remove();}
    })()""")
