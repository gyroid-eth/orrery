"""A passage that the file has more than once is sent with the words around it."""
import json

from selecting import PRESS, RELEASE, add_quote
from test_conversation_pdf_edit import pdf_edit
from test_conversation_review_regressions import cockpit
from test_markdown_edit import DOCUMENTS, EDIT, NOTE as LONG, WORDS, note
from test_markdown_refresh import edited, save
from test_pdf_everywhere import SHUT

NOTE = """# Report

The sound of the pump is loud.

We found the **round** part of the second pump.

試料を洗い、次に試料を乾かした。その後、試料を量った。

- same
- same

Only here."""


def opened(js, wait):
    js(f"{SHUT}.click();conversationView.close();{DOCUMENTS}({json.dumps(NOTE)});conversationView.open()")
    wait("document.querySelector('.conversation-files .conversation-file')?.textContent.includes('note.md')")
    js("document.querySelector('.conversation-files .conversation-file').click()")
    wait("document.querySelector('.conversation-preview-markdown')!==null")
    js(f"{EDIT}.click()")


def quote(js, wait, words, nth=0, comment='fix'):
    """The words where the file has them for the nth time."""
    js(PRESS + """(()=>{const doc=document.querySelector('.conversation-preview-markdown'),walk=document.createTreeWalker(doc,4);
      let left=%d;for(let node;(node=walk.nextNode());)for(let at=-1;(at=node.data.indexOf(%s,at+1))>=0;)if(!left--){
        const range=document.createRange();range.setStart(node,at);range.setEnd(node,at+%d);
        getSelection().removeAllRanges();getSelection().addRange(range);return;}})();""" % (nth, json.dumps(words), len(words)) + RELEASE)
    add_quote(js, wait, comment)
    return js("(({text,around})=>[text,around])(pinDeck.reader.document.quotes?.at(-1)||pinDeck.reader.document)")


def test_words_around_tell_which_passage_is_meant(pdf_edit):
    js, wait, *_ = pdf_edit
    opened(js, wait)
    assert quote(js, wait, 'ound') == ['ound', 'The sound of the pump']
    # Marks inside the paragraph do not matter, and a word is not cut in two.
    assert quote(js, wait, 'ound', 2) == ['ound', 'found the round part of the']
    text, around = quote(js, wait, '試料', 1)
    assert text == '試料' and around in NOTE and NOTE.count(around) == 1
    # Said once, or nothing more to tell.
    assert quote(js, wait, 'Only here')[1] == ''
    assert quote(js, wait, 'same', 1)[1] == ''
    js.press()
    wait('edit.sends===1&&!promptBusy')
    sent = js("packets.filter(p=>p.type==='submit-prompt').at(-1).data")
    assert 'Quote: "ound" | Around: "The sound of the pump" | Instruction: "fix"' in sent
    assert sent.count(' | Around: ') == 3


def test_one_passage_without_a_comment_keeps_its_form(pdf_edit):
    js, wait, *_ = pdf_edit
    opened(js, wait)
    quote(js, wait, 'ound', comment='')
    js("promptInput.value='Which?'")
    js.press()
    wait('edit.sends===1&&!promptBusy')
    sent = js("packets.filter(p=>p.type==='submit-prompt').at(-1).data")
    assert sent.startswith('Overall: "Which?" | Note 1: File: "/fixture/note.md"')
    assert sent.endswith(' | Quote: "ound" | Around: "The sound of the pump"')


def test_the_words_around_follow_a_file_saved_again(edited):
    js, wait, _ = edited
    around = quote(js, wait, 'compares', 3)[1]
    assert 'day 3 ' in around and LONG.count(around) == 1
    save(js, wait, LONG.replace(WORDS[3], WORDS[3].replace('before it', 'before this one')))
    assert 'the day before this' in js("pinDeck.reader.document.quotes[0].around")


def test_where_pages_are_not_drawn_a_pdf_opens_to_read_and_notes_are_for_markdown(pdf_edit):
    js, wait, *_ = pdf_edit
    note = "document.querySelector('.conversation-preview-add-pdf-note')"
    assert js(f"{note}!==null")
    for host in ('unknown', 'wsl', 'linux'):
        js(f"{SHUT}.click();hostPlatform={{...hostPlatform,host:{json.dumps(host)}}};document.querySelector('.conversation-files .conversation-file').click()")
        wait("document.querySelector('.conversation-preview iframe')!==null")
        js("new Promise(done=>setTimeout(done,300))")
        assert js(f"{note}===null"), host
    opened(js, wait)
    assert quote(js, wait, 'Only here') == ['Only here', '']


