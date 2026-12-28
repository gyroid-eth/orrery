"""Reader and composer checks on an isolated CDP cockpit with synthetic audio."""
import json

import pytest

from test_conversation_review_regressions import cockpit, open_agents_fixture

TAG = " [Voice 675e3b51 · Reply briefly in spoken language.]"
GUIDANCE_TAG = (
    ' [Voice 675e3b51 · Reply briefly in spoken language. Converse mode: reply in 1-3 spoken sentences '
    'of plain text with no markdown, lists, symbols, or code, using natural spoken phrasing such as '
    'katakana for English terms in Japanese. Before searching or running tools, say a short phrase like '
    '"Let me check." in the user\'s language first so the user does not wait in silence.]'
)
INTERRUPTED_TAG = (
    " [Voice 675e3b51 · Reply briefly in spoken language. Previous spoken reply was interrupted; "
    "treat any unplayed part as unheard.]"
)
OTHER_TAG = " [Voice 675e3b51 · Other custom guidance.]"


@pytest.mark.parametrize("cockpit", [False, "reply-demo"], indirect=True)
def test_voice_display(cockpit, request):
    js, wait = open_agents_fixture(cockpit, {"Example": "codex"})
    messages = [
        "Fixture Person review" + TAG,
        "Fixture Person quoted" + TAG + " here",
        "[Sticker] Question" + TAG,
        "Unfinished" + TAG[:-1],
        "Wrong" + TAG.replace("675e", "675E"),
        'Reference: Example · user | Recorded message: 1 | Quote: "Original Fixture Person" | Reply: Answer' + TAG,
        "<bash-input>pwd</bash-input>" + TAG,
        "Another" + TAG,
        "Mail" + TAG,
        "Cut" + TAG,
        "Twice" + TAG + TAG,
        "Fixture Person initial" + GUIDANCE_TAG,
        "Fixture Person resumed" + INTERRUPTED_TAG,
        'Reference: Example · user | Recorded message: 1 | Quote: "Original Fixture Person" | Reply: Initial' + GUIDANCE_TAG,
        "Quoted initial" + GUIDANCE_TAG + " mid",
        "Custom tag" + OTHER_TAG,
    ]
    events = [dict(id=str(i + 1), kind="mail" if i == 8 else "text",
                   truncated=i == 9, role="assistant" if i == 7 else "user",
                   text=text, ts="2026-01-01T10:42:00Z") for i, text in enumerate(messages)]
    js("""OrreryConversationSource.Source.prototype.read=async()=>({
        mode:'cursor',after:'end',events:""" + json.dumps(events) + """});
        openFixtureAgent('Example');finishAgentAttach('Example',1);conversationView.open()""")
    wait("document.querySelectorAll('.conversation-event').length>=16")
    assert js("document.querySelectorAll('.conversation-voice-source').length") == 6
    assert js("OrreryDemo.on") == (request.node.callspec.params["cockpit"] == "reply-demo")
    assert js("Array.from(document.querySelectorAll('.conversation-voice .conversation-text'))[2].textContent") == "Twice" + TAG
    assert js("document.querySelectorAll('.conversation-voice')[3].querySelector('.conversation-text').textContent.endsWith('initial')")
    assert js("document.querySelectorAll('.conversation-voice')[4].querySelector('.conversation-text').textContent.endsWith('resumed')")
    assert js("document.querySelector('[data-event-id=\"15\"] .conversation-text').textContent") == "Quoted initial" + GUIDANCE_TAG + " mid"
    assert js("document.querySelector('[data-event-id=\"16\"] .conversation-text').textContent") == "Custom tag" + OTHER_TAG
    assert js("document.querySelector('.conversation-reference-body .conversation-text').textContent") == "Answer"
    assert js("document.querySelector('.conversation-reference-link').innerText.includes('Original')")
    assert js("""(()=>{
      const rows=document.querySelectorAll('.conversation-voice');
      for(const row of [rows[0], rows[3], rows[4]]){
        const button=row.querySelector('button');
        button.click();
        const r=document.createRange();r.selectNodeContents(row);
        const s=getSelection();s.removeAllRanges();s.addRange(r);
        const data=new DataTransfer();
        row.dispatchEvent(new ClipboardEvent('copy',{clipboardData:data,bubbles:true,cancelable:true}));
        const copied=data.getData('text/plain')||String(s);
        if(row.textContent.includes('[Voice')||button.outerHTML.includes('675e3b51')||
           button.getAttribute('aria-expanded')!=='true'||getComputedStyle(button).userSelect!=='none'||
           copied.trim()!==row.querySelector('.conversation-text').textContent.trim()||
           (OrreryDemo.on&&copied.includes('Fixture Person')))return false;
      }
      return true;
    })()""")
    js("""document.dispatchEvent(new CustomEvent('oc:prompt-sending',{detail:{
      name:'Example',attemptId:'test',text:""" + json.dumps(messages[5]) + """}}))""")
    js("""document.dispatchEvent(new CustomEvent('oc:prompt-sending',{detail:{
      name:'Example',attemptId:'test-guidance',text:""" + json.dumps(messages[11]) + """}}))""")
    js("""document.dispatchEvent(new CustomEvent('oc:prompt-sending',{detail:{
      name:'Example',attemptId:'test-interrupted',text:""" + json.dumps(messages[12]) + """}}))""")
    wait("document.querySelectorAll('.conversation-submission .conversation-voice-source').length>=3")
    assert js("Array.from(document.querySelectorAll('.conversation-submission')).every(el=>!el.textContent.includes('[Voice'))")

    if js("OrreryDemo.on"):
        wait("Array.from(document.querySelectorAll('.conversation-submission')).every(el=>!el.textContent.includes('Fixture Person'))")
        js("""window.copyRow=selector=>{
          const row=document.querySelector(selector), range=document.createRange();
          range.selectNodeContents(row);
          const selection=getSelection();selection.removeAllRanges();selection.addRange(range);
          const data=new DataTransfer();
          row.dispatchEvent(new ClipboardEvent('copy',{clipboardData:data,bubbles:true,cancelable:true}));
          return data.getData('text/plain')||String(selection);
        }""")
        for selector in ('.conversation-event.conversation-has-reference', '.conversation-submission', '[data-event-id="14"]'):
            copied = js("copyRow(" + json.dumps(selector) + ")")
            assert "Original" in copied and ("Answer" in copied or "Initial" in copied)
            assert "Fixture Person" not in copied and "[Voice" not in copied
        assert "Fixture Person quoted" in js("copyRow('[data-event-id=\"2\"]')")


