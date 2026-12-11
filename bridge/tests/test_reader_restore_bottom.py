"""At the bottom, a pending layout restore must not pull the reader back up."""
import time

import pytest

from test_conversation_review_regressions import cockpit
from test_reader_tool_fold import prepare


def rows():
    return [dict(id='row-%d' % n, kind='text', role='assistant',
                 text='Generated readable paragraph %d. ' % n +
                      'This sentence is long enough to wrap at a narrow width. ' * 4,
                 ts='2026-01-01T12:00:00Z') for n in range(60)]


def open_reader(cockpit):
    js, wait, client = prepare(cockpit, 'dark', 'split', rows())
    # Polls at the end of this fixed transcript get the backend's unchanged reply.
    js("""OrreryConversationSource.Source.prototype.read=async(_name, options)=>
      options.after===foldPage.after
        ? {mode:'cursor', events:[], before:null, after:foldPage.after,
           has_older:false, has_newer:false, unchanged:true}
        : foldPage""")
    client.call('Emulation.setDeviceMetricsOverride', width=660, height=1000, deviceScaleFactor=1, mobile=False)
    js("currentAgents[0].running=true;currentAgents[0].act_state='wait';currentAgents[0].work_disp=undefined;"
       "document.dispatchEvent(new Event('oc:agents'))")
    js("if(!reader.closest('.split-cell').classList.contains('conversation-full'))"
       "reader.closest('.split-cell').querySelector('.conversation-expand')?.click()")
    js("new Promise(r=>setTimeout(r,300))")
    return js, wait, client


def wheel(js, client, count, delta):
    rect = js("(()=>{const r=readerScroll.getBoundingClientRect();return {x:r.x+r.width/2,y:r.y+r.height/2}})()")
    for _ in range(count):
        client.call('Input.dispatchMouseEvent', type='mouseWheel', x=rect['x'], y=rect['y'], deltaX=0, deltaY=delta)
        js("new Promise(r=>setTimeout(r,40))")


def state(js):
    return js("""(()=>({top:readerScroll.scrollTop,
      bottom:+(readerScroll.scrollHeight-readerScroll.clientHeight-readerScroll.scrollTop).toFixed(2),
      down:!reader.querySelector('.conversation-bottom').hidden,
      anchor:+(reader.querySelector('[data-event-id=row-55]')?.getBoundingClientRect().top??0).toFixed(2)}))()""")


def test_bottom_wins_over_a_restore_scheduled_just_before_it(cockpit):
    js, wait, client = open_reader(cockpit)
    # Drop to the bottom, then move ~190px up so the stored anchor is not the tail.
    wheel(js, client, 20, 800)
    wheel(js, client, 3, -50)
    js("new Promise(r=>setTimeout(r,250))")
    before = state(js)
    assert before['bottom'] > 45, before
    # The layout restore is scheduled now, and the person reaches the bottom
    # before its 32ms + two-frame timer fires.
    js("window.dispatchEvent(new Event('resize'));readerScroll.scrollTop=1e9")
    result=js("""(async()=>{
      const wait=ms=>new Promise(r=>setTimeout(r,ms));
      const frames=[];let stop=false;
      const anchor=reader.querySelector('[data-event-id=row-55]');
      const rec=()=>({top:readerScroll.scrollTop,
        bottom:+(readerScroll.scrollHeight-readerScroll.clientHeight-readerScroll.scrollTop).toFixed(2),
        down:!reader.querySelector('.conversation-bottom').hidden,
        anchor:anchor?+anchor.getBoundingClientRect().top.toFixed(2):0});
      const loop=()=>{if(stop)return;frames.push(rec());requestAnimationFrame(loop)};requestAnimationFrame(loop);
      for(let i=0;i<10;i++){await wait(3000);document.dispatchEvent(new Event('oc:agents'));}
      stop=true;await wait(100);
      const anchors=frames.map(f=>f.anchor);
      return {frames:frames.length,maxBottom:Math.max(...frames.map(f=>f.bottom)),
        downFrames:frames.filter(f=>f.down).length,
        anchorRange:+(Math.max(...anchors)-Math.min(...anchors)).toFixed(2)};
    })()""")
    assert result['maxBottom'] <= 1, (before, result)
    assert result['downFrames'] == 0, (before, result)
    assert result['anchorRange'] <= 1, (before, result)


