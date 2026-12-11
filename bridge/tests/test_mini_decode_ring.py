"""Decode throughput drives working rings across the cockpit."""
import json
import time

import pytest

from test_cockpit_tour import tour_browser
from test_goo_menu import click_bubble, open_goo, wait

AGENTS = [
    {"name": "T16", "category": "agent", "running": True, "act_state": "work",
     "decode_active": True, "decode_tps": 16, "provider": "openai", "model": "sol"},
    {"name": "T100", "category": "agent", "running": True, "act_state": "work",
     "decode_active": True, "decode_tps": 100, "provider": "openai", "model": "sol"},
    {"name": "T800", "category": "agent", "running": True, "act_state": "work",
     "decode_active": True, "decode_tps": 800, "provider": "openai", "model": "sol"},
    {"name": "T4", "category": "agent", "running": True, "act_state": "work",
     "decode_active": True, "decode_tps": 4, "provider": "openai", "model": "sol"},
    {"name": "T1024", "category": "agent", "running": True, "act_state": "work",
     "decode_active": True, "decode_tps": 1024, "provider": "openai", "model": "sol"},
    {"name": "Default", "category": "agent", "running": True, "act_state": "work",
     "provider": "openai", "model": "sol"},
    {"name": "RequestCodex", "category": "agent", "running": True, "act_state": "work",
     "decode_active": False, "decode_tps": 800, "decode_source": "request",
     "harness_kind": "codex", "provider": "openai", "model": "sol"},
    {"name": "RequestClaude", "category": "agent", "running": True, "act_state": "work",
     "decode_active": False, "decode_tps": 100, "decode_source": "request",
     "harness_kind": "claude", "provider": "anthropic", "model": "sonnet"},
    {"name": "Idle", "category": "agent", "running": True, "act_state": "wait",
     "decode_active": True, "decode_tps": 800, "provider": "openai", "model": "sol"},
]

GRAPH_RING_STYLE = """
const read=(name,surface='#orrery')=>{
  const group=document.querySelector(surface+' [data-agent="'+name+'"]');
  const ring=group.querySelector('.orrery-motion-ring');
  const staticRing=group.querySelector('.mini-lineage-ring,.planet-lineage-ring,.peer-agent-ring');
  const cs=getComputedStyle(ring);
  const glowCs=staticRing?getComputedStyle(staticRing):cs;
  return {className:group.getAttribute('class'),
    decode:group.hasAttribute('data-decode-rate'),
    spin:group.style.getPropertyValue('--decode-spin'),
    glow:group.style.getPropertyValue('--decode-glow'),
    duration:parseFloat(cs.animationDuration),
    stroke:parseFloat(cs.strokeWidth),
    animation:cs.animationName,
    ringFilter:cs.filter,
    filter:glowCs.filter,
    opacity:parseFloat(cs.opacity)};
};
"""

ROSTER_RING = """
const row=name=>document.querySelector('#roster .agent[data-name="'+name+'"]');
const arc=name=>row(name).querySelector('.roster-motion-ring');
const spin=name=>arc(name).getAnimations().find(animation=>animation.animationName==='spin');
const angle=name=>{
  const matrix=new DOMMatrix(getComputedStyle(arc(name)).transform);
  return Math.atan2(matrix.b,matrix.a)*180/Math.PI;
};
"""

ANIMATION_DEADLINE = """
const withAnimationDeadline=async measure=>{
  const limit=1500,deadline=performance.now()+limit;
  let timer;
  const timeout=new Promise((_,reject)=>{
    timer=setTimeout(()=>reject(new Error('Animation did not advance before the test deadline')),limit);
  });
  try{return await Promise.race([measure(deadline),timeout]);}
  finally{clearTimeout(timer);}
};
"""


def _angle_error(a, b):
    return abs((a - b + 180) % 360 - 180)


