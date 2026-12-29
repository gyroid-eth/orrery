"""Edit PDF: select text or an area beside the conversation, comment there, send many at once."""
import base64
import json
import struct
import zlib

import pytest

from test_conversation_review_regressions import cockpit, stable_roster

WIDTH, HEIGHT, PAGES = 600, 800, 3


def white_png():
    def chunk(kind, data):
        return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data))
    rows = (b'\0' + b'\xff' * WIDTH * 3) * HEIGHT
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', WIDTH, HEIGHT, 8, 2, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(rows)) + chunk(b'IEND', b''))


def page_text(page):
    """Two columns of 20 lines, in the reader's order: all of the left, then the right."""
    lines, start = [], 0
    for side, x0 in (('左', 800), ('右', 5200)):
        for row in range(20):
            text = f'{side}段の{row + 1:02}行目{page}頁の本文。'
            y0 = 800 + row * 400
            step = 4000 // len(text)
            lines.append(dict(text=text, start=start, box=[x0, y0, x0 + step * len(text), y0 + 200],
                              x=[x0 + step * i for i in range(len(text))]))
            start += len(text)
    return lines


def note_pages():
    png = base64.b64encode(white_png()).decode()
    return [dict(ok=True, kind='pdf-page', mime='image/png', data=png, page=page, width=WIDTH, height=HEIGHT,
                 pdf_version='c' * 64, pages=PAGES, lines=page_text(page)) for page in range(1, PAGES + 1)]


def prepare_pdf_reader(cockpit, filename="paper.pdf"):
    js, wait, _, _, enable = cockpit
    wait('!document.hidden')
    stable_roster(js)
    enable(count=1)
    js("conversationView.close()")
    js("window.editPages=" + json.dumps(note_pages()))
    js("(async()=>{await hostPlatformReady;hostPlatform={...hostPlatform,host:'mac'};})()")
    js("""(() => {
      rosterAnnotationEpoch++;
      const agent={name:'ReviewFixture',program:'codex',provider:'openai',running:true,
        act_state:'wait',history_binding:'bound',transcript_path:'/fixture/one.jsonl'};
      liveRosterAgents=[agent];currentAgents=[agent];
      sessionGroups.get('ReviewFixture').incarnation='b'.repeat(32);
      window.edit={requests:[],uploads:[],sends:0,agent};
      const prior=window.fetch;
      window.fetch=(input,options)=>{
        const url=new URL(typeof input==='string'?input:input.url,location.href);
        if(url.pathname.startsWith('/telemetry/agents'))return Promise.resolve(Response.json({agents:currentAgents.map(a=>({...a}))}));
        if(url.pathname==='/telemetry/prompt-attachment'){
          edit.uploads.push(JSON.parse(options.body));
          return Promise.resolve(Response.json({ok:true,path:'./.orrery-input-files/'+'a'.repeat(32)+'.txt'}));
        }
        return prior(input,options);
      };
      renderRoster();
      document.addEventListener('oc:prompt-submitted',event=>{if(event.detail.name==='ReviewFixture')edit.sends++;});
      const source=OrreryConversationSource.Source.prototype,media='m'.repeat(32);
      source.read=async()=>({ok:true,agent:'ReviewFixture',mode:'cursor',before:'start',after:'end',
        events:[{id:'pdf',kind:'text',role:'assistant',text:'Paper',
          references:[{id:'a'.repeat(32),label:'paper.pdf',kind:'file',pdf_location:'1'.repeat(64)}]}]});
      source.reference=async()=>({ok:true,kind:'pdf',mime:'application/pdf',media,label:'paper.pdf',location:'1'.repeat(64)});
      source.documentMedia=async()=>({url:'/telemetry/conversation/markdown-media?media='+media,mime:'application/pdf'});
      source.pathRequest=async(path,body)=>{
        edit.requests.push(body);
        if(path!=='/telemetry/conversation/markdown-note'||body.media!==media)throw Error('Wrong grant');
        if(body.pdf_version)return {ok:body.pdf_version==='c'.repeat(64)};
        return editPages[body.pdf_page-1];
      };
    })()""".replace("paper.pdf", filename))
    js("conversationView.open()")
    wait("document.querySelector('.conversation-files .conversation-file') !== null")


