"""Current agent activity stays at the tail without moving a reader's text."""
import json
import time

import pytest
from test_reader_tool_fold import cockpit, prepare, event
from test_conversation_review_regressions import wait_reading_layout


def set_activity(js, state, elapsed=None, running=True):
    js('Object.assign(currentAgents.find(a=>a.name==="ReviewFixture"),'+json.dumps(dict(act_state=state, work_disp=elapsed, running=running))+');document.dispatchEvent(new Event("oc:agents"))')


def high_resolution(js, client):
    if js("devicePixelRatio < 2"):
        width, height = js("[innerWidth,innerHeight]")
        # Changing only the scale can leave Chromium using the previous media rules.
        client.call('Emulation.setDeviceMetricsOverride', width=width+1, height=height, deviceScaleFactor=2, mobile=False)
        js("new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(done)))")
    assert js("matchMedia('screen and (min-resolution:2dppx)').matches")


def test_reader_display_activity_keeps_raw_state(cockpit):
    js, _, _ = opened(cockpit)
    js("currentAgents.find(a=>a.name==='ReviewFixture').act_disp='work'")
    set_activity(js, 'wait', '12s')
    assert js("reader.querySelector('.conversation-activity-label').textContent") == 'Working'
    assert js("currentAgents.find(a=>a.name==='ReviewFixture').act_state") == 'wait'
    js("delete currentAgents.find(a=>a.name==='ReviewFixture').act_disp")
    set_activity(js, 'wait')
    assert js("reader.querySelector('.conversation-activity-label').textContent") == 'Idle'


def opened(cockpit, theme='dark', layout='desktop'):
    rows=[event('activity-text'+str(i), text='Generated reader line '+str(i)+'.\nAnother line to keep reading.') for i in range(40)]
    js,wait,client=prepare(cockpit,theme,layout,rows)
    assert js('reader.querySelector(".conversation-activity")!==null')
    return js,wait,client


@pytest.mark.parametrize('theme',['dark','light'])
@pytest.mark.parametrize('state,elapsed,running,label',[
    ('work','2m05s',True,'Working'),('work',None,True,'Working'),
    ('wait','3m',True,'Idle'),('ask','3m',True,'Waiting for you'),
    ('question',None,True,'Waiting for you'),('stalled','3m',True,'Stalled'),(None,'3m',True,None),
    ('unknown','3m',True,None),('work','3m',False,None),
])
def test_activity_uses_the_agent_state_and_only_reported_elapsed(cockpit,theme,state,elapsed,running,label):
    js,wait,client=opened(cockpit,theme)
    set_activity(js,state,elapsed,running)
    assert js('reader.querySelector(".conversation-activity").hidden') == (label is None)
    if label:
        assert js('reader.querySelector(".conversation-activity-label").textContent') == label
        value=js('reader.querySelector(".conversation-activity-time").textContent')
        assert value == ('· '+elapsed if state=='work' and elapsed else '')
        assert js('reader.querySelector(".conversation-activity-label").getAttribute("role")') == 'status'
        assert js('reader.querySelector(".conversation-activity-time").getAttribute("aria-hidden")') == 'true'
    js('Date.now=()=>1e12;document.dispatchEvent(new Event("oc:agents"))')
    assert js('reader.querySelector(".conversation-activity-time").textContent') == ('· '+elapsed if label and state=='work' and elapsed else '')


