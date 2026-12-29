"""Several Antigravity questions in one dialog, answered on the card one after another.

The key hint depends on the question and on the focused row. The dialog below draws the
same rows and reacts to the same keys as Antigravity 1.6.5.
"""
import asyncio
import json

import pytest

import approval_fixture
from approval_fixture import fake_pane  # noqa: F401
from question_screen import parse_agy_question, question_candidate
from test_reader_approval_agy_cards import coordinator
from test_reader_approval_browser import approval_browser, enter  # noqa: F401

DIALOG = r'''
const fs=require('fs'),file=process.argv[2],questions=JSON.parse(JSON.parse(fs.readFileSync(file,'utf8')).text);
let at=0,done=false;
const states=questions.map(()=>({row:0,on:new Set(),text:'',writing:false}));
function draw(){
  const lines=[];
  if(done)lines.push('Thanks for the answers.','','─'.repeat(40),'>','─'.repeat(40),'? for shortcuts');
  else{
    const q=questions[at],s=states[at],last=at===questions.length-1,submit=last&&at?'Submit All':'Submit';
    lines.push('Question','─'.repeat(80),'',`Question ${at+1}/${questions.length}: ${q.title}`,'');
    [...q.options,'Write-in...'].forEach((label,i)=>lines.push((i===s.row?'> ':'  ')+(i+1)+'. '+
      (q.multiple&&i<q.options.length?(s.on.has(i)?'[x] ':'[ ] '):'')+label));
    if(s.writing)lines.push('','  Your answer:','  '+s.text,'','  enter '+submit+' · esc Back');
    else lines.push('','  '+['↑/↓ Navigate',at&&'← Back',!last&&'→ Next',q.multiple&&'space Toggle',
      'enter '+(s.row===q.options.length?'Write-in':q.multiple||last&&at?submit:'Select'),'esc Skip'].filter(Boolean).join(' · '));
    lines.push('accept-edits · Gemini 4 Neon (Low) · low');
  }
  process.stdout.write('\x1b[2J\x1b[H'+lines.join('\r\n'));
}
function answer(value){
  states[at].answer=value;
  if(at<questions.length-1)at++;
  else{done=true;fs.writeFileSync(file+'.result',JSON.stringify(states.map(s=>s.answer)));}
}
process.stdin.setRawMode(true);process.stdin.resume();draw();
process.on('SIGWINCH',draw);process.on('SIGUSR2',draw);
process.stdin.on('data',data=>{
  let text=data.toString();
  while(text&&!done){
    const q=questions[at],s=states[at],paste=/^\x1b\[200~([^]*?)\x1b\[201~/.exec(text),arrow=/^\x1b(?:\[|O)([ABCD])/.exec(text);
    const key=paste||arrow?'':text[0];text=text.slice((paste||arrow||[text[0]])[0].length);
    if(s.writing){if(paste)s.text+=paste[1];else if(key==='\r'){s.writing=false;answer(s.text);}}
    else if(arrow)({A:()=>s.row=Math.max(0,s.row-1),B:()=>s.row=Math.min(q.options.length,s.row+1),
      C:()=>at=Math.min(questions.length-1,at+1),D:()=>at=Math.max(0,at-1)})[arrow[1]]();
    else if(key===' '&&q.multiple&&s.row<q.options.length)s.on.has(s.row)?s.on.delete(s.row):s.on.add(s.row);
    else if(key==='\r'){
      if(s.row===q.options.length)s.writing=true;
      else answer(q.multiple?[...s.on].sort().map(i=>q.options[i]):q.options[s.row]);
    }
  }
  draw();
});
'''
HEAD = 'Question\n' + '─' * 40 + '\n\nQuestion {}: Which report?\n\n'
STATUS = '\naccept-edits · Gemini 4 Neon (Low) · low'


def screen(place, hint, *, boxes=False, row=1, rest=''):
    labels = ['[ ] Summary', '[x] Detailed'] if boxes else ['Summary', 'Detailed']
    rows = ['> ' * (n == row) or '  ' for n in (1, 2, 3)]
    return (HEAD.format(place) + '\n'.join(f'{mark}{n}. {label}' for n, (mark, label)
            in enumerate(zip(rows, [*labels, 'Write-in...']), 1)) + rest + '\n\n  ' + hint + STATUS)