def test_voice_display_with_an_image(cockpit):
    js, wait = open_agents_fixture(cockpit, {"Example": "codex"})
    upload = "\n\n./.orrery-input-images/" + "a" * 32 + ".png"
    texts = {"1": ("What is this?" + TAG, ""), "2": ("And this?" + GUIDANCE_TAG, "\n[image attachment]")}
    events = [dict(id=key, kind="text", role="user", text=text + upload + mark, input_display_text=text + mark,
                   input_images=True, **(dict(input_image_marker="suffix", input_image_count=1) if mark else {}), ts="2026-01-01T10:42:00Z")
              for key, (text, mark) in texts.items()]
    js("""OrreryConversationSource.Source.prototype.read=async()=>({
        mode:'cursor',after:'end',events:""" + json.dumps(events) + """});
        openFixtureAgent('Example');finishAgentAttach('Example',1);conversationView.open()""")
    wait("document.querySelectorAll('.conversation-event').length>=2")
    assert js("document.querySelectorAll('.conversation-voice-source').length") == 2
    assert js("Array.from(document.querySelectorAll('.conversation-event')).every(el=>!el.textContent.includes('[Voice'))")


VOICE_STUBS = """window.AudioContext=class{
  audioWorklet={addModule:async()=>{}};
  async resume(){} async close(){}
  createMediaStreamSource(){return {connect(){}}}
  get currentTime(){return performance.now()/1000}
  async decodeAudioData(){
    const samples=new Float32Array(160000).fill(.15);
    return {sampleRate:16000,length:samples.length,getChannelData:()=>samples}
  }
  createBufferSource(){return {connect(){},start(){},stop(){window.interrupted=true}}}
};
window.AudioWorkletNode=class{
  port={postMessage:msg=>window.generation=msg.generation};
  constructor(){window.capture=this.port}
  connect(){} disconnect(){}
};
Object.defineProperty(navigator,'mediaDevices',{value:{getUserMedia:async()=>({
  getTracks:()=>[],getAudioTracks:()=>[{getSettings:()=>({echoCancellation:true})}]})}});
const nativeFetch=window.fetch;
window.fetch=(u,...args)=>u==='/voice/session'?Promise.resolve(Response.json({ticket:'fixture'})):nativeFetch(u,...args);
const NativeSocket=window.WebSocket;
window.WebSocket=class extends NativeSocket{
 constructor(url,...args){
   if(!url.includes('/voice/ws'))return new NativeSocket(url,...args);
   const ws={readyState:1,close(){},send(s){
     if(s==='tts:on')queueMicrotask(()=>emit({tts:'ready'}));
     if(typeof s==='string'&&s.startsWith('tts:say:')){
       const data=new ArrayBuffer(8);
       new DataView(data).setUint32(0,generation);
       queueMicrotask(()=>ws.onmessage({data}));
     }
   }};
   window.emit=value=>ws.onmessage({data:JSON.stringify(value)});
   window.finishStartup=()=>emit({ready:'CPU-Light'});queueMicrotask(()=>ws.onopen());
   return ws;
 }
};
"""


