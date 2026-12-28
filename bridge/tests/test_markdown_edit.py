"""Edit on a Markdown file: beside the conversation like a PDF, comments on passages, one send."""
import base64
import json

import pytest

from selecting import PRESS, RELEASE, add_quote
from test_conversation_pdf_edit import notes_in, pdf_edit, send
from test_conversation_review_regressions import cockpit
from test_pdf_everywhere import HOST, LABELS, PLACES, SHUT

EDIT = "document.querySelector('.conversation-preview-edit-markdown')"
VIEW = "document.querySelector('.conversation-preview-content')"
THREAD = "document.querySelector('.conversation-thread')"
WORDS = [f'Paragraph {n} says what was measured on day {n} and how it compares with the day before it.' for n in range(60)]
NOTE = '# Report\n\n' + '\n\n'.join(WORDS) + '\n\nSee [[other]].'
DOCUMENTS = """(text=>{
  const s=OrreryConversationSource.Source.prototype,scope='d'.repeat(32);
  const file=(label,text)=>({ok:true,kind:'text',label,text,document:scope,document_path:'/fixture/'+label});
  s.read=async name=>({ok:true,agent:name,mode:'cursor',before:'start',after:'end',
    events:[{id:'note',kind:'text',role:'assistant',text:'Note',references:[{id:'b'.repeat(32),label:'note.md',kind:'file'}]}]});
  s.reference=async()=>file('note.md',text);
  s.documentLinks=async(id,links)=>({available:links.map(()=>true)});
  s.documentNote=async()=>file('other.md','# Other\\n\\nThe other file.');
})"""


@pytest.fixture
def note(pdf_edit):
    js, wait, client, *_ = pdf_edit
    client.call('Emulation.setDeviceMetricsOverride', width=1440, height=900, deviceScaleFactor=1, mobile=False)
    js(f"{SHUT}.click();conversationView.close();{DOCUMENTS}({json.dumps(NOTE)});conversationView.open()")
    wait("document.querySelector('.conversation-files .conversation-file')?.textContent.includes('note.md')")
    js("document.querySelector('.conversation-files .conversation-file').click()")
    wait("document.querySelector('.conversation-preview-markdown a:not([aria-disabled])')!==null")
    return js, wait, client


def beside(js):
    """The file and the conversation are both in view, and do not overlap."""
    return js(f"(()=>{{const a={HOST}.getBoundingClientRect(),b={THREAD}.getBoundingClientRect();"
              f"return getComputedStyle({THREAD}).visibility==='visible'&&a.width>1.8*b.width&&b.width>280&&b.height>200&&(b.left>=a.right-1||b.right<=a.left+1)}})()")


def select(js, words):
    """A whole paragraph, or the words at the start of one."""
    js(PRESS + """(()=>{const words=%s,line=[...document.querySelectorAll('.conversation-preview-markdown p')].find(p=>p.textContent.startsWith(words));
      line.scrollIntoView({block:'center'});const range=document.createRange();range.selectNodeContents(line);
      if(line.textContent!==words){
        const walk=document.createTreeWalker(line,4);let node,left=words.length; // 4: text
        while((node=walk.nextNode())&&node.length<left)left-=node.length;
        range.setEnd(node,left);
      }
      getSelection().removeAllRanges();getSelection().addRange(range)})();""" % json.dumps(words) + RELEASE)


def test_markdown_opens_across_the_whole_reader(note):
    js, _, client = note
    for width in (1440, 600):
        client.call('Emulation.setDeviceMetricsOverride', width=width, height=900, deviceScaleFactor=1, mobile=False)
        assert js(f"{HOST}.offsetWidth === {HOST}.parentElement.clientWidth")
        assert js(f"{HOST}.offsetHeight === {HOST}.parentElement.clientHeight")
        assert js(f"getComputedStyle({THREAD}).visibility === 'hidden'")


