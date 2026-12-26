"""The column of small pages beside every view of a PDF: ordinary, Edit, reading aloud and full screen."""
import json

import pytest

from test_conversation_pdf_edit import pdf_edit
from test_conversation_review_regressions import cockpit
from test_pdf_everywhere import FULL, HOST, PENCIL, SHUT, open_note_pdf
from test_pdf_page_tools import KEY, SHOWN, THUMBS, click

LIST = KEY.format('Page thumbnails')
COLUMN = "document.querySelector('.conversation-pdf-region-thumbs')"
FRAME = "document.querySelector('.conversation-preview iframe')"
COPY = "document.querySelector('.conversation-pdf-copy')"
KEYS = ("[...document.querySelectorAll('.conversation-pdf-region-float :is(button,input)')]"
        ".filter(e=>e.getClientRects().length).map(e=>e.getAttribute('aria-label'))")
WHERE = FRAME + ".contentWindow.location.hash"
WIDE = "[...document.querySelectorAll('.conversation-preview iframe')].map(f=>f.clientWidth)"
CURRENT = f"{THUMBS}.map(e=>e.hasAttribute('aria-current'))"
REASON = 'PDF pages are unavailable here. Reopen the PDF and try again.'


def box(js, element):
    return js(f"(()=>{{const r={element}.getBoundingClientRect();return [r.left,r.top,r.right,r.bottom].map(Math.round)}})()")


def ordinary(js, wait, note=False):
    """The PDF as it opens, with nothing loaded for its pages yet."""
    if note:
        open_note_pdf(js, wait)
    else:
        js(f"{SHUT}.click();edit.requests.length=0;document.querySelector('.conversation-files .conversation-file').click()")
        wait(FRAME + '!==null')
    js(f"window.frame={FRAME};window.loads=0;frame.addEventListener('load',()=>loads++)")
    js("new Promise(r=>setTimeout(r,300))")
    js("loads=0")


def shown(js, wait):
    js(LIST + '.click()')
    wait(f"{THUMBS}.length===3&&{THUMBS}.every(item=>item.firstChild.width===220)")


@pytest.mark.parametrize('note', [False, True], ids=['file', 'note'])
def test_the_column_stands_beside_the_ordinary_view_and_turns_its_pages(pdf_edit, note):
    js, wait, client, drag, at = pdf_edit
    client.call('Emulation.setDeviceMetricsOverride', width=1440, height=900, deviceScaleFactor=1, mobile=False)
    ordinary(js, wait, note)
    assert js(KEYS) == ['Page thumbnails'] and js(COLUMN + '.hidden') and js('edit.requests.length') == 0
    alone, pane, key = box(js, FRAME), box(js, HOST), box(js, LIST)
    assert alone[0] < key[0] and key[2] < alone[2] and key[3] < alone[3]
    shown(js, wait)
    column, page = box(js, COLUMN), box(js, FRAME)
    assert box(js, LIST) == key
    assert column[2] <= page[0] and column[0] >= box(js, HOST)[0] and page[1] == column[1] == alone[1] and page[3] == column[3] == alone[3]
    # WebKit's own view would be cut off in less room: the PDF stays as wide as it was.
    if note:
        assert page == alone and box(js, HOST) == [pane[0] - 76, *pane[1:]]
    else:
        # The margins give way. The few pixels left over are less than the blank edge around WebKit's pages.
        assert page[2] - page[0] >= alone[2] - alone[0] - 18 and box(js, HOST) == pane
    assert js("(e=>e.scrollWidth<=e.clientWidth&&e.scrollHeight<=e.clientHeight)(document.querySelector('.conversation-preview-content'))")
    # The browser's own view cannot tell which page it shows, so none is marked.
    assert not any(js(CURRENT))
    click(js, client, THUMBS + '[2]')
    first = js(WHERE)
    assert first.startswith('#page=3&')
    # After scrolling away by hand the same page is reached again.
    click(js, client, THUMBS + '[2]')
    assert js(WHERE).startswith('#page=3&') and js(WHERE) != first
    assert js(f"frame==={FRAME}&&frame.isConnected&&loads===0")
    js(LIST + '.click()')
    assert js(COLUMN + '.hidden') and box(js, FRAME) == alone


