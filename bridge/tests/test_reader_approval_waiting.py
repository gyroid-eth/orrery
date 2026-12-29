"""A Reader card that asks for a person counts the agent as needing one."""
import asyncio
import json
from pathlib import Path
import re
import shutil
import subprocess

import pytest

from reader_approval import ApprovalCoordinator
from test_reader_approval import Bridge, hermes_question
from test_reader_approval_browser import approval_browser, fake_pane  # noqa: F401 (fixtures)

BRIDGE = Path(__file__).resolve().parents[1]
# The end of a folded Claude Code 2.1.340 edit approval, which has no card body
# the bridge can answer.
FOLDED_EDIT = '''  60 +line 059: the replacement text of this long paragraph
 ╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌
 Do you want to make this edit to notes.txt?
 ❯ 1. Yes
   2. Yes, and switch to accept edits (auto-approve file edits) for this
      session (shift+tab)
   3. No
 ↑ 104 more lines
 Tab to amend · Esc to cancel'''
OLD_PROMPT = 'Previous command printed:\nDo you want to proceed?\nResponse received\nWaiting.'


def test_terminal_card_marks_only_the_current_menu(tmp_path):
    async def inspect_screens():
        bridge = Bridge(tmp_path)
        bridge.command = 'claude'
        coordinator = ApprovalCoordinator(bridge)
        current = FOLDED_EDIT.replace('Tab to amend · Esc to cancel',
                                      'tab to amend · ctrl+x r to report unwanted prompt · esc to cancel')
        for screen, menu in [(OLD_PROMPT, False), (FOLDED_EDIT, True), (current, True),
                             (current.replace('ctrl+x r', 'ctrl+x z'), False),
                             (FOLDED_EDIT + '\nResponse received\nWaiting.', False)]:
            bridge.screen = screen
            card = await coordinator.inspect('%1', 'peer')
            assert card['state'] == 'terminal'
            assert card.get('menu', False) is menu

    asyncio.run(inspect_screens())


def test_antigravity_prompt_alone_is_not_a_menu(tmp_path):
    async def inspect_screen():
        async def harness(_):
            return 'agy'

        bridge = Bridge(tmp_path)
        bridge.command = 'agy'
        bridge.screen = 'Previous output:\nRun this command?\nauto · Example Model · low'
        card = await ApprovalCoordinator(bridge, harness_resolver=harness).inspect('%1', 'peer')
        assert card['state'] == 'none'

    asyncio.run(inspect_screen())


def test_roster_state_follows_the_cards_and_returns_to_telemetry():
    node = shutil.which('node')
    if not node:
        pytest.skip('node is not installed')
    source = (BRIDGE / 'cockpit.html').read_text()
    function = re.search(r'^function applyReaderWaits\(agents\)\{.*?^\}', source, re.M | re.S)[0]
    script = '''
let waits=new Map([['Wait','ask'],['Work','question'],['Asked','ask'],['Off','ask']]);
const readerApproval={waiting:()=>waits};
''' + function + '''
const rows=[{name:'Wait',running:true,act_state:'wait',act_disp:'work'},{name:'Work',running:true,act_state:'work',act_disp:'work'},
  {name:'Asked',running:true,act_state:'question'},{name:'Off',running:false,act_state:'wait'},
  {name:'Other',running:true,act_state:'wait'}];
const states=()=>rows.map(row=>row.act_state),shownStates=()=>rows.map(row=>row.act_disp??row.act_state);
const first=applyReaderWaits(rows);const shown=states(),display=shownStates();
waits.delete('Asked');waits.delete('Off');
const again=applyReaderWaits(rows);const stillShown=states();
waits=new Map();const cleared=applyReaderWaits(rows);
console.log(JSON.stringify([first,shown,again,stillShown,cleared,states(),display,shownStates()]));
'''
    result = subprocess.run([node, '-e', script], capture_output=True, text=True, check=True)
    shown = ['ask', 'question', 'question', 'wait', 'wait']
    assert json.loads(result.stdout) == [True, shown, False, shown, True,
                                         ['wait', 'work', 'question', 'wait', 'wait'],
                                         shown, ['work', 'work', 'question', 'wait', 'wait']]


def test_only_the_current_terminal_menu_counts_in_need_you(approval_browser):  # noqa: F811
    js, wait, _, pane, state = approval_browser
    pane.change('Response received\nWaiting.')
    wait("document.querySelector('.reader-approval').hidden")
    state['agents_override'] = [dict(name='ApprovalFixture', program='claude', provider='anthropic',
                                     running=True, act_state='wait', history_binding='bound')]
    js('pollAgents()')
    wait("currentAgents[0].act_state==='wait'&&document.getElementById('needChip').hidden")

    js('window.beforeInspect=approvalTrace.length')
    pane.change(OLD_PROMPT)
    wait("approvalTrace.length>beforeInspect&&approvalTrace.at(-1).state==='terminal'")
    assert js("document.getElementById('needChip').hidden&&currentAgents[0].act_state==='wait'"
              "&&!tiles.get('ApprovalFixture').classList.contains('ask')")

    js('window.beforeInspect=approvalTrace.length')
    pane.change(FOLDED_EDIT)
    wait("approvalTrace.length>beforeInspect&&approvalTrace.at(-1).state==='terminal'")
    wait("document.getElementById('needCount').textContent==='1'&&!document.getElementById('needChip').hidden")
    wait("currentAgents[0].act_state==='ask'&&tiles.get('ApprovalFixture').classList.contains('ask')")
    pane.change(OLD_PROMPT)
    wait("document.getElementById('needChip').hidden&&currentAgents[0].act_state==='wait'")


def test_refused_question_answer_keeps_need_you_until_the_question_closes(approval_browser):  # noqa: F811
    js, wait, _, pane, state = approval_browser
    pane.change('Response received\nWaiting.')
    wait("document.querySelector('.reader-approval').hidden")
    state['agents_override'] = [dict(name='ApprovalFixture', program='hermes', provider='openai',
                                     running=True, act_state='wait', history_binding='bound')]
    js('pollAgents()')
    wait("currentAgents[0].act_state==='wait'&&document.getElementById('needChip').hidden")

    pane.change(hermes_question(other=True))
    wait("approvalTrace.at(-1)?.state==='ready'&&approvalTrace.at(-1).kind==='question'")
    needs_answer = ("currentAgents[0].act_state==='question'"
                    "&&tiles.get('ApprovalFixture').classList.contains('question')"
                    "&&!document.querySelector('.reader-approval').hidden"
                    "&&!document.getElementById('needChip').hidden"
                    "&&document.getElementById('needCount').textContent==='1'")
    wait(needs_answer)

    js("""window.beforeAnswer=approvalTrace.length;
        window.needChipChanges=0;
        new MutationObserver(changes=>{needChipChanges+=changes.length;})
          .observe(document.getElementById('needChip'),{attributeFilter:['hidden']});
        promptInput.value='line one\\nline two';sendPrompt()""")
    assert js("approvalTrace[beforeAnswer]?.state==='refused'&&approvalTrace[beforeAnswer].retryable")
    assert not pane.keys.exists()
    assert js(needs_answer)
    wait("approvalTrace.at(-1)?.state==='ready'")
    assert js("approvalTrace.slice(beforeAnswer).map(frame=>frame.state)") == ['refused', 'ready']
    assert js('needChipChanges') == 0

    pane.change('Response received\nWaiting.')
    wait("document.querySelector('.reader-approval').hidden")
    wait("currentAgents[0].act_state==='wait'&&document.getElementById('needChip').hidden")
    assert not pane.keys.exists()
