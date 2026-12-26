"""New agent dictation with simulated microphone and transcripts."""
from test_comment_voice import _install_fake_voice_in_cockpit, cockpit  # noqa: F401


def test_task_voice(cockpit):
    js, wait, *_ = cockpit
    _install_fake_voice_in_cockpit(js)
    js("""openSpawnModal();spawnTask.value='ab';spawnTask.setSelectionRange(1,2);
          promptInput.value='unchanged';window.launchCount=0;
          spawnForm.addEventListener('submit',e=>{e.preventDefault();e.stopImmediatePropagation();launchCount++},true);
          document.getElementById('voiceAuto').setAttribute('aria-pressed','true');
          window.mic=document.getElementById('spawnMic');mic.click()""")
    wait("__fv.sockets.length===1")
    js("""window.emitTask=data=>__fv.sockets[0].onmessage?.({data:JSON.stringify(data)});
          emitTask({ready:true});emitTask({generation:0,text:'X'})""")
    assert js("[spawnTask.value,JSON.parse(readSpawnDraft()).task,spawnTask.selectionStart]") == ['aXb','aXb',2]
    js("spawnTask.value='x'.repeat(3999);emitTask({generation:0,text:'YZ'})")
    js("updateSpawnAvailability()")
    assert js("spawnTask.value.endsWith('Y')&&spawnTask.value.length===4000&&!spawnVoiceWarning.hidden&&spawnVoiceWarning.textContent.includes('limit')")
    js("closeSpawnModal();emitTask({generation:0,text:'late'})")
    assert js("__fv.tracks[0].stopped&&__fv.sockets[0].closed&&promptInput.value==='unchanged'&&!launchCount")
    js("openSpawnModal();mic.click()")
    wait("__fv.sockets.length===2")
    js("selectAgent('fixture-switch')")
    assert js("__fv.tracks[1].stopped&&__fv.sockets[1].closed")
    js("const other={};OrreryVoiceInput.startComment(other);mic.click()")
    assert js("spawnVoiceWarning.textContent.includes('active')&&mic.ariaPressed==='false'")
    js("OrreryVoiceInput.releaseComment(other);spawnTask.value='a';mic.click()")
    wait("__fv.sockets.length===4")
    js("""window.last=__fv.sockets.at(-1);last.onmessage({data:'{"ready":true}'});
          submitSpawn({preventDefault(){}});mic.click()""")
    assert js("mic.ariaBusy==='true'&&__fv.tracks.at(-1).stopped&&last.sent.filter(x=>x==='finish').length===1")
    js("""last.onmessage({data:'{"generation":0,"text":"Z"}'});
          last.onmessage({data:'{"generation":0,"finished":true}'})""")
    assert js("last.closed&&!mic.ariaBusy&&spawnTask.value==='aZ'&&!launchCount&&spawnVoiceWarning.hidden")
    js("mic.click()")
    wait("__fv.sockets.length===5")
    js("""__fv.sockets.at(-1).onmessage({data:'{"ready":true}'});
          (()=>{const timer=window.setTimeout;
            window.setTimeout=(fn,ms)=>timer(fn,ms===6000?0:ms);
            try{mic.click()}finally{window.setTimeout=timer}
          })()""")
    wait("!mic.ariaBusy&&!spawnVoiceWarning.hidden")
    assert js("__fv.tracks.at(-1).stopped&&__fv.sockets.at(-1).closed&&!launchCount")
    for missing in ('unheard', 'too_long', 'hidden'):
        count = js("__fv.sockets.length")
        js("mic.click()")
        wait(f"__fv.sockets.length==={count+1}")
        assert js("spawnVoiceWarning.hidden")
        js("""window.emitLast=data=>__fv.sockets.at(-1).onmessage({data:JSON.stringify({generation:0,...data})});
              emitLast({ready:true});mic.click()""")
        if missing == 'hidden':
            js("""Object.defineProperty(document,'hidden',{configurable:true,value:true});
                  document.dispatchEvent(new Event('visibilitychange'));delete document.hidden""")
        else:
            js(f"emitLast({{{missing}:true}});emitLast({{finished:true}})")
        js("updateSpawnAvailability()")
        assert js("!spawnVoiceWarning.hidden&&__fv.tracks.at(-1).stopped&&!mic.ariaBusy")
    js("spawnTask.dispatchEvent(new InputEvent('beforeinput'))")
    assert js("spawnVoiceWarning.hidden&&!launchCount")
    for failure, expected in [('required','Set up voice'),('optional','Kanaria'),('peer','connection failed')]:
        if failure == 'peer':
            js("dispatchEvent(new StorageEvent('storage',{key:'oc-voice-machine',newValue:'fixture'}))")
        count = js("__fv.sockets.length")
        js("mic.click()")
        wait(f"__fv.sockets.length==={count+1}")
        if failure == 'peer':
            assert js("__fv.sockets.at(-1).url.includes('/peer-relay/')")
            js("__fv.sockets.at(-1).onerror()")
        else:
            js("emitLast({install:'1 MB',optional:" + str(failure == 'optional').lower() + "})")
        assert js("document.getElementById('voiceSetup').hidden&&!OrreryVoiceInput.busyReason()&&mic.ariaPressed==='false'")
        assert js("__fv.tracks.at(-1).stopped&&__fv.sockets.at(-1).closed&&!spawnVoiceWarning.hidden")
        assert expected in js("spawnVoiceWarning.textContent")
