"""A Markdown file in Edit follows its saved file: place, pictures, yellow words and comments."""
import json
from pathlib import Path
import subprocess

import pytest

from selecting import PRESS, RELEASE, add_quote
from test_conversation_pdf_edit import notes_in, pdf_edit, send
from test_conversation_review_regressions import cockpit, stable_roster
from test_markdown_edit import EDIT, NOTE, VIEW, WORDS, beside, note, select
from test_pdf_everywhere import HOST

YELLOW = "Array.from(CSS.highlights.get('document-changed')||[],String)"
TEXT = "document.querySelector('.conversation-preview-markdown').textContent"
BOX = "document.querySelector('.conversation-panel:not([hidden]) .conversation-pdf-region-editor')"
NOTICE = "document.querySelector('.conversation-preview > .conversation-preview-notice').textContent"
SETTLE = "new Promise(done=>setTimeout(done,150))"
QUOTES = "pinDeck.reader.document.quotes.map(q=>[q.heading,q.text,q.comment])"


@pytest.fixture
def edited(note):
    js, wait, client = note
    js("""window.reads=0;window.disk=null;const s=OrreryConversationSource.Source.prototype,first=s.reference;
      s.reference=async function(...args){reads++;const file=await first.apply(this,args);return disk===null?file:{...file,text:disk}}""")
    js(f"{EDIT}.click();{SETTLE}")
    return js, wait, client


def save(js, wait, text, shown=True):
    """The agent saves the file and finishes. `shown`: words to wait for, or whether to wait for the whole text."""
    works(js, 'work')
    js(f'window.disk={json.dumps(text)}')
    works(js, 'wait')
    if shown:
        wait(f"{TEXT}==={json.dumps(plain(text))}" if shown is True else f"{TEXT}.includes({json.dumps(shown)})")


def start_from(js, wait, client, text, shown):
    """Another text of the file, seen and clicked."""
    save(js, wait, text, shown)
    js(f"{VIEW}.scrollTop=0")
    click(js, client, "document.querySelector('.conversation-preview-markdown').firstElementChild")
    assert js(YELLOW) == []


def plain(text):
    return ''.join(part.lstrip('# ') for part in text.replace('[[other]]', 'other').split('\n\n'))


def works(js, state):
    js(f"edit.agent.act_state='{state}';for(const list of [liveRosterAgents,currentAgents])for(const a of list)a.act_state='{state}';"
       "document.dispatchEvent(new Event('oc:reader-activity'))")
    js(SETTLE)


def click(js, client, element):
    x, y = js(f"(()=>{{const r={element}.getBoundingClientRect();return [r.left+5,r.top+r.height/2]}})()")
    for kind, held in (('mousePressed', 1), ('mouseReleased', 0)):
        client.call('Input.dispatchMouseEvent', type=kind, x=x, y=y, clickCount=1, button='left', buttons=held)


def test_only_the_changed_words_turn_yellow_and_the_place_stays(edited):
    js, wait, client = edited
    js(f"{VIEW}.scrollTop=900")
    place = ("(()=>{const p=[...document.querySelectorAll('.conversation-preview-markdown p')].find(p=>p.textContent===%s);window.kept??=p;"
             "return [p===kept,Math.round(p.getBoundingClientRect().top)]})()" % json.dumps(WORDS[30]))
    before = js(place)
    text = NOTE.replace(WORDS[2], WORDS[2] + '\n\nAn added line.').replace('on day 5 ', 'on Friday ').replace(WORDS[40] + '\n\n', '')
    save(js, wait, text)
    assert js(YELLOW) == ['An added line.', 'Friday'] and beside(js)
    same, top = js(place)
    assert same and abs(top - before[1]) <= 1   # WebKit scrolls by whole pixels.


