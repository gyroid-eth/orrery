"""The same pencil and reading on a PDF opened from a note, and the same keys in full screen."""
import json

import pytest

from test_conversation_pdf_edit import EDITOR, NOTES, add_note, pdf_edit
from test_conversation_review_regressions import cockpit
from test_pdf_player import BAR, FAKE_VOICE, MARKS, PLAY, press, start, voiced

PENCIL = "document.querySelector('.conversation-preview-add-pdf-note')"
FULL = "document.querySelector('.conversation-preview-fullscreen')"
HOST = "document.querySelector('.conversation-preview')"
SHUT = "document.querySelector('.conversation-preview-close')"
LABELS = "[...document.querySelectorAll('.conversation-preview-head .oc-tray > button')].map(b=>b.getAttribute('aria-label'))"
REPLY = "document.querySelector('.conversation-preview-reply')"
KEYS = ['Back to previous note', 'Reply with reference', 'Full screen PDF', 'Add notes', 'Reveal in file manager', 'Read aloud', 'Close preview']
PLACES = """['.col.roster','.col.mail','.conversation-thread'].map(s=>{const e=document.querySelector(s),r=e.getBoundingClientRect();
  return [Math.round(r.left),Math.round(r.width),getComputedStyle(e).display]})"""
NOTE_PDF = """((relative,target,response)=>{
  const s=OrreryConversationSource.Source.prototype,scope='d'.repeat(32),url='/telemetry/conversation/markdown-media?document='+scope+'&target=report.pdf&wiki=1';
  s.read=async name=>({ok:true,agent:name,mode:'cursor',before:'start',after:'end',
    events:[{id:'note',kind:'text',role:'assistant',text:'Note',references:[{id:'b'.repeat(32),label:'note.md',kind:'file'}]}]});
  s.reference=async()=>({ok:true,kind:'text',text:'# Note\\n\\n'+(relative?'[report]('+target+'#page=2)':'[['+target+'#page=2]]'),document:scope,document_path:'/fixture/note.md'});
  s.documentLinks=async(id,links)=>({available:links.map(()=>true)});
  s.documentNote=async()=>response||({kind:'pdf',mime:'application/pdf',label:'report.pdf',location:'7'.repeat(64)});
  s.documentMedia=async()=>({url,mime:'application/pdf'});
  s.pathRequest=async(path,body)=>{edit.requests.push(body);
    if(body.document!==scope||body.target!==target||'media' in body)throw Error('Wrong grant');
    return body.pdf_version?{ok:body.pdf_version==='c'.repeat(64)}:{...editPages[body.pdf_page-1],location:response?.location||'7'.repeat(64)};};
})"""


def open_note_pdf(js, wait, relative=False, target='report.pdf', response=None):
    js(f"{SHUT}.click();conversationView.close();edit.requests.length=0;{NOTE_PDF}({json.dumps(relative)},{json.dumps(target)},{json.dumps(response)});conversationView.open()")
    wait("document.querySelector('.conversation-files .conversation-file')?.textContent.includes('note.md')")
    js("document.querySelector('.conversation-files .conversation-file').click()")
    wait("document.querySelector('.conversation-preview-markdown a:not([aria-disabled])')!==null")
    js("document.querySelector('.conversation-preview-markdown a').click()")
    wait("document.querySelector('.conversation-preview iframe')!==null")


@pytest.mark.parametrize('relative', [False, True], ids=['wiki', 'relative'])
def test_a_pdf_from_a_note_has_the_same_pencil(pdf_edit, relative):
    js, wait, client, drag, at = pdf_edit
    client.call('Emulation.setDeviceMetricsOverride', width=1440, height=900, deviceScaleFactor=1, mobile=False)
    open_note_pdf(js, wait, relative)
    assert js(LABELS) == KEYS
    places = js(PLACES)
    js(f"{PENCIL}.click()")
    wait("document.querySelector('[data-page=\"2\"] img')?.naturalWidth===600")
    assert js("edit.requests[0]") == dict(document='d' * 32, target='report.pdf', pdf_page=2,
                                              **({'wiki': False} if relative else {}))
    # As for any PDF: the list and the diagram leave, the conversation stays in view beside it.
    during = js(PLACES)
    assert [during[0][2], during[1][2]] == ['none', 'none'] and during[2][1] > 280
    assert js("getComputedStyle(document.querySelector('.conversation-thread')).visibility==='visible'&&"
              f"document.querySelector('.conversation-thread').getBoundingClientRect().right<={HOST}.getBoundingClientRect().left+1||"
              f"document.querySelector('.conversation-thread').getBoundingClientRect().left>={HOST}.getBoundingClientRect().right-1")
    js(f"{PENCIL}.click()")
    assert js(PLACES) == places
    js(f"{PENCIL}.click()")
    drag(2, (800, 1300), (4700, 1300))
    wait(f"!{EDITOR}.hidden")
    add_note(js, wait, 'ここを直す', 1)
    assert js("pinDeck.reader.document.quotes[0].path") == 'report.pdf'
    # A note being written comes back after closing the PDF.
    drag(2, (800, 1300), (4700, 1300))
    wait(f"!{EDITOR}.hidden")
    js(f"(()=>{{const t={EDITOR}.querySelector('textarea');t.value='書きかけ';t.dispatchEvent(new Event('input',{{bubbles:true}}))}})()")
    js(SHUT + '.click()')
    js("document.querySelector('.conversation-files .conversation-file').click()")
    wait("document.querySelector('.conversation-preview-markdown a:not([aria-disabled])')!==null")
    js("document.querySelector('.conversation-preview-markdown a').click()")
    wait(f"{EDITOR}?.hidden===false&&{EDITOR}.querySelector('textarea').value==='書きかけ'")


