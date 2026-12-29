"""An unfinished PDF note: it comes back with its own file and conversation, and only there."""
import pytest

from page_reload import reload_page
from test_conversation_pdf_edit import EDITOR, NOTES, add_note, pdf_edit, prepare_pdf_reader, send
from test_conversation_review_regressions import cockpit

TYPE = EDITOR + ".querySelector('textarea')"
CLOSE = "document.querySelector('.conversation-preview-close').click()"
REOPEN = "document.querySelector('.conversation-files .conversation-file').click()"


def write_note(js, wait, drag, comment):
    drag(1, (800, 1300), (4700, 1300))
    wait(f"!{EDITOR}.hidden")
    js(f"{TYPE}.value='{comment}';{TYPE}.dispatchEvent(new Event('input',{{bubbles:true}}))")


def test_an_unfinished_note_comes_back_with_its_pdf_unless_cancelled(pdf_edit):
    js, wait, client, drag, at = pdf_edit
    write_note(js, wait, drag, '書きかけ')
    js(CLOSE)
    js(REOPEN)
    # The pages open again by themselves, with the text and its selection.
    wait(f"document.querySelector('.conversation-pdf-region-editor')?.hidden===false")
    assert js(f"{TYPE}.value") == '書きかけ'
    assert js("document.querySelectorAll('.conversation-pdf-region-highlight').length") == 1
    add_note(js, wait, '書きかけ', 1)
    write_note(js, wait, drag, '捨てる')
    js(f"{EDITOR}.querySelector('.conversation-pdf-region-cancel-note').click()")
    js(CLOSE)
    js(REOPEN)
    js("document.querySelector('.conversation-preview-add-pdf-note').click()")
    wait("""document.querySelector('[data-page="1"] img')?.naturalWidth>0""")
    assert js(f"{EDITOR}.hidden")


def test_after_the_pdf_changed_the_text_comes_back_to_be_placed_again(pdf_edit):
    js, wait, client, drag, at = pdf_edit
    write_note(js, wait, drag, '位置を直す')
    js(CLOSE)
    js("editPages.forEach(page=>{page.pdf_version='d'.repeat(64);page.lines.splice(1,1);});"
       "OrreryConversationSource.Source.prototype.pathRequest=async(path,body)=>"
       "body.pdf_version?{ok:true}:editPages[body.pdf_page-1]")
    js(REOPEN)
    wait(f"document.querySelector('.conversation-pdf-region-editor')?.hidden===false")
    add = f"{EDITOR}.querySelector('.conversation-pdf-region-add')"
    assert js(f"[{TYPE}.value,{add}.disabled]") == ['位置を直す', True]
    assert js("document.querySelectorAll('.conversation-pdf-region-highlight').length") == 0
    drag(1, (800, 2100), (4700, 2100))
    assert js(f"[{TYPE}.value,{add}.disabled]") == ['位置を直す', False]
    add_note(js, wait, '位置を直す', 1)


FILES = "document.querySelectorAll('.conversation-files .conversation-file')"
NOTE_EDITOR = "document.querySelector('.conversation-pdf-region-editor')"


def closed_with_a_draft(js, wait, drag, comment):
    write_note(js, wait, drag, comment)
    js(CLOSE)


def reopened(js, wait):
    js(REOPEN)
    wait("document.querySelector('.conversation-preview-add-pdf-note')!==null")
    wait("new Promise(r=>setTimeout(()=>r(true),250))")


def restored(js, wait):
    reopened(js, wait)
    return js(f"Boolean({NOTE_EDITOR}&&!{NOTE_EDITOR}.hidden)") and js(f"{TYPE}.value")


@pytest.mark.parametrize('other', [
    "location:'2'.repeat(64)",  # the same bytes and name somewhere else, or on another machine
    "location:undefined",       # a place that cannot be told
])
def test_a_draft_does_not_move_to_another_file(pdf_edit, other):
    js, wait, client, drag, at = pdf_edit
    closed_with_a_draft(js, wait, drag, 'Aの下書き')
    js(f"""window.here=OrreryConversationSource.Source.prototype.reference;
      OrreryConversationSource.Source.prototype.reference=async(...args)=>({{...await here(...args),{other}}})""")
    assert not restored(js, wait)
    js(CLOSE)
    js("OrreryConversationSource.Source.prototype.reference=here")
    # It is still there for the file it was written on.
    assert restored(js, wait) == 'Aの下書き'


