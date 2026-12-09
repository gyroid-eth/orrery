"""A Reader card that asks for a person counts the agent as needing one."""
import json
from pathlib import Path
import re
import shutil
import subprocess

import pytest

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
const rows=[{name:'Wait',running:true,act_state:'wait'},{name:'Work',running:true,act_state:'work'},
  {name:'Asked',running:true,act_state:'question'},{name:'Off',running:false,act_state:'wait'},
  {name:'Other',running:true,act_state:'wait'}];
const states=()=>rows.map(row=>row.act_state);
applyReaderWaits(rows);const first=states();
applyReaderWaits(rows);const again=states();
waits=new Map();applyReaderWaits(rows);
console.log(JSON.stringify([first,again,states()]));
'''
    result = subprocess.run([node, '-e', script], capture_output=True, text=True, check=True)
    shown = ['ask', 'question', 'question', 'wait', 'wait']
    assert json.loads(result.stdout) == [shown, shown, ['wait', 'work', 'question', 'wait', 'wait']]


def test_a_terminal_review_card_counts_in_need_you(approval_browser):  # noqa: F811
    js, wait, _, pane, state = approval_browser
    state['agents_override'] = [dict(name='ApprovalFixture', program='claude', provider='anthropic',
                                     running=True, act_state='wait', history_binding='bound')]
    pane.change(FOLDED_EDIT)
    wait("document.querySelector('.reader-approval-main-title').textContent.startsWith('Approval needs')")
    wait("document.getElementById('needCount').textContent==='1'&&!document.getElementById('needChip').hidden")
    wait("currentAgents[0].act_state==='ask'&&tiles.get('ApprovalFixture').classList.contains('ask')")
    pane.change('Response received\nWaiting.')
    wait("document.getElementById('needChip').hidden&&currentAgents[0].act_state==='wait'")
