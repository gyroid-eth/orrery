"""A PDF that is open follows its file when the agent saves it again."""
import base64
import json
import struct
import zlib

import pytest

from test_conversation_pdf_edit import EDITOR, HEIGHT, NOTES, WIDTH, add_note, notes_in, page_text, pdf_edit, send
from test_conversation_review_regressions import cockpit
from test_pdf_everywhere import open_note_pdf
from pdf_note_steps import press

EDIT = "document.querySelector('.conversation-preview-add-pdf-note')"
SCROLL = "document.querySelector('.conversation-pdf-region-scroll')"
STATUS = "document.querySelector('.conversation-pdf-region-status').textContent"
FRAMES = "[...document.querySelectorAll('.conversation-preview-content > iframe')]"
OLD, NEW = (255, 255, 255), (200, 220, 255)


def pages(version, count=3, colour=NEW, change=lambda page, lines: lines, square=None):
    """What the server draws from one saved file. `square`: a black one of 100 pixels there, on every page."""
    def chunk(kind, data):
        return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data))
    row = b'\0' + bytes(colour) * WIDTH
    rows = row * HEIGHT
    if square:
        x, y = square
        rows = row * y + (b'\0' + bytes(colour) * x + b'\0' * 300 + bytes(colour) * (WIDTH - x - 100)) * 100 + row * (HEIGHT - y - 100)
    png = base64.b64encode(b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', WIDTH, HEIGHT, 8, 2, 0, 0, 0))
                           + chunk(b'IDAT', zlib.compress(rows)) + chunk(b'IEND', b'')).decode()
    return [dict(ok=True, kind='pdf-page', mime='image/png', data=png, page=page, width=WIDTH, height=HEIGHT,
                 pdf_version=version * 64, pages=count, lines=change(page, page_text(page))) for page in range(1, count + 1)]


# As the server: a grant belongs to one saved file and is refused once that file is replaced.
DISK = """(()=>{
  const source=OrreryConversationSource.Source.prototype,gone=()=>{throw Object.assign(Error('The file changed during this read.'),{code:'preview_changed'});};
  window.disk={version:'c',media:'m'.repeat(32),pages:editPages,readable:true,log:[],cards:[]};
  window.rebuild=(version,pages)=>{Object.assign(disk,{version,pages,media:version.repeat(32),log:[]});};
  source.reference=async()=>{disk.log.push('open');if(!disk.readable)gone();
    return {ok:true,kind:'pdf',mime:'application/pdf',media:disk.media,label:'paper.pdf',location:'1'.repeat(64)};};
  source.documentMedia=async({media})=>{disk.log.push('look');if(media!==disk.media)gone();
    return {url:'/telemetry/conversation/markdown-media?media='+media,mime:'application/pdf'};};
  source.pathRequest=async(path,body)=>{
    edit.requests.push(body);if(body.media!==disk.media||!disk.readable)gone();
    if(body.pdf_version)return {ok:body.pdf_version===disk.version.repeat(64)};
    disk.log.push('page '+body.pdf_page);
    if(!disk.pages[body.pdf_page-1])throw Object.assign(Error('pdf_page_out_of_range'),{code:'pdf_page_out_of_range'});
    await new Promise(resolve=>setTimeout(resolve,30));
    return disk.pages[body.pdf_page-1];
  };
  source.read=async()=>({ok:true,agent:'ReviewFixture',mode:'cursor',before:'start',after:'end'+disk.cards.length,events:[
    {id:'pdf',kind:'text',role:'assistant',text:'Paper',references:[{id:'a'.repeat(32),label:'paper.pdf',kind:'file',pdf_location:'1'.repeat(64)}]},...disk.cards]});
  window.colour=page=>{
    const image=document.querySelector('.conversation-pdf-region-surface[data-page="'+page+'"] img');
    if(!image||image.hidden||!image.complete||!image.naturalWidth)return null;
    const pen=Object.assign(document.createElement('canvas'),{width:1,height:1}).getContext('2d');
    pen.drawImage(image,0,0,1,1);return [...pen.getImageData(0,0,1,1).data].slice(0,3);
  };
})()"""


def rebuild(js, version='d', **how):
    js(f"rebuild({json.dumps(version)},{json.dumps(pages(version, **how))})")


def works(js, state='work'):
    js(f"edit.agent.act_state='{state}';for(const list of [liveRosterAgents,currentAgents])for(const a of list)a.act_state='{state}';"
       "document.dispatchEvent(new Event('oc:reader-activity'))")


def work_ends(js):
    """The agent works and stops, as the page hears it."""
    works(js)
    works(js, 'wait')


def card(js, location='1'):
    """show_files names a PDF in this conversation."""
    js(f"""disk.cards.push({{id:'card'+disk.cards.length,kind:'tool',role:'assistant',text:'mcp__orrery-mail__show_files',
      references:[{{id:'b'.repeat(32),label:'paper.pdf',kind:'file',pdf_location:{json.dumps(location * 64)}}}]}});conversationView.refresh()""")


def shows(page, colour):
    return f"JSON.stringify(colour({page}))==={json.dumps(json.dumps(list(colour), separators=(',', ':')))}"


@pytest.fixture
def paper(pdf_edit):
    js, wait, client, drag, at = pdf_edit
    js(DISK)
    # Open it again, so that the grant is the one of this disk.
    js("document.querySelector('.conversation-preview-close').click();document.querySelector('.conversation-files .conversation-file').click()")
    wait(f"{EDIT}!==null&&{FRAMES}.length===1")
    js(f"window.sizes=()=>{FRAMES}.map(f=>[f.offsetWidth,f.offsetHeight]);window.plainSize=sizes()[0]")
    js(EDIT + '.click()')
    wait(shows(1, OLD))
    return js, wait, client, drag, at


def place(js):
    return js(f"""[document.querySelector('.conversation-pdf-region-surface[data-page="2"]').getBoundingClientRect().top,{SCROLL}.scrollLeft,document.querySelector('[aria-label="Reset zoom"]').textContent,
      document.querySelector('[aria-label="PDF page"]').value,document.querySelector('.conversation-preview').hasAttribute('data-pdf-pages'),
      !document.querySelector('.conversation-pdf-region-thumbs').hidden]""")


