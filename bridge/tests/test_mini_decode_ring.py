"""Decode throughput shapes the Mini Graph and Planetarium working rings."""
import json
import time

import pytest

from test_cockpit_tour import tour_browser

AGENTS = [
    {"name": "Fast", "category": "agent", "running": True, "act_state": "work",
     "decode_active": True, "decode_tps": 60, "provider": "openai", "model": "sol"},
    {"name": "Slow", "category": "agent", "running": True, "act_state": "work",
     "decode_active": True, "decode_tps": 5, "provider": "openai", "model": "sol"},
    {"name": "Default", "category": "agent", "running": True, "act_state": "work",
     "provider": "openai", "model": "sol"},
    {"name": "Inactive", "category": "agent", "running": True, "act_state": "work",
     "decode_active": False, "decode_tps": 60, "provider": "openai", "model": "sol"},
    {"name": "Idle", "category": "agent", "running": True, "act_state": "wait",
     "decode_active": True, "decode_tps": 60, "provider": "openai", "model": "sol"},
]

RING_STYLE = """
const read=name=>{
  const group=document.querySelector('#orrery [data-agent="'+name+'"]');
  const ring=group&&group.querySelector('.mini-motion-ring');
  if(!ring)return null;
  const cs=getComputedStyle(ring);
  return {className:group.getAttribute('class'),
    decode:group.hasAttribute('data-decode-active'),
    spin:group.style.getPropertyValue('--decode-spin').trim(),
    weight:group.style.getPropertyValue('--decode-ring-weight').trim(),
    glow:group.style.getPropertyValue('--decode-glow').trim(),
    duration:parseFloat(cs.animationDuration),
    stroke:parseFloat(cs.strokeWidth),
    animation:cs.animationName,
    filter:cs.filter,
    opacity:parseFloat(cs.opacity)};
};
"""


@pytest.fixture
def decode_browser(tour_browser):
    client, evaluate = tour_browser
    for _ in range(100):
        if evaluate(
                "Boolean(window.OrreryRail&&document.querySelector('#mail .mailview-list'))"):
            break
        time.sleep(.02)
    else:
        pytest.fail('mini graph and mail view did not mount')
    client.call('Emulation.setEmulatedMedia', features=[
        {'name': 'prefers-reduced-motion', 'value': 'no-preference'}])
    evaluate("""(()=>{
      document.querySelectorAll('.flight-close').forEach(e=>e.click());
      localStorage.setItem('oc-mini-mail-graph','1');
      document.dispatchEvent(new CustomEvent('oc:prefs-changed',{detail:{keys:['oc-mini-mail-graph']}}));
      setMiniViewMode('orrery');
      currentAgents=%s.map(agent=>({...agent}));
      OC.lineageParent.clear();
      ['Slow','Default','Inactive','Idle'].forEach(name=>OC.lineageParent.set(name,'Fast'));
      document.dispatchEvent(new CustomEvent('oc:agents',{detail:{agents:currentAgents}}));
      return true;
    })()""" % json.dumps(AGENTS))
    yield client, evaluate


def test_decode_throughput_shapes_the_mini_motion_ring(decode_browser):
    _, evaluate = decode_browser
    rings = evaluate("""(()=>{%s
      return {Fast:read('Fast'),Slow:read('Slow'),Default:read('Default'),Inactive:read('Inactive')};
    })()""" % RING_STYLE)
    fast, slow, default, inactive = (rings[name] for name in ('Fast', 'Slow', 'Default', 'Inactive'))

    assert fast['decode'] and fast['spin'] and fast['weight'] and fast['glow']
    assert fast['filter'].startswith('drop-shadow')
    assert fast['duration'] < slow['duration']
    assert fast['stroke'] > slow['stroke']
    assert abs(fast['stroke'] - 2.8) < .01
    assert abs(slow['stroke'] - .9) < .01

    for idle in (default, inactive):
        assert not idle['decode']
        assert idle['spin'] == idle['weight'] == idle['glow'] == ''
        assert abs(idle['duration'] - 1.5) < .01
        assert abs(idle['stroke'] - 1.6) < .01


