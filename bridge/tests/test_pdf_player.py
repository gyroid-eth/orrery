"""Reading a PDF aloud: the playback bar, synthesis ahead, the marker and starting part-way.

The page view and the timeline are the real ones; the voice is a stand-in that makes
four seconds of silence for every line of the page.
"""
import base64
import io
import json
import wave

import pytest

from test_conversation_pdf_edit import EDITOR, PAGES, page_text, pdf_edit
from test_conversation_review_regressions import cockpit

PLAY = "document.querySelector('.conversation-preview-pdf-speech')"
BAR = "document.querySelector('.conversation-pdf-player')"
KEY = "document.querySelector('.conversation-pdf-player [aria-label=\"{}\"]')"
PAGE = "document.querySelector('.conversation-pdf-player-range').getAttribute('aria-valuetext')"
STATUS = "document.querySelector('.conversation-pdf-player-status').textContent"
MARKS = "[...document.querySelectorAll('.conversation-pdf-region-spoken')]"

FAKE_VOICE = r"""(()=>{
  const voice=window.voice={opens:[],said:[],nexts:0,flying:0,most:0,talking:false,output:'1.0',missing:false,
    mute:null,players:[],delay:5};
  const wav=seconds=>{
    const data=seconds*48000,view=new DataView(new ArrayBuffer(44+data));
    const tag=(at,text)=>[...text].forEach((c,i)=>view.setUint8(at+i,c.charCodeAt(0)));
    tag(0,'RIFF');view.setUint32(4,data+36,true);tag(8,'WAVEfmt ');view.setUint32(16,16,true);view.setUint16(20,1,true);
    view.setUint16(22,1,true);view.setUint32(24,24000,true);view.setUint32(28,48000,true);view.setUint16(32,2,true);
    view.setUint16(34,16,true);tag(36,'data');view.setUint32(40,data,true);return view.buffer;
  };
  const clip=wav(4),pause=ms=>new Promise(resolve=>setTimeout(resolve,ms));
  const source=OrreryConversationSource.Source.prototype,pages=source.pathRequest;
  source.pathRequest=async(path,body,...rest)=>{
    if(body.pdf_speech)throw Error('Use the lines on screen');
    if(body.pdf_version){
      voice.asked=body;
      voice.fullPage=true;
      if(voice.version&&body.pdf_version!==voice.version)return {ok:false};
    }
    return pages(path,body,...rest);
  };
  const prior=window.fetch,no=(error,status=409)=>Response.json({error},{status});
  window.fetch=async(input,options)=>{
    if(String(input).startsWith('/voice/pdf/watch')){
      const output=new URL(input,location).searchParams.get('now');
      for(;;){
        if(voice.down){voice.lost=(voice.lost||0)+1;throw TypeError('Failed to fetch');}
        if(voice.deaf>0){voice.deaf--;return no('watch_failed',503);}
        const stop=voice.talking?'conversation':output&&output!==voice.output?'output':null;
        if(stop||output===null||voice.output!==output)return Response.json({stop,output:voice.output});
        await pause(20);options.signal.throwIfAborted();
      }
    }
    if(input==='/voice/pdf/split'){
      const {text,runs:[[a,n]]}=JSON.parse(options.body);
      if(/[\t\r]/.test(text)||[...text].filter(c=>c!==' '&&c!=='\n').length!==n)throw Error('Bad runs');
      const page=text.match(/(\d+)頁の本文。/u);
      if(voice.fullPage&&page){
        voice.fullPage=false;
        voice.opens.push(a?[+page[1],a]:[+page[1]]);
        let at=a;
        return Response.json({clips:text.split(/\n+/).map(line=>{
          const from=at;at+=[...line].length;
          return {text:line,spans:[[from,at]]};
        })});
      }
      return Response.json({clips:[{text,spans:[[a,a+n]]}]});
    }
    if(input!=='/voice/pdf/say')return prior(input,options);
    const {text}=JSON.parse(options.body);
    if(voice.talking)return no('voice_in_use');
    if(voice.missing)return no('speech_missing');
    voice.most=Math.max(voice.most,++voice.flying);
    try{await pause(voice.delay);options.signal.throwIfAborted();}finally{voice.flying--;}
    if(text===voice.mute)return no('speech_failed',502);
    voice.nexts++;voice.said.push(text);
    return new Response(voice.sounds?.[voice.nexts%2]??clip,{headers:{'Content-Type':'audio/wav'}});
  };
  const speech=OrreryPdfSpeech,Sound=window.Audio;
  window.OrreryPdfSpeech={...speech,makePlayer(options){
    window.Audio=function(){return voice.audio=new Sound();};
    try{const player=speech.makePlayer(options);voice.players.push(player);return player;}finally{window.Audio=Sound;}
  }};
})()"""


def press(js, client, expression):
    """A real click, so that the browser lets the audio play."""
    if js(f"!!{expression}?.closest('.reading-actions:not(:popover-open)')"):
        press(js, client, KEY.format('More playback controls'))
    x, y = js(f"(()=>{{const r={expression}.getBoundingClientRect();return [r.left+r.width/2,r.top+r.height/2]}})()")
    press_at(client, x, y)
    return x, y


def press_at(client, x, y):
    for kind, held in (('mousePressed', 1), ('mouseReleased', 0)):
        client.call('Input.dispatchMouseEvent', type=kind, x=x, y=y, clickCount=1, button='left', buttons=held)


def voiced(js, wait):
    js(FAKE_VOICE)
    js("document.querySelector('.conversation-preview-close').click();document.querySelector('.conversation-files .conversation-file').click()")
    wait(f"{PLAY}!==null")


def start(js, wait, client):
    press(js, client, PLAY)
    wait("window.voice.audio&&!voice.audio.paused&&voice.audio.currentTime>0")
    wait(f"{MARKS}.length===1")


def line(page, number):
    return page_text(page)[number]


def test_pdfkit_display_order_is_not_speech_order(pdf_edit):
    js, wait, client, *_ = pdf_edit
    js("""for(const page of editPages) page.lines=page.lines.slice(0,3).reverse();
        window.IntersectionObserver=class {observe(){} unobserve(){} disconnect(){}}""")
    voiced(js, wait)
    start(js, wait, client)
    wait('voice.said.length>=9')
    assert js('voice.said') == [item['text'] for page in (1,2,3) for item in page_text(page)[:3]]
    assert js("edit.requests.every(r=>!r.pdf_speech)")


@pytest.mark.parametrize('pieces,width', [(2001, 1), (100, 321)])
def test_large_pdfkit_page_uses_native_offsets(pdf_edit, pieces, width):
    js, wait, client, *_ = pdf_edit
    js(f"""editPages[0].lines=Array.from({{length:{pieces}}},(_,i)=>({{
       text:'A'.repeat({width}),start:i*{width},x:Array.from({{length:{width}}},(_,k)=>500+k*10),
       box:[500,500,3800,700]}}));""")
    voiced(js, wait)
    js("""(()=>{const source=OrreryConversationSource.Source.prototype,prior=source.pathRequest;
      source.pathRequest=async(path,data,...args)=>{
        if(!data.pdf_speech)return prior(path,data,...args);
        voice.native=data.pdf_speech;
        return {pdf_version:'c'.repeat(64),pages:3,clips:[{text:'Native.',spans:[[0,1]]}]};
      }})()""")
    start(js, wait, client)
    assert js('voice.native===1 && voice.said[0]==="Native."')
    wait('voice.opens.some(([page])=>page===2)')


def test_pdfkit_line_reply_overflow_keeps_reading_later_pages(pdf_edit):
    js, wait, client, *_ = pdf_edit
    js("editPages[0].pages=null;editPages[0].lines=[]")
    voiced(js, wait)
    js("""(()=>{const source=OrreryConversationSource.Source.prototype,prior=source.pathRequest;
      source.pathRequest=async(path,data,...args)=>{
        if(!data.pdf_speech)return prior(path,data,...args);
        return {pdf_version:'c'.repeat(64),pages:3,clips:[{text:'Page '+data.pdf_speech,spans:[[0,1]]}]};
      }})()""")
    press(js, client, PLAY)
    wait(f"voice.said.length===3||{STATUS}.includes('No readable text')")
    assert js("voice.said") == ['Page 1', 'Page 2', 'Page 3']