@pytest.fixture
def pdf_edit(cockpit, request):
    js, wait, client, _, _ = cockpit
    client.call('Page.bringToFront')
    # The fixture clears storage in every new document. In the PDF frame, which has
    # the page's origin, that would switch the Reader off at the next roster poll.
    client.call('Page.removeScriptToEvaluateOnNewDocument', identifier=js.storage_bootstrap)
    prepare_pdf_reader(cockpit, getattr(request, "param", "paper.pdf"))
    js("document.querySelector('.conversation-files .conversation-file').click()")
    wait("document.querySelector('.conversation-preview iframe') !== null")

    def mouse(kind, x, y, down=True):
        client.call('Input.dispatchMouseEvent', type=kind, x=x, y=y, clickCount=1,
                    button='left', buttons=1 if down else 0)

    def at(page, x, y):
        """Viewport position of a page point in 0..10000 units."""
        spot = js(f"""(() => {{
          const r=document.querySelector('.conversation-pdf-region-surface[data-page="{page}"]').getBoundingClientRect();
          return [r.left+r.width*{x}/10000,r.top+r.height*{y}/10000];
        }})()""")
        return spot

    def drag(page, start, end):
        mouse('mousePressed', *at(page, *start))
        mouse('mouseMoved', *at(page, *[(a + b) / 2 for a, b in zip(start, end)]))
        mouse('mouseMoved', *at(page, *end))
        mouse('mouseReleased', *at(page, *end), down=False)

    js("document.querySelector('.conversation-preview-add-pdf-note').click()")
    wait("document.querySelectorAll('.conversation-pdf-region-surface').length===" + str(PAGES))
    wait("document.querySelector('[data-page=\"1\"] img').naturalWidth===" + str(WIDTH))
    js("edit.frame=document.querySelector('.conversation-preview iframe')")
    yield js, wait, client, drag, at


EDITOR = "document.querySelector('.conversation-pdf-region-editor')"
NOTES = "document.querySelectorAll('.pin-line').length"


def add_note(js, wait, comment, count):
    js(f"{EDITOR}.querySelector('textarea').value={json.dumps(comment)};"
       f"{EDITOR}.querySelector('.conversation-pdf-region-add').click()")
    wait(f"{NOTES}==={count}")


def send(js, wait, count):
    """Send with the ordinary button; return what the test agent receives."""
    uploads = js('edit.uploads.length')
    wait("!promptSendBtn.disabled && !document.hidden")
    js.press()
    wait(f'!promptBusy && edit.sends==={count}')
    wait("document.querySelector('.pin-card').hidden&&!pinDeck.reader.hasReference")
    packets = js("packets.filter(p=>p.type==='submit-prompt').map(p=>p.data)")
    assert len(packets) == count
    if js('edit.uploads.length') > uploads:
        return base64.b64decode(js('edit.uploads.at(-1).data')).decode().split(' | ')
    return packets[-1].replace(' | ', '\n').replace(': Heading: ', ':\nHeading: ').split('\n')


def notes_in(lines):
    lines=' | '.join(lines).split(' | ')
    return [tuple(json.loads(line.split(': ', 1)[1]) for line in lines[i + 1:i + 4])
            for i, line in enumerate(lines) if line.startswith('Note ')]


def view_state(js):
    return js("""(() => {
      const scroller=document.querySelector('.conversation-pdf-region-scroll');
      return {frame:edit.frame.isConnected&&document.querySelector('.conversation-preview iframe')===edit.frame,
        open:!document.querySelector('.conversation-pdf-edit').hidden&&!document.querySelector('.conversation-preview').hidden,
        zoom:document.querySelector('.conversation-pdf-region-pages').style.width,top:scroller.scrollTop,
        pressed:document.querySelector('.conversation-preview-add-pdf-note').getAttribute('aria-pressed')};
    })()""")


def test_the_pencil_hides_the_agent_list_and_the_diagram_and_gives_them_back(pdf_edit):
    js, wait, client, drag, at = pdf_edit
    widths = ("['.col.roster','.col.term','.col.mail'].map(at=>"
              "Math.round(document.querySelector('.grid '+at).getBoundingClientRect().width))")
    pencil = "document.querySelector('.conversation-preview-add-pdf-note').click()"
    client.call('Emulation.setDeviceMetricsOverride', width=1440, height=900, deviceScaleFactor=1, mobile=False)
    notes = js(widths)
    assert notes[0] == notes[2] == 0 and notes[1] > 0
    js(pencil)
    assert min(js(widths)) > 0
    js(pencil)
    assert js(widths) == notes