def _seed_decode_graph(evaluate):
    for _ in range(100):
        if evaluate(
                "Boolean(window.OrreryRail&&document.querySelector('#mail .mailview-list'))"):
            break
        time.sleep(.02)
    else:
        pytest.fail('mini graph and mail view did not mount')
    evaluate("""(()=>{
      document.querySelectorAll('.flight-close').forEach(e=>e.click());
      localStorage.setItem('oc-mini-mail-graph','1');
      document.dispatchEvent(new CustomEvent('oc:prefs-changed',{detail:{keys:['oc-mini-mail-graph']}}));
      setMiniViewMode('orrery');
      liveRosterAgents=%s;
      OC.lineageParent.clear();
      liveRosterAgents.slice(1).forEach(agent=>OC.lineageParent.set(agent.name,'T16'));
      renderRoster();
      return true;
    })()""" % json.dumps(AGENTS))


@pytest.fixture
def decode_browser(tour_browser):
    client, evaluate = tour_browser
    client.call('Emulation.setEmulatedMedia', features=[
        {'name': 'prefers-reduced-motion', 'value': 'no-preference'}])
    _seed_decode_graph(evaluate)
    yield client, evaluate


def test_decode_throughput_shapes_the_mini_motion_ring(decode_browser):
    _, evaluate = decode_browser
    rings = evaluate("""(()=>{%s
      return Object.fromEntries(liveRosterAgents.map(({name})=>[name,read(name)]));
    })()""" % GRAPH_RING_STYLE)
    t16, t100, t800 = (rings[name] for name in ('T16', 'T100', 'T800'))

    for ring in (t16, t100, t800):
        assert ring['decode'] and ring['spin'] and ring['glow']
    assert t16['filter'].startswith('drop-shadow')
    assert t16['ringFilter'] == 'none'
    # Higher rates clamp at the 256 tok/s end of the scale.
    assert [ring['duration'] for ring in (t16, t100, t800)] == pytest.approx(
        [323 / .48, 143 / .48, 50 / .48], rel=1e-5)
    assert [ring['glow'] for ring in (t16, t100, t800)] == ['0.140', '0.272', '0.340']
    assert rings['T4']['duration'] == pytest.approx(460 / .48, rel=1e-5)
    assert rings['T1024']['duration'] == pytest.approx(50 / .48, rel=1e-5)
    assert rings['RequestCodex'] == t800
    assert rings['RequestClaude'] == t100
    assert all(ring['stroke'] == 1.6 for ring in rings.values())
    assert all(ring['opacity'] == .9 for name, ring in rings.items() if name != 'Idle')

    fallback = rings['Default']
    assert not fallback['decode']
    assert fallback['spin'] == fallback['glow'] == ''
    assert fallback['duration'] == pytest.approx(280 / .48, rel=1e-5)