def test_voice_change_resume_and_network_loss(pdf_edit):
    js, wait, client, *_ = pdf_edit
    voiced(js, wait)
    js("""(()=>{
      const prior=fetch;window.fetch=async(url,opt)=>{
        if(voice.down&&String(url).startsWith('/voice/pdf/'))throw TypeError('Failed to fetch');
        if(url==='/voice/pdf/voices')return Response.json({ja:['Curie'],en:['Curie']});
        if(url==='/voice/pdf/say')voice.request=JSON.parse(opt.body);
        return prior(url,opt);
      };
    })()""")
    start(js, wait, client)
    press(js, client, KEY.format('Next sentence'))
    wait("voice.players[0].state().heard?.from>0")
    offset = js("voice.players[0].state().heard.from")
    press(js, client, BAR + ".querySelector('.reading-voice')")
    choice = BAR + ".querySelector('[data-name=Curie]')"
    wait(f"{choice}?.offsetWidth>0")
    assert js(f"{BAR}.querySelector('.reading-languages').offsetHeight") == 0
    js("voice.start=performance.now();voice.audio.addEventListener('playing',()=>voice.ms=performance.now()-voice.start,{once:true})")
    press(js, client, choice)
    wait("voice.request.voice==='Curie'&&voice.ms>0&&voice.players[0].state().heard")
    assert js(f"{BAR}.querySelector('.reading-languages').textContent") == ''
    print('voice switch ms', js('voice.ms'))
    assert js('voice.players[0].state().heard.from') == offset
    press(js, client, KEY.format('Close reading'))
    start(js, wait, client)
    wait("voice.players[1]?.state().remaining>=59")
    assert js("voice.players[1].state().heard.from") == offset
    print('buffer seconds', js("voice.players[1].state().remaining"))
    js("voice.down=true;voice.p=voice.players[1];voice.p.seekBy(voice.p.state().remaining-.5)")
    wait(f"{STATUS}.includes('connection')")
    end = js('voice.p.state().last.to')
    press(js, client, KEY.format('Back 10 seconds'))
    wait("voice.p.state().remaining>8")
    press(js, client, KEY.format('Pause'))
    js("voice.p.setRate(1.5)")
    assert js("voice.p.state().paused&&voice.p.state().rate===1.5")
    press(js, client, PLAY_KEY)
    js("voice.p.seekBy(voice.p.state().remaining-.25)")
    wait('voice.p.state().waiting')
    js("voice.down=false")
    wait(f"!voice.audio.paused&&voice.p.state().heard.from>={end}")
    assert js('voice.p.state().heard.from') == js(f"editPages[0].lines.find(l=>l.start>={end}).start")
    press(js, client, KEY.format('Start over'))
    wait('voice.p.state().heard?.from===0')


def marked_line(js):
    """The line of page 1 under the marker."""
    return js(f"""(() => {{
      const mark={MARKS}[0],page=mark.closest('.conversation-pdf-region-surface');
      const r=mark.getBoundingClientRect(),p=page.getBoundingClientRect();
      const x=(r.left-p.left)/p.width*10000,y=(r.top-p.top)/p.height*10000;
      return editPages[page.dataset.page-1].lines.findIndex(l=>Math.abs(l.box[1]-y)<60&&Math.abs(l.box[0]-x)<60);
    }})()""")


def test_the_speaker_opens_the_pages_with_one_bar_and_reads_ahead_about_a_minute(pdf_edit):
    js, wait, client, drag, at = pdf_edit
    voiced(js, wait)
    labels = js("[...document.querySelectorAll('.conversation-preview-head .oc-tray > button')].map(b=>b.getAttribute('aria-label'))")
    assert labels == ['Reply with reference', 'Full screen PDF', 'Add notes', 'Reveal in file manager', 'Read aloud', 'Close preview']
    assert js(f"{PLAY}.querySelector('svg path').getAttribute('d').includes('M19 5q7 7')")
    assert js(f"{BAR}.hidden") and js("document.querySelector('.conversation-pdf-edit').hidden")
    saved = "getComputedStyle(document.querySelector('.conversation-preview-current-pdf')).display"
    assert js(saved) != 'none'
    start(js, wait, client)
    assert js(f"{PLAY}.getAttribute('aria-label')==='Stop reading'&&!!{PLAY}.querySelector('svg rect')")
    assert js(saved) == 'none'
    assert js("!document.querySelector('.conversation-pdf-edit').hidden") and not js(f"{BAR}.hidden")
    notes = "document.querySelector('.conversation-preview-add-pdf-note')"
    assert js(f"[{PLAY}.getAttribute('aria-pressed'),{notes}.getAttribute('aria-pressed')]") == ['true', 'false']
    assert js(f"[...{BAR}.querySelectorAll(':scope > button:not([hidden])')].map(b=>b.getAttribute('aria-label'))") == \
        ['Reading voice · Default', 'Pause', 'More playback controls']
    assert js(f"[...{BAR}.querySelectorAll('.reading-steps button')].map(b=>b.getAttribute('aria-label'))") == \
        ['Start over', 'Previous sentence', 'Back 10 seconds', 'Forward 10 seconds', 'Next sentence', 'Close reading']
    assert js(PAGE) == 'Page 1 of 3' and js('voice.opens') == [[1]]
    assert marked_line(js) == 0
    # Sentences go on being made without waiting for playback, to about a minute ahead.
    wait('voice.nexts>=15')
    wait("new Promise(r=>setTimeout(()=>r(true),300))")
    # Four seconds a line: one more is made each time four seconds have been heard.
    assert js('voice.nexts') <= 19 and 56 <= js('voice.players[0].state().remaining') <= 64
    assert js("document.querySelectorAll('.conversation-pdf-player-made > span').length") >= 15
    js(f"{KEY.format('Close reading')}.click()")
    assert js(f"{BAR}.hidden") and js(f"{MARKS}.length") == 0 and js("voice.audio.getAttribute('src')") is None
    assert js(f"{PLAY}.getAttribute('aria-pressed')") == 'false'
    # The pages it opened close with it; pressing Add notes while reading ends it and keeps them.
    assert js(f"document.querySelector('.conversation-pdf-edit').hidden&&{notes}.getAttribute('aria-pressed')") == 'false'
    assert js(saved) != 'none'
    press(js, client, PLAY)
    wait(f"!{BAR}.hidden")
    js(f"{notes}.click()")
    assert js(f"{BAR}.hidden&&!document.querySelector('.conversation-pdf-edit').hidden")
    assert js(f"{notes}.getAttribute('aria-pressed')") == 'true'


LAYOUT = """(()=>{const box=e=>{const r=e.getBoundingClientRect();return [r.left,r.width].map(Math.round)};
  return Object.fromEntries([['roster','.grid > .col.roster'],['orrery','#orrery'],['mail','.grid > .col.mail'],
    ['thread','.conversation-thread'],['pdf','.conversation-preview']]
    .map(([name,at])=>[name,box(document.querySelector(at))]))})()"""
SHOWN = "!document.querySelector('.conversation-pdf-edit').hidden"
NOTES_KEY = "document.querySelector('.conversation-preview-add-pdf-note')"
def test_the_pencil_and_reading_hide_the_list_and_the_diagram_until_closed(pdf_edit):
    js, wait, client, drag, at = pdf_edit
    client.call('Emulation.setDeviceMetricsOverride', width=1440, height=900, deviceScaleFactor=1, mobile=False)
    voiced(js, wait)
    # The diagram is drawn again a moment after the window changes size.
    wait("Math.round(document.querySelector('#orrery').getBoundingClientRect().width)===document.querySelector('#miniGraphViewport').clientWidth")
    before = js(LAYOUT)
    assert before['roster'][1] > 0 and before['mail'][1] > 0
    js(f"{NOTES_KEY}.click()")
    wide = js(LAYOUT)
    # The conversation stands beside the PDF, which keeps two-thirds of the window.
    assert js(SHOWN) and wide['roster'][1] == wide['mail'][1] == 0
    assert wide['thread'][0] >= sum(wide['pdf']) - 1 and 1.8 < wide['pdf'][1] / wide['thread'][1] < 2.2
    js(f"{NOTES_KEY}.click()")
    assert not js(SHOWN) and js(LAYOUT) == before
    start(js, wait, client)
    assert js(LAYOUT) == wide
    js(f"{KEY.format('Close reading')}.click()")
    assert not js(SHOWN) and js(LAYOUT) == before
    # Pages opened for notes before reading stay open for notes.
    js(f"{NOTES_KEY}.click()")
    start(js, wait, client)
    js(f"{KEY.format('Close reading')}.click()")
    assert js(SHOWN) and js(LAYOUT) == wide and js(f"{NOTES_KEY}.getAttribute('aria-pressed')") == 'true'