@pytest.mark.parametrize('inside', [False, True], ids=['link', 'inside'])
def test_the_reply_arrow_refers_to_the_pdf_and_there_is_no_form(pdf_edit, inside):
    js, wait, client, drag, at = pdf_edit
    if inside:
        open_note_showing_pdf(js, wait)
        js(INSIDE + '.click()')
        wait(IN_FULL)
        js(FULL + '.click()')
    else:
        open_note_pdf(js, wait)
    js(REPLY + '.click()')
    # As for any PDF: the message it came with, the file's name, and the PDF stays open.
    wait('readerReply.hasReference')
    assert js("document.querySelector('.conversation-reply-reference').textContent.includes('report.pdf')")
    assert js("pinDeck.reader.document===null&&!!document.querySelector('.conversation-preview iframe')")
    assert js(f"[...{HOST}.querySelectorAll('textarea,input')].filter(e=>e.getClientRects().length).length") == 0


@pytest.mark.parametrize('relative', [False, True], ids=['wiki', 'relative'])
def test_the_file_manager_is_asked_by_note_and_link(pdf_edit, relative):
    js, wait, client, drag, at = pdf_edit
    open_note_pdf(js, wait, relative)
    js("window.asked=[];OrreryConversationSource.Source.prototype.reference=async(ref,options)=>{asked.push([ref,options.reveal]);return {ok:true};}")
    js("document.querySelector('.conversation-reveal').click()")
    wait("document.querySelector('.conversation-preview-notice').textContent==='Selected in file manager'")
    assert js('asked') == [[{'document': 'd' * 32, 'target': 'report.pdf', 'wiki': not relative}, True]]


SIZES = "[...document.querySelectorAll('.conversation-preview iframe')].map(f=>[f.offsetWidth,f.offsetHeight])"


def test_the_browsers_own_view_keeps_its_size_and_full_screen_opens_its_own(pdf_edit):
    """WebKit's PDF view keeps the scale it was opened with: in another width it is cut off or stays small."""
    js, wait, client, drag, at = pdf_edit
    client.call('Emulation.setDeviceMetricsOverride', width=1440, height=900, deviceScaleFactor=1, mobile=False)
    open_note_pdf(js, wait)
    before = js(SIZES)
    assert len(before) == 1 and 200 < before[0][0] < 500
    js("window.frame=document.querySelector('.conversation-preview iframe')")
    js(PENCIL + '.click()')
    assert js(SIZES) == before and js(f"{HOST}.getBoundingClientRect().width") > 700
    js(FULL + '.click()')
    assert js(SIZES) == before
    # The ordinary view is shown in full screen now, opened at this width where the first one was.
    js(PENCIL + '.click()')
    wide = js(SIZES)
    assert wide[0] == before[0] and wide[1][0] == 1440 and wide[1][1] > 800 and len(wide) == 2
    assert js("""(()=>{const [first,copy]=document.querySelectorAll('.conversation-preview iframe'),shown=f=>getComputedStyle(f).visibility;
      return [first.src===copy.src,shown(first),shown(copy),document.elementFromPoint(720,500)===copy]})()""") == [True, 'hidden', 'visible', True]
    js(PENCIL + '.click();' + PENCIL + '.click()')
    assert js(SIZES) == wide
    js(SHUT + '.click()')
    assert js(SIZES) == before and js("frame===document.querySelector('.conversation-preview iframe')&&!frame.style.width&&!frame.style.height")
    js(FULL + '.click()')
    assert js(SIZES) == wide
    js(SHUT + '.click()')
    assert js(SIZES) == before