def test_working_ring_settings_update_and_persist_through_the_gear(decode_browser):
    client, evaluate = decode_browser
    open_goo(evaluate)
    assert click_bubble(evaluate, 'Graph settings')
    assert wait(evaluate, "document.getElementById('miniGraphAppearance').matches(':popover-open')")

    controls = """[...document.querySelectorAll('#miniGraphAppearance [data-appearance^="workingRing"]')]
      .map(input=>[input.labels[0].textContent,input.valueAsNumber,input.getAttribute('aria-valuetext'),
        input.nextElementSibling.value])"""
    assert evaluate(controls) == [
        ['Working ring speed', 48, '48 %', '48 %'],
        ['Working ring opacity', 90, '90 %', '90 %'],
        ['Working ring stroke width', 1.6, '1.6 px', '1.6 px'],
    ]
    evaluate("""(()=>{
      window.ringAgentBeforeSettings=document.querySelector('#orrery [data-agent="Default"]');
      for(const [field,value] of [['workingRingOpacity',30],['workingRingWidth',3.2]]){
        const input=document.getElementById('miniAppearance-'+field);
        input.value=value;
        input.dispatchEvent(new Event('input',{bubbles:true}));
      }
      document.getElementById('miniAppearance-workingRingSpeed').focus();
    })()""")

    for key, code, value, play_state in [('Home', 36, 0, 'paused'), ('End', 35, 200, 'running')]:
        for event in ('rawKeyDown', 'keyUp'):
            client.call('Input.dispatchKeyEvent', type=event, key=key, code=key,
                        windowsVirtualKeyCode=code)
        state = evaluate("""(()=>{
          const input=document.getElementById('miniAppearance-workingRingSpeed');
          const svg=document.getElementById('orrery');
          const ring=svg.querySelector('[data-agent="Default"] .orrery-motion-ring');
          return {active:document.activeElement.id,value:input.valueAsNumber,
            configured:svg.style.getPropertyValue('--mini-working-ring-play-state'),
            rendered:getComputedStyle(ring).animationPlayState};
        })()""")
        assert state == {
            'active': 'miniAppearance-workingRingSpeed', 'value': value,
            'configured': play_state, 'rendered': play_state,
        }, key

    styles = evaluate("""(()=>{%s
      const mini=read('Default'),measured=read('T4');
      const sameAgent=window.ringAgentBeforeSettings===document.querySelector('#orrery [data-agent="Default"]');
      OrreryRail.closeMiniAppearance();
      OrreryRail.openPlanetarium();
      const planet=read('Default','.planetarium-svg');
      OrreryRail.closePlanetarium();
      return {mini,measured,planet,sameAgent};
    })()""" % GRAPH_RING_STYLE)
    assert styles['sameAgent']
    assert [styles['mini'][key] for key in ('duration', 'opacity', 'stroke')] == [140, .3, 3.2]
    assert styles['measured']['duration'] == 230
    assert [styles['planet'][key] for key in ('duration', 'opacity', 'stroke')] == [280, .9, 2]

    evaluate('window.beforeRingReload=true')
    client.call('Page.reload', ignoreCache=True)

    def reloaded(expression):
        try:
            return evaluate(expression)
        except RuntimeError as error:
            if 'Inspected target navigated or closed' not in str(error):
                raise
            return False

    assert wait(reloaded, "!window.beforeRingReload&&Boolean(document.getElementById('miniGraphAppearance'))")
    _seed_decode_graph(evaluate)
    open_goo(evaluate)
    assert click_bubble(evaluate, 'Graph settings')
    assert wait(evaluate, "document.getElementById('miniGraphAppearance').matches(':popover-open')")
    assert [item[1] for item in evaluate(controls)] == [200, 30, 3.2]
    restored = evaluate("(()=>{%s return read('Default');})()" % GRAPH_RING_STYLE)
    assert [restored[key] for key in ('duration', 'opacity', 'stroke')] == [140, .3, 3.2]


def test_opening_graph_settings_keeps_early_slider_focus(tour_browser):
    _, evaluate = tour_browser
    assert wait(evaluate, "Boolean(document.getElementById('miniGraphAppearance'))")
    # The live rail opens on Telemetry, which has no appearance ranges.
    evaluate("OC.setMiniView('network')")
    assert wait(evaluate, "Boolean(document.querySelector('#miniAppearance-haloWidth')"
                          ".closest('.mini-appearance-range')"
                          "&&!document.querySelector('#miniAppearance-haloWidth')"
                          ".closest('.mini-appearance-range').hidden)")
    focus = evaluate("""(async()=>{
      OrreryRail.openMiniAppearance(document.getElementById('gooAnchor'));
      const initial=document.activeElement.id;
      document.getElementById('miniAppearance-workingRingSpeed').focus();
      await new Promise(requestAnimationFrame);
      return [initial,document.activeElement.id];
    })()""")
    assert focus == ['miniAppearance-haloWidth', 'miniAppearance-workingRingSpeed']


def test_working_ring_settings_normalize_saved_values(decode_browser):
    _, evaluate = decode_browser
    evaluate("""(()=>{
      const key='oc-mini-appearance-v1';
      localStorage.setItem(key,JSON.stringify({
        workingRingSpeed:-500,workingRingOpacity:500,workingRingWidth:'invalid',
      }));
      document.dispatchEvent(new CustomEvent('oc:prefs-changed',{detail:{keys:[key]}}));
    })()""")
    settings = evaluate("""(()=>{%s
      const inputs=[...document.querySelectorAll('#miniGraphAppearance [data-appearance^="workingRing"]')];
      return {values:inputs.map(input=>input.valueAsNumber),ring:read('Default'),
        playState:getComputedStyle(document.querySelector('#orrery .is-working .orrery-motion-ring')).animationPlayState};
    })()""" % GRAPH_RING_STYLE)
    assert settings['values'] == [0, 100, 1.6]
    assert settings['ring']['opacity'] == 1
    assert settings['playState'] == 'paused'
    evaluate("""(()=>{
      OrreryRail.openMiniAppearance(document.getElementById('gooAnchor'));
      document.querySelector('#miniGraphAppearance .mini-appearance-reset').click();
    })()""")
    assert evaluate("!OrreryRail.miniAppearanceChanged()")
    restored = evaluate("(()=>{%s return read('Default');})()" % GRAPH_RING_STYLE)
    assert restored['duration'] == pytest.approx(280 / .48, rel=1e-5)
    assert restored['opacity'] == .9 and restored['stroke'] == 1.6