def test_a_note_written_while_reading_keeps_its_page_open(pdf_edit):
    js, wait, client, drag, at = pdf_edit
    voiced(js, wait)
    before = js(LAYOUT)
    start(js, wait, client)
    drag(1, (800, 1700), (4700, 1700))
    wait(f"!{EDITOR}.hidden")
    js(f"(()=>{{const t={EDITOR}.querySelector('textarea');t.value='Unfinished';t.dispatchEvent(new Event('input',{{bubbles:true}}));}})()")
    js(f"{KEY.format('Close reading')}.click()")
    assert js(f"[{BAR}.hidden,{SHOWN},{EDITOR}.hidden,{EDITOR}.querySelector('textarea').value]") == [True, True, False, 'Unfinished']
    js(f"{NOTES_KEY}.click()")
    assert not js(SHOWN) and js(LAYOUT) == before


def test_voice_comment_started_while_reading_keeps_its_page_open(pdf_edit):
    js, wait, client, drag, at = pdf_edit
    voiced(js, wait)
    start(js, wait, client)
    drag(1, (800, 1700), (4700, 1700))
    wait(f"!{EDITOR}.hidden")
    # Simulate active voice input on an empty comment box (no text, no attachments).
    js(f"{EDITOR}.setAttribute('data-comment-voice','')")
    js(f"{KEY.format('Close reading')}.click()")
    assert js(f"[{BAR}.hidden,{SHOWN},{EDITOR}.hidden]") == [True, True, False]


def test_read_aloud_skips_pdf_say_while_voice_input_is_active(pdf_edit):
    js, wait, client, drag, at = pdf_edit
    voiced(js, wait)
    js("""(() => {
      window.__sayCalls = 0;
      const prior = window.fetch;
      window.fetch = (input, options) => {
        const url = new URL(typeof input === 'string' ? input : input.url, location.href);
        if (url.pathname === '/voice/pdf/say') window.__sayCalls++;
        return prior(input, options);
      };
      window.__origVoice = window.OrreryVoiceInput;
      window.OrreryVoiceInput = { busyReason: () => 'Voice comments are unavailable while dictation is active.' };
    })()""")
    js(f"{PLAY}.click()")
    assert js(f"{BAR}.hidden") is True
    assert js("window.__sayCalls") == 0
    js("window.OrreryVoiceInput = window.__origVoice;")


def test_narrow_playback_menu_keeps_pause_and_page_tools_available(pdf_edit):
    js, wait, client, *_ = pdf_edit
    voiced(js, wait)
    js("document.querySelector('.conversation-preview-pdf').style.maxWidth='375px'")
    start(js, wait, client)
    press(js, client, KEY.format('More playback controls'))
    menu = "document.querySelector('.reading-actions:popover-open')"
    wait(f"{menu}?.style.bottom")
    switch = f"{menu}.querySelector('[role=switch]')"
    js("window.beforeSwitch=voice.audio.src")
    for _ in range(2):
        before = js(f"{switch}.checked")
        press(js, client, switch)
        wait(f"{switch}.checked!=={str(before).lower()}")
        assert js("voice.audio.src===beforeSwitch&&!voice.audio.paused")
    for action in ('Next sentence', 'Previous sentence', 'Pause'):
        press(js, client, KEY.format(action))
        assert js(f"!!{menu}")
    wait('voice.audio.paused')
    assert js("""(() => {
      const box = s => document.querySelector(s).getBoundingClientRect();
      const actions = box('.reading-actions'), tools = box('.conversation-pdf-region-float');
      return actions.bottom <= tools.top && tools.bottom <= box('.conversation-pdf-player').top &&
          box('.conversation-pdf-region-spoken').bottom <= actions.top;
    })()""")
    press(js, client, KEY.format('More playback controls'))
    assert not js(f"!!{menu}")


def test_pause_and_resume_at_the_same_point(pdf_edit):
    js, wait, client, *_ = pdf_edit
    client.call('Emulation.setDeviceMetricsOverride', width=1280, height=575, deviceScaleFactor=1, mobile=False)
    voiced(js, wait)
    start(js, wait, client)
    wait(f"{STATUS}===''")
    point = press(js, client, KEY.format('Pause'))
    wait(f"voice.audio.paused && {STATUS}==='Paused.'")
    held = js("voice.audio.currentTime")
    assert js(f"document.elementFromPoint({point[0]}, {point[1]}).closest('button')==={KEY.format('Play')}")
    press_at(client, *point)
    wait(f"!voice.audio.paused && voice.audio.currentTime>{held}")


def test_pause_speed_skips_and_sentence_keys_move_in_the_audio_itself(pdf_edit):
    js, wait, client, drag, at = pdf_edit
    voiced(js, wait)
    start(js, wait, client)
    wait('voice.nexts>=15')
    state = "voice.players[0].state()"
    js(f"{KEY.format('Pause')}.click()")
    held = js('voice.audio.currentTime')
    assert js('voice.audio.paused') and js(STATUS) == 'Paused.'
    js(f"{KEY.format('Play')}.click()")
    wait('!voice.audio.paused')
    assert js('voice.audio.currentTime') >= held
    js(f"{KEY.format('Pause')}.click()")
    # A speed changes at once and keeps the pitch.
    dial = "document.querySelector('.conversation-pdf-player-speed input')"
    word = "document.querySelector('.conversation-pdf-player-speed .effort-compact-word').textContent"
    assert js(f"[{dial}.getAttribute('aria-label'),{dial}.max,{word}]") == ['Reading speed', '9', '1×']
    js(f"{dial}.value=6;{dial}.dispatchEvent(new Event('input'))")
    assert js('[voice.audio.playbackRate,voice.audio.preservesPitch]') == [2, True] and js(word) == '2×'
    # Ten seconds of the recording, whatever the speed: two and a half lines on.
    before = js(f"{state}.time")
    js(f"{KEY.format('Forward 10 seconds')}.click()")
    wait(f"{state}.clip?.from==={line(1, int((before + 10) // 4))['start']}")
    assert abs(js('voice.audio.currentTime') - (before + 10) % 4) < 0.5
    js(f"{KEY.format('Back 10 seconds')}.click()")
    wait(f"{state}.clip?.from==={line(1, 0)['start']}")
    for name, number in (('Next sentence', 1), ('Next sentence', 2), ('Previous sentence', 1)):
        js(f"{KEY.format(name)}.click()")
        wait(f"{state}.clip?.from==={line(1, number)['start']}")
        wait(f"{MARKS}.length===1")
        assert marked_line(js) == number
    assert js('voice.audio.playbackRate') == 2 and js('voice.opens') == [[1]]
    # The last speed is kept for the next reading; reset returns to 1×.
    js(f"{KEY.format('Close reading')}.click()")
    press(js, client, PLAY)
    wait('voice.players.length===2&&!voice.audio.paused&&voice.audio.currentTime>0')
    assert js('voice.audio.playbackRate') == 2
    js(f"{KEY.format('Reset speed to 1×')}.click()")
    assert js('voice.audio.playbackRate') == 1 and js(word) == '1×'
    # Faster listening makes more ahead: a minute at the highest speed goes past this page.
    js(f"{dial}.value=9;{dial}.dispatchEvent(new Event('input'))")
    wait("voice.opens.some(item=>item[0]===2)")


