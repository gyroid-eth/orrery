"""Voice and work-similarity clips. The page is the real cockpit; only the microphone, the sound and the agents are made up."""

from __future__ import annotations

import base64
import io
import json
import math
import subprocess
import tempfile
import time
from pathlib import Path

from PIL import Image, ImageDraw

from guide_scenes import GUIDES, open_machines

VIEWPORT = (1280, 760)
SIZE = (960, 570)

# The browser parts that would open a microphone or a speaker, and the speech
# service. Everything the clip shows is drawn by the cockpit from these events.
FAKE_VOICE = """
(()=>{
  const rate=16000;
  window.AudioContext=class{
    audioWorklet={addModule:async()=>{}};
    async resume(){} async close(){} get destination(){return 0}
    get currentTime(){return performance.now()/1000}
    createMediaStreamSource(){return {connect(){}}}
    async decodeAudioData(){
      const samples=new Float32Array(rate*(window.replySeconds||2.6));
      for(let i=0;i<samples.length;i++){
        const t=i/rate,word=Math.max(0,Math.sin(t*9.5))*(.55+.45*Math.sin(t*2.3+1));
        samples[i]=.2*word*Math.sin(t*1200);
      }
      return {sampleRate:rate,length:samples.length,getChannelData:()=>samples};
    }
    createBufferSource(){
      const source={connect(){},stop(){clearTimeout(source.timer)},
        start(){source.timer=setTimeout(()=>source.onended?.(),1000*(window.replySeconds||2.6))}};
      return source;
    }
  };
  window.AudioWorkletNode=class{
    port={postMessage:message=>window.voiceGeneration=message.generation??window.voiceGeneration};
    constructor(){window.microphone=this.port} connect(){} disconnect(){}
  };
  window.voiceGeneration=0;
  Object.defineProperty(navigator,'mediaDevices',{value:{getUserMedia:async()=>({
    getTracks:()=>[],getAudioTracks:()=>[{getSettings:()=>({echoCancellation:true})}]})}});

  const talks=window.demoTalks;
  const stamp=()=>new Date().toISOString();
  const nextFetch=window.fetch;
  window.fetch=async(url,...rest)=>{
    const address=new URL(String(url?.url??url),location.href);
    if(address.pathname==='/voice/scientists')return Response.json({languages:[
      {language:'Japanese',installed:false,count:50,size:3178112,version:'1.0.0',
        source:'https://github.com/gyroid-eth/orrery/releases/download/voices-scientists-v1/voices.gguf'},
      {language:'English',installed:true,count:50,size:42342400,version:'1.0.0',source:''}],
      voices:OrreryVoices.names,ready:OrreryVoices.names,notice:''});
    if(address.pathname==='/voice/scientists/sample')return new Response(new ArrayBuffer(8));
    if(address.pathname==='/voice/session')return Response.json({ticket:'fixture'});
    if(address.pathname==='/telemetry/conversation'&&talks[address.searchParams.get('agent')]){
      const agent=address.searchParams.get('agent'),after=address.searchParams.get('after');
      const from=after?+after.slice(2):0;
      for(let i=0;after&&i<100&&talks[agent].length<=from;i++)await new Promise(done=>setTimeout(done,50));
      return Response.json({ok:true,agent,events:talks[agent].slice(from),provider:'codex',mode:'cursor',
        after:'n:'+talks[agent].length,has_older:false});
    }
    return nextFetch(url,...rest);
  };
  let count=0;
  window.demoEvent=(agent,role,text)=>talks[agent].push({id:'demo-'+(++count),kind:'text',role,text,ts:stamp()});
  for(const [agent,rows] of Object.entries(talks)){
    talks[agent]=[];for(const [role,text] of rows)demoEvent(agent,role,text);
  }
  document.addEventListener('oc:prompt-sending',({detail})=>{
    const answer=window.demoReplies[detail.name]?.shift();
    setTimeout(()=>demoEvent(detail.name,'user',detail.text),120);
    if(answer)setTimeout(()=>demoEvent(detail.name,'assistant',answer),900);
  });

  const Socket=window.WebSocket;
  window.WebSocket=class extends Socket{
    constructor(url,...rest){
      if(!url.includes('/voice/ws'))return new Socket(url,...rest);
      const ws={readyState:1,bufferedAmount:0,close(){},send(message){
        if(message==='tts:on')queueMicrotask(()=>voiceSays({tts:'ready'}));
        if(typeof message==='string'&&message.startsWith('tts:say:')){
          const data=new ArrayBuffer(8);new DataView(data).setUint32(0,voiceGeneration);
          setTimeout(()=>ws.onmessage({data}),150);
        }
        if(message==='tts:next')queueMicrotask(()=>voiceSays({tts:'end',generation:voiceGeneration}));
        if(typeof message==='string'&&message.startsWith('mark:'))window.voiceMark=+message.slice(5);
      }};
      window.voiceSays=event=>ws.onmessage({data:JSON.stringify(event)});
      queueMicrotask(()=>{ws.onopen();voiceSays({details:{size:1,profile:'CPU-Light',packages:[]}});voiceSays({ready:'CPU-Light'})});
      return ws;
    }
  };
  // Say one sentence: the level that the microphone reports, then the words.
  window.speak=(text,seconds=1.3,talking=false)=>new Promise(done=>{
    const start=performance.now();
    if(talking)voiceSays({generation:voiceGeneration,hearing:voiceMark});
    const timer=setInterval(()=>{
      const t=(performance.now()-start)/1000,on=t<seconds;
      const level=on?.03+.16*Math.abs(Math.sin(t*8.5))*(.6+.4*Math.sin(t*3.1)):0;
      microphone.onmessage({data:{generation:voiceGeneration,level,pcm:new Uint8Array([on?1:0,0]).buffer}});
      if(on)return;
      clearInterval(timer);
      if(talking)voiceSays({generation:voiceGeneration,hearing:null});
      voiceSays({generation:voiceGeneration,text,mark:window.voiceMark});done(true);
    },40);
  });
  return true;
})()
"""

