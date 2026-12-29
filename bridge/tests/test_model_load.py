"""The Working row and the New agent list while a Local server loads a model."""
import hashlib
import json
from pathlib import Path

import pytest

from test_conversation_inline_images import message, prepare
from test_conversation_review_regressions import cockpit

BRIDGE = Path(__file__).resolve().parents[1]
LINE = "(()=>{const r=document.querySelector('.conversation-activity');return [r.querySelector('.conversation-activity-label').textContent,r.querySelector('.load-orbit')?.dataset.orbit||null,!!r.querySelector('.conversation-activity-time').textContent]})()"


def test_the_phone_and_the_cockpit_draw_with_the_same_file():
    """tests/test_model_loading.py in ORRERY Telemetry pins the same digest: change both together."""
    assert hashlib.sha256((BRIDGE / 'model_load.js').read_bytes()).hexdigest() == '17e3935f413c00ec391074189477da31140a7b385c4e3a4dd2dbe817c1148220'


def ready(cockpit, answers):
    js, wait, client = prepare(cockpit, [message('q', 'Compare the two runs.') | dict(role='user')])
    js("""window.loadAsks=[];window.loadAnswers=%s;(()=>{const f=window.fetch,t=window.setTimeout;
      window.setTimeout=(g,ms,...a)=>t(g,ms===5000?60:ms,...a);
      window.fetch=(u,...a)=>{if(!String(u).startsWith('/telemetry/model-load'))return f(u,...a);
        loadAsks.push(String(u));const v=loadAnswers.length>1?loadAnswers.shift():loadAnswers[0];
        return Promise.resolve(new Response(JSON.stringify(v||{}),{status:v?200:404}))}})();
      window.work=(program,act_state='work',extra={})=>{currentAgents[0]={...currentAgents[0],provider:'shop',locality:'local',program,running:true,act_state,...extra};document.dispatchEvent(new Event('oc:agents'))}""" % json.dumps(answers))
    return js, wait, client


def load(phase, elapsed=30, estimate=None, **fields):
    return dict(supported=True, load=dict(phase=phase, model='Harbor 27B', elapsed=elapsed, estimate=estimate, **fields))


def test_the_working_row_follows_one_load(cockpit):
    js, wait, client = ready(cockpit, [load('loading', 30, 50)])
    js("work('dsh')")
    wait(LINE + "[1]==='known'")
    assert js(LINE) == ['Loading Harbor 27B', 'known', True]
    offset = js("parseFloat(getComputedStyle(document.querySelector('.load-orbit .trail')).strokeDashoffset)")
    assert 40 < offset < 50   # 86 % of the lap at the estimate: 30 of 50 seconds leaves about 48
    js("loadAnswers=[%s]" % json.dumps(load('loading', 400, 50)))
    wait(LINE + "[0]==='Still loading'")
    # The lap keeps a gap for as long as the server has not said ready.
    assert 5.9 < js("parseFloat(getComputedStyle(document.querySelector('.load-orbit .trail')).strokeDashoffset)") < 7
    js("loadAnswers=[%s]" % json.dumps(load('ready', 95)))
    wait(LINE + "[1]==='ready'")
    assert js(LINE)[0] == 'Loaded, working'
    asks = js("loadAsks.length")
    js("work('dsh')")
    assert js("new Promise(r=>setTimeout(()=>r(loadAsks.length),400))") == asks
    js("work('dsh','wait')")
    wait("!document.querySelector('.load-orbit')")
    assert js("document.querySelector('.conversation-activity-label').textContent") == 'Idle'


@pytest.mark.parametrize("program", ["dsh", "hermes"])
def test_working_light_tracks_the_local_model_label(cockpit, program):
    js, wait, client = ready(cockpit, [load('loading', 30, 50)])
    client.call('Emulation.setDeviceMetricsOverride', width=1440, height=900, deviceScaleFactor=2, mobile=False)
    wait("matchMedia('(min-resolution:2dppx)').matches")
    js(f"work('{program}')")
    labels = ['Loading Harbor 27B', 'Still loading', 'Loaded, working']
    copies = []
    for label, answer in zip(labels, [None, load('loading', 400, 50), load('ready', 95)]):
        if answer:
            js("loadAnswers=[%s]" % json.dumps(answer))
        wait(LINE + "[0]===" + json.dumps(label))
        copies.append(js("""(()=>{const copy=document.querySelector('.conversation-activity-label .working-band>span');
            return copy.getClientRects().length && getComputedStyle(copy,'::before').content})()"""))
    assert copies == [json.dumps(label) for label in labels]


def test_working_light_ellipsizes_the_same_model_name_as_the_label(cockpit):
    answer = load('loading', 30, 50)
    answer['load']['model'] = 'Harbor 27B Extended Context Workshop Example Model With A Long Name'
    js, wait, client = ready(cockpit, [answer])
    client.call('Emulation.setDeviceMetricsOverride', width=1441, height=900, deviceScaleFactor=2, mobile=False)
    wait("matchMedia('(min-resolution:2dppx)').matches")
    js("work('dsh')")
    wait(LINE + "[0].startsWith('Loading Harbor')")
    for width in (112, 157, 480):
        sizes = js("""(()=>{
          const label=document.querySelector('.conversation-activity-label'),box=label.parentElement;
          box.style.flex='0 0 WIDTHpx';
          const copy=label.querySelector('.working-band>span');
          return [label,copy].map(node=>{
            const r=node.getBoundingClientRect(),style=getComputedStyle(node);
            return [r.width,r.left-box.getBoundingClientRect().left,style.overflowX,style.textOverflow,
                    node.scrollWidth>node.clientWidth]});
        })()""".replace('WIDTH', str(width)))
        for actual, offset, overflow, end, clipped in sizes:
            assert abs(actual - width) < .5 and abs(offset) < .5, sizes
            assert (overflow, end, clipped) == ('hidden', 'ellipsis', width < 480), sizes


