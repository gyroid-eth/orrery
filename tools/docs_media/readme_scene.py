"""The README's phone, sticker and voice-call clips. The pages are the real ones; the agents, the words and the speech are made up."""

import json
import time

from PIL import Image, ImageChops, ImageDraw

from browser import camera
from guide_scenes import GUIDES
from readme_story import STORIES
from switch_scene import Film, Touch, save_clip, says, write
from voice_scene import composer_view, open_voice

PHONE, DESKTOP, CALL = (390, 844), (450, 800), (800, 476)
TOP, SCREEN = 46, (600, 418)  # The tag, and the phone below it.
# The file preview opens a GIF of up to 64 million pixels over all frames.
LIMITS = dict(limit=1_900_000, pixels=64_000_000)


def output(destination, name, language):
    return destination / GUIDES / (name + (".gif" if language == "ja" else ".en.gif"))


class Finger(Touch):
    """Real touches: the stickers answer only to a finger that came down on them and stayed."""

    def tap(self, selector):
        x, y = self.point(selector)
        self.pointer.append((time.monotonic(), (x, y), True))
        self.drain(.35)
        self.call("Input.dispatchTouchEvent", type="touchStart", touchPoints=[dict(x=x, y=y, id=1)])
        self.drain(.09)
        self.call("Input.dispatchTouchEvent", type="touchEnd", touchPoints=[])
        self.pointer.append((time.monotonic(), (x, y), False))

    def mark(self, image, x, y, pressed, zoom):
        if pressed:
            r = 19 * zoom
            ImageDraw.Draw(image, "RGBA").ellipse((x - r, y - r, x + r, y + r), fill=(242, 182, 90, 90),
                                                  outline=(242, 182, 90, 240), width=3)


def open_phone(page, url, script=""):
    page.page.call("Emulation.setTouchEmulationEnabled", enabled=True)
    page.page.call("Emulation.setTimezoneOverride", timezoneId="Asia/Tokyo")  # The stickers show this one.
    page.open(url + "/", "document.documentElement?.dataset.demoSync==='ready'&&document.querySelector('.terminal-entry:not([disabled])')", script)
    page.js("document.fonts.ready")


def slide_activity(film, view):
    """Drag the real phone divider and wait through its snap animation."""
    handle = "#mobile-main .workspace-home-divider"
    film.until(f"document.querySelector('{handle}')?.offsetHeight")
    x,y = film.point(handle)
    top = film.js("document.querySelector('#mobile-main').getBoundingClientRect().top")
    distance = (top-y if view=="activity" else PHONE[1]-y)*.60
    # Paint the touch marker with the moving grip. Screencast timestamps can
    # otherwise put a separately drawn finger one frame behind the sheet.
    film.call("Input.dispatchTouchEvent",type="touchStart",touchPoints=[dict(x=x,y=y,id=1)])
    film.js(f"""(()=>{{
        const grip=document.querySelector('{handle}'), mark=document.createElement('span');
        grip.style.zIndex='1';
        mark.id='docs-finger';
        mark.style.cssText='position:absolute;pointer-events:none;left:50%;top:50%;transform:translate(-50%,-50%);'+
            'width:38px;height:38px;border-radius:50%;background:#f2b65a5a;border:3px solid #f2b65af0';
        grip.append(mark);
    }})()""")
    film.drain(.14)
    for i in range(1,9):
        film.call("Input.dispatchTouchEvent",type="touchMove",
                  touchPoints=[dict(x=x,y=y+distance*i/8,id=1)])
        film.drain(.065)
    film.js("""(()=>{
        const mark=document.querySelector('#docs-finger');
        mark.parentElement.style.removeProperty('z-index');
        mark.remove();
    })()""")
    film.call("Input.dispatchTouchEvent",type="touchEnd",touchPoints=[])
    film.until(f"document.querySelector('#mobile-main[data-mobile-view={view}]:not(.view-sliding)')")


