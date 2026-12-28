"""A redraw never moves the approval focus to a choice the operator did not pick.

Real cockpit, WebSocket and private tmux fixture. The reply to the re-check is
held where the order matters, so no case depends on timing.
"""
import json
import shutil
import subprocess
import time
from types import SimpleNamespace

import pytest

from approval_fixture import TUI, fake_pane  # noqa: F401  (used by approval_browser)
from test_reader_approval import CHOICE2, MCP
from test_reader_approval_browser import approval_browser, enter  # noqa: F401

TOGGLE = "document.querySelector('.reader-approval-toggle')"
ACTIVE = "(document.activeElement?.dataset?.choice||null)"
CHOICE = "document.querySelector('.reader-approval-choice[data-choice=\"%d\"]')"
HOLD = """window.heldApproval=null;window.receiveApproval=handle;
    handle=msg=>{if(msg.type==='approval'&&msg.state==='ready'){heldApproval=msg;return;}receiveApproval(msg);}"""
RELEASE = "handle=receiveApproval;handle(heldApproval)"
OPENINGS = ('mouse', 'keyboard', 'click-without-focus')  # the last is WebKit's mouse click


def open_card(js, client, how):
    if how == 'click-without-focus':
        js(TOGGLE + '.click()')
    elif how == 'keyboard':
        js(TOGGLE + '.focus()')
        enter(client)
    else:
        x, y = js(f"(()=>{{const r={TOGGLE}.getBoundingClientRect();return [r.x+r.width/2,r.y+r.height/2]}})()")
        for kind in ('mousePressed', 'mouseReleased'):
            client.call('Input.dispatchMouseEvent', type=kind, x=x, y=y, button='left', clickCount=1)


def redraw(js, wait, pane):
    before = js('approvalTrace.length')
    pane.change(MCP, stay=True)
    wait(f'approvalTrace.length>{before}')


def held_redraw(js, wait, pane):
    js(HOLD)
    pane.change(MCP, stay=True)
    wait('heldApproval!==null')


def nothing_sent(pane):
    time.sleep(.8)
    return not pane.keys.exists()


def answered(pane):
    deadline = time.monotonic() + 12
    while not pane.result.exists() and time.monotonic() < deadline:
        time.sleep(.03)
    return json.loads(pane.result.read_text())


def test_only_a_complete_terminal_answer_is_visible(tmp_path):
    node = shutil.which('node')
    if not node:
        pytest.skip('node is required for the synthetic terminal')
    screen = tmp_path / 'screen.json'
    screen.write_text(json.dumps(dict(text=MCP, selected=4, stay=True)))
    # Split the fixture's write at known points. Save what the first reader
    # could see, without racing a second process against the write.
    observe = r"""
const io = require('fs'), write = io.writeFileSync, output = process.argv[2] + '.result';
process.stdin.setRawMode = () => {};
let checks = 0;
function observe() {
  checks++;
  if (io.existsSync(output) && !io.existsSync('first')) io.copyFileSync(output, 'first');
}
io.writeFileSync = (name, data, options) => {
  if (name === process.argv[2] + '.keys') return write(name, data, options);
  const fd = io.openSync(name, 'w');
  try {
    observe();
    io.writeSync(fd, data.slice(0, 1));
    observe();
    io.writeSync(fd, data.slice(1));
  } finally { io.closeSync(fd); }
};
"""
    answer = r"""
process.stdin.emit('data', Buffer.from('\r'));
if (checks !== 2) throw Error('the terminal did not write exactly one answer');
observe();
"""
    subprocess.run([node, '-e', observe + TUI + answer, 'tui.js', str(screen)],
                   cwd=tmp_path, stdin=subprocess.DEVNULL, check=True, timeout=10)
    expected = {'selected': 4, 'key': '\r'}
    assert answered(SimpleNamespace(result=tmp_path / 'screen.json.result')) == expected
    assert answered(SimpleNamespace(result=tmp_path / 'first')) == expected


