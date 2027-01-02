"""Regressions for one in-flight composer draft, including real pane windows."""

import json

import pytest

from test_conversation_review_regressions import cockpit
from test_prompt_composer import terminal


SETUP = """
backendGuardSupported=false;
clearTimeout(reconnectTimer);scheduleReconnect=()=>{};
socket={readyState:WebSocket.OPEN};
attachedSessions.add('ReviewFixture');
panes.forEach(pane=>endPaneSnapshot(pane));
window.reviewPackets=[];
window.send=packet=>{if(packet.type==='submit-prompt')reviewPackets.push(packet);return true;};
window.reviewAck=(index,status)=>{
  const p=reviewPackets[index];
  receiveComposerAck({type:'input-ack',id:p.inputAck,paneId:p.paneId,status});
};
window.reviewKey=key=>{
  promptInput.focus();
  promptInput.dispatchEvent(new KeyboardEvent('keydown',{key,bubbles:true,cancelable:true}));
};
window.reviewEdit=text=>{
  promptInput.value=text;
  promptInput.dispatchEvent(new InputEvent('input',{bubbles:true}));
};
window.reviewEnter=text=>{reviewEdit(text);reviewKey('Enter');};
"""

PANE = """
currentAgents=[{name:'ReviewFixture',running:true,program:'codex'}];
createPane('ReviewFixture',{paneId:'%901',windowId:'@901',width:80,height:20,sessionId:'$1'});
endPaneSnapshot(panes.get('%901'));
setActive('%901');
"""


def controls(cockpit):
    js, wait, client = terminal(cockpit)
    js(SETUP + """
      conversationView.close();
      currentAgents.push({name:'OtherFixture',running:true,program:'codex'});
      createPane('OtherFixture',{paneId:'%902',windowId:'@902',width:80,height:20,sessionId:'$2'});
      endPaneSnapshot(panes.get('%902'));
      attachedSessions.add('OtherFixture');
      setActive('%901');
    """)
    return js, wait, client


@pytest.mark.parametrize('cockpit', [False, 'reply-demo'], indirect=True)
def test_refusal_after_changing_panes_keeps_each_draft_separate(cockpit):
    js, wait, _ = controls(cockpit)
    js("reviewEnter('First fixture text')")
    wait("reviewPackets.length===1 && promptInput.value===''")
    js("""setActive('%902');reviewEdit('Other fixture draft');
      reviewKey('ArrowUp');reviewKey('Escape');reviewKey('Enter');""")
    assert js("reviewPackets.length") == 1
    assert js("promptInput.value") == 'Other fixture draft'
    assert js("heldPrompt.text") == 'First fixture text'
    js("reviewAck(0,'refused')")
    wait("!promptBusy && heldPrompt===null")
    assert js("activeSession()") == 'OtherFixture'
    assert js("promptInput.value") == 'Other fixture draft'
    assert js("promptHistory.at(-1)") == 'First fixture text'
    assert js("toastEl.textContent") == 'Not sent to ReviewFixture (not accepted) · ↑ recalls it'
    js("reviewKey('Enter')")
    wait("reviewPackets.length===2")
    assert js("reviewPackets.map(p=>[p.paneId,p.data])") == [
        ['%901', 'First fixture text'], ['%902', 'Other fixture draft']]


def test_late_ack_keeps_the_identical_unsent_draft(cockpit):
    js, wait, _ = controls(cockpit)
    js("""(() => {
      window.reviewTimeouts=[];
      const original=window.setTimeout;
      window.setTimeout=(callback,delay,...args)=>{
        if(delay===6500){reviewTimeouts.push(callback);return -1;}
        return original(callback,delay,...args);
      };
      reviewEnter('Continue with the fixture');
    })()""")
    wait("reviewPackets.length===1 && reviewTimeouts.length===1")
    js("setActive('%902');reviewEnter('Continue with the fixture')")
    assert js("reviewPackets.length") == 1
    assert js("promptInput.value") == 'Continue with the fixture'
    js("reviewTimeouts.shift()()")
    wait("!promptBusy && !promptUnconfirmed.hidden")
    js("reviewKey('Enter')")
    assert js("reviewPackets.length") == 1
    js("reviewAck(0,'accepted')")
    assert js("promptInput.value") == 'Continue with the fixture'
    assert js("sessionStorage.getItem(pendingPromptKey)") is None