def start_voice(cockpit, *, focus_start=False, agents=("Example",)):
    js, wait, _, _, _ = cockpit
    open_agents_fixture(cockpit, dict.fromkeys(agents, "codex"), reader_enabled=False)
    js("openFixtureAgent('Example');finishAgentAttach('Example',1)")
    # Keep the real composer target, including the pane used by the Reader's pin cards.
    js(VOICE_STUBS + """sessionGroups.get('Example').incarnation='fixture';
      currentAgentNamed('Example').provider='local';""")
    if focus_start:
        js("voiceStart.focus()")
    js("voiceStart.click()")
    wait("typeof finishStartup==='function'")


def test_fold_controls(cockpit):
    js, wait, client, _, _ = cockpit
    start_voice(cockpit)
    js("voiceTalk.click()")
    folded = "voiceDock.hasAttribute('data-folded')"
    wait(folded)
    js("""window.originalField=promptInput;promptInput.focus();
        promptInput.dispatchEvent(new CompositionEvent('compositionstart'))""")
    assert js("promptInput.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true,cancelable:true}))")
    assert js("document.activeElement===promptInput&&!voiceDock.hidden&&voiceTalk.getAttribute('aria-pressed')==='true'")
    js("""promptInput.dispatchEvent(new CompositionEvent('compositionend'));promptInput.blur();finishStartup()""")
    wait("voiceStatus.textContent==='Listening'&&Date.now()-promptComposedAt>=75")
    js("voiceFold.focus()")

    def key(name, code, text=""):
        client.call("Input.dispatchKeyEvent", type="keyDown", key=name, windowsVirtualKeyCode=code, text=text)
        client.call("Input.dispatchKeyEvent", type="keyUp", key=name, windowsVirtualKeyCode=code)

    for name, code, text in [("Enter", 13, "\r"), (" ", 32, " ")]:
        key(name, code, text)
        assert js("document.activeElement===promptInput"), (name, js("[document.activeElement.id,voiceFold.offsetWidth,voiceDock.outerHTML.slice(0,120)]"))
        assert not js(folded)
        key("Escape", 27)
        wait(folded)
        assert js("document.activeElement===voiceFold")
    key("a", 65, "a")
    assert js("promptInput.value") == "a"
    key("Escape", 27)
    assert js("promptInput.value==='a'&&document.activeElement===voiceTalk&&voiceTalk.offsetWidth>0")
    assert not js(folded)
    js("""promptInput.value='';promptInput.dispatchEvent(new Event('input'));
        promptInput.dispatchEvent(new CompositionEvent('compositionstart'))""")
    assert not js(folded)
    js("promptInput.dispatchEvent(new CompositionEvent('compositionend'))")
    wait(folded)
    js("promptFiles.addPaths(['/fixture/note.txt'])")
    assert not js(folded)
    js("promptFiles.clear();promptInput.closest('.promptbar').classList.add('has-conversation-reference')")
    wait("!"+folded)
    js("promptInput.closest('.promptbar').classList.remove('has-conversation-reference')")
    wait(folded)
    js("voiceDict.click()")
    assert js("originalField===promptInput") and not js(folded)
    js("voiceTalk.click()")
    wait("voiceStatus.textContent==='Listening'&&voiceTalk.getAttribute('aria-pressed')==='true'")
    js("voiceClose.click()")
    assert js("voiceDock.hidden&&voiceStart.offsetWidth>0")