def test_a_long_duplicated_passage_sends_without_around(pdf_edit):
    js, wait, *_ = pdf_edit
    long_line = 'pump ' * 900 + 'end.'
    text = f'# Report\n\nFirst {long_line}\n\nSecond {long_line}\n'
    js(f"{SHUT}.click();conversationView.close();{DOCUMENTS}({json.dumps(text)});conversationView.open()")
    wait("document.querySelector('.conversation-files .conversation-file')?.textContent.includes('note.md')")
    js("document.querySelector('.conversation-files .conversation-file').click()")
    wait("document.querySelector('.conversation-preview-markdown')!==null")
    js(f"{EDIT}.click()")
    text_sent, around = quote(js, wait, long_line, 1, comment='')
    assert text_sent == long_line and around == ''
    js("promptInput.value='Check'")
    js.press()
    wait('edit.sends===1&&!promptBusy')
    sent = js("packets.filter(p=>p.type==='submit-prompt').at(-1).data")
    assert sent.startswith("Document notes: [file: '")
    import base64
    body = base64.b64decode(js("edit.uploads.at(-1).data")).decode()
    assert ' | Around: ' not in body and long_line in body and 'Overall: "Check"' in body
    # Direct formatter also drops Around when shortening or when only the quote fits.
    shortened = js(f"OrreryDocumentQuote.formatQuote({{agent:'A',path:'/x.md',text:{json.dumps(long_line)},around:'x'.repeat(5000)}},'Check')")
    assert shortened and shortened['shortened'] and ' | Around: ' not in shortened['prefix']
    plain = js("OrreryDocumentQuote.formatQuote({agent:'A',path:'/x.md',text:'word',around:'x'.repeat(5000)},'Check')")
    assert plain and not plain['shortened'] and ' | Around: ' not in plain['prefix']


def test_table_copy_and_image_status_do_not_move_or_pollute_around(pdf_edit):
    js, wait, *_ = pdf_edit
    text = """# Report

| A | B |
| --- | --- |
| 1 | 2 |

![fig](/fixture/missing.png)

The sound of the pump is loud.

We found the **round** part of the second pump.
"""
    js(f"{SHUT}.click();conversationView.close();{DOCUMENTS}({json.dumps(text)});conversationView.open()")
    wait("document.querySelector('.conversation-files .conversation-file')?.textContent.includes('note.md')")
    js("document.querySelector('.conversation-files .conversation-file').click()")
    wait("document.querySelector('.conversation-preview-markdown')!==null")
    js(f"{EDIT}.click()")
    js(PRESS + """(()=>{const doc=document.querySelector('.conversation-preview-markdown'),walk=document.createTreeWalker(doc,4);
      let left=2;for(let node;(node=walk.nextNode());)for(let at=-1;(at=node.data.indexOf('ound',at+1))>=0;)if(!left--){
        const range=document.createRange();range.setStart(node,at);range.setEnd(node,at+4);
        getSelection().removeAllRanges();getSelection().addRange(range);return;}})();""" + RELEASE)
    wait("document.querySelector('.conversation-pdf-region-editor')&&!document.querySelector('.conversation-pdf-region-editor').hidden")
    # Simulate Copy Markdown status and failed image status above the passage while the comment box is open.
    js("""(()=>{const doc=document.querySelector('.conversation-preview-markdown');
      const status=doc.querySelector('.conversation-status');if(status)status.textContent='Markdown copied';
      const img=doc.querySelector('.markdown-image-label');if(img)img.textContent='Preview unavailable · click to retry';})()""")
    add_quote(js, wait, 'fix')
    around = js("pinDeck.reader.document.quotes.at(-1).around")
    assert around == 'found the round part of the'
    assert 'unavailable' not in around.lower() and 'copied' not in around.lower()


def test_around_reads_original_text_in_demo_mode(pdf_edit):
    js, wait, *_ = pdf_edit
    text = '# Report\n\nAlpha masked ound check.\n\nBeta masked ound check.\n'
    js(f"{SHUT}.click();conversationView.close();{DOCUMENTS}({json.dumps(text)});conversationView.open()")
    wait("document.querySelector('.conversation-files .conversation-file')?.textContent.includes('note.md')")
    js("document.querySelector('.conversation-files .conversation-file').click()")
    wait("document.querySelector('.conversation-preview-markdown')!==null")
    js(f"{EDIT}.click()")
    js("""(()=>{const prev=window.OrreryDemo.realText;
      window.OrreryDemo={...window.OrreryDemo,realText:(node,from=0,to=node?.nodeValue?.length||0)=>{
        if(node?.nodeType!==3)return '';
        const real=node.nodeValue.replace('masked','real-name');
        const map=i=>i>node.nodeValue.indexOf('masked')+6&&node.nodeValue.includes('masked')?i+3:i;
        return real.slice(map(from),map(to));
      }};window._prevRealText=prev;})()""")
    try:
        around = quote(js, wait, 'ound', 1)[1]
    finally:
        js("window.OrreryDemo={...window.OrreryDemo,realText:window._prevRealText};delete window._prevRealText;")
    assert 'real-name' in around and 'masked' not in around