@pytest.mark.parametrize('told', ['work ends', 'card'])
def test_the_new_file_takes_its_place_at_the_same_page_position_and_zoom(paper, told):
    js, wait, *_ = paper
    js("""document.querySelector('[aria-label="Page thumbnails"].conversation-action').click();
      for(let i=0;i<2;i++)document.querySelector('[aria-label="Zoom in"]').click()""")
    js(f"{SCROLL}.scrollTop=document.querySelector('.conversation-pdf-region-surface[data-page=\"2\"]').offsetTop+137;{SCROLL}.scrollLeft=41")
    wait(shows(2, OLD) + "&&document.querySelector('[aria-label=\"PDF page\"]').value==='2'")
    # A line above the pages that goes away with the old file does not move them either.
    js("document.querySelector('.conversation-pdf-region-status').textContent='Page 3 could not be displayed. Reopen the PDF.'")
    before = place(js)
    assert before[2:] == ['150%', '2', True, True]
    # Every frame of the change shows a picture; none is blank.
    js("""window.blank=0;window.watching=true;(function look(){if(!watching)return;if(!colour(2))blank++;requestAnimationFrame(look);})()""")
    rebuild(js)
    work_ends(js) if told == 'work ends' else card(js)
    wait(shows(2, NEW))
    js("new Promise(resolve=>setTimeout(resolve,300))")
    js('watching=false')
    after = place(js)
    assert abs(after[0] - before[0]) <= 1 and after[1:] == before[1:]
    assert js('blank') == 0
    wait("""[...document.querySelectorAll('.conversation-pdf-region-thumb canvas')].every(c=>
      c.getContext('2d').getImageData(5,5,1,1).data[0]===200)""")
    # The browser's own view behind the pages is the new file too, at this page.
    assert js(FRAMES + ".map(f=>f.getAttribute('src').split('?')[1])") == ['media=' + 'd' * 32 + '#page=2']
    assert js(STATUS) == ''
    # A page further away is the new one when it is reached.
    js(f"{SCROLL}.scrollTop=0")
    wait(shows(1, NEW))
    # WebKit's PDF view keeps the scale it was opened with, so it is opened at the size it has after Edit.
    assert js('sizes()') == [js('plainSize')]
    js("document.querySelector('button[aria-label=\"Page thumbnails\"]').click()")
    js(EDIT + '.click()')
    assert js('sizes()') == [js('plainSize')] and js(f"{FRAMES}[0].getAttribute('style')||''") == ''


def test_nothing_is_read_again_when_the_file_is_the_same_or_the_card_is_for_another(paper):
    js, wait, *_ = paper
    js("window.picture=document.querySelector('[data-page=\"1\"] img')")
    works(js)
    # The words of every page are read once, while the agent works.
    wait("disk.log.includes('page 3')")
    js("new Promise(resolve=>setTimeout(resolve,150))")
    js("disk.log=[]")
    works(js, 'wait')
    wait("disk.log.length>0")
    card(js, location='2')
    wait("document.querySelectorAll('.conversation-files').length===2")
    js("new Promise(resolve=>setTimeout(resolve,300))")
    assert js('disk.log') == ['look']
    assert js("document.querySelector('[data-page=\"1\"] img')===picture")


def test_a_comment_being_written_keeps_the_page_until_it_is_closed(paper):
    js, wait, client, drag, at = paper
    drag(1, (900, 900), (3600, 900))
    wait(f"!{EDITOR}.hidden")
    js(f"{EDITOR}.querySelector('textarea').value='half a comment'")
    rebuild(js)
    work_ends(js)
    js("new Promise(resolve=>setTimeout(resolve,400))")
    assert js('disk.log') == [] and js(shows(1, OLD))
    assert js(f"{EDITOR}.querySelector('textarea').value") == 'half a comment'
    js(f"{EDITOR}.querySelector('.conversation-pdf-region-cancel-note').click()")
    wait(shows(1, NEW))


def test_a_file_that_cannot_be_read_yet_leaves_the_page_for_the_next_time(paper):
    js, wait, *_ = paper
    rebuild(js)
    js('disk.readable=false')
    work_ends(js)
    wait("disk.log.includes('open')")
    js("new Promise(resolve=>setTimeout(resolve,300))")
    assert js(shows(1, OLD)) and js(STATUS) == '' and js(FRAMES + '.length') == 1
    js('disk.readable=true')
    work_ends(js)
    wait(shows(1, NEW))


@pytest.mark.parametrize('count', [2, 5])
def test_the_new_file_has_another_number_of_pages(paper, count):
    js, wait, *_ = paper
    js("document.querySelector('[aria-label=\"Page thumbnails\"].conversation-action').click()")
    js(f"{SCROLL}.scrollTop={SCROLL}.scrollHeight")
    wait(shows(3, OLD))
    rebuild(js, count=count)
    work_ends(js)
    wait(shows(min(3, count), NEW))
    wait(f"document.querySelectorAll('.conversation-pdf-region-surface').length==={count}")
    assert js("document.querySelectorAll('.conversation-pdf-region-thumb').length") == count
    assert js("document.querySelector('.conversation-pdf-page-count').textContent") == f'/ {count}'
    wait(f"document.querySelector('[aria-label=\"PDF page\"]').value==='{min(3, count)}'")


@pytest.mark.parametrize('column', [False, True], ids=['closed', 'column'])
def test_a_file_that_became_shorter_is_still_followed(paper, column):
    """The page that was open last is gone by then. The file saved after that is shown all the same."""
    js, wait, *_ = paper
    if column:
        js("document.querySelector('[aria-label=\"Page thumbnails\"].conversation-action').click()")
    js(f"{SCROLL}.scrollTop={SCROLL}.scrollHeight")
    wait("document.querySelector('[aria-label=\"PDF page\"]').value==='3'")
    js(EDIT + '.click()')
    third = (220, 255, 200)
    for version, count, colour in (('d', 2, NEW), ('e', 4, third)):
        rebuild(js, version, count=count, colour=colour)
        work_ends(js)
        wait(f"{FRAMES}.at(-1).src.includes({json.dumps(version * 32)})")
    js(EDIT + '.click()')
    js(f"{SCROLL}.scrollTop=0")
    wait(shows(1, third))
    assert js("document.querySelectorAll('.conversation-pdf-region-surface').length") == 4
    assert js("document.querySelector('.conversation-pdf-page-count').textContent") == '/ 4'
    if column:
        assert js("document.querySelectorAll('.conversation-pdf-region-thumb').length") == 4