def test_split_previews_keep_their_own_highlights(cockpit):
    js, wait, client, _, enable = cockpit
    stable_roster(js)
    enable(count=1)
    js("""conversationView.close();
      currentAgents.push({name:'OtherCell',program:'codex',history_binding:'bound'});
      createPane('OtherCell',{paneId:'%902',windowId:'@902',width:80,height:20});
      window.filesNow=['Original','Original'];
      const sourceApi=OrreryConversationSource.Source.prototype;
      sourceApi.read=async name=>({agent:name,mode:'cursor',events:[{id:'file',kind:'tool',role:'assistant',
        text:'Read',references:[{id:(name==='ReviewFixture'?'a':'b').repeat(32),label:'note.md',kind:'file'}]}]});
      sourceApi.reference=async id=>({ok:true,kind:'text',text:filesNow[Number(id[0]==='b')],
        document:id,document_path:'/fixture/note.md'});
      replaceSplitSessions(['ReviewFixture','OtherCell']);splitVisible=true;focusSplitSession('ReviewFixture');
      window.inCell=(i,selector)=>document.querySelectorAll('.split-cell')[i].querySelector(selector);
      document.querySelectorAll('.split-history-toggle').forEach(button=>button.click())""")
    wait("document.querySelectorAll('.split-cell .conversation-files .conversation-file').length===2")
    for i, word in enumerate(['First', 'Second']):
        js(f"inCell({i},'.conversation-file').click()")
        wait(f"!!inCell({i},'.conversation-preview-markdown p')")
        if i:
            assert js(YELLOW) == ['First']
        js(f"filesNow[{i}]='{word}';inCell({i},'.conversation-preview-edit-markdown').click()")
        wait(f"{YELLOW}.includes('{word}')")
    assert js(YELLOW) == ['First', 'Second']
    js("filesNow[0]='Revised';inCell(0,'.conversation-preview-edit-markdown').click();"
       "inCell(0,'.conversation-preview-edit-markdown').click()")
    wait(f"{YELLOW}.includes('Revised')")
    assert sorted(js(YELLOW)) == ['Revised', 'Second']
    click(js, client, "inCell(0,'.conversation-preview-markdown p')")
    assert js(YELLOW) == ['Second']
    js("filesNow[0]='Final';inCell(0,'.conversation-preview-edit-markdown').click();"
       "inCell(0,'.conversation-preview-edit-markdown').click()")
    wait(f"{YELLOW}.includes('Final')")
    js("inCell(1,'.conversation-preview-close').click()")
    assert js(YELLOW) == ['Final']
    js("inCell(0,'.conversation-preview-close').click()")
    assert js(YELLOW) == []


def pause_highlighting(js):
    js("""(()=>{
      window.scheduler??={};
      scheduler.yield=()=>new Promise(resolve=>{
        window.resumeMark=resolve;delete scheduler.yield;delete performance.now;
      });
      let tick=performance.now();performance.now=()=>tick+=20;
    })()""")


def test_new_save_supersedes_unfinished_highlighting(edited):
    js, wait, client = edited
    start_from(js, wait, client, 'First paragraph.\n\nLast paragraph.', 'Last paragraph.')
    # Hold the first comparison at its first break, then save again with one block unchanged.
    pause_highlighting(js)
    save(js, wait, 'Changed paragraph.\n\nMiddle paragraph.')
    wait("typeof window.resumeMark==='function'")
    save(js, wait, 'Changed paragraph.\n\nLast paragraph.')
    wait(f"JSON.stringify({YELLOW})==='[\"Changed\"]'")
    js("resumeMark();new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(done)))")
    assert js(YELLOW) == ['Changed']


def test_without_highlight_api_marks_words_synchronously(edited):
    js, wait, _ = edited
    js("window.Highlight=undefined")
    save(js, wait, NOTE.replace('on day 1 ', 'on Monday '))
    assert js("document.querySelector('span.conversation-changed')?.textContent") == 'Monday'


def test_selection_during_highlighting_survives(edited):
    js, wait, client = edited
    pause_highlighting(js)
    save(js, wait, 'New selected paragraph.')
    wait("typeof window.resumeMark==='function'")
    js(PRESS + """window.selectedNode=document.querySelector('.conversation-preview-markdown p').firstChild;
       getSelection().setBaseAndExtent(selectedNode,4,selectedNode,12);resumeMark()""")
    wait(f"{YELLOW}.length>0")
    assert js("getSelection().anchorNode===selectedNode&&getSelection().toString()") == 'selected'
    js(RELEASE)
    add_quote(js, wait)
    assert js(QUOTES)[0][1] == 'selected'


