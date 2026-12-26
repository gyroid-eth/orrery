"""Search all agents from the Reader and read an ended conversation in place. Made-up records only."""
import time

import pytest

from test_conversation_find_browser import cockpit, reader  # noqa: F401

OTHERS = r"""
window.reads=[];window.wides=[];window.refuse=false;
const own=OrreryConversationSource.Source.prototype.read;
const old=Array.from({length:400},(_,n)=>({id:'o'+n,kind:'text',role:n%5===2?'user':'assistant',ts:new Date(Date.UTC(2026,9,1)+n*6e5).toISOString(),
  cursor_before:'c'+n,cursor_after:'c'+(n+1),text:n%150===40?'前の号の余白は '+n+' mm でした。':'Earlier message '+n+'. '+'It is long enough to wrap at a narrow width. '.repeat(n%3)}));
OrreryConversationSource.Source.prototype.read=async(name,o)=>{
  reads.push([name,o]);if(!name.startsWith('record-'))return own(name,o);
  await new Promise(r=>setTimeout(r,20));const n=v=>Number(v.slice(1)),limit=o.limit||80,end=o.before?n(o.before):400;
  const from=o.after?n(o.after):Math.max(0,end-limit),to=o.after?Math.min(400,from+limit):end;
  return {mode:'cursor',provider:'codex',events:old.slice(from,to),before:'c'+from,after:'c'+to,has_older:from>0,has_newer:Boolean(o.after)&&to<400};
};
const look=OrreryConversationSource.Source.prototype.find;
OrreryConversationSource.Source.prototype.find=async(name,q,o)=>{if(!name.startsWith('record-'))return look(name,q,o);
  const rows=old.slice().reverse();return {hits:rows.filter(e=>e.text.includes(q.words)).map(e=>({id:e.id,role:e.role,ts:e.ts,cursor_after:e.cursor_after,excerpt:e.text})),read:400,before:null,since:old[0].ts};};
OrreryConversationSource.Source.prototype.findAll=async(prefix,q)=>{
  wides.push(q);await new Promise(r=>setTimeout(r,40));if(refuse)throw new Error('Another search is running. Try again in a moment.');
  const hit=(n,more)=>({id:'w'+n,ts:Date.parse(old[n].ts)/1000,agent:'CoralHill',harness:'codex',record:'record-x12345678',kind:'agent',excerpt:old[n].text,live:false,...more});
  return q.next?{hits:[hit(40)],next:null,unnamed:0,unread:0}:
    {hits:[{...hit(340),agent:'ReviewFixture',live:true,id:'own'},hit(340),hit(190,{kind:'user'}),hit(190,{id:'z',agent:'SnowBay',record:null})],
     next:'1-x00000000-1-read',back:Date.UTC(2026,9,1)/1000,unnamed:2,unread:0};
};
window.wide=()=>[...list().querySelectorAll('.conversation-find-more')].find(e=>e.textContent==='Search all agents');
window.shownBox=()=>[...document.querySelectorAll('.conversation-find')].find(e=>e.offsetWidth);
window.over=()=>reader.querySelector('.conversation-record');
"""


@pytest.fixture
def others(reader):  # noqa: F811
    def start(theme='dark'):
        js, wait, client = reader(theme)
        js("(()=>{" + OTHERS + "})()")
        js("box().querySelector('.conversation-find-open').click();type('余白')")
        wait("hits().length===7")
        return js, wait, client
    return start


def test_twentieth_note_in_an_ended_conversation(reader):
    js, wait, _ = reader()
    js("(()=>{" + OTHERS + """
        old[340].role='user';
        old[340].text=Array.from({length:20},(_,i)=>
            'Note '+(i+1)+': File: "draft.md" | Quote: "Paragraph" | Instruction: "amendment'+(i+1)+'"').join(' | ');
    })()""")
    js("box().querySelector('.conversation-find-open').click();type('amendment20')")
    wait("!!wide()")
    js("wide().click()")
    wait("hits().length===3")
    js("hits()[0].click()")
    wait("!!over()?.querySelector('.sent-notes button[aria-expanded=true]')")
    wait("""(()=>{const rect=over().querySelectorAll('.sent-notes b')[19].getBoundingClientRect();
        const view=over().getBoundingClientRect();return rect.top>view.top && rect.bottom<view.bottom})()""")