@pytest.mark.parametrize('theme',['dark','light'])
@pytest.mark.parametrize('layout',['desktop','phone','split','split-phone'])
def test_activity_changes_keep_the_same_character_and_follow_the_tail(cockpit,theme,layout):
    js,wait,client=opened(cockpit,theme,layout)
    js("window.keptActivityNode=reader.querySelector('[data-event-id=activity-text20] .conversation-text').firstChild;window.keptActivityRange=document.createRange();keptActivityRange.setStart(keptActivityNode,4);keptActivityRange.setEnd(keptActivityNode,5);window.activityTop=()=>keptActivityRange.getBoundingClientRect().top-readerScroll.getBoundingClientRect().top;readerScroll.dispatchEvent(new WheelEvent('wheel'));readerScroll.scrollTop+=activityTop()-32;readerScroll.dispatchEvent(new Event('scroll'));readerScroll.focus();packets.length=0")
    time.sleep(.08)
    before=js('activityTop()')
    reads=js('foldReads')
    for state in ['work','question','wait',None,'work']:
        set_activity(js,state,'2m')
        assert abs(js('activityTop()')-before)<=1
        assert js('document.activeElement===readerScroll')
        assert js('keptActivityNode.isConnected')
    assert js('foldReads') == reads
    for state in ['question',None,'work','wait']:
        js('readerScroll.scrollTop=1e9')
        set_activity(js,state,'3m')
        assert js('readerScroll.scrollHeight-readerScroll.clientHeight-readerScroll.scrollTop')<=1
    js('readerScroll.scrollTop=readerScroll.scrollHeight-readerScroll.clientHeight-46;readerScroll.dispatchEvent(new Event("scroll"))')
    top=js('readerScroll.scrollTop')
    set_activity(js,None)
    assert abs(js('readerScroll.scrollTop')-top)<=1
    assert js("packets.filter(p=>['input','codex-page'].includes(p.type))")==[]


@pytest.mark.parametrize('theme',['dark','light'])
def test_activity_stays_after_submissions_and_stops_motion(cockpit,theme):
    js,wait,client=opened(cockpit,theme,'split-phone')
    set_activity(js,'work','2m')
    js("document.dispatchEvent(new CustomEvent('oc:prompt-submitted',{detail:{name:'ReviewFixture',id:'generated-send',text:'Generated pending prompt',submittedAt:Date.now()}}))")
    wait("reader.querySelector('.conversation-submission')!==null")
    assert js("reader.querySelector('.conversation-pending').nextElementSibling===reader.querySelector('.conversation-activity')")
    assert js("reader.querySelector('.conversation-activity').getBoundingClientRect().right<=readerScroll.getBoundingClientRect().right")
    if js("devicePixelRatio < 2"):
        assert js("getComputedStyle(reader.querySelector('.conversation-activity-label')).animationName") == 'conversation-working-shimmer'
    high_resolution(js,client)
    # The former animation changed the painted background every frame.
    assert js("reader.getAnimations({subtree:true}).filter(a=>a.animationName?.startsWith('conversation-working')).flatMap(a=>a.effect.getKeyframes()).every(k=>Object.keys(k).every(p=>['offset','easing','composite','computedOffset','transform'].includes(p)))")
    motion=lambda key:js(f"[...reader.querySelectorAll('.conversation-activity-label .working-light span')].map(e=>getComputedStyle(e).{key})")
    assert motion('animationName') == ['conversation-working-light','conversation-working-word']
    assert js("reader.querySelector('.conversation-activity-label').textContent") == 'Working'
    # The bright copy stays exactly on the word while the band crosses it.
    drift,apart,dim=js("""(()=>{const label=reader.querySelector('.conversation-activity-label'),copy=label.querySelector('.working-band>span');
      const moves=[copy.parentNode,copy].flatMap(e=>e.getAnimations());moves.forEach(a=>a.pause());
      const off=(...times)=>{moves.forEach((a,i)=>a.currentTime=times[i]);const word=label.getBoundingClientRect(),at=copy.getBoundingClientRect();
        return [Math.max(Math.abs(word.left-at.left),Math.abs(word.top-at.top)),(at.left-word.left)/word.width]};
      const drift=Math.max(...[0,420,840,1330].map(time=>off(time,time)[0]));
      // The two movements never start over at exactly the same time.
      const apart=[off(1400,1399.99)[1],off(1399.99,1400)[1]].map(Math.abs);
      moves.forEach(a=>a.play());return [drift,Math.min(...apart),getComputedStyle(label.querySelector('.working-text')).color===getComputedStyle(label).color]})()""")
    assert drift < 0.5
    # In a frame between those two moments the copy is out of its window, and the dim word is still there.
    assert apart >= 1 and dim
    assert js("getComputedStyle(reader.querySelector('.conversation-activity-label .working-light')).overflow") == 'hidden'
    client.call('Emulation.setEmulatedMedia',features=[dict(name='prefers-reduced-motion',value='reduce')])
    assert js("getComputedStyle(reader.querySelector('.conversation-activity-label')).animationName") == 'none'
    assert js("getComputedStyle(reader.querySelector('.conversation-activity-label .working-light')).display") == 'none'
    client.call('Emulation.setEmulatedMedia',features=[])
    js("Object.defineProperty(document,'hidden',{configurable:true,get:()=>true});document.dispatchEvent(new Event('visibilitychange'))")
    assert motion('animationPlayState') == ['paused','paused']
    js("Object.defineProperty(document,'hidden',{configurable:true,get:()=>false});document.dispatchEvent(new Event('visibilitychange'));currentAgents[0].history_session_id='new-activity-binding';document.dispatchEvent(new Event('oc:agents'))")
    assert js("reader.querySelector('.conversation-submission')===null")