@pytest.mark.parametrize('place,hint,boxes,row', [
    ('1/3', '↑/↓ Navigate · → Next · enter Select · esc Skip', False, 1),
    ('2/3', '↑/↓ Navigate · ← Back · → Next · enter Select · esc Skip', False, 2),
    ('3/3', '↑/↓ Navigate · ← Back · enter Submit All · esc Skip', False, 1),
    ('1/3', '↑/↓ Navigate · → Next · enter Write-in · esc Skip', False, 3),
    ('1/3', '↑/↓ Navigate · → Next · space Toggle · enter Submit · esc Skip', True, 1),
    ('3/3', '↑/↓ Navigate · ← Back · space Toggle · enter Submit All · esc Skip', True, 2),
    ('1/1', '↑/↓ Navigate · space Toggle · enter Write-in · esc Skip', True, 3),
    ('1/1', '↑/↓ Navigate · enter Select · esc Later', False, 1),
    ('1/1', '↑/↓ Navigate · enter Select · esc Skip · ctrl+r Review artifact', False, 1),
])
def test_the_hint_of_each_question_and_row_gets_a_card(place, hint, boxes, row):
    card = parse_agy_question(screen(place, hint, boxes=boxes, row=row))
    assert (card['mode'], card['multiple'], card['selected']) == ('choice', boxes, row)
    assert f"{card['position'] + 1}/{card['count']}" == place
    assert [choice['label'] for choice in card['choices']] == ['Summary', 'Detailed', 'Write-in...']
    assert question_candidate(hint)
    # The boxes and the hint must agree.
    assert parse_agy_question(screen(place, hint, boxes=not boxes, row=row)) is None


@pytest.mark.parametrize('boxes', [False, True])
def test_a_hint_cut_before_its_selector_keys_takes_the_kind_from_the_boxes(boxes):
    card = parse_agy_question(screen('2/3', '↑/↓ Navigate · ← Back · → Ne', boxes=boxes))
    assert card['multiple'] is boxes


def test_the_answer_editor_of_the_last_question_gets_a_card():
    card = parse_agy_question(screen('3/3', 'enter Submit All · esc Back', row=3, rest='\n\n  Your answer:\n  Both of them'))
    assert (card['mode'], card['draft']) == ('other', 'Both of them')


@pytest.mark.parametrize('row,keys', [(2, ['Enter']), (3, ['Up', 'Enter'])])
def test_choices_are_submitted_from_the_write_in_row_too(tmp_path, row, keys):
    async def run():
        hint = 'enter Write-in' if row == 3 else 'enter Submit'
        approvals, state = coordinator(tmp_path, screen(
            '1/2', f'↑/↓ Navigate · → Next · space Toggle · {hint} · esc Skip', boxes=True, row=row))
        owner = object()
        card = await approvals.inspect('%3', owner)
        result = await approvals.answer('%3', owner, card['token'], [2], 'operation-1')
        assert result['state'] == 'sent' and state['keys'] == [keys]

    asyncio.run(run())


@pytest.fixture
def dialog(monkeypatch):
    """Runs before the pane starts, so the pane shows this dialog."""
    async def harness(self, pane):
        return 'agy' if pane == self.pane else None

    start = approval_fixture.FakePane.__init__
    questions = [dict(title='Would you like a short report?', options=['Short', 'Complete']),
                 dict(title='Which parts?', options=['Tables', 'Figures', 'Notes'], multiple=True),
                 dict(title='Where should it go?', options=['Mail', 'Folder'])]
    monkeypatch.setattr(approval_fixture, 'TUI', DIALOG)
    monkeypatch.setattr(approval_fixture.FakePane, 'harness', harness)
    monkeypatch.setattr(approval_fixture.FakePane, '__init__',
                        lambda self, directory, text: start(self, directory, json.dumps(questions)))


def test_three_questions_are_answered_on_the_card(dialog, approval_browser):  # noqa: F811
    js, wait, client, pane, _ = approval_browser
    title = "document.querySelector('.reader-approval-title').textContent"

    def ready(text):
        wait(f"{title}==={json.dumps(text)}&&approvalTrace.at(-1)?.state==='ready'"
             "&&document.querySelector('.reader-approval-choices [data-choice]')?.disabled===false")

    def press(choice):
        js(f"document.querySelector('.reader-approval-choices [data-choice=\"{choice}\"]').click()")

    ready('Would you like a short report?')
    press(2)
    ready('Which parts?')
    press(1)
    press(3)
    js("[...document.querySelectorAll('.reader-approval-choices button')].find(b=>b.textContent==='Submit choices').click()")
    ready('Where should it go?')
    js('promptInput.focus()')
    client.call('Input.insertText', text='The shared shelf')
    enter(client)
    wait("document.querySelector('.reader-approval').hidden&&promptInput.value===''")
    assert json.loads(pane.result.read_text()) == ['Complete', ['Tables', 'Notes'], 'The shared shelf']