def test_the_filled_keys_keep_a_visible_mark_on_the_light_theme(pdf_edit):
    js, wait, client, drag, at = pdf_edit
    js("OrreryColorTheme.setPreference('light')")
    wait("document.documentElement.dataset.colorTheme==='light'")
    voiced(js, wait)
    start(js, wait, client)
    drag(1, (800, 1300), (4700, 1300))
    wait(f"!{EDITOR}.hidden")
    contrast = """(e=>{const c=new OffscreenCanvas(1,1).getContext('2d'),s=getComputedStyle(e);
      const light=color=>{c.fillStyle=color;c.fillRect(0,0,1,1);const v=[...c.getImageData(0,0,1,1).data].slice(0,3)
        .map(x=>(x/=255)<=.04045?x/12.92:((x+.055)/1.055)**2.4);return .2126*v[0]+.7152*v[1]+.0722*v[2];};
      const [a,b]=[light(s.backgroundColor),light(s.color)].sort((x,y)=>y-x);return Math.round((a+.05)/(b+.05)*100)/100})"""
    keys = {'pause': "document.querySelector('.conversation-pdf-player-toggle')",
            'add note': EDITOR + ".querySelector('.conversation-pdf-region-add')"}
    seen = {}
    for name, key in keys.items():
        for state in ('resting', 'pointed'):
            x, y = js(f"(()=>{{const r={key}.getBoundingClientRect();return [r.left+r.width/2,r.top+r.height/2]}})()") \
                if state == 'pointed' else (2, 2)
            client.call('Input.dispatchMouseEvent', type='mouseMoved', x=x, y=y, button='none')
            wait("new Promise(r=>setTimeout(()=>r(true),350))")
            assert js(key + ".matches(':hover')") == (state == 'pointed')
            seen[name, state] = js(f"{contrast}({key})")
    print('CONTRAST', seen)
    assert min(seen.values()) >= 4.5, seen


def test_the_seek_bar_plays_what_is_made_and_makes_the_rest_from_there(pdf_edit):
    js, wait, client, drag, at = pdf_edit
    voiced(js, wait)
    start(js, wait, client)
    wait('voice.nexts>=15')
    seek = ("{{const r=document.querySelector('.conversation-pdf-player-range');r.value='{}';"
            "r.dispatchEvent(new Event('input'));r.dispatchEvent(new Event('change'));}}")
    state = "voice.players[0].state()"
    # A tenth of the document is inside the sentences already made on page 1.
    js(seek.format(100))
    wait(f"{state}.clip?.from>0")
    assert js('voice.opens') == [[1]] and js(f"{state}.clip?.page") == 1
    # Half way is on page 2, not made yet: it is opened at that sentence.
    js(seek.format(500))
    wait('voice.opens.length===2')
    page, offset = js('voice.opens[1]')
    wanted = next(item for item in page_text(2) if item['start'] == offset)
    # Page one alone may already have produced more than twenty sounds.
    wait(f"voice.said.includes({json.dumps(wanted['text'])})")
    assert page == 2 and wanted['text'] in js('voice.said')
    wait(f"{PAGE}==='Page 2 of 3'&&{MARKS}.length===1&&{MARKS}[0].closest('[data-page=\"2\"]')!==null")
    # What was made on page 1 is kept.
    opened = js('voice.opens.length')
    js(seek.format(0))
    wait(f"{state}.clip?.page===1&&{state}.clip?.from===0")
    assert js('voice.opens.length') >= opened and not any(item == [1] for item in js('voice.opens')[1:])


def test_reading_turns_the_pages_to_the_end_and_follows_until_scrolled_by_hand(pdf_edit):
    js, wait, client, drag, at = pdf_edit
    voiced(js, wait)
    start(js, wait, client)
    scroller = "document.querySelector('.conversation-pdf-region-scroll')"
    follow = "document.querySelector('.conversation-pdf-player-follow')"
    visible = f"""(()=>{{const m={MARKS}[0].getBoundingClientRect(),s={scroller}.getBoundingClientRect();
      return m.height>0&&m.top>=s.top&&m.bottom<=s.bottom}})()"""
    assert js(f"{follow}.hidden")
    wait('voice.nexts>=15')
    for _ in range(12):
        js(f"{KEY.format('Next sentence')}.click()")
    # The mark of the sentence before stays until the next one plays.
    wait(f"{scroller}.scrollTop>100&&{MARKS}.length===1&&{visible}")
    client.call('Input.dispatchMouseEvent', type='mouseWheel', deltaX=0, deltaY=-2000,
                x=js(f"{scroller}.getBoundingClientRect().left+40"), y=js(f"{scroller}.getBoundingClientRect().top+40"))
    wait(f"!{follow}.hidden")
    # A synthetic wheel sent right after the marker's own scroll may move only a
    # little: once it has settled, the rest of the way is scrolled directly.
    wait("new Promise(r=>setTimeout(()=>r(true),400))")
    js(f"{scroller}.scrollTop=0")
    wait(f"{scroller}.scrollTop===0")
    js(f"{KEY.format('Next sentence')}.click()")
    wait(f"{MARKS}.length===1")
    assert js(f"{scroller}.scrollTop") == 0
    js(f"{follow}.click()")
    wait(visible)
    assert js(f"{follow}.hidden")
    # Each skip past the end waits for the next sentences, through all the pages.
    for _ in range(80):
        if js(STATUS) == 'Reading complete.':
            break
        js("voice.players[0].seekBy(60)")
        wait("new Promise(r=>setTimeout(()=>r(true),60))")
    wait(f"{STATUS}==='Reading complete.'")
    assert js('voice.opens') == [[1], [2], [3]] and js(PAGE) == f'Page {PAGES} of {PAGES}'


def test_reading_starts_from_a_click_or_a_selection_and_notes_work_as_before(pdf_edit):
    js, wait, client, drag, at = pdf_edit
    voiced(js, wait)
    start(js, wait, client)
    state = "voice.players[0].state()"
    wait('voice.nexts>=15')
    # A click on the right column, not yet made, reads that sentence.
    right = line(1, 22)
    x, y = at(1, 6000, 800 + 2 * 400 + 100)
    for kind, held in (('mousePressed', 1), ('mouseReleased', 0)):
        client.call('Input.dispatchMouseEvent', type=kind, x=x, y=y, clickCount=1, button='left', buttons=held)
    wait('voice.opens.length===2')
    assert js('voice.opens[1]') == [1, right['start']]
    wait(f"{state}.clip?.from==={right['start']}")
    # Dragging still makes a note, and offers to read from the selection.
    drag(1, (800, 900), (4700, 900))
    wait(f"!{EDITOR}.hidden")
    assert js(f"!{EDITOR}.querySelector('.conversation-pdf-region-read').hidden") and js('voice.opens.length') == 2
    js(f"{EDITOR}.querySelector('textarea').value='直す';{EDITOR}.querySelector('.conversation-pdf-region-add').click()")
    wait("document.querySelectorAll('.pin-line').length===1")
    drag(1, (800, 1300), (4700, 1300))
    wait(f"!{EDITOR}.hidden")
    js(f"{EDITOR}.querySelector('.conversation-pdf-region-read').click()")
    wait(f"!{EDITOR}.hidden&&{state}.clip?.from==={line(1, 1)['start']}")


def test_closing_the_preview_ends_the_reading_and_its_audio(pdf_edit):
    js, wait, client, drag, at = pdf_edit
    voiced(js, wait)
    start(js, wait, client)
    js("voice.delay=2000")
    js("document.querySelector('.conversation-preview-close').click()")
    wait("voice.audio.getAttribute('src')===null&&voice.audio.paused")
    made = js('voice.nexts')
    wait("new Promise(r=>setTimeout(()=>r(true),2200))")
    assert js('voice.nexts') == made