def test_the_plain_view_keeps_its_place_and_everything_opened_from_it_is_new(paper):
    js, wait, client, *_ = paper
    js(EDIT + '.click()')
    wait("!document.querySelector('.conversation-preview').hasAttribute('data-pdf-pages')")
    js(f"window.plain={FRAMES}[0]")
    rebuild(js)
    work_ends(js)
    wait(FRAMES + '.length===2')
    # The browser's own view cannot say where it is: it stays, and the new one waits unseen behind it.
    assert js("[plain.isConnected,getComputedStyle(plain).visibility,plain.getBoundingClientRect().height>300]") == [True, 'visible', True]
    assert js(f"getComputedStyle({FRAMES}[1]).visibility") == 'hidden'
    assert js('sizes()') == [js('plainSize')] * 2
    js("document.querySelector('[aria-label=\"Full screen PDF\"]').click()")
    assert 'd' * 32 in js(COPY + '.src')
    js("document.querySelector('.conversation-preview-close').click()")
    # Back at the place where the reader was; the new one goes on waiting.
    assert js(f"{COPY}===null&&getComputedStyle(plain).visibility==='visible'&&{FRAMES}.length===2") and js('sizes()') == [js('plainSize')] * 2
    js(EDIT + '.click()')
    wait(shows(1, NEW))
    js(f"{SCROLL}.scrollTop={SCROLL}.scrollHeight")
    wait("document.querySelector('[aria-label=\"PDF page\"]').value==='3'")
    js(EDIT + '.click()')
    wait(FRAMES + '.length===1')
    assert js(f"[getComputedStyle({FRAMES}[0]).visibility,{FRAMES}[0].getAttribute('src').split('?')[1]]") == ['visible', 'media=' + 'd' * 32 + '#page=3']


COPY = "document.querySelector('.conversation-pdf-copy')"
FULL = "document.querySelector('.conversation-preview-fullscreen')"


def test_full_screen_shows_the_new_file_in_every_view(paper):
    js, wait, *_ = paper
    js(FULL + '.click()')
    rebuild(js)
    work_ends(js)
    wait(shows(1, NEW))
    # Out of Edit, still in full screen: a copy of the new file. Then back in the pane at its size.
    js(EDIT + '.click()')
    assert js(f"{FRAMES}.length===2&&{FRAMES}.every(f=>f.src.includes('d'.repeat(32)))&&getComputedStyle({COPY}).visibility==='visible'")
    # Saved again while that copy is on screen: it stays, and Edit shows the new one.
    js(f"window.copy={COPY}")
    rebuild(js, 'e', colour=OLD)
    work_ends(js)
    wait(FRAMES + '.length===3')
    assert js(f"copy.isConnected&&getComputedStyle(copy).visibility==='visible'")
    js(EDIT + '.click()')
    wait(shows(1, OLD))
    assert js(f"{FRAMES}.length===1&&{FRAMES}[0].src.includes('e'.repeat(32))")
    js(EDIT + '.click()')
    assert 'e' * 32 in js(COPY + '.src')
    js("document.querySelector('.conversation-preview-close').click()")
    assert js(f"{FRAMES}.length===1&&{COPY}===null") and js('sizes()') == [js('plainSize')]
    assert js(f"{FRAMES}[0].getAttribute('style')||''") == ''


@pytest.mark.parametrize('full', [False, True], ids=['pane', 'full screen'])
def test_the_column_is_drawn_again_and_opens_the_new_file(paper, full):
    js, wait, *_ = paper
    js(EDIT + '.click()')
    js("document.querySelector('button[aria-label=\"Page thumbnails\"]').click()")
    thumbs = "[...document.querySelectorAll('.conversation-pdf-region-thumb')]"
    drawn = lambda count, colour: (f"{thumbs}.length==={count}&&{thumbs}.every(b=>b.firstChild.width===220&&"
                                   f"JSON.stringify([...b.firstChild.getContext('2d').getImageData(5,5,1,1).data].slice(0,3))==='{json.dumps(list(colour), separators=(',', ':'))}')")
    wait(drawn(3, OLD))
    if full:
        js(FULL + '.click()')
    js(f"window.plain={FRAMES}[0]")
    rebuild(js, count=4)
    work_ends(js)
    wait(drawn(4, NEW))
    wait(FRAMES + f'.length==={3 if full else 2}')
    assert js('plain.isConnected')
    # A page chosen there is a page of the new file.
    js(thumbs + '[3].click()')
    assert js(f"!plain.isConnected&&{FRAMES}.length==={2 if full else 1}&&{FRAMES}.every(f=>f.src.includes('d'.repeat(32)))")
    wait(FRAMES + ".every(f=>f.contentWindow.location.hash.startsWith('#page=4'))")
    js(EDIT + '.click()')
    wait(shows(4, NEW))


NOTE_DISK = """(()=>{
  const source=OrreryConversationSource.Source.prototype,gone=()=>{throw Object.assign(Error('changed'),{code:'preview_changed'});};
  window.place='7'.repeat(64);
  source.documentNote=async()=>{disk.log.push('open');if(!disk.readable)gone();return {kind:'pdf',mime:'application/pdf',label:'report.pdf',location:place};};
  source.pathRequest=async(path,body)=>{
    if(body.document!=='d'.repeat(32)||'media' in body||!disk.readable)gone();
    if(body.pdf_version){disk.log.push('ask');if(body.pdf_version!==disk.version.repeat(64))gone();return {ok:true};}
    disk.log.push('page '+body.pdf_page);await new Promise(resolve=>setTimeout(resolve,30));
    return {...disk.pages[body.pdf_page-1],location:place};
  };
})()"""


def note_pdf(js, wait, edit=True):
    js("rebuild('c',editPages)")
    open_note_pdf(js, wait)
    js(NOTE_DISK)
    if edit:
        js(EDIT + '.click()')
        wait(shows(2, OLD))
    js(f"window.plain={FRAMES}[0]")


def test_a_pdf_opened_from_a_note_follows_its_file_with_its_comment(paper):
    js, wait, client, drag, at = paper
    note_pdf(js, wait)
    drag(2, (800, 2900), (4790, 2900))
    wait(f'!{EDITOR}.hidden')
    add_note(js, wait, 'ここを直す', 1)
    # The same file: asked once, and nothing is read or put on screen again.
    js('disk.log=[]')
    work_ends(js)
    wait("disk.log.includes('ask')")
    js("new Promise(resolve=>setTimeout(resolve,300))")
    assert js('plain.isConnected') and js("disk.log.includes('open')") is False
    rebuild(js, change=lambda page, lines: lines_of(page, ['新しい文を一行目に足しておく。', *[line['text'] for line in lines[:19]]]))
    work_ends(js)
    wait(shows(2, NEW))
    assert on_page(js, wait, 1) == [2, 3200]
    wait('!plain.isConnected')
    assert js(FRAMES + '.length') == 1
    assert notes_in(send(js, wait, 1))[0][1:] == ('左段の06行目2頁の本文。', 'ここを直す')


def test_a_note_that_now_leads_to_another_file_changes_nothing(paper):
    js, wait, *_ = paper
    note_pdf(js, wait)
    js("window.place='8'.repeat(64)")
    rebuild(js)
    work_ends(js)
    wait("disk.log.includes('open')")
    js("new Promise(resolve=>setTimeout(resolve,300))")
    assert js(shows(2, OLD)) and js('plain.isConnected')