@pytest.mark.parametrize('cockpit', ['reply-demo'], indirect=True)
def test_highlighting_preserves_demo_originals(cockpit):
    js, wait, _, _, enable = cockpit
    enable(count=1)
    wait("document.documentElement.dataset.demo==='on'")
    # Change the displayed length after collecting the offsets, then let Demo mask the path.
    js("""(()=>{
      const changes=OrreryDocumentChanges;
      const block=text=>{
        const host=document.createElement('div'),p=document.createElement('p');
        p.textContent=text;host.append(p);return host;
      };
      const before=block('Hello Fixture Person here.');
      window.sampleDoc=block('Hello Fixture Person before replacement.');
      document.body.append(sampleDoc);
      changes.remember(sampleDoc);
      window.sampleNode=sampleDoc.firstChild.firstChild;
      window.scheduler??={};
      let tick=performance.now(),step=0;
      performance.now=()=>tick+=20;
      scheduler.yield=async()=>{
        if(++step!==2)return;
        delete scheduler.yield;delete performance.now;
        sampleNode.data='Hello Fixture Person /fixture/long/folder/example.md again.';
        OrreryDemo.maskContent(sampleDoc);
      };
      return changes.markRanges(sampleDoc,before,()=>true);
    })()""")
    assert js("sampleDoc.firstChild.firstChild===sampleNode")
    assert 'Fixture Person' not in js('sampleNode.data')
    assert '/fixture/' not in js('sampleNode.data')
    assert js('OrreryDemo.realText(sampleNode)') == 'Hello Fixture Person /fixture/long/folder/example.md again.'
    assert 'again' in ' '.join(js(YELLOW))


def test_yellow_stays_until_a_click_and_adds_up(edited):
    js, wait, client = edited
    one = NOTE.replace('on day 1 ', 'on Monday ')
    save(js, wait, one)
    two = one.replace('on day 3 ', 'on Tuesday ')
    save(js, wait, two)
    assert js(YELLOW) == ['Monday', 'Tuesday']
    js(f"{VIEW}.scrollTop=1200;new Promise(done=>setTimeout(done,2500))")
    click(js, client, "document.querySelector('.conversation-events')")
    js(f"{VIEW}.scrollTop=0")
    assert js(YELLOW) == ['Monday', 'Tuesday']
    # A passage can be selected on it with the mouse, which is not a click.
    x, y, end = js("(()=>{const r=[...CSS.highlights.get('document-changed')][0].getBoundingClientRect();return [r.left-20,r.top+r.height/2,r.right+30]})()")
    for kind, at, held in (('mousePressed', x, 1), ('mouseMoved', (x + end) / 2, 1), ('mouseMoved', end, 1), ('mouseReleased', end, 0)):
        client.call('Input.dispatchMouseEvent', type=kind, x=at, y=y, clickCount=0 if kind == 'mouseMoved' else 1, button='left', buttons=held)
    add_quote(js, wait, 'why?')
    assert 'Monday' in js("pinDeck.reader.document.quotes[0].text") and js(YELLOW) == ['Monday', 'Tuesday']
    click(js, client, "document.querySelectorAll('.conversation-preview-markdown p')[8]")
    assert js(YELLOW) == []
    save(js, wait, two.replace('on day 4 ', 'on Wednesday '))
    assert js(YELLOW) == ['Wednesday']


def test_words_that_come_back_are_not_yellow(edited):
    js, wait, client = edited
    save(js, wait, NOTE.replace('on day 1 ', 'on Monday '))
    save(js, wait, NOTE)
    assert js(YELLOW) == []


def test_the_file_waits_while_a_comment_is_written(edited):
    js, wait, client = edited
    select(js, WORDS[3])
    wait(f"document.activeElement==={BOX}?.querySelector('textarea')")
    client.call('Input.insertText', text='half')
    save(js, wait, NOTE.replace('on day 1 ', 'on Monday '), shown=False)
    assert js(YELLOW) == [] and js(f"{BOX}.querySelector('textarea').value") == 'half'
    js(f"{BOX}.querySelector('.conversation-pdf-region-add').click()")
    wait(f"{YELLOW}.length===1")
    assert js(QUOTES) == [['Report', WORDS[3], 'half']]


