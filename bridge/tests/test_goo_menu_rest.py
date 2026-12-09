"""The closed Goo menu rests completely still without a JS frame loop or breathing animation.

When closed and settled, `goo_menu.js` stops asking for frames and keeps the
closed pill static at scale 1. Opening, closing, a result toast or a pending
action all wake the spring loop again.
"""
import time

from test_cockpit_tour import tour_browser
from test_goo_menu import click_bubble, open_goo, wait


INSTRUMENT = """(()=>{
  if(window.__gooFrameProbe)return true;
  window.__gooFrameProbe=true;
  window.__gooFrameCount=0;
  const raf=window.requestAnimationFrame.bind(window);
  window.requestAnimationFrame=cb=>raf(t=>{
    if(cb&&cb.name==='frame')window.__gooFrameCount++;
    cb(t);
  });
  return true;
})()"""

GOO_ANIMS = """(()=>[...document.getAnimations()]
  .filter(a=>{const t=a.effect&&a.effect.target;
    return t&&t.id&&(t.id==='gooLayer'||t.id==='gooAnchor');})
  .map(a=>({target:a.effect.target.id,state:a.playState,
    infinite:a.effect.getTiming().iterations===Infinity,
    duration:a.effect.getTiming().duration})))()"""


def resting(evaluate):
    return evaluate("OrreryGoo.state().resting") is True


def test_closed_menu_rests_and_stops_its_frame_loop(tour_browser):
    _, evaluate = tour_browser
    assert wait(evaluate, "OrreryGoo.state().resting===true", timeout=5)
    evaluate(INSTRUMENT)
    before = evaluate("window.__gooFrameCount")
    time.sleep(.6)
    assert resting(evaluate)
    assert evaluate("window.__gooFrameCount") == before
    anims = evaluate(GOO_ANIMS)
    assert anims == []
    # The goo filter is still applied; the closed pill was not substituted.
    assert 'goo-filter' in evaluate(
        "getComputedStyle(document.getElementById('gooLayer')).filter")
    # The sleeping layer is static at scale 1.
    assert evaluate("document.getElementById('gooLayer').style.transform") == ''
    scale = evaluate("new DOMMatrix(getComputedStyle("
                     "document.getElementById('gooAnchor')).transform).a")
    assert abs(scale - 1) < 1e-6


def test_open_wakes_the_loop_and_close_rests_again(tour_browser):
    _, evaluate = tour_browser
    assert wait(evaluate, "OrreryGoo.state().resting===true", timeout=5)
    evaluate(INSTRUMENT)
    evaluate("OrreryGoo.open()")
    assert wait(evaluate, "window.__gooFrameCount>2", timeout=4)
    assert evaluate("OrreryGoo.state().resting") is False
    assert all(not a['infinite'] for a in evaluate(GOO_ANIMS))
    evaluate("OrreryGoo.close()")
    assert wait(evaluate, "OrreryGoo.state().resting===true", timeout=6)
    settled = evaluate("window.__gooFrameCount")
    time.sleep(.6)
    assert evaluate("window.__gooFrameCount") == settled
    assert evaluate(GOO_ANIMS) == []


def test_settled_open_menu_restarts_for_bubble_enter_leave_and_selection(tour_browser):
    _, evaluate = tour_browser
    wait_open_idle = """new Promise(resolve => {
      const before = window.__gooFrameCount;
      setTimeout(() => resolve(OrreryGoo.isOpen() && window.__gooFrameCount === before), 180);
    })"""
    assert wait(evaluate, "OrreryGoo.state().resting", timeout=5)
    evaluate(INSTRUMENT)
    evaluate("OrreryGoo.open()")
    assert wait(evaluate, "window.__gooFrameCount > 2")
    assert wait(evaluate, wait_open_idle)
    for event in ("pointerenter", "pointerleave"):
        before = evaluate("window.__gooFrameCount")
        evaluate(
            "document.querySelector('.goo-bubble[data-goo=expand]')"
            f".dispatchEvent(new PointerEvent('{event}', {{pointerType: 'mouse'}}))"
        )
        assert wait(evaluate, f"window.__gooFrameCount > {before}"), event
        assert wait(evaluate, wait_open_idle), event

    evaluate("""window.__gooExpandCount = 0;
      document.addEventListener('oc:mini-expanded', () => window.__gooExpandCount++);""")
    before = evaluate("window.__gooFrameCount")
    assert click_bubble(evaluate, "Expand graph")
    assert wait(evaluate, f"window.__gooFrameCount > {before}")
    assert wait(evaluate, "window.__gooExpandCount === 1 && OrreryGoo.state().resting", timeout=12)


def test_reduced_motion_rests_without_a_breathing_animation(tour_browser):
    client, evaluate = tour_browser
    client.call('Emulation.setEmulatedMedia', features=[
        {'name': 'prefers-reduced-motion', 'value': 'reduce'}])
    try:
        assert wait(evaluate, "matchMedia('(prefers-reduced-motion: reduce)').matches===true",
                    timeout=4)
        assert wait(evaluate, "OrreryGoo.state().resting===true")
        assert wait(evaluate, "(()=>[...document.getAnimations()].filter(a=>{"
                             "const t=a.effect&&a.effect.target;return t&&t.id&&"
                             "(t.id==='gooLayer'||t.id==='gooAnchor')}).length===0)()",
                    timeout=6)
        assert evaluate(GOO_ANIMS) == []
        scale = evaluate("new DOMMatrix(getComputedStyle("
                         "document.getElementById('gooAnchor')).transform).a")
        assert abs(scale - 1) < 1e-6
        evaluate(INSTRUMENT)
        time.sleep(.4)
        assert evaluate("window.__gooFrameCount") == 0
    finally:
        client.call('Emulation.setEmulatedMedia', features=[])


def test_action_from_rest_runs_and_returns_to_rest(tour_browser):
    """A chosen item schedules work on the JS clock; timers must keep it awake."""
    _, evaluate = tour_browser
    assert wait(evaluate, "OrreryGoo.state().resting===true", timeout=5)
    open_goo(evaluate)
    assert click_bubble(evaluate, 'Expand graph')
    assert wait(evaluate, "document.getElementById('miniGraphViewport')"
                         ".classList.contains('is-expanded')", timeout=6)
    assert wait(evaluate, "document.getElementById('gooCount').textContent==='1'", timeout=6)
    assert wait(evaluate, "OrreryGoo.state().resting===true", timeout=20)
    assert evaluate("OrreryGoo.state().active") == 1