def test_a_draft_stays_with_its_conversation(pdf_edit):
    js, wait, client, drag, at = pdf_edit
    closed_with_a_draft(js, wait, drag, 'Aの下書き')
    # Another agent of the same name, told apart by its recording.
    another = """(()=>{for(const list of [liveRosterAgents,currentAgents])list[0]={...list[0],transcript_path:'%s'};
      rosterAnnotationEpoch++;renderRoster();conversationView.close();conversationView.open()})()"""
    def switch(path):
        js(another % path)
        wait(f"{FILES}.length>0")
    switch('/fixture/two.jsonl')
    assert not restored(js, wait)
    js(CLOSE)
    switch('/fixture/one.jsonl')
    assert restored(js, wait) == 'Aの下書き'


def reload_reader(cockpit):
    js, _, client, _, _ = cockpit
    reload_page(client, "typeof conversationView!=='undefined'&&typeof createPane==='function'")
    js("clearTimeout(reconnectTimer);scheduleReconnect=()=>{}")
    prepare_pdf_reader(cockpit)


@pytest.mark.parametrize("area", [False, True])
def test_closed_pdf_editor_survives_reload_once(cockpit, pdf_edit, area):
    js, wait, client, drag, _ = pdf_edit
    if area:
        drag(1, (5200, 650), (9000, 2400))
        wait(f"document.activeElement==={TYPE}")
        client.call("Input.insertText", text="図のコメント")
    else:
        drag(1, (800, 1300), (4700, 1300))
        wait(f"!{EDITOR}.hidden")
        js(f"{TYPE}.value='図のコメント'")
    js(CLOSE)
    reload_reader(cockpit)
    assert restored(js, wait) == "図のコメント"
    mark = "marker" if area else "highlight"
    assert js(f"document.querySelectorAll('.conversation-pdf-region-{mark}').length") == 1
    assert js("[edit.sends, edit.uploads.length]") == [0, 0]
    js(f"{EDITOR}.querySelector('.conversation-pdf-region-cancel-note').click()")
    js(CLOSE)
    reload_reader(cockpit)
    assert not restored(js, wait)


def test_reloaded_closed_pdf_editor_requires_the_recording_and_location(cockpit, pdf_edit):
    js, wait, _, drag, _ = pdf_edit
    closed_with_a_draft(js, wait, drag, "original")
    reload_reader(cockpit)
    js("""window.original=OrreryConversationSource.Source.prototype.reference;
      OrreryConversationSource.Source.prototype.reference=async(...args)=>({...await original(...args),location:'2'.repeat(64)})""")
    assert not restored(js, wait)
    js(CLOSE)
    js("OrreryConversationSource.Source.prototype.reference=original")
    for transcript, expected in [("two", False), ("one", "original")]:
        js(f"""for(const list of [liveRosterAgents,currentAgents])list[0].transcript_path='/fixture/{transcript}.jsonl';
             rosterAnnotationEpoch++;
             renderRoster();conversationView.close();conversationView.open()""")
        wait(f"{FILES}.length>0")
        assert restored(js, wait) == expected
        js(CLOSE)


@pytest.mark.parametrize("order", ["pins-first", "pdf-first", "read-failed"])
def test_reloaded_pdf_editor_edits_the_existing_pin(cockpit, pdf_edit, order):
    js, wait, _, drag, _ = pdf_edit

    def bind(delayed=False):
        js("""for(const list of [liveRosterAgents,currentAgents])
                Object.assign(list[0],{mail_instance_id:'fixture',mail_agent_id:33});
              pinDeck.refresh();conversationView.close();conversationView.open()""")
        wait(f"{FILES}.length>0")
        wait("pinDeck.restoring&&!!window.finishPins" if delayed else "pinDeck.enabled()")

    js(CLOSE)
    bind()
    reopened(js, wait)
    js("document.querySelector('.conversation-preview-add-pdf-note').click()")
    wait("""document.querySelector('[data-page="1"] img')?.naturalWidth>0""")
    closed_with_a_draft(js, wait, drag, "original")
    wait("""new Promise(resolve=>{
        const req=indexedDB.open('orrery.desktop.pins.v1');
        req.onsuccess=()=>{const db=req.result,get=db.transaction('drafts').objectStore('drafts').get(pinIdentity());
          get.onsuccess=()=>{db.close();resolve(get.result?.notes[0]?.comment==='original')}}})""")
    reload_reader(cockpit)
    if order != "pins-first":
        # Hold just the completion of the card read until the PDF is visible.
        js("""(()=>{
          const transaction=IDBDatabase.prototype.transaction;
          IDBDatabase.prototype.transaction=function(...args){
            const tx=transaction.apply(this,args);
            if(this.name==='orrery.desktop.pins.v1'&&tx.mode==='readonly'){
              IDBDatabase.prototype.transaction=transaction;
              tx.addEventListener('complete',event=>{
                event.stopImmediatePropagation();
                window.finishPins=ok=>ok?tx.oncomplete():tx.onabort();
              });
            }
            return tx;
          };
        })()""")
        bind(delayed=True)
        js(REOPEN)
        wait("""document.querySelector('[data-page="1"] img')?.naturalWidth>0""")
        assert js("pinDeck.restoring&&OrreryPdfRegionNote.draftName()==='paper.pdf'")
        js("finishPins(false)" if order == "read-failed" else "finishPins(true)")
        wait("!pinDeck.restoring")
        if order == "read-failed":
            assert js("OrreryPdfRegionNote.draftName()") == "paper.pdf"
            reload_reader(cockpit)
    if order != "pdf-first":
        bind()
        js(REOPEN)
    wait(f"{EDITOR}?.hidden===false")
    assert js(f"{TYPE}.value") == "original"
    add_note(js, wait, "revised", 1)
    assert js("pinDeck.reader.document.quotes.map(n=>n.comment)") == ["revised"]