def test_select_text_comment_above_it_and_send_twice_without_losing_the_page(pdf_edit):
    js, wait, client, drag, at = pdf_edit
    layout = js("""(() => {
      const chat=document.querySelector('.conversation-panel:not([hidden]) .conversation-thread').getBoundingClientRect();
      const pdf=document.querySelector('.conversation-preview').getBoundingClientRect();
      return pdf.width/chat.width;
    })()""")
    assert 1.8 < layout < 2.2
    js("document.querySelector('[aria-label=\"Zoom in\"]').click();"
       "document.querySelector('.conversation-pdf-region-scroll').scrollTop=60")
    # The end of the left column continues at the top of the right one.
    drag(1, (800, 1700), (4700, 1700))
    wait(f"!{EDITOR}.hidden && {EDITOR}.style.visibility==='visible'")
    box = js(f"(()=>{{const r={EDITOR}.getBoundingClientRect();return [r.bottom,document.activeElement===({EDITOR}).querySelector('textarea')]}})()")
    line_top = at(1, 0, 1600)[1]
    assert line_top - 30 < box[0] <= line_top + 1 and box[1]
    before = view_state(js)
    assert before['zoom'] == '125%' and before['pressed'] == 'true' and before['frame']
    add_note(js, wait, '短く書き直す', 1)
    first = notes_in(send(js, wait, 1))
    assert first == [('PDF text · page 1', '左段の03行目1頁の本文。', '短く書き直す')]
    assert view_state(js) == before
    # Again on the same open page, this time a drawn figure area.
    drag(1, (5200, 650), (9000, 2400))
    wait(f"!{EDITOR}.hidden")
    add_note(js, wait, '図を大きくする', 1)
    second = notes_in(send(js, wait, 2))
    assert len(second) == 1 and second[0][0].startswith('PDF area · page 1') and second[0][2] == '図を大きくする'
    assert 'x0,y0,x1,y1=52' in second[0][1]
    after = view_state(js)
    assert after == before
    # Leaving Edit shows the PDF view that stayed loaded; returning keeps place and zoom.
    toggle = "document.querySelector('.conversation-preview-add-pdf-note').click()"
    js(toggle)
    assert js("getComputedStyle(edit.frame).visibility") == 'visible' and not view_state(js)['open']
    js(toggle)
    wait("!document.querySelector('.conversation-pdf-edit').hidden")
    assert view_state(js)['zoom'] == '125%'


@pytest.mark.parametrize('action', ['leave', 'pen', 'close', 'replace', 'add', 'enter', 'overall', 'area'])
def test_empty_selection_with_overall_message(pdf_edit, action):
    js, wait, client, drag, _ = pdf_edit
    if action == 'area':
        drag(1, (5200, 650), (9000, 2400))
    else:
        drag(1, (800, 1700), (4700, 1700))
    wait(f"!{EDITOR}.hidden && document.activeElement==={EDITOR}.querySelector('textarea')")
    if action == 'replace':
        drag(1, (800, 2500), (4700, 2500))
        wait(f"!{EDITOR}.hidden")
    if action in ('leave', 'area'):
        js.press('.conversation-preview-add-pdf-note')
    elif action == 'pen':
        from test_conversation_ink_browser import settled
        settled(wait)
        js.press('[data-ink=bead]')
        settled(wait)
        js.press('[data-ink=Select]')
    elif action in ('close', 'replace'):
        js.press('.conversation-preview-close')
    elif action in ('enter', 'add'):
        if action == 'enter':
            client.call('Input.dispatchKeyEvent', type='keyDown', key='Enter', code='Enter', windowsVirtualKeyCode=13)
        else:
            js.press('.conversation-pdf-region-add')
        wait(f"{EDITOR}.hidden && {NOTES}===1")
    kept = action in ('enter', 'add', 'overall')
    assert js(NOTES) == int(action in ('enter', 'add', 'area'))
    js.press('#promptInput')
    client.call('Input.insertText', text='Check this')
    if action in ('leave', 'pen', 'close', 'replace'):
        js.press()
        wait('!promptBusy && edit.sends===1')
        assert js("packets.filter(p=>p.type==='submit-prompt').map(p=>p.data)") == ['Check this']
        return
    sent = ' | '.join(send(js, wait, 1))
    assert 'Check this' in sent
    assert sent.count('PDF text') == int(kept)
    assert ('左段の03行目1頁の本文。' in sent) == kept
    assert ('PDF area' in sent) == (action == 'area')