@pytest.mark.parametrize('theme', ['dark', 'light'])
def test_an_ended_conversation_opens_to_read_and_goes_back_to_the_list(others, theme):
    js, wait, client = others(theme)
    before = js("readerScroll.scrollTop")
    js("list().scrollTop=1e6")
    js("wide().click()")
    wait("hits().length===10")
    assert js("wides") == [{'words': '余白'}]
    assert js("hits().slice(7).map(e=>[e.querySelector('b').textContent,e.querySelector('small').textContent,e.disabled])") == [
        ['CoralHill', 'ended', False], ['You', 'to CoralHill · ended', False], ['SnowBay', 'ended', True]]
    said = js("list().textContent")
    assert 'Older conversations were not read.' in said and '2 conversations without an agent name were not searched' in said
    js("list().scrollTop=1e6")
    js("[...list().querySelectorAll('.conversation-find-more')].at(-1).click()")
    wait("hits().length===11&&!list().textContent.includes('not read')")
    js("hits()[8].click()")
    wait("shownBox()?.querySelector('.conversation-find-count')?.textContent==='2/3'||undefined")
    assert '前の号の余白は 190 mm でした。' in js("over().querySelector('.conversation-find-landed').textContent")
    assert js("Boolean(over().querySelector('[data-event-id=o189]')&&over().querySelector('[data-event-id=o191]'))")
    assert js("over().querySelector('.conversation-record-bar').textContent").startswith('C') and 'ended, read only' in js("over().textContent")
    assert js("[...document.querySelectorAll('.conversation-find')].filter(e=>e.offsetWidth).length") == 1
    assert 'record-' not in js("over().innerText") and 'CoralHill' in js("over().querySelector('.conversation-events').innerText")
    js("shownBox().querySelector('.conversation-find-up').click()")
    wait("over().querySelector('.conversation-find-landed')?.dataset.eventId==='o40'")
    # Nothing asks an ended conversation for news.
    js("window.down=()=>{const s=over().querySelector('.conversation-scroll');s.dispatchEvent(new WheelEvent('wheel'));s.scrollTop+=1500;return true}")
    wait("down()&&Boolean(over().querySelector('[data-event-id=o399]'))")
    js("window.asks=reads.filter(([name])=>name.startsWith('record-')).length;0")
    time.sleep(4.4 if theme == 'dark' else 0)  # A running agent's Reader asks again every 4 s.
    assert js("reads.filter(([name])=>name.startsWith('record-')).length===asks")
    js("press('Escape')")
    wait("!over()&&!list().hidden&&hits().length===11&&document.activeElement===shownBox().querySelector('input')")
    js("press('Escape')")
    assert js("!shownBox().classList.contains('open')") and abs(js("readerScroll.scrollTop") - before) <= 2


def test_a_search_that_could_not_run_says_so_and_can_be_repeated(others):
    js, wait, _ = others()
    js("refuse=true;wide().click()")
    wait("list().textContent.includes('The other agents were not searched. Another search is running.')")
    js("refuse=false;wide().click()")
    wait("hits().length===10")
    js("type('kraken')")
    wait("list().textContent.includes('No matches')&&Boolean(wide())")


def test_a_running_agent_opens_its_own_reader(others):
    js, wait, _ = others()
    js("window.went=[];const real=window.currentAgentNamed;0")
    js("OrreryConversationSource.Source.prototype.findAll=async()=>({hits:[{id:'r',ts:Date.parse(record[650].ts)/1000,agent:'ReviewOther',harness:'codex',record:'record-x00000001',kind:'agent',excerpt:'余白',live:true}],next:null})")
    js("wide().click()")
    wait("hits().length===8")
    assert js("hits()[7].classList.contains('ended')") is False
    js("hits()[7].click()")  # Its pane is not there, so its record is read in place.
    wait("Boolean(over())")


