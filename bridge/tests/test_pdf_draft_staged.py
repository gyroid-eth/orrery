"""Same pre-existing Add-then-re-edit on both sides of the patch."""
import pytest,time,json
from test_conversation_pdf_edit import cockpit,pdf_edit,add_note,EDITOR,NOTES
close="document.querySelector('.conversation-preview-close').click()"
openpdf="document.querySelector('.conversation-files .conversation-file').click()"
field=EDITOR+".querySelector('textarea')"
@pytest.mark.parametrize('route',['save-now','send-editing','close-then-edit','restore'])
def test_staged(pdf_edit,route):
    js,wait,client,drag,at=pdf_edit
    drag(1,(800,1300),(4700,1300));wait(f"!{EDITOR}.hidden")
    add_note(js,wait,'version-one',1)
    js("window.warnings=[];window.confirm=msg=>{warnings.push(msg);return false}")
    js("document.querySelector('.pin-number').click()");wait(f"!{EDITOR}.hidden")
    js(f"{field}.value='version-two';{field}.dispatchEvent(new Event('input',{{bubbles:true}}))")
    if route in ('close-then-edit','restore'):
        js(close);js(openpdf)
        wait("!!document.querySelector('.conversation-preview-add-pdf-note')")
        time.sleep(.25)
        if route=='restore':
            wait(f"{EDITOR}?.hidden===false")
            assert js(f"{field}.value")=='version-two'
        else:
            js("document.querySelector('.pin-number').click()")
            js("""(()=>{let f=document.querySelector('.pin-line textarea');f.value='version-two';f.dispatchEvent(new Event('input',{bubbles:true}))})()""")
    if route in ('save-now','restore'):
        js(EDITOR+".querySelector('.conversation-pdf-region-add').click()")
        wait("pinDeck.reader.document?.quotes[0]?.comment==='version-two'")
    before=js("""[promptSendBtn.disabled,pinDeck.reader.document?.quotes[0]?.comment,document.querySelector('.conversation-pdf-region-editor textarea')?.value]""")
    js.press();time.sleep(.6)
    result=js("""[edit.sends,packets.filter(x=>x.type==='submit-prompt').map(x=>[x.data.includes('version-one'),x.data.includes('version-two')]),document.querySelector('.conversation-pdf-region-editor textarea')?.value,toastEl.textContent,warnings,pinDeck.reader.document?.quotes[0]?.comment,edit.requests.filter(x=>x.pdf_version).length]""")
    print('STAGE',route,json.dumps([before,result],ensure_ascii=False),flush=True)
    if route=='send-editing':
        assert (result[2]=='version-two' or result[1]==[[False,True]])
    else:assert result[1]==[[False,True]]