def test_working_light_stays_paused_if_hidden_before_animationstart(cockpit):
    js, wait, client = opened(cockpit)
    high_resolution(js, client)
    # Force creation of the animations, then hide the page before their first events.
    js("""window.row=reader.querySelector('.conversation-activity');
        window.lights=()=>row.querySelector('.conversation-activity-label').getAnimations({subtree:true});
        window.starts=0;
        row.addEventListener('animationstart',e=>{
          if(e.animationName.startsWith('conversation-working'))starts++
        },true);
        Object.assign(currentAgents.find(a=>a.name==='ReviewFixture'),{act_state:'work',running:true});
        document.dispatchEvent(new Event('oc:agents'));
        lights();
        Object.defineProperty(document,'hidden',{configurable:true,get:()=>true});
        document.dispatchEvent(new Event('visibilitychange'));""")
    js("new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(done)))")
    assert js("row.classList.contains('activity-paused') && starts===2")
    assert js("lights().map(a=>a.playState)") == ['paused','paused']
    js("delete document.hidden;document.dispatchEvent(new Event('visibilitychange'))")
    wait("lights().length===2 && lights().every(a=>a.playState==='running')")
    js("Object.defineProperty(document,'hidden',{configurable:true,get:()=>true});document.dispatchEvent(new Event('visibilitychange'))")
    assert js("lights().map(a=>a.playState)") == ['paused','paused']


def test_working_light_goes_on_from_where_it_was(cockpit):
    js,wait,client=opened(cockpit,'dark','split-phone')
    high_resolution(js,client)
    for state in ['work','wait','work']:
        set_activity(js,state,'2m')
        if state=='work':
            # Started on the page's clock, like every other light, and not at the moment the word appeared.
            wait("[...reader.querySelectorAll('.conversation-activity-label .working-light span')].flatMap(e=>e.getAnimations()).map(a=>a.startTime).join()==='0,0'")


def test_working_copy_covers_the_word_without_round(cockpit):
    js,_,client=opened(cockpit,'dark','split-phone')
    high_resolution(js,client)
    set_activity(js,'work','2m')
    widths=js("""(async()=>{
      const link=[...document.querySelectorAll('link[rel=stylesheet]')].find(e=>e.href.includes('conversation_view.css'));
      const css=await (await fetch(link.href)).text(),old=document.createElement('style');
      old.textContent=css.replaceAll('round(','unsupported(');
      link.after(old);link.disabled=true;
      const label=reader.querySelector('.conversation-activity-label');
      const result={changed:old.textContent!==css,word:label.getBoundingClientRect().width,copy:label.querySelector('.working-band>span').getBoundingClientRect().width};
      link.disabled=false;old.remove();return result;
    })()""")
    assert widths['changed'] and widths['word']>20
    assert abs(widths['copy']-widths['word'])<.5, widths