def test_sentences_already_made_play_as_one_sound_without_changing_the_source(pdf_edit):
    js, wait, client, drag, at = pdf_edit
    voiced(js, wait)
    start(js, wait, client)
    wait('voice.nexts>=15')
    state = "voice.players[0].state()"
    js(f"{KEY.format('Next sentence')}.click()")
    wait(f"{state}.heard?.spans[0][0]==={line(1, 1)['start']}")
    source = js('voice.audio.src')
    # Ten seconds of listening are joined: three sentences of four seconds.
    wait('voice.audio.duration===12')
    js('voice.audio.currentTime=8.5')
    wait(f"{state}.heard.spans[0][0]==={line(1, 3)['start']}&&{MARKS}.length===1")
    # The marker is repainted at the next tick of the audio.
    third = line(1, 3)['box']
    wait(f"Math.abs(parseFloat({MARKS}[0]?.style.top)-{third[1] / 100})<0.1")
    assert js('voice.audio.src') == source and marked_line(js) == 3


SEEK = ("{{const r=document.querySelector('.conversation-pdf-player-range');r.value='{}';"
        "r.dispatchEvent(new Event('input'));r.dispatchEvent(new Event('change'));}}")


def test_a_seek_that_answers_late_does_not_override_the_one_after_it(pdf_edit):
    js, wait, client, drag, at = pdf_edit
    js("""(()=>{const proto=OrreryConversationSource.Source.prototype,prior=proto.pathRequest;
      proto.pathRequest=async(path,body,...rest)=>{
        if(body.pdf_page===3)await new Promise(resolve=>setTimeout(resolve,700));
        return prior(path,body,...rest);};})()""")
    voiced(js, wait)
    start(js, wait, client)
    wait('voice.nexts>=15')
    js(SEEK.format(900))
    js(SEEK.format(50))
    wait("new Promise(r=>setTimeout(()=>r(true),1200))")
    assert js('voice.players[0].state().clip.page') == 1 and js(PAGE) == 'Page 1 of 3'
    assert not any(item[0] == 3 for item in js('voice.opens'))


def test_seeking_past_the_last_text_ends_there_and_can_be_played_again(pdf_edit):
    js, wait, client, drag, at = pdf_edit
    js("editPages[2].lines=[]")
    voiced(js, wait)
    start(js, wait, client)
    wait('voice.nexts>=15')
    js(SEEK.format(1000))
    wait(f"{STATUS}.startsWith('Reading complete.')")
    assert js(PAGE) == 'Page 3 of 3' and js(f"{MARKS}.length") == 0
    press(js, client, KEY.format('Play'))
    wait(f"!voice.audio.paused&&voice.players[0].state().clip?.page===1&&{MARKS}.length===1")
    assert marked_line(js) == 0


TYPE = EDITOR + ".querySelector('textarea')"


def write_note(js, wait, drag, comment):
    drag(1, (800, 1300), (4700, 1300))
    wait(f"!{EDITOR}.hidden")
    js(f"{TYPE}.value='{comment}';{TYPE}.dispatchEvent(new Event('input',{{bubbles:true}}))")


def test_read_from_here_keeps_the_note_being_written(pdf_edit):
    js, wait, client, drag, at = pdf_edit
    voiced(js, wait)
    start(js, wait, client)
    wait('voice.nexts>=15')
    write_note(js, wait, drag, '未保存のメモ')
    assert js(EDITOR + ".querySelector('.conversation-pdf-region-read svg').isEqualNode("
              + EDITOR + ".querySelector('.conversation-read-selection svg'))")
    press(js, client, EDITOR + ".querySelector('.conversation-pdf-region-read')")
    wait(f"voice.players[0].state().clip?.from==={line(1, 1)['start']}")
    assert js(f"[{EDITOR}.hidden,{TYPE}.value]") == [False, '未保存のメモ']
    assert js("document.querySelectorAll('.conversation-pdf-region-highlight').length") >= 1


SOUNDING = '!voice.audio.paused'
PLAY_KEY = KEY.format('Play')


def silent(js, wait, message):
    """Paused with that message, and still so a while later."""
    wait(f"voice.audio.paused&&{STATUS}==={message!r}")
    wait("new Promise(r=>setTimeout(()=>r(true),600))")
    assert js(f"[voice.audio.paused,{STATUS}]") == [True, message]


def test_reading_goes_on_behind_another_window_and_ends_with_the_reader(pdf_edit):
    js, wait, client, drag, at = pdf_edit
    voiced(js, wait)
    start(js, wait, client)
    js("Object.defineProperty(document,'hidden',{configurable:true,value:true});document.dispatchEvent(new Event('visibilitychange'))")
    wait("new Promise(r=>setTimeout(()=>r(true),600))")
    assert js(SOUNDING) and not js(f"{BAR}.hidden")
    js("delete document.hidden;document.dispatchEvent(new Event('visibilitychange'))")
    assert js(SOUNDING)
    js('conversationView.close()')
    wait('voice.audio.paused')


def test_two_sentences_are_made_at_once_and_heard_in_order(pdf_edit):
    js, wait, client, drag, at = pdf_edit
    voiced(js, wait)
    start(js, wait, client)
    wait('voice.nexts>=15')
    assert js('voice.most') == 2
    made = js("voice.players[0].state().buffered.map(item=>[item.page,item.spans[0][0]])")
    assert made == [[1, item['start']] for item in page_text(1)[:len(made)]]


def test_the_sounds_of_both_voices_are_read_one_after_the_other(pdf_edit):
    """As the backend writes them; the two languages may differ in their rate."""
    js, wait, client, drag, at = pdf_edit
    voiced(js, wait)
    sounds = []
    for rate, seconds in ((24000, 2), (48000, 1)):
        with io.BytesIO() as file:
            with wave.open(file, 'wb') as wav:
                wav.setparams((1, 2, rate, 0, 'NONE', ''))
                wav.writeframesraw(bytes(2 * rate * seconds))
            sounds.append(base64.b64encode(file.getvalue()).decode())
    js(f"voice.sounds={json.dumps(sounds)}.map(text=>Uint8Array.from(atob(text),c=>c.charCodeAt(0)).buffer)")
    start(js, wait, client)
    wait('voice.nexts>=6')
    lengths = []
    for number in range(4):
        wait(f"voice.players[0].state().heard?.spans[0][0]==={line(1, number)['start']}")
        lengths.append(js("voice.players[0].state().clip.duration"))
        js(f"{KEY.format('Next sentence')}.click()")
    assert sorted(lengths) == [1, 1, 2, 2]


VOICE_INPUT = 'Paused for voice input. Stop it, then press play.'


def voice_picker(js):
    js("""(()=>{const prior=fetch;window.fetch=(url,opt)=>url==='/voice/pdf/voices'?
        Promise.resolve(Response.json({ja:['Curie'],en:['Curie']})):prior(url,opt)})()""")


def test_peer_disconnect_keeps_sound(pdf_edit):
    js, wait, client, *_ = pdf_edit
    js("""(()=>{
      for(const page of editPages)page.lines.splice(1);
      const api=OrreryPdfSpeech;
      window.OrreryPdfSpeech={...api,read:o=>api.read({...o,onNetwork:v=>{voice.offline=v;o.onNetwork(v)}})};
    })()""")
    voiced(js, wait)
    js("""(()=>{
      const p=OrreryConversationSource.Source.prototype,old=p.pathRequest;
      p.pathRequest=async(path,body,...args)=>{
        if(body.pdf_version&&voice.nexts&&!voice.online)throw Object.assign(Error('relay'),{code:'peer_relay_unavailable'});
        return old(path,body,...args);
      };
      const prior=fetch;
      window.fetch=(url,opt)=>url==='/voice/pdf/voices'?Promise.resolve(Response.json({})):prior(url,opt);
    })()""")
    press(js, client, PLAY)
    wait(f"voice.offline||{STATUS}.includes('saved again')||voice.audio&&!voice.audio.src")
    assert js("voice.offline&&voice.players[0].state().remaining>0")
    js("voice.online=true")
    wait("voice.nexts>=2&&!voice.offline")


