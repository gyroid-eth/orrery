"""Settings > Voice with made-up voices and silent sound, in an isolated CDP cockpit."""
import json

import pytest

from test_conversation_review_regressions import cockpit, open_agents_fixture  # noqa: F401

def offer(language, installed, size):
    return {"language": language, "installed": installed, "count": 2, "size": size, "version": "7",
            "source": "https://example.invalid/" + language}


STATUS = {"languages": [offer("Japanese", True, 3_107_872), offer("English", False, 42_342_400)],
          "voices": ["Curie", "Darwin"], "ready": ["Curie", "Darwin"], "notice": "These voices are invented."}
NOTHING = dict(STATUS, ready=[], languages=[dict(o, installed=False) for o in STATUS["languages"]])
LINE = "document.querySelector('[data-language=%s]')"
CLICK = "document.querySelector('#scientistFaces [data-name=%s]').click()"


def open_voice(cockpit, status=STATUS):
    js, wait = open_agents_fixture(cockpit, {"BoldDarwin": "codex", "CalmEuler": "codex", "helper": "codex"},
                                   reader_enabled=False)
    js("""localStorage.removeItem('oc-voice-own');localStorage.removeItem('oc-voice-scientists');
    window.offered=%s;window.asked=[];window.installAnswer=200;window.sampleAnswer=200;window.sounds=[];
    window.AudioContext=class{
      audioWorklet={addModule:()=>new Promise(()=>{})};async close(){}
      async resume(){} async decodeAudioData(){return {}} get destination(){return 0}
      createBufferSource(){const s={connect(){},start(){sounds.push('start')},stop(){sounds.push('stop')}};window.sound=s;return s}
    };
    const voiceFetch=window.fetch;
    window.fetch=async(url,options)=>{
      if(!String(url).startsWith('/voice/scientists'))return voiceFetch(url,options);
      const action=url.slice('/voice/scientists'.length);
      if(!action)return Response.json(offered);
      asked.push([action,JSON.parse(options.body)]);
      if(action==='/install'){
        if(installAnswer!==200)return Response.json({error:'Not installed. Your agents keep their usual voices.'},{status:installAnswer});
        const {language}=JSON.parse(options.body);
        offered={...offered,ready:offered.voices,languages:offered.languages.map(o=>o.language===language?{...o,installed:true}:o)};return Response.json(offered);
      }
      return sampleAnswer===200?new Response(new ArrayBuffer(8)):Response.json({error:'Could not play this voice'},{status:sampleAnswer});
    };
    settingsPopover.showPopover();[...document.querySelectorAll('.settings-rail-item')].find(b=>b.textContent.trim()==='Voice').click()""" % json.dumps(status))
    return js, wait


def test_hear_a_voice_and_give_it_to_an_agent(cockpit):  # noqa: F811
    js, wait = open_voice(cockpit)
    wait("!scientistBody.hidden")
    assert "2 voices, 3.1 MB, version 7." in js(LINE % "Japanese" + ".textContent")
    assert js("document.querySelectorAll('#scientistFaces button').length") == 50
    assert js("document.querySelectorAll('#scientistFaces button:not([data-silent])').length") == 2
    js(CLICK % "Darwin")
    wait("sounds.length===1")
    assert js("asked") == [["/sample", {"name": "Darwin"}]]
    assert js("scientistPlay.hasAttribute('data-playing')&&scientistPlay.innerText.trim()===''")
    assert js("[...scientistUsing.children].map(c=>c.textContent)") == ["BoldDarwin"]
    js("sound.onended()")
    assert not js("scientistPlay.hasAttribute('data-playing')")

    # Another face stops the sound. The agent then gets a voice that its name does not have.
    js("scientistPlay.click()")
    wait("sounds.length===2")
    js(CLICK % "Curie")
    wait("sounds.length===4")
    assert js("sounds") == ["start", "start", "stop", "start"]
    js("scientistGive.value='CalmEuler';scientistGive.dispatchEvent(new Event('change'))")
    assert js("scientistUsing.querySelector('[data-own]').textContent") == "CalmEuler"
    assert js("OrreryVoices.voiceOf('CalmEuler',offered.voices)") == "Curie"
    assert js("OrreryPrefs.synced('oc-voice-own')&&OrreryPrefs.synced('oc-voice-scientists')")
    js("scientistUsing.querySelector('button').click()")
    assert js("OrreryVoices.choice('CalmEuler')") is None

    # The microphone must not hear a sample.
    js("sound.onended();sounds.length=0;scientistPlay.click()")
    wait("sounds.length===1")
    js("navigator.mediaDevices.getUserMedia=()=>new Promise(()=>{});voiceStart.click()")
    assert js("sounds") == ["start", "stop"] and js("OrreryVoices.listening()")
    js("scientistPlay.click()")
    assert js("scientistStatus.textContent") == "Stop voice input to hear this voice."
    js("voiceStart.click()")
    assert not js("OrreryVoices.listening()")

    # A scientist without a voice is explained, not played.
    before = js("asked.length")
    js(CLICK % "Euler")
    assert "No voice yet" in js("scientistUsing.textContent") and js("scientistPlay.hidden&&scientistGive.hidden")
    assert js("asked.length") == before

    js("scientistVoices.click()")
    assert js("scientistBody.hidden&&OrreryVoices.off()&&!scientistVoices.checked")
    js("scientistVoices.click()")
    assert js("!scientistBody.hidden&&!OrreryVoices.off()") and js("asked.length") == before