TALKS = {
    "AmberCurie": [["user", "Is the release ready to go out?"],
                   ["assistant", "Two checks are still running. The changelog and the screenshots are done."]],
    "PatientFaraday": [["user", "Check the keyboard shortcuts."],
                       ["assistant", "All 24 shortcuts work. I am writing the notes now."]],
}
REPLIES = {
    "AmberCurie": ["The phone layout and the link check. Both should finish in ten minutes.",
                   "The link check is the slow one. Faraday can take the phone layout."],
    "PatientFaraday": ["Sure. I will take the phone layout and report back in five minutes."],
}


class Recorder:
    """Collect the frames of a clip while the scene runs in this thread."""

    def __init__(self, camera):
        self.camera, self.page = camera, camera.page
        self.frames, self.pointer, self.shots = [], [], []

    def drain(self, seconds):
        end = time.monotonic() + seconds
        while (left := end - time.monotonic()) > 0:
            try:
                packet = json.loads(self.page.socket.recv(timeout=left))
            except TimeoutError:
                return
            self.keep(packet)

    def keep(self, packet):
        if packet.get("method") != "Page.screencastFrame":
            return
        event = packet["params"]
        self.page.socket.send(json.dumps(dict(id=next(self.page.sequence), method="Page.screencastFrameAck",
                                              params=dict(sessionId=event["sessionId"]))))
        self.frames.append((time.monotonic(), base64.b64decode(event["data"])))

    def call(self, method, **params):
        request = next(self.page.sequence)
        self.page.socket.send(json.dumps(dict(id=request, method=method, params=params)))
        end = time.monotonic() + 15
        while True:
            packet = json.loads(self.page.socket.recv(timeout=max(.01, end - time.monotonic())))
            if packet.get("id") == request:
                if "error" in packet:
                    raise RuntimeError(f"{method}: {packet['error']}")
                return packet["result"]
            self.keep(packet)

    def js(self, source, wait=False):
        result = self.call("Runtime.evaluate", expression=source, returnByValue=True, awaitPromise=wait, userGesture=True)
        if "exceptionDetails" in result:
            raise RuntimeError(result["result"].get("description"))
        return result["result"].get("value")

    def until(self, condition, seconds=8):
        end = time.monotonic() + seconds
        while not self.js(f"Boolean({condition})"):
            if time.monotonic() > end:
                raise RuntimeError(f"The scene did not reach: {condition}")
            self.drain(.08)

    def start(self, format="jpeg"):
        width, height = self.camera.size
        self.call("Page.startScreencast", format=format, quality=92, maxWidth=width, maxHeight=height, everyNthFrame=1)

    def stop(self):
        self.call("Page.stopScreencast")
        self.ended = time.monotonic()

    def look(self, area, ease=.45):
        """From now on, frame this area of the page: (left, top, width) in CSS pixels."""
        self.shots.append((time.monotonic(), area, ease))

    def point(self, selector):
        return self.js(f"(()=>{{const r=document.querySelector({json.dumps(selector)}).getBoundingClientRect();"
                       "return [r.left+r.width/2,r.top+r.height/2]})()")

    def move(self, to, seconds=.45, *, drag=False):
        begin = time.monotonic()
        origin = self.pointer[-1][1] if self.pointer else (to[0] + 120, to[1] + 90)
        while True:
            u = min(1, (time.monotonic() - begin) / seconds)
            e = u * u * (3 - 2 * u)
            x, y = (a + (b - a) * e for a, b in zip(origin, to))
            self.call("Input.dispatchMouseEvent", type="mouseMoved", x=x, y=y,
                      **(dict(button="left", buttons=1) if drag else {}))
            self.pointer.append((time.monotonic(), (x, y), drag))
            if u == 1:
                return
            self.drain(.03)

    def press(self, kind):
        x, y = self.pointer[-1][1]
        self.call("Input.dispatchMouseEvent", type=kind, x=x, y=y, button="left", clickCount=1)
        self.pointer.append((time.monotonic(), (x, y), kind == "mousePressed"))

    def click(self, selector, seconds=.45):
        self.move(self.point(selector), seconds)
        # A control can shift while the pointer is on its way.
        while max(abs(a - b) for a, b in zip(self.point(selector), self.pointer[-1][1])) > 1:
            self.move(self.point(selector), .15)
        self.press("mousePressed")
        self.drain(.09)
        self.press("mouseReleased")

    def mark(self, image, x, y, pressed, zoom):
        draw_pointer(image, x, y, pressed, zoom)

    def pictures(self, size, *, step=.1):
        """Sample the recording, frame each picture, and draw the pointer that headless Chrome leaves out."""
        begin, end = self.shots[0][0], self.ended
        result, index, clock = [], 0, begin
        while clock < end:
            while index + 1 < len(self.frames) and self.frames[index + 1][0] <= clock:
                index += 1
            area = self.shots[0][1]
            for at, target, ease in self.shots[1:]:
                u = min(1, max(0, (clock - at) / ease))
                u = u * u * (3 - 2 * u)
                area = tuple(a + (b - a) * u for a, b in zip(area, target))
            pointer = [p for p in self.pointer if p[0] <= clock][-1:] if self.pointer else []
            key = (index, tuple(round(v, 1) for v in area), pointer[0][1:] if pointer else None)
            if result and result[-1][0] == key:
                result[-1][2] += step
            else:
                image = Image.open(io.BytesIO(self.frames[index][1])).convert("RGB")
                ratio = image.width / (self.camera.size[0] / self.camera.scale)
                left, top, width = (v * ratio for v in area)
                height = width * size[1] / size[0]
                left = max(0, min(left, image.width - width))
                top = max(0, min(top, image.height - height))
                height = min(height, image.height - top)
                image = image.resize(size, Image.Resampling.LANCZOS, box=(left, top, left + width, top + height))
                if pointer and clock - pointer[0][0] < 1.6:
                    zoom = size[0] / width * ratio
                    self.mark(image, *((p * ratio - o) * size[0] / width for p, o in zip(pointer[0][1], (left, top))),
                              pointer[0][2], min(1.5, max(1, zoom)))
                result.append([key, image, step])
            clock += step
        return [(image, round(hold * 1000)) for _, image, hold in result]


