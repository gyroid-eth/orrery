"""A written answer sent while the question is being checked again."""
import asyncio
import threading
import time

import pytest

from approval_fixture import fake_pane  # noqa: F401
from reader_approval import ApprovalCoordinator
from test_reader_approval import hermes_question
from test_reader_approval_browser import DSH_QUESTION, approval_browser, enter  # noqa: F401

QUESTIONS = {
    'claude': '────────────────────\n  Ask · Reports\n\n  Which report?\n  ❯ 1. Summary\n    2. Detailed\n'
              '    3. Type something else\n\n  ↑/↓ to navigate · enter to select · esc to cancel',
    'codex': '  Question 1/1 (1 unanswered)\n  Which report?\n  › 1. Summary            Use the short report.\n'
             '    2. Detailed           Use the complete report.\n'
             '    3. None of the above  Optionally, add details in notes (tab)\n'
             '  tab to add notes | enter to submit answer | esc to interrupt',
    'agy': 'Question\n────────────────────────────────────────────────────\nQuestion 1/1: Which report?\n'
           '> 1. Summary\n  2. Detailed\n  3. Write-in...\n  ↑/↓ Navigate · enter Select · esc Skip\n'
           'esc to cancel                           plan · Gemini 3.1 Pro · low',
    'dsh': DSH_QUESTION,
    'hermes': hermes_question(question='Which report?'),
}
PROVIDERS = dict(claude='anthropic', agy='google', dsh='deepseek')
OTHER = dict(claude=3, codex=3, agy=3, dsh=3, hermes=4)


@pytest.fixture
def asked(approval_browser, monkeypatch, request):  # noqa: F811
    """One question on screen, with the bridge checks held while the gate is shut."""
    js, wait, client, pane, state = approval_browser
    harness = request.param
    gate, answers, inspect = threading.Event(), [], ApprovalCoordinator.inspect
    gate.set()

    async def held(self, *args):
        while not gate.is_set():
            await asyncio.sleep(.01)
        return await inspect(self, *args)

    async def keys(self, pane, snapshot, question, choice, keys, raw, valid, *, check=None):
        answers.append((question['body'], choice, raw.decode()))

    monkeypatch.setattr(ApprovalCoordinator, 'inspect', held)
    monkeypatch.setattr(ApprovalCoordinator, '_question_keys', keys)
    pane.change('Response received')
    wait("document.querySelector('.reader-approval').hidden")
    state['agents_override'] = [dict(name='ApprovalFixture', program=harness,
                                     provider=PROVIDERS.get(harness, 'openai'), running=True, act_state='question', history_binding='bound')]
    screen = QUESTIONS[harness]
    pane.change(screen)
    wait("approvalTrace.at(-1)?.state==='ready'&&approvalTrace.at(-1).kind==='question'"
         "&&document.querySelector('.reader-approval-main-title').textContent==='Waiting for your answer'")

    def send_while_checking(replacement, text='my own words'):
        gate.clear()
        pane.change(replacement)
        wait("document.querySelector('.reader-approval-main-title').textContent.startsWith('Checking the question')")
        js('promptInput.focus()')
        client.call('Input.insertText', text=text)
        enter(client)
        # The send is prepared well within this time; the check is still held.
        time.sleep(.5)
        assert not answers
    yield js, wait, pane, gate, answers, screen, harness, send_while_checking
    gate.set()


@pytest.mark.parametrize('approval_browser', ['normal', 'demo'], indirect=True)
@pytest.mark.parametrize('asked', list(QUESTIONS), indirect=True)
def test_an_answer_sent_during_a_check_arrives_once(asked):
    js, wait, _, gate, answers, screen, harness, send = asked
    send('Working 2s\n' + screen)
    gate.set()
    wait("promptInput.value===''||document.querySelector('.toast.on.error')!==null")
    assert answers == [('Which report?', OTHER[harness], 'my own words')]
    assert js("promptInput.value") == ''


@pytest.mark.parametrize('asked', ['codex'], indirect=True)
def test_answer_keeps_the_unsent_quote_and_comment(asked):
    js, wait, _, _, answers, _, harness, _ = asked
    assert js("""readerReply.add({kind:'text',agent:'ApprovalFixture',eventId:'1',role:'assistant',
        text:'A recorded explanation.',comment:'Explain this later.',isCurrent:()=>true})""")
    js("promptInput.value='my own words';sendPrompt()")
    wait('!promptBusy')
    assert answers == [('Which report?', OTHER[harness], 'my own words')]
    assert js('promptInput.value') == ''
    assert js('readerReply.messages.map(q=>[q.text,q.comment])') == [
        ['A recorded explanation.', 'Explain this later.']]


@pytest.mark.parametrize('asked', list(QUESTIONS), indirect=True)
def test_an_answer_never_goes_to_the_question_that_replaced_it(asked):
    js, wait, _, gate, answers, screen, _, send = asked
    send(screen.replace('Which report?', 'Which place?'))
    gate.set()
    wait("document.querySelector('.reader-approval-title').textContent==='Which place?'&&!promptBusy")
    assert answers == []
    assert js("promptInput.value") == 'my own words'
    assert js("document.querySelector('.toast.on.error')?.textContent.startsWith('Not sent')")