def test_selected_text_with_overall_dictation(pdf_edit):
    from test_comment_voice import _install_fake_voice_in_cockpit
    js, wait, _, drag, _ = pdf_edit
    _install_fake_voice_in_cockpit(js)
    drag(1, (800, 1700), (4700, 1700))
    wait(f"document.activeElement==={EDITOR}.querySelector('textarea')")
    js.press('#voiceStart')
    wait("__fv.sockets.length===1 && __fv.tracks.length===1")
    js("""const ws=__fv.sockets[0];
          ws.onmessage({data:JSON.stringify({ready:true})});
          ws.onmessage({data:JSON.stringify({generation:0,text:'Check this'})})""")
    wait("promptInput.value==='Check this'")
    assert js(NOTES) == 1
    js.press('#voiceClose')
    sent = ' | '.join(send(js, wait, 1))
    assert 'Check this' in sent and sent.count('左段の03行目1頁の本文。') == 1


def test_rejected_quote_keeps_selection_for_retry(pdf_edit):
    js, wait, client, drag, _ = pdf_edit
    drag(1, (800, 1700), (4700, 1700))
    wait(f"document.activeElement==={EDITOR}.querySelector('textarea')")
    js("""window.originalDeck=pinDeck;
          window.pinDeck=Object.create(originalDeck,{add:{value:()=>{window.refused=true;return false}}})""")
    js.press('.conversation-pdf-region-add')
    wait("window.refused")
    assert js(f"!{EDITOR}.hidden && {NOTES}===0 && !!document.querySelector('.conversation-pdf-region-highlight')")
    js("window.pinDeck=originalDeck")
    client.call('Input.dispatchKeyEvent', type='keyDown', key='Tab', code='Tab', windowsVirtualKeyCode=9)
    js.press('#promptInput')
    assert js(NOTES) == 1


def test_send_immediately_after_adding_empty_quote(pdf_edit):
    js, wait, client, drag, _ = pdf_edit
    js("""(()=>{
      const source=OrreryConversationSource.Source.prototype,request=source.pathRequest;
      source.pathRequest=async function(path,body,options){
        if(body.pdf_version&&!window.releaseVersion)await new Promise(resolve=>window.releaseVersion=resolve);
        return request.call(this,path,body,options);
      };
    })()""")
    drag(1, (800, 1700), (4700, 1700))
    wait(f"!{EDITOR}.hidden")
    js.press('.conversation-pdf-region-add')
    js.press('#promptInput')
    client.call('Input.insertText', text='Check this')
    js.press()
    wait("!!window.releaseVersion")
    assert js(NOTES) == 1
    assert not js("packets.some(p=>p.type==='submit-prompt')")
    js("releaseVersion()")
    wait("!promptBusy && edit.sends===1")
    sent = js("packets.find(p=>p.type==='submit-prompt').data")
    assert 'Check this' in sent and sent.count('左段の03行目1頁の本文。') == 1