def test_comments_move_with_their_words(edited):
    js, wait, client = edited
    for n in (3, 5):
        select(js, WORDS[n])
        add_quote(js, wait, f'comment {n}')
    text = NOTE.replace(WORDS[3], 'New.\n\n## Part\n\n' + WORDS[3].replace(' and how', '\nand how'))
    works(js, 'work'); js(f'window.disk={json.dumps(text)}'); works(js, 'wait')
    wait(f"{TEXT}.includes('New.')")
    assert 'Select' not in js(NOTICE) and [item[0] for item in js(QUOTES)] == ['Part', 'Part']
    assert js("document.querySelectorAll('.conversation-quote-marks .conversation-pdf-region-tag').length") == 2
    assert [item[1:] for item in notes_in(send(js, wait, 1))] == [(WORDS[3], 'comment 3'), (WORDS[5], 'comment 5')]


def test_a_comment_without_a_certain_place_waits_for_a_new_one(edited):
    js, wait, client = edited
    for words in (WORDS[3], WORDS[5], 'Paragraph 7 says'):
        select(js, words)
        add_quote(js, wait, f'about {words[:11]}')
    # One is gone, one stands in two places with other words around both, and the words of one are only somewhere else.
    text = NOTE.replace(WORDS[3], 'Rewritten.').replace(WORDS[5], 'A.\n\n' + WORDS[5] + '\n\nB.') + '\n\n' + WORDS[5]
    text = text.replace('Paragraph 7 says', 'This part says') + '\n\nAs Paragraph 7 says, it is cold.'
    save(js, wait, text)
    assert js(NOTICE) == 'The file changed. Select the place again for quote 1, 2, 3.'
    assert js("document.querySelectorAll('.conversation-quote-marks .conversation-pdf-region-tag').length") == 0
    place_again(js, wait, 0, 'about Paragraph 3', 'Rewritten.')
    assert js(QUOTES)[0] == ['Report', 'Rewritten.', 'about Paragraph 3']
    # The message names only what is left, also when the file changes again.
    assert js(NOTICE) == 'The file changed. Select the place again for quote 2, 3.'
    save(js, wait, text.replace('on day 9 ', 'on Sunday '))
    assert js(NOTICE) == 'The file changed. Select the place again for quote 2, 3.'
    place_again(js, wait, 1, 'about Paragraph 5', WORDS[5])
    place_again(js, wait, 2, 'about Paragraph 7', 'This part says')
    assert js(NOTICE) == 'Current file · may differ from the recorded edit'
    assert [item[1:] for item in notes_in(send(js, wait, 1))] == [
        ('Rewritten.', 'about Paragraph 3'), (WORDS[5], 'about Paragraph 5'), ('This part says', 'about Paragraph 7')]


def place_again(js, wait, number, comment, words):
    chip = f"document.querySelectorAll('.pin-number')[{number}].click()"
    js(chip)
    assert js(f"{BOX}.querySelector('textarea').value") == comment
    # What is being written there stays when the same chip is pressed again.
    js(f"{BOX}.querySelector('textarea').value+='!';{chip}")
    assert js(f"{BOX}.querySelector('textarea').value") == comment + '!'
    js(f"{BOX}.querySelector('textarea').value={json.dumps(comment)}")
    select(js, words)
    wait(f"{BOX}.querySelector('.conversation-pdf-region-add').title==='Add quote'")
    assert js(f"{BOX}.querySelector('textarea').value") == comment
    js(f"{BOX}.querySelector('.conversation-pdf-region-add').click()")


def test_a_comment_that_lost_its_place_is_not_sent(edited):
    js, wait, client = edited
    for n in (3, 5):
        select(js, WORDS[n])
        add_quote(js, wait, f'comment {n}')
    save(js, wait, NOTE.replace(WORDS[3], 'Rewritten.'))
    js("promptInput.value='Please.';promptInput.dispatchEvent(new Event('input',{bubbles:true}));promptInput.focus()")
    before = js(QUOTES)
    for trigger in ('click', 'keyboard'):
        js("toastEl.textContent='';promptInput.focus()")
        if trigger=='click':
            js.press()
        else:
            client.call('Input.dispatchKeyEvent',type='rawKeyDown',key='Enter',code='Enter',windowsVirtualKeyCode=13)
            client.call('Input.dispatchKeyEvent',type='keyUp',key='Enter',code='Enter',windowsVirtualKeyCode=13)
        js(SETTLE)
        assert js('toastEl.textContent') == 'The file changed. Select the place again for quote 1. Draft kept.'
        assert js("edit.sends===0&&!packets.some(p=>p.type==='submit-prompt')")
        assert js(QUOTES) == before and js('promptInput.value') == 'Please.'
    place_again(js, wait, 0, 'comment 3', 'Rewritten.')
    assert [item[1:] for item in notes_in(send(js, wait, 1))] == [('Rewritten.', 'comment 3'), (WORDS[5], 'comment 5')]