def draw_pointer(image, x, y, pressed, zoom):
    pen = ImageDraw.Draw(image, "RGBA")
    if pressed:
        pen.ellipse((x - 15 * zoom, y - 15 * zoom, x + 15 * zoom, y + 15 * zoom), outline=(242, 182, 90, 230), width=3)
    shape = [(0, 0), (0, 17), (4, 13.2), (7, 20), (10, 18.7), (7.1, 12.2), (12.4, 12.2)]
    pen.polygon([(x + a * zoom, y + b * zoom) for a, b in shape], fill="#ece5d6", outline="#0b0d11")


def open_voice(camera, url):
    """Open the three-machine cockpit with the made-up microphone and conversations."""
    camera.scale = 2
    camera.resize(*VIEWPORT)
    camera.page.call("Page.addScriptToEvaluateOnNewDocument", source=(
        f"window.demoTalks={json.dumps(TALKS)};window.demoReplies={json.dumps(REPLIES)};" + FAKE_VOICE))
    open_machines(camera, url, 330)
    for name, word in (("PatientFaraday", "shortcuts"), ("AmberCurie", "release")):
        camera.click(f"#roster [data-name={name}]")
        camera.wait(f"document.querySelector('.conversation-text')?.textContent.includes('{word}')")
        read_full(camera.js)
    camera.wait("document.querySelector('#voiceStart').offsetWidth>0")
    time.sleep(2)