def test_the_plain_view_of_a_pdf_from_a_note_waits_like_any_other(paper):
    js, wait, *_ = paper
    note_pdf(js, wait, edit=False)
    rebuild(js)
    work_ends(js)
    wait(FRAMES + '.length===2')
    assert js("getComputedStyle(plain).visibility") == 'visible'
    js(EDIT + '.click()')
    wait(shows(2, NEW))
    assert js('!plain.isConnected')


# ---- comments made before the file was saved again ------------------------------
TAG = "document.querySelector('button.conversation-pdf-region-tag[aria-label=\"Open note {}\"]')"
TEXT = EDITOR + ".querySelector('textarea')"
ADD = EDITOR + ".querySelector('.conversation-pdf-region-add')"
LOST = 'The PDF changed. Select the place again to keep this note.'


def on_page(js, wait, number):
    """The page and the height (0..10000) at which a note's number stands."""
    wait(TAG.format(number) + '!==null')
    return js(f"(()=>{{const tag={TAG.format(number)};return [Number(tag.closest('[data-page]').dataset.page),Math.round(parseFloat(tag.style.top)*100)]}})()")


def top_of(js, page):
    """Where the page stands on the screen."""
    return js(f"document.querySelector('.conversation-pdf-region-surface[data-page=\"{page}\"]').getBoundingClientRect().top")


def lines_of(page, texts):
    """A page with these lines, from the top of the left column."""
    result, start = [], 0
    for row, text in enumerate(texts):
        step = 4000 // len(text)
        result.append(dict(text=text, start=start, box=[800, 800 + row * 400, 800 + step * len(text), 1000 + row * 400],
                           x=[800 + step * i for i in range(len(text))]))
        start += len(text)
    return result


def book(*texts):
    return dict(count=len(texts), change=lambda page, lines: lines_of(page, texts[page - 1]))


FILLER = [f'これは埋め草の文で番号は{n}番です。' for n in range(40)]
SENTENCE = '同じ人が二度数えられることがあるので注意する。'


def write(paper, row, comment, page=1, x=(800, 4790)):
    """Select a line of the left column and add a comment to it."""
    js, wait, client, drag, at = paper
    count = js(NOTES) + 1
    drag(page, (x[0], 900 + row * 400), (x[1], 900 + row * 400))
    wait(f'!{EDITOR}.hidden')
    add_note(js, wait, comment, count)


@pytest.mark.parametrize('where', ['same place', 'further down', 'next page', 'broken over two lines'])
def test_an_unsent_comment_goes_to_its_words_in_the_new_file_and_is_sent(paper, where):
    js, wait, *_ = paper
    told(js, wait, [*FILLER[:3], SENTENCE, *FILLER[3:8]], FILLER[8:16])
    write(paper, 3, '短くして')
    assert on_page(js, wait, 1) == [1, 2000]
    page, top, new = {
        'same place': (1, 2000, book([*FILLER[20:22], FILLER[2], SENTENCE, *FILLER[3:8]], FILLER[8:16])),
        'further down': (1, 3200, book([*FILLER[20:24], *FILLER[1:3], SENTENCE, *FILLER[3:8]], FILLER[8:16])),
        'next page': (2, 1200, book(FILLER[20:28], [FILLER[2], SENTENCE, *FILLER[3:8]])),
        'broken over two lines': (1, 2000, book([*FILLER[:3], SENTENCE[:9], SENTENCE[9:], *FILLER[3:8]], FILLER[8:16])),
    }[where]
    js(f"{SCROLL}.scrollTop=90")
    before = top_of(js, 1)
    rebuild(js, 'e', **new)
    work_ends(js)
    wait(shows(1, NEW))
    wait(f"{TAG.format(1)}?.closest('[data-page]').dataset.page==='{page}'")
    assert on_page(js, wait, 1)[0] == page
    assert js(f"{TAG.format(1)}.closest('.conversation-pdf-region-marks').querySelector('.conversation-pdf-region-highlight').style.top") == f'{top / 100:g}%'
    assert abs(top_of(js, 1) - before) <= 1 and js(EDITOR + '.hidden')
    heading, text, comment = notes_in(send(js, wait, 1))[0]
    assert (heading, text, comment) == (f'PDF text · page {page}', SENTENCE, '短くして')


def test_equal_words_are_told_apart_by_what_is_around_them(paper):
    js, wait, *_ = paper
    rows = ['犬の数は表1に示すとおりである。', '猫の数は表1に示すとおりである。', '鳥の数は表1に示すとおりである。']
    rebuild(js, 'd', colour=OLD, **book([*rows, *FILLER[:3]]))
    work_ends(js)
    wait("document.querySelectorAll('.conversation-pdf-region-surface').length===1")
    # Only 表1, in the line about cats.
    step = 4000 // len(rows[1])
    write(paper, 1, 'ここ', x=(800 + 4 * step + 5, 800 + 6 * step - 5))
    rebuild(js, 'e', **book(['新しい一行目の文をここに足した。', *rows, *FILLER[:3]]))
    work_ends(js)
    wait(shows(1, NEW))
    wait(f"{TAG.format(1)}?.closest('.conversation-pdf-region-marks').querySelector('.conversation-pdf-region-highlight').style.top==='16%'")
    # The line about cats is gone: the words are still there, but not that place.
    rebuild(js, 'f', colour=OLD, **book(['新しい一行目の文をここに足した。', rows[0], rows[2], *FILLER[:3]]))
    work_ends(js)
    wait(f"{STATUS}==={json.dumps(LOST)}")
    assert js(TAG.format(1)) is None


def told(js, wait, *texts, version='d'):
    """The file with these pages is shown, and the words of all of them have been read."""
    rebuild(js, version, colour=OLD, **book(*texts))
    work_ends(js)
    wait(f"{FRAMES}[0].getAttribute('src').includes('{version}'.repeat(32))")
    works(js)
    wait(json.dumps([f'page {n + 1}' for n in range(len(texts))]) + '.every(item=>disk.log.includes(item))')
    wait("new Promise(resolve=>setTimeout(()=>resolve(true),150))")


def chars(text, part):
    """Where to drag over `part` of a line that has this text."""
    step, first = 4000 // len(text), text.index(part)
    return 800 + first * step + 5, 800 + (first + len(part)) * step - 5


COLD, WARM = '条件A。温度は-5度です。', '条件B。温度は5度です。'
SAME = '温度は5度です。'