@pytest.mark.parametrize('comment', ['', 'gone'], ids=['plain-quote', 'with-a-comment'])
def test_without_the_comment_that_lost_its_place_the_rest_is_sent(edited, comment):
    js, wait, client = edited
    select(js, WORDS[3])
    add_quote(js, wait, comment)
    save(js, wait, NOTE.replace(WORDS[3], 'Rewritten.'))
    js(f"promptInput.value='Please.';promptInput.dispatchEvent(new Event('input',{{bubbles:true}}))")
    js.press()
    js(SETTLE)
    assert js("edit.sends") == 0 and 'Select the place again' in js('toastEl.textContent')
    js("document.querySelector('.pin-remove').click()")
    js.press()
    wait('edit.sends===1&&!promptBusy')
    assert js("packets.filter(p=>p.type==='submit-prompt').map(p=>p.data)") == ['Please.']


@pytest.mark.parametrize('old,new,opened', [
    ('[[first|資料]]', '[[second|資料]]', {'target': 'second'}),
    ('[[first#One|資料]]', '[[first#Two|資料]]', {'target': 'first'}),
    ('[資料](first.md)', '[資料](second.md)', {'target': 'second.md', 'wiki': False}),
], ids=['target', 'heading', 'relative'])
def test_a_link_with_the_same_words_leads_to_its_new_place(edited, old, new, opened):
    js, wait, client = edited
    js("""window.asked=[];{const s=OrreryConversationSource.Source.prototype,read=s.documentNote;
      s.documentNote=async function(note,...more){asked.push(note);return {...await read.call(this,note,...more),text:'# One\\n\\nHere.\\n\\n'+'x\\n\\n'.repeat(80)+'# Two\\n\\nThere.\\n\\n'+'y\\n\\n'.repeat(80)};}}""")
    text = f'# Links\n\nSee {old} for more.\n\nThe end.'
    start_from(js, wait, client, text, 'The end.')
    save(js, wait, text.replace(old, new), False)
    wait(f"{YELLOW}.length===1")
    assert js(YELLOW) == ['資料']
    link = "document.querySelector('.conversation-preview-markdown a.markdown-wikilink')"
    wait(f"!{link}.hasAttribute('aria-disabled')")
    js(f"{link}.click()")
    wait(f"{TEXT}.includes('There.')")
    asked = js('asked.at(-1)')
    assert {key: asked[key] for key in opened} == opened
    if '#' in old:
        top = js(f"[...document.querySelectorAll('.markdown-heading')].at(-1).getBoundingClientRect().top-{VIEW}.getBoundingClientRect().top")
        assert abs(top) < 60


@pytest.mark.parametrize('old,new,spec', [
    ('![[figure.png|200]]', '![[figure.png|300]]', {'target': 'figure.png', 'width': 300}),
    ('![[paper.pdf#page=2]]', '![[paper.pdf#page=3]]', {'target': 'paper.pdf', 'page': '3'}),
], ids=['size', 'page'])
def test_an_embed_that_only_changed_its_size_or_page_is_drawn_anew(edited, old, new, spec):
    js, wait, client = edited
    text = f'# Embeds\n\n{old}\n\nThe end.'
    start_from(js, wait, client, text, 'The end.')
    save(js, wait, text.replace(old, new), False)
    embed = "document.querySelector('[data-document-embed]')"
    wait(f"{embed}.classList.contains('conversation-changed')")
    now = js(f"{embed}.documentMedia")
    assert {key: now[key] for key in spec} == spec


