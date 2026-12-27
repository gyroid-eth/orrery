"""A PDF's heading: every action is its own icon in one tray, at any width."""
import pytest

from test_conversation_pdf_edit import pdf_edit
from test_conversation_review_regressions import cockpit

BOUND = """(() => {
  const agent={...currentAgents[0],project_key:'/fixture/project',history_session_id:'session-one'};
  rosterAnnotationEpoch++;liveRosterAgents=[agent];currentAgents=[agent];
  const prior=window.fetch;
  window.fetch=(input,options)=>String(input.url??input).includes('/telemetry/agents')
    ?Promise.resolve(Response.json({agents:[{...agent}]})):prior(input,options);
  window.OrreryPrefs={...OrreryPrefs,rev:1};
  OrreryConversationSource.Source.prototype.read=async()=>({ok:true,agent:'ReviewFixture',mode:'cursor',before:'start',after:'end',
    events:[{id:'pdf',ts:'2026-12-24T00:00:00Z',kind:'text',role:'assistant',text:'Paper',
      references:[{id:'a'.repeat(32),label:'paper.pdf',kind:'file',pdf_location:'1'.repeat(64)}]}]});
  conversationView.close();conversationView.open();
})()"""
CHIP = "document.querySelector('.conversation-files .conversation-file')"
ACTIONS = ['Reply with reference', 'Full screen PDF', 'Add notes', 'Reveal in file manager', 'Read aloud']


def open_heading(pdf_edit, width, *, pinnable=False, voice=True):
    js, wait, client, _, _ = pdf_edit
    client.call('Emulation.setDeviceMetricsOverride', width=width, height=900, deviceScaleFactor=1, mobile=False)
    if not voice:
        js('window.OrreryPdfSpeech=null')
    js(BOUND.replace("after:'end',", "after:'2'.repeat(24)+':9',file_pin_scope:'d'.repeat(64),")
       .replace("id:'pdf',", "id:'7',").replace('pdf_location:', "file_pin_key:'c'.repeat(64),pdf_location:")
       if pinnable else BOUND)
    wait(CHIP + '!==null')
    js(CHIP + '.click()')
    wait("document.querySelector('.conversation-reveal')!==null")
    wait("new Promise(r=>setTimeout(()=>r(true),300))")
    return js


@pytest.mark.parametrize('width', [1440, 900, 700])
def test_every_action_is_a_separate_icon_that_nothing_covers(pdf_edit, width):
    check_heading(open_heading(pdf_edit, width), ACTIONS)


@pytest.mark.parametrize('voice', [True, False], ids=['read-aloud', 'no-voice'])
@pytest.mark.parametrize('width', [1440, 900, 700])
def test_the_pin_keeps_the_pdf_actions_in_order(pdf_edit, width, voice):
    js = open_heading(pdf_edit, width, pinnable=True, voice=voice)
    check_heading(js, ACTIONS[:3] + ['Pin file to this conversation', 'Reveal in file manager'] + ['Read aloud'] * voice)


def check_heading(js, actions):
    state = js("""(() => {
      const box=e=>{const r=e.getBoundingClientRect();return [r.left,r.top,r.right,r.bottom];};
      const head=document.querySelector('.conversation-preview-head');
      return {head:box(head),title:box(head.querySelector('.conversation-preview-title')),
        buttons:[...head.querySelectorAll('.oc-tray > button')].map(b=>({label:b.getAttribute('aria-label'),
          text:b.textContent.trim(),box:box(b)}))};
    })()""")
    assert [b['label'] for b in state['buttons']] == actions + ['Close preview']
    assert all(b['text'] == '' for b in state['buttons'])
    left, top, right, bottom = state['head']
    boxes = [b['box'] for b in state['buttons']]
    assert all(left <= b[0] and top <= b[1] and b[2] <= right and b[3] <= bottom for b in boxes)
    placed = boxes + [state['title']]
    for i, a in enumerate(placed):
        for b in placed[i + 1:]:
            assert a[2] <= b[0] + 1 or b[2] <= a[0] + 1 or a[3] <= b[1] + 1 or b[3] <= a[1] + 1