@pytest.mark.parametrize('before,after,row,part,closed', [
    # As the audit had it: A's two sentences go, B stays.
    ([*FILLER[:3], COLD + WARM, *FILLER[3:8]], [*FILLER[:3], WARM, *FILLER[3:8]], 3, '温度は-5度です', False),
    ([*FILLER[:3], '条件A。' + SAME + '条件B。' + SAME, *FILLER[3:8]], [*FILLER[:3], '条件B。' + SAME, *FILLER[3:8]], 3, '温度は5度です', False),
    ([*FILLER[:3], '条件A。' + SAME + '条件B。' + SAME, *FILLER[3:8]], [*FILLER[:3], '条件B。' + SAME, *FILLER[3:8]], 3, '温度は5度です', True),
    # The same with the same on both sides: nothing tells which one is left.
    ([*FILLER[:4], SAME, *FILLER[4:6], *FILLER[2:4], SAME, *FILLER[4:8]], [*FILLER[:4], SAME, *FILLER[4:8]], 4, '温度は5度です', False),
    # Two in the new file, neither with what was beside it.
    ([*FILLER[:3], SAME, *FILLER[3:8]], [*FILLER[8:10], SAME, *FILLER[11:13], SAME, *FILLER[14:16]], 3, '温度は5度です', False),
    # A short sentence that is gone, and the same one written somewhere else.
    ([*FILLER[:3], SAME, *FILLER[3:8]], [*FILLER[:8], '別の節で新しく書いた文である。', SAME, *FILLER[20:22]], 3, '温度は5度です', False),
], ids=['sign', 'same words', 'same words, closed', 'same words and neighbours', 'two new places', 'written elsewhere'])
def test_a_comment_does_not_go_to_words_that_may_be_others(paper, before, after, row, part, closed):
    js, wait, *_ = paper
    told(js, wait, before, FILLER[30:38])
    write(paper, row, 'ここだけ', x=chars(before[row], part))
    if closed:
        js("document.querySelector('.conversation-preview-close').click()")
    rebuild(js, 'e', **book(after, FILLER[30:38]))
    works(js, 'wait')
    if closed:
        js("document.querySelector('.conversation-files .conversation-file').click()")
        wait(f"{EDIT}!==null")
        js(f"{EDIT}.getAttribute('aria-pressed')==='true'||{EDIT}.click()")
    wait(shows(1, NEW))
    wait(f"{STATUS}==={json.dumps(LOST)}&&!{EDITOR}.hidden")
    assert js(TAG.format(1)) is None and js(f'[{TEXT}.value,{ADD}.disabled,{NOTES}]') == ['ここだけ', True, 1]


AFTER = '測定結果の詳細は次の表にまとめて示しています。'
ONE, OTHER = '条件A。' + SAME + AFTER, '条件B。' + SAME + AFTER


@pytest.mark.parametrize('after,place', [
    # As the audit had it: B with the same words comes to page 1, and A goes to page 2.
    ([[OTHER], [ONE]], (2, 800)),
    ([[OTHER, FILLER[0], ONE], ['補足。']], (1, 1600)),
    # Nothing tells one from the other.
    ([[FILLER[0], ONE], [ONE]], None),
], ids=['next page', 'same page', 'written twice'])
def test_a_comment_finds_its_own_among_words_that_stood_in_one_place_before(paper, after, place):
    js, wait, *_ = paper
    told(js, wait, [ONE], ['補足。'])
    write(paper, 0, 'Aの方', x=chars(ONE, '温度は5度です'))
    rebuild(js, 'e', **book(*after))
    works(js, 'wait')
    wait(shows(1, NEW))
    if place is None:
        wait(f"{STATUS}==={json.dumps(LOST)}&&!{EDITOR}.hidden")
        assert js(TAG.format(1)) is None
        return
    assert on_page(js, wait, 1)[0] == place[0]
    assert js(f"{TAG.format(1)}.closest('.conversation-pdf-region-marks').querySelector('.conversation-pdf-region-highlight').style.top") == f'{place[1] / 100:g}%'
    heading, text, _comment = notes_in(send(js, wait, 1))[0]
    assert heading == f'PDF text · page {place[0]}' and text == '温度は5度です'


def test_a_comment_does_not_move_when_a_page_of_the_old_file_was_never_read(paper):
    js, wait, *_ = paper
    # Page 2 of the old file could have the same sentence, and nobody has seen it.
    js("(()=>{const source=OrreryConversationSource.Source.prototype,read=source.pathRequest;source.pathRequest=async(path,body)=>{"
       "if(body.pdf_page===2&&disk.version==='d')throw Error('unreadable');return read(path,body);};})()")
    rebuild(js, 'd', colour=OLD, **book([*FILLER[:3], SENTENCE, *FILLER[3:8]], FILLER[8:16]))
    work_ends(js)
    wait(f"{FRAMES}[0].getAttribute('src').includes('d'.repeat(32))")
    write(paper, 3, '短くして')
    rebuild(js, 'e', **book(FILLER[20:28], [FILLER[2], SENTENCE, *FILLER[3:8]]))
    work_ends(js)
    wait(f"{STATUS}==={json.dumps(LOST)}&&!{EDITOR}.hidden")
    assert js(TAG.format(1)) is None and js(f'[{TEXT}.value,{NOTES}]') == ['短くして', 1]


@pytest.mark.parametrize('page', [1, 2])
def test_a_comment_on_one_of_two_equal_sentences_stays_with_its_own(paper, page):
    js, wait, *_ = paper
    text = [*FILLER[:2], '条件A。' + SAME, *FILLER[2:4], '条件B。' + SAME, *FILLER[4:8]]
    told(js, wait, text, FILLER[30:38])
    write(paper, 5, 'Bの方', x=chars(text[5], '温度は5度です'))
    # A comes to the very height where B was. B goes further down, or over to the next page.
    more = [*FILLER[10:13], *text]
    js("(()=>{const source=OrreryConversationSource.Source.prototype,read=source.pathRequest;source.pathRequest=async(path,body)=>{"
       "const page=await read(path,body);if(body.pdf_page===2)await new Promise(resolve=>setTimeout(resolve,700));return page;};})()")
    rebuild(js, 'e', **(book(more, FILLER[30:38]) if page == 1 else book(more[:6], [*more[4:], *FILLER[30:34]])))
    works(js, 'wait')
    wait(shows(1, NEW))
    # Until all of the new file is read its number stands nowhere, least of all on A.
    assert js(TAG.format(1)) is None
    wait(f"{TAG.format(1)}?.closest('[data-page]').dataset.page==='{page}'")
    top = 800 + (8 if page == 1 else 4) * 400
    assert js(f"{TAG.format(1)}.closest('.conversation-pdf-region-marks').querySelector('.conversation-pdf-region-highlight').style.top") == f'{top / 100:g}%'


