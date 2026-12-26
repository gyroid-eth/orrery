"""An unfinished note stays with its conversation and file (from the pre-merge audit).

Only generated agents, a fake local send path and generated PDFs, with actual Reader JS.
"""
import pytest,time,json
from pdf_draft_audit_fixture import pdf_edit,cockpit
from test_pdf_drafts import write_note,CLOSE,EDITOR,TYPE
from test_conversation_pdf_edit import add_note,NOTES
MARK='fixture_DRAFT_for_A'
def log(kind,x):print('ISO',kind,json.dumps(x,ensure_ascii=False),flush=True)
def snap(js,prefix='document'):
    return js("""(()=>{const root="""+prefix+""",e=root.querySelector('.conversation-pdf-region-editor'),t=e?.querySelector('textarea'),edit=root.querySelector('.conversation-preview-add-pdf-note');return {session:activeSession(),value:t?.value,shown:e&&!e.hidden&&getComputedStyle(e).visibility==='visible',notes:document.querySelectorAll('.pin-line').length,pressed:edit?.getAttribute('aria-pressed'),focus:document.activeElement===t,uploads:window.edit.uploads.length,sends:packets.filter(p=>p.type==='submit-prompt').length};})()""")
def goto(js,wait,root,number=0,openedit=True):
    js(f"{root}.querySelectorAll('.conversation-files .conversation-file')[{number}].click()")
    wait(f"{root}.querySelector('.conversation-preview-add-pdf-note')!==null")
    time.sleep(.13)
    initial=snap(js,root)
    if openedit:
        if initial.get('pressed')!='true':js(f"{root}.querySelector('.conversation-preview-add-pdf-note').click()")
        wait(f"""{root}.querySelector('[data-page="1"] img')?.naturalWidth===600""")
        time.sleep(.14)
    return initial

def split(js,wait):
    js("""(()=>{
      const other={...currentAgents.find(x=>x.name==='ReviewFixture'),name:'OtherFixture',transcript_path:'/fixture/other.jsonl'};
      liveRosterAgents=[liveRosterAgents[0],other];currentAgents=[currentAgents[0],other];
      createPane(other.name,{paneId:'%902',windowId:'@902',width:80,height:20,alternateOn:true,mouseTracking:false});
      sessionGroups.get(other.name).incarnation='e'.repeat(32);
      renderRoster();replaceSplitSessions(['ReviewFixture','OtherFixture']);splitVisible=true;focusSplitSession('ReviewFixture');
    })()""")
    wait("document.querySelectorAll('.split-cell').length===2&&stageFitFrame===null")
    js("""window.cell=i=>document.querySelectorAll('.split-cell')[i];focusSplitSession('OtherFixture');conversationView.open()""")
    wait("cell(1).querySelector('.conversation-files .conversation-file')!==null")
    time.sleep(.2)

@pytest.mark.parametrize('same',[True,False])
@pytest.mark.parametrize('context',['two_files','two_agents','already_open'])
def test_other_pdf(pdf_edit,context,same):
    js,wait,client,drag,at=pdf_edit
    js("window.signatures={b:'d'.repeat(64),c:'d'.repeat(64)}" if not same else "window.signatures={}")
    write_note(js,wait,drag,MARK)
    if context=='already_open':
        split(js,wait)
        goto(js,wait,'cell(1)')
        before=snap(js,'cell(1)')
        log('simultaneous', [before,snap(js,'cell(0)')])
        assert not before.get('value')
        js("cell(0).querySelector('.conversation-preview-close').click()")
        js("cell(1).querySelector('.conversation-preview-close').click()")
    else:
        js(CLOSE)
        if context=='two_agents':split(js,wait)
    root='document' if context=='two_files' else 'cell(1)'
    pre=goto(js,wait,root,1 if context=='two_files' else 0)
    post=snap(js,root)
    log([context,same], [pre,post])
    if context!='two_files' and post.get('value')==MARK:
        js("cell(1).querySelector('.conversation-pdf-region-add').click()")
        time.sleep(.2)
        log('after Add',js("[pinDeck.reader.document?.agent,pinDeck.reader.document?.quotes?.[0]?.comment,promptTarget.textContent,promptSendBtn.disabled]"))
        js.press()
        time.sleep(.5)
        log('after explicit send',js("""[packets.filter(p=>p.type==='submit-prompt').map(p=>[p.paneId,p.data.includes('fixture_DRAFT_for_A')]),edit.uploads.map(x=>atob(x.data).includes('fixture_DRAFT_for_A'))]"""))
    assert post.get('value','')=='' and post['sends']==0



def test_change_pdf_while_editing_then_delete_old(pdf_edit):
    """The note is removed while its text waits for a new place in the changed PDF."""
    js,wait,client,drag,at=pdf_edit
    write_note(js,wait,drag,'old')
    add_note(js,wait,'old',1)
    js("document.querySelector('.pin-number').click()")
    wait(f"!{EDITOR}.hidden")
    js(f"{TYPE}.value='{MARK}';{TYPE}.dispatchEvent(new Event('input',{{bubbles:true}}))")
    js(CLOSE)
    js("window.signatures={a:'d'.repeat(64)}")
    goto(js,wait,'document')
    assert snap(js)['value']==MARK
    js("document.querySelector('[aria-label=\"Remove document note 1\"]').click()")
    wait(f"{NOTES}===0")
    after=snap(js)
    js(CLOSE)
    initial=goto(js,wait,'document',0,False)
    log('discard changed PDF',[after,initial])
    assert initial['pressed']=='false' and not initial.get('value')