def test_idle_agent_with_stale_decode_does_not_spin(decode_browser):
    _, evaluate = decode_browser
    ring = evaluate("""(()=>{%s
      return read('Idle');
    })()""" % GRAPH_RING_STYLE)

    assert 'is-working' not in ring['className']
    assert ring['opacity'] == 0
    assert ring['animation'] == 'none'
    assert not ring['decode'] and ring['spin'] == ring['glow'] == ''


@pytest.mark.parametrize('view', ['network', 'orrery', 'full-lineage'])
def test_rebuild_keeps_the_decode_ring_animating(decode_browser, view):
    _, evaluate = decode_browser
    if view == 'full-lineage':
        evaluate('OrreryRail.openPlanetarium()')
    else:
        evaluate(f'OC.setMiniView({json.dumps(view)})')
    surface = '.planetarium-svg' if view == 'full-lineage' else '#orrery'
    selector = json.dumps(f'{surface} [data-agent="T16"] .orrery-motion-ring')
    before = evaluate(f'parseFloat(getComputedStyle(document.querySelector({selector})).animationDuration)')
    after = evaluate("""(async()=>{%s
      currentAgents=currentAgents.map(agent=>agent.name==='T16'
        ?{...agent,decode_tps:20}:agent);
      document.dispatchEvent(new CustomEvent('oc:agents',{detail:{agents:currentAgents}}));
      const source=document.querySelector(%s);
      const host=source.closest('#miniGraphViewport,.planetarium-panel');
      const center=element=>{
        const {left,top,width,height}=element.getBoundingClientRect();
        return [left+width/2,top+height/2];
      };
      return await withAnimationDeadline(async deadline=>{
        let ring,animation;
        while(!animation&&performance.now()<deadline){
          await new Promise(requestAnimationFrame);
          if(!source.hasAttribute('data-composited-motion'))continue;
          const [x,y]=center(source);
          ring=[...host.querySelectorAll('.telemetry-ring-sprite[src]:not([hidden])')].find(sprite=>{
            const [cx,cy]=center(sprite);
            return sprite.complete&&sprite.naturalWidth>0&&Math.hypot(cx-x,cy-y)<0.5;
          });
          animation=ring?.getAnimations().find(a=>a.animationName==='orrery-spin');
        }
        if(!animation)return {spinning:false};
        await animation.ready;
        const css=getComputedStyle(ring);
        const duration=parseFloat(css.animationDuration),delay=parseFloat(css.animationDelay)*1000;
        const start=animation.currentTime,transform=getComputedStyle(ring).transform;
        let end,afterTransform;
        do{
          await new Promise(requestAnimationFrame);
          end=animation.currentTime;
          afterTransform=getComputedStyle(ring).transform;
        }while((!(end>start)||afterTransform===transform)&&performance.now()<deadline);
        return {duration,delay,start,end,transform,afterTransform,spinning:animation.playState==='running'};
      });
    })()""" % (ANIMATION_DEADLINE, selector))

    assert after['spinning'], after
    assert after['duration'] != before
    assert after['start'] is not None and after['end'] > after['start']
    # A per-agent negative delay carries the previous turn fraction forward.
    assert -after['duration'] * 10 <= after['delay'] <= 0, after
    assert after['transform'] != 'none'
    assert after['afterTransform'] != after['transform'], after


def test_reduced_motion_stops_and_clears_the_mini_ring_glow(decode_browser):
    client, evaluate = decode_browser
    client.call('Emulation.setEmulatedMedia', features=[
        {'name': 'prefers-reduced-motion', 'value': 'reduce'}])
    try:
        rings = evaluate("""(()=>{%s
          return {T800:read('T800'),Default:read('Default')};
        })()""" % GRAPH_RING_STYLE)
    finally:
        client.call('Emulation.setEmulatedMedia', features=[
            {'name': 'prefers-reduced-motion', 'value': 'no-preference'}])

    assert rings['T800']['animation'] == 'none'
    assert rings['T800']['filter'] == 'none'
    assert rings['T800']['stroke'] == rings['Default']['stroke'] == 1.6


