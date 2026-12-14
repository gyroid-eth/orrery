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
      window.fetch=async url=>{
        if(!String(url).startsWith('/telemetry/'))return original(url);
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
