"""An unchanged poll leaves the Reader's tail and activity row alone."""
import pytest

from test_reader_activity import opened, set_activity
from test_reader_tool_fold import cockpit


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