def test_planetarium_ring_uses_the_same_decode_values(decode_browser):
    _, evaluate = decode_browser
    evaluate('OrreryRail.openPlanetarium()')
    try:
        rings = evaluate("""(()=>{%s
          return Object.fromEntries(liveRosterAgents.map(({name})=>[name,read(name,'.planetarium-svg')]));
        })()""" % GRAPH_RING_STYLE)
    finally:
        evaluate('OrreryRail.closePlanetarium()')

    assert [rings[name]['duration'] for name in ('T4', 'T16', 'T100', 'T800', 'T1024')] == [
        460, 323, 143, 50, 50]
    assert all(ring['stroke'] == 2.0 for ring in rings.values())
    assert rings['RequestCodex'] == rings['T800']
    assert rings['RequestClaude'] == rings['T100']
    assert rings['Default']['duration'] == 280
    assert rings['Idle']['animation'] == 'none'
    assert not rings['Idle']['decode']


def test_left_pane_ring_uses_fresh_working_rates_and_static_width(decode_browser):
    _, evaluate = decode_browser
    rings = evaluate("""(()=>{%s
      const read=name=>{
        const style=getComputedStyle(arc(name));
        return {width:parseFloat(style.borderTopWidth),duration:parseFloat(style.animationDuration),
          animation:style.animationName,spin:row(name).style.getPropertyValue('--decode-spin'),
          glow:row(name).style.getPropertyValue('--decode-glow')};
      };
      return Object.fromEntries(liveRosterAgents.map(({name})=>[name,read(name)]));
    })()""" % ROSTER_RING)

    assert [rings[name]['duration'] for name in ('T4', 'T16', 'T100', 'T800', 'T1024')] == [
        460, 323, 143, 50, 50]
    assert rings['RequestCodex'] == rings['T800']
    assert rings['RequestClaude'] == rings['T100']
    assert rings['Default']['duration'] == 280
    assert rings['Idle']['animation'] == 'none'
    for name in ('Default', 'Idle'):
        assert rings[name]['spin'] == rings[name]['glow'] == ''
    # Chromium snaps the computed border width to device pixels.
    assert rings['Default']['width'] > 0
    assert all(ring['width'] == rings['Default']['width']
               for name, ring in rings.items() if name != 'Idle')


def test_left_pane_ring_rate_change_keeps_angle_and_changes_velocity(decode_browser):
    _, evaluate = decode_browser
    result = evaluate("""(async()=>{%s%s
      const name='T4';
      const animation=spin(name);
      await animation.ready;
      const sample=()=>({angle:angle(name),time:document.timeline.currentTime});
      const wait=(from,period)=>withAnimationDeadline(async deadline=>{
        let elapsed;
        do{
          await new Promise(requestAnimationFrame);
          elapsed=document.timeline.currentTime-from.time;
          // A full turn can look identical to a stopped ring.
        }while((elapsed<90||Math.abs(elapsed-Math.round(elapsed/period)*period)<30)
          &&performance.now()<deadline);
      });
      const start=sample();
      await wait(start,4600);
      const slow=sample();
      animation.currentTime=animation.effect.getTiming().duration+7*4600+1150;
      const before=sample();
      liveRosterAgents=liveRosterAgents.map(agent=>agent.name===name?{...agent,decode_tps:1024}:agent);
      renderRoster();
      const after=sample();
      await wait(after,500);
      return {start,slow,before,after,fast:sample(),sameAnimation:spin(name)===animation};
    })()""" % (ROSTER_RING, ANIMATION_DEADLINE))

    assert result['sameAnimation']
    assert _angle_error(result['before']['angle'], 90) < 1
    assert _angle_error(result['after']['angle'], result['before']['angle']) < 1
    for start, end, duration in [('start', 'slow', 4600), ('after', 'fast', 500)]:
        initial, final = result[start], result[end]
        elapsed = final['time'] - initial['time']
        assert elapsed >= 30
        assert _angle_error(final['angle'], initial['angle']) > 2, result
        expected = initial['angle'] + 360 * elapsed / duration
        assert _angle_error(final['angle'], expected) < 2, result