def test_a_comment_follows_a_word_that_was_broken_at_the_end_of_a_line(paper):
    js, wait, *_ = paper
    told(js, wait, ['The sample was kept at a low tempera-', 'ture of -5 degrees for non-linear tests.', *FILLER[:4]])
    write(paper, 1, 'ここ', x=chars('ture of -5 degrees for non-linear tests.', 'ture of -5 degrees'))
    rebuild(js, 'e', **book(['New words. The sample was kept at a low', 'temperature of -5 degrees for non-linear tests.', *FILLER[:4]]))
    works(js, 'wait')
    wait(shows(1, NEW))
    on_page(js, wait, 1)
    assert notes_in(send(js, wait, 1))[0][1:] == ('ture of -5 degrees', 'ここ')


def test_a_comment_whose_words_are_gone_asks_for_its_place_and_nothing_else_moves(paper):
    js, wait, client, drag, at = paper
    write(paper, 2, 'ここは残る')
    write(paper, 5, 'ここは消える')
    js("promptInput.focus()")
    js(f"{SCROLL}.scrollTop=document.querySelector('.conversation-pdf-region-surface[data-page=\"2\"]').offsetTop+200")
    before = top_of(js, 2)
    gone = lambda page, lines: [line for line in lines if '左段の06行目1頁' not in line['text']]
    rebuild(js, change=gone)
    work_ends(js)
    wait(f'{STATUS}==={json.dumps(LOST)}&&!{EDITOR}.hidden')
    assert on_page(js, wait, 1) == [1, 1600] and js(TAG.format(2)) is None
    # It is in sight with its text; the page and the keyboard stay where they were.
    assert js(f"[{TEXT}.value,{ADD}.disabled,{EDITOR}.style.visibility,document.activeElement===promptInput]") == ['ここは消える', True, 'visible', True]
    assert abs(top_of(js, 2) - before) <= 1
    assert js(NOTES) == 2
    drag(2, (800, 4100), (4790, 4100))
    wait(f'!{ADD}.disabled')
    js(f'{ADD}.click()')
    wait(f'{NOTES}===2&&{EDITOR}.hidden')
    assert on_page(js, wait, 2)[0] == 2
    sent = notes_in(send(js, wait, 1))
    assert [note[2] for note in sent] == ['ここは残る', 'ここは消える']
    assert sent[1][0].startswith('PDF text · page 2')


def test_a_lost_comment_opens_again_from_the_reply_box_and_can_be_removed(paper):
    js, wait, *_ = paper
    write(paper, 5, 'ひとつめ')
    write(paper, 6, 'ふたつめ')
    rebuild(js, change=lambda page, lines: [line for line in lines if not line['text'].startswith(('左段の06', '左段の07'))])
    work_ends(js)
    wait(f"!{EDITOR}.hidden&&{TEXT}.value==='ひとつめ'")
    js(EDITOR + ".querySelector('.conversation-pdf-region-cancel-note').click()")
    assert js(f'[{EDITOR}.hidden,{NOTES}]') == [True, 2]
    js("document.querySelector('.pin-number[aria-label=\"Open note 2\"]').click()")
    wait(f"!{EDITOR}.hidden&&{TEXT}.value==='ふたつめ'")
    js("document.querySelector('[aria-label=\"Remove document note 2\"]').click()")
    # The other one asks next.
    wait(f"!{EDITOR}.hidden&&{TEXT}.value==='ひとつめ'")
    js("document.querySelector('[aria-label=\"Remove document note 1\"]').click()")
    wait(f"{EDITOR}.hidden&&{NOTES}===0")


@pytest.mark.parametrize('kept', [True, False])
def test_a_drawn_area_stays_only_where_the_lines_beside_it_do(paper, kept):
    js, wait, client, drag, at = paper
    # From the margin, over the third to fifth lines of the left column.
    drag(1, (400, 1480), (5000, 2700))
    wait(f'!{EDITOR}.hidden')
    add_note(js, wait, '図を大きく', 1)
    rebuild(js, change=lambda page, lines: [dict(line, text='あ' * len(line['text'])) if line['text'].startswith(
        '左段の04' if kept else '左段の06') else line for line in lines])
    work_ends(js)
    wait(shows(1, NEW))
    if kept:
        page, top = on_page(js, wait, 1)
        assert page == 1 and abs(top - 1480) <= 15
        heading, text, comment = notes_in(send(js, wait, 1))[0]
        assert heading.startswith('PDF area · page 1') and '; saved PDF SHA-256 ' + 'd' * 64 + '. left ' in text
        assert '%, top ' in text and '%. PDF text wholly inside: 左段の03' in text
        assert 'あああ' in text and '左段の04' not in text
    else:
        wait(f'{STATUS}==={json.dumps(LOST)}')
        assert js(f'[{TEXT}.value,{NOTES}]') == ['図を大きく', 1]


@pytest.mark.parametrize('gone', [False, True])
def test_a_comment_being_written_while_the_file_is_saved_is_added_to_the_new_one(paper, gone):
    js, wait, client, drag, at = paper
    drag(1, (800, 2900), (4790, 2900))
    wait(f'!{EDITOR}.hidden')
    # Selecting a passage creates a pin. Typing updates it before the editor closes.
    wait(f"document.activeElement==={TEXT}")
    client.call('Input.insertText', text='書いている途中')
    card = "document.querySelector('.pin-line .pin-text').value"
    assert js(f"[{NOTES},{card}]") == [1, '書いている途中']
    rebuild(js, change=lambda page, lines: [line for line in lines if not (gone and line['text'].startswith('左段の06'))])
    work_ends(js)
    js('new Promise(resolve=>setTimeout(resolve,300))')
    assert js(shows(1, OLD)) and js(f'{TEXT}.value') == '書いている途中'
    js(f'{ADD}.click()')
    wait(shows(1, NEW))
    if gone:
        wait(f'{STATUS}==={json.dumps(LOST)}')
        assert js(f'[{TEXT}.value,{NOTES},{card},{ADD}.disabled]') == ['書いている途中', 1, '書いている途中', True]
        assert js(TAG.format(1)) is None
        drag(1, (800, 3300), (4790, 3300))
        wait(f'!{ADD}.disabled')
        js(f'{ADD}.click()')
    wait(f'{NOTES}===1&&{EDITOR}.hidden')
    sent = notes_in(send(js, wait, 1))
    assert len(sent) == 1
    assert sent[0][1:] == (('左段の07' if gone else '左段の06') + '行目1頁の本文。', '書いている途中')