def test_voice_footer(cockpit):
    js, wait, client, _, _ = cockpit
    # The fixture has no gateway to say which speech a transcript belongs to.
    js("localStorage.setItem('oc-voice-follow-pane','0')")
    start_voice(cockpit)
    js("loadCockpitAsset('script','src','conversation_source.js')")
    js("""sameSteerTarget=()=>true;
composerVocabulary=()=>({program:'codex'});
sendPreparedPrompt=async(records,text)=>{window.sent=text;return [{status:'accepted'}]};
window.OrreryConversationSource.Source.prototype.read=async(name,{after})=>{
  if(!after)return {after:'start',events:[]};
  return new Promise(resolve=>window.reply=()=>resolve({after:'end',events:[
    {id:'1',kind:'text',role:'user',text:sent},{id:'2',kind:'text',role:'assistant',text:'Ready.'}]}));
};
emit({details:{size:1,profile:'CPU-Light',packages:[]}});finishStartup();
      window.footerGeometry=()=>[voiceDict,voiceTalk,voiceWave,voiceStatus,voiceInfo,
        voiceLanguage,voiceClose,promptClip,voiceFold].map(el=>{
          const r=el.getBoundingClientRect();
          return [r.left,r.top+r.height/2,r.width];
        });
      window.pulse=level=>capture.onmessage({data:{generation:0,level,pcm:new ArrayBuffer(2)}});
      window.hasBars=()=>{
        const {width,height}=voiceWave;
        const pixels=voiceWave.getContext('2d').getImageData(0,0,width,height).data;
        const ink=x=>pixels[4*(height/4*width+x)+3]>0;
        return ink(4)&&ink(width-4);
      };
      window.card=document.querySelector('.prompt-card');
      window.bar=card.closest('.promptbar');
      promptTarget.textContent=promptTarget.title='Long recipient '.repeat(10);
      pulse(.15)""")
    wait("voiceStatus.textContent==='Listening'")

    def check_stop(label):
        assert js("""[voiceClose.title,voiceClose.getAttribute('aria-label'),
            OrreryTooltip.resolveLabel(voiceClose)]""") == [label] * 3
        assert js("""voiceClose.offsetWidth>0&&
            (voiceDock.hasAttribute('data-converse')?voiceClose.querySelector(voiceDock.hasAttribute('data-speaking')?'rect':'.voice-hangup'):voiceClose.querySelector('.voice-mic')).getBoundingClientRect().width>0""")

    check_stop("Stop listening")
    assert js("hasBars()&&voiceWave.offsetWidth>0&&voiceClose.contains(voiceWave)&&voiceDetails.hidden")
    assert js("voicePlay.offsetWidth===0&&voiceAuto.offsetWidth===0&&voiceLanguage.offsetWidth>0")
    assert js("promptTarget.scrollWidth>promptTarget.clientWidth")
    send_left = js("promptSend.getBoundingClientRect().left")
    height = js("bar.offsetHeight")
    assert js("voiceLine.closest('.prompt-footer')&&voiceLine.offsetTop===promptSend.offsetTop")
    width = js("promptInput.offsetWidth")
    js("pulse(0)")
    assert not js("hasBars()")
    client.call("Emulation.setEmulatedMedia", features=[{"name": "prefers-reduced-motion", "value": "reduce"}])
    js("pulse(.2)")
    assert not js("hasBars()")
    client.call("Emulation.setEmulatedMedia", features=[])
    js("voiceLanguage.click()")
    assert js("!voiceDetails.hidden&&voicePlay.offsetWidth>0&&voiceAuto.offsetWidth>0")
    assert js("bar.offsetHeight") == height
    js("voiceAuto.click()")
    assert js("voiceAuto.getAttribute('aria-pressed')==='true'&&voiceDetails.hidden&&voiceAuto.offsetWidth>0")
    js("voiceAuto.click()")
    assert js("voiceAuto.getAttribute('aria-pressed')==='false'")
    js("voiceLanguage.click();voiceOptions.querySelector('[data-language=en]').click()")
    assert js("voiceCode.textContent==='EN'&&voiceOptions.hidden")
    js("voiceLanguage.click();voiceOptions.querySelector('[data-language=auto]').click();voiceLanguage.click();voiceTalk.click()")
    wait("voiceDock.hasAttribute('data-folded')&&voiceStatus.textContent==='Listening'")
    js("Promise.all(card.getAnimations({subtree:true}).map(a=>a.finished)).then(()=>true)")
    # Converse names both sides in place of the waveform and the status word.
    js("""window.footerGeometry=()=>[voiceDict,voiceTalk,voiceLanguage,voiceClose,voiceTo,promptClip,voiceFold].map(el=>{
        const r=el.getBoundingClientRect();
        return [r.left,r.top+r.height/2,r.width];
      })""")
    positions = js("footerGeometry()")
    assert js("[voiceWave,document.querySelector('.prompt-meta')].every(el=>el.offsetWidth===0)&&voiceStatus.offsetWidth===1")
    assert js("voiceTo.title.startsWith('You are talking to ')&&voiceNow.hidden&&voiceNext.children.length===0")
    # When folded, the editor key takes the send position.
    assert js("voiceFold.getBoundingClientRect().left") == send_left
    assert all(width > 0 for _, _, width in positions)
    assert max(y for _, y, _ in positions) - min(y for _, y, _ in positions) <= 1
    assert js("voiceCode.textContent==='Auto'")
    check_stop("Stop listening")
    js("emit({generation,text:'Hello'})")
    wait("voiceStatus.textContent==='Thinking'&&typeof reply==='function'")
    assert js("footerGeometry()") == positions
    check_stop("Stop voice")
    js("reply()")
    wait("voiceStatus.textContent==='Speaking'&&voiceClose.offsetWidth>0&&voiceNow.offsetWidth>0")
    assert js("voiceNow.title.endsWith(' is speaking. Click to open')&&voiceNowName.innerText.length>0")
    assert js("footerGeometry()") == positions
    check_stop("Interrupt reply")
    js("voiceClose.click()")
    wait("interrupted&&!voiceDock.hidden&&voiceStatus.textContent==='Listening'")
    assert js("footerGeometry()") == positions
    wait("voiceNow.hidden")
    check_stop("Stop listening")
    js("voiceDict.click()")
    assert js("voiceTo.offsetWidth===0&&voiceSeat.offsetWidth===0&&voiceWave.offsetWidth>0")
    for size in (680, 450, 390, 382, 340):
        js(f"bar.style.width='{size}px'")
        assert js("""[voiceClose,voicePicker]
          .every((el,i,list)=>{
            const r=el.getBoundingClientRect(),prev=list[i-1]?.getBoundingClientRect();
            return r.width>0&&r.right<=voiceLine.getBoundingClientRect().right&&
              (!prev||prev.right<=r.left||prev.bottom<=r.top);
          })"""), size
        assert js("voiceStatus.offsetWidth>0&&voiceLine.offsetTop+voiceLine.offsetHeight/2===promptSend.offsetTop+promptSend.offsetHeight/2"), size
    js("bar.style.width='';voiceClose.click()")
    assert js("voiceDock.hidden&&voiceStart.offsetWidth>0")
    assert js("promptInput.offsetWidth") == width
    assert js("bar.offsetHeight") == height