def test_numbered_notes_stay_on_the_page_and_open_to_edit_or_remove(pdf_edit):
    js, wait, client, drag, at = pdf_edit
    tags = """[...document.querySelectorAll('button.conversation-pdf-region-tag')].map(tag=>{
      const r=tag.getBoundingClientRect(),page=tag.closest('.conversation-pdf-region-surface').getBoundingClientRect();
      return [tag.textContent,Math.round((r.left-page.left)/page.width*100),Math.round((r.bottom-page.top)/page.height*100)];})"""
    chips = "[...document.querySelectorAll('.pin-number')].map((c,i)=>c.textContent+' · '+pinDeck.reader.document.quotes[i].text)"
    for i, row in enumerate((0, 2)):
        drag(1, (800, 900 + row * 400), (4700, 900 + row * 400))
        wait(f"!{EDITOR}.hidden")
        assert js("[...document.querySelectorAll('span.conversation-pdf-region-tag')].at(-1).textContent") == str(i + 1)
        add_note(js, wait, f'指示{i + 1}', i + 1)
    # The number sits at the end of its text, on the line's upper edge.
    assert js(tags) == [['1', 48, 8], ['2', 48, 16]]
    assert js(chips) == ['1 · 左段の01行目1頁の本文。', '2 · 左段の03行目1頁の本文。']
    assert js("getComputedStyle(document.querySelector('.pin-line textarea')).display") != 'none'
    # Explicitly keep a blank pin. The individual trash removes just that frame.
    drag(1, (5200, 900), (9400, 900))
    wait(f"!{EDITOR}.hidden")
    assert js(NOTES) == 2
    js.press('.conversation-pdf-region-add')
    wait(f"{EDITOR}.hidden && {NOTES}===3")
    js("document.querySelectorAll('.pin-remove')[2].click()")
    assert js(NOTES) == 2
    # Its number opens the note; Enter saves the new comment.
    x, y = js("(()=>{const r=document.querySelectorAll('button.conversation-pdf-region-tag')[1].getBoundingClientRect();"
              "return [r.left+r.width/2,r.top+r.height/2]})()")
    for kind, held in (('mousePressed', 1), ('mouseReleased', 0)):
        client.call('Input.dispatchMouseEvent', type=kind, x=x, y=y, clickCount=1, button='left', buttons=held)
    wait(f"!{EDITOR}.hidden")
    assert js(f"{EDITOR}.querySelector('textarea').value") == '指示2'
    js(f"{EDITOR}.querySelector('textarea').value='直した指示'")
    client.call('Input.dispatchKeyEvent', type='keyDown', key='Enter', code='Enter', windowsVirtualKeyCode=13)
    wait(f"{EDITOR}.hidden")
    # A chip opens its note too. Removing the first renumbers the rest.
    js("document.querySelector('.pin-number').click()")
    wait(f"!{EDITOR}.hidden")
    js(f"{EDITOR}.querySelector('.conversation-pdf-region-remove-note').click()")
    wait(f"{NOTES}===1")
    assert js(tags) == [['1', 48, 16]]
    assert notes_in(send(js, wait, 1)) == [
        ('PDF text · page 1', '左段の03行目1頁の本文。', '直した指示')]
    assert js(tags) == [] and js("document.querySelectorAll('.conversation-pdf-region-highlight').length") == 0


@pytest.mark.parametrize('reopened', [False, True])
def test_a_chip_opens_its_note_on_the_page_while_the_pages_are_closed(pdf_edit, reopened):
    js, wait, client, drag, at = pdf_edit
    pencil = "document.querySelector('.conversation-preview-add-pdf-note')"
    chip = "document.querySelectorAll('.pin-number')[1]"
    short = "document.querySelectorAll('.pin-line').length===2"
    for i, page in enumerate((1, 2)):
        js(f"document.querySelector('.conversation-pdf-region-scroll').scrollTop=document.querySelector('[data-page=\"{page}\"]').offsetTop")
        wait(f"document.querySelector('[data-page=\"{page}\"] img').naturalWidth===" + str(WIDTH))
        drag(page, (800, 1700), (4700, 1700))
        wait(f"!{EDITOR}.hidden")
        add_note(js, wait, f'指示{i + 1}', i + 1)
    if reopened:   # The same PDF opened again, its pages not opened yet.
        js("document.querySelector('.conversation-preview-close').click()")
        js(f"{chip}.click()")
        wait(f"{EDITOR}&&!{EDITOR}.hidden&&{EDITOR}.querySelector('textarea').value==='指示2'")
        js(f"{pencil}.click()")
    else:
        js(f"{pencil}.click()")
    assert js("document.querySelector('.conversation-pdf-edit').hidden") is True
    js(f"{chip}.click()")
    wait(f"{EDITOR}&&!{EDITOR}.hidden&&{EDITOR}.style.visibility==='visible'")
    assert js(f"[{EDITOR}.querySelector('textarea').value,{short},{pencil}.getAttribute('aria-pressed')]") == ['指示2', True, 'true']
    js(f"{EDITOR}.querySelector('textarea').value='直した指示'")
    js(f"{EDITOR}.querySelector('.conversation-pdf-region-add').click()")
    assert [note[2] for note in notes_in(send(js, wait, 1))] == ['指示1', '直した指示']


@pytest.mark.parametrize('pdf_edit', ['paper.pdf', 'brief.docx', 'slides.pptx'], indirect=True)
def test_a_selection_across_columns_is_quoted_and_read_in_reading_order(pdf_edit):
    js, wait, client, drag, at = pdf_edit
    js("document.querySelector('[data-page=\"1\"]').parentElement.style.width='50%'")
    drag(1, (700, 8500), (9400, 900))
    wait(f"!{EDITOR}.hidden")
    add_note(js, wait, 'つなぐ', 1)
    note = notes_in(send(js, wait, 1))[0]
    assert note[1] == '左段の20行目1頁の本文。右段の01行目1頁の本文。'