def test_escape_closes_only_voice_menu(pdf_edit):
    js, wait, client, *_ = pdf_edit
    voiced(js, wait)
    voice_picker(js)
    start(js, wait, client)
    press(js, client, BAR + ".querySelector('.reading-voice')")
    wait("!!document.querySelector('.reading-menu:popover-open [data-name=Curie]')")
    js("document.querySelector('.reading-menu [data-name=Curie]').focus()")
    for kind in ('keyDown','keyUp'):
        client.call('Input.dispatchKeyEvent', type=kind, key='Escape', code='Escape', windowsVirtualKeyCode=27)
    wait("!document.querySelector('.reading-menu:popover-open')")
    assert js(f"{BAR}?.offsetWidth>0&&!voice.audio.paused")


def test_early_restart_keeps_bookmark(pdf_edit):
    js, wait, client, *_ = pdf_edit
    voiced(js, wait)
    js("""(()=>{const p=OrreryConversationSource.Source.prototype,old=p.pathRequest;
      p.pathRequest=async(...a)=>{
        if(a[1]?.pdf_version&&!voice.release)await new Promise(r=>voice.release=r);
        return old(...a);
      }})()""")
    press(js, client, PLAY)
    wait("!!voice.release")
    press(js, client, KEY.format('Start over'))
    js("voice.release()")
    wait('voice.players[0].state().heard')
    press(js, client, KEY.format('Next sentence'))
    # Polling state() itself moves the heard cursor ahead of the player event.
    wait("JSON.parse(localStorage.getItem('orrery.reading.places.v1')||'[]')[0]?.at>0")
    assert js('voice.players[0].state().heard?.from>0')


@pytest.mark.parametrize("reason", ["talking","output"])
def test_restart_does_not_bypass_pause(pdf_edit, reason):
    js, wait, client, *_ = pdf_edit
    voiced(js, wait)
    voice_picker(js)
    start(js, wait, client)
    if reason == 'talking':
        press(js, client, KEY.format('Pause'))
        js("voice.talking=true;voice.starts=0;voice.audio.addEventListener('play',()=>voice.starts++)")
        press(js, client, KEY.format('Start over'))
        silent(js, wait, VOICE_INPUT)
        assert js('voice.starts') == 0
    else:
        js("voice.output='2.0'")
        silent(js, wait, 'Paused because the sound output changed.')
        press(js, client, BAR + ".querySelector('.reading-voice')")
        wait("!!document.querySelector('.reading-menu:popover-open [data-name=Curie]')")
        press(js, client, BAR + ".querySelector('[data-name=Curie]')")
        wait("voice.players[0].state().clip")
        assert js("voice.audio.paused&&voice.players[0].state().paused")


def test_finished_voice_change_is_silent(pdf_edit):
    js, wait, client, *_ = pdf_edit
    js("editPages.splice(1);editPages[0].pages=1;editPages[0].lines.splice(1)")
    voiced(js, wait)
    voice_picker(js)
    start(js, wait, client)
    js('voice.players[0].step(1)')
    wait('voice.players[0].state().ended')
    press(js, client, BAR + ".querySelector('.reading-voice')")
    wait("!!document.querySelector('.reading-menu:popover-open [data-name=Curie]')")
    press(js, client, BAR + ".querySelector('[data-name=Curie]')")
    assert js("voice.audio.paused&&voice.players[0].state().ended")


def test_a_conversation_here_pauses_the_reading_until_play_is_pressed(pdf_edit):
    js, wait, client, drag, at = pdf_edit
    voiced(js, wait)
    js("window.OrreryVoices={...OrreryVoices,listening:()=>voice.here===true}")
    start(js, wait, client)
    js('voice.here=true')
    silent(js, wait, VOICE_INPUT)
    # Neither the keys nor a click on the page make a sound over the conversation.
    press(js, client, PLAY_KEY)
    js(f"{KEY.format('Next sentence')}.click()")
    x, y = at(1, 6000, 800 + 2 * 400 + 100)
    for kind, held in (('mousePressed', 1), ('mouseReleased', 0)):
        client.call('Input.dispatchMouseEvent', type=kind, x=x, y=y, clickCount=1, button='left', buttons=held)
    silent(js, wait, VOICE_INPUT)
    # Its end alone starts nothing.
    js('voice.here=false')
    silent(js, wait, VOICE_INPUT)
    press(js, client, PLAY_KEY)
    wait(f"{SOUNDING}&&{STATUS}===''")


def test_a_conversation_in_another_window_is_told_by_the_server(pdf_edit):
    js, wait, client, drag, at = pdf_edit
    voiced(js, wait)
    js('voice.talking=true')
    press(js, client, PLAY)
    silent(js, wait, VOICE_INPUT)
    assert js('voice.nexts') == 0
    js('voice.talking=false')
    silent(js, wait, VOICE_INPUT)
    press(js, client, PLAY_KEY)
    wait(f"{SOUNDING}&&{MARKS}.length===1")
    js('voice.talking=true')
    silent(js, wait, VOICE_INPUT)


def test_another_sound_output_pauses_until_play_is_pressed(pdf_edit):
    js, wait, client, drag, at = pdf_edit
    voiced(js, wait)
    start(js, wait, client)
    js("voice.output='2.0'")
    silent(js, wait, 'Paused because the sound output changed.')
    press(js, client, PLAY_KEY)
    wait(f"{SOUNDING}&&{STATUS}===''")
    # The place it paused at is the place it goes on from.
    assert marked_line(js) == 0


def test_ready_sound_survives_backend_restart(pdf_edit):
    js, wait, client, *_ = pdf_edit
    js("editPages.splice(1);editPages[0].pages=1;editPages[0].lines.splice(9)")
    voiced(js, wait)
    js("""const original=fetch;window.fetch=async(url,opt)=>{
        if(voice.down&&url.startsWith('/voice/pdf/')&&!url.includes('watch'))throw TypeError('Failed to fetch');
        return original(url,opt);
      }""")
    start(js, wait, client)
    wait("voice.players[0].state().complete&&voice.nexts===9")
    js("voice.down=true")
    wait("voice.lost>=2")
    assert js("!voice.audio.paused&&voice.players[0].state().remaining>0")
    js("voice.output='2.0';voice.down=false")
    silent(js, wait, 'Paused because the sound output changed.')
    js("voice.down=true")
    press(js, client, PLAY_KEY)
    wait(SOUNDING)


def test_reading_does_not_go_on_unwatched(pdf_edit):
    js, wait, client, drag, at = pdf_edit
    voiced(js, wait)
    start(js, wait, client)
    # One miss, as when the backend is replaced, is made up for: what changed meanwhile still counts.
    js("voice.deaf=1;voice.output='2.0'")
    silent(js, wait, 'Paused because the sound output changed.')
    press(js, client, PLAY_KEY)
    wait(f"{SOUNDING}&&{STATUS}===''")
    unwatched = 'Paused because changes of the sound output could not be noticed.'
    js("voice.deaf=99")
    silent(js, wait, unwatched)
    press(js, client, PLAY_KEY)
    silent(js, wait, unwatched)
    js("voice.deaf=0")
    press(js, client, PLAY_KEY)
    wait(f"{SOUNDING}&&{STATUS}===''")


def test_without_the_voices_one_sentence_says_what_to_do_and_play_tries_again(pdf_edit):
    js, wait, client, drag, at = pdf_edit
    voiced(js, wait)
    js('voice.missing=true')
    press(js, client, PLAY)
    wait(f"{STATUS}==='Turn on Converse once to install the voices, then press play.'")
    js('voice.missing=false')
    press(js, client, PLAY_KEY)
    wait(f"voice.players.length===2&&{SOUNDING}&&{MARKS}.length===1&&{STATUS}===''")


def test_text_the_voice_cannot_say_is_passed_over_and_told_at_the_end(pdf_edit):
    js, wait, client, drag, at = pdf_edit
    js("editPages=[{...editPages[0],pages:1,lines:editPages[0].lines.slice(0,4)}]")
    voiced(js, wait)
    js("voice.mute=editPages[0].lines[1].text")
    press(js, client, PLAY)
    wait('voice.nexts===3')
    js('voice.players[0].seekBy(60)')
    wait(f"{STATUS}==='Reading complete. Some text was left out.'")