def test_partial_move_during_the_same_window_is_reported(cockpit):
    js, wait, client = open_reader(cockpit)
    wheel(js, client, 20, 800)
    wheel(js, client, 3, -50)
    js("new Promise(r=>setTimeout(r,250))")
    before = state(js)
    assert before['bottom'] > 45, before
    # Stop 70px above the bottom after the restore has been scheduled. The
    # old anchor is 188px above; restoring it would move the person 118px.
    js("window.dispatchEvent(new Event('resize'));"
       "readerScroll.scrollTop=readerScroll.scrollHeight-readerScroll.clientHeight-70")
    result=js("""(async()=>{
      const wait=ms=>new Promise(r=>setTimeout(r,ms));
      const frames=[];let stop=false;
      const anchor=reader.querySelector('[data-event-id=row-55]');
      const rec=()=>({top:readerScroll.scrollTop,
        bottom:+(readerScroll.scrollHeight-readerScroll.clientHeight-readerScroll.scrollTop).toFixed(2),
        down:!reader.querySelector('.conversation-bottom').hidden,
        anchor:anchor?+anchor.getBoundingClientRect().top.toFixed(2):0});
      const loop=()=>{if(stop)return;frames.push(rec());requestAnimationFrame(loop)};requestAnimationFrame(loop);
      for(let i=0;i<10;i++){await wait(3000);document.dispatchEvent(new Event('oc:agents'));}
      stop=true;await wait(100);
      const anchors=frames.map(f=>f.anchor);
      return {frames:frames.length,maxBottom:Math.max(...frames.map(f=>f.bottom)),
        minBottom:Math.min(...frames.map(f=>f.bottom)),
        downFrames:frames.filter(f=>f.down).length,
        anchorRange:+(Math.max(...anchors)-Math.min(...anchors)).toFixed(2)};
    })()""")
    print('PARTIAL', {'before': before, 'after': result})
    assert result['maxBottom'] <= 71, (before, result)
    assert result['minBottom'] >= 69, (before, result)
    assert result['downFrames'] == result['frames'], (before, result)
    assert result['anchorRange'] <= 1, (before, result)


def test_partial_move_after_old_wheel_survives_rescheduled_restore(cockpit):
    js, wait, client = open_reader(cockpit)
    wheel(js, client, 20, 800)
    wheel(js, client, 3, -50)
    # The preceding wheel is deliberately outside the old 300ms grace window.
    # A new scroll after scheduling must still win, even without another wheel event.
    js("new Promise(r=>setTimeout(r,500))")
    before = state(js)
    assert before['bottom'] > 45, before
    # Stop 70px above the bottom after the restore has been scheduled. The
    # old anchor is 188px above; restoring it would move the person 118px.
    js("window.dispatchEvent(new Event('resize'));"
       "readerScroll.scrollTop=readerScroll.scrollHeight-readerScroll.clientHeight-70;"
       "window.dispatchEvent(new Event('resize'))")
    result=js("""(async()=>{
      const wait=ms=>new Promise(r=>setTimeout(r,ms));
      const frames=[];let stop=false;
      const anchor=reader.querySelector('[data-event-id=row-55]');
      const rec=()=>({top:readerScroll.scrollTop,
        bottom:+(readerScroll.scrollHeight-readerScroll.clientHeight-readerScroll.scrollTop).toFixed(2),
        down:!reader.querySelector('.conversation-bottom').hidden,
        anchor:anchor?+anchor.getBoundingClientRect().top.toFixed(2):0});
      const loop=()=>{if(stop)return;frames.push(rec());requestAnimationFrame(loop)};requestAnimationFrame(loop);
      for(let i=0;i<10;i++){await wait(3000);document.dispatchEvent(new Event('oc:agents'));}
      stop=true;await wait(100);
      const anchors=frames.map(f=>f.anchor);
      return {frames:frames.length,maxBottom:Math.max(...frames.map(f=>f.bottom)),
        minBottom:Math.min(...frames.map(f=>f.bottom)),
        downFrames:frames.filter(f=>f.down).length,
        anchorRange:+(Math.max(...anchors)-Math.min(...anchors)).toFixed(2)};
    })()""")
    print('PARTIAL', {'before': before, 'after': result})
    assert result['maxBottom'] <= 71, (before, result)
    assert result['minBottom'] >= 69, (before, result)
    assert result['downFrames'] == result['frames'], (before, result)
    assert result['anchorRange'] <= 1, (before, result)


def test_old_wheel_does_not_suppress_a_later_reading_restore(cockpit):
    js, wait, client = open_reader(cockpit)
    wheel(js, client, 20, 800)
    wheel(js, client, 5, -800)
    js("new Promise(r=>setTimeout(r,250))")
    js("""window.readRow=[...reader.querySelectorAll('.conversation-event')].find(row=>{
      const r=row.getBoundingClientRect(),s=readerScroll.getBoundingClientRect();
      return r.top>=s.top&&r.bottom<=s.bottom;});
      window.readTop=()=>readRow.getBoundingClientRect().top;""")
    before=js("readTop()")
    # Stop reading for five seconds, then a card above grows by 120px. The
    # old wheel must not suppress the reading anchor.
    js("new Promise(r=>setTimeout(r,5000))")
    js("""window.grown=document.createElement('div');grown.style.height='120px';
      reader.querySelector('.conversation-events').prepend(grown);""")
    js("new Promise(r=>setTimeout(r,500))")
    after=js("readTop()")
    assert abs(after-before)<=1, (before, after)
    assert js("readerScroll.scrollHeight-readerScroll.clientHeight-readerScroll.scrollTop")>0
