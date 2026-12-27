"""A selection in the workbook is staged in the standard composer."""
import pytest
from test_conversation_review_regressions import cockpit, stable_roster


@pytest.fixture
def staged_sheet(cockpit):
    js, wait, client, _, enable = cockpit
    stable_roster(js)
    enable(count=1)
    js("conversationView.close()")
    js("""(()=>{
      rosterAnnotationEpoch++;
      const agent={name:'ReviewFixture',program:'codex',provider:'openai',running:true,
        act_state:'wait',history_binding:'bound',transcript_path:'/fixture/one.jsonl'};
      liveRosterAgents=[agent];currentAgents=[agent];sessionGroups.get(agent.name).incarnation='b'.repeat(32);
      renderRoster();
      const source=OrreryConversationSource.Source.prototype;
      source.read=async()=>({ok:true,agent:agent.name,mode:'cursor',before:'start',after:'end',
        events:[{id:'xlsx',kind:'text',role:'assistant',text:'show_files',references:[{id:'a'.repeat(32),label:'sales.xlsx',kind:'file'}]}]});
      window.book={pending:true,ok:true,kind:'workbook',label:'sales.xlsx',version:'1',document_path:'/fixture/sales.xlsx',
        sheets:[{name:'Sales!Final',rows:[[['1'],['2']],[['3'],['','B1*2']]]},{name:'Sales',rows:[[['1']]]}]};
      source.reference=async()=>{window.loaded=book.version;return structuredClone(book);};
    })()""")
    js("conversationView.open()")
    wait("!!document.querySelector('.conversation-file')")
    js.press('.conversation-file')
    wait("!!document.querySelector('.workbook td')")
    for action,index in [('mousePressed',0),('mouseReleased',3)]:
        x,y=js(f"(()=>{{const r=document.querySelectorAll('.workbook td')[{index}].getBoundingClientRect();return [r.x+10,r.y+10]}})()")
        client.call('Input.dispatchMouseEvent',type=action,x=x,y=y,button='left',clickCount=1)
    wait("document.querySelector('.workbook aside').textContent.includes('A1:B2')")
    js.press('.conversation-preview-edit-markdown')
    client.call('Input.insertText', text='Change A1 to 45')
    assert js("document.querySelector('.pin-line textarea').value==='Change A1 to 45'")
    assert js("!!document.querySelector('.workbook [data-pin]')")
    assert js("document.querySelector('.pin-card .pin-line').innerText.includes('Sales!Final!A1:B2')")
    return js, wait


def test_send_keeps_sheet_and_highlights_update(staged_sheet):
    js, wait = staged_sheet
    js("""window.tableView=document.querySelector('.workbook');
      book.pending=false;book.sheets[0].rows[1][1][0]='4';""")
    wait("document.querySelectorAll('.workbook td')[3].textContent==='4' && !promptSendBtn.disabled")
    js.press()
    wait("!promptBusy && !pinDeck.reader.hasReference && packets.some(p=>p.type==='submit-prompt')")
    assert js("tableView.isConnected && tableView.getClientRects().length>0")
    js("""window.workState=state=>{
      for(const list of [liveRosterAgents,currentAgents])for(const a of list)a.act_state=state;
      document.dispatchEvent(new Event('oc:reader-activity'));
    }; workState('work')""")
    js("book.version='2';book.sheets[0].rows[0][0][0]='45';workState('wait')")
    wait("tableView.querySelector('td[data-changed]')?.textContent==='45'")
    assert js("tableView.isConnected && tableView.querySelectorAll('td[data-changed]').length===1")


@pytest.mark.parametrize('insert', [False, True])
def test_workbook_range(staged_sheet, insert):
    js, wait = staged_sheet
    if insert:
        js("book.sheets[0].rows.unshift([['New']]); book.version='2'; book.pending=false")
        wait("window.loaded==='2'")
        assert js("document.querySelector('.workbook td').textContent==='1'")
        assert js("document.querySelector('.workbook small').textContent.includes('New version')")
        assert not js("document.querySelector('.workbook small').textContent.includes('Calculating')")
    else:
        js("book.sheets[0].rows[1][1][0]='4'; book.pending=false")
        wait("document.querySelectorAll('.workbook td')[3].textContent==='4'")
    assert js("document.querySelector('.workbook td').dataset.pin==='1'")
    js.press('.workbook nav button:last-child')
    assert js("!document.querySelector('.workbook [data-pin]')")
    js.press('.workbook nav button')
    assert js("document.querySelector('.workbook td').dataset.pin==='1'")
    js.press('.pin-line .pin-remove')
    wait("!document.querySelector('.workbook [data-pin]')")
    if insert:
        wait("document.querySelector('.workbook td').textContent==='New'")
        assert js("document.querySelector('.workbook small').hidden")


@pytest.mark.parametrize('failure', ["throw Error('Offline')", "return {ok:false,error:'preview_unavailable'}"])
def test_workbook_retry_keeps_comments(staged_sheet, failure):
    js, wait = staged_sheet
    js("""window.originalRead=OrreryConversationSource.Source.prototype.reference;
        OrreryConversationSource.Source.prototype.reference=async()=>{""" + failure + "}")
    wait("!!document.querySelector('.workbook small button')")
    assert js("document.querySelector('.workbook small button').textContent==='Retry'")
    assert not js("document.querySelector('.workbook small').textContent.includes('Calculating')")
    assert js("document.querySelector('.workbook td[data-pin]').textContent==='1'")
    js("OrreryConversationSource.Source.prototype.reference=originalRead")
    js.press('.workbook small button')
    wait("document.querySelector('.workbook small').textContent==='Calculating…'")
    js("book.pending=false;book.sheets[0].rows[1][1][0]='4'")
    wait("document.querySelectorAll('.workbook td')[3].textContent==='4'")
    assert js("document.querySelector('.workbook small').hidden")
    assert js("document.querySelector('.pin-line textarea').value==='Change A1 to 45'")