def test_a_pdf_saved_again_is_not_read_with_the_old_marks(pdf_edit):
    js, wait, client, drag, at = pdf_edit
    voiced(js, wait)
    js("voice.version='d'.repeat(64)")
    press(js, client, PLAY)
    wait(f"{STATUS}==='The PDF was saved again. Close reading and start it again.'")
    assert js('voice.audio.paused') and js(f"{MARKS}.length") == 0

READ_SELECTION = "document.querySelector('.conversation-pdf-region-editor:not([hidden]) [aria-label=\"Read selection\"]:not([hidden])')"


def test_selection_only(pdf_edit):
    js, wait, client, drag, at = pdf_edit
    voiced(js, wait)
    start(js, wait, client)
    wait('voice.nexts>=15')
    write_note(js, wait, drag, '未保存')
    assert js(f"!!{READ_SELECTION}")
    js('voice.said=[]')
    press(js, client, READ_SELECTION)
    wait("voice.said.length>0")
    assert js("voice.said") == [line(1, 1)['text']]
    assert js(f"{BAR}.querySelector('.reading-margins').hidden")
    press(js, client, "document.querySelector('[aria-label=\"Stop reading selection\"]')")
    assert js(f"{TYPE}.value") == '未保存'


SAMPLE = "# 長い見出し\n\n- first **太字** end\n- second 続き\n\n|名前|値|\n|---|---|\n|空|青|\n\n```js\nlet a = 2\n```\n\n$x+y$"


def select_passage(js, wait, client, selector):
    from selecting import PRESS, RELEASE
    js(PRESS + """(()=>{
      const el=document.querySelector('%s'),r=document.createRange();
      r.setStart(el.querySelector('h1').firstChild,2);
      r.setEnd(el.querySelectorAll('li')[1].firstChild,3);
      getSelection().removeAllRanges();getSelection().addRange(r);
    })();""" % selector + RELEASE)
    wait(f"!!{READ_SELECTION}")
    assert js("voice.said.length") == 0
    press(js, client, READ_SELECTION)
    wait("voice.said.length>0")
    assert ''.join(js("voice.said")[0].split()) == '見出しfirst太字endsec'


def test_reader_selection(cockpit):
    from test_conversation_inline_images import message, prepare
    js, wait, client = prepare(cockpit, [message('one', SAMPLE)])
    js(FAKE_VOICE)
    select_passage(js, wait, client, '.conversation-event .conversation-text')
    from test_conversation_reply_quotes import add_other_agent
    add_other_agent(js)
    js("setActive('%902')")
    wait('voice.audio.paused')


def markdown_sample(cockpit):
    from test_conversation_preview_head import prepare, open_ref, NOTE
    js, wait, client = prepare(cockpit)
    js(FAKE_VOICE)
    js("Object.assign(hdData[%s],%s)" % (json.dumps(NOTE), json.dumps(dict(
        text="---\ntags: hidden\n---\n"+SAMPLE, document_path='/tmp/sample.md'))))
    open_ref(js, wait, 1)
    return js, wait, client


def test_markdown_selection(cockpit):
    js, wait, client = markdown_sample(cockpit)
    select_passage(js, wait, client, '.conversation-preview-markdown')
    wait("voice.players[0].state().complete")
    js("voice.players[0].seekBy(60)")
    wait(f"{STATUS}==='Reading complete.'")
    press(js, client, READ_SELECTION)
    wait("voice.said.length===2 && !voice.audio.paused")
    assert js("voice.said[0]===voice.said[1]")


def test_read_again_whole_document_after_selection(cockpit):
    js, wait, client = markdown_sample(cockpit)
    select_passage(js, wait, client, '.conversation-preview-markdown')
    wait("voice.players[0].state().complete")
    js("voice.players[0].seekBy(60)")
    wait(f"{STATUS}==='Reading complete.'")
    press(js, client, PLAY)
    wait("voice.said.length===8 && !voice.audio.paused")
    assert js("voice.said.slice(1)") == ['長い見出し', 'first 太字 end', 'second 続き', '名前、値', '空、青', 'js コード', '$x+y$']


def replay(js, wait, client):
    wait(f"{STATUS}==='Reading complete.'")
    label = f"[{PLAY}.title||{PLAY}.dataset.tip,{PLAY}.ariaLabel,{PLAY}.getAttribute('aria-pressed')]"
    assert js(label) == ['Read aloud', 'Read aloud', 'false']
    press(js, client, PLAY)
    wait("!voice.audio.paused && voice.players.at(-1).state().clip?.page===1")
    assert js(label) == ['Stop reading', 'Stop reading', 'true']
    press(js, client, PLAY)
    wait(f"{BAR}.hidden && voice.audio.paused")


def test_read_again_markdown(cockpit):
    js, wait, client = markdown_sample(cockpit)
    finish_markdown(js, wait, client)


def test_read_again_peer_markdown(cockpit):
    from test_pin_card import peer_reader, peer_click
    js, wait, client = peer_reader(cockpit, 'md')
    js(FAKE_VOICE)
    peer_click(js, client, '.conversation-files .conversation-file')
    wait(f"!!{PLAY}")
    finish_markdown(js, wait, client)


def finish_markdown(js, wait, client):
    press(js, client, PLAY)
    wait("voice.players[0]?.state().complete")
    js("voice.players[0].seekBy(60)")
    replay(js, wait, client)


@pytest.mark.parametrize('menu', ['.reading-voice', '.reading-more'])
def test_read_again_full_pdf(pdf_edit, menu):
    js, wait, client, _, _ = pdf_edit
    voiced(js, wait)
    press(js, client, "document.querySelector('.conversation-preview-fullscreen')")
    wait("!!document.querySelector('.conversation-pdf-full')")
    start(js, wait, client)
    button = BAR + f".querySelector('{menu}')"
    press(js, client, button)
    wait(f"!!{BAR}.querySelector(':popover-open')")
    js("voice.players[0].seekBy(10000)")
    wait(f"{STATUS}==='Reading complete.' && !{BAR}.querySelector(':popover-open')")
    press(js, client, button)
    wait(f"!!{BAR}.querySelector(':popover-open')")
    replay(js, wait, client)


@pytest.mark.parametrize('width', [993, 500])
def test_read_again_clear_of_mail(cockpit, width):
    js, wait, client = markdown_sample(cockpit)
    js("OrreryPeerFixture.setEnabled(true)")
    client.call('Emulation.setDeviceMetricsOverride', width=width, height=575, deviceScaleFactor=1, mobile=False)
    wait("!!document.querySelector('.mail-phone-launcher:not([hidden])')")
    press(js, client, PLAY)
    wait("window.voice.audio && !voice.audio.paused")
    press(js, client, KEY.format('More playback controls'))
    state = js("""(() => {
      const box = s => document.querySelector(s).getBoundingClientRect().toJSON();
      return [box('.conversation-pdf-player-close'),box('.mail-phone-launcher')];
    })()""")
    close, mail = state
    if width == 500:
        assert js("document.querySelector('.conversation-pdf-player-seek').getBoundingClientRect().bottom") <= close['top']
    assert close['right'] <= mail['left'], state
    press(js, client, KEY.format('Close reading'))
    wait(f"{BAR}.hidden && voice.audio.paused")


def test_selection_column_and_page_boundary(pdf_edit):
    js, wait, client, drag, at = pdf_edit
    js(FAKE_VOICE)
    js("document.querySelector('[data-page=\"1\"]').parentElement.style.width='40%'")
    drag(1, (700, 8500), (9400, 900))
    wait(f"!!{READ_SELECTION}")
    press(js, client, READ_SELECTION)
    wait("voice.said.length===1")
    assert js('voice.said[0]') == line(1, 19)['text'] + '\n' + line(1, 20)['text']
    press(js, client, "document.querySelector('[aria-label=\"Stop reading selection\"]')")
    js(f"{EDITOR}.querySelector('.conversation-pdf-region-cancel-note').click()")
    js("document.querySelector('.conversation-pdf-region-surface[data-page=\"2\"]').scrollIntoView({block:'start'});const regionScroll=document.querySelector('.conversation-pdf-region-scroll');regionScroll.scrollTop-=regionScroll.clientHeight/2")
    wait("document.querySelector('.conversation-pdf-region-surface[data-page=\"2\"] img').naturalWidth>0")
    js("new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(done)))")
    for kind, point in [('mousePressed', at(1, 5100, 8500)), ('mouseMoved', at(2, 4900, 900)),
                        ('mouseReleased', at(2, 4900, 900))]:
        client.call('Input.dispatchMouseEvent', type=kind, x=point[0], y=point[1],
                    button='left', buttons=int(kind != 'mouseReleased'), clickCount=1)
    wait(f"!!{READ_SELECTION}")
    press(js, client, READ_SELECTION)
    wait("voice.said.length===2")
    assert js('voice.said[1]') == line(1, 39)['text'] + '\n' + line(2, 0)['text']