def test_one_hundred_and_twenty_text_notes_are_sent_together_and_leave_nothing_behind(pdf_edit):
    js, wait, client, drag, at = pdf_edit
    expected = []
    for i in range(120):
        row = i % 3
        y = 900 + row * 400
        drag(1, (800, y), (4700, y))
        wait(f"!{EDITOR}.hidden")
        comment = f'指示 {i + 1}'
        add_note(js, wait, comment, i + 1)
        expected.append((f'左段の{row + 1:02}行目1頁の本文。', comment))
    sent = notes_in(send(js, wait, 1))
    assert [(quote, comment) for _, quote, comment in sent] == expected
    assert view_state(js)['open'] and view_state(js)['frame']
    assert js(NOTES) == 0


def test_the_257th_note_is_refused_and_nothing_written_is_lost(pdf_edit):
    js, wait, client, drag, at = pdf_edit
    js("""(() => {const real=pinDeck;
      window.pinDeck=Object.create(real,{add:{value:(value,...rest)=>{window.staged=value;return real.add(value,...rest);}}});})()""")
    drag(1, (800, 900), (4700, 900))
    wait(f"!{EDITOR}.hidden")
    add_note(js, wait, '指示 1', 1)
    # The next ones go straight to the reply box: selecting each on the page would take half a minute.
    assert js("""(() => {for(let i=2;i<=256;i++)
      if(pinDeck.add({...staged,text:'引用 '+i,comment:'指示 '+i},()=>{},{append:true})!==true)return i;})()""") is None
    draft = '[pinDeck.reader.version,JSON.stringify(pinDeck.reader.document)]'
    before = js(draft)
    drag(1, (800, 1300), (4700, 1300))
    wait(f"!{EDITOR}.hidden")
    js(f"{EDITOR}.querySelector('textarea').value='指示 257';{EDITOR}.querySelector('.conversation-pdf-region-add').click()")
    wait("toastEl.textContent==='Select up to 256 document notes.'")
    assert js(draft) == before and js(NOTES) == 256
    assert js(f"!{EDITOR}.hidden&&{EDITOR}.querySelector('textarea').value") == '指示 257'


@pytest.mark.parametrize('replaced', ['saved-file', 'open-pdf'])
def test_a_note_is_not_sent_once_its_pdf_was_replaced(pdf_edit, replaced):
    js, wait, client, drag, at = pdf_edit
    drag(1, (800, 900), (4700, 900))
    wait(f"!{EDITOR}.hidden")
    add_note(js, wait, 'ここを直す', 1)
    wait("!promptSendBtn.disabled && !document.hidden")
    if replaced == 'saved-file':
        js("""(() => {const s=OrreryConversationSource.Source.prototype,ask=s.pathRequest;window.putBack=()=>{s.pathRequest=ask;};
          s.pathRequest=async(path,body)=>body.pdf_version?{ok:false}:ask(path,body);})()""")
        told = 'PDF changed or unavailable. Reopen it and check the notes.'
    else:
        js("""(() => {const src=edit.frame.getAttribute('src');window.putBack=()=>{edit.frame.setAttribute('src',src);};
          edit.frame.setAttribute('src',src.replace('m'.repeat(32),'x'.repeat(32)));})()""")
        told = 'PDF changed or unavailable. Reopen it and check the notes.'
    js.press()
    wait(f'!promptBusy&&toastEl.textContent.includes({json.dumps(told)})')
    assert js("edit.sends===0&&!packets.some(packet=>packet.type==='submit-prompt')")
    assert js('pinDeck.reader.document.quotes.map(note=>note.comment)') == ['ここを直す']
    js('putBack()')
    wait("!toastEl.classList.contains('on')")
    assert [comment for *_, comment in notes_in(send(js, wait, 1))] == ['ここを直す']


def test_an_unfinished_comment_survives_a_hidden_window(pdf_edit):
    js, wait, client, drag, at = pdf_edit
    drag(1, (800, 900), (4700, 900))
    wait(f"!{EDITOR}.hidden")
    js(f"{EDITOR}.querySelector('textarea').value='途中'")
    js("""(() => {
      Object.defineProperty(document,'hidden',{configurable:true,get:()=>true});
      document.dispatchEvent(new Event('visibilitychange'));
      delete document.hidden;document.dispatchEvent(new Event('visibilitychange'));
    })()""")
    assert js(f"!{EDITOR}.hidden&&{EDITOR}.querySelector('textarea').value") == '途中'
    add_note(js, wait, '途中から続き', 1)