@pytest.mark.parametrize('edited', [False, True])
def test_late_ack_removes_only_an_unedited_automatic_restore(cockpit, edited):
    js, wait, _ = controls(cockpit)
    js("""(() => {
      window.reviewTimeouts=[];
      const original=window.setTimeout;
      window.setTimeout=(callback,delay,...args)=>{
        if(delay===6500){reviewTimeouts.push(callback);return -1;}
        return original(callback,delay,...args);
      };
      reviewEnter('Already delivered fixture');
    })()""")
    wait("reviewPackets.length===1 && reviewTimeouts.length===1")
    js("reviewTimeouts.shift()()")
    wait("!promptBusy && !promptUnconfirmed.hidden")
    assert js("promptInput.value") == 'Already delivered fixture'
    assert '↑ recalls it' not in js("toastEl.textContent")
    js("reviewKey('Enter')")
    assert js("reviewPackets.length") == 1
    if edited:
        js("reviewEdit('Edited fixture');reviewEdit('Already delivered fixture')")
    js("reviewAck(0,'accepted')")
    assert js("promptUnconfirmed.hidden && heldPrompt===null")
    assert js("promptInput.value") == ('Already delivered fixture' if edited else '')
    if not edited:
        js("reviewKey('Enter')")
        assert js("reviewPackets.length") == 1


@pytest.mark.parametrize('before,after', [
    (None, ''),
    ('Already delivered fixture and more', 'Already delivered fixture and more'),
    ('', ''),
], ids=['untouched', 'appended', 'emptied'])
def test_late_ack_after_back_to_draft_removes_only_the_restored_text(cockpit, before, after):
    js, wait, _ = controls(cockpit)
    js("""(() => {
      window.reviewTimeouts=[];
      const original=window.setTimeout;
      window.setTimeout=(callback,delay,...args)=>{
        if(delay===6500){reviewTimeouts.push(callback);return -1;}
        return original(callback,delay,...args);
      };
      reviewEnter('Already delivered fixture');
    })()""")
    wait("reviewPackets.length===1 && reviewTimeouts.length===1")
    js("reviewTimeouts.shift()()")
    wait("!promptBusy && !promptUnconfirmed.hidden")
    if before is not None:
        js(f"reviewEdit({json.dumps(before)})")
    js("promptUnconfirmedAgain.click()")
    assert js("reviewPackets.length") == 1
    assert js("promptUnconfirmed.hidden && heldPrompt===null")
    assert js("promptInput.value") == (before or 'Already delivered fixture')
    js("reviewAck(0,'accepted')")
    assert js("promptInput.value") == after
    assert js("reviewPackets.length") == 1


@pytest.mark.parametrize('answer', ['refused', 'unknown'])
def test_late_ack_after_back_to_draft_leaves_a_send_under_way_alone(cockpit, answer):
    js, wait, _ = controls(cockpit)
    js("""(() => {
      window.reviewTimeouts=[];
      const original=window.setTimeout;
      window.setTimeout=(callback,delay,...args)=>{
        if(delay===6500){reviewTimeouts.push(callback);return -1;}
        return original(callback,delay,...args);
      };
      reviewEnter('Sent again fixture');
    })()""")
    wait("reviewPackets.length===1 && reviewTimeouts.length===1")
    js("reviewTimeouts.shift()()")
    wait("!promptBusy && !promptUnconfirmed.hidden")
    js("promptUnconfirmedAgain.click();void sendPrompt()")
    wait("reviewPackets.length===2 && reviewTimeouts.length===1")
    js("reviewAck(0,'accepted')")
    assert js("promptInput.value") == 'Sent again fixture'
    js("reviewAck(1,'refused')" if answer == 'refused' else "reviewTimeouts.shift()()")
    wait("!promptBusy")
    assert js("promptInput.value") == 'Sent again fixture'
    assert js("!promptUnconfirmed.hidden") is (answer == 'unknown')


