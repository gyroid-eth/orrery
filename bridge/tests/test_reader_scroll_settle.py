"""The conversation stays where the reader stopped scrolling."""
import pytest

from test_reader_restore_bottom import cockpit, open_reader, wheel


def open_at_end(cockpit, *, writing=False):
    """The end of a conversation whose agent works, with its reply growing if asked."""
    js, wait, client = open_reader(cockpit)
    js("""(()=>{let words=4,second=0;
      window.addWords=on=>{writing=on;};let writing=false;
      setInterval(()=>{const agent=currentAgents[0];agent.act_state='work';agent.work_disp='0m '+(++second)+'s';
        if(writing)agent.reader_live_text={id:'live',at:'2026-01-01T12:01:00Z',text:'More of the reply. '.repeat(words+=2)};
        document.dispatchEvent(new Event('oc:reader-activity'));},100);
      readerScroll.scrollTop=1e9;return new Promise(r=>setTimeout(r,600));})()""")
    js(f"addWords({str(writing).lower()});new Promise(r=>setTimeout(r,500))")
    assert gap(js) <= 1
    return js, client


def gap(js):
    return js('readerScroll.scrollHeight-readerScroll.clientHeight-readerScroll.scrollTop')


def moved_after_stop(js, ms=900):
    """How far the last recorded row travels on screen, frame by frame, with no input."""
    return js("""(async()=>{const row=reader.querySelector('[data-event-id=row-59]'),end=performance.now()+%d;
      const at=()=>row.getBoundingClientRect().top,start=at();let most=0;
      while(performance.now()<end){await new Promise(requestAnimationFrame);most=Math.max(most,Math.abs(at()-start));}
      return most;})()""" % ms)


@pytest.mark.parametrize('writing,steps', [(False, 2), (False, 10), (True, 10), (True, 40)],
                         ids=['working-6px', 'working-30px', 'writing-30px', 'writing-120px'])
def test_a_short_scroll_up_from_the_end_stays_where_it_stopped(cockpit, writing, steps):
    js, client = open_at_end(cockpit, writing=writing)
    wheel(js, client, steps, -3)
    js('new Promise(r=>setTimeout(r,120))')  # the last step reaches the page
    assert gap(js) >= 3 * steps - 1
    assert moved_after_stop(js) < 1


def test_back_at_the_end_the_reply_is_followed_again(cockpit):
    js, client = open_at_end(cockpit)
    wheel(js, client, 10, -3)
    wheel(js, client, 10, 5)
    js("addWords(true);new Promise(r=>setTimeout(r,1500))")
    assert gap(js) <= 1


def test_moving_down_after_the_reply_grew_follows_it_again(cockpit):
    js, client = open_at_end(cockpit, writing=True)
    js("addWords(false);new Promise(r=>setTimeout(r,500))")
    wheel(js, client, 1, -6)
    # One more line arrives while the reader rests just above the end.
    js("""(async()=>{const height=readerScroll.scrollHeight;addWords(true);
      while(readerScroll.scrollHeight===height)await new Promise(requestAnimationFrame);
      addWords(false);return new Promise(r=>setTimeout(r,500));})()""")
    assert 20 < gap(js) < 45
    # Down in a single step, still short of the end.
    wheel(js, client, 1, 6)
    js("addWords(true);new Promise(r=>setTimeout(r,1500))")
    assert gap(js) <= 1


def test_a_move_that_is_not_reported_yet_is_kept(cockpit):
    js, _ = open_at_end(cockpit)
    # The reply grows after the page moved, but before its scroll event.
    js("""readerScroll.dispatchEvent(new WheelEvent('wheel',{deltaY:-6}));readerScroll.scrollTop-=6;
      currentAgents[0].reader_live_text={id:'live',at:'2026-01-01T12:01:00Z',text:'More of the reply. '.repeat(60)};
      document.dispatchEvent(new Event('oc:reader-activity'));0""")
    assert gap(js) > 45
    assert moved_after_stop(js) < 1


def test_text_added_above_is_not_a_move_down(cockpit):
    js, client = open_at_end(cockpit)
    wheel(js, client, 2, -3)
    # The read line keeps its place, so the position moves down by what was added.
    js("""(()=>{const row=reader.querySelector('[data-event-id=row-59]'),top=row.getBoundingClientRect().top,
        added=document.createElement('div');
      added.style.height='100px';reader.querySelector('[data-event-id=row-5]').after(added);
      readerScroll.scrollTop+=row.getBoundingClientRect().top-top;})()""")
    assert moved_after_stop(js) < 1
    assert gap(js) >= 5


def test_a_message_sent_from_just_above_the_end_is_shown_at_once(cockpit):
    js, client = open_at_end(cockpit)
    wheel(js, client, 10, -3)
    js('new Promise(r=>setTimeout(r,120))')  # the last step reaches the page
    js("""document.dispatchEvent(new CustomEvent('oc:prompt-sending',{detail:{name:'ReviewFixture',attemptId:'one',
      text:'Generated follow-up',startedAt:Date.now()}}));new Promise(r=>setTimeout(r,400))""")
    assert js("reader.querySelector('.conversation-submission').textContent").count('Generated follow-up') == 1
    assert gap(js) <= 1