def edit_a_staged_note(js, wait, drag):
    write_note(js, wait, drag, 'saved')
    add_note(js, wait, 'saved', 1)
    js("document.querySelector('.pin-number').click()")
    wait(f"!{EDITOR}.hidden")
    js(f"{TYPE}.value='edited';{TYPE}.dispatchEvent(new Event('input',{{bubbles:true}}))")
    js(CLOSE)


def test_an_edit_of_a_staged_note_can_be_sent_after_reopening(pdf_edit):
    js, wait, client, drag, at = pdf_edit
    edit_a_staged_note(js, wait, drag)
    assert restored(js, wait) == 'edited'
    js(f"{EDITOR}.querySelector('.conversation-pdf-region-add').click()")
    wait(f"document.querySelector('.pin-text').value==='edited'")
    assert js(NOTES) == 1
    assert 'edited' in str(send(js, wait, 1))


def test_removing_a_note_drops_its_draft_and_nothing_opens(pdf_edit):
    js, wait, client, drag, at = pdf_edit
    edit_a_staged_note(js, wait, drag)
    js("""document.querySelector('[aria-label="Remove document note 1"]').click()""")
    wait(f"{NOTES}===0")
    reopened(js, wait)
    assert js("document.querySelector('.conversation-pdf-edit').hidden")


def test_a_staged_edit_of_a_changed_pdf_is_placed_again_and_replaces_the_note(pdf_edit):
    js, wait, client, drag, at = pdf_edit
    edit_a_staged_note(js, wait, drag)
    js("editPages.forEach(page=>{page.pdf_version='d'.repeat(64);page.lines.splice(1,1);});"
       "OrreryConversationSource.Source.prototype.pathRequest=async(path,body)=>"
       "body.pdf_version?{ok:body.pdf_version==='d'.repeat(64)}:editPages[body.pdf_page-1]")
    assert restored(js, wait) == 'edited'
    drag(1, (800, 2100), (4700, 2100))
    js(f"{EDITOR}.querySelector('.conversation-pdf-region-add').click()")
    wait(f"{NOTES}===1&&document.querySelector('.pin-text').value==='edited'")
    assert 'edited' in str(send(js, wait, 1))


def test_send_while_a_note_is_edited_again_keeps_the_newer_text(pdf_edit):
    js, wait, client, drag, at = pdf_edit
    write_note(js, wait, drag, 'version-one')
    add_note(js, wait, 'version-one', 1)
    js("document.querySelector('.pin-number').click()")
    wait(f"!{EDITOR}.hidden")
    js(f"{TYPE}.value='version-two';{TYPE}.dispatchEvent(new Event('input',{{bubbles:true}}))")
    received = str(send(js, wait, 1))
    assert 'version-two' in received and 'version-one' not in received
    wait(f"{NOTES}===0")
    assert js(f"{EDITOR}.hidden")
    assert js("edit.sends") == 1


def test_the_location_tells_pdfs_apart_by_their_real_path(tmp_path, monkeypatch):
    import conversation_preview
    first, second = tmp_path / 'a' / 'report.pdf', tmp_path / 'b' / 'report.pdf'
    one = conversation_preview.location_of(first)
    assert one == conversation_preview.location_of(first) != conversation_preview.location_of(second)
    assert str(tmp_path) not in one['location']
    assert conversation_preview.location_of(tmp_path / 'clip.mp4') == {}
    # The same path on another machine is another file.
    monkeypatch.setattr(conversation_preview.platform, 'node', lambda: 'another-machine')
    assert conversation_preview.location_of(first) != one
