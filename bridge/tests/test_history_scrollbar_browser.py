"""Native viewport scrollbar: actual pointer drags in the static cockpit.

Uses an isolated browser/profile and mock HTTP server, never tmux, a live
backend, or the on-disk history store. No wheel algorithm is replaced.
"""
import json

import pytest

from test_demo_mode_browser import CHROME, SHARED_CDP, browser, wait

pytestmark = pytest.mark.skipif(not (CHROME or SHARED_CDP), reason='no Chromium (set ORRERY_CHROME)')


@pytest.fixture
def history_browser():
    with browser() as (go, js):
        go('')
        # OrreryTour exists once its script runs; .state only after mount() on DOMContentLoaded.
        assert wait(js, "typeof createPane==='function'&&Boolean(window.OrreryTour?.state)")
        js("""OrreryTour.state.close();window.packets=[];
          window.send=m=>{packets.push(m);return true;};
          window.settle=()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)));
          window.writeHistory=async(p,data)=>{
            writePaneOutput(p,{data});await new Promise(r=>p.term.write('',r));await settle();
          };
          window.view=()=>{
            const v=p.host.querySelector('.xterm-viewport'),r=v.getBoundingClientRect();
            const b=p.term.buffer.active;
            return {x:r.right-(v.offsetWidth-v.clientWidth)/2,y:r.top,height:v.clientHeight,
              width:v.offsetWidth-v.clientWidth,top:v.scrollTop,total:v.scrollHeight,
              row:b.viewportY,base:b.baseY,reader:!!p._readerScrolled,
              bottom:p.bottomJump.classList.contains('visible')};
          };""")
        yield js


def start(js, split=False, claimed=True):
    js(f"""(async()=>{{
      for(const [name,id] of [['HistoryFixture','%901'],['OtherFixture','%902']]){{
        if({json.dumps(claimed)})claimedSessions.add(name);
        createPane(name,{{paneId:id,width:80,height:20,alternateOn:false,mouseTracking:false}});
      }}
      window.p=panes.get('%901');window.other=panes.get('%902');
      if({json.dumps(split)}){{replaceSplitSessions(['HistoryFixture','OtherFixture']);splitVisible=true;}}
      setActive('%901');await settle();
      await writeHistory(p,Array.from({{length:180}},(_,i)=>'HISTORY '+i+'\\r\\n').join(''));
      endPaneSnapshot(p);endPaneSnapshot(other);await settle();
      packets.length=0;
    }})()""")


def drag(js, fraction):
    """Drag the real native thumb; never assign scrollTop to simulate it."""
    v = js('view()')
    thumb = max(24, v['height'] ** 2 / v['total'])
    travel = v['height'] - thumb
    source = v['y'] + thumb / 2 + travel * v['top'] / (v['total'] - v['height'])
    target = v['y'] + thumb / 2 + travel * fraction
    client = js.client
    client.call('Input.dispatchMouseEvent', type='mouseMoved', x=v['x'], y=source)
    client.call('Input.dispatchMouseEvent', type='mousePressed', x=v['x'], y=source,
                button='left', buttons=1, clickCount=1)
    for step in range(1, 9):
        client.call('Input.dispatchMouseEvent', type='mouseMoved', x=v['x'],
                    y=source + (target - source) * step / 8, button='left', buttons=1)
    client.call('Input.dispatchMouseEvent', type='mouseReleased', x=v['x'], y=target,
                button='left', buttons=0, clickCount=1)
    js('settle()')


@pytest.mark.parametrize('split', [False, True])
@pytest.mark.parametrize('claimed', [False, True], ids=['follow', 'claimed'])
def test_native_drag_tracks_real_buffer_and_preserves_reading_bottom_input_and_selection(history_browser, split, claimed):
    js = history_browser
    start(js, split, claimed)
    before = js('view()')
    assert before['width'] >= 12  # Persistent grab area, including macOS overlay defaults.
    assert before['row'] == before['base'] > 0
    other = js('other.term.buffer.active.viewportY')
    drag(js, .3)
    assert wait(js, 'view().row>0&&view().row<view().base*.6&&view().reader&&view().bottom')
    reading = js('view()')
    assert abs(reading['row'] / reading['base'] - .3) < .06
    assert abs(reading['top'] / (reading['total'] - reading['height']) - .3) < .06
    drag(js, 0)
    assert wait(js, 'view().row===0')
    drag(js, .3)
    reading = js('view()')
    js("writeHistory(p,'NEW OUTPUT\\r\\n')")
    assert js('view().row') == reading['row']
    assert js('other.term.buffer.active.viewportY') == other
    assert js("packets.filter(m=>m.type==='input'||m.type==='codex-page')") == []
    # Selection/copy still addresses the same xterm buffer after a drag.
    assert js("p.term.selectLines(0,0);p.term.getSelection()") == 'HISTORY 0'
    js("p.term.clearSelection();p.bottomJump.click();settle()")
    assert wait(js, 'view().row===view().base&&!view().bottom&&!view().reader')
    js("writeHistory(p,'FOLLOWED\\r\\n')")
    assert js('view().row===view().base')
    js.client.call('Input.dispatchKeyEvent', type='char', text='z')
    assert js("packets.filter(m=>m.type==='input')") == [
        {'type': 'input', 'paneId': '%901', 'data': 'z'}]