def test_second_reload_preserves_the_unconfirmed_history_guard(cockpit):
    js, wait, client = controls(cockpit)
    client.call("Page.removeScriptToEvaluateOnNewDocument", identifier=js.storage_bootstrap)
    js("reviewEnter('Fixture in the receipt')")
    wait("reviewPackets.length===1 && promptInput.value===''")
    for _ in range(2):
        js("window.reviewOutgoingDocument=true")
        client.call("Page.reload")
        wait("!window.reviewOutgoingDocument && document.readyState==='complete' && "
             "typeof pendingPromptKey!=='undefined' && !promptUnconfirmed.hidden")
        assert js("JSON.parse(sessionStorage.getItem(pendingPromptKey)).text") == 'Fixture in the receipt'
    js(SETUP + PANE + "reviewKey('ArrowUp')")
    assert js("promptInput.value") == 'Fixture in the receipt'
    js("reviewKey('Enter')")
    assert js("reviewPackets.length") == 0


def test_popup_close_keeps_the_unsent_text_as_its_window_draft(cockpit):
    js, wait, client = controls(cockpit)
    open_popup = """window.reviewPopup=openPaneWindow('ReviewFixture',
       {screenX:400,screenY:120,width:820,height:560}).win;Boolean(reviewPopup)"""

    def open_and_wait():
        response = client.call('Runtime.evaluate', expression=open_popup, userGesture=True, returnByValue=True)
        assert response.get('result', {}).get('value'), response
        wait("reviewPopup && !reviewPopup.closed && reviewPopup.document.readyState==='complete' && Boolean(reviewPopup.OrreryMail)")

    open_and_wait()
    js(f"reviewPopup.eval({json.dumps(SETUP + PANE)})")
    js("reviewPopup.reviewEnter('In flight fixture')")
    wait("reviewPopup.reviewPackets.length===1")
    js("reviewPopup.reviewEnter('Unsent fixture successor')")
    assert js("reviewPopup.reviewPackets.length") == 1
    assert js("reviewPopup.eval('promptInput.value')") == 'Unsent fixture successor'
    js("reviewPopup.close()")
    wait("reviewPopup.closed")
    open_and_wait()
    assert js("reviewPopup.eval('promptInput.value')") == 'Unsent fixture successor'
    assert js("reviewPopup.eval('sessionStorage.getItem(pendingPromptKey)')") is None
    js("reviewPopup.close()")


@pytest.mark.parametrize('newer_draft', ['', 'Newer fixture draft'])
def test_closing_float_before_send_keeps_the_draft(cockpit, newer_draft):
    js, wait, client = controls(cockpit)
    client.call("Page.removeScriptToEvaluateOnNewDocument", identifier=js.storage_bootstrap)
    js("""window.reviewFrame=()=>paneWindows.get('ReviewFixture')?.el?.querySelector('iframe')?.contentWindow;
      window.reviewDraftKey=paneDraftKey(paneScope,'ReviewFixture');
      openPaneFloat('ReviewFixture');""")
    wait("Boolean(reviewFrame()?.OrreryMail)")
    js(f"reviewFrame().eval({json.dumps(SETUP + PANE)})")
    js("""reviewFrame().eval('beginBackendOperation=()=>new Promise(resolve=>window.releaseFixtureOperation=resolve)');
      reviewFrame().reviewEnter('Unsent float fixture');""")
    wait("Boolean(reviewFrame().releaseFixtureOperation) && Boolean(sessionStorage.getItem(reviewDraftKey+':pending'))")
    assert js("reviewFrame().reviewPackets.length") == 0
    assert js("reviewFrame().eval('promptInput.value')") == ''
    assert js("localStorage.getItem(reviewDraftKey)") is None
    if newer_draft:
        js(f"reviewFrame().reviewEdit({json.dumps(newer_draft)})")
    js("returnPaneSession('ReviewFixture');openPaneFloat('ReviewFixture')")
    assert js("sessionStorage.getItem(reviewDraftKey+':pending')") is None
    wait("Boolean(reviewFrame()?.OrreryMail)")
    assert js("reviewFrame().eval('promptInput.value')") == (newer_draft or 'Unsent float fixture')
    js("returnPaneSession('ReviewFixture')")


