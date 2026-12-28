"""Exercise the real wheel and voice sessions on the isolated cockpit."""
from pathlib import Path

import pytest

from test_conversation_pdf_edit import pdf_edit
from test_conversation_review_regressions import cockpit
from test_pdf_player import start, voiced
from test_voice_fold import start_voice


def wheel(js, wait):
    js(Path(__file__).parents[1].joinpath('conversation_ink.js').read_text())
    js("""(()=>{
      window.made=window.ticks=0
      const old=AudioBufferSourceNode.prototype.start
      AudioBufferSourceNode.prototype.start=function(...args){ticks++;return old.apply(this,args)}
      window.AudioContext=class extends AudioContext{constructor(...args){super(...args);made++}}
      const h=document.createElement('div')
      h.style.cssText='position:fixed;inset:0;pointer-events:none'
      document.body.append(h)
      const signal=new AbortController().signal
      const api=OrreryInk.mount({host:h,scroller:h,signal,ready:()=>true})
      api.show(true)
      const key=id=>h.querySelector('[data-ink='+id+']')
      key('bead').click()
      window.bloom=()=>key('color').click()
      window.turn=()=>{for(let i=0;i<120;i++)key('color').dispatchEvent(
        new WheelEvent('wheel',{bubbles:true,deltaY:60/7}))}
      window.flick=()=>{
        const r=h.querySelector('.ink-wheel').getBoundingClientRect()
        const el=h.querySelector('.pw-hit')
        for(const [type,x] of [['down',0],['move',65],['up',65]])
          el.dispatchEvent(new PointerEvent('pointer'+type,{bubbles:true,isPrimary:true,pointerId:7,
            pointerType:'touch',clientX:r.x+x,clientY:r.y-155}))
      }
    })()""")
    wait("!document.querySelector('.ink-wheel.pw-glide')")


def test_saved_off_does_not_prepare_audio(cockpit):
    js, wait, client, *_ = cockpit
    client.call('Page.bringToFront')
    js("penWheelSound.click()")
    wheel(js, wait)
    js("bloom();turn();bloom()")
    assert js("[penWheelSound.checked,made,ticks]")==[False,0,0]


def test_snap_defaults_on_and_follows_the_sectors(cockpit):
    js, wait, client, *_ = cockpit
    client.call('Page.bringToFront')
    client.call('Emulation.setEmulatedMedia',features=[{'name':'prefers-reduced-motion','value':'reduce'}])
    wheel(js, wait)
    assert js("[penWheelSound.checked,localStorage.getItem('orrery.pen.sound'),made,ticks]")==[True,None,0,0]
    js("bloom();turn();bloom()")
    assert js("[made,ticks]")==[1,26]
    js("penWheelSound.click();bloom();turn();bloom()")
    assert js("[localStorage.getItem('orrery.pen.sound'),ticks]")==['0',26]
    js("penWheelSound.click();ticks=0;bloom();turn();bloom()")
    assert js("localStorage.getItem('orrery.pen.sound')")=='1'
    assert js("[made,ticks]")==[1,26]  # 24 boundaries plus one opening and closing click
    js("bloom();ticks=0;flick()")
    n=js("ticks")
    assert 1<=n<=2
    js("new Promise(r=>setTimeout(r,450))")
    assert js("ticks")==n
    js("document.getElementById('penWheelSound').click();turn();bloom()")
    assert js("ticks")==n
    js("""localStorage.removeItem('orrery.pen.sound')
      window.dispatchEvent(new StorageEvent('storage',{key:'orrery.pen.sound',newValue:null}))
      bloom()""")
    assert js("[penWheelSound.checked,ticks]")==[True,n+1]


@pytest.mark.parametrize("button",["voiceTalk","voiceDict"])
def test_voice_mutes_snap(cockpit,button):
    js,wait,client,*_=cockpit
    client.call('Page.bringToFront')
    js("window.realAudio=window.AudioContext")
    start_voice(cockpit)
    js(button+".click()")
    wait("OrreryVoices.listening()")
    js("window.AudioContext=realAudio")
    wheel(js,wait)
    js("bloom();turn();bloom()")
    assert js("[made,ticks]")==[0,0]
    js("voiceClose.click()")
    wait("!OrreryVoices.listening()")
    assert js("bloom();ticks")==1


def test_reading_mutes_snap(pdf_edit):
    js,wait,client,*_=pdf_edit
    voiced(js,wait)
    start(js,wait,client)
    wheel(js,wait)
    js("bloom();turn();bloom()")
    assert js("[made,ticks]")==[0,0]
    js("document.querySelector('.conversation-pdf-player-close').click()")
    assert js("bloom();ticks")==1
