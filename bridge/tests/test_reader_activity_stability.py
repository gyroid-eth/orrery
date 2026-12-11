"""Polls and tail swaps leave a Reader pinned to the bottom where it was."""
import pytest

from test_conversation_review_regressions import stable_roster, wait_reading_layout
from test_conversation_steps import c, claude_events
from test_reader_activity import opened, set_activity
from test_reader_tool_fold import cockpit, event, prepare


def settle(js, ms=120):
    js("new Promise(resolve=>setTimeout(resolve," + str(ms) + "))")


def tail(js):
    return js("""(()=>{
      const panel=[...document.querySelectorAll('.conversation-panel')].find(p=>!p.hidden);
      const scroll=panel.querySelector('.conversation-scroll');
      const rows=[...panel.querySelectorAll('.conversation-event')];
      const activity=panel.querySelector('.conversation-activity');
      return {top:scroll.scrollTop, height:scroll.scrollHeight,
        last:rows.length?+rows.at(-1).getBoundingClientRect().top.toFixed(2):null,
        activity:+activity.getBoundingClientRect().height.toFixed(2),
        hidden:activity.hidden};
    })()""")


@pytest.mark.parametrize('theme', ['dark', 'light'])
def test_unchanged_poll_does_not_move_the_tail_or_resize_activity(cockpit, theme):
    js, wait, _ = opened(cockpit, theme)
    set_activity(js, 'wait')
    wait("document.querySelector('.conversation-activity:not([hidden]) .conversation-activity-label')?.textContent==='Idle'")
    js("readerScroll.scrollTop=1e9;readerScroll.dispatchEvent(new Event('scroll'))")
    settle(js)
    before = tail(js)
    assert before['hidden'] is False
    assert before['activity'] == 32

    # The 3 s roster poll delivers the same row again. Nothing may move and
    # the footer must keep its measured height.
    for _ in range(5):
        set_activity(js, 'wait')
        settle(js, 60)
        after = tail(js)
        assert after == before, (before, after)

    assert js("packets.filter(p=>['input','codex-page'].includes(p.type))") == []


@pytest.mark.parametrize('theme', ['dark', 'light'])
def test_transient_work_poll_keeps_the_last_line_and_returns_idle(cockpit, theme):
    js, wait, _ = opened(cockpit, theme)
    set_activity(js, 'wait')
    wait("document.querySelector('.conversation-activity:not([hidden]) .conversation-activity-label')?.textContent==='Idle'")
    js("readerScroll.scrollTop=1e9;readerScroll.dispatchEvent(new Event('scroll'))")
    settle(js)
    before = tail(js)
    assert before['activity'] == 32

    # The same poll may report work around the terminal sample and the next
    # one reports wait again. The step footer appears and disappears; the
    # conversation itself must stay exactly where it was.
    set_activity(js, 'work', '2s')
    settle(js)
    during = tail(js)
    set_activity(js, 'wait')
    settle(js)
    after = tail(js)

    assert abs(during['last'] - before['last']) <= 1, (before, during)
    assert abs(after['last'] - before['last']) <= 1, (before, after)
    assert abs(after['top'] - before['top']) <= 1, (before, after)
    assert after['top'] >= during['top'] - 1, (before, during, after)
    assert after['activity'] == before['activity'] == 32
    assert js("document.querySelector('.conversation-activity:not([hidden]) .conversation-activity-label').textContent") == 'Idle'


LIVE = 'The original chart is sharp. The export loses detail.'


def tail_rows(kind):
    rows = [event('line' + str(i), text='Generated line %d.\nAnother line.' % i) for i in range(30)]
    if kind == 'card':
        rows += claude_events([
            c('user', 'Check it'), c('assistant', 'Looking.'),
            c('assistant', [dict(type='tool_use', id='a', name='Read', input={'file_path': '/fixture/a.py'})]),
            c('user', [dict(type='tool_result', tool_use_id='a', is_error=False)])])
    if kind == 'unrecorded-step':
        rows.append(event('bare-tool', 'tool', 'Bash'))
    return rows


def working_tail(cockpit, theme, kind):
    js, wait, _ = prepare(cockpit, theme, rows=tail_rows(kind))
    # Step records are read as Claude's only for a Claude page.
    js("foldPage.provider='claude';conversationView.close();conversationView.open()")
    wait("readerHost.querySelector('[data-event-id=line29]')!==null")
    wait_reading_layout(js)
    # Terminal samples reach the Reader through readerActivity.current().
    js("""window.liveNow=null;const base=readerActivity;
      readerActivity={...base,current:()=>liveNow?{reader_live_text:liveNow}:{}};
      OrreryConversationSource.Source.prototype.read=async(name,{after}={})=>after?{...foldPage,events:[]}:foldPage;
      window.show=(state,text,id,running=true)=>{
        liveNow=text?{text,id,at:'2026-01-01T12:00:00Z'}:null;
        Object.assign(currentAgents.find(a=>a.name==='ReviewFixture'),{running,act_state:state,work_disp:'1m 00s'});
        document.dispatchEvent(new Event('oc:agents'));}""")
    js("show('work');readerScroll.scrollTop=1e9;readerScroll.dispatchEvent(new Event('scroll'))")
    settle(js)
    return js, wait