def test_the_column_stays_through_edit_and_full_screen(pdf_edit):
    js, wait, client, drag, at = pdf_edit
    client.call('Emulation.setDeviceMetricsOverride', width=1440, height=900, deviceScaleFactor=1, mobile=False)
    ordinary(js, wait)
    shown(js, wait)
    click(js, client, THUMBS + '[2]')
    js(PENCIL + '.click()')
    # Edit starts at the page chosen beside the ordinary view.
    wait(f"{SHOWN}==='3'&&document.querySelector('[data-page=\"3\"] img').naturalWidth>0")
    assert js(CURRENT) == [False, False, True] and not js(COLUMN + '.hidden')
    assert js(KEYS) == ['Page thumbnails', 'Find in PDF', 'PDF page', 'Zoom out', 'Reset zoom', 'Zoom in']
    column, sheet = box(js, COLUMN), box(js, "document.querySelector('.conversation-pdf-region-scroll')")
    assert column[2] <= sheet[0] and column[0] >= box(js, HOST)[0]
    where = js(WHERE)
    click(js, client, THUMBS + '[0]')
    wait(f"{SHOWN}==='1'")
    assert js(CURRENT) == [True, False, False] and js(WHERE) == where
    js(FULL + '.click()')
    assert not js(COLUMN + '.hidden') and box(js, HOST) == [0, 0, 1440, 900]
    click(js, client, THUMBS + '[1]')
    wait(f"{SHOWN}==='2'")
    js(PENCIL + '.click()')
    # The copy for full screen opens at the page chosen last and is as wide with the column as without.
    assert js(KEYS) == ['Page thumbnails'] and not any(js(CURRENT)) and box(js, COLUMN)[2] <= box(js, COPY)[0]
    assert js(COPY + '.src').endswith(where) and where.startswith('#page=3&')
    wide = js(WIDE)
    js(LIST + '.click()')
    assert js(COLUMN + '.hidden') and js(WIDE) == wide and wide[1] == 1440 - 116
    js(LIST + '.click()')
    wait(f"{COPY}.contentWindow.location.href!=='about:blank'")
    click(js, client, THUMBS + '[1]')
    assert js(WHERE).startswith('#page=2&') and js(COPY + '.contentWindow.location.hash') == js(WHERE) and js('loads') == 0
    js(SHUT + '.click()')
    assert not js(COLUMN + '.hidden') and js(LIST + ".getAttribute('aria-pressed')") == 'true' and js(COPY + '===null')
    js(PENCIL + '.click()')
    js(LIST + '.click()')
    assert js(COLUMN + '.hidden')


def test_a_narrow_pane_keeps_its_conversation_above_the_pages(pdf_edit):
    js, wait, client, drag, at = pdf_edit
    client.call('Emulation.setDeviceMetricsOverride', width=1440, height=900, deviceScaleFactor=1, mobile=False)
    js("createPane('OtherFixture',{paneId:'%902',windowId:'@902',width:80,height:20});"
       "replaceSplitSessions(['ReviewFixture','OtherFixture']);splitVisible=true;focusSplitSession('ReviewFixture')")
    ordinary(js, wait, True)
    places = lambda: [box(js, "document.querySelector('.conversation-thread')"), box(js, HOST)]
    thread, pane = before = places()
    assert pane[2] - pane[0] < 600 and thread[3] - thread[1] > 200 and thread[3] <= pane[1]
    # However many pages there are, neither the column nor Edit makes the preview taller.
    shown(js, wait)
    assert places() == before and box(js, COLUMN)[3] <= pane[3]
    js(PENCIL + '.click()')
    wait("document.querySelectorAll('.conversation-pdf-region-surface img').length>0")
    assert places() == before and box(js, LIST)[3] <= pane[3]


def test_the_column_and_edit_share_the_pages_being_loaded(pdf_edit):
    js, wait, client, drag, at = pdf_edit
    js("""(()=>{const s=OrreryConversationSource.Source.prototype,prior=s.pathRequest;
      s.pathRequest=async(path,body)=>{await new Promise(r=>setTimeout(r,400));return prior(path,body);};})()""")
    ordinary(js, wait)
    js(f"{LIST}.click();{PENCIL}.click()")
    wait(f"{THUMBS}.length===3&&document.querySelector('[data-page=\"1\"] img')?.naturalWidth>0")
    assert js("edit.requests.filter(r=>r.pdf_page===1).length") == 1
    # Closed and opened again before the first page has come.
    ordinary(js, wait)
    js(f"{LIST}.click();{LIST}.click();{LIST}.click()")
    wait(f"{THUMBS}.length===3&&{THUMBS}.every(item=>item.firstChild.width===220)")


def test_the_column_says_when_there_are_no_pages(pdf_edit):
    js, wait, client, drag, at = pdf_edit
    js("""(()=>{const s=OrreryConversationSource.Source.prototype,prior=s.pathRequest;window.refuse=true;
      s.pathRequest=async(path,body)=>{if(refuse)throw Error('pdf_renderer_unavailable');return prior(path,body);};})()""")
    ordinary(js, wait)
    js(LIST + '.click()')
    wait(f"{COLUMN}.textContent==={json.dumps(REASON)}")
    js(f"refuse=false;{LIST}.click()")
    shown(js, wait)
    assert js(COLUMN + '.innerText.replace(/\\s+/g," ").trim()') == '1 2 3'