def save_phone_story(cdp, destination, urls, language):
    """Answer a sticker with one tap, read on, and steer the agent while it works."""
    story = STORIES[language]["phone"]
    with camera(cdp, PHONE, phone=True) as page:
        open_phone(page, urls[1])
        page.wait("document.querySelector('.sticker-pill')?.offsetWidth")
        page.wait("document.querySelector('#attention [data-terminal-name=AmberCurie]')?.offsetWidth")
        film = Finger(page)
        film.begin((0, 0, PHONE[0]))
        film.drain(.85)
        slide_activity(film, "activity")
        film.until("document.querySelector('.activity-mail')?.offsetHeight")
        film.drain(.95)
        slide_activity(film, "graph")
        film.drain(.35)
        film.tap("#attention [data-terminal-name=AmberCurie]")
        film.leave_out(lambda: film.until(f"document.querySelector('#conversation')?.textContent.includes({json.dumps(story['history'][-1][1])})"
                                          "&&document.querySelector('.reader-composer')"))
        film.drain(.55)
        film.tap(".sticker-pill [title='Open stickers']")
        film.until("document.querySelector('.sticker-deck').open&&document.querySelector('.sticker-choice')")
        film.drain(1.3)
        film.tap(".sticker-choice")
        film.until("!document.querySelector('.sticker-deck').open")
        film.js("void OrreryMobileAgents.refresh();void OrreryMobileConversation.refresh()")
        film.drain(.8)
        film.js("void OrreryMobileConversation.refresh()")
        film.leave_out(lambda: says(film, "#conversation *", story["after"][:8], 15))
        film.drain(1.3)
        write(film, "#terminal-text", story["steer"], 2 if language == "ja" else 4)
        film.until("document.querySelector('.terminal-options-toggle')?.hidden===false&&!document.querySelector('#terminal-review').disabled")
        film.drain(.3)
        film.tap(".terminal-options-toggle")
        steer = "#terminal-send-menu button[aria-describedby=terminal-steer-reason]"
        film.until(f"document.querySelector('{steer}:enabled')?.offsetWidth")
        width = PHONE[0]-film.js("document.querySelector('#terminal-text').getBoundingClientRect().left")*.85
        film.look((PHONE[0]-width, PHONE[1]*(1-width/PHONE[0]), width),ease=.32)
        film.drain(.65)
        film.look((0,0,PHONE[0]),ease=.28)
        film.tap(steer)
        film.until("document.querySelector('.reader-receipt.accepted')")
        film.drain(1)
        film.js("OrreryMobileConversation.refresh()")
        film.drain(.5)
        film.js("OrreryMobileConversation.refresh()")
        says(film, "#conversation *", story["steered"][:8])
        film.drain(2.4)
        film.stop()
        save_clip(film, output(destination, "mobile", language), PHONE, **LIMITS)


def save_queue(cdp, destination, urls, language):
    """Send while the agent works, then press the lightning button on the waiting bubble."""
    story = STORIES[language]["queue"]
    with camera(cdp, PHONE, phone=True) as page:
        open_phone(page, urls[1])
        page.js("OrreryMobileTerminal.open('AmberCurie',OrreryMobileIdentity.forName('AmberCurie'));0")
        page.wait(f"document.querySelector('#conversation')?.textContent.includes({json.dumps(story['history'][-1][1])})"
                  "&&document.querySelector('.reader-composer')")
        film = Finger(page)
        film.drain(1.2)
        film.begin((0, 0, PHONE[0]))
        film.drain(.8)
        write(film, "#terminal-text", story["queued"], 2 if language == "ja" else 4)
        film.until("!document.querySelector('#terminal-review').disabled")
        film.drain(.3)
        film.tap("#terminal-review")
        film.until("document.querySelector('.conversation-queue-promote:not([hidden])')?.offsetWidth")
        film.drain(1.5)
        film.tap(".conversation-queue-promote")
        says(film, ".conversation-pending", "Sent to the current turn")
        film.drain(1.5)
        film.js("void OrreryMobileConversation.refresh()")
        film.leave_out(lambda: says(film, "#conversation *", story["steered"][:8], 15))
        film.drain(2)
        film.stop()
        save_clip(film, output(destination, "queued-current-turn-mobile", language), PHONE, **LIMITS)


class Desk(Film):
    """A pointer over the sticker page, which sits in a frame of the made-up desktop."""

    def point(self, selector):
        return self.js("(()=>{const f=document.querySelector('iframe'),o=f.getBoundingClientRect(),"
                       f"r=f.contentDocument.querySelector({json.dumps(selector)}).getBoundingClientRect();"
                       "return [o.left+r.left+r.width/2,o.top+r.top+r.height/2]})()")


