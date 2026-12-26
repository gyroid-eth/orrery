"""Storage and lifecycle checks in the isolated Cockpit fixture, not a real send."""
import pytest,time,json
from test_conversation_pdf_edit import pdf_edit,cockpit,NOTES,add_note,send
from test_pdf_drafts import write_note,CLOSE,EDITOR,TYPE,REOPEN
from test_pdf_draft_isolation import log,snap,goto,MARK
CANCEL=EDITOR+".querySelector('.conversation-pdf-region-cancel-note').click()"
ADD=EDITOR+".querySelector('.conversation-pdf-region-add').click()"
def monitor(js):
    js("""(()=>{
      window.outward=[];
      const mark='fixture_DRAFT_for_A',inspect=(k,data)=>{try{if(JSON.stringify(data).includes(mark))outward.push(k)}catch(_){}};
      const store=Storage.prototype.setItem;
      Storage.prototype.setItem=function(k,v){inspect('storage',[k,v]);return store.call(this,k,v)};
      const fetch0=window.fetch;window.fetch=function(...a){inspect('fetch',a);return fetch0.apply(this,a)};
      const send0=window.send;window.send=function(...a){inspect('send',a);return send0.apply(this,a)};
      for(const k of ['debug','info','warn','error','log']){
        const emit=console[k];console[k]=function(...a){inspect('console',a);return emit.apply(this,a)}
      }
      const put=IDBObjectStore.prototype.put,add=IDBObjectStore.prototype.add;
      IDBObjectStore.prototype.put=function(...a){inspect('idb-put',a);return put.apply(this,a)};
      IDBObjectStore.prototype.add=function(...a){inspect('idb-add',a);return add.apply(this,a)};
    })()""")
def check(js):
    return js("""[outward,JSON.stringify([localStorage,sessionStorage,packets,edit.requests,edit.uploads]).includes('fixture_DRAFT_for_A')]""")

@pytest.mark.parametrize('act',['add','send','cancel','remove','chip-remove','remove-closed','send-with-edit','cancel-restore','update-reopened'])
def test_lifecycle(pdf_edit,act):
    js,wait,client,drag,at=pdf_edit
    monitor(js)
    write_note(js,wait,drag,MARK)
    if act=='cancel':js(CANCEL)
    elif act=='cancel-restore':
        js(CLOSE);initial=goto(js,wait,'document');state=snap(js)
        log('auto',[initial,state])
        assert state['value']==MARK and state['pressed']=='true' and state['shown']
        js(CANCEL)
    else:
        add_note(js,wait,'saved-comment' if act in ('remove-closed','send-with-edit','update-reopened') else MARK,1)
        if act=='send':send(js,wait,1)
        if act=='chip-remove':js("document.querySelector('[aria-label=\"Remove document note 1\"]').click()")
        if act in ('remove','remove-closed','send-with-edit','update-reopened'):
            js("document.querySelector('.pin-number').click()");wait(f"!{EDITOR}.hidden")
            js(f"{TYPE}.value='{MARK}';{TYPE}.dispatchEvent(new Event('input',{{bubbles:true}}))")
            if act=='remove':js(EDITOR+".querySelector('.conversation-pdf-region-remove-note').click()")
            if act=='send-with-edit':
                reply=send(js,wait,1)
                log('sent live edit', ['saved-comment' in str(reply),MARK in str(reply),snap(js)])
                assert MARK in str(reply) and 'saved-comment' not in str(reply)
                assert js(NOTES)==0
            if act=='update-reopened':
                js(CLOSE);goto(js,wait,'document')
                log('reopened-edited',snap(js))
                js(ADD);time.sleep(.14)
                js.press();time.sleep(.45)
                log('edited send',js("[edit.sends,pinDeck.reader.document?.quotes?.[0]?.comment,document.querySelector('.pin-number')?.title]"))
    js(CLOSE)
    if act=='remove-closed':
        js("document.querySelector('[aria-label=\"Remove document note 1\"]').click()")
        wait(f'{NOTES}===0')
    before=snap(js)
    initial=goto(js,wait,'document')
    after=snap(js)
    log(act,[before,initial,after,check(js)])
    if act not in ('send','update-reopened','send-with-edit'):assert check(js)==[[],False]
    assert not after.get('value') and not after.get('shown')
    if act=='update-reopened':assert js("edit.sends===1")
    # Nothing opens by itself for a note removed from the reply box.
    if act=='remove-closed':assert initial.get('pressed')!='true'

def test_restore_focus_and_visibility(pdf_edit):
    js,wait,client,drag,at=pdf_edit
    monitor(js)
    write_note(js,wait,drag,MARK)
    js(CLOSE)
    assert check(js)==[[],False]
    initial=goto(js,wait,'document')
    data=snap(js)
    log('open-edit',[initial,data,js("""[document.querySelector('.conversation-preview-add-pdf-note').title,document.querySelector('.conversation-pdf-region-status').textContent,document.activeElement.tagName]""")])
    assert data['value']==MARK and data['shown'] and data['pressed']=='true' and data['sends']==0
    js("document.querySelector('.conversation-preview-add-pdf-note').click()")
    assert js("document.querySelector('.conversation-pdf-edit').hidden")
    js("document.querySelector('.conversation-preview-add-pdf-note').click()")
    assert snap(js)['value']==MARK and check(js)==[[],False]