def test_popup_recovers_the_float_prompt_and_clears_the_parent_slot(cockpit):
    js, wait, client = controls(cockpit)
    client.call("Page.removeScriptToEvaluateOnNewDocument", identifier=js.storage_bootstrap)
    js("""openPaneFloat('ReviewFixture');
      window.heldStorageKey=paneDraftKey(paneScope,'ReviewFixture')+':pending';
      window.reviewFrame=()=>paneWindows.get('ReviewFixture')?.el?.querySelector('iframe')?.contentWindow;
    """)
    wait("Boolean(reviewFrame()?.OrreryMail)")
    js(f"reviewFrame().eval({json.dumps(SETUP + PANE)})")
    js("reviewFrame().reviewEnter('Float fixture text')")
    wait("reviewFrame().reviewPackets.length===1 && Boolean(sessionStorage.getItem(heldStorageKey))")
    result = client.call('Runtime.evaluate', expression="""popSessionToWindow('ReviewFixture',{
         screenX:400,screenY:120,width:820,height:560});""", userGesture=True, returnByValue=True)
    assert result.get('result', {}).get('value'), result
    js("window.reviewPopup=paneWindows.get('ReviewFixture').win;Boolean(reviewPopup)")
    wait("Boolean(reviewPopup?.OrreryMail) && reviewPopup.eval('!promptUnconfirmed.hidden')")
    assert js("sessionStorage.getItem(heldStorageKey)") is None
    assert js("JSON.parse(reviewPopup.sessionStorage.getItem(heldStorageKey)).text") == 'Float fixture text'
    js(f"reviewPopup.eval({json.dumps(SETUP + PANE)})")
    js("reviewPopup.reviewKey('ArrowUp')")
    assert js("reviewPopup.eval('promptInput.value')") == 'Float fixture text'
    js("reviewPopup.reviewKey('Enter')")
    assert js("reviewPopup.reviewPackets.length") == 0
    js("reviewPopup.reviewEdit('')")
    js("returnPaneSession('ReviewFixture');openPaneFloat('ReviewFixture')")
    wait("Boolean(reviewFrame()?.OrreryMail)")
    assert js("reviewFrame().eval('promptInput.value')") == ''
    assert js("reviewFrame().eval('promptUnconfirmed.hidden')") is True
    js("returnPaneSession('ReviewFixture')")


@pytest.mark.parametrize('restriction', [
    "attachedSessions.delete('ReviewFixture')",
    "socket={readyState:WebSocket.CLOSED}",
    "beginPaneSnapshot(panes.get('%901'))",
    "currentAgents[0].act_state='ask'",
    "currentAgents[0].act_state='question'",
])
def test_non_ready_pane_uses_the_regular_composer(cockpit, restriction):
    js, wait, _ = controls(cockpit)
    js(restriction)
    js("reviewEnter('Fixture draft')")
    wait("reviewPackets.length===1")
    assert js("promptInput.readOnly") is True
    assert js("promptInput.value") == 'Fixture draft'
    js("reviewAck(0,'refused')")
    wait("!promptBusy")
