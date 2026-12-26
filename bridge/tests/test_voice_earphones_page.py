"""Converse without its earphones, with the browser's own sound: it halts and goes on, and Continue can be pressed."""

import base64
import os
from pathlib import Path

import pytest

from test_conversation_review_regressions import cockpit
from test_voice_fold import start_voice

SOUND = r"""
window.AudioContext=class extends NativeAudio{
  constructor(){super();window.context=this;Object.defineProperty(this,'audioWorklet',{value:{addModule:async()=>{}}})}};
window.AudioWorkletNode=class extends GainNode{
  constructor(context){super(context);this.port={postMessage:message=>window.generation=message.generation}}};
navigator.mediaDevices.getUserMedia=async()=>new NativeAudio().createMediaStreamDestination().stream;
window.place={output:'60..blue',earphones:true};window.moved=()=>{};
const plain=window.fetch;
window.fetch=async(url,options)=>{
  if(!String(url).startsWith('/voice/output'))return plain(url,options);
  while(new URL(url,location).searchParams.get('now')===place.output){await new Promise(done=>{moved=done});options.signal.throwIfAborted()}
  return Response.json(place);
};
window.goTo=(output,earphones)=>{place={output,earphones};moved()};
"""


def test_the_sound_halts_and_goes_on_after_the_press(cockpit):
    js, wait, client, _, _ = cockpit
    js("window.NativeAudio=window.AudioContext")

    def press(x, y):
        for kind, held in (("mousePressed", 1), ("mouseReleased", 0)):
            client.call("Input.dispatchMouseEvent", type=kind, x=x, y=y, clickCount=1, button="left", buttons=held)
    press(3, 3)  # The browser lets a page make sound after a first press.
    # The fixture's stand-ins, then the browser's own audio in their place before the call begins.
    js("voiceStart.addEventListener('click',()=>{" + SOUND + "},{capture:true,once:true})")
    start_voice(cockpit)
    js("finishStartup();voiceTalk.click()")
    wait("voiceStatus.textContent==='Listening'&&context.state==='running'")
    js("goTo('50.ispk.bltn',false)")
    wait("voiceStatus.textContent==='Paused'&&context.state==='suspended'")
    assert js("voiceCaption.textContent") == "Headset disconnected. Click to continue"
    at = js("context.currentTime")
    wait("new Promise(done=>setTimeout(()=>done(true),400))")
    assert js("context.currentTime") == at
    assert js("(()=>{const r=voicePlay.getBoundingClientRect();return r.width>20&&document.elementFromPoint(r.x+r.width/2,r.y+r.height/2).closest('button')===voicePlay})()")
    assert js("voicePlay.getAttribute('aria-label')") == "Continue call"
    press(*js("(()=>{const r=voicePlay.getBoundingClientRect();return [r.x+r.width/2,r.y+r.height/2]})()"))
    wait("voiceStatus.textContent==='Listening'&&context.state==='running'")
    wait(f"context.currentTime>{at}")
    assert js("voicePlay.offsetWidth") == 0


@pytest.mark.parametrize("width", (1440, 760))
def test_a_reply_that_is_halted_is_not_shown_as_speaking(cockpit, width):
    js, wait, client, _, _ = cockpit
    client.call("Emulation.setDeviceMetricsOverride", width=width, height=900, deviceScaleFactor=1, mobile=False)
    # The fixture has no gateway to say which speech a transcript belongs to.
    js("localStorage.setItem('oc-voice-follow-pane','0')")
    js("""voiceStart.addEventListener('click',()=>{
      AudioContext.prototype.suspend=async()=>{};
      window.place={output:'60..blue',earphones:true};window.moved=()=>{};
      const plain=window.fetch;
      window.fetch=async(url,options)=>{
        if(!String(url).startsWith('/voice/output'))return plain(url,options);
        while(new URL(url,location).searchParams.get('now')===place.output){await new Promise(done=>{moved=done});options.signal.throwIfAborted()}
        return Response.json(place);
      };
    },{capture:true,once:true})""")
    start_voice(cockpit)
    js("loadCockpitAsset('script','src','conversation_source.js')")
    js("""sameSteerTarget=()=>true;composerVocabulary=()=>({program:'codex'});
      sendPreparedPrompt=async(records,text)=>{window.sent=text;return [{status:'accepted'}]};
      OrreryConversationSource.Source.prototype.read=async(name,{after})=>{
        if(!after)return {after:'start',events:[]};
        return new Promise(resolve=>window.reply=()=>resolve({after:'end',events:[
          {id:'1',kind:'text',role:'user',text:sent},{id:'2',kind:'text',role:'assistant',text:'Ready.'}]}));
      };
      finishStartup();voiceTalk.click()""")
    wait("voiceStatus.textContent==='Listening'")
    js("emit({generation,text:'Hello'})")
    wait("voiceStatus.textContent==='Thinking'&&typeof reply==='function'")
    js("reply()")
    wait("voiceStatus.textContent==='Speaking'&&voiceNow.offsetWidth>0")
    js("place={output:'50.ispk.bltn',earphones:false};moved()")
    wait("voiceStatus.textContent==='Paused'&&voiceNow.offsetWidth===0")
    assert js("""[voiceStatus,voiceCaption,voicePlay].every(node=>{
      const r=node.getBoundingClientRect();
      return r.width>20&&node.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2));
    })""")
    if folder := os.environ.get("ORRERY_PAUSE_SCREENSHOTS"):
        shot = client.call("Page.captureScreenshot", format="png")["data"]
        (Path(folder) / f"paused-{width}.png").write_bytes(base64.b64decode(shot))
    js("voicePlay.click()")
    wait("voiceStatus.textContent==='Speaking'&&voiceNow.offsetWidth>0")