def test_full_screen_keeps_the_pencil_the_reading_and_the_pdf_itself(pdf_edit):
    js, wait, client, drag, at = pdf_edit
    client.call('Emulation.setDeviceMetricsOverride', width=1440, height=900, deviceScaleFactor=1, mobile=False)
    voiced(js, wait)
    places, labels = js(PLACES), js(LABELS)
    js("window.frame=document.querySelector('.conversation-preview iframe');window.loads=0;frame.addEventListener('load',()=>loads++)")
    wait("new Promise(r=>setTimeout(()=>r(true),300))")
    js("loads=0")
    js(FULL + '.click()')
    assert js(f"(()=>{{const r={HOST}.getBoundingClientRect();return [r.left,r.top,r.width,r.height]}})()") == [0, 0, 1440, 900]
    assert js(LABELS) == labels[:-1] + ['Close full screen']
    js(PENCIL + '.click()')
    wait("document.querySelector('[data-page=\"1\"] img')?.naturalWidth===600")
    drag(1, (800, 1300), (4700, 1300))
    wait(f"!{EDITOR}.hidden")
    js(f"{EDITOR}.querySelector('textarea').value='書きかけ'")
    press(js, client, PLAY)
    wait(f"!{BAR}.hidden&&voice.audio&&!voice.audio.paused")
    assert js(f"{HOST}.getBoundingClientRect().width") == 1440
    # Leaving full screen ends nothing: the reading and the note go on in the ordinary view.
    js(SHUT + '.click()')
    assert js(f"!{HOST}.hidden&&!{HOST}.hasAttribute('popover')&&!{BAR}.hidden&&!voice.audio.paused")
    assert js(f"document.activeElement==={FULL}")
    assert js(f"{EDITOR}.querySelector('textarea').value") == '書きかけ'
    assert js("frame.isConnected&&loads===0&&frame===document.querySelector('.conversation-preview iframe')")
    press(js, client, PLAY)
    wait(BAR + '.hidden')
    js(PENCIL + '.click()')
    assert js(PLACES) == places


def test_escape_leaves_full_screen_before_the_preview(pdf_edit):
    js, wait, client, drag, at = pdf_edit
    def escape():
        for kind in ('keyDown', 'keyUp'):
            client.call('Input.dispatchKeyEvent', type=kind, key='Escape', code='Escape', windowsVirtualKeyCode=27)
    js(FULL + '.click()')
    wait(f"{HOST}.matches(':popover-open')")
    escape()
    wait(f"!{HOST}.hasAttribute('popover')")
    assert js(f"!{HOST}.hidden&&{SHUT}.getAttribute('aria-label')==='Close preview'")
    # The browser closes it by itself too: with nothing focused, or from inside the PDF.
    for leave in ('escape', 'browser'):
        js(FULL + '.click()')
        wait(f"new Promise(r=>setTimeout(()=>r({HOST}.matches(':popover-open')),200))")
        if leave == 'escape':
            js('document.activeElement.blur()')
            escape()
        else:
            js(HOST + '.hidePopover()')
        wait(f"!{HOST}.hasAttribute('popover')")
        assert js(f"!{HOST}.hidden&&{HOST}.getClientRects().length===1&&!{HOST}.classList.contains('conversation-pdf-full')")
        assert js(f"{SHUT}.getAttribute('aria-label')==='Close preview'&&!document.querySelector('.conversation-thread').inert")
    js(FULL + '.click();conversationView.close()')
    wait(f"!{HOST}.hasAttribute('popover')")
    assert js("!document.querySelector('.conversation-thread')?.inert")


@pytest.mark.parametrize('relative', [False, True], ids=['wiki', 'relative'])
def test_a_pdf_from_a_note_is_read_from_the_page_of_its_link(pdf_edit, relative):
    js, wait, client, drag, at = pdf_edit
    client.call('Emulation.setDeviceMetricsOverride', width=1440, height=900, deviceScaleFactor=1, mobile=False)
    open_note_pdf(js, wait, relative)
    js("document.querySelector('.conversation-preview-back').click()")
    wait("document.querySelector('.conversation-preview-markdown a:not([aria-disabled])')!==null")
    js(FAKE_VOICE)
    js("document.querySelector('.conversation-preview-markdown a').click()")
    wait(f"{PLAY}!==null")
    start(js, wait, client)
    assert js('voice.opens[0]') == [2] and js(f"{MARKS}[0].closest('[data-page]').dataset.page") == '2'
    assert js("[voice.asked.document,voice.asked.target,voice.asked.wiki]") == ['d' * 32, 'report.pdf', False if relative else None]
    js("document.querySelector('.conversation-preview-back').click()")
    wait("document.querySelector('.conversation-preview-markdown')!==null")
    assert js("voice.audio.paused")