def test_another_computer_is_searched_and_read_over_its_relay(others):
    js, wait, client = others()
    js(r"""(()=>{
      peerLatestSnapshot={machines:[{isLocal:true,slug:'here'},{slug:'laptop',name:'Laptop',connection:{state:'connected'}},{slug:'studio',name:'Studio'},{slug:'desk',name:'Desk',connection:{state:'offline'}}]};
      window.far=[];const real=window.fetch,token=(kind,n)=>(kind+n).padEnd(32,'0'),events=Array.from({length:90},(_,n)=>({id:'f'+n,kind:'text',role:'assistant',
        ts:new Date(Date.UTC(2026,8,1)+n*6e5).toISOString(),text:n===30?'遠い余白 30':'Far message '+n,files:[]}));
      const Source=OrreryConversationSource.Source.prototype,all=Source.findAll;
      Source.findAll=function(prefix,q,signal){return prefix?this.pathRequest(prefix+'/view/find',q,{signal}):all.call(this,prefix,q)};
      const path=Source.pathRequest;Source.pathRequest=function(...args){return path.apply({fetcher:(...a)=>window.fetch(...a)},args)};
      window.fetch=async(url,o={})=>{
        const at=new URL(url,location.href);if(!at.pathname.startsWith('/telemetry/peer-relay/'))return real(url,o);
        const q=o.body&&JSON.parse(o.body),send=(v,status=200)=>new Response(JSON.stringify(v),{status});far.push([at.pathname,q||Object.fromEntries(at.searchParams)]);
        if(at.pathname.includes('/studio/'))return send({ok:false,error:'not_found'},404);
        if(at.pathname.endsWith('/view/find'))return send({ok:true,hits:[{id:'f',ts:Date.parse(events[30].ts)/1000,agent:'SnowBay',harness:'claude',kind:'agent',excerpt:events[30].text,live:true,record:'record-c22222222'}],next:null});
        if(q)return send({ok:true,hits:[{id:'f30',role:'assistant',ts:events[30].ts,excerpt:events[30].text,page:'b'.repeat(32),next:'a'.repeat(32)}],read:90,before:null,since:events[0].ts});
        const page=at.searchParams.get('page');
        return send({ok:true,agent:'record-c22222222',provider:'claude',events:page===null?events.slice(50):page[0]==='b'?events.slice(0,31):page[0]==='a'?events.slice(31,60):events.slice(60),older:null,
          ...(page?.[0]==='a'&&{newer:'c'.repeat(32)}),...(page?.[0]==='c'&&{newer:null})});
      };})()""")
    js("wide().click()")
    wait("hits().length===11")
    said = js("list().textContent")
    assert 'Studio was not searched. Update ORRERY there to search it.' in said and 'Desk was not searched. It could not be reached.' in said
    assert js("hits()[10].querySelector('small').textContent") == 'Laptop'
    js("hits()[10].click()")
    wait("reader.querySelector('.conversation-record .conversation-find-landed')?.dataset.eventId==='f30'")
    assert 'read only · Laptop' in js("over().querySelector('.conversation-record-bar').textContent")
    assert js("promptCovered()")
    js("window.down=()=>{const s=over().querySelector('.conversation-scroll');s.dispatchEvent(new WheelEvent('wheel'));s.scrollTop+=1500;return true}")
    wait("down()&&Boolean(over().querySelector('[data-event-id=f89]'))")
    ids = js("[...over().querySelectorAll('[data-event-id]')].map(e=>e.dataset.eventId)")
    assert ids == [f'f{n}' for n in range(90)]
    assert js("far.every(([path,q])=>!path.includes('desk')&&!path.includes('余白'))")


