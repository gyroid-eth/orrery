"""Links of a PDF page: what the reader part gives, what the backend lets through, and clicks in the notes view."""
import json
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

import orrery_backend as backend
from test_conversation_pdf_edit import EDITOR, cockpit, pdf_edit
from pdf_note_steps import line

BRIDGE = Path(__file__).resolve().parents[1]
WEB = 'https://example.com/paper?a=1#b'
LINKS = [dict(box=[800, 1200, 1600, 1400], page=3, y=5000), dict(box=[2000, 1200, 2800, 1400], url=WEB),
         dict(box=[5200, 1600, 9000, 1800], url=WEB)]


def linked_pdf():
    """Two pages; the first has one link of every kind that matters here."""
    def link(x, rest):
        return b'<</Type/Annot/Subtype/Link/Rect[%d 700 %d 720]%s>>' % (x, x + 40, rest)
    notes = [link(60, b'/Dest[4 0 R/XYZ 0 200 0]'), link(120, b'/A<</S/GoTo/D[4 0 R/Fit]>>'),
             link(180, b'/A<</S/URI/URI(https://example.com/paper?a=1#b)>>'),
             link(240, b'/A<</S/URI/URI(file:///etc/hosts)>>'), link(300, b'/A<</S/URI/URI(javascript:alert\\(1\\))>>'),
             link(360, b'/A<</S/JavaScript/JS(app.alert\\(1\\))>>'), link(420, b'/A<</S/Launch/F(run.app)>>'),
             link(480, b'/A<</S/GoToR/F(other.pdf)/D[0/Fit]>>')]
    body = b'BT /F 10 Tf 60 705 Td (See the reference) Tj ET'
    page = b'<</Type/Page/Parent 2 0 R/MediaBox[0 0 600 800]/Contents 5 0 R/Resources<</Font<</F 6 0 R>>>>%s>>'
    parts = [b'<</Type/Catalog/Pages 2 0 R>>', b'<</Type/Pages/Kids[3 0 R 4 0 R]/Count 2>>',
             page % (b'/Annots[' + b''.join(notes) + b']'), page % b'',
             b'<</Length %d>>stream\n%s\nendstream' % (len(body), body),
             b'<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>']
    data, offsets = b'%PDF-1.4\n', []
    for number, part in enumerate(parts, 1):
        offsets.append(len(data))
        data += b'%d 0 obj%s\nendobj\n' % (number, part)
    table = len(data)
    data += b'xref\n0 7\n0000000000 65535 f \n' + b''.join(b'%010d 00000 n \n' % at for at in offsets)
    return data + b'trailer<</Size 7/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF' % table


@pytest.mark.skipif(sys.platform != 'darwin' or shutil.which('swiftc') is None, reason='PDFKit and the Swift compiler are required')
def test_the_reader_gives_only_web_links_and_places_in_the_document(tmp_path):
    reader = tmp_path / 'reader'
    subprocess.run(['swiftc', str(BRIDGE.parent / 'app/src-tauri/helpers/pdf-page-reader.swift'), '-o', str(reader)],
                   check=True, capture_output=True, timeout=120)

    def read(*args):
        return json.loads(subprocess.run([str(reader), *args], input=linked_pdf(), capture_output=True, timeout=30).stdout)
    reply = read('1', 'lines')
    assert reply['links'] == [dict(box=[1000, 1000, 1667, 1250], page=2, y=7500), dict(box=[2000, 1000, 2667, 1250], page=2, y=0),
                              dict(box=[3000, 1000, 3667, 1250], url=WEB)]
    assert [line['text'] for line in reply['lines']] == ['See the reference']
    assert read('2', 'lines')['links'] == []
    # The reply for reading aloud keeps its form.
    assert set(read('1')) == {'page', 'page_count', 'text', 'at', 'layout', 'warnings'}


def test_the_backend_checks_every_link_again():
    good = LINKS + [dict(box=[0, 0, 1, 1], url='HTTP://example.com')]
    box = [0, 0, 10, 10]
    bad = [dict(box=box, url=url) for url in ('file:///etc/hosts', 'javascript:alert(1)', 'https://', 'https://a b', '//example.com',
                                              'https://example.com/' + 'a' * 2048, 'https://[', None)]
    bad += [dict(box=box, page=page, y=0) for page in (0, 4, True, '1')] + [dict(box=box, page=1, y=y) for y in (-1, 10001, None)]
    bad += [dict(box=b, url=WEB) for b in ([0, 0, 10], [10, 0, 10, 10], [0, 0, 10, 10001], '0011', None)]
    bad += [dict(box=box), dict(box=box, url=WEB, page=1, y=0), dict(url=WEB), None, 'link', 3]
    assert backend._pdf_note_links(bad + good, 3) == good
    assert backend._pdf_note_links(good * 400, 3) == (good * 400)[:backend.PDF_NOTE_MAX_LINKS]
    for value in (None, {}, 'links'):   # an older reader part gives none
        assert backend._pdf_note_links(value, 3) == []