@pytest.mark.parametrize('mode', [47, 1047, 1049])
def test_remote_alternate_and_live_modes_hide_the_bar_without_blocking_tui_mouse(history_browser, mode):
    js = history_browser
    start(js)
    js("setCodexWheelModes(p,{alternateOn:true,mouseTracking:true});settle()")
    assert js("p.term.buffer.active.type") == 'normal'  # Cold viewer from #62.
    assert js('view().width') == 0
    js("setCodexWheelModes(p,{alternateOn:false,mouseTracking:false});settle()")
    assert js('view().width') >= 12
    js(f"writeHistory(p,'\\x1b[?{mode}h\\x1b[?1003h\\x1b[?1006hTUI')")
    assert js('view().width') == 0
    js("""(()=>{const screen=p.host.querySelector('.xterm-screen'),r=screen.getBoundingClientRect();
      screen.dispatchEvent(new WheelEvent('wheel',{bubbles:true,cancelable:true,
        clientX:r.left+5,clientY:r.top+5,deltaY:-120}));})()""")
    assert js("packets.filter(m=>m.type==='input')") == [
        {'type': 'input', 'paneId': '%901', 'data': '\x1b[<64;1;1M'}]
    js(f"writeHistory(p,'\\x1b[?{mode}l\\x1b[?1003l')")
    assert js('view().width') >= 12


def test_narrow_claimed_viewport_preserves_fit_and_wheel(history_browser):
    js = history_browser
    js("""
      const style=document.createElement('style');
      style.textContent=`
        .termhost{width:125px}
        .termhost[data-session="OtherFixture"] .xterm-viewport{left:0;width:auto}
      `;
      document.head.append(style);
    """)
    start(js)
    js("writeHistory(other,Array.from({length:180},(_,i)=>'HISTORY '+i+'\\r\\n').join(''))")

    def measure(pane_id, narrow):
        js(f"setActive('{pane_id}');settle()")
        read = """(() => {
          const {host,term}=panes.get(activeId), rect=host.getBoundingClientRect();
          const viewport=host.querySelector('.xterm-viewport');
          return {width:rect.width, viewport:viewport.offsetWidth, cols:term.cols,
            rows:term.rows, scroll:term.buffer.active.viewportY, x:rect.left+30, y:rect.top+25};
        })()"""
        assert wait(js, f"(()=>{{const s={read};return s.width===125&&s.cols<20&&s.scroll>0}})()")
        assert (js(read)["viewport"] == 15) is narrow
        before = js(read)
        js.client.call("Input.dispatchMouseEvent", type="mouseWheel", x=before["x"], y=before["y"],
                       deltaX=0, deltaY=-120)
        assert wait(js, f"({read}).scroll<{before['scroll']}")
        return before["cols"], before["rows"], before["scroll"] - js(read)["scroll"]

    assert measure("%901", narrow=True) == measure("%902", narrow=False)


def _screen_rect(js):
    return js("""(()=>{
      const r=p.host.querySelector('.xterm-screen').getBoundingClientRect();
      return {left:r.left,top:r.top,right:r.right,bottom:r.bottom,width:r.width,height:r.height};
    })()""")


@pytest.mark.parametrize('claimed', [False, True], ids=['follow', 'claimed'])
def test_dragging_selection_upward_stays_up_while_output_arrives(history_browser, claimed):
    import time
    js = history_browser
    start(js, split=claimed, claimed=claimed)
    before = js('view()')
    assert before['row'] == before['base'] > 0
    rect = _screen_rect(js)
    cx = rect['left'] + 40
    start_y = rect['bottom'] - 20
    client = js.client
    client.call('Input.dispatchMouseEvent', type='mouseMoved', x=cx, y=start_y)
    client.call('Input.dispatchMouseEvent', type='mousePressed', x=cx, y=start_y,
                button='left', buttons=1, clickCount=1)
    # Wait past one animation frame so mousedown's rAF sample runs while still at bottom.
    js('settle()')
    client.call('Input.dispatchMouseEvent', type='mouseMoved', x=cx, y=rect['top'] - 25,
                button='left', buttons=1)
    rows = []
    for step in range(1, 8):
        time.sleep(0.08)
        js(f"writeHistory(p,'LIVE {step}\\r\\n')")
        cur = js('view()')
        rows.append(cur['row'])
    client.call('Input.dispatchMouseEvent', type='mouseReleased', x=cx, y=rect['top'] + 20,
                button='left', buttons=0, clickCount=1)
    js('settle()')
    assert rows[-1] < before['base'] * 0.5, f'selection drag could not scroll up: rows={rows}, base={before["base"]}'
    assert all(b <= a for a, b in zip(rows, rows[1:])), f'view jumped down during upward selection drag: {rows}'
    assert js('p.term.getSelection().length') > 0