def test_one_of_two_equal_sentences_is_told_by_what_is_around_it(edited):
    js, wait, client = edited
    same = 'The same sentence stands here.'
    text = f'# Two\n\nWhat comes before the first of them.\n\n{same}\n\nWhat comes after the first of them.\n\nThen something else, before the second.\n\n{same}\n\nThe end of the whole file.'
    start_from(js, wait, client, text, 'The end')
    js("window.second=document.querySelectorAll('.conversation-preview-markdown p')[4];0")
    js(PRESS + "(()=>{const r=document.createRange();r.selectNodeContents(second);getSelection().removeAllRanges();getSelection().addRange(r)})();" + RELEASE)
    add_quote(js, wait, 'the second')
    save(js, wait, text.replace('# Two', '# Two\n\n## Added'), 'Added')
    assert js(NOTICE).startswith('Current file') and js(QUOTES) == [['Added', same, 'the second']]
    mark, line = js("['.conversation-quote-marks .conversation-pdf-region-highlight','.conversation-preview-markdown p:nth-of-type(5)']"
                    ".map(at=>Math.round(document.querySelector(at).getBoundingClientRect().top))")
    assert abs(mark - line) < 8


TABLE = '| 場面 | 直す前 | 直した後 |\n|---|---|---|\n| 1回目 | 200 ms | 210 ms |\n| 2回目 | 200 ms | 20 ms |'
REPORT = ('# 報告\n\n先週の測定では、読み込みは平均で200ミリ秒かかりました。\n\n' + TABLE + '\n\n- 一つ目\n- 二つ目\n\n'
          'ここは、何度も読み返す、少し長めの段落です。\n\n> [!note]- 補足\n> 折りたたんだ中の文です。\n\n![[figure.png]]\n\nおわり。')


@pytest.mark.parametrize('old,new,yellow', [
    ('| 20 ms |', '| 25 ms |', ['25']),
    # A character that stays between new ones does not leave a hole.
    ('先週の測定では、', '先週、10回測った結果、', ['、10回測った結果']),
    ('- 二つ目', '- 二つ目\n- 三つ目', ['三つ目']),
    # Where words only went, the ones beside the gap stand for them.
    ('平均で200ミリ秒', '200ミリ秒', ['は200']),
    ('何度も読み返す', '**何度も**読み返す', ['何度も']),
    ('- 一つ目\n- 二つ目\n\nここは、何度も読み返す、少し長めの段落です。', 'ここは、何度も読み返す、少し長めの段落です。\n\n- 一つ目\n- 二つ目', []),
    ('- 一つ目\n- 二つ目\n\nここは、何度も読み返す、少し長めの段落です。', 'ここは、何度も読み返す、とても長い段落です。\n\n- 一つ目\n- 二つ目', ['とても長い段落です。']),
], ids=['table-cell', 'small-gap', 'list-item', 'taken-out', 'bold', 'moved', 'moved-and-changed'])
def test_what_is_yellow(edited, old, new, yellow):
    js, wait, client = edited
    start_from(js, wait, client, REPORT, 'おわり。')
    assert REPORT.count(old) == 1
    save(js, wait, REPORT.replace(old, new).replace('おわり。', 'おわり。\n\n---'), False)
    wait("document.querySelector('.conversation-preview-markdown').lastElementChild.tagName==='HR'")
    assert js(YELLOW) == yellow


def test_pictures_and_folds_stay_as_they_are(edited):
    js, wait, client = edited
    start_from(js, wait, client, REPORT, 'おわり。')
    fold, picture = "document.querySelector('.conversation-preview-markdown details')", "document.querySelector('[data-document-embed]')"
    js(f"window.picture={picture};{fold}.open=true")
    save(js, wait, REPORT.replace('中の文です', '中の、直した文です'), '直した文')
    assert js(f"{fold}.open") and js(f"{picture}===picture") and js(YELLOW) == ['、直した']
    save(js, wait, REPORT.replace('figure.png', 'other.png').replace('おわり', 'おしまい'), 'おしまい')
    assert js(f"[{picture}.title,{picture}.classList.contains('conversation-changed')]") == ['other.png', True]
    click(js, client, "document.querySelector('.conversation-preview-markdown').lastElementChild")
    assert js("document.querySelectorAll('.conversation-changed').length") == 0