@pytest.mark.parametrize("cockpit", ["reply-demo"], indirect=True)
def test_demo_keeps_the_agent_name_hidden_when_assigning_a_voice(cockpit):
    js, wait = open_voice(cockpit)
    wait("!scientistBody.hidden")
    js("currentAgents.push({name:'fixture-host',running:true})")
    js(CLICK % "Curie")
    assert js("[...scientistGive.options].find(o=>o.value==='fixture-host').textContent") == "************"
    js("scientistGive.value='fixture-host';scientistGive.dispatchEvent(new Event('change'))")
    assert js("OrreryVoices.choice('fixture-host')") == "Curie"
    assert "fixture-host" not in js("scientistUsing.innerText+scientistUsing.querySelector('button').title")


def test_each_language_has_its_own_download(cockpit):  # noqa: F811
    js, wait = open_voice(cockpit, NOTHING)
    wait("!scientistRow.hidden")
    assert js("!scientistVoices.checked&&scientistVoices.disabled&&scientistBody.hidden")
    text = js(LINE % "English" + ".textContent")
    assert "42.3 MB" in text and "https://example.invalid/English" in text
    js("installAnswer=502;" + LINE % "English" + ".querySelector('button').click()")
    wait(LINE % "English" + ".textContent.includes('Not installed')")
    assert js("scientistVoices.disabled&&scientistBody.hidden") and "3.1 MB" in js(LINE % "Japanese" + ".textContent")
    js("installAnswer=200;" + LINE % "English" + ".querySelector('button').click()")
    wait("!scientistBody.hidden")
    assert js("asked") == [["/install", {"language": "English"}]] * 2
    assert js("scientistVoices.checked") and js("!" + LINE % "English" + ".querySelector('button')")
    assert js("Boolean(" + LINE % "Japanese" + ".querySelector('button'))")
    js("sampleAnswer=502;" + CLICK % "Curie")
    wait("scientistStatus.textContent==='Could not play this voice'")
    assert not js("scientistPlay.hasAttribute('data-playing')||sounds.length")


def test_nothing_is_offered_without_a_model(cockpit):  # noqa: F811
    js, wait = open_voice(cockpit, {"languages": [], "voices": [], "ready": [], "notice": ""})
    wait("scientistRow.hidden")
    assert js("scientistBody.hidden&&scientistRow.offsetHeight===0")


@pytest.mark.parametrize("width", [360, 420, 1280])
def test_faces_fit_the_screen(cockpit, width):  # noqa: F811
    client = cockpit[2]
    client.call("Emulation.setDeviceMetricsOverride", width=width, height=860, deviceScaleFactor=1, mobile=False)
    js, wait = open_voice(cockpit)
    wait("!scientistBody.hidden")
    js("OrreryVoices.choose('CalmEuler','Darwin');" + CLICK % "Darwin")
    assert js("""(()=>{const p=settingsPopover.getBoundingClientRect();
      return [...scientistRow.querySelectorAll('button,select,img,span')].filter(e=>e.offsetWidth)
        .every(e=>{const r=e.getBoundingClientRect();return r.left>=p.left&&r.right<=p.right+.5})
        &&[...document.querySelectorAll('#scientistFaces button')].every(b=>b.offsetHeight>=44&&b.scrollWidth<=b.clientWidth+1)})()""")
    # The answer to a click stays in sight, however far down the faces go.
    js("document.querySelector('#scientistFaces [data-name=Archimedes]').scrollIntoView({block:'center'})")
    assert js("(()=>{const n=scientistNow.getBoundingClientRect(),p=settingsPopover.getBoundingClientRect();return n.height>0&&n.bottom<=p.bottom+1&&n.top>=p.top})()")
    assert js("[...document.querySelectorAll('.scientist-agent')].every(c=>c.offsetHeight<30)")