def test_a_model_switch_is_the_only_progress_shown(cockpit):
    js, wait, client = ready(cockpit, [load('loading', 30, 50)])
    js("work('dsh')")
    wait(LINE + "[1]==='known'")
    js("permissionRestarts.set(currentAgents[0].name,{held:true,attached:false});loadAsks=[];work('dsh')")
    wait("!document.querySelector('.load-orbit')")
    assert js("new Promise(r=>setTimeout(()=>r(loadAsks.length),400))") == 0


def test_a_first_load_shows_no_amount_and_an_unseen_start_no_time(cockpit):
    js, wait, client = ready(cockpit, [load('loading', None)])
    client.call('Emulation.setEmulatedMedia', features=[dict(name='prefers-reduced-motion', value='reduce')])
    js("work('hermes')")
    wait(LINE + "[1]==='unknown'")
    assert js(LINE) == ['Loading Harbor 27B', 'unknown', False]
    assert js("getComputedStyle(document.querySelector('.load-orbit .trail')).display") == 'none'
    assert js("getComputedStyle(document.querySelector('.load-orbit .star')).animationName") == 'none'


def test_other_agents_and_older_dashboards_keep_working(cockpit):
    js, wait, client = ready(cockpit, [None])
    js("work('claude-code')")
    wait(LINE + "[0]==='Working'")
    js("work('dsh','work',{isRemote:true})")
    js("work('dsh','work',{isRemote:false,provider:'opencode-go',locality:'cloud'})")
    js("work('hermes','work',{provider:'deepseek',locality:'cloud'})")
    assert js("loadAsks.length") == 0
    js("work('dsh','work',{isRemote:false})")
    wait("loadAsks.length===1")
    assert js("new Promise(r=>setTimeout(()=>r(loadAsks.length),400))") == 1
    assert js(LINE) == ['Working', None, False]


def test_questions_stop_without_a_load_and_when_the_row_is_hidden(cockpit):
    js, wait, client = ready(cockpit, [dict(supported=True, load=None)])
    js("work('dsh')")
    wait("loadAsks.length===12")
    assert js("new Promise(r=>setTimeout(()=>r(loadAsks.length),400))") == 12
    js("work('dsh','wait');loadAsks=[];loadAnswers=[%s];work('dsh')" % json.dumps(load('loading', 30, 50)))
    wait(LINE + "[1]==='known'")
    js("Object.defineProperty(document,'hidden',{configurable:true,get:()=>true});loadAsks=[]")
    assert js("new Promise(r=>setTimeout(()=>r(loadAsks.length),400))") == 0


def open_list(js, wait, rows):
    harness = [dict(id='dsh', label='dsh', available=True, default=True)]
    local = [dict(id=i, display_name=i, url_index=0, url_key='a' * 64, model_state=s, context=64000, harnesses=harness) for i, s in rows]
    providers = [dict(id='anthropic', label='Claude', locality='cloud', models=[dict(id='sonnet', display_name='Sonnet', harnesses=harness)]),
                 dict(id='shop', label='Workshop', locality='local', dynamic_models=True, model_source='server', models=local)]
    js("""(()=>{const f=window.fetch;window.fetch=(u,...a)=>String(u).startsWith('/telemetry/spawn-catalog')?
      Promise.resolve(new Response(JSON.stringify(%s))):f(u,...a)})();openSpawnModal({task:'Compare the two runs'})""" % json.dumps(dict(
        providers=providers if rows else providers[:1],
        dirs=[dict(path='/workspace', label='Workspace')], naming=dict(adjectives=[], scientists=[], taken=[]))))
    wait("(spawnCatalog?.providers||[]).length===%d" % (2 if rows else 1))


def settled(js):
    return js("new Promise(r=>setTimeout(()=>r(loadAsks),400))")


def test_without_a_local_model_nothing_is_asked(cockpit):
    js, wait, client = ready(cockpit, [dict(loads=[])])
    js("work('claude-code','work',{provider:'anthropic',locality:null})")
    open_list(js, wait, [])
    js("toggleSpawnSheet(spawnModelSheet,spawnModelButton)")
    assert settled(js) == []


def test_the_list_marks_loading_and_not_loaded_only_while_it_is_shown(cockpit):
    js, wait, client = ready(cockpit, [dict(loads=[dict(provider='shop', url_index=0, id='harbor', phase='loading', elapsed=20, estimate=50)])])
    open_list(js, wait, [('juniper', 'loaded'), ('harbor', 'unloaded'), ('sable', 'unloaded')])
    js("selFamily='anthropic';renderProviderTabs();toggleSpawnSheet(spawnModelSheet,spawnModelButton)")
    assert settled(js) == []                                      # Local exists, and another list is open
    js("selFamily='local';renderProviderTabs()")
    wait("!!document.querySelector('#modelChoices .load-orbit')")
    states = "[...document.querySelectorAll('#modelChoices .model-choice')].map(r=>r.querySelector('.model-load-state')?.textContent||'')"
    assert js(states) == ['', 'Loading', 'Not loaded']
    js("loadAnswers=[{loads:[]}]")                                # an open list lets go of Loading
    wait("!document.querySelector('#modelChoices .load-orbit')")
    assert js(states) == ['', '', 'Not loaded']
    js("loadAsks=[]")
    assert settled(js) == []