@pytest.mark.parametrize('left', [False, True], ids=['right', 'left'])
def test_edit_puts_the_file_beside_the_conversation_and_back(note, left):
    js, wait, client = note
    js(f"document.documentElement.toggleAttribute('data-pdf-edit-chat-left',{json.dumps(left)})")
    assert js(LABELS) == ['Reply with reference', 'Add notes', 'Read aloud', 'Source', 'Reveal in file manager', 'Close preview']
    before = js(PLACES)
    js(f"{EDIT}.click()")
    during = js(PLACES)
    assert [during[0][2], during[1][2]] == ['none', 'none'] and beside(js)
    assert js(f"{THREAD}.getBoundingClientRect().left<{HOST}.getBoundingClientRect().left") == left
    assert js(f"{EDIT}.getAttribute('aria-pressed')") == 'true'
    # Nothing is explained above the file while it is edited.
    line = "getComputedStyle(document.querySelector('.conversation-preview > .conversation-preview-notice')).display"
    assert js(line) == 'none'
    js(f"{EDIT}.click()")
    assert js(line) != 'none'
    assert js(PLACES) == before and not beside(js)


def test_the_words_being_read_stay_at_the_top_when_edit_changes_the_width(note):
    js, wait, client = note
    at = ("[...document.querySelectorAll('.conversation-preview-markdown p')].findIndex(p=>p.getBoundingClientRect().bottom>"
          f"{VIEW}.getBoundingClientRect().top)")
    client.call('Emulation.setDeviceMetricsOverride', width=1000, height=700, deviceScaleFactor=1, mobile=False)
    js(f"{VIEW}.scrollTop=1500")
    first = js(at)
    assert first > 5
    for _ in range(2):
        js(f"{EDIT}.click()")
        assert js(at) == first


def test_comments_are_sent_together_and_the_file_stays_open(note):
    js, wait, client = note
    js(f"{EDIT}.click()")
    for n in (3, 5, 40):
        select(js, WORDS[n])
        add_quote(js, wait, f'comment {n}')
    top = js(f"{VIEW}.scrollTop")
    lines = send(js, wait, 1)
    assert [(text, comment) for _, text, comment in notes_in(lines)] == [(WORDS[n], f'comment {n}') for n in (3, 5, 40)]
    assert beside(js) and js(f"{VIEW}.scrollTop") == top


def test_enter_sends_comments_without_a_message(note):
    js, wait, client = note
    js(f"{EDIT}.click()")
    select(js, WORDS[3])
    wait("Boolean(document.activeElement?.closest('.conversation-pdf-region-editor'))")
    client.call('Input.insertText', text='shorter')
    def enter(repeat=False):
        client.call('Input.dispatchKeyEvent', type='rawKeyDown', key='Enter', code='Enter', windowsVirtualKeyCode=13, autoRepeat=repeat)
    # The Enter that adds the comment, still held down, does not send it.
    enter()
    wait('document.activeElement===promptInput')
    enter(repeat=True)
    js('new Promise(done=>setTimeout(done,200))')
    assert js('edit.sends') == 0 and js("pinDeck.reader.document.quotes.length") == 1
    client.call('Input.dispatchKeyEvent', type='keyUp', key='Enter', code='Enter', windowsVirtualKeyCode=13)
    js("promptInput.focus()")
    enter()
    wait('edit.sends===1&&!promptBusy')
    sent = js("packets.filter(p=>p.type==='submit-prompt').at(-1).data")
    assert WORDS[3] in sent and 'shorter' in sent and beside(js)


def add_many(js):
    """120 comments on 60 paragraphs, each written in the box that a selection opens."""
    js("""(async()=>{
      const frames=()=>new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(done)));
      const lines=[...document.querySelectorAll('.conversation-preview-markdown p')].slice(0,60);
      for(let n=0;n<120;n++){
        const text=lines[n%60].firstChild,range=document.createRange();
        document.body.dispatchEvent(new PointerEvent('pointerdown',{bubbles:true,button:0}));
        range.setStart(text,n<60?0:20);range.setEnd(text,n<60?19:60);getSelection().removeAllRanges();getSelection().addRange(range);
        document.body.dispatchEvent(new PointerEvent('pointerup',{bubbles:true,button:0}));
        await frames();
        const box=document.querySelector('.conversation-pdf-region-editor');
        box.querySelector('textarea').value='comment '+n;box.querySelector('.conversation-pdf-region-add').click();
      }
    })()""")
    assert js("pinDeck.reader.document.quotes.length") == 120