@pytest.mark.parametrize('asked', list(QUESTIONS), indirect=True)
def test_a_half_drawn_question_during_the_check_does_not_lose_the_answer(asked, monkeypatch):
    """The check can read a frame without the choices. The question keeps its token."""
    js, wait, pane, gate, answers, screen, harness, send = asked
    old, capture, partial = js('approvalTrace.at(-1).token'), ApprovalCoordinator._capture, []

    async def half_drawn(self, pane):
        snapshot = await capture(self, pane)
        if gate.is_set() and not partial:
            partial.append(True)
            snapshot['text'] = 'Would you like to run'
        return snapshot

    monkeypatch.setattr(ApprovalCoordinator, '_capture', half_drawn)
    send('Working 2s\n' + screen)
    gate.set()
    wait("promptInput.value===''||document.querySelector('.toast.on.error')!==null")
    assert partial and answers == [('Which report?', OTHER[harness], 'my own words')]
    assert js('approvalTrace.findLast(m=>m.token).token') == old


@pytest.mark.parametrize('asked', ['claude'], indirect=True)
@pytest.mark.parametrize('swapped', [False, True])
def test_a_redraw_the_browser_has_not_seen_is_checked_before_sending(asked, swapped, monkeypatch):
    js, wait, pane, gate, answers, screen, _, _ = asked
    capture, changed = ApprovalCoordinator._capture, []

    async def ahead(self, pane):
        snapshot = await capture(self, pane)
        if swapped:
            snapshot['text'] = snapshot['text'].replace('Which report?', 'Which place?')
        elif len(changed) < 2:
            changed.append(True)
            snapshot['text'] = 'Would you like to run'
        return snapshot

    monkeypatch.setattr(ApprovalCoordinator, '_capture', ahead)
    js("promptInput.value='my own words';sendPrompt()")
    wait("!promptBusy")
    assert js("approvalTrace.some(m=>m.state==='changed')")
    assert answers == ([] if swapped else [('Which report?', 3, 'my own words')])
    assert js('promptInput.value') == ('my own words' if swapped else '')


@pytest.mark.parametrize('asked', ['claude'], indirect=True)
def test_a_lost_connection_keeps_the_waiting_answer(asked):
    js, wait, _, gate, answers, screen, _, send = asked
    send('Working 2s\n' + screen)
    js('socket.close()')
    wait('!promptBusy')
    gate.set()
    assert js('promptInput.value') == 'my own words'
    assert answers == []


@pytest.mark.parametrize('asked,after', [*((name, 'replaced') for name in QUESTIONS),
                                         ('claude', 'closed'), ('claude', 'same')], indirect=['asked'])
def test_the_answer_belongs_to_the_question_on_screen_at_enter(asked, after):
    """The check can finish while the send is still being prepared."""
    js, wait, pane, _, answers, screen, harness, _ = asked
    js("""window.begin=beginBackendOperation;
        beginBackendOperation=async(...args)=>{await new Promise(go=>window.prepared=go);return begin(...args)};
        promptInput.value='my own words';void sendPrompt()""")
    seen = js('approvalTrace.length')
    pane.change({'replaced': screen.replace('Which report?', 'Which place?'), 'closed': 'Response received',
                 'same': 'Working 2s\n' + screen}[after])
    wait(f"approvalTrace.slice({seen}).some(m=>m.state==='{'none' if after == 'closed' else 'ready'}')")
    js('prepared()')
    wait('!promptBusy')
    assert answers == ([('Which report?', OTHER[harness], 'my own words')] if after == 'same' else [])
    assert js('promptInput.value') == ('' if after == 'same' else 'my own words')
    assert not pane.keys.exists()


@pytest.mark.parametrize('asked,after', [*((name, 'same') for name in QUESTIONS),
                                         ('claude', 'closed'), ('claude', 'replaced')], indirect=['asked'])
def test_a_terminal_read_as_blank_once_is_checked_again(asked, after, monkeypatch):
    """A resize can clear the terminal for a moment. A question that really closed gets no answer."""
    js, wait, _, gate, answers, screen, harness, send = asked
    capture, blank = ApprovalCoordinator._capture, []

    async def cleared(self, pane):
        snapshot = await capture(self, pane)
        if gate.is_set() and not blank:
            blank.append(True)
            snapshot['text'] = ''
        return snapshot

    monkeypatch.setattr(ApprovalCoordinator, '_capture', cleared)
    seen = js('approvalTrace.length')
    send({'same': 'Working 2s\n' + screen, 'closed': 'Response received',
          'replaced': screen.replace('Which report?', 'Which place?')}[after])
    gate.set()
    wait('!promptBusy')
    assert blank and js(f"approvalTrace.slice({seen}).some(m=>m.state==='none')")
    assert answers == ([('Which report?', OTHER[harness], 'my own words')] if after == 'same' else [])
    assert js('promptInput.value') == ('' if after == 'same' else 'my own words')