def test_folded_parent_ring_keeps_its_angle_when_own_work_ends(decode_browser):
    _, evaluate = decode_browser
    result = evaluate("""(async()=>{%s
      const name='T16';
      const patch=fields=>{
        liveRosterAgents=liveRosterAgents.map(agent=>agent.name===name?{...agent,...fields}:agent);
        renderRoster();
      };
      row(name).querySelector('.roster-fold').click();
      patch({decode_tps:4});
      const animation=spin(name);
      await animation.ready;
      animation.currentTime=1150;
      const before=angle(name);
      patch({act_state:'wait'});
      const style=getComputedStyle(arc(name));
      const staticRingStyle=getComputedStyle(row(name).querySelector('.medal .ring'));
      return {before,after:angle(name),duration:style.animationDuration,
        sameAnimation:spin(name)===animation, working:row(name).classList.contains('working'),
        foldedWorking:row(name).hasAttribute('data-folded-working'),
        ringShadow:style.boxShadow,shadow:staticRingStyle.boxShadow};
    })()""" % ROSTER_RING)

    assert result['foldedWorking'] and not result['working']
    assert result['sameAnimation']
    assert _angle_error(result['before'], 90) < 1
    assert _angle_error(result['after'], result['before']) < 1
    assert float(result['duration'].removesuffix('s')) == 280
    assert result['shadow'] == 'none'
    assert result['ringShadow'] == 'none'


def test_left_pane_ring_pauses_and_resumes_at_the_same_angle_with_css(decode_browser):
    client, evaluate = decode_browser
    reader = ROSTER_RING + """
    const sample=()=>{
      const name='T4';
      const style=getComputedStyle(arc(name));
      const staticRingStyle=getComputedStyle(row(name).querySelector('.medal .ring'));
      return {angle:angle(name),ringShadow:style.boxShadow,shadow:staticRingStyle.boxShadow,
        playState:style.animationPlayState,time:spin(name).currentTime};
    };
    """
    evaluate("""(async()=>{%s
      await spin('T4').ready;
      spin('T4').currentTime=1250;
      return true;
    })()""" % ROSTER_RING)
    before = evaluate("""(()=>{%s return sample();})()""" % reader)
    assert before['playState'] == 'running' and before['shadow'] != 'none' and before['ringShadow'] == 'none'
    client.call('Emulation.setEmulatedMedia', features=[
        {'name': 'prefers-reduced-motion', 'value': 'reduce'}])
    try:
        # The CSS and glow change immediately. The Web Animations pause
        # finishes when the compositor reaches its next frame.
        immediate, frozen, still_frozen = evaluate("""(async()=>{%s%s
          const immediate=sample();
          return await withAnimationDeadline(async()=>{
            await spin('T4').ready;
            const frozen=sample(), start=document.timeline.currentTime;
            while(document.timeline.currentTime-start<100)
              await new Promise(requestAnimationFrame);
            return [immediate,frozen,sample()];
          });
        })()""" % (reader, ANIMATION_DEADLINE))
    finally:
        client.call('Emulation.setEmulatedMedia', features=[
            {'name': 'prefers-reduced-motion', 'value': 'no-preference'}])
    resumed, moving = evaluate("""(async()=>{%s%s
      const resumed=sample();
      return await withAnimationDeadline(async deadline=>{
        await spin('T4').ready;
        let moving;
        do{
          await new Promise(requestAnimationFrame);
          moving=sample();
        }while(!(moving.time>resumed.time)&&performance.now()<deadline);
        return [resumed,moving];
      });
    })()""" % (reader, ANIMATION_DEADLINE))

    assert immediate['playState'] == 'paused' and immediate['shadow'] == 'none'
    assert frozen == still_frozen
    assert resumed['playState'] == 'running'
    assert resumed['shadow'] == before['shadow']
    assert _angle_error(resumed['angle'], frozen['angle']) < 10
    assert moving['time'] > resumed['time'] >= frozen['time']