def test_a_file_that_is_only_open_changes_when_edit_is_pressed(edited):
    js, wait, client = edited
    js(f"{EDIT}.click()")
    save(js, wait, NOTE.replace('on day 1 ', 'on Monday '), shown=False)
    assert js(YELLOW) == [] and 'Monday' not in js(TEXT)
    js(f"{EDIT}.click()")
    wait(f"{YELLOW}.length===1")


def test_the_source_follows_too(edited):
    js, wait, client = edited
    js("document.querySelector('.conversation-preview-source').click()")
    save(js, wait, NOTE.replace('on day 1 ', 'on Monday '), shown=False)
    wait(f"{VIEW}.textContent.includes('on Monday ')")
    js("document.querySelector('.conversation-preview-source').click()")
    wait(f"{YELLOW}.length===1")


SCRIPT = Path(__file__).resolve().parents[1] / 'conversation_document_changes.js'


def run(body):
    result = subprocess.run(['node', '-e', "const vm=require('vm'),fs=require('fs');vm.runInThisContext(fs.readFileSync(process.argv[1],'utf8'));"
                             "const {common,placeAgain}=globalThis.OrreryDocumentChanges;"
                             "const print=blocks=>{let words='';const at=[],text=blocks.join('');let from=0;for(const block of blocks){"
                             "if(words){words+='\\n';at.push(from);}for(let i=0;i<block.length;i++)if(/\\S/.test(block[i])){words+=block[i];at.push(from+i);}from+=block.length;}"
                             "return {words,at,text};};" + body, str(SCRIPT)], capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def test_the_longest_common_row_is_found():
    assert run("""const next=(n=>()=>n=(n*48271)%2147483647)(7),pick=n=>next()%n;let wrong=0;
      const longest=(a,b)=>{const t=Array.from({length:a.length+1},()=>Array(b.length+1).fill(0));
        for(let i=a.length-1;i>=0;i--)for(let j=b.length-1;j>=0;j--)t[i][j]=a[i]===b[j]?t[i+1][j+1]+1:Math.max(t[i+1][j],t[i][j+1]);return t[0][0];};
      for(let round=0;round<3000;round++){
        const make=()=>Array.from({length:pick(14)},()=>'abc'[pick(3)]),a=make(),b=round%3?make():a.filter(()=>pick(5)),pairs=common(a,b);
        if(pairs.length!==longest(a,b)||pairs.some(([i,j],k)=>a[i]!==b[j]||k&&(i<=pairs[k-1][0]||j<=pairs[k-1][1])))wrong++;
      }
      console.log(JSON.stringify([wrong,common(Array(3000).fill('a'),Array(3000).fill('b'))]))""") == [0, None]


@pytest.mark.parametrize('before,after,passage,found', [
    # Its sentence is the same and its lines are broken in another way.
    (['Report', 'The cache grows with every open file and is never emptied.'], ['Report', 'New.', 'The cache grows with\nevery open file and is never emptied.'],
     'grows with every open file', 'grows with\nevery open file'),
    # The words are there, but in another sentence.
    (['The cache is fast. It grows with every open file of the project.'], ['Speed is fine. It grows with every open file of the project. Nobody said that the cache is slow.'], 'The cache', None),
    # A short heading is known by what stands around it.
    (['Before this part comes a paragraph.', 'Speed', 'After it comes another paragraph.'], ['Before this part comes a paragraph.', 'Speed', 'Something else.'], 'Speed', 'Speed'),
    (['Before this part comes a paragraph.', 'Speed', 'After it comes another paragraph.'], ['All new here.', 'Speed', 'Something else.'], 'Speed', None),
    # The same words in two places with the same around both cannot be told apart.
    (['One line.', 'Same words here.', 'One line.', 'Same words here.', 'One line.'], ['One line.', 'Same words here.', 'One line.'], 'Same words here.', None),
    # A small file that did not change.
    (['Hi.', 'Yes.'], ['Hi.', 'Yes.'], 'Yes', 'Yes'),
], ids=['new-lines', 'other-sentence', 'heading', 'heading-alone', 'twins', 'small-file'])
def test_a_passage_moves_only_to_the_same_words(before, after, passage, found):
    result = run(f"""const was=print({json.dumps(before)}),raw={json.dumps(passage)},place=placeAgain({{start:was.text.indexOf(raw),raw}},was,print({json.dumps(after)}));
      console.log(JSON.stringify(place))""")
    assert (result and result['raw']) == found