def test_the_pages_have_no_tool_row_and_a_drag_from_blank_paper_draws_an_area(pdf_edit):
    js, wait, client, drag, at = pdf_edit
    form = "document.querySelector('.conversation-pdf-edit')"
    assert js(f"[...{form}.children].map(node=>node.tagName)") == ['SECTION']
    assert js("getComputedStyle(document.querySelector('.conversation-pdf-region-status')).display") == 'none'
    float_ = "document.querySelector('.conversation-pdf-region-float')"
    assert js(f"{float_}.innerText.replace(/\\s+/g,' ').trim()") == '/ 3 − 100% +'
    zoom = "document.querySelector('[aria-label=\"Reset zoom\"]').textContent"
    seen = []
    while not js("document.querySelector('[aria-label=\"Zoom in\"]').disabled"):
        js("document.querySelector('[aria-label=\"Zoom in\"]').click()")
        seen.append(js(zoom))
    assert seen == ['125%', '150%', '200%', '300%']
    js("document.querySelector('[aria-label=\"Reset zoom\"]').click()")
    assert js(zoom) == '100%'
    drag(1, (5200, 650), (9000, 2400))
    wait(f"!{EDITOR}.hidden")
    assert js("document.querySelectorAll('.conversation-pdf-region-marker').length") == 1


def test_a_pdf_named_in_the_text_opens_as_its_chip_does(pdf_edit):
    js, wait, client, drag, at = pdf_edit
    js("""(() => {
      const source=OrreryConversationSource.Source.prototype,chip={id:'a'.repeat(32),label:'paper.pdf',kind:'file',pdf_location:'1'.repeat(64)};
      const text='See /fixture/work/paper.pdf\\n\\nand /fixture/away/other.pdf';
      source.read=async()=>({ok:true,agent:'ReviewFixture',mode:'cursor',before:'start',after:'named',events:[
        {id:'pdf',kind:'text',role:'assistant',text:'Paper',references:[chip]},{id:'named',kind:'text',role:'assistant',text}]});
      source.probePaths=async texts=>texts.map(text=>({shown:text,path:text}));
      source.pathPreview=async path=>({ok:true,kind:'pdf',label:path.split('/').pop(),location:(path.includes('/work/')?'1':'2').repeat(64)});
      document.querySelector('.conversation-preview-close').click();conversationView.close();conversationView.open();
    })()""")
    links = "document.querySelectorAll('[data-event-id=named] a[data-local-path]')"
    wait(f"{links}.length===2")
    js(f"{links}[1].click()")
    notice = "document.querySelector('.conversation-preview-notice').textContent"
    wait(f"document.querySelector('.conversation-preview-notice')&&{notice}==='Ask the agent to share this file with show_files, then open it from the conversation.'")
    assert js("document.querySelector('.conversation-preview iframe')===null")
    js(f"{links}[0].click()")
    wait("document.querySelector('.conversation-preview iframe')!==null")
    assert js("document.querySelector('.conversation-file').getAttribute('aria-pressed')") == 'true'
    js("document.querySelector('.conversation-preview-add-pdf-note').click()")
    wait("document.querySelector('[data-page=\"1\"] img')?.naturalWidth===" + str(WIDTH))


def test_a_confirmation_lies_over_the_page_and_does_not_move_it(pdf_edit):
    js, wait, client, drag, at = pdf_edit
    said = "document.querySelector('.conversation-pdf-region-said')"
    before = at(1, 0, 0)
    drag(1, (800, 1700), (4700, 1700))
    wait(f"!{EDITOR}.hidden && {EDITOR}.style.visibility==='visible'")
    client.call('Input.insertText', text='短く')
    wait(f"{NOTES}===1")
    js.press('.conversation-pdf-region-add')
    assert js(f"{said}.textContent") == 'Note updated.'
    assert at(1, 0, 0) == before
    inside = js(f"""(() => {{
      const box=({said}).getBoundingClientRect(),page=document.querySelector('.conversation-pdf-region-scroll').getBoundingClientRect();
      return box.height>0&&box.top>=page.top&&box.left>=page.left&&box.right<=page.right;
    }})()""")
    assert inside
    wait(f"{said}.textContent===''")
    assert at(1, 0, 0) == before and js(f"getComputedStyle({said}).display") == 'none'