INSIDE = "document.querySelector('.conversation-markdown-expand')"
TEXT = "document.querySelector('.conversation-preview-content')"
IN_FULL = HOST + ".matches(':popover-open')"
BACK = f"!{IN_FULL}&&{INSIDE}?.hidden===false&&{TEXT}.scrollTop===90"


def open_note_showing_pdf(js, wait, relative=False, target='report.pdf', response=None):
    """The note shows the PDF in its text instead of naming it in a link."""
    js(f"{SHUT}.click();conversationView.close();edit.requests.length=0;{NOTE_PDF}({json.dumps(relative)},{json.dumps(target)},{json.dumps(response)})")
    js("""(()=>{const s=OrreryConversationSource.Source.prototype,note=s.reference;
      s.reference=async()=>{const data=await note();return {...data,text:data.text.replace('# Note\\n\\n','# Note\\n\\n!')+'\\n\\nLine.'.repeat(60)};};
      conversationView.open()})()""")
    wait("document.querySelector('.conversation-files .conversation-file')?.textContent.includes('note.md')")
    js("document.querySelector('.conversation-files .conversation-file').click()")
    wait(INSIDE + '?.hidden===false')
    js(TEXT + '.scrollTop=90')


@pytest.mark.parametrize('relative', [False, True], ids=['wiki', 'relative'])
def test_full_screen_of_a_pdf_inside_a_note_has_the_same_keys(pdf_edit, relative):
    js, wait, client, drag, at = pdf_edit
    client.call('Emulation.setDeviceMetricsOverride', width=1440, height=900, deviceScaleFactor=1, mobile=False)
    open_note_showing_pdf(js, wait, relative)
    js(INSIDE + '.click()')
    wait(IN_FULL)
    # Closing leads back to the note, so no second key does.
    assert js(LABELS) == KEYS[1:-1] + ['Close full screen']
    assert js("document.querySelector('.conversation-pdf-copy').src.endsWith('#page=2')")
    js(PENCIL + '.click()')
    wait("document.querySelector('[data-page=\"2\"] img')?.naturalWidth===600")
    assert js('edit.requests[0]') == dict(document='d' * 32, target='report.pdf', pdf_page=2, wiki=not relative)
    drag(2, (800, 1300), (4700, 1300))
    wait(f"!{EDITOR}.hidden")
    add_note(js, wait, 'ここを直す', 1)
    assert js(f"pinDeck.reader.document.quotes[0].path==='report.pdf'&&{IN_FULL}")
    js(SHUT + '.click()')
    wait(BACK)
    assert js("document.querySelector('.conversation-thread').inert") is False


def test_a_pdf_inside_a_note_closes_to_the_note_however_it_is_closed(pdf_edit):
    js, wait, client, drag, at = pdf_edit
    client.call('Emulation.setDeviceMetricsOverride', width=1440, height=900, deviceScaleFactor=1, mobile=False)
    open_note_showing_pdf(js, wait)
    for leave in ('escape', 'browser', 'beside'):
        js(INSIDE + '.click()')
        wait(IN_FULL)
        if leave == 'escape':
            for kind in ('keyDown', 'keyUp'):
                client.call('Input.dispatchKeyEvent', type=kind, key='Escape', code='Escape', windowsVirtualKeyCode=27)
        elif leave == 'browser':
            js(HOST + '.hidePopover()')
        else:
            # Its own key puts the PDF beside the conversation; closing it there leads back too.
            js(FULL + '.click()')
            assert js(f"!{IN_FULL}&&!{HOST}.hidden&&document.querySelectorAll('.conversation-preview iframe').length===1")
            js(SHUT + '.click()')
        wait(BACK)
    # A key pressed later still belongs to the note.
    js(SHUT + '.click()')
    assert js(HOST + '.hidden')


def test_a_pdf_inside_a_note_is_read_aloud_in_full_screen(pdf_edit):
    js, wait, client, drag, at = pdf_edit
    client.call('Emulation.setDeviceMetricsOverride', width=1440, height=900, deviceScaleFactor=1, mobile=False)
    open_note_showing_pdf(js, wait)
    js(FAKE_VOICE)
    js(INSIDE + '.click()')
    wait(f"{IN_FULL}&&{PLAY}!==null")
    start(js, wait, client)
    assert js(IN_FULL)
    js(SHUT + '.click()')
    wait(BACK)
    assert js('voice.audio.paused')