def test_dictation_picker_keyboard_and_errors(cockpit):
    js, wait, client, _, _ = cockpit
    start_voice(cockpit)
    js("""window.bar=promptInput.closest('.promptbar');bar.style.width='382px';
      emit({details:{size:1,profile:'CPU-Light',packages:[]}});finishStartup()""")
    wait("voiceStatus.textContent==='Listening'")
    assert js("voiceStatus.offsetWidth>0&&voiceClose.contains(voiceStatus)")
    assert js("voiceLanguage.getAttribute('aria-label')==='Voice options'")
    assert js("voicePlay.getAttribute('aria-label')==='Read agent replies aloud: Off'")

    def key(name, code):
        client.call("Input.dispatchKeyEvent", type="keyDown", key=name, windowsVirtualKeyCode=code, text="\r" if code == 13 else "")
        client.call("Input.dispatchKeyEvent", type="keyUp", key=name, windowsVirtualKeyCode=code)

    js("voiceLanguage.focus()")
    key("Enter", 13)
    assert js("!voiceDetails.hidden&&document.activeElement===voiceDict")
    key("Tab", 9)
    assert js("document.activeElement===voiceTalk")
    key("Tab", 9)
    assert js("document.activeElement===voicePlay")
    key("Enter", 13)
    assert js("voicePlay.getAttribute('aria-label')==='Read agent replies aloud: On'")
    key("Escape", 27)
    assert js("document.activeElement===voiceLanguage&&voiceDetails.hidden&&!voiceDock.hidden")
    js("voiceLanguage.click();voiceInfo.click()")
    assert js("voiceFacts.offsetHeight>0&&voiceFacts.innerText.includes('even in Demo')")
    js("voiceAuto.click()")
    assert js("voiceDetails.hidden&&voiceAuto.offsetWidth>0&&voiceAuto.getAttribute('aria-pressed')==='true'")
    js("""voiceAuto.click();promptInput.value='A long draft '.repeat(12);
      promptInput.dispatchEvent(new Event('input'))""")
    wait("promptInput.clientHeight>60")
    js("Promise.all(bar.getAnimations({subtree:true}).map(a=>a.finished)).then(()=>true)")
    wait("!promptCard.resizing&&promptInput.clientHeight>=promptInput.scrollHeight")
    js("""window.anchor=()=>[promptInput.offsetWidth, promptSend.offsetLeft, promptSend.offsetTop, bar.offsetHeight]""")
    before = js("anchor()")
    js("voiceLanguage.click();voiceTalk.click()")
    wait("voiceDock.hasAttribute('data-converse')&&voiceStatus.textContent==='Listening'")
    assert js("anchor()") == before
    assert js("voiceFace.offsetWidth>0")
    js("voiceDict.click()")
    assert js("anchor()") == before
    js("emit({error:'Microphone test failure'})")
    assert js("voiceDock.hidden&&voiceStart.offsetWidth>0&&document.querySelector('.toast.error').innerText.includes('Microphone test failure')")