def position(js):
    return js("""(()=>({
      last:reader.querySelector('[data-event-id=line29]').getBoundingClientRect().top,
      top:readerScroll.scrollTop,
      gap:readerScroll.scrollHeight-readerScroll.clientHeight-readerScroll.scrollTop}))()""")


def still(js, states, rounds=4):
    before = position(js)
    for _ in range(rounds):
        for call in states:
            js(call)
            settle(js, 80)
            after = position(js)
            assert abs(after['last'] - before['last']) <= 1, (call, before, after)
            assert abs(after['top'] - before['top']) <= 1, (call, before, after)
            assert after['gap'] <= 1, (call, after)


@pytest.mark.parametrize('rebind', [False, True])
def test_transient_layout_keeps_the_working_tail_and_reading_anchor(cockpit, rebind):
    js, wait = working_tail(cockpit, 'dark', 'card')
    stable_roster(js)
    js("reader.style.width='325px'")
    wait_reading_layout(js)
    js("""window.updateWorkingTail=(rebind)=>{
      const tail=reader.querySelector('[data-event-id=line29]');
      const margin=tail.style.marginBottom;
      tail.style.marginBottom='-70px';
      const clamped=readerScroll.scrollTop;
      tail.style.marginBottom=margin;
      readerScroll.scrollTop=clamped;
      const gap=readerScroll.scrollHeight-readerScroll.clientHeight-readerScroll.scrollTop;
      if(rebind)currentAgents.find(a=>a.name==='ReviewFixture').transcript_path='/fixture/rebound.jsonl';
      show('work');
      document.dispatchEvent(new Event('oc:backend-reload'));
      return gap;
    };window.reloadPosition=()=>JSON.parse(sessionStorage.getItem('oc-reader-reload-position.v1:ReviewFixture'))""")
    assert js('reader.getBoundingClientRect().width') == 325
    assert position(js)['gap'] <= 1
    before = position(js)
    assert js(f'updateWorkingTail({str(rebind).lower()})') > 45
    wait("reader.querySelector('[data-event-id=line29]')!==null")
    wait_reading_layout(js)
    after = position(js)
    assert after['gap'] <= 1 and abs(after['last'] - before['last']) <= 1, (before, after)
    assert js('reloadPosition()') is None

    js("readerScroll.dispatchEvent(new WheelEvent('wheel',{deltaY:-100}));readerScroll.scrollTop=200")
    settle(js)
    before = position(js)
    # Change the path again so both cases exercise clear -> initial while reading.
    js("currentAgents.find(a=>a.name==='ReviewFixture').transcript_path='/fixture/reading.jsonl';updateWorkingTail(false)")
    wait("reader.querySelector('[data-event-id=line29]')!==null")
    wait_reading_layout(js)
    after = position(js)
    assert abs(after['top'] - before['top']) <= 1, (before, after)
    js("document.dispatchEvent(new Event('oc:backend-reload'))")
    assert js('reloadPosition()?.bottom') is False


@pytest.mark.parametrize('theme', ['dark', 'light'])
@pytest.mark.parametrize('kind', ['plain', 'card'])
@pytest.mark.parametrize('state', ['wait', 'ask', 'unknown'])
def test_activity_swaps_do_not_move_a_reader_at_the_bottom(cockpit, theme, kind, state):
    js, _ = working_tail(cockpit, theme, kind)
    assert js("reader.querySelector('.conversation-steps')!==null") == (kind == 'card')
    still(js, ["show('%s')" % state, "show('work')"])


@pytest.mark.parametrize('theme', ['dark', 'light'])
@pytest.mark.parametrize('kind', ['plain', 'card', 'unrecorded-step'])
def test_live_text_coming_and_going_does_not_bounce_the_bottom(cockpit, theme, kind):
    js, _ = working_tail(cockpit, theme, kind)
    # The first sample is new text and may scroll once. Each sample after a
    # missed one has a new id, as in reader_activity.js.
    js("window.sample=0;window.live=()=>show('work',%r,++sample);live()" % LIVE)
    settle(js)
    assert js("reader.querySelector('.conversation-live')!==null")
    still(js, ["show('work')", 'live()'])
    still(js, ["show('wait')", 'live()'])


@pytest.mark.parametrize('theme', ['dark', 'light'])
def test_a_step_card_replaced_by_its_tool_group_does_not_bounce(cockpit, theme):
    js, _ = working_tail(cockpit, theme, 'unrecorded-step')
    # The card and the folded group differ by a few pixels the first time.
    js("show('wait')")
    settle(js)
    assert js("reader.querySelector('.conversation-tool-group')!==null")
    still(js, ["show('work')", "show('wait')"])