@pytest.mark.parametrize('claimed', [False, True], ids=['follow', 'claimed'])
def test_dragging_selection_and_releasing_outside_host_stays_put(history_browser, claimed):
    js = history_browser
    start(js, split=claimed, claimed=claimed)
    rect = _screen_rect(js)
    cx = rect['left'] + 40
    start_y = rect['bottom'] - 20
    client = js.client
    client.call('Input.dispatchMouseEvent', type='mouseMoved', x=cx, y=start_y)
    client.call('Input.dispatchMouseEvent', type='mousePressed', x=cx, y=start_y,
                button='left', buttons=1, clickCount=1)
    client.call('Input.dispatchMouseEvent', type='mouseMoved', x=cx, y=rect['top'] - 25,
                button='left', buttons=1)
    # Wait until xterm auto-scroll moves well off the bottom, then release outside host.
    assert wait(js, 'view().row<view().base-10')
    client.call('Input.dispatchMouseEvent', type='mouseMoved', x=cx, y=2, button='left', buttons=1)
    client.call('Input.dispatchMouseEvent', type='mouseReleased', x=cx, y=2,
                button='left', buttons=0, clickCount=1)
    released = js('view()')  # Auto-scroll can take one more step just before the release.
    js("writeHistory(p,'AFTER RELEASE\\r\\n')")
    after = js('view()')
    assert after['row'] == released['row']
    assert after['row'] < after['base'] - 10


@pytest.mark.parametrize('claimed', [False, True], ids=['follow', 'claimed'])
def test_holding_scrollbar_thumb_does_not_snap_back_on_output(history_browser, claimed):
    js = history_browser
    start(js, split=claimed, claimed=claimed)
    v = js('view()')
    thumb = max(24, v['height'] ** 2 / v['total'])
    travel = v['height'] - thumb
    source = v['y'] + thumb / 2 + travel * v['top'] / (v['total'] - v['height'])
    target = v['y'] + thumb / 2 + travel * 0.3
    client = js.client
    client.call('Input.dispatchMouseEvent', type='mouseMoved', x=v['x'], y=source)
    client.call('Input.dispatchMouseEvent', type='mousePressed', x=v['x'], y=source,
                button='left', buttons=1, clickCount=1)
    for step in range(1, 9):
        client.call('Input.dispatchMouseEvent', type='mouseMoved', x=v['x'],
                    y=source + (target - source) * step / 8, button='left', buttons=1)
    js('settle()')
    held = js('view()')
    assert held['row'] < held['base'] * 0.6
    # While still holding the thumb, emit several lines of output.
    for i in range(5):
        js(f"writeHistory(p,'HELD {i}\\r\\n')")
        cur = js('view()')
        assert cur['row'] == held['row'], f'thumb jumped while held on output {i}: {cur} vs {held}'
    client.call('Input.dispatchMouseEvent', type='mouseReleased', x=v['x'], y=target,
                button='left', buttons=0, clickCount=1)
    js("writeHistory(p,'AFTER THUMB RELEASE\\r\\n')")
    after = js('view()')
    assert after['row'] == held['row']


@pytest.mark.parametrize('claimed', [False, True], ids=['follow', 'claimed'])
def test_plain_click_at_bottom_still_follows_output(history_browser, claimed):
    js = history_browser
    start(js, split=claimed, claimed=claimed)
    rect = _screen_rect(js)
    cx = rect['left'] + rect['width'] * 0.4
    cy = rect['top'] + rect['height'] * 0.5
    client = js.client
    client.call('Input.dispatchMouseEvent', type='mouseMoved', x=cx, y=cy)
    client.call('Input.dispatchMouseEvent', type='mousePressed', x=cx, y=cy,
                button='left', buttons=1, clickCount=1)
    client.call('Input.dispatchMouseEvent', type='mouseReleased', x=cx, y=cy,
                button='left', buttons=0, clickCount=1)
    js('settle()')
    js("writeHistory(p,'AFTER CLICK\\r\\n')")
    after = js('view()')
    assert after['row'] == after['base']
    assert not after['reader']
