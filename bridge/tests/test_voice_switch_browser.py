"""Real-browser checks of a call with one agent across a model change."""
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_conversation_review_regressions import cockpit, open_agents_fixture  # noqa: E402,F401
import test_voice_fold as fold  # noqa: E402


def start_converse(cockpit):
    js, wait, _, _, _ = cockpit
    js("localStorage.setItem('oc-voice-follow-pane','0')")
    fold.start_voice(cockpit)
    js("""
      loadCockpitAsset('script','src','conversation_source.js');
      window.agentRow = {
        name:'Example', running:true, program:'claude', provider:'anthropic',
        act_state:'wait', mail_instance_id:'inst-1', mail_agent_id:42, model_id:'claude-opus-4',
      };
      window.targetPane = {id:'%1', marker:'old'};
      captureComposerTarget = (id=activeId) => ({
        paneId:'Example', pane:window.targetPane, session:'Example', socket:1,
        incarnation:window.targetPane.marker==='new'?'inc-2':'inc-1',
      });
      paneIdForSession = name => name==='Example'?'Example':null;
      currentAgentNamed = name => name==='Example'?window.agentRow:null;
      composerVocabulary = () => ({program:window.agentRow.program});
      window.sentPrompts = [];
      window.spokenText = [];
      window.oldEvents = [
        {id:'old-1', kind:'text', role:'user', text:'Old question', ts:'2026-01-01T10:00:00Z'},
        {id:'old-2', kind:'text', role:'assistant', text:'Carried over answer', ts:'2026-01-01T10:00:01Z'},
      ];
      window.convEvents = [...window.oldEvents];
      window.readCalls = [];
      window.OrreryConversationSource.Source.prototype.read = async (name, {after}) => {
        window.readCalls.push([name, after ?? null]);
        if (!after) return {after:'cursor-'+window.convEvents.length, events:window.convEvents};
        const idx = Number(String(after).replace('cursor-',''));
        return {after:'cursor-'+window.convEvents.length, events:window.convEvents.slice(idx)};
      };
      sendPreparedPrompt = async ([record], text) => {
        const clean = text.split(' [Voice ')[0];
        window.sentPrompts.push([record.target.incarnation, record.vocabulary.program, clean]);
        window.convEvents.push({id:'u-'+window.convEvents.length, kind:'text', role:'user', text, ts:'2026-01-01T10:01:00Z'});
        window.convEvents.push({id:'a-'+window.convEvents.length, kind:'text', role:'assistant', text:'New reply only', ts:'2026-01-01T10:01:01Z'});
        return [{status:'accepted'}];
      };
      finishStartup();
    """)
    wait("voiceStatus.textContent==='Listening'")
    js("voiceTalk.click()")
    wait("voiceDock.hasAttribute('data-converse') && voiceStatus.textContent==='Listening'")
    return js, wait


FRAME = "capture.onmessage({data:{generation:window.generation,level:0,pcm:new ArrayBuffer(641)}});"
FROM_THIS_PAGE = "beginSharedPermissionRestart('Example','op-1');permissionRestarts.get('Example').held=true;"


