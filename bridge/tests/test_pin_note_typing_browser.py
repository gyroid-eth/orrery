"""Typing in a comment on a document: only its own row in the card changes."""
import json

from selecting import PRESS, RELEASE
from test_conversation_pdf_edit import pdf_edit  # noqa: F401
from test_conversation_review_regressions import cockpit  # noqa: F401
from test_markdown_edit import DOCUMENTS, EDIT
from test_pdf_everywhere import SHUT

BOX = '.conversation-pdf-region-editor:not([hidden]) textarea'
ADD = "document.querySelector('.conversation-pdf-region-editor:not([hidden]) .conversation-pdf-region-add')"


def comment_on(js, wait, client, words, text):
    js(PRESS + """(()=>{const walk=document.createTreeWalker(document.querySelector('.conversation-preview-markdown'),4);
      for(let node;(node=walk.nextNode());){const at=node.data.indexOf(%s);if(at<0)continue;
        const range=document.createRange();range.setStart(node,at);range.setEnd(node,at+%d);
        getSelection().removeAllRanges();getSelection().addRange(range);return;}})();""" % (json.dumps(words), len(words)) + RELEASE)
    wait(f"document.querySelector('{BOX}')!==null")
    js(f"document.querySelector('{BOX}').focus()")
    client.call('Input.insertText', text=text)


# A page marked with the pen, as the image viewer hands it over.
MARKED = """(()=>{const c=document.createElement('canvas');c.width=300;c.height=200;c.getContext('2d').fillRect(0,0,300,200);
  const line=[...Array(20)].map((_,i)=>[40+i*8,60+i*3]),pen={type:0,color:'#d42d43',alpha:100,w:6};
  window.marked={page:1,items:[{pen,line,note:'',point:[60,70]}],shot:{png:c.toDataURL().split(',')[1]}};
  window.proof=OrreryImageRegionNote.restore({version:'a'.repeat(64),box:[0,0,10000,10000],text:'Marked page',number:undefined,
    target:{path:'/fixture/note.md'},referenceLabel:'note.md',origWidth:300,origHeight:200,ink:marked});
  return pinDeck.reader.add({kind:'document',agent:'ReviewFixture',path:'/fixture/note.md',heading:'Page 1',text:'Marked page',comment:'',
    documentToken:pinDeck.reader.notes[0].documentToken,imageRegionProof:proof,isCurrent:()=>true},null,{append:true})})()"""


def test_a_letter_in_a_comment_leaves_the_other_rows_and_pictures_alone(pdf_edit):  # noqa: F811
    js, wait, client, *_ = pdf_edit
    js(f"{SHUT}.click();conversationView.close();{DOCUMENTS}({json.dumps('# Report' + ''.join(f'{chr(10) * 2}Part {n} of the text.' for n in range(1, 5)))});conversationView.open()")
    wait("document.querySelector('.conversation-files .conversation-file')?.textContent.includes('note.md')")
    js("document.querySelector('.conversation-files .conversation-file').click()")
    wait("document.querySelector('.conversation-preview-markdown')!==null")
    js(f"{EDIT}.click()")
    for n in (1, 2):
        comment_on(js, wait, client, f'Part {n}', f'Comment {n}')
        js(f'{ADD}.click()')
        wait(f'pinDeck.reader.notes.length==={n}')
    js("window.drawn=0;window.thumbnail=OrreryInk.thumbnail;OrreryInk.thumbnail=(...a)=>{drawn++;return thumbnail(...a)}")
    assert js(MARKED)
    wait("document.querySelector('.pin-preview.ink-mini img')?.naturalWidth>0")
    comment_on(js, wait, client, 'Part 3', 'Th')
    wait('pinDeck.reader.notes.length===4')
    js("""window.rows=[...document.querySelectorAll('.pin-line')];window.picture=document.querySelector('.pin-preview.ink-mini img');
      window.box=document.activeElement;drawn=0""")
    for letter in 'ird comment':
        client.call('Input.insertText', text=letter)
    js('new Promise(done=>requestAnimationFrame(()=>setTimeout(done,50)))')
    assert js("pinDeck.reader.notes.map(note=>note.comment)") == ['Comment 1', 'Comment 2', '', 'Third comment']
    assert js("[...document.querySelectorAll('.pin-text')].map(box=>box.value)") == ['Comment 1', 'Comment 2', '', 'Third comment']
    assert js("rows.length===4&&[...document.querySelectorAll('.pin-line')].every((row,i)=>row===rows[i])")
    assert js("document.querySelector('.pin-preview.ink-mini img')===picture&&drawn===0")
    assert js('document.activeElement===box')


def test_a_comment_written_in_the_card_keeps_its_place(pdf_edit):  # noqa: F811
    js, wait, client, *_ = pdf_edit
    js(f"{SHUT}.click();conversationView.close();{DOCUMENTS}({json.dumps('# Report' + chr(10) * 2 + 'Part 1 of the text.')});conversationView.open()")
    wait("document.querySelector('.conversation-files .conversation-file')?.textContent.includes('note.md')")
    js("document.querySelector('.conversation-files .conversation-file').click()")
    wait("document.querySelector('.conversation-preview-markdown')!==null")
    js(f"{EDIT}.click()")
    comment_on(js, wait, client, 'Part 1', 'Short')
    js(f'{ADD}.click()')
    wait('pinDeck.reader.notes.length===1')
    js("window.row=document.querySelector('.pin-text');row.focus();row.setSelectionRange(0,0)")
    client.call('Input.insertText', text='A ')
    client.call('Input.insertText', text='very ')
    assert js("[document.querySelector('.pin-text')===row,document.activeElement===row,row.value,row.selectionStart]") == [
        True, True, 'A very Short', 7]