@pytest.mark.parametrize("key,code", [("Enter", 13), (" ", 32)])
def test_start_does_not_arm_stop_before_first_words(cockpit, key, code):
    js, wait, client, _, _ = cockpit
    start_voice(cockpit, focus_start=True)
    js("finishStartup()")
    wait("voiceStatus.textContent==='Listening'")
    for event in ("keyDown", "keyUp"):
        client.call("Input.dispatchKeyEvent", type=event, key=key, windowsVirtualKeyCode=code,
                    text=("\r" if code == 13 else " ") if event == "keyDown" else "")
    assert js("!voiceDock.hidden")
    js("emit({generation:window.generation??0,text:'First words'})")
    wait("promptInput.value==='First words'")


def test_a_language_notice_adds_no_row_in_converse(cockpit):
    js, wait = open_agents_fixture(cockpit, {"Example": "codex"})
    js("openFixtureAgent('Example');finishAgentAttach('Example',1)")
    rows = js("""document.fonts.ready.then(()=>{
      const $=id=>document.getElementById(id),foot=document.querySelector('.prompt-footer'),line=$('voiceLine');
      $('voiceDock').hidden=$('voiceSession').hidden=false;$('voiceDock').toggleAttribute('data-converse',true);
      $('voiceStatus').textContent='Thinking';$('voiceSoundsSwitch').textContent='JA';
      const size=()=>[line.getBoundingClientRect().height,foot.getBoundingClientRect().height,line.scrollWidth-line.clientWidth];
      return ['',600,420,345,318].flatMap(width=>['日本語に聞こえます','Sounds like English'].map(text=>{
        foot.style.width=width?width+'px':'';$('voiceSoundsText').textContent=text;
        $('voiceSounds').hidden=$('voiceSoundsSwitch').hidden=true;const before=size();
        $('voiceSounds').hidden=$('voiceSoundsSwitch').hidden=false;
        const status=$('voiceStatus').getBoundingClientRect(),note=$('voiceSounds').getBoundingClientRect();
        return {width,before,after:size(),under:note.top>=status.bottom-1&&Math.abs(note.left-status.left)<2};
      }));
    })""")
    for row in rows:
        assert row["after"] == row["before"] and row["after"][2] == 0 and row["under"], row


def test_converse_attachment_failure_then_send(cockpit):
    js, wait, *_ = cockpit
    js("localStorage.setItem('oc-voice-follow-pane','0')")
    start_voice(cockpit)
    js.route_uploads()
    js("""voiceTalk.click();
      window.OrreryConversationSource.Source.prototype.read=async()=>({after:'start',events:[]});
      const original=fetch;window.uploadCount=0;
      window.fetch=(url,options)=>url==='/telemetry/prompt-attachment'?
        Promise.resolve(++uploadCount===1?Response.json({error:'image_folder_full'},{status:403}):
          Response.json({path:'./.orrery-input-images/'+'a'.repeat(32)+'.png'})):original(url,options);
      emit({details:{size:1,profile:'CPU-Light',packages:[]}});finishStartup()""")
    wait("voiceStatus.textContent==='Listening'")
    js("""promptFiles.add([new File(['photo'],'view.png',{type:'image/png'})]);
      emit({generation:window.generation??0,text:'Compare this'})""")
    wait("!promptBusy&&promptInput.value==='Compare this'&&!!document.querySelector('#promptFiles .prompt-upload-note.failed')")
    assert not js("packets.some(p=>p.type==='submit-prompt')")
    js.press()
    wait("!promptBusy&&!promptFiles.entries.length")
    sent=js("packets.filter(p=>p.type==='submit-prompt')")
    assert js('uploadCount')==2 and len(sent)==1
    assert 'Compare this' in sent[0]['data'] and sent[0]['data'].count('.orrery-input-images/')==1