def save_stickers(cdp, destination, urls, language):
    """A question comes in front of another app and takes one click. Two more wait until the morning."""
    story = STORIES[language]["desktop"]
    first = dict(story["first"], id="1:0", replyReady=True)
    later = [dict(row, id=f"{n}:0", replyReady=True) for n, row in enumerate(story["later"], 2)]
    with camera(cdp, DESKTOP) as page:
        page.scale = 2
        page.resize(*DESKTOP)
        page.open(urls[0] + "/fixture-desktop", "document.querySelector('iframe')?.contentWindow.OrreryStickers")
        page.js(f"setUp({json.dumps(story)});document.querySelector('iframe').contentDocument.fonts.ready.then(()=>0)")
        # Load the portraits first, so that no sticker arrives without its face.
        page.js("showStickers(false)")
        page.js(f"stickers().render({{oneList:true,items:{json.dumps([first, *later])},selected:null}})")
        page.js("window.replies=[];stickers().onEvent=event=>{if(event.type==='reply')replies.push(event)};0")
        time.sleep(1)
        page.js("stickers().render({oneList:true,items:[],selected:null})")
        film = Desk(page)

        def answer(card, button):
            film.click(f'[data-id="{card}"] {button}', .7)
            film.until("replies.length")
            film.drain(.45)
            film.js(f"replies.length=0;stickers().setReplyStatus('{card}','accepted')")

        film.start("png")
        film.drain(.4)
        film.look((0, 0, DESKTOP[0]))
        text = story["line"]
        for end in range(1, len(text) + 1, 1 if language == "ja" else 2):
            film.js(f"document.querySelector('#line').textContent={json.dumps(text[:end])}")
            film.drain(.13)
            # The typing goes on when the question arrives.
            if end in (len(text) // 2, len(text) // 2 + 1) and not film.js("replies.shown"):
                film.js("caption(1);showStickers(true);replies.shown=true")
                film.js(f"stickers().render({{oneList:true,items:[{json.dumps(first)}],selected:null}})")
        film.drain(.7)
        film.click('[data-id="1:0"] .sticker-question', .6)
        film.drain(.9)
        film.js("caption(2)")
        film.drain(.3)
        answer("1:0", ".sticker-choice")
        film.drain(.35)
        film.js("showStickers(false)")  # The app closes the window with its last sticker.
        film.drain(.8)
        film.js(f"caption(3);clock('night',{json.dumps(story['night'])})")
        film.drain(.8)
        for row in later:
            film.js(f"stickers().append({{items:[{json.dumps(row)}]}})")
            film.drain(.3)
            film.js("showStickers(true)")
            film.drain(.5)
        film.drain(.5)
        film.js(f"clock('morning',{json.dumps(story['morning'])})")
        film.drain(1.1)
        film.js("caption(4);clock('morning')")
        film.click(f'[data-id="{later[-1]["id"]}"] .sticker-question', .6)
        film.drain(.6)
        answer(later[-1]["id"], ".sticker-ok-btn")
        film.drain(1.8)
        film.stop()
        save_clip(film, output(destination, "desktop-stickers", language), DESKTOP, **LIMITS)


# The phone's microphone, speaker and speech service. They answer the page as the real ones do:
# the page itself starts the call, stops the reply when somebody speaks over it, and ends the call.
PHONE_VOICE = """
(()=>{
  const capture={mode:'pause',generation:0,clip:0};let port,socket,level=0;
  const frame=on=>new Uint8Array([on?1:0,0,0]).buffer;
  Object.defineProperty(navigator,'mediaDevices',{value:{addEventListener(){},removeEventListener(){},enumerateDevices:async()=>[],
    getUserMedia:async()=>{const track={readyState:'live',muted:false,stop(){},getSettings:()=>({echoCancellation:true})};
      return {getTracks:()=>[track],getAudioTracks:()=>[track]}}}});
  window.AudioContext=class{
    state='running';audioWorklet={addModule:async()=>{}};destination=0;outputLatency=0;
    get currentTime(){return performance.now()/1000} async resume(){} async close(){}
    createMediaStreamSource(){return {connect(){},disconnect(){}}} async decodeAudioData(){return {seconds:window.replySeconds}}
    createBufferSource(){const source={playbackRate:{value:1},connect(){},stop(){clearTimeout(source.timer)},
      start(_,offset){source.timer=setTimeout(()=>source.onended?.(),1000*(source.buffer.seconds-offset))}};return source}
  };
  window.AudioWorkletNode=class{
    constructor(context){this.context=context;port=this.port={postMessage(message){Object.assign(capture,message);
      if(message.mode==='confirm')setTimeout(()=>{capture.mode='listen';
        port.onmessage({data:{generation:message.generation,preRoll:[frame(1),frame(1),frame(1)]}})},120)}}}
    connect(){} disconnect(){}
  };
  setInterval(()=>{if(port?.onmessage&&capture.mode==='listen')
    port.onmessage({data:{generation:capture.generation,level:level*(.35+.65*Math.abs(Math.sin(performance.now()/95))),pcm:frame(level)}})},40);
  const Socket=window.WebSocket,say=value=>setTimeout(()=>socket.onmessage?.({data:JSON.stringify(value)}),5);
  window.WebSocket=class extends Socket{
    constructor(url,...rest){
      if(!url.includes('/view/voice/ws'))return new Socket(url,...rest);
      socket={readyState:1,bufferedAmount:0,close(){socket.readyState=3},send(message){
        if(message==='tts:on')say({tts:'ready',scientists:[]});
        else if(message==='tts:next')say({tts:'end',generation:capture.generation});
        else if(String(message).startsWith('tts:say:')){const data=new ArrayBuffer(8);new DataView(data).setUint32(0,capture.generation);
          setTimeout(()=>socket.onmessage?.({data}),120)}
      }};
      setTimeout(()=>{socket.onopen?.();say({ready:'fixture'})},250);
      return socket;
    }
  };
  // Somebody speaks. During a reply, the microphone first reports it, and the page decides.
  window.speak=(text,seconds)=>new Promise(done=>{
    if(capture.mode==='monitor')port.onmessage({data:{detected:true,clip:capture.clip,generation:capture.generation}});
    level=.16;setTimeout(()=>{level=0;setTimeout(()=>{say({text,generation:capture.generation});done(true)},250)},1000*seconds);
  });
})()
"""


def fade(size):
    """The page goes on above the picture. Its cut line of text fades out."""
    mask = Image.new("L", size, 255)
    mask.paste(Image.linear_gradient("L").resize((size[0], 30)), (0, 0))
    return mask


class Reel:
    """The call in a plain phone frame, then the cockpit. A tag above names the device."""

    def __init__(self, phone, computer, tags):
        self.phone, self.computer, self.tags = phone, computer, tags

    @staticmethod
    def tag(image, label):
        mask = Image.new("L", label.size, 0)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, label.width - 1, label.height - 1), label.height // 2, fill=255)
        image.paste(label, ((CALL[0] - label.width) // 2, 6), mask)

    def pictures(self, size, *, step=.1):
        result, clock = [], self.phone.shots[0][0]
        for view, hold in self.phone.pictures(SCREEN, step=step):
            image = Image.new("RGB", CALL, "#0c0d10")
            pen = ImageDraw.Draw(image)
            pen.rounded_rectangle((90, -80, 710, 472), 42, fill="#30343b")
            pen.rectangle((0, 0, CALL[0], TOP - 1), fill="#0c0d10")
            mask = Image.new("L", SCREEN, 0)
            ImageDraw.Draw(mask).rounded_rectangle((0, -60, SCREEN[0] - 1, SCREEN[1] - 1), 32, fill=255)
            image.paste(view, (100, TOP), ImageChops.multiply(mask, fade(SCREEN)))
            begin, end = self.phone.over
            self.tag(image, self.tags[1 if begin <= clock < end else 0])
            result.append((image, hold))
            clock += hold / 1000
        for view, hold in self.computer.pictures((CALL[0], CALL[1] - TOP), step=step):
            image = Image.new("RGB", CALL, "#0c0d10")
            image.paste(view, (0, TOP), fade(view.size))
            self.tag(image, self.tags[2])
            result.append((image, hold))
        return result if size == CALL else [(image.resize(size, Image.Resampling.LANCZOS), hold) for image, hold in result]


def draw_tags(cdp, url, labels):
    """The browser has the fonts for both languages."""
    with camera(cdp, DESKTOP) as page:
        page.open(url + "/fixture-desktop", "document.fonts.status==='loaded'")
        page.js(f"""document.body.innerHTML='';for(const text of {json.dumps(labels)}){{const row=document.createElement('div'),tag=document.createElement('b');
          tag.textContent=text;tag.style.cssText='display:inline-block;padding:0 15px;font-size:19px;line-height:34px;background:#f2b65a;color:#16130c';
          row.append(tag);document.body.append(row)}};document.fonts.ready.then(()=>0)""")
        time.sleep(.5)
        shot = page.shot()
        return [shot.crop(tuple(round(v) for v in page.rect(f"div:nth-child({n}) b"))) for n in range(1, len(labels) + 1)]


def film_call(cdp, url, story):
    with camera(cdp, PHONE, phone=True) as page:
        open_phone(page, url, PHONE_VOICE)
        page.js("OrreryMobileTerminal.open('AmberCurie');0")
        page.wait(f"document.querySelector('#conversation')?.textContent.includes({json.dumps(story['history'][-1][1])})")
        page.wait("document.querySelector('.voice-call')?.offsetWidth")
        time.sleep(1.5)
        film = Finger(page)
        # The record is read every five seconds. Read it sooner, so that the clip does not show the wait.
        film.js("setInterval(()=>OrreryMobileConversation.refresh(),400);0")
        status = "document.querySelector('.voice-status')?.textContent"
        height = PHONE[0] * SCREEN[1] / SCREEN[0]
        film.start("png")
        film.drain(.4)
        film.look((0, PHONE[1] - height, PHONE[0]))
        film.drain(1.1)
        film.tap(".voice-call")
        film.until(f"{status}==='Ready'")
        film.drain(.4)
        for turn, (words, reply, seconds) in enumerate(story["turns"]):
            film.js(f"window.replySeconds={seconds};void speak({json.dumps(words)},{1.3 if not turn else 1.6})")
            if turn:
                begin = time.monotonic()
                film.until(f"{status}==='Listening'")
                film.drain(1.7)
                film.over = (begin, time.monotonic() + .6)
            film.until(f"{status}==='Speaking'", 15)
            film.drain(2 if not turn else 1.4)
        film.until(f"{status}==='Ready'")
        film.drain(.4)
        film.tap(".voice-end")
        film.until("document.querySelector('.voice-call')?.offsetWidth")
        film.drain(.9)
        film.stop()
        return film


def film_computer(cdp, url, story):
    with camera(cdp, (1280, 760)) as page:
        page.page.call("Emulation.setTimezoneOverride", timezoneId="Asia/Tokyo")
        history = story["history"] + [line for words, reply, _ in story["turns"] for line in (("user", words), ("assistant", reply))]
        open_voice(page, url, {"AmberCurie": history}, {"AmberCurie": [story["pc"][1]]})
        film = Film(page)
        film.click("#voiceStart")
        film.until("voiceStatus.textContent==='Listening'")
        film.click("#voiceLanguage")
        film.until("!voiceDetails.hidden")
        film.click("#voiceTalk")
        film.until("voiceDock.hasAttribute('data-converse')")
        film.move((640, 200), .1)
        film.drain(1.8)
        film.start("png")
        film.drain(.4)
        film.look(composer_view(page, 668, (CALL[0], CALL[1] - TOP)))
        film.js(f"void speak({json.dumps(story['pc'][0])},1.2,true)")
        film.until("voiceStatus.textContent==='Speaking'", 12)
        # The voice can start before the record shows the reply.
        film.leave_out(lambda: says(film, ".conversation-text", story["pc"][1][:8], 8))
        film.drain(1.7)
        film.stop()
        return film


def save_call(cdp, destination, urls, language):
    """Call the agent from the phone, speak over its reply, hang up. Then the same agent in the cockpit."""
    story = STORIES[language]["call"]
    reel = Reel(film_call(cdp, urls[1], story), film_computer(cdp, urls[0], story),
                draw_tags(cdp, urls[0], story["labels"]))
    save_clip(reel, output(destination, "voice-converse", language), CALL, **LIMITS)