def test_open_record_stops_selection_without_sending(reader):
    from test_pdf_player import FAKE_VOICE, READ_SELECTION, press, select_words
    js, wait, client = reader()
    js(FAKE_VOICE)
    js("(()=>{" + OTHERS + "})()")
    js("reader.querySelector('[data-event-id=m1999]').scrollIntoView({block:'center'})")
    select_words(js, '[data-event-id=m1999] .conversation-text')
    wait(f"!!{READ_SELECTION}")
    press(js, client, READ_SELECTION)
    wait("voice.said.length===1&&!voice.audio.paused")
    js.press('.conversation-find-open')
    js("type('余白')")
    wait("hits().length===7")
    js("wide().scrollIntoView({block:'nearest'})")
    press(js, client, 'wide()')
    wait("hits().length===10")
    js("hits()[7].scrollIntoView({block:'nearest'})")
    press(js, client, 'hits()[7]')
    wait("Boolean(over()?.querySelector('.conversation-find-landed'))")
    assert js("voice.audio.paused&&!document.querySelector('.conversation-pdf-player:not([hidden])')")
    assert js("!packets.some(p=>p.type==='submit-prompt')")


def test_record_keeps_pins_photos_and_the_original_draft(others):
    from test_pdf_player import press
    js, wait, client = others()
    js("""Object.assign(currentAgents[0],{running:true,act_state:'wait'});
      pinDeck.refresh();list().scrollTop=1e6""")
    wait("pinDeck.enabled()")
    js("""pinDeck.add({agent:activeSession(),kind:'document',path:'file.md',documentToken:'file.md',
      text:'Passage',comment:'Keep my note',isCurrent:()=>true},null,{append:true});
      const dt=new DataTransfer();dt.items.add(new File(['photo'],'photo.png',{type:'image/png'}));
      promptFiles.add(dt.files);promptInput.value='Keep my words';promptInput.dispatchEvent(new Event('input'))""")
    wait("pinDeck.reader.hasReference&&promptFiles.entries.length===1&&!promptFiles.pending")
    js("wide().scrollIntoView({block:'nearest'})")
    press(js, client, 'wide()')
    wait("hits().length===10")
    js("hits()[7].scrollIntoView({block:'nearest'})")
    press(js, client, 'hits()[7]')
    wait("Boolean(over()?.querySelector('.conversation-find-landed'))")
    assert js("promptCovered()")
    js("""packets.length=0;window.uploads=0;window.fetch=async()=>{uploads++;throw Error('Unexpected upload')};
        sendPrompt({fromSendButton:true});sendPrompt({fromEnter:true})""")
    time.sleep(.25)
    assert js("!uploads&&!promptBusy&&!packets.some(p=>p.type==='submit-prompt')")
    assert js("[promptInput.value,promptFiles.entries[0].name,pinDeck.reader.document.quotes[0].comment]") == [
        'Keep my words', 'photo.png', 'Keep my note']


def test_nothing_can_be_sent_while_another_conversation_is_read_at_full_width(others):
    js, wait, client = others()
    js("""window.posts=[];const real=window.fetch;window.fetch=(url,o={})=>{if(o.method==='POST')posts.push(String(url));return real(url,o)};
      promptInput.value='A half-written line';promptInput.dispatchEvent(new Event('input',{bubbles:true}));
      window.covered=()=>getComputedStyle(promptReading).display!=='none';window.box2=()=>getComputedStyle(promptInput).visibility;
      window.stage=promptInput.closest('.screen');window.expand=[...document.querySelectorAll('button[aria-pressed]')].find(e=>/full.?width/i.test(e.title+e.getAttribute('aria-label')));wide().click()""")
    wait("hits().length===10")
    js("window.height=promptInput.closest('.promptbar').offsetHeight;hits()[7].click()")
    wait("Boolean(over()?.querySelector('.conversation-find-landed'))")
    # The same read-only guard applies beside the terminal and at full width.
    assert js("[stage.classList.contains('conversation-full'),covered(),box2(),promptCovered()]") == [False, True, 'hidden', True]
    js("expand.click()")
    wait("covered()")
    assert js("[box2(),promptInput.closest('.promptbar').offsetHeight===height,promptCovered()]") == ['hidden', True, True]
    time.sleep(.6)  # Widening keeps the message in sight.
    assert js("(()=>{const s=over().querySelector('.conversation-scroll').getBoundingClientRect(),r=over().querySelector('[data-event-id=o340]').getBoundingClientRect();return r.top>=s.top&&r.bottom<=s.bottom&&s.bottom<=promptInput.closest('.promptbar').getBoundingClientRect().top+1})()")
    assert js("promptReading.innerText") == 'This conversation is read only'
    js("posts.length=0;sendPrompt();sendPrompt({fromEnter:true});sendPrompt({bypassGuard:true})")
    time.sleep(.3)
    assert js("[posts,promptBusy,promptInput.value]") == [[], False, 'A half-written line']
    js("shownBox().querySelector('.conversation-find-close').click()")
    wait("!over()&&!covered()&&box2()==='visible'")
    assert js("[promptInput.value,promptCovered()]") == ['A half-written line', False]


