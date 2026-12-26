"""Search, copy and page thumbnails in the page view that notes and reading share."""
import json

from test_conversation_pdf_edit import EDITOR, cockpit, pdf_edit
from pdf_note_steps import TYPE, write_note

FIND = "document.querySelector('.conversation-pdf-region-find')"
QUERY = FIND + ".querySelector('input')"
COUNT = FIND + ".querySelector('[role=status]').textContent"
THUMBS = "[...document.querySelectorAll('.conversation-pdf-region-thumb')]"
SHOWN = "document.querySelector('[aria-label=\"PDF page\"]').value"
KEY = "document.querySelector('.conversation-pdf-region-float [aria-label=\"{}\"]')"


def press(client, key, modifiers=0, code=None):
    number = {'Enter': 13, 'Escape': 27}.get(key, ord(key[0].upper()))
    for kind in ('rawKeyDown', 'keyUp'):
        client.call('Input.dispatchKeyEvent', type=kind, key=key, code=code or key,
                    windowsVirtualKeyCode=number, modifiers=modifiers)


def click(js, client, element):
    js(f"{element}.scrollIntoView({{block:'nearest'}})")
    x, y = js(f"(()=>{{const r={element}.getBoundingClientRect();return [r.left+r.width/2,r.top+r.height/2]}})()")
    for kind, held in (('mousePressed', 1), ('mouseReleased', 0)):
        client.call('Input.dispatchMouseEvent', type=kind, x=x, y=y, clickCount=1, button='left', buttons=held)


def clipboard(js):
    js("window.copied=[];Object.defineProperty(navigator,'clipboard',{configurable:true,"
       "value:{writeText:async text=>{copied.push(text)}}})")


def test_command_f_finds_words_over_pages_and_line_breaks(pdf_edit):
    js, wait, client, drag, at = pdf_edit
    press(client, 'f', 4, 'KeyF')
    assert js(f"!{FIND}.hidden&&document.activeElement==={QUERY}")
    client.call('Input.insertText', text='左段の07行目')
    wait(f"{COUNT}==='1 / 3'")
    assert js("document.querySelectorAll('.conversation-pdf-region-hit').length") == 3
    press(client, 'Enter')
    assert js(COUNT) == '2 / 3'
    wait(f"{SHOWN}==='2'")
    press(client, 'Enter', 8)
    assert js(COUNT) == '1 / 3'
    # Wide letters, spaces and the end of a line do not hide a match.
    js(f"{QUERY}.select()")
    client.call('Input.insertText', text='本文。左段の０２ 行目')
    wait("document.querySelector('[data-page=\"1\"]').querySelectorAll('[data-current]').length===2")
    wait(f"{COUNT}==='1 / 3'")
    js(f"{QUERY}.select()")
    client.call('Input.insertText', text='存在しない')
    wait(f"{COUNT}==='No matches'")
    press(client, 'Escape')
    assert js(f"{FIND}.hidden&&!document.querySelector('.conversation-preview').hidden")
    assert js("document.querySelectorAll('.conversation-pdf-region-hit').length") == 0


def test_a_page_that_cannot_be_read_is_told_in_the_search(pdf_edit):
    js, wait, client, drag, at = pdf_edit
    js("""(()=>{const source=OrreryConversationSource.Source.prototype,prior=source.pathRequest;
      source.pathRequest=async(path,body)=>{if(body.pdf_page===3)throw Error('busy');return prior(path,body);};})()""")
    js(KEY.format('Find in PDF') + '.click()')
    client.call('Input.insertText', text='右段の01行目')
    wait(f"{COUNT}==='1 / 2 · 1 page not read'")


def test_search_leaves_a_note_being_written_and_the_conversion_alone(pdf_edit):
    js, wait, client, drag, at = pdf_edit
    write_note(js, wait, drag, '書きかけ')
    press(client, 'f', 4, 'KeyF')
    client.call('Input.imeSetComposition', text='ひだり', selectionStart=3, selectionEnd=3)
    client.call('Input.dispatchKeyEvent', type='rawKeyDown', key='Enter', code='Enter', windowsVirtualKeyCode=229)
    assert js(COUNT) == ''
    client.call('Input.insertText', text='左段の01行目')
    wait(f"{COUNT}==='1 / 3'")
    press(client, 'Escape')
    assert js(f"!{EDITOR}.hidden&&{TYPE}.value") == '書きかけ'


def test_selected_text_is_copied_and_stays_the_quote(pdf_edit):
    js, wait, client, drag, at = pdf_edit
    clipboard(js)
    write_note(js, wait, drag, 'コメント')
    press(client, 'c', 4, 'KeyC')
    wait('copied.length===1')
    click(js, client, EDITOR + ".querySelector('[aria-label=\"Copy text\"]')")
    wait('copied.length===2')
    assert js('copied') == ['左段の02行目1頁の本文。'] * 2
    assert js(f"!{EDITOR}.hidden&&{TYPE}.value") == 'コメント'
    # Words marked in the comment itself are copied by the browser as usual.
    js(f"{TYPE}.focus();{TYPE}.select()")
    press(client, 'c', 4, 'KeyC')
    assert js('copied.length') == 2
    # A drawn area has no words.
    js(f"{EDITOR}.querySelector('.conversation-pdf-region-cancel-note').click()")
    drag(1, (5200, 650), (9000, 2400))
    wait(f"!{EDITOR}.hidden")
    assert js(f"{EDITOR}.querySelector('[aria-label=\"Copy text\"]').hidden")


def test_thumbnails_show_every_page_and_lead_to_it(pdf_edit):
    js, wait, client, drag, at = pdf_edit
    assert js(f"{THUMBS}.length") == 0
    js(KEY.format('Page thumbnails') + '.click()')
    wait(f"{THUMBS}.length===3&&{THUMBS}.every(item=>item.firstChild.width===220)")
    assert js(f"{THUMBS}.map(item=>item.hasAttribute('aria-current'))") == [True, False, False]
    click(js, client, THUMBS + '[2]')
    wait(f"{SHOWN}==='3'")
    assert js(f"{THUMBS}.map(item=>item.hasAttribute('aria-current'))") == [False, False, True]
    # In a narrow pane the page keeps most of the room, also without the playback bar.
    client.call('Emulation.setDeviceMetricsOverride', width=900, height=900, deviceScaleFactor=1, mobile=False)
    assert js("document.querySelector('.conversation-pdf-player').hidden&&"
              "document.querySelector('.conversation-pdf-region-thumbs').getBoundingClientRect().width") == 62
    js(KEY.format('Page thumbnails') + '.click()')
    assert js("document.querySelector('.conversation-pdf-region-thumbs').hidden")


def test_the_heading_keeps_its_keys(pdf_edit):
    js, wait, client, drag, at = pdf_edit
    assert js("document.querySelectorAll('.conversation-preview-head .conversation-pdf-region-key').length") == 0