def test_without_text_positions_the_page_says_so_and_areas_still_work(pdf_edit):
    """The text reader is an optional part of the Mac app; a page then has a picture only."""
    js, wait, client, drag, at = pdf_edit
    js("editPages=editPages.map(page=>({...page,pages:null,lines:[]}));"
       "document.querySelector('.conversation-preview-close').click();"
       "document.querySelector('.conversation-files .conversation-file').click()")
    wait("document.querySelector('.conversation-preview-add-pdf-note')!==null")
    js("document.querySelector('.conversation-preview-add-pdf-note').click()")
    wait("document.querySelector('[data-page=\"1\"] img')?.naturalWidth===" + str(WIDTH))
    status = "document.querySelector('.conversation-pdf-region-status')"
    wait(f"{status}.textContent!==''")
    assert js(f"{status}.textContent") == 'The text of this page could not be read, so it cannot be selected. You can still draw an area to add a note.'
    assert js(f"getComputedStyle({status}).display") != 'none'
    drag(1, (800, 900), (4700, 1700))
    wait(f"!{EDITOR}.hidden")
    add_note(js, wait, '図の指示', 1)
    sent = '\n'.join(send(js, wait, 1))
    assert '図の指示' in sent and 'page 1' in sent.lower()


CLOSE = "document.querySelector('.conversation-preview-close').click();"
CHIP = "document.querySelector('.conversation-files .conversation-file').click()"


def go_to(js, number):
    js("(()=>{const page=document.querySelector('.conversation-pdf-region-pageno input');"
       f"page.value='{number}';page.dispatchEvent(new Event('change',{{bubbles:true}}));}})()")


def test_a_typed_page_shows_when_the_page_count_is_unknown(pdf_edit):
    """Without the text reader only one page stands in the view at a time."""
    js, wait, client, drag, at = pdf_edit
    js("editPages=editPages.map(page=>({...page,pages:null,lines:[]}));" + CLOSE + CHIP)
    wait("document.querySelector('.conversation-preview-add-pdf-note')!==null")
    js("document.querySelector('.conversation-preview-add-pdf-note').click()")
    wait("document.querySelector('.conversation-pdf-region-surface[data-page=\"1\"] img')?.naturalWidth>0")
    go_to(js, 2)
    wait("document.querySelector('.conversation-pdf-region-surface[data-page=\"2\"] img')?.naturalWidth>0")
    # A page that could not be read can be asked for again.
    js("window.pages=editPages;editPages=[]")
    go_to(js, 1)
    wait("document.querySelector('.conversation-pdf-region-status').textContent.startsWith('PDF pages are unavailable')")
    js("editPages=pages;document.querySelector('.conversation-preview-add-pdf-note').click();"
       "document.querySelector('.conversation-preview-add-pdf-note').click()")
    wait("document.querySelector('.conversation-pdf-region-surface[data-page=\"1\"] img')?.naturalWidth>0")


@pytest.mark.parametrize('above', [True, False])
def test_comment_keeps_side_when_wrapping_in_short_window(pdf_edit, above):
    js, wait, client, drag, at = pdf_edit
    client.call('Emulation.setDeviceMetricsOverride', width=993, height=575, deviceScaleFactor=1, mobile=False)
    js(f"""window.scrollBox=document.querySelector('.conversation-pdf-region-scroll');
        window.commentBox={EDITOR};window.field=commentBox.querySelector('textarea');
        window.lineTop=()=>{{const r=document.querySelector('.conversation-pdf-region-surface[data-page="1"]').getBoundingClientRect();
          return r.top+r.height*.4}};
        scrollBox.scrollTop+=lineTop()-scrollBox.getBoundingClientRect().top-{110 if above else 60}""")
    drag(1, (800, 4100), (4700, 4100))
    wait("!commentBox.hidden && commentBox.style.visibility==='visible'")
    side = "commentBox.getBoundingClientRect().bottom<=lineTop()" if above else "commentBox.getBoundingClientRect().top>lineTop()"
    assert js(side)
    for text in ['one\ntwo', 'more\n' * 12, 'short']:
        js(f"""(async()=>{{field.value={json.dumps(text)};field.dispatchEvent(new Event('input'));
             await new Promise(requestAnimationFrame)}})()""")
        assert js(side)
        assert js("commentBox.getBoundingClientRect().top>=scrollBox.getBoundingClientRect().top-1")
        if len(text) > 20:
            assert js("field.scrollHeight>field.clientHeight")