def test_find_does_not_take_the_keys_when_the_reader_closes_over_an_ended_conversation(others):
    js, wait, client = others()
    js("wide().click()")
    wait("hits().length===10")
    js("hits()[7].click()")
    wait("Boolean(over()?.querySelector('.conversation-find-landed'))")
    js("window.took=0;const focus=HTMLInputElement.prototype.focus;HTMLInputElement.prototype.focus=function(...o){took+=Boolean(this.closest('.conversation-find'));focus.apply(this,o)};promptInput.focus();conversationView.close()")
    assert js("[Boolean(over()),took]") == [False, 0]


def test_covered_draft_blocks_attachments(others):
    js, wait, _ = others()
    js("wide().click()")
    wait("hits().length===10")
    js("hits()[7].click()")
    wait("promptCovered()")
    js("""const dt=new DataTransfer();dt.items.add(new File(['data'],'drop.png',{type:'image/png'}));
      promptInput.dispatchEvent(new DragEvent('drop',{bubbles:true,dataTransfer:dt}));
      promptFiles.addPaths(['/tmp/native.png']);
      dt.items.clear();dt.items.add(new File(['data'],'paste.png',{type:'image/png'}));
      promptInput.dispatchEvent(new ClipboardEvent('paste',{clipboardData:dt}))""")
    assert js("promptFiles.entries.map(e=>e.name)") == []
    js("shownBox().querySelector('.conversation-find-close').click()")
    wait("!promptCovered()")
    js("promptFiles.addPaths(['/tmp/native.png'])")
    assert js("promptFiles.entries.length") == 1


def test_covered_actions_are_not_clickable(others):
    from test_pdf_player import press
    js, wait, client = others()
    js("wide().click()")
    wait("hits().length===10")
    js("hits()[7].click()")
    wait("promptCovered()")
    js("""window.clicked=[];window.bars=['#promptUnconfirmed','#sendGuard','#promptSteerFallback',
      '.conversation-reply-reference','.reader-approval'].map(s=>document.querySelector(s));
      bars.forEach(b=>b.addEventListener('click',e=>{e.stopImmediatePropagation();clicked.push(b.className)},true))""")
    for i in range(5):
        js(f"window.bar=bars[{i}];bar.hidden=false;bar.style.setProperty('display','flex','important')")
        press(js, client, "bar.querySelector('button:not([hidden])')")
        js("bar.style.removeProperty('display');bar.hidden=true")
    assert js("clicked") == []
    assert js("bars.every(b=>getComputedStyle(b).visibility==='hidden')")


def test_paste_already_started_stays_in_original_draft(others):
    js, wait, _ = others()
    js("""packets.length=0;promptFiles.paste(()=>new Promise(done=>window.finishPaste=done));wide().click()""")
    wait("hits().length===10")
    js("hits()[7].click()")
    wait("promptCovered()")
    js("finishPaste({paths:['/tmp/before.png']})")
    wait("!promptFiles.pending")
    assert js("!over().querySelector('.prompt-file') && !packets.some(p=>p.type==='submit-prompt')")
    js("shownBox().querySelector('.conversation-find-close').click()")
    wait("!promptCovered()")
    assert js("promptFiles.entries.map(e=>e.name)") == ["before.png"]