def test_a_pdf_inside_a_note_that_opens_late_covers_nothing_else(pdf_edit):
    js, wait, client, drag, at = pdf_edit
    open_note_showing_pdf(js, wait)
    js("""(()=>{const s=OrreryConversationSource.Source.prototype,note=s.documentNote;
      s.documentNote=async()=>{await new Promise(done=>window.answer=done);return note();}})()""")
    seen = "Object.defineProperty(document,'hidden',{value:%s,configurable:true});document.dispatchEvent(new Event('visibilitychange'))"
    js(INSIDE + '.click()')
    wait('window.answer!==undefined')
    js(seen % 'true' + ';answer()')
    wait("document.querySelector('.conversation-preview iframe')!==null")
    js(seen % 'false')
    assert js(f"!{IN_FULL}&&!document.querySelector('.conversation-thread').inert&&{FULL}.getAttribute('aria-pressed')!=='true'")
    js(SHUT + '.click()')
    wait(BACK)


@pytest.mark.parametrize('why', ['no-reply', 'from-the-root'])
def test_a_pdf_inside_a_note_that_opens_like_no_link_is_only_shown(pdf_edit, why):
    """There is no reply box for this conversation, or the note names the file by a path the server opens no link to."""
    js, wait, client, drag, at = pdf_edit
    if why == 'no-reply':
        open_note_showing_pdf(js, wait)
        js('localDocumentNotesOrigin=()=>false')
    else:
        open_note_showing_pdf(js, wait, True, '/fixture/report.pdf')
    js("window.text=document.querySelector('.conversation-preview-markdown')")
    js(INSIDE + '.click()')
    wait("document.querySelector('.conversation-pdf-fullscreen')?.open===true")
    js("document.querySelector('.conversation-pdf-fullscreen button').click()")
    assert js("!document.querySelector('.conversation-pdf-fullscreen')&&text.isConnected&&edit.requests.length===0")


@pytest.mark.parametrize('route', ['show_files', 'embedded', 'wiki', 'relative'])
def test_send_pdf_note_with_full_path(pdf_edit, tmp_path, route):
    from test_conversation_show_files_pdf import PDF, ReferenceStore, chips, codex

    js, wait, client, drag, _ = pdf_edit
    store = ReferenceStore()
    pdf = tmp_path / 'report.pdf'
    pdf.write_bytes(PDF)
    if route == 'show_files':
        bound = codex(tmp_path, pdf)
        ref, = chips(bound, store)
        response = store.read(ref['id'], bound, local_recorded_pdf=True)
        js(f"""{SHUT}.click(); conversationView.close();
           window.recorded={json.dumps(response)};
           const source=OrreryConversationSource.Source.prototype;
           source.reference=async()=>recorded;
           source.documentMedia=async()=>({{url:'/telemetry/conversation/markdown-media?media='+recorded.media,mime:recorded.mime}});
           source.pathRequest=async(path,body)=>body.pdf_version?{{ok:body.media===recorded.media}}:editPages[body.pdf_page-1];
           conversationView.open()""")
        wait("document.querySelector('.conversation-files .conversation-file')!==null")
        js("document.querySelector('.conversation-files .conversation-file').click()")
        wait("document.querySelector('.conversation-preview iframe')!==null")
        page = 1
    else:
        note = tmp_path / 'note.md'
        note.write_text('[[report.pdf]]' if route == 'wiki' else '[report](report.pdf)')
        doc = store.document_preview(note, store.read_file(note))
        response = store.read_document_link(doc['document'], pdf.name, wiki=route == 'wiki')
        if route == 'embedded':
            open_note_showing_pdf(js, wait, True, response=response)
            js(INSIDE + '.click()')
            wait(IN_FULL)
        else:
            open_note_pdf(js, wait, route == 'relative', response=response)
        page = 2
    assert response['document_path'] == str(pdf)
    js(f"{PENCIL}.click()")
    wait(f"document.querySelector('[data-page=\"{page}\"] img')?.naturalWidth===600")
    drag(page, (800, 1300), (4700, 1300))
    wait(f"!{EDITOR}.hidden")
    add_note(js, wait, 'check this', 1)
    if route == 'embedded':
        js(FULL + '.click()')
        wait(f'!{IN_FULL}')
    wait('!promptSendBtn.disabled && !document.hidden')
    press(js, client, 'promptSendBtn')
    wait("!promptBusy")
    assert js("edit.sends") == 1, js("document.body.innerText.slice(-400)")
    text = js("packets.find(p=>p.type==='submit-prompt').data")
    assert json.dumps(str(pdf)) in text and 'check this' in text