@pytest.mark.parametrize('theme', ['dark', 'light'])
def test_recorded_reply_fills_the_held_room_and_a_stopped_agent_releases_it(cockpit, theme):
    js, wait = working_tail(cockpit, theme, 'card')
    js("show('work',%r,1)" % LIVE)
    settle(js)
    before = position(js)
    js("show('work')")
    settle(js)
    assert js("reader.querySelector('.conversation-tail-room').getBoundingClientRect().height") > 32
    js("foldPage={...foldPage,events:[...foldPage.events,{id:'reply',kind:'text',role:'assistant',text:%r,"
       "ts:'2026-01-01T12:00:00Z',step_boundary:true}]};"
       "OrreryConversationSource.Source.prototype.read=async()=>foldPage;conversationView.refresh()" % LIVE)
    wait("reader.querySelector('[data-event-id=reply]')!==null")
    settle(js, 400)
    after = position(js)
    assert after['gap'] <= 1 and after['last'] <= before['last'] + 1, (before, after)
    js("show('wait',null,null,false)")
    assert js("reader.querySelector('.conversation-tail-room').hidden") is True


# Records every painted frame: a reader at the bottom may only move up.
WATCH = """window.tops=[];window.watching=true;(()=>{const tick=()=>{
  tops.push(reader.querySelector('[data-event-id=line29]').getBoundingClientRect().top);
  if(watching)requestAnimationFrame(()=>setTimeout(tick));};tick();})()"""


def moved_down(js):
    tops = js('watching=false;tops')
    return max([b - a for a, b in zip(tops, tops[1:])], default=0)


@pytest.mark.parametrize('theme', ['dark', 'light'])
def test_live_text_that_grows_by_lines_never_moves_the_bottom_back(cockpit, theme):
    js, _ = working_tail(cockpit, theme, 'card')
    long = ' '.join(['The export loses detail.'] * 24)
    height = "reader.querySelector('.conversation-live').getBoundingClientRect().height"
    js(WATCH)
    js("show('work',%r,1)" % LIVE)
    settle(js, 600)
    one_line = js(height)
    # The same sample grows: its height is animated over several frames.
    js("show('work',%r,1)" % long)
    settle(js, 900)
    assert js(height) > one_line + 10
    before = position(js)
    js("show('work')")
    settle(js)
    assert abs(position(js)['last'] - before['last']) <= 1, (before, position(js))
    # The next sample grows into the room that was kept.
    js("show('work',%r,2)" % LIVE)
    settle(js, 600)
    js("show('work',%r,2)" % long)
    settle(js, 900)
    js("show('work')")
    settle(js)
    assert abs(position(js)['last'] - before['last']) <= 1, (before, position(js))
    assert moved_down(js) <= 1


@pytest.mark.parametrize('follow', [True, False], ids=['following', 'reading'])
def test_settled_idle_releases_only_the_held_space(cockpit, follow):
    js, wait = working_tail(cockpit, 'dark', 'card')
    long = ' '.join(['Generated text while waiting for the recorded reply.'] * 18)
    js("show('work',%r,1)" % long)
    settle(js, 700)
    js("show('work')")
    assert js("reader.querySelector('.conversation-tail-room').offsetHeight") > 70
    if not follow:
        js("""readerScroll.dispatchEvent(new WheelEvent('wheel',{deltaY:-100}));
          readerScroll.scrollTop=200;readerScroll.dispatchEvent(new Event('scroll'));""")
        settle(js)
    js("""window.followedRow=reader.querySelector('[data-event-id=""" + ('line29' if follow else 'line5') + """]');
      window.tailFrames=[];window.watchTail=true;
      window.readTail=()=>{
        tailFrames.push({last:followedRow.getBoundingClientRect().top,top:readerScroll.scrollTop,
          gap:readerScroll.scrollHeight-readerScroll.clientHeight-readerScroll.scrollTop});
        if(watchTail)requestAnimationFrame(readTail);
      };show('wait');readTail();""")
    settle(js, 350)
    assert not js("reader.querySelector('.conversation-tail-room').hidden")
    wait("reader.querySelector('.conversation-tail-room').hidden")
    frames = js('watchTail=false;tailFrames')
    if follow:
        assert max(frame['gap'] for frame in frames) <= 1
        assert sum(b['last'] > a['last'] for a, b in zip(frames, frames[1:])) > 2
        assert all(b['last'] >= a['last'] for a, b in zip(frames, frames[1:]))
    else:
        assert all(frame['top'] == frames[0]['top'] for frame in frames)
        assert all(abs(frame['last'] - frames[0]['last']) <= 1 for frame in frames)
    assert js("reader.querySelector('.conversation-tail-room').offsetHeight") == 0