def test_words_while_a_photo_is_being_chosen(cockpit):
    js, wait, _, _, _ = cockpit
    # The fixture has no gateway to say which speech a transcript belongs to.
    js("localStorage.setItem('oc-voice-follow-pane','0')")
    start_voice(cockpit)
    js("voiceTalk.click()")
    js("""sameSteerTarget=()=>true;composerVocabulary=()=>({program:'codex'});window.sends=[];
sendPreparedPrompt=async(records,text,compose,valid,entries)=>{sends.push([text.split(' [Voice ')[0],entries.length]);promptFiles.addPaths(['/fixture/late.txt']);return [{status:'accepted'}]};
window.OrreryConversationSource.Source.prototype.read=async()=>({after:'start',events:[]});
promptFilePicker.click=()=>{};window.speak=text=>emit({generation:window.generation??0,text});
emit({details:{size:1,profile:'CPU-Light',packages:[]}});finishStartup()""")
    wait("voiceStatus.textContent==='Listening'")
    for close in ("promptFilePicker.dispatchEvent(new Event('cancel'))", """{
        const data=new DataTransfer();data.items.add(new File(['image'],'a.png',{type:'image/png'}));
        promptFilePicker.files=data.files;promptFilePicker.dispatchEvent(new Event('change'))}"""):
        js("promptClip.click()")
        js("speak('Someone nearby')")
        wait("promptInput.value==='Someone nearby'")
        assert js("sends.length") == 0
        js(close)
        js("promptInput.value='';promptInput.dispatchEvent(new Event('input'))")
    assert js("promptFiles.entries.length") == 1
    js("speak('What is this?')")
    wait("sends.length===1")
    assert js("sends") == [["What is this?", 1]]
    wait("promptFiles.entries.length===1")
    assert js("promptFiles.entries[0].name") == "late.txt"


def test_spoken_words_refused_for_a_new_recipient_say_how_to_send(cockpit):
    js, wait, client, _, _ = cockpit
    start_voice(cockpit, agents=("Example", "Other"))
    js("""finishStartup();window.sends=[];sendPreparedPrompt=async records=>{sends.push(records[0].name);return [{status:'accepted'}];};
      window.said=text=>{emit({generation:window.generation??0,text});};
      window.note=()=>promptVoiceRefusal.hidden?null:promptVoiceRefusalMsg.textContent;
      window.go=name=>{openFixtureAgent(name);if(activeSession()!==name)finishAgentAttach(name,name==='Example'?1:2);}""")
    wait("voiceStatus.textContent==='Listening'")

    def enter():
        for event in ("keyDown", "keyUp"):
            client.call("Input.dispatchKeyEvent", type=event, key="Enter", windowsVirtualKeyCode=13,
                        **({"text": "\r"} if event == "keyDown" else {}))

    def go(name):
        js(f"go('{name}')")
        wait(f"activeSession()==='{name}'")
        js("promptInput.focus()")

    def moved(to):
        return (f"Not sent. The recipient changed from Example to {to}. "
                f"To send to {to}, click the text box, then press Enter.")

    go("Example")
    js("said('Run the tests')")
    wait("promptInput.value==='Run the tests'")
    go("Other")
    enter()
    assert js("note()") == moved("Other")
    # Longer than any toast stays.
    js("new Promise(done=>setTimeout(()=>done(true),4500))")
    assert js("note()") == moved("Other")
    enter()
    assert js("note()") == moved("Other")
    # Back at the first agent Enter would send, so the notice has nothing to say.
    go("Example")
    wait("note()===null")
    go("Other")
    enter()
    assert js("note()") == moved("Other")
    box = js("(()=>{const r=promptInput.getBoundingClientRect();return [r.left+20,r.top+10]})()")
    for event in ("mousePressed", "mouseReleased"):
        client.call("Input.dispatchMouseEvent", type=event, x=box[0], y=box[1], button="left", clickCount=1)
    assert js("note()") is None
    assert js("sends.length") == 0
    enter()
    wait("sends.length===1")
    assert js("sends") == ["Other"]
    # New words for the agent in front start their own draft, and Enter sends it.
    js("promptInput.value=''")
    go("Example")
    js("said('For Example')")
    wait("promptInput.value==='For Example'")
    go("Other")
    enter()
    assert js("note()") == moved("Other")
    js("said('For Other')")
    wait("promptInput.value==='For Other'")
    assert js("note()") is None
    enter()
    wait("sends.length===2")
    # An edit gives the words to the agent in front too.
    js("promptInput.value=''")
    go("Example")
    js("said('One more')")
    wait("promptInput.value==='One more'")
    go("Other")
    enter()
    assert js("note()") == moved("Other")
    client.call("Input.insertText", text="!")
    assert js("note()") is None
    # Typed words were never held back.
    js("promptInput.value='';promptInput.dispatchEvent(new Event('input',{bubbles:true}))")
    go("Example")
    client.call("Input.insertText", text="typed")
    go("Other")
    enter()
    wait("sends.length===3")
    assert js("note()") is None