def read_full(js):
    """Give Reader the whole center pane."""
    js("if(!document.querySelector('.screen').classList.contains('conversation-full'))document.querySelector('.conversation-expand').click()")


def composer_view(camera, width):
    """A close view of the composer with the conversation above it."""
    left, top, right, bottom = camera.rect(".promptbar")
    height = width * SIZE[1] / SIZE[0]
    return (left + right - width) / 2, bottom + 10 - height, width


def save_voice(camera, gallery, url):
    """Dictate, switch to Converse from the gear, then talk to whoever is in the center pane."""
    open_voice(camera, url)
    whole = (0, 0, VIEWPORT[0])
    film = Recorder(camera)
    film.start()
    film.drain(.3)
    film.look(whole)
    film.drain(.7)
    film.move(film.point("#voiceStart"), .6)
    film.click("#voiceStart", .05)
    film.until("voiceStatus.textContent==='Listening'")
    near = composer_view(camera, 668)
    film.look(near, .6)
    film.js("void speak('Which checks are still open?',1.4)")
    film.until("promptInput.value")
    film.drain(.7)
    film.click("#promptSend")
    film.until("[...document.querySelectorAll('.conversation-text')].some(e=>e.textContent.includes('ten minutes'))")
    film.drain(1)
    film.click("#voiceLanguage")
    film.until("!voiceDetails.hidden")
    film.drain(.7)
    film.move(film.point("#voiceTalk"), .4)
    film.drain(.7)
    film.click("#voiceTalk", .05)
    film.until("voiceDock.hasAttribute('data-converse')")
    film.drain(.7)
    film.js("void speak('Who can help with the slow one?',1.5,true)")
    film.until("voiceStatus.textContent==='Speaking'", 12)
    film.until("voiceStatus.textContent!=='Speaking'")
    film.drain(.3)
    film.look((0, whole[1] + 60, 940), .5)
    film.drain(.4)
    film.click("#roster [data-name=PatientFaraday] .cname", .6)
    film.until("voiceTo.title.includes('PatientFaraday')")
    read_full(film.js)
    film.drain(.35)
    film.move((760, 330), .35)
    film.look(composer_view(camera, 668), .5)
    film.drain(.5)
    film.js("void speak('Can you take the phone layout?',1.5,true)")
    film.until("voiceStatus.textContent==='Speaking'", 12)
    film.drain(1.9)
    film.stop()
    save_clip(gallery.root / GUIDES / "voice-converse.gif", film.pictures(SIZE))


def save_voice_stills(camera, gallery, url):
    """The options behind the gear, and the scientist voices in Settings."""
    open_voice(camera, url)
    film = Recorder(camera)
    film.click("#voiceStart")
    film.until("voiceStatus.textContent==='Listening'")
    film.click("#voiceLanguage")
    film.until("!voiceDetails.hidden")
    film.move((700, 300), .1)
    film.js("void speak('',30)")
    film.drain(1.5)
    left, _, right, bottom = camera.rect(".promptbar")
    top = camera.rect("#voiceDetails")[1]
    camera.shot().crop(tuple(round(v * 2) for v in (right - 660, top - 24, right + 12, bottom + 12))).save(
        still_path(gallery, "voice-options.png"), optimize=True)
    film.click("#voiceClose")
    camera.resize(VIEWPORT[0], 840)
    film.js("[...document.querySelectorAll('button')].find(b=>b.id==='settingsBtn'||/^Settings/.test(b.ariaLabel||b.title||''))?.click();"
            "if(!settingsPopover.matches(':popover-open'))settingsPopover.showPopover();"
            "[...document.querySelectorAll('.settings-rail-item')].find(b=>b.textContent.trim()==='Voice').click()")
    film.until("!scientistBody.hidden")
    film.js("document.querySelector('#scientistFaces [data-name=Curie]').click();scientistRow.scrollIntoView({block:'start'})")
    film.until("[...document.querySelectorAll('#scientistFaces img')].filter(i=>i.complete&&i.naturalWidth).length>30")
    film.drain(1)
    area = camera.rect("#settingsPopover")
    camera.shot().crop(tuple(round(v * 2) for v in area)).save(still_path(gallery, "scientist-voices.png"), optimize=True)


def still_path(gallery, name):
    output = gallery.root / GUIDES / name
    output.parent.mkdir(parents=True, exist_ok=True)
    return output