def test_comments_follow_when_the_file_changed_while_the_pdf_was_closed(paper):
    js, wait, client, drag, at = paper
    write(paper, 5, '閉じる前に書いた')
    drag(1, (800, 3300), (4790, 3300))
    wait(f'!{EDITOR}.hidden')
    js(f"{TEXT}.value='書きかけ'")
    js("document.querySelector('.conversation-preview-close').click()")
    rebuild(js, change=lambda page, lines: lines_of(page, ['新しい文を一行目に足しておく。', *[line['text'] for line in lines[:19]]]))
    js("document.querySelector('.conversation-files .conversation-file').click()")
    wait(f"document.querySelector('.conversation-pdf-region-editor')?.hidden===false")
    assert js(f'[{TEXT}.value,{ADD}.disabled]') == ['書きかけ', False]
    assert on_page(js, wait, 1) == [1, 3200]
    add_note(js, wait, '書きかけ', 2)
    assert on_page(js, wait, 2) == [1, 3600]
    assert [note[1:] for note in notes_in(send(js, wait, 1))] == [
        ('左段の06行目1頁の本文。', '閉じる前に書いた'), ('左段の07行目1頁の本文。', '書きかけ')]


def test_a_file_put_back_as_it_was_changes_nothing_on_screen(paper):
    js, wait, *_ = paper
    js("window.picture=document.querySelector('.conversation-pdf-region-surface[data-page=\"1\"] img')")
    write(paper, 2, 'そのまま')
    js("disk.media='z'.repeat(32);disk.log=[]")
    work_ends(js)
    wait(FRAMES + "[0].getAttribute('src').includes('z'.repeat(32))")
    assert js("document.querySelector('.conversation-pdf-region-surface[data-page=\"1\"] img')===picture&&picture.isConnected")
    assert on_page(js, wait, 1) == [1, 1600]
    assert notes_in(send(js, wait, 1))[0][2] == 'そのまま'


# ---- what changed is yellow until the PDF is clicked ----------------------------
CHANGES = "[...document.querySelectorAll('.conversation-pdf-region-changed')]"
# Every mark that is put on a page, with its place.
WATCH = """(()=>{
  if(window.lit){lit.length=0;return;}
  window.lit=[];
  new MutationObserver(list=>{
    for(const {addedNodes} of list){
      for(const node of addedNodes)if(node.className==='conversation-pdf-region-changed'){
        const mark={page:Number(node.closest('[data-page]').dataset.page),box:['left','top','width','height'].map(k=>Math.round(parseFloat(node.style[k])*100)),
          colour:getComputedStyle(node).backgroundColor,node};
        lit.push(mark);
      }
    }
  }).observe(document.querySelector('.conversation-pdf-region-pages'),{childList:true,subtree:true});
})()"""
LIT = "lit.map(({page,box,colour})=>[page,box,colour])"
YELLOW = 'rgb(255, 238, 0)'
# The lines that are yellow now, by page.
YELLOWS = CHANGES + ".map(node=>[Number(node.closest('[data-page]').dataset.page),Math.round(parseFloat(node.style.top)*100)])"


def click_pdf(js, client):
    # The Pen button floats over the left margin at half height.
    x, y = js(f"(()=>{{const r={SCROLL}.getBoundingClientRect();return [r.left+40,r.top+r.height/4]}})()")
    for kind in ('mousePressed', 'mouseReleased'):
        client.call('Input.dispatchMouseEvent', type=kind, x=x, y=y, button='left', buttons=int(kind == 'mousePressed'), clickCount=1)


def saved_while_it_works(paper, **how):
    """The agent works, saves the file again and stops."""
    js, wait, *_ = paper
    js(WATCH)
    works(js)
    wait("disk.log.includes('page '+disk.pages.length)")
    wait("new Promise(resolve=>setTimeout(()=>resolve(true),150))")
    rebuild(js, how.pop('version', 'd'), **how)
    works(js, 'wait')
    wait("disk.log.some(item=>item.startsWith('page'))")


def new_words(*places):
    """Other words, of the same length, in these (page, line)s."""
    return lambda page, lines: [dict(line, text='あたらしいことばにかえた文です。'[:len(line['text'])])
                                if (page, row) in places else line for row, line in enumerate(lines)]


def test_what_changed_stays_yellow_until_the_pdf_is_clicked(paper):
    js, wait, client, drag, at = paper
    assert js('disk.log.length') and js(CHANGES + '.length') == 0
    before = js(f'{SCROLL}.scrollTop')
    saved_while_it_works(paper, colour=OLD, change=new_words((1, 2), (3, 5)))
    wait('lit.length>=1')
    first = js(LIT)[0]
    assert first[0] == 1 and first[1][1::2] == [1600, 200] and first[2] == YELLOW
    assert js(f'{SCROLL}.scrollTop') == before
    # Time, scrolling, another page, the scale and the conversation leave it.
    js("new Promise(resolve=>setTimeout(resolve,3500))")
    assert js(YELLOWS) == [[1, 1600]]
    js(f"{SCROLL}.scrollTop={SCROLL}.scrollHeight")
    wait(CHANGES + '.length===2')
    js("document.querySelector('[aria-label=\"Zoom in\"]').click();document.querySelector('[aria-label=\"Zoom out\"]').click()")
    column = "document.querySelector('button[aria-label=\"Page thumbnails\"]')"
    press(js, client, column)
    wait("document.querySelectorAll('.conversation-pdf-region-thumb').length===3")
    press(js, client, "document.querySelectorAll('.conversation-pdf-region-thumb')[1]")
    wait("document.querySelector('[aria-label=\"PDF page\"]').value==='2'")
    press(js, client, column)
    x, y = js("(()=>{const r=document.querySelector('.conversation-thread').getBoundingClientRect();return [r.left+r.width/2,r.top+r.height/2]})()")
    for kind in ('mousePressed', 'mouseReleased'):
        client.call('Input.dispatchMouseEvent', type=kind, x=x, y=y, button='left', buttons=int(kind == 'mousePressed'), clickCount=1)
    js(f"{SCROLL}.scrollTop=0")
    assert js(YELLOWS) == [[1, 1600], [3, 2800]] and js(CHANGES + ".every(node=>getComputedStyle(node).opacity==='0.7')")
    # Its words can be selected and commented on.
    drag(1, (800, 1700), (3500, 1700))
    wait(f'!{EDITOR}.hidden')
    add_note(js, wait, 'ここを直す', 1)
    assert js(YELLOWS) == [[1, 1600], [3, 2800]]
    # One click takes it off every page, for good.
    click_pdf(js, client)
    wait(CHANGES + '.length===0')
    js(f"{SCROLL}.scrollTop={SCROLL}.scrollHeight")
    js("new Promise(resolve=>setTimeout(resolve,400))")
    assert js(CHANGES + '.length') == 0