def test_composer_notice_strips_stack_without_overlap_and_buttons_work(cockpit):
    js, wait, client, _, _ = cockpit
    js("""(() => {
      promptUnconfirmedMsg.textContent='Delivery unconfirmed · check terminal';
      promptVoiceRefusalMsg.textContent='Not sent. The recipient changed from Example to Other. To send to Other, click the text box, then press Enter.';
      promptSteerFallbackMsg.textContent='Current turn refused this message. Send it as a normal queued message instead.';
      promptUnconfirmed.hidden=false;
      promptVoiceRefusal.hidden=false;
      promptSteerFallback.hidden=false;
    })()""")
    for width in (320, 1200):
        client.call("Emulation.setDeviceMetricsOverride", width=width, height=844, deviceScaleFactor=1, mobile=False)
        wait(f"innerWidth==={width}")
        result = js("""(() => {
          const ids=['promptUnconfirmed','promptVoiceRefusal','promptSteerFallback'];
          const rects=ids.map(id=>document.getElementById(id).getBoundingClientRect());
          const overlaps=[];
          for(let i=0;i<rects.length;i++)for(let j=i+1;j<rects.length;j++){
            const a=rects[i],b=rects[j];
            if(a.left<b.right&&a.right>b.left&&a.top<b.bottom&&a.bottom>b.top)overlaps.push([ids[i],ids[j]]);
          }
          const buttons=['promptUnconfirmedAgain','promptUnconfirmedDismiss','promptSteerFallbackSend','promptSteerFallbackDismiss']
            .map(id=>{
              const el=document.getElementById(id),r=el.getBoundingClientRect();
              const hit=document.elementFromPoint(r.left+r.width/2,r.top+r.height/2);
              return {id,ok:Boolean(hit&&el.contains(hit))};
            });
          return {overlaps,buttons};
        })()""")
        assert result["overlaps"] == [], (width, result)
        assert all(item["ok"] for item in result["buttons"]), (width, result)
    # Single visible strip keeps the exact bottom offset (4px above promptbar).
    js("promptVoiceRefusal.hidden=true;promptSteerFallback.hidden=true;")
    gap = js("(()=>{const b=document.querySelector('.promptbar').getBoundingClientRect(),u=promptUnconfirmed.getBoundingClientRect();return Math.round(b.top-u.bottom);})()")
    assert gap == 4


@pytest.mark.parametrize("theme", ["dark", "light"])
def test_send_and_voice_notices_fit_their_contents(cockpit, theme):
    js, wait, client, _, _ = cockpit
    js("OrreryColorTheme.setPreference(" + json.dumps(theme) + ")")
    js("""promptUnconfirmedMsg.textContent='Not confirmed';
          promptVoiceRefusalMsg.textContent='Not sent. You switched agents after speaking.';
          promptUnconfirmed.hidden=promptVoiceRefusal.hidden=false;
          document.fonts.ready.then(()=>true)""")
    # A short notice uses only its contents. The two controls have 24×24 px hit areas.
    sizes = js("""[promptUnconfirmed,promptVoiceRefusal].map(el=>{
      const r=el.getBoundingClientRect(),row=el.parentElement.getBoundingClientRect();
      return {left:r.left-row.left,width:r.width,available:row.width,height:r.height,
              fill:getComputedStyle(el).backgroundImage,
              buttons:[...el.querySelectorAll('button')].map(b=>[b.offsetWidth,b.offsetHeight])};
    })""")
    send, voice = sizes
    for notice in sizes:
        assert notice["left"] == 0 and notice["width"] < notice["available"], notice
        assert notice["fill"] == "none"
    assert send["height"] == voice["height"] == 28
    assert send["buttons"] == [[24, 24], [24, 24]]

    # Even a long unbroken recipient can wrap without covering the composer.
    client.call("Emulation.setDeviceMetricsOverride", width=320, height=844, deviceScaleFactor=1, mobile=False)
    wait("innerWidth===320")
    js("promptVoiceRefusalMsg.textContent='Not sent. The recipient changed to '+'Fixture'.repeat(12)+'.'")
    assert js("""promptVoiceRefusal.offsetHeight>promptUnconfirmed.offsetHeight &&
      promptVoiceRefusal.scrollWidth<=promptVoiceRefusal.clientWidth &&
      promptVoiceRefusal.getBoundingClientRect().bottom<=document.querySelector('.promptbar').getBoundingClientRect().top""")