def test_spoken_controls(cockpit):
    js, wait, _, _, _ = cockpit
    open_agents_fixture(cockpit, {"SunnyEuler": "codex", "QuietCurie": "claude"}, reader_enabled=False)
    js("""
      openFixtureAgent('QuietCurie');finishAgentAttach('QuietCurie',2);
      openFixtureAgent('SunnyEuler');finishAgentAttach('SunnyEuler',1);
      for(const a of currentAgents)a.provider='fixture';
      const captureTarget=captureComposerTarget;
      captureComposerTarget=(...args)=>{
        const target=captureTarget(...args);
        return target&&{...target,incarnation:target.session};
      };
    """ + fold.VOICE_STUBS)
    js.press('#voiceStart')
    wait("typeof finishStartup==='function'")
    js("finishStartup()")
    wait("voiceStatus.textContent==='Listening'")
    js.press('#voiceLanguage')
    js.press('#voiceTalk')
    wait("voiceDock.hasAttribute('data-converse')&&voiceStatus.textContent==='Listening'")
    js("""
      window.say=text=>emit({generation,text,heard_text:text,mark:1});
      window.sent=[];
      sendPreparedPrompt=async ([record],text)=>{
        sent.push([record.target.session,text.split(' [Voice ')[0]]);
        return [{status:'accepted'}];
      };
      loadCockpitAsset('script','src','conversation_source.js');
    """)
    wait("typeof OrreryConversationSource!=='undefined'")
    js("OrreryConversationSource.Source.prototype.read=async()=>({after:'cursor',events:[]})")

    js("say('休んで。')")
    assert js("voiceStatus.textContent") == "Resting"
    js("say('少し休んでから再開しよう');say('再開');say('resume')")
    assert js("[voiceStatus.textContent,promptInput.value,sent]") == ["Resting", "", []]
    js("say('Orrery resume.')")
    assert js("voiceStatus.textContent") == "Listening"
    js("say('pause')")
    js.press('#voicePlay')
    assert js("voiceStatus.textContent") == "Listening"
    js("say('QuietCurieさん、Hello')")
    wait("sent.length===1")
    assert js("sent") == [["QuietCurie", "Hello"]]
    js("currentAgents.push({...currentAgents[0],name:'SunnyEuler'});say('SunnyEuler, hello')")
    assert js("voiceCaption.textContent.includes('Not sent')&&activeSession()==='QuietCurie'")
    assert js("sent.length") == 1
FROM_THE_PHONE = ("observeSharedSessionActions({active:{Example:'restarting'},outcomes:{}},"
                  "new Map([['Example',window.agentRow]]));")


def change_model(js, begin):
    js("modelSwitch.observe({switching:{Example:'switching'}},performance.now());" + begin +
       "emit({generation:window.generation,text:'Said meanwhile'});" + FRAME)
    assert js("[voiceTalk.getAttribute('aria-pressed'),promptInput.value]") == ["false", "Said meanwhile"]


@pytest.mark.parametrize("begin", [FROM_THIS_PAGE, FROM_THE_PHONE])
def test_the_call_returns_to_the_new_model_and_sends_once(cockpit, begin):
    js, wait = start_converse(cockpit)
    change_model(js, begin)
    js("""
      window.targetPane={id:'%2',marker:'new'};
      Object.assign(window.agentRow,{program:'codex',provider:'openai',model_id:'gpt-5.4'});
      const restart=permissionRestarts.get('Example');
      if(restart){Object.assign(restart,{attached:true,rosterReady:true});finishPermissionRestart('Example');}
      modelSwitch.observe({switching:{}},performance.now());
    """ + FRAME)
    wait("voiceTalk.getAttribute('aria-pressed')==='true'&&voiceStatus.textContent==='Listening'")
    js("emit({generation:window.generation,text:'Said after it'})")
    wait("window.sentPrompts.length>=1")
    js("new Promise(r=>setTimeout(r,400))")
    assert js("window.sentPrompts") == [["inc-2", "codex", "Said after it"]]
    assert js("promptInput.value") == "Said meanwhile"
    # The answers from before the change are not read again.
    assert js("window.readCalls.filter(c=>c[1]!==null).every(c=>Number(c[1].replace('cursor-',''))>=2)")


def test_a_change_that_failed_leaves_dictation_and_the_words(cockpit):
    js, wait = start_converse(cockpit)
    change_model(js, FROM_THIS_PAGE)
    js("""
      window.agentRow.running=false;
      finishPermissionRestart('Example',{failed:true});
      modelSwitch.observe({switching:{}},performance.now());
    """ + FRAME)
    js("new Promise(r=>setTimeout(r,300))")
    js(FRAME)
    assert js("[voiceTalk.getAttribute('aria-pressed'),promptInput.value,window.sentPrompts]") == [
        "false", "Said meanwhile", []]