# Made-up scores between 0 and 1 for the work of the dragged agent.
SIMILAR = {"NimbleTuring": .46, "Orion": .38, "Lyra": .21, "AmberCurie": .12, "Vega": .07,
           "QuietNoether": .04, "BoldHopper": .03, "SwiftBell": .02}


def save_similarity(camera, gallery, url):
    """Drag a face in Mini: agents with similar work stay bright and show their scores."""
    camera.scale = 2
    camera.resize(*VIEWPORT)
    camera.page.call("Page.addScriptToEvaluateOnNewDocument", source=f"""
      (()=>{{
        const nextFetch=window.fetch,scores={json.dumps(SIMILAR)};
        window.fetch=async(url,...rest)=>{{
          const address=new URL(String(url?.url??url),location.href);
          if(address.searchParams.get('similarity')!=='only')return nextFetch(url,...rest);
          const keys=[...document.querySelectorAll('#orrery [data-label-for]')].map(e=>e.dataset.labelFor);
          const mine=keys.find(key=>key.includes('PatientFaraday'));
          return Response.json({{similarity:{{version:'demo',eligible:keys,pairs:keys.filter(key=>key!==mine)
            .map(key=>[mine,key,scores[Object.keys(scores).find(name=>key.includes(name))]??.02])}}}});
        }};
      }})();""")
    open_machines(camera, url, 430, reader=False)
    camera.wait("document.querySelectorAll('#orrery [data-label-for]').length>=9")
    camera.click("#roster [data-name=AmberCurie]")
    left, top, right, bottom = camera.rect("#orrery")
    film = Recorder(camera)
    # Widen the right side with its own handle, so that the graph fills the frame.
    film.pointer.append((0, (left - 3, 380), False))
    film.move((left - 3, 380), .1)
    film.press("mousePressed")
    film.move((left - 255, 380), .5, drag=True)
    film.press("mouseReleased")
    film.move((700, 700), .1)
    film.drain(7)
    film.js("""document.dispatchEvent(new CustomEvent('oc:telemetry-netparams',{detail:{reset:false,
      params:{...JSON.parse(localStorage.getItem('oc-telemetry-netparams')),SIM_SHOW:1}}}))""")
    where = ("(()=>{const m=document.querySelector('#orrery [data-label-for=PatientFaraday]').getScreenCTM();return [m.e,m.f]})()")
    left, top, right, bottom = camera.rect("#orrery")
    width = max(right - left + 16, (bottom - top + 16) * SIZE[0] / SIZE[1])
    near = ((left + right - width) / 2, top - 8, width)
    film.start()
    film.drain(.3)
    film.look((0, 0, VIEWPORT[0]))
    film.drain(.9)
    film.look(near, .7)
    x, y = film.js(where)
    film.move((x, y), .9)
    film.drain(.4)
    film.press("mousePressed")
    film.drain(.12)
    x, y = x - 40, y - 42
    film.move((x, y), .9, drag=True)
    # A held face keeps moving a little, as a hand does.
    for step in range(1, 9):
        film.move((x + 7 * math.sin(step), y - 5 + 5 * math.cos(step)), .24, drag=True)
    film.press("mouseReleased")
    film.move((x + 100, y + 92), .5)
    film.drain(1.1)
    film.stop()
    save_clip(gallery.root / GUIDES / "mini-similarity.gif", film.pictures(SIZE, step=.14), lossy=80, colors=128)


def save_clip(output, pictures, *, lossy=30, colors=224):
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as directory:
        folder = Path(directory)
        lines = []
        for index, (image, hold) in enumerate(pictures):
            image.save(folder / f"{index:04}.png")
            lines.append(f"file '{index:04}.png'\nduration {hold / 1000:.3f}\n")
        lines.append(f"file '{len(pictures) - 1:04}.png'\n")
        (folder / "list.txt").write_text("".join(lines), encoding="utf-8")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-i", folder / "list.txt", "-filter_complex",
                        f"[0]split[a][b];[a]palettegen=max_colors={colors}:stats_mode=full[p];[b][p]paletteuse=dither=none:diff_mode=rectangle",
                        "-fps_mode", "vfr", "-loop", "0", folder / "clip.gif"], check=True)
        subprocess.run(["gifsicle", "-O3", f"--lossy={lossy}", folder / "clip.gif", "-o", output], check=True)
    print(f"{output} {output.stat().st_size / 1e6:.2f} MB, {sum(h for _, h in pictures) / 1000:.1f} s", flush=True)