def test_whole_markdown(cockpit):
    js, wait, client = markdown_sample(cockpit)
    assert js(f"!!{PLAY}")
    press(js, client, PLAY)
    wait("voice.said.length>=7")
    assert js("voice.said") == ['長い見出し', 'first 太字 end', 'second 続き', '名前、値', '空、青', 'js コード', '$x+y$']
    wait("!!document.querySelector('.conversation-reading-block')")
    js("""document.querySelector('.conversation-preview-markdown h1').dispatchEvent(
        new KeyboardEvent('keydown',{key:'Shift',bubbles:true}))""")
    assert js("document.querySelector('.conversation-pdf-player-follow').hidden")
    assert js("""(()=>{
      const doc=document.querySelector('.conversation-preview-markdown');
      return ['pre','th'].every(tag=>{
        const el=doc.querySelector(tag),block=el.closest('pre,tr'),before=getComputedStyle(el).backgroundColor;
        block.classList.add('conversation-reading-block');
        const changed=getComputedStyle(el).backgroundColor!==before;
        block.classList.remove('conversation-reading-block');return changed;
      });
    })()""")
    press(js, client, "document.querySelector('.conversation-preview-close')")
    wait("voice.audio.paused")

def test_markdown_change_stops_with_notice(pdf_edit):
    from test_markdown_edit import DOCUMENTS, EDIT
    from test_markdown_refresh import works
    js, wait, client, *_ = pdf_edit
    js(FAKE_VOICE)
    js(f"conversationView.close();{DOCUMENTS}('# Start');conversationView.open()")
    wait("document.querySelector('.conversation-files .conversation-file')?.textContent.includes('note.md')")
    js("document.querySelector('.conversation-files .conversation-file').click()")
    wait(f"!!{EDIT}")
    press(js, client, EDIT)
    js("window.showToast=text=>window.stoppedNotice=text")
    press(js, client, PLAY)
    wait("voice.said.length>0")
    works(js, 'work')
    js(f"{DOCUMENTS}('# Changed')")
    works(js, 'wait')
    wait("document.querySelector('.conversation-preview-markdown').textContent==='Changed'")
    assert js('voice.audio.paused && stoppedNotice.includes("document changed")')

def test_markdown_selected_code_table_math(cockpit):
    from selecting import PRESS, RELEASE
    js, wait, client = markdown_sample(cockpit)
    js(PRESS + """(()=>{
      const el=document.querySelector('.conversation-preview-markdown'),r=document.createRange();
      r.setStartBefore(el.querySelector('table'));r.setEndAfter(el.lastElementChild);
      getSelection().removeAllRanges();getSelection().addRange(r);
    })();""" + RELEASE)
    wait(f"!!{READ_SELECTION}")
    press(js, client, READ_SELECTION)
    wait("voice.said.length===1")
    assert ''.join(js('voice.said[0]').split()) == '名前値空青leta=2$x+y$'


def select_words(js, selector, index=0):
    from selecting import PRESS, RELEASE
    js(PRESS + """(()=>{
      const node=document.querySelectorAll('%s')[%d],r=document.createRange();
      r.selectNodeContents(node);getSelection().removeAllRanges();getSelection().addRange(r);
    })();""" % (selector, index) + RELEASE + "new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))")


def test_review_split_readers_share_one_player(cockpit):
    js, wait, client, _, enable = cockpit
    enable(count=1)
    js(FAKE_VOICE)
    js("""conversationView.close();currentAgents.push({name:'OtherFixture',program:'codex',history_binding:'bound'});
      createPane('OtherFixture',{paneId:'%902',windowId:'@902',width:80,height:20});
      OrreryConversationSource.Source.prototype.read=async name=>({agent:name,mode:'cursor',events:[
        {id:'one',kind:'text',role:'assistant',text:'Reader '+name}],has_older:false});
      replaceSplitSessions(['ReviewFixture','OtherFixture']);splitVisible=true;focusSplitSession('ReviewFixture');""")
    wait("document.querySelectorAll('.split-history-toggle').length===2")
    js("document.querySelectorAll('.split-history-toggle').forEach(b=>b.click())")
    wait("document.querySelectorAll('.split-cell .conversation-event').length===2")
    for i in range(2):
        select_words(js, '.split-cell .conversation-event .conversation-text', i)
        wait(f"!!{READ_SELECTION}")
        press(js, client, READ_SELECTION)
        wait(f"voice.said.length==={i+1}&&!voice.audio.paused")
        if not i:
            js("window.firstAudio=voice.audio")
    assert js("firstAudio.paused && document.querySelectorAll('.conversation-pdf-player:not([hidden])').length===1")


def test_review_paused_selection(cockpit):
    from test_conversation_inline_images import message, prepare
    js, wait, client = prepare(cockpit, [message('one', SAMPLE)])
    js(FAKE_VOICE)
    select_words(js, '.conversation-event h1')
    press(js, client, READ_SELECTION)
    wait("voice.said.length===1 && !voice.audio.paused")
    dial = "document.querySelector('.conversation-pdf-player-speed input')"
    js(f"{dial}.value=6;{dial}.dispatchEvent(new Event('input'))")
    js(f"{KEY.format('Pause')}.focus()")
    for kind in ('keyDown', 'keyUp'):
        client.call('Input.dispatchKeyEvent', type=kind, key=' ', code='Space', windowsVirtualKeyCode=32)
    wait("voice.audio.paused")
    js("new Promise(done=>setTimeout(done,300))")
    select_words(js, '.conversation-event li')
    assert js(f"!!{READ_SELECTION}")
    press(js, client, READ_SELECTION)
    wait("voice.said.length===2")
    assert js('voice.said[1]') == 'first 太字 end'
    assert js("voice.audio.playbackRate") == 2
    press(js, client, KEY.format('Close reading'))
    assert js("document.activeElement.matches('.conversation-scroll')")


def test_review_markdown_prose(cockpit):
    js, wait, client = markdown_sample(cockpit)
    assert js("""(()=>{
      const doc=document.createElement('div');
      doc.innerHTML='<p>詳細はこちら https://example.com/a。次の文です。</p><p>（https://example.com/b）の件です。</p>'+
        '<p>https://example.com/aを見て、次へ</p>'+
        '<span role="status">Markdown copied</span><details><summary>Title</summary>Secret</details>';
      return OrreryPdfSpeech.markdownBlocks(doc).map(b=>b.text);
    })()""") == ['詳細はこちら 。次の文です。', '（）の件です。', 'を見て、次へ', 'Title']


def test_review_english_code(cockpit):
    js, wait, client = markdown_sample(cockpit)
    assert js("""(()=>{
      const doc=document.createElement('div');
      doc.innerHTML='<p>English document</p><pre data-language="js">let a=1</pre>';
      return OrreryPdfSpeech.markdownBlocks(doc).map(b=>b.text);
    })()""") == ['English document', 'js code']


def test_review_symbols(cockpit):
    from test_conversation_inline_images import message, prepare
    js, wait, client = prepare(cockpit, [message('one', 'Symbols **---**')])
    js(FAKE_VOICE)
    select_words(js, '.conversation-event strong')
    assert js("!!document.querySelector('.conversation-read-selection')")
    assert not js(f"!!{READ_SELECTION}")
    assert js("OrreryPdfSpeech.textViewer([{text:'---'}]).pageCount()===0")