def all_arrived(js, sent):
    assert [comment for _, _, comment in sent] == [f'comment {n}' for n in range(120)]
    assert sent[5][1] == WORDS[5][:19].strip() and sent[65][1] == WORDS[5][20:60].strip()
    # Nothing of this send is left to dismiss.
    assert js("promptUnconfirmed.hidden&&document.querySelector('.conversation-submission[data-state=unconfirmed]')===null") and beside(js)


def test_more_than_a_hundred_comments_go_in_one_send(note):
    js, wait, client = note
    js(f"{EDIT}.click()")
    for turn in (1, 2):
        add_many(js)
        all_arrived(js, notes_in(send(js, wait, turn)))


@pytest.mark.parametrize('message', ['', 'Please do these.'], ids=['comments-only', 'with-a-message'])
def test_enter_sends_more_than_a_hundred_comments_once(note, message):
    js, wait, client = note
    js(f"{EDIT}.click()")
    add_many(js)
    js(f"promptInput.value={json.dumps(message)};promptInput.focus()")
    wait("!promptSendBtn.disabled")
    for repeat in (False, True, True):   # Enter, held down.
        client.call('Input.dispatchKeyEvent', type='rawKeyDown', key='Enter', code='Enter', windowsVirtualKeyCode=13, autoRepeat=repeat)
    client.call('Input.dispatchKeyEvent', type='keyUp', key='Enter', code='Enter', windowsVirtualKeyCode=13)
    wait('edit.sends===1&&!promptBusy')
    js('new Promise(done=>setTimeout(done,300))')
    assert js("[edit.sends,edit.uploads.length,packets.filter(p=>p.type==='submit-prompt').length]") == [1, 1, 1]
    text = base64.b64decode(js('edit.uploads.at(-1).data')).decode()
    all_arrived(js, notes_in(text.split(' | ')))
    assert message in text and js("promptInput.value===''&&!pinDeck.reader.hasReference")


def test_without_edit_a_send_closes_the_file_as_before(note):
    js, wait, client = note
    select(js, WORDS[3])
    add_quote(js, wait, 'comment')
    send(js, wait, 1)
    assert js(f"{HOST}.hidden")


def test_links_and_back_stay_in_edit_and_a_file_opened_anew_does_not(note):
    js, wait, client = note
    js(f"{EDIT}.click();document.querySelector('.conversation-preview-markdown a').click()")
    wait(f"{HOST}.textContent.includes('The other file.')")
    assert beside(js) and js(f"{EDIT}.getAttribute('aria-pressed')") == 'true'
    js("document.querySelector('.conversation-preview-back').click()")
    wait(f"{HOST}.textContent.includes('Paragraph 1 ')")
    assert beside(js)
    js(f"{SHUT}.click()")
    assert js(f"{HOST}.hidden") and js(PLACES)[0][2] != 'none'
    js("document.querySelector('.conversation-files .conversation-file').click()")
    wait(f"{EDIT}!==null")
    assert not beside(js) and js(f"{EDIT}.getAttribute('aria-pressed')") == 'false'


def test_edit_from_the_source_shows_the_drawn_file(note):
    js, wait, client = note
    js("document.querySelector('.conversation-preview-source').click()")
    assert js("document.querySelector('.conversation-preview-markdown')===null")
    js(f"{EDIT}.click()")
    select(js, WORDS[1])
    add_quote(js, wait, 'from source')
    assert js("pinDeck.reader.document.quotes.map(q=>q.comment)") == ['from source']


def test_a_narrow_window_puts_the_conversation_under_or_over_the_file(note):
    js, wait, client = note
    client.call('Emulation.setDeviceMetricsOverride', width=600, height=900, deviceScaleFactor=1, mobile=False)
    js(f"{EDIT}.click()")
    assert js(f"(()=>{{const a={HOST}.getBoundingClientRect(),b={THREAD}.getBoundingClientRect();"
              f"return getComputedStyle({THREAD}).visibility==='visible'&&a.height>200&&b.height>200&&(a.top>=b.bottom-1||b.top>=a.bottom-1||a.left>=b.right-1||b.left>=a.right-1)}})()")