@pytest.mark.parametrize('theme',['dark','light'])
def test_question_uses_existing_alert_red_with_readable_contrast(cockpit,theme):
    js,wait,client=opened(cockpit,theme)
    set_activity(js,'question')
    colors=js("(()=>{const a=reader.querySelector('.conversation-activity'),e=document.createElement('span');e.style.color='var(--theme-status-alert,#d2685e)';reader.appendChild(e);return {actual:getComputedStyle(a).color,expected:getComputedStyle(e).color,bg:getComputedStyle(reader).backgroundColor}})()")
    assert colors['actual']==colors['expected']
    def luminance(color):
        values=[float(x)/255 for x in color[4:-1].split(',')]
        values=[x/12.92 if x<=.04045 else ((x+.055)/1.055)**2.4 for x in values]
        return sum(a*b for a,b in zip(values,[.2126,.7152,.0722]))
    low,high=sorted([luminance(colors['actual']),luminance(colors['bg'])])
    ratio=(high+.05)/(low+.05)
    print('activity contrast',theme,colors,ratio)
    assert ratio>=4.5


@pytest.mark.parametrize('theme',['dark','light'])
def test_stalled_activity_titles_the_recorded_reason(cockpit,theme):
    js,wait,client=opened(cockpit,theme)
    js('Object.assign(currentAgents.find(a=>a.name==="ReviewFixture"),'
       '{act_state:"stalled",running:true,stall_reason:"the last turn hit the output limit"});'
       'document.dispatchEvent(new Event("oc:agents"))')
    wait("Boolean(document.querySelector('.conversation-activity:not([hidden]) .conversation-activity-label'))")
    assert js("document.querySelector('.conversation-activity-label').textContent") == 'Stalled'
    assert js("document.querySelector('.conversation-activity').title") == 'the last turn hit the output limit'
    js('Object.assign(currentAgents.find(a=>a.name==="ReviewFixture"),'
       '{stall_reason:"the provider timed out waiting for output"});'
       'document.dispatchEvent(new Event("oc:agents"))')
    assert js("document.querySelector('.conversation-activity').title") == 'the provider timed out waiting for output'
    js('Object.assign(currentAgents.find(a=>a.name==="ReviewFixture"),{stall_reason:""});'
       'document.dispatchEvent(new Event("oc:agents"))')
    assert js("document.querySelector('.conversation-activity').title") == 'Stalled'


@pytest.mark.parametrize('theme',['dark','light'])
def test_roster_marks_a_running_stalled_child_only(cockpit,theme):
    import os
    from pathlib import Path
    core_path = Path(os.environ.get('ORRERY_TELEMETRY_DIR') or os.environ.get('ORRERY_TEST_TELEMETRY_ROOT') or '') / 'dashboard/network_core.js'
    if not core_path.is_file():
        pytest.skip('ORRERY_TELEMETRY_DIR/dashboard/network_core.js unavailable')
    js,wait,client=opened(cockpit,theme)
    js(core_path.read_text(encoding='utf-8'))
    wait("Boolean(window.OrreryNetworkCore?.summarizeAgentCounts)")
    js('window.setStalledTestRow=(values)=>{const src=currentAgents.find(a=>a.name==="ReviewFixture");'
       'if(src&&!liveRosterAgents.some(a=>a.name==="ReviewFixture"))liveRosterAgents.push(src);'
       'for(const list of [currentAgents,liveRosterAgents]){'
       'const a=list.find(a=>a.name==="ReviewFixture");if(a)Object.assign(a,values);}renderRoster();};'
       'setStalledTestRow({running:true,act_state:"work"})')
    before=js("Number(document.getElementById('crewWait').textContent)")
    js('setStalledTestRow({running:true,act_state:"stalled",stall_reason:"the last turn hit the output limit"})')
    wait("Number(document.getElementById('crewWait').textContent)==="+str(before+1))
    wait("Boolean(document.querySelector('.agent[data-name=ReviewFixture] .roster-stall:not([hidden])'))")
    assert js("document.querySelector('.agent[data-name=ReviewFixture] .roster-stall').textContent") == 'STALLED'
    assert js("document.querySelector('.agent[data-name=ReviewFixture]').classList.contains('stalled')")
    assert js("document.querySelector('.agent[data-name=ReviewFixture] .agent-status').getAttribute('aria-label')") == 'Stalled · the last turn hit the output limit'
    js('setStalledTestRow({running:false,act_state:"stalled"})')
    wait("document.querySelector('.agent[data-name=ReviewFixture] .roster-stall').hidden")
    assert not js("document.querySelector('.agent[data-name=ReviewFixture]').classList.contains('stalled')")