def test_idle_agent_with_stale_decode_does_not_spin(decode_browser):
    _, evaluate = decode_browser
    ring = evaluate("""(()=>{%s
      return read('Idle');
    })()""" % RING_STYLE)

    assert 'is-working' not in ring['className']
    assert ring['opacity'] == 0
    assert ring['animation'] == 'none'


def test_rebuild_keeps_the_decode_ring_animating(decode_browser):
    _, evaluate = decode_browser
    before = evaluate("""(()=>{%s
      const ring=document.querySelector('#orrery [data-agent="Fast"] .mini-motion-ring');
      return {duration:parseFloat(getComputedStyle(ring).animationDuration)};
    })()""" % RING_STYLE)
    evaluate("""(()=>{
      currentAgents=currentAgents.map(agent=>agent.name==='Fast'
        ?{...agent,decode_tps:20}:agent);
      document.dispatchEvent(new CustomEvent('oc:agents',{detail:{agents:currentAgents}}));
      return true;
    })()""")
    after = evaluate("""(async()=>{
      const ring=document.querySelector('#orrery [data-agent="Fast"] .mini-motion-ring');
      const animation=ring.getAnimations()[0];
      const start=animation&&animation.currentTime;
      const now=performance.now();
      const cs=getComputedStyle(ring);
      const beforeTransform=cs.transform;
      const delay=parseFloat(cs.animationDelay)*1000;
      await new Promise(resolve=>setTimeout(resolve,80));
      return {duration:parseFloat(cs.animationDuration),start,now,delay,
        end:animation&&animation.currentTime,transform:beforeTransform,
        afterTransform:getComputedStyle(ring).transform,
        spinning:Boolean(animation)&&animation.playState==='running'};
    })()""")

    assert after['duration'] != before['duration']
    assert after['spinning']
    assert after['start'] is not None and after['end'] > after['start']
    # renderMini rebuilds the SVG and supplies a negative animation-delay, so
    # the new ring starts at the document's phase instead of jumping to 0deg.
    # Do not bound the delay itself: it is -performance.now(), which is only
    # relative to whenever this page loaded.
    assert after['delay'] < 0, after
    assert abs(-after['delay'] - after['now']) < 2000, after
    assert after['transform'] != 'none'
    assert after['afterTransform'] != after['transform'], after


def test_reduced_motion_stops_the_ring_but_keeps_its_weight(decode_browser):
    client, evaluate = decode_browser
    client.call('Emulation.setEmulatedMedia', features=[
        {'name': 'prefers-reduced-motion', 'value': 'reduce'}])
    try:
        rings = evaluate("""(()=>{%s
          return {Fast:read('Fast'),Default:read('Default')};
        })()""" % RING_STYLE)
    finally:
        client.call('Emulation.setEmulatedMedia', features=[
            {'name': 'prefers-reduced-motion', 'value': 'no-preference'}])

    assert rings['Fast']['animation'] == 'none'
    assert rings['Fast']['filter'] == 'none'
    assert abs(rings['Fast']['stroke'] - 2.8) < .01
    assert abs(rings['Default']['stroke'] - 1.6) < .01


def test_planetarium_ring_uses_the_same_decode_values(decode_browser):
    _, evaluate = decode_browser
    evaluate('OrreryRail.openPlanetarium()')
    try:
        rings = evaluate("""(()=>{
          const read=name=>{
            const group=document.querySelector('.planetarium-svg [data-agent="'+name+'"]');
            const ring=group&&group.querySelector('.planet-motion-ring');
            if(!ring)return null;
            const cs=getComputedStyle(ring);
            return {duration:parseFloat(cs.animationDuration),
              stroke:parseFloat(cs.strokeWidth),animation:cs.animationName};
          };
          return {Fast:read('Fast'),Slow:read('Slow'),Default:read('Default')};
        })()""")
    finally:
        evaluate('OrreryRail.closePlanetarium()')

    assert rings['Fast']['duration'] < rings['Slow']['duration']
    assert rings['Fast']['stroke'] > rings['Slow']['stroke']
    assert abs(rings['Fast']['stroke'] - 3.5) < .01
    assert abs(rings['Slow']['stroke'] - 1.125) < .01
    assert abs(rings['Default']['stroke'] - 2.0) < .01
    assert abs(rings['Default']['duration'] - 1.5) < .01