def open_with_links(js, wait):
    js("document.querySelector('.conversation-preview-add-pdf-note').click()")
    js(f"editPages[0].links={json.dumps(LINKS)};window.opened=[];"
       "{const prior=window.fetch;window.fetch=(input,options)=>input==='/telemetry/open-url'?"
       "(opened.push(JSON.parse(options.body).url),Promise.resolve(Response.json({ok:true}))):prior(input,options)}")
    js("document.querySelector('.conversation-preview .conversation-preview-close').click()")
    wait("document.querySelector('.conversation-preview').hidden")
    js("document.querySelector('.conversation-files .conversation-file').click()")
    wait("document.querySelector('.conversation-preview iframe') !== null")
    js("document.querySelector('.conversation-preview-add-pdf-note').click()")
    wait("document.querySelector('[data-page=\"1\"] img')?.naturalWidth>0")


def click(client, spot):
    for kind, buttons in (('mouseMoved', 0), ('mousePressed', 1), ('mouseReleased', 0)):
        client.call('Input.dispatchMouseEvent', type=kind, x=spot[0], y=spot[1], button='left', buttons=buttons, clickCount=1)


SHEET = "document.querySelector('.conversation-pdf-region-pages')"
TOP = "document.querySelector('.conversation-pdf-region-scroll').scrollTop"


def test_a_click_follows_a_link_and_a_drag_still_quotes(pdf_edit):
    js, wait, client, drag, at = pdf_edit
    open_with_links(js, wait)
    top = js(TOP)
    click(client, at(1, 2400, 1300))
    wait(f"opened.length===1&&opened[0]==={json.dumps(WEB)}")
    assert js(f"[{SHEET}.style.cursor,{SHEET}.title]") == ['pointer', WEB]
    assert js(TOP) == top
    # The same words can be quoted, and no link opens while a note is being written.
    drag(1, (820, 1300), (3000, 1300))
    wait(f"!{EDITOR}.hidden")
    js(f"{EDITOR}.querySelector('textarea').value='書きかけ'")
    click(client, at(1, 2400, 1250))
    assert js(f"opened.length===1&&{EDITOR}.querySelector('textarea').value==='書きかけ'") is True
    js(f"{EDITOR}.querySelector('textarea').value=''")
    # The first click only closes the empty note.
    click(client, at(1, 2400, 1250))
    assert js(f"{EDITOR}.hidden&&opened.length===1") is True
    click(client, at(1, 1200, 1300))
    wait("document.querySelector('[aria-label=\"PDF page\"]').value==='3'")
    # The last page may end before its middle can come to the top.
    assert js("""(()=>{const p=document.querySelector('[data-page="3"]'),s=document.querySelector('.conversation-pdf-region-scroll');
      return Math.abs(s.scrollTop-Math.min(p.offsetTop+p.offsetHeight/2-12,s.scrollHeight-s.clientHeight))<2})()""") is True


def hold_checks(js):
    js("""window.checks=[];(()=>{const source=OrreryConversationSource.Source.prototype,prior=source.pathRequest;
      source.pathRequest=function(path,body,...more){
        if(!body.pdf_version)return prior.call(this,path,body,...more);
        return new Promise((resolve,reject)=>checks.push({resolve,reject}));};})()""")


@pytest.mark.parametrize('x', [1200, 2400])
@pytest.mark.parametrize('answer', ['changed', 'failed', 'closed', 'pressed again'])
def test_an_old_link_is_not_followed(pdf_edit, x, answer):
    js, wait, client, drag, at = pdf_edit
    open_with_links(js, wait)
    hold_checks(js)
    top = js(TOP)
    click(client, at(1, x, 1300))
    wait('checks.length===1')
    assert js(f"[opened.length,{TOP}]") == [0, top]   # nothing happens before the answer
    if answer == 'closed':
        js("document.querySelector('.conversation-preview-add-pdf-note').click()")
    elif answer == 'pressed again':
        spot = at(1, 5000, 1900)   # between the columns
        assert js(f"document.elementFromPoint({spot[0]},{spot[1]}).closest('.conversation-pdf-region-pages')!==null")
        click(client, spot)
    js("checks[0].reject(Error('busy'))" if answer == 'failed' else
       f"checks[0].resolve({{ok:{json.dumps(answer != 'changed')}}})")
    js("new Promise(resolve=>setTimeout(()=>resolve(1),200))")
    assert js('opened.length') == 0
    if answer != 'closed':
        assert js(TOP) == top
    told = js("document.querySelector('.conversation-pdf-region-status').textContent")
    assert ('Reopen it before following a link' in told) == (answer in ('changed', 'failed'))


def test_two_presses_during_the_check_open_the_page_once(pdf_edit):
    js, wait, client, drag, at = pdf_edit
    open_with_links(js, wait)
    hold_checks(js)
    click(client, at(1, 2400, 1300))
    wait('checks.length===1')
    click(client, at(1, 2400, 1300))
    js("checks[0].resolve({ok:true})")
    wait('checks.length===2')   # one request at a time
    assert js('opened.length') == 0
    js("checks[1].resolve({ok:true})")
    wait('opened.length===1')
    js("new Promise(resolve=>setTimeout(()=>resolve(1),200))")
    assert js('opened') == [WEB]