@pytest.mark.parametrize('how', OPENINGS)
@pytest.mark.parametrize('order', ['before', 'during', 'after'])
def test_a_redraw_keeps_the_picked_choice(approval_browser, how, order):
    js, wait, client, pane, _ = approval_browser
    if order == 'before':
        redraw(js, wait, pane)
    open_card(js, client, how)
    wait(ACTIVE + "==='1'")
    js(CHOICE % 4 + '.focus()')
    if order == 'during':
        held_redraw(js, wait, pane)
        enter(client)
        assert nothing_sent(pane)
        js(RELEASE)
    elif order == 'after':
        redraw(js, wait, pane)
    wait(ACTIVE + "==='4'")  # a further re-check may still be in flight
    enter(client)
    assert answered(pane) == {'selected': 4, 'key': '\r'}


@pytest.mark.parametrize('how', OPENINGS)
def test_opening_during_a_redraw_never_focuses_the_default_later(approval_browser, how):
    js, wait, client, pane, _ = approval_browser
    held_redraw(js, wait, pane)
    open_card(js, client, how)
    js(RELEASE)
    assert js(ACTIVE) is None
    # Only the card's own header can have focus, so Enter answers nothing.
    enter(client)
    assert nothing_sent(pane)


def close_and_reopen(js, client, pane, how):
    open_card(js, client, how)
    wait_closed = "document.querySelector('.reader-approval-toggle').getAttribute('aria-expanded')"
    assert js(wait_closed) == 'false'
    open_card(js, client, how)
    assert js(wait_closed) == 'true'
    assert js(ACTIVE) is None
    enter(client)
    assert nothing_sent(pane)


@pytest.mark.parametrize('how', OPENINGS)
def test_reopening_after_an_open_during_a_redraw_gives_no_default(approval_browser, how):
    js, wait, client, pane, _ = approval_browser
    held_redraw(js, wait, pane)
    open_card(js, client, how)
    js(RELEASE)
    js(CHOICE % 4 + '.focus()')
    close_and_reopen(js, client, pane, how)


@pytest.mark.parametrize('how', OPENINGS)
def test_reopening_a_card_that_opened_itself_gives_no_default(approval_browser, how):
    js, wait, client, pane, _ = approval_browser
    pane.change(CHOICE2, stay=True)
    wait("document.querySelector('.reader-approval-choice[data-choice=\"2\"]:not(:disabled)')!==null")
    js(CHOICE % 2 + '.focus()')
    close_and_reopen(js, client, pane, how)


@pytest.mark.parametrize('how', OPENINGS)
def test_another_request_gets_no_focus_and_no_stale_click(approval_browser, how):
    js, wait, client, pane, _ = approval_browser
    open_card(js, client, how)
    wait(ACTIVE + "==='1'")
    js(CHOICE % 2 + '.focus();window.oldChoice=document.activeElement')
    pane.change(CHOICE2, stay=True)
    wait("document.querySelector('.reader-approval-kind').textContent.startsWith('Claude')")
    wait("document.querySelector('.reader-approval-choice[data-choice=\"2\"]:not(:disabled)')!==null")
    assert js(ACTIVE) is None
    enter(client)
    js('oldChoice.click()')
    assert nothing_sent(pane)


def test_a_click_on_the_card_forgets_the_picked_choice(approval_browser):
    js, wait, client, pane, _ = approval_browser
    open_card(js, client, 'keyboard')
    wait(ACTIVE + "==='1'")
    js(CHOICE % 4 + '.focus()')
    x, y = js("(()=>{const r=document.querySelector('.reader-approval-full').getBoundingClientRect();"
              "return [r.x+2,r.y+r.height/2]})()")
    for kind in ('mousePressed', 'mouseReleased'):
        client.call('Input.dispatchMouseEvent', type=kind, x=x, y=y, button='left', clickCount=1)
    redraw(js, wait, pane)
    assert js(ACTIVE) is None
    enter(client)
    assert nothing_sent(pane)