def test_a_click_also_covers_pages_not_seen_yet(paper):
    js, wait, client, *_ = paper
    saved_while_it_works(paper, colour=OLD, change=new_words((1, 2), (3, 5)))
    wait('lit.length>=1')
    click_pdf(js, client)
    js(f"{SCROLL}.scrollTop={SCROLL}.scrollHeight")
    wait("disk.log.includes('page 3')")
    js("new Promise(resolve=>setTimeout(resolve,400))")
    assert js(CHANGES + '.length') == 0


def test_all_that_changed_since_the_last_click_is_yellow(paper):
    js, wait, client, *_ = paper
    saved_while_it_works(paper, colour=OLD, change=new_words((1, 2), (1, 4)))
    wait(CHANGES + '.length===2')
    # Saved again before a click: line 4 is as it was at first, line 6 is new.
    saved_while_it_works(paper, version='e', colour=OLD, change=new_words((1, 2), (1, 6)))
    wait(YELLOWS + ".join()==='1,1600,1,3200'")
    # After a click, only what changes from then on.
    click_pdf(js, client)
    wait(CHANGES + '.length===0')
    again = new_words((1, 2), (1, 6))
    saved_while_it_works(paper, version='f', colour=OLD, change=lambda page, lines: [
        dict(line, text='別の一文をここへ書いておいた。'[:len(line['text'])]) if (page, row) == (1, 8) else line for row, line in enumerate(again(page, lines))])
    wait(YELLOWS + ".join()==='1,4000'")
    js("new Promise(resolve=>setTimeout(resolve,300))")
    assert js(YELLOWS) == [[1, 4000]]


def test_words_that_only_moved_or_broke_elsewhere_stay_dark(paper):
    js, wait, *_ = paper
    # Sentences that differ from each other, as in a paper.
    told = [''.join(chr(0x4e00 + (n * 397 + i * 53) % 20000) for i in range(18)) + '。' for n in range(30)]
    story = ''.join(told)
    wrap = lambda text, size: [text[i:i + size] for i in range(0, len(text), size)]
    sheets = lambda rows: book(rows[:18], rows[18:36])
    rebuild(js, 'd', colour=OLD, **sheets(wrap(story, 17)))
    work_ends(js)
    wait("document.querySelectorAll('.conversation-pdf-region-surface').length===2")
    click_pdf(js, paper[2])
    added = '途中に足した新しい一文はここまで。'
    at = len(''.join(told[:4]))
    saved_while_it_works(paper, version='e', colour=OLD, **sheets(wrap(story[:at] + added + story[at:], 17)))
    wait('lit.length')
    # The new sentence alone, on the one or two lines where it stands. Page 2 only moved.
    row = at // 17
    js(f"{SCROLL}.scrollTop={SCROLL}.scrollHeight")
    js("new Promise(resolve=>setTimeout(resolve,500))")
    assert js(shows(2, OLD)) and js('lit.every(item=>item.page===1)')
    assert {box[1] for _, box, *_ in js(LIT)} <= {800 + row * 400, 800 + (row + 1) * 400}
    # Taken out again: the two sides of the gap light up, and nothing further on.
    click_pdf(js, paper[2])
    saved_while_it_works(paper, version='f', colour=OLD, **sheets(wrap(story, 17)))
    js(f"{SCROLL}.scrollTop=0")
    wait('lit.length')
    assert js('lit.every(item=>item.page===1)') and {box[1] for _, box, *_ in js(LIT)} <= {800 + (row - 1) * 400, 800 + row * 400}


def test_words_pushed_over_to_the_next_page_stay_dark(paper):
    js, wait, *_ = paper
    title, end, start = '学会で発表する論文の題名', '本研究では解析結果を以下にまとめる。', '次の実験では試薬の濃度を変えた。'
    told(js, wait, [title, *FILLER[:19], end, '1'], [title, start, *FILLER[20:38], '最後の行である。', '2'])
    click_pdf(js, paper[2])
    js(WATCH)
    added = FILLER[0] + 'ここに足した新しい一文である。'
    rebuild(js, 'e', colour=OLD, **book([title, added, *FILLER[1:19], end[:-5], '1'], [title, end[-5:], start, *FILLER[20:38], '最後の行である。', '2']))
    works(js, 'wait')
    wait('lit.length')
    js(f"{SCROLL}.scrollTop=document.querySelector('.conversation-pdf-region-surface[data-page=\"2\"]').offsetTop")
    wait("disk.log.includes('page 2')")
    js("new Promise(resolve=>setTimeout(resolve,400))")
    assert js(LIT + ".map(([page,box])=>[page,box[1]])") == [[1, 1200]]


def test_a_sign_that_was_taken_out_lights_up_and_a_word_broken_elsewhere_does_not(paper):
    js, wait, *_ = paper
    told(js, wait, [*FILLER[:3], 'The sample was kept at a low tempera-', 'ture for all of the non-linear tests in water.', *FILLER[3:6], COLD, *FILLER[6:8]])
    click_pdf(js, paper[2])
    js(WATCH)
    rebuild(js, 'e', colour=OLD, **book([*FILLER[:3], 'The sample was kept at a low temperature for all of the non-', 'linear tests in water.',
                                         *FILLER[3:6], COLD.replace('-', ''), *FILLER[6:8]]))
    works(js, 'wait')
    wait('lit.length')
    assert js(LIT + ".map(([page,box])=>[page,box[1]])") == [[1, 800 + 8 * 400]]


def test_a_changed_drawing_lights_up_where_it_changed(paper):
    js, wait, *_ = paper
    saved_while_it_works(paper, colour=OLD, square=(300, 200))
    wait('lit.length')
    page, (left, top, width, height), colour, *_ = js(LIT)[0]
    assert page == 1 and colour == YELLOW
    # 100 pixels of 600 by 800, from (300, 200), to the nearest cell.
    assert 4700 <= left <= 5000 and 2300 <= top <= 2500 and 1600 <= width <= 2300 and 1200 <= height <= 1700


def test_nothing_lights_up_when_the_pdf_is_opened_or_only_saved_again(paper):
    js, wait, *_ = paper
    saved_while_it_works(paper, colour=OLD)
    js(f"{SCROLL}.scrollTop={SCROLL}.scrollHeight")
    wait("disk.log.includes('page 3')")
    js("document.querySelector('.conversation-preview-close').click()")
    rebuild(js, 'e', colour=OLD, change=new_words((1, 2)))
    js("document.querySelector('.conversation-files .conversation-file').click()")
    wait(f"{EDIT}!==null")
    js(EDIT + '.click()')
    wait(shows(1, OLD))
    js("new Promise(resolve=>setTimeout(resolve,300))")
    assert js('lit.length') == 0 and js(CHANGES + '.length') == 0
