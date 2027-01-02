"""Composer behavior on the real cockpit with synthetic panes and CDP."""

import base64
import json
import os
import time
from pathlib import Path

import pytest

from test_conversation_review_regressions import cockpit, stable_roster


def terminal(cockpit):
    js, wait, client, *_ = cockpit
    stable_roster(js)
    js("""window.packets=[];window.send=packet=>{packets.push(packet);
              if(['submit-prompt','interrupt'].includes(packet.type))queueMicrotask(()=>handle({type:'input-ack',paneId:packet.paneId,id:packet.inputAck,status:'accepted'}));
              return true};
        rosterAnnotationEpoch++;currentAgents=[{name:'ReviewFixture',running:true,program:'codex'}];
        createPane('ReviewFixture',{paneId:'%901',windowId:'@901',width:80,height:20});
        setActive('%901');packets.length=0;""")
    return js, wait, client


def add_typing_motion_fixture(js):
    js("""(() => {
      const marker = document.createElement('div');
      marker.id = 'fixture-spin';
      marker.style.animation = 'spin 10s linear infinite';
      document.body.append(marker);
      promptInput.focus();
    })()""")


def test_composer_typing_pauses_css_until_idle(cockpit):
    js, wait, client = terminal(cockpit)
    js("document.getElementById('pauseTypingMotionToggle').click()")
    add_typing_motion_fixture(js)
    motion = "getComputedStyle(document.getElementById('fixture-spin')).animationPlayState"
    typing = "document.documentElement.classList.contains('page-typing')"
    assert js(motion) == 'running'

    client.call("Input.insertText", text="Fixture draft")
    assert js(typing)
    assert js(motion) == 'paused'

    wait(f"!{typing}")
    assert js(motion) == 'running'


def test_typing_motion_setting_persists_and_releases_a_pause(cockpit):
    js, wait, client = terminal(cockpit)
    toggle = "document.getElementById('pauseTypingMotionToggle')"
    key = 'oc-settings-pause-typing-motion'
    stored = f"localStorage.getItem('{key}')"
    motion = "getComputedStyle(document.getElementById('fixture-spin')).animationPlayState"
    typing = "document.documentElement.classList.contains('page-typing')"
    assert js(f"OrreryPrefs.synced('{key}')")
    assert js(stored) is None
    assert js(f"{toggle}.checked") is False
    add_typing_motion_fixture(js)
    client.call('Input.insertText', text='Default is off')
    assert js(f"[{typing},{motion}]") == [False, 'running']

    client.call('Page.removeScriptToEvaluateOnNewDocument', identifier=js.storage_bootstrap)

    def reload():
        js('window.beforeTypingMotionReload=true')
        client.call('Page.reload', ignoreCache=True)
        wait("!window.beforeTypingMotionReload && document.readyState==='complete'")

    js(f"{toggle}.click()")
    assert js(stored) == '1'
    reload()
    assert js(f"{toggle}.checked") is True
    terminal(cockpit)
    add_typing_motion_fixture(js)
    client.call('Input.insertText', text='Saved on')
    assert js(f"[{typing},{motion}]") == [True, 'paused']

    js(f"{toggle}.click()")
    assert js(f"[{typing},{motion},{stored}]") == [False, 'running', '0']
    reload()
    assert js(f"{toggle}.checked") is False
    assert js(stored) == '0'


def test_composer_typing_keeps_redisplayed_error_toast_paused(cockpit):
    js, wait, client = terminal(cockpit)
    js("""document.getElementById('pauseTypingMotionToggle').click();
      toastEl.style.animationDuration='10s';
      showToast('First error', true);
      promptInput.focus();""")
    motion = "getComputedStyle(toastEl).animationPlayState"
    assert js(motion) == 'running'

    client.call("Input.insertText", text="Fixture draft")
    assert js(motion) == 'paused'

    js("showToast('Second error', true)")
    assert js("document.documentElement.classList.contains('page-typing')")
    assert js(motion) == 'paused'

    wait("!document.documentElement.classList.contains('page-typing')")
    assert js(motion) == 'running'


def test_composer_typing_leaves_elements_without_active_animations_alone(cockpit):
    js, _, client = terminal(cockpit)
    js("""document.getElementById('pauseTypingMotionToggle').click();
    new Promise(resolve=>{
      const plain=document.createElement('div');
      const finished=document.createElement('div');
      plain.id='fixture-no-motion';
      finished.id='fixture-finished-motion';
      finished.style.animation='spin 1ms linear forwards';
      finished.addEventListener('animationend',()=>resolve(),{once:true});
      document.body.append(plain,finished);
      promptInput.focus();
    })""")
    states = "[...document.querySelectorAll('#fixture-no-motion, #fixture-finished-motion')].map(el=>getComputedStyle(el).animationPlayState)"
    assert js(states) == ['running', 'running']

    client.call("Input.insertText", text="Fixture draft")
    assert js("document.documentElement.classList.contains('page-typing')")
    assert js(states) == ['running', 'running']


@pytest.mark.parametrize('pause', [True, False])
def test_composer_typing_respects_the_mail_motion_setting(cockpit, pause):
    js, wait, client = terminal(cockpit)
    if pause:
        js("document.getElementById('pauseTypingMotionToggle').click()")
    js("""currentAgents.push({name:'MailFixture',running:true,program:'codex'});
      document.dispatchEvent(new CustomEvent('oc:agents',{detail:{agents:currentAgents}}));
      document.dispatchEvent(new CustomEvent('oc:mini-view',{detail:{mode:'network',depth:2,mailLinks:'keep'}}));
      document.dispatchEvent(new CustomEvent('oc:mail',{detail:{messages:[{
        id:1,sender:'MailFixture',recipients:['ReviewFixture'],subject:'Fixture mail',ts:Date.now()/1000,
      }]}}));
      promptInput.focus();""")
    typing = "document.documentElement.classList.contains('page-typing')"

    for effect, attr in [('flight', 'transform'), ('ripple', 'r')]:
        element = f"document.querySelector('#orrery .orrery-comet-{effect}')"
        value = f"{element}?.getAttribute('{attr}')"
        wait(f"{value} != null")

        client.call("Input.insertText", text="Fixture draft")
        assert js(typing) is pause
        held = js(value)
        if pause:
            js("new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))")
            assert js(value) == held

        wait(f"!{typing} && {value} != null && {value} !== {json.dumps(held)}")


@pytest.mark.parametrize('harness,program,prefix', [
    ('claude-code', 'claude', '/'), ('codex-cli', 'codex', '$'),
    ('dsh-tui', 'dsh', '/'), ('hermes', 'hermes', '/'), ('antigravity-cli', 'agy', '/'),
])
@pytest.mark.parametrize('name', ['log', 'delegate'])
def test_composer_routes_a_selected_skill_and_guards_wrong_prefix(cockpit, harness, program, prefix, name):
    js, wait, _ = terminal(cockpit)
    fixture = json.dumps(dict(harness=harness, prefix=prefix, name=name))
    result = js('''(({harness, prefix, name}) => {
      currentAgents[0].program = harness;
      const context = composerVocabulary();
      skillCatalogs.set(context.key, {
        items:[{name, kind:'skill', description:'Fixture skill.'}], prefix, expires:Infinity,
      });
      const token = prefix + name;
      const wrong = (prefix === '$' ? '/' : '$') + name;
      promptInput.value = wrong;
      sendPrompt();
      const guarded = !sendGuard.hidden && !packets.some(packet => packet.type === 'submit-prompt');
      const fix = inspectPrompt(wrong, context)?.fix;
      promptInput.focus();
      promptInput.value = token;
      promptInput.setSelectionRange(token.length, token.length);
      updateSlashMenu(false);
      const selected = !slashMenu.hidden && slashMenu.querySelector('.sm-it.sel .sm-name')?.textContent;
      promptInput.dispatchEvent(new KeyboardEvent('keydown', {key:'Tab', bubbles:true, cancelable:true}));
      const draft = promptInput.value;
      void sendPrompt();
      return {program:context.program, guarded, selected, draft, fix};
    })(FIXTURE)'''.replace('FIXTURE', fixture))
    token = prefix + name
    assert result == dict(program=program, guarded=True, selected=token, draft=token + ' ', fix=token)
    wait("!promptBusy && packets.some(packet => packet.type === 'submit-prompt')")
    # A trailing space lets Codex submit the literal skill token directly.
    expected = token + ' ' if prefix == '$' else token
    assert js("packets.filter(packet => packet.type === 'submit-prompt').map(packet => packet.data)") == [expected]


def test_session_and_account_commands_require_confirmation(cockpit):
    js, _, _ = terminal(cockpit)
    assert js("""['claude', 'codex', 'dsh', 'hermes', 'agy'].every(program => {
      const context = {...composerVocabulary(), program};
      return ['login', 'logout', 'clear', 'exit', 'quit'].every(name =>
        [name, name.toUpperCase()].every(value =>
          inspectPrompt('/' + value, context)?.reason?.includes('<code>/' + value + '</code>')));
    })""")
    js("currentAgents[0].program='antigravity-cli';promptInput.value='/logout';sendPrompt()")
    assert js("!sendGuard.hidden && !packets.some(packet => packet.type === 'submit-prompt')")


@pytest.mark.parametrize('status,reason', [
    ('accepted', None),
    ('completion-mismatch', 'Terminal selected a different slash command'),
    ('completion-unverified', 'Could not confirm the slash command in the terminal'),
])
def test_slash_submission_keeps_an_unconfirmed_draft_and_explains_why(cockpit, status, reason):
    js, wait, _ = terminal(cockpit)
    js("window.receiptStatus=" + json.dumps(status) + """;
      window.send=packet=>{
        packets.push(packet);
        if(packet.type==='submit-prompt')queueMicrotask(()=>handle({type:'input-ack',paneId:packet.paneId,
          id:packet.inputAck,status:receiptStatus}));
        return true;
      };
      promptInput.value='/status';sendPrompt();""")
    wait("!promptBusy&&packets.some(packet=>packet.type==='submit-prompt')")
    assert js("packets.find(packet=>packet.type==='submit-prompt').data") == '/status'
    assert js('promptInput.value') == ('' if status == 'accepted' else '/status')
    if reason:
        assert reason in js('toastEl.textContent')


UNCONFIRMED_DIAGNOSTICS = """window.diag=[];const baseFetch=fetch;
      window.fetch=(url,options)=>url==='/telemetry/prompt-routing-failure'
        ? (diag.push(JSON.parse(options.body)),Promise.resolve(new Response(null,{status:204})))
        : baseFetch(url,options);"""


def test_an_unconfirmed_send_is_marked_and_cannot_go_out_twice(cockpit):
    """A timeout after the paste can still have left the prompt in the agent."""
    js, wait, _ = terminal(cockpit)
    js(UNCONFIRMED_DIAGNOSTICS + """
      window.attempts=0;
      window.send=packet=>{
        packets.push(packet);
        if(packet.type==='submit-prompt'){
          const second=++attempts>1;
          queueMicrotask(()=>handle({type:'input-ack',paneId:packet.paneId,
            id:packet.inputAck,status:second?'accepted':'unknown'}));
        }
        return true;
      };
      promptInput.value='Generated unconfirmed prompt';sendPrompt();""")
    wait('!promptBusy')
    assert js('promptInput.value') == 'Generated unconfirmed prompt'
    assert not js('promptUnconfirmed.hidden')
    # One short word inline; the recipient and the sentence are on hover, and
    # the inline text stays clear of joiners like '→' and '·'.
    assert js('promptUnconfirmedMsg.textContent') == 'Not confirmed'
    assert js("promptUnconfirmed.textContent.includes('→')") is False
    assert js("promptUnconfirmed.textContent.includes('·')") is False
    assert js("promptUnconfirmed.title.includes('ReviewFixture')")
    assert js("promptUnconfirmed.getAttribute('aria-label')===promptUnconfirmed.title")
    assert js("promptUnconfirmedAgain.textContent.trim()") == ''
    assert js("promptUnconfirmedDismiss.getAttribute('aria-label')") == 'Dismiss: the prompt did not arrive'
    assert js('diag') == [{'recipient': 'ReviewFixture', 'reason': 'delivery-unconfirmed'}]
    js('packets.length=0;sendPrompt()')
    time.sleep(.3)
    assert js("packets.filter(packet=>packet.type==='submit-prompt')") == []
    assert js("toastEl.textContent.includes('Delivery unconfirmed')")
    # The button sends nothing. The next ordinary Send goes out, once.
    js('promptUnconfirmedAgain.click()')
    time.sleep(.3)
    assert js("packets.filter(packet=>packet.type==='submit-prompt')") == []
    assert js('promptUnconfirmed.hidden&&document.activeElement===promptInput')
    assert js('promptInput.value') == 'Generated unconfirmed prompt'
    js('sendPrompt()')
    wait("!promptBusy&&packets.filter(packet=>packet.type==='submit-prompt').length===1")
    assert js('promptInput.value') == ''
    assert js('promptUnconfirmed.hidden')
    assert js('promptUnconfirmedAgain.title') == 'Back to draft: nothing is sent'


TWO_AGENTS = """currentAgents.push({name:'OtherFixture',running:true,program:'codex'});
      createPane('OtherFixture',{paneId:'%902',windowId:'@902',width:80,height:20});setActive('%901');
      window.answers=['unknown'];window.send=packet=>{
        packets.push(packet);
        if(packet.type==='submit-prompt')queueMicrotask(()=>handle({type:'input-ack',paneId:packet.paneId,
          id:packet.inputAck,status:answers.shift()||'accepted'}));
        return true;
      };packets.length=0;promptInput.value='Generated unconfirmed prompt';"""
SUBMITTED = "packets.filter(packet=>packet.type==='submit-prompt').map(packet=>packet.paneId)"


def test_attachment_only_unknown_returns_to_the_draft_before_another_send(cockpit):
    js, wait, _ = terminal(cockpit)
    js.route_uploads()
    js(TWO_AGENTS + """
      const original=fetch;
      window.fetch=(url,options)=>url==='/telemetry/prompt-attachment'?
        Promise.resolve(Response.json({path:'./.orrery-input-files/'+'a'.repeat(32)+'.txt'})):original(url,options);
      promptInput.value='';promptFiles.add([new File(['Notes'],'Notes.txt')]);""")
    js.press()
    wait("!promptBusy&&!promptUnconfirmed.hidden")
    assert js("promptUnconfirmedMsg.textContent") == 'Not confirmed'
    assert js(SUBMITTED) == ['%901']
    js.press()
    wait("!promptBusy")
    assert js(SUBMITTED) == ['%901']
    assert js("!promptUnconfirmed.hidden&&promptFiles.entries.length===1")
    js.press('#promptUnconfirmedAgain')
    assert js("promptUnconfirmed.hidden&&promptFiles.entries.length===1")
    assert js(SUBMITTED) == ['%901']
    js.press()
    wait("!promptBusy&&promptUnconfirmed.hidden&&!promptFiles.entries.length")
    assert js(SUBMITTED) == ['%901','%901']


@pytest.mark.parametrize('draft', ['', 'Another draft'], ids=['empty', 'another-draft'])
def test_back_to_draft_restores_an_empty_composer_and_keeps_another_draft(cockpit, draft):
    js, wait, _ = terminal(cockpit)
    js(TWO_AGENTS + 'sendPrompt()')
    wait('!promptBusy&&!promptUnconfirmed.hidden')
    js(f"promptInput.value={json.dumps(draft)};promptInput.dispatchEvent(new Event('input',{{bubbles:true}}))")
    js('promptUnconfirmedAgain.click()')
    assert js(SUBMITTED) == ['%901']
    assert js('[promptInput.value,promptUnconfirmed.hidden]') == [draft or 'Generated unconfirmed prompt', True]
    if draft:
        assert js('promptHistory.at(-1)') == 'Generated unconfirmed prompt'
        assert js('toastEl.textContent') == 'The composer has another draft. ↑ recalls the earlier one.'


@pytest.mark.parametrize('change', ['switched', 'closed'])
def test_back_to_draft_sends_nothing_to_the_agent_shown_meanwhile(cockpit, change):
    """The button beside the notice sends nothing. The next ordinary Send follows the open pane."""
    js, wait, _ = terminal(cockpit)
    js(TWO_AGENTS + 'sendPrompt()')
    wait('!promptBusy&&!promptUnconfirmed.hidden')
    js("setActive('%902')" if change == 'switched' else
       "handle({type:'close',session:'ReviewFixture',paneId:'%901'})")
    wait("activeSession()==='OtherFixture'")
    js('promptUnconfirmedAgain.click()')
    time.sleep(.3)
    assert js(SUBMITTED) == ['%901']
    # Back in the composer, the draft is an ordinary one for the agent on screen.
    assert js('[promptInput.value,promptUnconfirmed.hidden]') == ['Generated unconfirmed prompt', True]
    js("setActive('%901');sendPrompt()" if change == 'switched' else 'sendPrompt()')
    wait("!promptBusy&&promptInput.value===''")
    assert js(SUBMITTED) == ['%901', '%901' if change == 'switched' else '%902']


def test_back_to_draft_does_not_move_a_prompt_for_another_machine_to_a_local_agent(cockpit):
    js, wait, _ = terminal(cockpit)
    js(TWO_AGENTS + """window.commits=0;const baseFetch=window.fetch;
      window.fetch=(url,options)=>String(url).endsWith('/view/terminal/commit')?
        Promise.resolve(Response.json({ok:true,state:commits++?'accepted':'unknown'})):baseFetch(url,options);
      window.openPeer=()=>openRemoteAgentTab({name:'PeerFixture',program:'codex',running:true},{slug:'node-b',name:'node-b'});
      openPeer();sendPrompt()""")
    wait('!promptBusy&&!promptUnconfirmed.hidden')
    js("setActive('%901');promptUnconfirmedAgain.click()")
    time.sleep(.3)
    assert js(f'[commits,{SUBMITTED}]') == [1, []]
    js('openPeer();sendPrompt()')
    wait("!promptBusy&&promptInput.value===''")
    assert js(f'[commits,{SUBMITTED}]') == [2, []]


def test_back_to_draft_leaves_the_chosen_recipients_for_the_next_send(cockpit):
    js, wait, _ = terminal(cockpit)
    js(TWO_AGENTS + """answers.push('refused');promptRecipients.set(['ReviewFixture','OtherFixture']);sendPrompt()""")
    wait('!promptBusy&&!promptUnconfirmed.hidden')
    js('promptUnconfirmedAgain.click()')
    time.sleep(.3)
    assert js(SUBMITTED) == ['%901', '%902']
    js('sendPrompt()')
    wait("!promptBusy&&promptInput.value===''")
    assert js(SUBMITTED) == ['%901', '%902'] * 2


def test_a_slow_ack_still_clears_the_draft_it_proved_was_delivered(cockpit):
    """A backend answer that lands after the cockpit's own receipt deadline."""
    js, wait, _ = terminal(cockpit)
    js(UNCONFIRMED_DIAGNOSTICS + """
      window.slowTimers=[];const liveTimeout=window.setTimeout;
      window.setTimeout=(callback,delay,...rest)=>{
        if(delay===6500){slowTimers.push(callback);return -1;}
        return liveTimeout(callback,delay,...rest);
      };
      window.send=packet=>{
        packets.push(packet);
        if(packet.type==='submit-prompt')window.finishSlowAck=()=>handle({type:'input-ack',paneId:packet.paneId,
          id:packet.inputAck,status:'accepted'});
        return true;
      };
      promptInput.value='Delivered after the receipt deadline';void sendPrompt();""")
    wait("typeof finishSlowAck==='function'&&slowTimers.length===1")
    js('slowTimers.forEach(callback=>callback())')
    wait('!promptBusy')
    assert js('promptInput.value') == 'Delivered after the receipt deadline'
    assert not js('promptUnconfirmed.hidden')
    js('finishSlowAck()')
    wait("promptInput.value===''")
    assert js('promptUnconfirmed.hidden')
    assert js('promptUnconfirmed.title') == ''
    assert js('diag') == [{'recipient': 'ReviewFixture', 'reason': 'delivery-unconfirmed'},
                          {'recipient': 'ReviewFixture', 'reason': 'delivered-not-cleared'}]


@pytest.mark.parametrize('appended', [False, True], ids=['untouched', 'appended'])
def test_a_slow_ack_after_back_to_draft_clears_only_an_unchanged_draft(cockpit, appended):
    js, wait, _ = terminal(cockpit)
    js("""window.slowTimers=[];const liveTimeout=window.setTimeout;
      window.setTimeout=(callback,delay,...rest)=>{
        if(delay===6500){slowTimers.push(callback);return -1;}
        return liveTimeout(callback,delay,...rest);
      };
      window.send=packet=>{
        packets.push(packet);
        if(packet.type==='submit-prompt')window.finishSlowAck=()=>handle({type:'input-ack',paneId:packet.paneId,
          id:packet.inputAck,status:'accepted'});
        return true;
      };
      promptInput.value='Delivered after the receipt deadline';void sendPrompt();""")
    wait("typeof finishSlowAck==='function'&&slowTimers.length===1")
    js('slowTimers.forEach(callback=>callback())')
    wait('!promptBusy&&!promptUnconfirmed.hidden')
    js('promptUnconfirmedAgain.click()')
    if appended:
        js("promptInput.value+=' and more';promptInput.dispatchEvent(new Event('input',{bubbles:true}))")
    js('finishSlowAck()')
    assert js('promptInput.value') == ('Delivered after the receipt deadline and more' if appended else '')
    assert js("packets.filter(packet=>packet.type==='submit-prompt').length") == 1


def test_document_notes_use_only_explicit_local_send_and_keep_the_draft_until_late_ack(cockpit):
    """Exercise the real desktop composer with fixture notes, not preview selection or a provider."""
    js, wait, client = terminal(cockpit)
    wait('readerReply!==null&&typeof OrreryConversationDocument!=="undefined"')
    js("""OrreryPeerFixture.resetSyntheticState();OrreryPeerFixture.setEnabled(true);""")
    wait('OrreryPeerFixture.isEnabled()&&!OrreryPeerFixture.isLiveMode()')
    js(UNCONFIRMED_DIAGNOSTICS + """
      window.noteRequests=[];window.peerDraftEvents=0;window.noteTimeouts=[];
      window.trustedNoteClicks=0;window.trustedNoteEnters=0;
      promptSendBtn.addEventListener('click',e=>{if(e.isTrusted)trustedNoteClicks++;});
      promptInput.addEventListener('keydown',e=>{if(e.isTrusted&&e.key==='Enter')trustedNoteEnters++;});
      document.addEventListener('oc:peer-send-draft',()=>peerDraftEvents++,true);
      const notesFetch=window.fetch;
      window.fetch=(url,options)=>{
        const path=String(url);
        if(path.includes('/telemetry/prompt-attachment')||path.includes('/telemetry/peer-relay/')){
          noteRequests.push(path);
          return Promise.resolve(new Response(null,{status:500}));
        }
        return notesFetch(url,options);
      };
      const noteTimeout=window.setTimeout;
      window.setTimeout=(callback,delay,...rest)=>{
        if(delay===6500){noteTimeouts.push(callback);return -1;}
        return noteTimeout(callback,delay,...rest);
      };
      window.send=packet=>{packets.push(packet);return true;};
      window.stageNotePair=(secondInstruction,more={})=>{
        readerReply.clear();
        const common={kind:'document',agent:'ReviewFixture',path:'/fixture/paper.md',
          documentToken:'fixture-document-token',isCurrent:()=>true,...more};
        return readerReply.add({...common,heading:'Methods',text:'First narrow quote',
          comment:'Clarify the argument'},undefined,{append:true}) &&
          readerReply.add({...common,heading:'Results',text:'Second narrow quote',
          comment:secondInstruction},undefined,{append:true});
      };
      currentAgents[0].act_state='work';document.dispatchEvent(new Event('oc:agents'));
    """)
    assert js("stageNotePair('')")
    assert js("promptSendBtn.disabled&&promptSendBtn.title!=='Stop agent (Esc)'")
    assert js("stageNotePair('State the comparison')")
    js("currentAgents[0].act_state='wait';document.dispatchEvent(new Event('oc:agents'))")
    wait("!promptSendBtn.disabled&&promptSendBtn.title==='Send message'")

    def click_send():
        before = js('trustedNoteClicks')
        point = js("""(()=>{const r=promptSendBtn.getBoundingClientRect();
          return {x:r.left+r.width/2,y:r.top+r.height/2};})()""")
        client.call('Input.dispatchMouseEvent', type='mousePressed', button='left', buttons=1, clickCount=1, **point)
        client.call('Input.dispatchMouseEvent', type='mouseReleased', button='left', buttons=0, clickCount=1, **point)
        assert js('trustedNoteClicks') == before + 1

    def assert_notes_unsent():
        assert js("""!promptBusy&&!promptInput.value&&readerReply.document.quotes.length===2&&
          !packets.some(p=>['submit-prompt','steer-prompt','interrupt','input'].includes(p.type))&&
          noteRequests.length===0&&peerDraftEvents===0""")

    # Notes of a PDF go by the button only: Enter is all that is wrong here.
    js("(async()=>{await hostPlatformReady;hostPlatform={...hostPlatform,host:'mac'};})()")
    assert js("stageNotePair('State the comparison',{path:'/fixture/paper.pdf',pdfRegionProof:{}})")
    wait("canStagePdfRegions('ReviewFixture')")
    assert js('documentNotesReady(readerReply.document)&&!promptSendBtn.disabled')
    js('promptInput.focus()')
    for kind in ('keyDown', 'keyUp'):
        client.call('Input.dispatchKeyEvent', type=kind, key='Enter', code='Enter', windowsVirtualKeyCode=13)
    assert js('trustedNoteEnters') == 1
    assert 'Choose Send' in js('toastEl.textContent')
    assert_notes_unsent()
    assert js("stageNotePair('State the comparison')")

    js("""promptRecipients.setParty(OrreryPeerFixture.visibleSnapshot().agents.find(
      a=>a.isLocal===false&&a.name==='Cipher'))""")
    assert js('promptRecipients.hasRemote()')
    click_send()
    assert 'original local Cockpit terminal' in js('toastEl.textContent')
    assert_notes_unsent()

    js("""promptRecipients.set([]);
      promptFiles.add([new File(['Synthetic attachment'],'fixture.txt',{type:'text/plain'})]);""")
    wait('promptFiles.entries.length===1&&!promptFiles.pending&&!promptSendBtn.disabled')
    click_send()
    assert 'without attachments' in js('toastEl.textContent')
    assert js('promptFiles.entries.length===1')
    assert_notes_unsent()
    js("promptFiles.clear();window.beforeNotesHistory=localStorage.getItem(PROMPT_HISTORY_KEY)")
    wait('!promptSendBtn.disabled')

    click_send()
    wait("packets.filter(p=>p.type==='submit-prompt').length===1&&noteTimeouts.length===1")
    packet = js("packets.find(p=>p.type==='submit-prompt')")
    assert (packet['paneId'], packet['session']) == ('%901', 'ReviewFixture')
    assert packet['data'] == (
        'Document notes: "ReviewFixture" | File: "/fixture/paper.md"'
        ' | Note 1: Heading: "Methods" | Quote: "First narrow quote" | Instruction: "Clarify the argument"'
        ' | Note 2: Heading: "Results" | Quote: "Second narrow quote" | Instruction: "State the comparison"'
    )
    js('noteTimeouts.shift()()')
    wait('!promptBusy&&!promptUnconfirmed.hidden&&!promptSendBtn.disabled')
    assert js("!promptInput.value&&readerReply.document.quotes.length===2")
    click_send()
    assert 'Delivery unconfirmed' in js('toastEl.textContent')
    assert js("packets.filter(p=>p.type==='submit-prompt').length") == 1
    js("""const sentNotePacket=packets.find(p=>p.type==='submit-prompt');
      handle({type:'input-ack',paneId:'%902',id:sentNotePacket.inputAck,status:'accepted'});""")
    assert js("!promptUnconfirmed.hidden&&readerReply.document.quotes.length===2")
    js("""handle({type:'input-ack',paneId:'%901',id:sentNotePacket.inputAck,status:'accepted'});""")
    wait('promptUnconfirmed.hidden&&!readerReply.hasReference')
    assert js("""!promptInput.value&&localStorage.getItem(PROMPT_HISTORY_KEY)===beforeNotesHistory&&
      packets.filter(p=>['submit-prompt','steer-prompt','interrupt','input'].includes(p.type)).length===1&&
      noteRequests.length===0&&peerDraftEvents===0""")
    assert js('diag') == [{'recipient': 'ReviewFixture', 'reason': 'delivery-unconfirmed'},
                          {'recipient': 'ReviewFixture', 'reason': 'delivered-not-cleared'}]


def test_a_refused_send_keeps_the_plain_draft_without_a_mark(cockpit):
    js, wait, _ = terminal(cockpit)
    js(UNCONFIRMED_DIAGNOSTICS + """
      window.send=packet=>{
        packets.push(packet);
        if(packet.type==='submit-prompt')queueMicrotask(()=>handle({type:'input-ack',paneId:packet.paneId,
          id:packet.inputAck,status:'refused'}));
        return true;
      };
      promptInput.value='Never pasted';sendPrompt();""")
    wait('!promptBusy')
    assert js('promptInput.value') == 'Never pasted'
    assert js('promptUnconfirmed.hidden')
    assert js('diag') == []


def test_a_refusal_shows_why_beside_the_composer(cockpit):
    """The terminal's reason reaches the operator, not only the log."""
    js, wait, _ = terminal(cockpit)
    js("""window.attempts=0;
      window.send=packet=>{
        packets.push(packet);
        if(packet.type==='submit-prompt'){
          const second=++attempts>1;
          queueMicrotask(()=>handle({type:'input-ack',paneId:packet.paneId,id:packet.inputAck,
            status:second?'accepted':'refused',reason:second?undefined:'input-not-found'}));
        }
        return true;
      };
      promptInput.value='Generated prompt for a dialog-stuck terminal';sendPrompt();""")
    wait('!promptBusy')
    assert js('promptInput.value') == 'Generated prompt for a dialog-stuck terminal'
    assert js("toastEl.textContent.includes('Not sent to ReviewFixture (no input box)')")
    assert not js('promptRefusal.hidden')
    assert js('promptRefusalText.textContent') == 'no input box'
    detail = js('promptRefusal.title')
    assert 'ReviewFixture' in detail and 'message box' in detail and 'selection dialog' in detail
    assert js("promptRefusal.getAttribute('aria-label')") == detail
    js('promptInput.dispatchEvent(new Event("input"));packets.length=0;sendPrompt()')
    wait("!promptBusy&&packets.some(packet=>packet.type==='submit-prompt')")
    assert js('promptRefusal.hidden')


def test_an_unknown_refusal_reason_is_named_in_the_operators_words(cockpit):
    js, wait, _ = terminal(cockpit)
    js("""window.send=packet=>{
        packets.push(packet);
        if(packet.type==='submit-prompt')queueMicrotask(()=>handle({type:'input-ack',paneId:packet.paneId,
          id:packet.inputAck,status:'refused',reason:'unmapped-code'}));
        return true;
      };
      promptInput.value='Generated prompt with an unmapped refusal';sendPrompt();""")
    wait('!promptBusy')
    assert js('promptRefusalText.textContent') == 'not accepted'
    assert 'unmapped-code' in js('promptRefusal.title')
    assert js("toastEl.textContent.includes('Not sent to ReviewFixture (not accepted)')")


def test_multiline_paste_refusal_explains_why_and_keeps_draft(cockpit):
    js, wait, _ = terminal(cockpit)
    js(r"""window.send=packet=>{
        if(packet.type==='submit-prompt')queueMicrotask(()=>handle({type:'input-ack',paneId:packet.paneId,
          id:packet.inputAck,status:'paste-unavailable'}));
        return true;
      };
      promptInput.value='First line\nSecond line';sendPrompt();""")
    wait("toastEl.textContent.includes('Could not verify multiline paste support')")
    assert js('promptInput.value') == 'First line\nSecond line'


def test_slash_picker_space_is_only_used_while_editing(cockpit):
    js, wait, _ = terminal(cockpit)
    js("""currentAgents[0].program='claude-code';
      const base=fetch;
      window.fetch=(url,options)=>String(url).startsWith('/telemetry/skills')
        ? Promise.resolve(Response.json({skills:[{name:'log',kind:'skill'}],prefix:'/'}))
        : base(url,options);
      skillCatalogs.clear();skillRequests.clear();
      promptInput.value='/lo';promptInput.focus();promptInput.setSelectionRange(3,3);
      promptInput.dispatchEvent(new Event('input'));""")
    wait("!slashMenu.hidden&&Array.from(slashMenu.querySelectorAll('.sm-name')).some(item=>item.textContent==='/log')")
    js("Array.from(slashMenu.querySelectorAll('.sm-it')).find(item=>item.querySelector('.sm-name').textContent==='/log').dispatchEvent(new MouseEvent('mousedown'));")
    assert js('promptInput.value') == '/log '
    js('sendPrompt()')
    wait("!promptBusy&&packets.some(packet=>packet.type==='submit-prompt')")
    assert js("packets.find(packet=>packet.type==='submit-prompt').data") == '/log'
    assert js('promptInput.value') == ''

    js("packets.length=0;promptInput.value='/log an argument ';sendPrompt()")
    wait("!promptBusy&&packets.some(packet=>packet.type==='submit-prompt')")
    assert js("packets.find(packet=>packet.type==='submit-prompt').data") == '/log an argument '


def test_card_fills_stage_and_resizes_the_textarea(cockpit):
    js, wait, _ = terminal(cockpit)
    assert js('promptInput.placeholder') == 'Message ReviewFixture'
    assert js("""(()=>{const card=promptInput.closest('.prompt-card').getBoundingClientRect();
        const stage=document.querySelector('.termstage').getBoundingClientRect();
        return [card.left-stage.left,stage.right-card.right]})()""") == [18, 18]
    js(r"promptInput.value='Several lines\n'.repeat(20);promptInput.dispatchEvent(new Event('input'))")
    wait('promptInput.clientHeight===Math.min(280,Math.floor(innerHeight*35/100)) && promptInput.scrollHeight>promptInput.clientHeight')
    assert js("packets.filter(packet=>packet.type==='resize')") == []
    js("promptInput.value='';promptInput.dispatchEvent(new Event('input'))")
    wait('promptInput.clientHeight===32')


@pytest.mark.parametrize('reduced', [False, True])
def test_action_switches_to_stop_only_for_an_empty_working_draft(cockpit, reduced):
    js, wait, client = terminal(cockpit)
    if reduced:
        client.call('Emulation.setEmulatedMedia', features=[{'name': 'prefers-reduced-motion', 'value': 'reduce'}])
    assert js('promptSendBtn.disabled')
    js("currentAgents[0].act_state='work';document.dispatchEvent(new Event('oc:agents'));promptSendBtn.click()")
    assert js('promptSendBtn.title') == 'Stop agent (Esc)'
    assert js("promptSendBtn.getAttribute('aria-label')") == 'Stop agent (Esc)'
    # Icon only: the square carries the action; no word is painted beside it.
    assert js('promptSendBtn.textContent.trim()') == ''
    assert js("Boolean(promptSendBtn.querySelector('.prompt-arrow'))&&Boolean(promptSendBtn.querySelector('.prompt-square'))")
    assert js("packets.find(packet=>packet.type==='interrupt').paneId") == '%901'
    wait("toastEl.textContent.includes('Interrupted → ReviewFixture')")
    square = "document.querySelector('.prompt-square').style.transform==='scale(1)'"
    if reduced:
        assert js(square)
    else:
        wait(square)
    js(r"promptInput.value='First line\nSecond line';promptInput.dispatchEvent(new Event('input'))")
    assert js('promptSendBtn.title') == 'Send message'
    js("promptInput.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape'}))")
    assert js("packets.filter(packet=>packet.type==='interrupt').length") == 2
    assert js('promptInput.value') == 'First line\nSecond line'
    if reduced:
        wait('promptInput.clientHeight===56')
    js("packets.length=0;promptSendBtn.click()")
    wait("packets.filter(packet=>packet.type==='submit-prompt').length===1")
    assert js("packets.filter(packet=>packet.type==='submit-prompt').map(packet=>packet.data)") == [
        'First line\nSecond line',
    ]
    # The empty composer of the still-working turn is a stop again; when the
    # turn ends the same button goes back to send and stays disabled.
    wait("promptSendBtn.title==='Stop agent (Esc)'")
    js("currentAgents[0].act_state='wait';document.dispatchEvent(new Event('oc:agents'))")
    assert js('promptSendBtn.title') == 'Send message'
    assert js('promptSendBtn.disabled')
    wait("document.querySelector('.prompt-square').style.transform==='scale(0)'")


def test_light_send_keeps_paper_fill_and_marks_only_a_sendable_draft(cockpit):
    js, wait, _ = terminal(cockpit)
    appearance = """(async()=>{
        await Promise.allSettled(promptSendBtn.getAnimations().map(animation=>animation.finished));
        const style=getComputedStyle(promptSendBtn);
        return [style.backgroundColor,style.borderColor,style.color,promptSendBtn.title];})()"""
    dark_idle = js(appearance)
    js("OrreryColorTheme.setPreference('light')")
    neutral = ['rgb(253, 252, 248)', 'rgb(131, 129, 121)', 'rgb(97, 94, 85)']
    assert js(appearance) == [*neutral, 'Send message']
    js("currentAgents[0].act_state='work';document.dispatchEvent(new Event('oc:agents'))")
    assert js(appearance) == [*neutral, 'Stop agent (Esc)']
    js("promptInput.value='Draft';promptInput.dispatchEvent(new Event('input'))")
    assert js(appearance) == [neutral[0], 'rgb(172, 117, 0)', 'rgb(137, 92, 0)', 'Send message']
    js("promptSendBtn.click()")
    wait("promptInput.value===''&&!promptBusy")
    assert js(appearance) == [*neutral, 'Stop agent (Esc)']
    js("currentAgents[0].act_state='wait';document.dispatchEvent(new Event('oc:agents'));OrreryColorTheme.setPreference('dark')")
    assert js(appearance) == dark_idle


def test_idle_escape_reports_key_delivery(cockpit):
    js, wait, _ = terminal(cockpit)
    js("""window.send=packet=>{
        packets.push(packet);
        if(packet.type==='interrupt')queueMicrotask(()=>handle({type:'input-ack',paneId:packet.paneId,
          id:packet.inputAck,status:'sent'}));
        return true;
      };
      promptInput.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape'}));""")
    wait("toastEl.textContent.includes('Esc → ReviewFixture')")
    assert js("packets.find(packet=>packet.type==='interrupt').paneId") == '%901'


def recipients(cockpit):
    js, wait, client = terminal(cockpit)
    js("""currentAgents.push(
      {name:'QuietCopernicus',running:true,program:'claude-code',category:'agent',annot:{role:'Reader motion'}},
      {name:'EmeraldBose',running:true,program:'codex',category:'agent',annot:{role:'Build verification'}},
      {name:'StillNewton',running:false,program:'codex',category:'agent'});
      for(const [i,name] of ['QuietCopernicus','EmeraldBose','StillNewton'].entries()){
        createPane(name,{paneId:'%'+(902+i),windowId:'@'+(902+i),width:80,height:20});
      }
      setActive('%901');promptInput.focus();""")
    return js, wait, client


def test_mention_matches_name_and_role_and_leaves_file_references(cockpit):
    js, wait, _ = recipients(cockpit)
    for query, found in [('bose', 'EmeraldBose'), ('quiet', 'QuietCopernicus'), ('motion', 'QuietCopernicus')]:
        js(f"promptInput.value='Please ask @{query}';promptInput.setSelectionRange(promptInput.value.length,promptInput.value.length);promptInput.dispatchEvent(new Event('input'))")
        wait(f"[...document.querySelectorAll('.prompt-mention-name')].some(node=>node.textContent==='{found}')")
        assert js("document.querySelector('.prompt-mention-row[aria-selected=true] .prompt-mention-name').textContent") == found
    js("promptInput.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',bubbles:true,cancelable:true}))")
    assert js('promptRecipients.names') == ['QuietCopernicus']
    assert js('promptInput.value') == 'Please ask '
    assert js("document.querySelector('.prompt-chosen').title") == 'QuietCopernicus'
    for token in ('@/tmp/sample.md', '@~/sample.md', '@.agents/skills', '@docs/sample.md', '@summary.md'):
        js(f"promptInput.value='{token}';promptInput.setSelectionRange(promptInput.value.length,promptInput.value.length);promptInput.dispatchEvent(new Event('input'))")
        assert js("promptInput.getAttribute('aria-expanded')") == 'false'
        assert js('promptInput.value') == token
    assert js("OrreryPromptRecipients.queryAt('@docs/sample.md',5,5)") is None
    js("promptInput.setSelectionRange(0,0);promptInput.dispatchEvent(new KeyboardEvent('keydown',{key:'Backspace',bubbles:true,cancelable:true}))")
    assert js('promptRecipients.names') == []
    assert js("packets.filter(packet=>['input','submit-prompt'].includes(packet.type))") == []


@pytest.mark.parametrize('status', ['accepted', 'refused', 'unknown'])
def test_roster_selection_sends_each_agent_once_and_keeps_only_failed_targets(cockpit, status):
    rejected = status != 'accepted'
    js, wait, _ = recipients(cockpit)
    js("""currentAgents[0].category='agent';liveRosterAgents=currentAgents;renderRoster();setRosterSelectMode(true);
      for(const name of ['ReviewFixture','QuietCopernicus','EmeraldBose'])bulkSelectedAgents.add(name);
      updateRosterBulkUI();rosterBulkMessage.click();packets.length=0;
      window.receipts=[];
      document.addEventListener('oc:prompt-submitted',event=>receipts.push(event.detail));
      promptInput.value='Shared draft';promptInput.dispatchEvent(new Event('input'));""")
    assert js('promptRecipients.names') == ['ReviewFixture', 'QuietCopernicus', 'EmeraldBose']
    js("""window.send=packet=>{
      packets.push(packet);
      if(packet.inputAck)queueMicrotask(()=>handle({type:'input-ack',paneId:packet.paneId,id:packet.inputAck,
        status:packet.paneId==='%902'?"""+repr(status)+""":'accepted'}));
      return true;
    };promptSendBtn.click()""")
    wait("!promptBusy")
    assert js('activeId') == '%901'
    expected = ['%901', '%903'] if rejected else ['%901', '%902', '%903']
    assert js("packets.filter(packet=>packet.type==='submit-prompt').map(packet=>packet.paneId)") == ['%901','%902','%903']
    assert js("packets.filter(packet=>packet.type==='submit-prompt').map(packet=>packet.data)") == [
        'Also sent to QuietCopernicus, EmeraldBose. You can contact each other via ORRERY Mail.\n\nShared draft',
        'Also sent to ReviewFixture, EmeraldBose. You can contact each other via ORRERY Mail.\n\nShared draft',
        'Also sent to ReviewFixture, QuietCopernicus. You can contact each other via ORRERY Mail.\n\nShared draft',
    ]
    assert js("receipts.map(receipt=>receipt.name)") == [
        {'%901':'ReviewFixture','%902':'QuietCopernicus','%903':'EmeraldBose'}[pane] for pane in expected
    ]
    assert js("receipts.map(receipt=>receipt.broadcastCount)") == [len(expected)] * len(expected)
    assert js('promptRecipients.names') == (['QuietCopernicus'] if rejected else [])
    assert js('promptInput.value') == ('Shared draft' if rejected else '')
    if status == 'refused':
        assert js("toastEl.textContent.includes('Not sent to QuietCopernicus')")
    if status == 'unknown':
        assert js("toastEl.textContent.includes('Delivery unconfirmed for QuietCopernicus')")


def test_multi_send_continues_after_a_recipient_preparation_fails(cockpit):
    js, wait, _ = recipients(cockpit)
    js("""window.failedRouting=[];
      const liveFetch=fetch, originalResolver=resolveComposerTarget;
      window.fetch=(url,opts)=>{
        if(url==='/telemetry/prompt-routing-failure'){
          failedRouting.push(JSON.parse(opts.body));return Promise.resolve(new Response(null,{status:204}));
        }
        return liveFetch(url,opts);
      };
      resolveComposerTarget=(record,connection)=>record.name==='QuietCopernicus'?
        Promise.reject(new Error('fixture error')):originalResolver(record,connection);
      promptRecipients.set(['ReviewFixture','QuietCopernicus','EmeraldBose']);
      promptInput.value='Shared draft';sendPrompt();""")
    wait('!promptBusy')
    assert js("packets.filter(packet=>packet.type==='submit-prompt').map(packet=>packet.session)") == [
        'ReviewFixture', 'EmeraldBose',
    ]
    assert js('failedRouting') == [{'recipient': 'QuietCopernicus', 'reason': 'preparation-failed'}]
    assert js('promptRecipients.names') == ['QuietCopernicus']
    assert js("toastEl.textContent.includes('Not sent to QuietCopernicus')")


@pytest.mark.parametrize('attach_status', ['reset', 'error'])
def test_batch_opens_an_unopened_recipient_and_reports_its_attach_refusal(cockpit, attach_status):
    js, wait, _ = terminal(cockpit)
    js("window.attachStatus=" + repr(attach_status) + """;
      const name='QuietCopernicus';
      currentAgents.push({name,running:true,program:'claude-code',category:'agent'});
      availableSessions.set(name,name);
      const originalSend=window.send;
      window.send=packet=>{
        if(packet.type==='attach'&&packet.session===name)queueMicrotask(()=>{
          if(attachStatus==='error'){
            handle({type:'error',session:name,message:'maximum 12 attached sessions per client'});
          }else{
            handle({type:'reset',session:name,incarnation:'second',
              panes:[{paneId:'%902',windowId:'@902',width:80,height:20,active:true}]});
          }
        });
        return originalSend(packet);
      };
      promptRecipients.set([name,'ReviewFixture']);
      promptInput.value='Shared draft';sendPrompt();""")
    wait("!promptBusy&&packets.some(packet=>packet.type==='submit-prompt')")
    assert js("packets.find(packet=>packet.type==='attach').session") == 'QuietCopernicus'
    assert js('activeId') == '%901'
    expected = ['QuietCopernicus', 'ReviewFixture'] if attach_status == 'reset' else ['ReviewFixture']
    assert js("packets.filter(packet=>packet.type==='submit-prompt').map(packet=>packet.session)") == expected
    assert js('promptInput.value') == ('' if attach_status == 'reset' else 'Shared draft')
    if attach_status == 'error':
        assert 'QuietCopernicus (maximum 12 attached sessions per client)' in js('toastEl.textContent')


def test_recipient_visibility_menu_keeps_hidden_drafts_private(cockpit):
    js, wait, _ = recipients(cockpit)
    js("""window.visibilityButton=document.querySelector('.prompt-visibility-trigger');
      window.visibilityOptions=[...document.querySelectorAll('.prompt-visibility-option')];
      promptRecipients.set(['ReviewFixture']);""")
    assert js("visibilityButton.parentElement.hidden")
    js("promptRecipients.set(['ReviewFixture','QuietCopernicus']);visibilityButton.click()")
    assert js("visibilityButton.title") == 'Visible recipients (To/Cc)'
    assert js("document.activeElement===visibilityOptions[0]")
    js("""document.activeElement.dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowDown',bubbles:true}));
      document.activeElement.click()""")
    assert js("visibilityButton.title") == 'Hidden recipients (Bcc)'
    assert js("visibilityOptions[1].getAttribute('aria-label')") == 'Hidden recipients (Bcc)'
    assert js("localStorage.getItem(PROMPT_VISIBILITY_KEY)") == 'hidden'
    assert js("visibilityButton.getAttribute('aria-expanded')") == 'false'
    js("promptInput.value='Independent draft';sendPrompt()")
    wait("!promptBusy")
    assert js("packets.filter(packet=>packet.type==='submit-prompt').map(packet=>packet.data)") == [
        'Independent draft', 'Independent draft',
    ]
    assert js("localStorage.getItem(PROMPT_VISIBILITY_KEY)") is None
    js("promptRecipients.set(['ReviewFixture','QuietCopernicus'])")
    assert js("visibilityButton.title") == 'Visible recipients (To/Cc)'


def test_visible_recipients_do_not_prepend_a_header_to_slash_commands(cockpit):
    js, wait, _ = recipients(cockpit)
    js("promptRecipients.set(['ReviewFixture','QuietCopernicus']);promptInput.value='/help';sendPrompt()")
    wait("!promptBusy")
    assert js("packets.filter(packet=>packet.type==='submit-prompt').map(packet=>packet.data)") == [
        '/help', '/help',
    ]


@pytest.mark.parametrize('claude_status', ['accepted', 'unknown'])
def test_attachment_drop_remove_and_delivery_per_cli(cockpit, claude_status):
    js, wait, _ = recipients(cockpit)
    js.route_uploads()
    js("""window.uploads=[];
      const base=fetch;
      window.fetch=(url,options)=>{
        if(!String(url).includes('/telemetry/prompt-attachment'))return base(url,options);
        uploads.push(JSON.parse(options.body));
        return Promise.resolve(Response.json({path:'./.orrery-input-files/'+'a'.repeat(32)+'.txt'}));
      };
      window.dropFile=()=>{
        const transfer=new DataTransfer();
        transfer.items.add(new File(['Fixture data'],'notes.txt',{type:'text/plain'}));
        document.querySelector('.promptbar').dispatchEvent(new DragEvent('drop',{dataTransfer:transfer,bubbles:true,cancelable:true}));
      };
      hostPlatform={host:'wsl',file_paste:false};
      dropFile();""")
    assert js("document.querySelector('.prompt-file-name').textContent") == 'notes.txt'
    js("document.querySelector('.prompt-file-remove').click()")
    assert js("document.querySelector('.prompt-attachments').hidden")

    assert js('uploads.length') == 0
    js("window.claudeStatus="+json.dumps(claude_status)+""";
      dropFile();promptRecipients.set(['ReviewFixture','QuietCopernicus']);
      window.send=packet=>{
        packets.push(packet);
        if(packet.type==='submit-prompt')queueMicrotask(()=>handle({type:'input-ack',paneId:packet.paneId,
          id:packet.inputAck,status:packet.paneId==='%902'?claudeStatus:'accepted'}));
        return true;
      };
      promptInput.value='Read this';promptInput.dispatchEvent(new Event('input'));promptSendBtn.click()""")
    wait('!promptBusy')
    assert js("uploads.map(upload=>[upload.session,upload.format,atob(upload.data)])") == [
        ['ReviewFixture', 'txt', 'Fixture data'], ['QuietCopernicus', 'txt', 'Fixture data'],
    ]
    assert js("packets.filter(packet=>packet.type==='submit-prompt').map(packet=>packet.data)") == [
        'Also sent to QuietCopernicus. You can contact each other via ORRERY Mail.\n\n'
        'Read this\n\n./.orrery-input-files/' + 'a' * 32 + '.txt',
        'Also sent to ReviewFixture. You can contact each other via ORRERY Mail.\n\n'
        'Read this\n\n@./.orrery-input-files/' + 'a' * 32 + '.txt ',
    ]
    assert js("packets.filter(packet=>packet.type==='input')") == []
    assert js("document.querySelector('.prompt-attachments').hidden") == (claude_status == 'accepted')
    if claude_status == 'unknown':
        assert js('promptInput.value') == 'Read this'
        assert js('promptRecipients.names') == ['QuietCopernicus']
        assert js("promptFiles.entries.map(entry=>entry.file.name)") == ['notes.txt']
        assert js("toastEl.textContent.includes('Delivery unconfirmed for QuietCopernicus')")


def test_native_attachments_send_the_workspace_copy_or_disclose_the_original_path(cockpit):
    js, wait, _ = recipients(cockpit)
    js("""window.uploads=[];
      const base=fetch;
      window.fetch=(url,options)=>{
        if(!String(url).includes('/telemetry/prompt-attachment'))return base(url,options);
        const entry=JSON.parse(options.body);
        uploads.push(entry);
        return Promise.resolve(Response.json(entry.sourcePath.endsWith('.mov')?
          {original:true,path:entry.sourcePath}:{path:'./.orrery-input-images/'+'a'.repeat(32)+'.png'}));
      };
      promptFiles.addPaths(['/fixture/Desktop/Screenshot.png','/fixture/Big movie.mov']);
      promptInput.value='Compare these';
      sendPrompt();""")
    wait('!promptBusy')
    assert js("uploads.map(({kind,sourcePath})=>[kind,sourcePath])") == [
        ['path', '/fixture/Desktop/Screenshot.png'], ['path', '/fixture/Big movie.mov'],
    ]
    assert js("packets.filter(packet=>packet.type==='submit-prompt').map(packet=>packet.data)") == [
        "Compare these\n\n./.orrery-input-images/" + "a" * 32 + ".png\n[file: '/fixture/Big movie.mov']",
    ]
    assert js("toastEl.textContent.includes('Original file path sent (over 50 MiB)')")


@pytest.mark.parametrize('shell', ['old-mac-app', 'new-mac-app', 'wsl-browser'])
def test_attachment_picker_uses_the_browser_file_input(cockpit, shell, tmp_path):
    js, wait, client, _, _ = cockpit
    if shell.endswith('-app'):
        client.call('Page.addScriptToEvaluateOnNewDocument', source=(
            "window.nativePickerCalls=[];window.__TAURI__={core:{invoke:async cmd=>{"
            "if(cmd!=='pick_attachment_paths')throw Error('Fixture IPC');nativePickerCalls.push(cmd);"
            + ("throw Error('Unknown command');" if shell=='old-mac-app' else "return ['/fixture/Desktop/Notes.txt'];")
            + "}}};"))
        client.call('Page.reload', ignoreCache=True)
        wait("Boolean(window.nativePickerCalls)&&typeof conversationView!=='undefined'&&typeof createPane==='function'")
        js("clearTimeout(reconnectTimer);scheduleReconnect=()=>{}")
    js, wait, client = recipients(cockpit)
    js.route_uploads()
    js("""window.uploads=[];window.opens=0;
      const input=document.getElementById('promptFilePicker');
      input.click=()=>{opens++};
      const base=fetch;
      window.fetch=(url,options)=>{
        if(url!=='/telemetry/prompt-attachment')return base(url,options);
        uploads.push(JSON.parse(options.body));
        return Promise.resolve(Response.json({path:'./.orrery-input-files/'+'a'.repeat(32)+'.txt'}));
      };
      hostPlatform={host:""" + json.dumps('wsl' if shell=='wsl-browser' else 'mac') + """,file_paste:false};
      document.getElementById('promptClip').click();""")
    assert js('opens') == 1
    assert js('window.nativePickerCalls||[]') == []
    source = tmp_path / 'Desktop' / 'Notes.txt'
    source.parent.mkdir()
    source.write_text('Browser-readable bytes')
    document = client.call('DOM.getDocument')
    selected = client.call('DOM.querySelector', nodeId=document['root']['nodeId'], selector='#promptFilePicker')
    client.call('DOM.setFileInputFiles', nodeId=selected['nodeId'], files=[str(source)])
    wait("promptFiles.entries.length===1")
    js("sendPrompt()")
    wait("!promptBusy&&uploads.length===1")
    assert js("uploads.map(({kind,sourcePath,data})=>[kind,sourcePath??null,atob(data)])") == [
        ['file', None, 'Browser-readable bytes']]
    assert js("packets.some(packet=>packet.type==='submit-prompt'&&packet.data.includes('.orrery-input-files'))")


def test_attachment_refusal_keeps_the_draft_and_explains_the_workspace_issue(cockpit):
    js, wait, _ = recipients(cockpit)
    js.route_uploads()
    js("""const base=fetch;
      window.fetch=(url,options)=>url==='/telemetry/prompt-attachment'?
        Promise.resolve(Response.json({error:'attachment_workspace_unwritable'},{status:422})):
        base(url,options);
      promptFiles.add([new File(['Fixture data'],'notes.txt')]);
      promptInput.value='Keep this draft';
      sendPrompt();""")
    wait("!promptBusy&&toastEl.textContent.includes('Check its permissions')")
    assert js("promptInput.value==='Keep this draft'&&promptFiles.entries.length===1")
    assert not js("packets.some(packet=>packet.type==='submit-prompt')")


@pytest.mark.parametrize('route, program', [
    ('browser-files', 'claude-code'), ('mac-app', 'claude-code'),
    ('mac-http', 'claude-code'), ('mac-old-files', 'claude-code'),
    ('mac-new-files', 'claude-code'),
    ('browser-files', 'codex'), ('browser-files', 'dsh'),
    ('browser-files', 'hermes'), ('browser-files', 'agy'),
])
def test_clipboard_attachments_are_staged_and_removable_until_send(cockpit, route, program):
    from test_conversation_input_images import png

    js, wait, client = recipients(cockpit)
    js.route_uploads()
    picture = base64.b64encode(png()).decode()
    snapshot = {'attachments': [
        {'name': 'Clipboard image.png', 'type': 'image/png', 'data': picture},
        {'name': '資料 1.md', 'data': base64.b64encode(b'# Clipboard note').decode()},
    ]}
    js('window.copyFixture='+json.dumps(snapshot)+';window.pasteRoute='+json.dumps(route)+
       ';window.pasteProgram='+json.dumps(program)+r""";
      window.reads=[];window.uploads=[];window.releaseClipboard=null;
      window.clipboardReply=()=>new Promise(resolve=>{releaseClipboard=()=>resolve(copyFixture)});
      const base=fetch;
      window.fetch=(url,options)=>{
        const path=new URL(url,location.href).pathname;
        if(path==='/telemetry/clipboard/attachments'){
          reads.push([path,options.method,options.body]);
          return clipboardReply().then(payload=>Response.json(payload));
        }
        if(path!=='/telemetry/prompt-attachment')return base(url,options);
        uploads.push(JSON.parse(options.body));
        return Promise.resolve(Response.json({path:'./.orrery-input-images/'+'a'.repeat(32)+'.png'}));
      };
      if(['mac-app','mac-old-files','mac-new-files'].includes(pasteRoute))window.__TAURI__={core:{invoke:(cmd,args)=>{
        reads.push([cmd,args.attachments]);
        return pasteRoute==='mac-old-files'?Promise.resolve(['/fixture/Desktop/legacy.png']):clipboardReply();
      }}};
      hostPlatform={host:pasteRoute.startsWith('mac')?'mac':'wsl',file_paste:pasteRoute!=='browser-files'};
      window.send=packet=>{
        packets.push(packet);
        if(packet.inputAck)queueMicrotask(()=>handle({type:'input-ack',paneId:packet.paneId,id:packet.inputAck,status:'accepted'}));
        return true;
      };
      window.pasteFixture=mode=>{
        const clipboard=new DataTransfer();
        if(mode==='text')clipboard.setData('text/plain','ordinary text');
        else if(pasteRoute.endsWith('-files')){
          const image=Uint8Array.from(atob(copyFixture.attachments[0].data),c=>c.charCodeAt(0));
          clipboard.items.add(new File([image],'Clipboard image.png',{type:'image/png'}));
          clipboard.items.add(new File(['# Clipboard note'],'資料 1.md',{type:'text/markdown'}));
          clipboard.setData('text/plain','This file paste must not replace the draft.');
        }
        return promptInput.dispatchEvent(new ClipboardEvent('paste',{clipboardData:clipboard,bubbles:true,cancelable:true}));
      };
      currentAgents[0].program=pasteProgram;
      promptInput.value='Compare the pasted screenshot.';
      promptInput.dispatchEvent(new Event('input'));
      packets.length=0;
    """)
    assert js("pasteFixture('text')") is True
    assert js('reads.length') == 0
    assert not js("pasteFixture('files')")
    if not route.endswith('-files'):
        wait('releaseClipboard!==null')
        assert js('promptFiles.pending&&promptSendBtn.disabled')
        js('void sendPrompt()')
        assert js('uploads.length') == 0
        assert js("packets.filter(packet=>['input','submit-prompt'].includes(packet.type))") == []
        js('releaseClipboard()')
    wait("document.querySelector('.prompt-file-preview')?.naturalWidth===640")
    assert js("Array.from(document.querySelectorAll('.prompt-file-name'),node=>node.textContent)") == [
        'Clipboard image.png', '資料 1.md']
    expected_reads = ([['clipboard_file_paths', True]] if route == 'mac-app' else
                      [] if route.endswith('-files') else
                      [['/telemetry/clipboard/attachments', 'POST', '{}']])
    assert js('reads') == expected_reads
    assert js('promptInput.value') == 'Compare the pasted screenshot.'
    assert js('uploads.length') == 0
    assert js("packets.filter(packet=>['input','submit-prompt'].includes(packet.type))") == []

    capture = os.environ.get('ORRERY_PASTE_CAPTURE_DIR')
    if capture and route == 'browser-files' and program == 'claude-code':
        js("document.querySelector('.prompt-ava').src='/cockpit-assets/anthropic.svg'")
        wait("document.querySelector('.prompt-ava').naturalWidth>0")
        for theme in ('dark', 'light'):
            js('OrreryColorTheme.setPreference('+json.dumps(theme)+')')
            js('new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))')
            result = client.call('Page.printToPDF', paperWidth=1600/96, paperHeight=1000/96,
                                 marginTop=0, marginRight=0, marginBottom=0, marginLeft=0,
                                 printBackground=True)
            (Path(capture)/('paste-'+theme+'.pdf')).write_bytes(base64.b64decode(result['data']))

    js("document.querySelector('.prompt-file-remove[aria-label=\"Remove 資料 1.md\"]').click()")
    assert js('promptFiles.entries.length') == 1
    js('void sendPrompt()')
    wait("!promptBusy && promptFiles.entries.length===0")
    assert js("uploads.map(upload=>[upload.kind,upload.label,upload.data])") == [
        ['image', 'Clipboard image.png', picture]]
    path = './.orrery-input-images/'+'a'*32+'.png'
    reference = '@'+path+' ' if program == 'claude-code' else path
    assert js("packets.filter(packet=>packet.type==='submit-prompt').map(packet=>packet.data)") == [
        'Compare the pasted screenshot.\n\n' + reference]
    assert js("packets.filter(packet=>packet.type==='input')") == []


@pytest.mark.parametrize('variant', ['plain', 'quoted', 'quoted-attachments-only', 'quoted-early-record'])
def test_reader_shows_selected_attachments_before_and_after_recording(cockpit,tmp_path,variant):
    from test_conversation_submissions import prepare
    from test_conversation_providers import claude,line,row
    from test_conversation_input_images import decorate,png
    from mobile_image import save_image
    from mobile_file import save_file
    js,wait,client=prepare(cockpit,'claude')
    js.route_uploads()
    png_data=base64.b64encode(png()).decode()
    paths=[save_image(tmp_path,png_data,label='Comparison.png'),
           save_file(tmp_path,{'format':'md','data':base64.b64encode(b'# File example').decode()},label='Notes.md')]
    paths=['./'+str(Path(path).relative_to(tmp_path)) for path in paths]
    text='' if variant=='quoted-attachments-only' else 'Compare these two attachments.'
    quoted=variant!='plain'
    if quoted:
        assert js("""readerReply.add({agent:'ReviewFixture',role:'user',eventId:'old',
          text:'Compare against this earlier message.',isCurrent:()=>true})""")
    body='\n\n'.join(part for part in (text,'\n'.join('@'+path for path in paths)) if part)
    sent=js('readerReply.compose('+json.dumps(body)+')')
    native=tmp_path/'native.jsonl'
    native.write_bytes(line(dict(claude('user',sent,cwd=str(tmp_path)),timestamp=js('new Date(clock+1000).toISOString()'))))
    binding=row(native,'claude-code')
    store,events=decorate(binding)
    picture,document=events[0]['references']
    previews={ref['id']:store.read(ref['id'],binding) for ref in (picture,document)}
    thumbnail=store.read(picture['id'],binding,thumbnail=True)
    js("""window.savedFixturePaths="""+json.dumps(paths)+""";window.uploads=[];
      const base=fetch;
      window.fetch=(url,options)=>{
        if(!String(url).includes('/telemetry/prompt-attachment'))return base(url,options);
        uploads.push(JSON.parse(options.body));return Promise.resolve(Response.json({path:savedFixturePaths[uploads.length-1]}));
      };
      window.attachmentAttempts=[];
      document.addEventListener('oc:prompt-sending',event=>attachmentAttempts.push(event.detail));
      window.send=packet=>{
        packets.push(packet);
        if(packet.type==='submit-prompt')
          window.finishAttachmentSend=()=>handle({type:'input-ack',paneId:packet.paneId,id:packet.inputAck,status:'accepted'});
        return true;
      };
      const transfer=new DataTransfer();
      transfer.items.add(new File([Uint8Array.from(atob("""+json.dumps(png_data)+"""),c=>c.charCodeAt(0))],'Comparison.png',{type:'image/png'}));
      transfer.items.add(new File(['# File example'],'Notes.md',{type:'text/markdown'}));
      currentAgents[0].program='claude-code';
      document.querySelector('.promptbar').dispatchEvent(new DragEvent('drop',{dataTransfer:transfer,bubbles:true,cancelable:true}));
      promptInput.value="""+json.dumps(text)+""";void sendPrompt();""")
    wait("typeof finishAttachmentSend==='function'&&reader.querySelector('.conversation-submission .conversation-inline-image img')?.naturalWidth===640")
    js("window.attachmentBubble=reader.querySelector('.conversation-submission');"
       "window.pendingThumbnail=attachmentBubble.querySelector('.conversation-inline-image img').src")
    assert js("attachmentBubble.dataset.state")=='sending'
    assert js("attachmentAttempts[0].origin.width>0")
    assert js("attachmentBubble.querySelector('.conversation-submission-text').textContent")==text
    assert js("attachmentBubble.textContent.includes('Notes.md')")
    assert not js("attachmentBubble.textContent.includes('.orrery-input-')")
    if quoted:
        assert js("attachmentBubble.querySelector('.conversation-reference-quote').textContent")=='Compare against this earlier message.'
        assert js("attachmentBubble.querySelector('.conversation-reference-body .conversation-file')!==null")
        assert js("attachmentBubble.querySelector('.conversation-reference-body .conversation-inline-image img').naturalWidth")==640
    else:
        assert not js("attachmentBubble.querySelector('.conversation-reference-link')")
    assert js("uploads.map(upload=>upload.label)")==['Comparison.png','Notes.md']
    assert js("packets.filter(packet=>packet.type==='submit-prompt').map(packet=>packet.data)")==[sent+' ']
    assert js("packets.filter(packet=>packet.type==='input')") == []
    capture=os.environ.get('ORRERY_ATTACHMENT_CAPTURE_DIR')
    def save_capture(name):
        if os.environ.get('CDP_PDF_ON_TIMEOUT'):
            result=client.call('Page.printToPDF',paperWidth=1600/96,paperHeight=1000/96,
                               marginTop=0,marginRight=0,marginBottom=0,marginLeft=0,printBackground=True)
            suffix='.pdf'
        else:
            result=client.call('Page.captureScreenshot',format='png')
            suffix='.png'
        (Path(capture)/(variant+'-'+name+suffix)).write_bytes(base64.b64decode(result['data']))
    def read_record():
        js('window.verifiedAttachments='+json.dumps(events)+';window.verifiedPreviews='+json.dumps(previews)+';window.verifiedThumb='+json.dumps(thumbnail)+';'
           'OrreryConversationSource.Source.prototype.reference=async(ref,{thumbnail}={})=>thumbnail?verifiedThumb:verifiedPreviews[ref];'
           'OrreryConversationSource.Source.prototype.read=async()=>({provider:"claude",mode:"cursor",events:[oldRecord,...verifiedAttachments],after:"end"});'
           'conversationView.refresh()')

    if variant=='quoted-early-record':
        read_record()
        wait("reader.querySelector('.conversation-event .conversation-inline-image img')?.naturalWidth===320")
        # The record takes the place of the sending row before the receipt.
        assert js("!attachmentBubble.isConnected&&!reader.querySelector('.conversation-submission')")
        assert js("promptBusy")
        js('finishAttachmentSend()')
    else:
        js('finishAttachmentSend()')
        wait("!promptBusy&&attachmentBubble.dataset.state==='awaiting'")
        assert js("attachmentBubble===reader.querySelector('.conversation-submission')")
        if capture:save_capture('pending')
        read_record()
    wait("reader.querySelector('.conversation-event .conversation-inline-image img')?.naturalWidth===320&&!reader.querySelector('.conversation-submission')")
    assert not js("fetch(pendingThumbnail).then(()=>true,()=>false)")
    assert not js("reader.querySelector('.conversation-event .conversation-input-images').parentElement.textContent.includes('.orrery-input-')")
    chips=js("Array.from(reader.querySelectorAll('.conversation-event button.conversation-file'),"+
             "chip=>[chip.dataset.refId,chip.textContent])")
    assert any(ref==document['id'] and 'Notes.md' in label for ref,label in chips),chips
    if quoted:
        assert js("reader.querySelector('.conversation-event .conversation-reference-quote').textContent")=='Compare against this earlier message.'
        assert js("reader.querySelector('.conversation-event .conversation-reference-body .conversation-text').textContent")==text
        assert js("reader.querySelector('.conversation-event .conversation-reference-body "
                  "button[data-ref-id="+json.dumps(document['id'])+"]')!==null")
    if capture:
        for theme in ('dark','light'):
            js('OrreryColorTheme.setPreference('+json.dumps(theme)+')')
            js('new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))')
            save_capture(theme)
    js("reader.querySelector('.conversation-event .conversation-inline-image').click()")
    wait("reader.querySelector('.conversation-preview-image')?.naturalWidth===640")


def test_skill_kind_namespace_retry_switch_and_multiline_fix(cockpit):
    js, wait, _ = recipients(cockpit)
    js("""window.requestedSkills=[];const base=fetch;
      window.fetch=(url,options)=>{
        const parsed=new URL(url,location.href);
        if(parsed.pathname!=='/telemetry/skills')return base(url,options);
        const program=parsed.searchParams.get('program');
        requestedSkills.push(program);
        if(requestedSkills.filter(key=>key===program).length===1&&program==='codex')
          return Promise.resolve(Response.json({}, {status:503}));
        const skills=program==='codex'?[
          {name:'status',kind:'builtin'},{name:'status',kind:'skill'},{name:'release-check',kind:'skill'},{name:'log',kind:'skill'}
        ]:[{name:'ops:review',kind:'skill'}];
        return Promise.resolve(Response.json({skills,prefix:program==='codex'?'$':'/'}));
      };
      skillCatalogs.clear();skillRequests.clear();
      window.draft=value=>{promptInput.value=value;promptInput.focus();
        promptInput.setSelectionRange(value.length,value.length);promptInput.dispatchEvent(new Event('input'));
      };
      draft('/re');""")
    wait("requestedSkills.filter(key=>key==='codex').length===1&&!skillRequests.size")
    js("draft('/rel')")
    wait("slashMenu.textContent.includes('$release-check')")
    assert js("requestedSkills.filter(key=>key==='codex').length") == 2
    js("draft('/sta')")
    assert js("slashMenu.querySelector('.sm-name').textContent") == '/status'
    js("draft('/status');sendPrompt()")
    wait(r"packets.some(packet=>packet.type==='submit-prompt')")
    assert js("packets.find(packet=>packet.type==='submit-prompt').data") == '/status'
    js(r"packets.length=0;draft('  /release-check extra\nsecond note');sendPrompt()")
    assert js('!sendGuard.hidden')
    assert js('guardArmed.fix') == '  $release-check extra\nsecond note'
    js('sendGuardFix.click()')
    wait(r"packets.some(packet=>packet.type==='submit-prompt')")
    assert js("packets.find(packet=>packet.type==='submit-prompt').data") == '  $release-check extra\nsecond note'
    js("draft('/log');sendPrompt()")
    assert js('guardArmed.fix') == '$log'
    js("setActive('%902');draft('/ops:')")
    wait("slashMenu.textContent.includes('/ops:review')")
    js("draft('/re');setActive('%901')")
    assert js("!slashMenu.hidden&&slashMenu.textContent.includes('$release-check')")
    assert js("requestedSkills.filter(key=>key==='codex').length") == 2


def test_a_recipient_pin_survives_the_draft_and_refuses_a_reused_name(cockpit):
    js, wait, _ = recipients(cockpit)
    js("""currentAgentNamed('QuietCopernicus').created=1;
      promptRecipients.set(['QuietCopernicus']);promptInput.value='Keep the intended recipient';saveDraft();""")
    assert js("JSON.parse(localStorage.getItem(PROMPT_RECIPIENTS_KEY))") == [
        {'name': 'QuietCopernicus', 'created': 1},
    ]
    js("currentAgentNamed('QuietCopernicus').created=2;packets.length=0;sendPrompt()")
    wait("!promptBusy")
    assert js("packets.filter(packet=>['input','submit-prompt'].includes(packet.type))") == []
    assert js("toastEl.textContent") == 'Not sent to QuietCopernicus (Terminal or recipient changed)'
    assert js("promptRecipients.names") == ['QuietCopernicus']
    assert js("promptInput.value") == 'Keep the intended recipient'


def steer_terminal(cockpit):
    js, wait, client = terminal(cockpit)
    js("""socket={readyState:WebSocket.OPEN};
      sessionGroups.get('ReviewFixture').incarnation='a'.repeat(32);
      currentAgents[0].act_state='work';
      window.send=packet=>{
        packets.push(packet);
        if(['steer-prompt','submit-prompt'].includes(packet.type))queueMicrotask(()=>{
          handle({type:'input-ack',paneId:packet.paneId,id:packet.inputAck,status:'accepted'});
        });
        return true;
      };
      document.dispatchEvent(new Event('oc:agents'));""")
    return js, wait, client


def test_steer_one_shot_sends_once_and_leaves_button_and_enter_on_normal_send(cockpit):
    js, wait, _ = steer_terminal(cockpit)
    assert js("composerSendBehavior.value") == 'one-shot'
    assert js("!promptSendOptions.hidden && promptSendOptions.nextElementSibling === promptSendBtn")
    js("promptSendOptions.click();promptSendCurrent.click()")
    assert js("!promptBusy&&promptInput.value===''&&promptSendOptions.hasAttribute('data-current-turn')")
    assert js("packets.filter(p=>p.inputAck).length") == 0
    js(r"""promptInput.value='  Check timeout first \n\n  資料';
      promptInput.dispatchEvent(new Event('input'));
      promptSendBtn.click();""")
    wait("!promptBusy&&packets.some(packet=>packet.type==='steer-prompt')")
    assert js("""Object.keys(packets.find(packet=>packet.type==='steer-prompt')).sort()""") == [
        'data', 'incarnation', 'inkTicket', 'inputAck', 'paneId', 'session', 'steerVersion', 'type',
    ]
    assert js("packets.find(packet=>packet.type==='steer-prompt').data") == '  Check timeout first \n\n  資料'
    assert js("toastEl.textContent.includes('Terminal accepted')")
    assert js("promptInput.value") == ''
    js("""promptInput.value=' Follow up normally ';promptInput.dispatchEvent(new Event('input'));promptSendBtn.click()""")
    wait("!promptBusy&&packets.some(packet=>packet.data===' Follow up normally ')")
    js("""promptInput.value='Normal keyboard send';
      promptInput.dispatchEvent(new Event('input'));
      promptInput.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',bubbles:true}));""")
    wait("!promptBusy&&packets.some(packet=>packet.data==='Normal keyboard send')")
    assert js("packets.filter(p=>p.inputAck&&p.mode!=='queue-status').map(p=>p.type)") == [
        'steer-prompt', 'submit-prompt', 'submit-prompt',
    ]
    assert js("packets.find(p=>p.data==='Normal keyboard send').mode") == 'queue'


def test_only_the_latest_proved_queue_receipt_can_promote(cockpit):
    js, wait, _, _, enable = cockpit
    enable(count=1)
    js("""socket={readyState:WebSocket.OPEN};
      sessionGroups.get('ReviewFixture').incarnation='a'.repeat(32);
      Object.assign(currentAgents[0],{running:true,act_state:'work'});
      document.dispatchEvent(new Event('oc:agents'));
      window.queuedText='';
      window.send=packet=>{
        packets.push(packet);
        if(packet.mode==='queue')queuedText=packet.data;
        if(!packet.inputAck)return true;
        const same=queuedText===packet.data;
        if(packet.mode==='promote'&&same)queuedText='';
        const status=['queue-status','promote'].includes(packet.mode)&&!same?'refused':'accepted';
        queueMicrotask(()=>handle({type:'input-ack',paneId:packet.paneId,id:packet.inputAck,status,queueId:'a'.repeat(32)}));
        return true;
      };""")
    button = '.conversation-queue-promote:not([hidden])'
    for draft in ('Queued first', 'Queued second'):
        js(f"promptInput.value={json.dumps(draft)};promptInput.dispatchEvent(new Event('input'));promptSendBtn.click()")
        wait(f"!promptBusy&&document.querySelector('{button}')?.closest('article').textContent.includes({json.dumps(draft)})")
    assert js(f"document.querySelectorAll('{button}').length") == 1
    assert js("Array.from(document.querySelectorAll('.conversation-submission-state'),s=>s.textContent)") == ['Queued', 'Queued']
    js(f"document.querySelector('{button}').click()")
    wait(f"!document.querySelector('{button}')")
    assert js("packets.filter(p=>p.mode==='promote').map(p=>p.data)") == ['Queued second']
    assert js("packets.filter(p=>p.mode==='queue').map(p=>p.data)") == ['Queued first', 'Queued second']


@pytest.mark.parametrize('change', ['pane', 'connection', 'unannounced-connection'])
def test_steer_menu_selection_stays_bound_to_its_opening_target(cockpit, change):
    js, wait, _ = steer_terminal(cockpit)
    js("""currentAgents.push({name:'OtherFixture',running:true,program:'codex',act_state:'work'});
      createPane('OtherFixture',{paneId:'%902',windowId:'@902',width:80,height:20});
      sessionGroups.get('OtherFixture').incarnation='b'.repeat(32);
      promptInput.value='Check the timeout';promptInput.dispatchEvent(new Event('input'));
      promptSendOptions.click();""")
    assert js("!promptSendMenu.hidden")

    if change == 'pane':
        js("setActive('%902')")
    else:
        js("socket={readyState:WebSocket.OPEN}")
        if change == 'connection':
            js("document.dispatchEvent(new Event('oc:reader-connection'))")
    if change != 'unannounced-connection':
        assert js("promptSendMenu.hidden&&promptSendOptions.ariaExpanded==='false'")

    js("promptSendCurrent.click()")
    assert js("promptSendMenu.hidden&&!promptBusy&&!packets.some(p=>p.type==='steer-prompt')")
    assert js("promptInput.value") == 'Check the timeout'

    js("promptSendOptions.click();promptSendCurrent.click()")
    wait("!promptBusy&&packets.some(packet=>packet.type==='steer-prompt')")
    assert js("packets.filter(p=>p.type==='steer-prompt').map(p=>p.paneId)") == [
        '%902' if change == 'pane' else '%901',
    ]


def test_steer_toggle_persists_pref_but_selection_resets_on_idle_and_on_sync(cockpit):
    js, wait, _ = steer_terminal(cockpit)
    js("""composerSendBehavior.value='mode-toggle';composerSendBehavior.dispatchEvent(new Event('change'));
      promptInput.value='Focus on the timeout';promptInput.dispatchEvent(new Event('input'));
      promptSendOptions.click();promptSendCurrent.click();""")
    assert js("localStorage.getItem('oc-settings-composer-send')") == 'mode-toggle'
    assert js("packets.filter(p=>p.inputAck).length") == 0
    assert js("promptSendOptions.hasAttribute('data-current-turn')&&promptSendBtn.ariaLabel==='Send to current turn'")
    js('promptSendBtn.click()')
    wait("!promptBusy&&packets.some(packet=>packet.type==='steer-prompt')")
    assert js("!promptSendOptions.hidden&&promptSendOptions.ariaDisabled==='false'&&promptSendOptions.hasAttribute('data-current-turn')")
    js("""promptInput.value='Next current-turn message';promptInput.dispatchEvent(new Event('input'));
      promptInput.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',bubbles:true}));""")
    wait("!promptBusy&&packets.some(packet=>packet.data==='Next current-turn message')")
    js("""currentAgents[0].act_state='wait';document.dispatchEvent(new Event('oc:agents'));""")
    assert js("promptSendOptions.hidden&&!promptSendOptions.hasAttribute('data-current-turn')")
    js("""currentAgents[0].act_state='work';document.dispatchEvent(new Event('oc:agents'));
      promptInput.value='A new turn';promptInput.dispatchEvent(new Event('input'));promptSendBtn.click();""")
    wait("!promptBusy&&packets.some(packet=>packet.data==='A new turn')")
    assert js("packets.filter(p=>p.inputAck&&p.mode!=='queue-status').map(p=>p.type)") == [
        'steer-prompt', 'steer-prompt', 'submit-prompt',
    ]
    js("""promptSendOptions.click();promptSendCurrent.click();
      localStorage.setItem('oc-settings-composer-send','one-shot');
      document.dispatchEvent(new CustomEvent('oc:prefs-changed',{detail:{keys:['oc-settings-composer-send']}}));""")
    assert js("composerSendBehavior.value==='one-shot'&&!promptSendOptions.hasAttribute('data-current-turn')")


def assert_steer_blocked(js, reason):
    assert js("!promptSendOptions.hidden && promptSendOptions.ariaDisabled==='true'")
    assert reason in js('promptSendOptions.dataset.tip')
    assert js('promptSendOptions.ariaLabel===promptSendOptions.dataset.tip')
    js('promptSendOptions.click();promptSendCurrent.click()')
    assert js("promptSendMenu.hidden&&!promptBusy&&!packets.some(p=>p.type==='steer-prompt')")


def test_steer_toggle_survives_temporary_draft_blocks_and_resets_on_target_change(cockpit):
    js, wait, _ = steer_terminal(cockpit)
    js(r"""applyComposerSendBehavior('mode-toggle');
      promptInput.value='Check the timeout';promptInput.dispatchEvent(new Event('input'));
      promptSendOptions.click();promptSendCurrent.click();
      promptInput.value='!timeout';promptInput.dispatchEvent(new Event('input'));""")
    assert js("promptSendOptions.hasAttribute('data-current-turn')&&promptSendBtn.disabled")
    assert 'Commands and quotes' in js('promptSendOptions.dataset.tip')
    js("""promptInput.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',bubbles:true}));
      promptInput.value='Check the timeout';promptInput.dispatchEvent(new Event('input'));
      promptFiles.add([new File(['Fixture data'],'notes.txt')]);""")
    wait("!promptFiles.pending&&promptSendOptions.hasAttribute('data-current-turn')&&!promptSendBtn.disabled")
    assert js('packets.filter(p=>p.inputAck).length') == 0

    js("promptFiles.clear();promptSendBtn.click()")
    wait("!promptBusy&&packets.some(p=>p.type==='steer-prompt')")
    assert js("packets.filter(p=>p.inputAck).map(p=>[p.type,p.data])") == [
        ['steer-prompt', 'Check the timeout'],
    ]
    js("""currentAgents.push({name:'OtherFixture',running:true,program:'codex',act_state:'work'});
      createPane('OtherFixture',{paneId:'%902',windowId:'@902',width:80,height:20});
      sessionGroups.get('OtherFixture').incarnation='b'.repeat(32);
      setActive('%902');
      promptInput.value='New target';promptInput.dispatchEvent(new Event('input'));promptSendBtn.click();""")
    wait("!promptBusy&&packets.some(p=>p.data==='New target')")
    assert js("packets.filter(p=>p.inputAck&&p.mode!=='queue-status').map(p=>[p.type,p.paneId])") == [
        ['steer-prompt', '%901'], ['submit-prompt', '%902'],
    ]


def test_steer_toggle_can_switch_to_queue_without_editing_expanded_draft(cockpit):
    js, wait, _ = steer_terminal(cockpit)
    js.route_uploads()
    js(r"""applyComposerSendBehavior('mode-toggle');
      promptInput.value='Check the timeout';promptInput.dispatchEvent(new Event('input'));
      promptSendOptions.click();promptSendCurrent.click();
      promptInput.value='Check the timeout\nRead the attachment';promptInput.dispatchEvent(new Event('input'));
      promptFiles.add([new File(['Fixture data'],'notes.txt')]);
      window.uploads=[];
      const baseFetch=fetch;
      window.fetch=(url,options)=>{
        if(url!=='/telemetry/prompt-attachment')return baseFetch(url,options);
        uploads.push(JSON.parse(options.body));
        return Promise.resolve(Response.json({path:'./.orrery-input-files/'+'a'.repeat(32)+'.txt'}));
      };""")
    wait("!promptFiles.pending&&promptSendOptions.hasAttribute('data-current-turn')&&!promptSendBtn.disabled")
    js('promptSendOptions.click()')
    assert js("!promptSendMenu.hidden&&!promptSendQueue.disabled&&!promptSendCurrent.disabled")
    assert js('document.activeElement===promptSendCurrent')
    js('promptSendQueue.click()')
    assert js("promptSendMenu.hidden&&!promptSendOptions.hasAttribute('data-current-turn')&&!promptSendBtn.disabled")
    assert js('packets.filter(p=>p.inputAck).length') == 0
    assert js('promptInput.value') == 'Check the timeout\nRead the attachment'
    assert js('promptFiles.entries.map(entry=>entry.name)') == ['notes.txt']

    js('promptSendBtn.click()')
    wait("!promptBusy&&packets.some(p=>p.type==='submit-prompt')")
    assert js('uploads.map(({label,data})=>[label,atob(data)])') == [['notes.txt', 'Fixture data']]
    assert js("packets.filter(p=>p.inputAck&&p.mode!=='queue-status').map(p=>[p.type,p.data])") == [
        ['submit-prompt', 'Check the timeout\nRead the attachment\n\n./.orrery-input-files/' + 'a' * 32 + '.txt'],
    ]


def test_steer_options_hide_for_idle_and_unsupported_harnesses(cockpit):
    js, _, _ = steer_terminal(cockpit)
    js("currentAgents[0].act_state='wait';document.dispatchEvent(new Event('oc:agents'))")
    assert js('promptSendOptions.hidden') is True
    js("currentAgents[0].act_state='work';currentAgents[0].program='gemini';document.dispatchEvent(new Event('oc:agents'))")
    assert js('promptSendOptions.hidden') is True
    js("promptInput.value='Check the timeout';promptInput.dispatchEvent(new Event('input'))")
    for program in ('claude-code', 'codex-cli', 'dsh-tui', 'hermes', 'antigravity-cli'):
        js(f"currentAgents[0].program={json.dumps(program)};document.dispatchEvent(new Event('oc:agents'))")
        assert js("!promptSendOptions.hidden&&promptSendOptions.ariaDisabled==='false'")


def test_antigravity_steer_explains_explicit_proof_unavailability(cockpit):
    js, wait, _ = steer_terminal(cockpit)
    js("""Object.assign(currentAgents[0],{program:'antigravity-cli',agy_steer_available:false});
      document.dispatchEvent(new Event('oc:agents'));
      promptInput.value='Investigate the guard';promptInput.dispatchEvent(new Event('input'));""")
    assert_steer_blocked(js, 'verified Antigravity send settings')
    js('promptSendBtn.click()')
    wait("!promptBusy&&packets.some(p=>p.type==='submit-prompt')")


@pytest.mark.parametrize('status', ['accepted', 'refused'])
def test_antigravity_steer_defers_proof_to_host(cockpit, status):
    js, wait, _ = steer_terminal(cockpit)
    js(f"window.steerReplyStatus={json.dumps(status)};")
    js("""currentAgents[0].program='antigravity-cli';
      document.dispatchEvent(new Event('oc:agents'));
      window.send=packet=>{
        packets.push(packet);
        if(packet.type==='steer-prompt')queueMicrotask(()=>handle({type:'input-ack',paneId:packet.paneId,
          id:packet.inputAck,status:steerReplyStatus,reason:steerReplyStatus==='refused'?'steer-unavailable':null}));
        return true;
      };
      promptInput.value=' Investigate the guard ';promptInput.dispatchEvent(new Event('input'));
      promptSendOptions.click();promptSendCurrent.click();""")
    wait("!promptBusy&&packets.some(p=>p.type==='steer-prompt')")
    assert js("packets.filter(p=>p.inputAck).map(p=>[p.type,p.data])") == [
        ['steer-prompt', ' Investigate the guard '],
    ]
    if status == 'refused':
        assert js("promptInput.value===' Investigate the guard '&&!promptSteerFallback.hidden")
        assert js("promptSteerFallbackMsg.textContent.includes('Current turn unavailable')")
        assert js("promptSendOptions.ariaDisabled==='false'")
    else:
        assert js("promptInput.value===''&&promptRefusal.hidden")


def test_old_agy_launch_explains_steer_without_requeue(cockpit):
    js, wait, _ = steer_terminal(cockpit)
    js("""currentAgents[0].program='antigravity-cli';
      document.dispatchEvent(new Event('oc:agents'));
      window.send=packet=>{
        packets.push(packet);
        if(packet.inputAck)queueMicrotask(()=>handle({type:'input-ack',paneId:packet.paneId,
          id:packet.inputAck,status:'refused',reason:'steer-unavailable',detail:'agy-reopen'}));
        return true;
      };
      promptInput.value='Check again';promptInput.dispatchEvent(new Event('input'));
      promptSendOptions.click();promptSendCurrent.click();""")
    wait("!promptBusy&&!promptSteerFallback.hidden")
    assert js("promptSteerFallbackMsg.textContent.includes('Reopen this agent to enable Steer.')")
    assert js("promptInput.value==='Check again'&&packets.filter(p=>p.inputAck).length===1")


def test_steer_options_explain_blocked_drafts_and_keep_normal_send(cockpit):
    js, wait, _ = steer_terminal(cockpit)
    for draft, reason in [
        ('  /status ', 'Commands and quotes'), ('!pwd', 'Commands and quotes'),
        ('$workflow', 'Commands and quotes'), ('> Quote', 'Commands and quotes'),
        ('Two\u2028lines', 'control or invisible formatting'),
        ('Format\u202e mark', 'control or invisible formatting'), ('あ' * 1366, '4,096 bytes'),
    ]:
        js(f"promptInput.value={json.dumps(draft)};promptInput.dispatchEvent(new Event('input'))")
        assert_steer_blocked(js, reason)
    js("""promptInput.value='/status';promptInput.dispatchEvent(new Event('input'));promptSendBtn.click()""")
    wait("!promptBusy&&packets.some(packet=>packet.data==='/status')")
    assert js("packets.find(packet=>packet.data==='/status').type") == 'submit-prompt'
    js("""promptInput.value='Review together';promptInput.dispatchEvent(new Event('input'));
      promptRecipients.set(['ReviewFixture','OtherFixture']);""")
    assert_steer_blocked(js, 'single recipient')


@pytest.mark.parametrize('draft', ['', 'Look\n\n  here'])
def test_steer_attachments_and_refusal(cockpit, draft):
    js, wait, _ = steer_terminal(cockpit)
    js.route_uploads()
    js("""const baseFetch=fetch;
      window.fetch=(url,options)=>url==='/telemetry/prompt-attachment'?
        Promise.resolve(Response.json({path:'./.orrery-input-files/'+'a'.repeat(32)+'.txt'})):baseFetch(url,options);
      window.send=p=>{
        packets.push(p);
        if(p.inputAck)queueMicrotask(()=>handle({type:'input-ack',paneId:p.paneId,id:p.inputAck,
          status:'refused',reason:'steer-unavailable',detail:'turn-ended'}));
        return true;
      };
      promptFiles.add([new File(['Fixture data'],'notes.txt')]);""")
    js(f"promptInput.value={json.dumps(draft)};promptInput.dispatchEvent(new Event('input'))")
    wait("!promptFiles.pending&&!promptSendBtn.disabled")
    js("promptSendOptions.click();promptSendCurrent.click()")
    wait("!promptBusy&&packets.some(p=>p.inputAck)")
    assert js("packets.filter(p=>p.inputAck).map(p=>[p.type,p.data,p.steerVersion])") == [
        ['steer-prompt', (draft+'\n\n' if draft else '')+'./.orrery-input-files/'+'a'*32+'.txt', 2]]
    assert js('promptFiles.entries.length') == 1
    assert js('promptInput.value') == draft


def test_steer_reference_reply(cockpit):
    js, wait, _ = steer_terminal(cockpit)
    wait('readerReply!==null')
    assert js("""readerReply.add({agent:'ReviewFixture',role:'user',eventId:'old',
      text:'Earlier message',isCurrent:()=>true})""")
    js("promptInput.value='Look';promptInput.dispatchEvent(new Event('input'));promptSendOptions.click();promptSendCurrent.click()")
    wait("!promptBusy&&packets.some(p=>p.type==='steer-prompt')")
    assert 'Earlier message' in js("packets.find(p=>p.type==='steer-prompt').data")


@pytest.mark.parametrize('program', ['codex', 'dsh', 'antigravity-cli', 'claude', 'hermes'])
def test_steer_falls_back_only_before_paste(cockpit, program):
    js, wait, _ = steer_terminal(cockpit)
    js(f"currentAgents[0].program={json.dumps(program)}")
    js("""document.dispatchEvent(new Event('oc:agents'));
      window.send=p=>{
        packets.push(p);
        if(p.inputAck)queueMicrotask(()=>handle({type:'input-ack',paneId:p.paneId,id:p.inputAck,
          ...(p.type==='steer-prompt'?{status:'refused',reason:'steer-unavailable',detail:'editor-missing'}:{status:'accepted'})}));
        return true;
      };
      promptInput.value='Check the example';promptInput.dispatchEvent(new Event('input'));
      promptSendOptions.click();promptSendCurrent.click();""")
    wait('!promptBusy')
    if program == 'hermes':
        assert js("packets.filter(p=>p.inputAck).map(p=>p.type)") == ['steer-prompt']
        assert js("promptInput.value") == 'Check the example'
        return
    native = program != 'claude'
    assert js("packets.filter(p=>p.inputAck&&p.mode!=='queue-status').map(p=>[p.type,p.mode,p.data])") == [
        ['steer-prompt', None, 'Check the example'],
        ['submit-prompt', 'queue' if native else None, 'Check the example']]
    assert js("!promptInput.value && toastEl.textContent.includes('Queued')")
    assert js("toastEl.textContent.includes('after this turn')") == native


@pytest.mark.parametrize('program', ['codex', 'dsh', 'antigravity-cli', 'claude', 'hermes'])
@pytest.mark.parametrize('reason,attempts', [('steer-unavailable', 2), ('steer-state-changed', 1),
                                             ('steer-draft-unconfirmed', 1)])
def test_steer_queue_refusal_keeps_draft_and_stops(cockpit, reason, attempts, program):
    js, wait, _ = steer_terminal(cockpit)
    js(f"window.failure={json.dumps(reason)};currentAgents[0].program={json.dumps(program)};document.dispatchEvent(new Event('oc:agents'))")
    js("""window.send=p=>{
        packets.push(p);
        if(p.inputAck)queueMicrotask(()=>handle({type:'input-ack',paneId:p.paneId,id:p.inputAck,
          status:'refused',reason:p.type==='steer-prompt'?failure:'editor-not-empty',detail:'editor-missing'}));
        return true;
      };
      promptInput.value='Preserve this draft';promptInput.dispatchEvent(new Event('input'));
      promptSendOptions.click();promptSendCurrent.click();""")
    wait('!promptBusy')
    if program == 'hermes':
        attempts = 1
    assert js("packets.filter(p=>p.inputAck).length") == attempts
    assert js("promptInput.value") == 'Preserve this draft'
    if attempts == 2:
        assert js("!promptRefusal.hidden&&promptSteerFallback.hidden")


@pytest.mark.parametrize('program', ['codex', 'hermes'])
def test_ended_turn_sends_normally_once(cockpit, program):
    js, wait, _ = steer_terminal(cockpit)
    js(f"currentAgents[0].program={json.dumps(program)};document.dispatchEvent(new Event('oc:agents'))")
    js("""window.replyToSteer=()=>{};
      window.send=packet=>{
        packets.push(packet);
        if(packet.type==='steer-prompt')window.replyToSteer=()=>handle({
          type:'input-ack',paneId:packet.paneId,id:packet.inputAck,status:'refused',
          reason:'steer-unavailable',detail:'turn-ended'
        });
        else if(packet.type==='submit-prompt')queueMicrotask(()=>handle({
          type:'input-ack',paneId:packet.paneId,id:packet.inputAck,status:'accepted'
        }));
        return true;
      };
      promptInput.value='Investigate the guard';promptInput.dispatchEvent(new Event('input'));
      promptSendOptions.click();promptSendCurrent.click();""")
    wait("packets.some(packet=>packet.type==='steer-prompt')")
    assert js("promptSendOptions.hasAttribute('data-pending') && promptSendBtn.disabled")
    js('replyToSteer()')
    wait('!promptBusy')
    assert js("packets.find(p=>p.type==='steer-prompt').data") == 'Investigate the guard'
    assert js('packets.filter(p=>p.inputAck).map(p=>[p.type,p.mode])') == [
        ['steer-prompt', None], ['submit-prompt', None]]
    assert js("packets.find(p=>p.type==='submit-prompt').data") == 'Investigate the guard'
    assert js("promptSteerFallback.hidden&&promptInput.value===''")


def test_steer_refusal_after_moving_to_another_agent_shows_no_queue_button(cockpit):
    js, wait, _ = steer_terminal(cockpit)
    js("""currentAgents.push({name:'OtherFixture',running:true,program:'codex',act_state:'work'});
      createPane('OtherFixture',{paneId:'%902',windowId:'@902',width:80,height:20});
      sessionGroups.get('OtherFixture').incarnation='b'.repeat(32);
      window.replyToSteer=()=>{};
      window.send=packet=>{
        packets.push(packet);
        if(packet.type==='steer-prompt')window.replyToSteer=()=>handle({
          type:'input-ack',paneId:packet.paneId,id:packet.inputAck,status:'refused',
          reason:'steer-unavailable',detail:'turn-ended'
        });
        return true;
      };
      promptInput.value='Check agent A';promptInput.dispatchEvent(new Event('input'));
      promptSendOptions.click();promptSendCurrent.click();""")
    wait("packets.some(packet=>packet.type==='steer-prompt')")
    # Move to B while A's current-turn receipt is still unanswered; the
    # refusal then arrives on B's composer and must not offer Queue for B.
    js("setActive('%902');promptInput.value='Draft for B';promptInput.dispatchEvent(new Event('input'))")
    js('replyToSteer()')
    wait('!promptBusy')
    assert js("promptSteerFallback.hidden&&!promptRefusal.hidden")
    assert js("packets.filter(p=>p.type==='submit-prompt').length") == 0
    assert js("promptInput.value==='Draft for B'")


def test_steer_queue_retry_keeps_attachments(cockpit):
    js, wait, _ = steer_terminal(cockpit)
    js.route_uploads()
    js("""window.replyToSteer=()=>{};
      window.send=packet=>{
        packets.push(packet);
        if(packet.type==='steer-prompt')window.replyToSteer=()=>handle({
          type:'input-ack',paneId:packet.paneId,id:packet.inputAck,status:'refused',
          reason:'steer-state-changed'
        });
        else if(packet.type==='submit-prompt')queueMicrotask(()=>handle({
          type:'input-ack',paneId:packet.paneId,id:packet.inputAck,status:'accepted'
        }));
        return true;
      };
      promptInput.value='Check the timeout';promptInput.dispatchEvent(new Event('input'));
      promptSendOptions.click();promptSendCurrent.click();""")
    wait("packets.some(packet=>packet.type==='steer-prompt')")
    js('replyToSteer()')
    wait('!promptBusy')
    assert js("!promptSteerFallback.hidden")
    js(r"""window.uploads=[];
      const baseFetch=fetch;
      window.fetch=(url,options)=>{
        if(url!=='/telemetry/prompt-attachment')return baseFetch(url,options);
        uploads.push(JSON.parse(options.body));
        return Promise.resolve(Response.json({path:'./.orrery-input-files/'+'b'.repeat(32)+'.txt'}));
      };
      promptFiles.add([new File(['Fixture data'],'notes.txt')]);""")
    js('promptSteerFallbackSend.click()')
    wait("!promptBusy&&packets.some(packet=>packet.type==='submit-prompt')")
    assert js("uploads.map(({label,data})=>[label,atob(data)])") == [['notes.txt', 'Fixture data']]
    assert js("packets.find(p=>p.type==='submit-prompt').data") == (
        'Check the timeout\n\n./.orrery-input-files/' + 'b' * 32 + '.txt')


def test_lost_steer_receipt_does_not_offer_the_queue_retry(cockpit):
    js, wait, _ = steer_terminal(cockpit)
    js("""window.replyToSteer=()=>{};
      window.send=packet=>{
        packets.push(packet);
        if(packet.type==='steer-prompt')window.replyToSteer=()=>handle({
          type:'input-ack',paneId:packet.paneId,id:packet.inputAck,status:'unknown'
        });
        return true;
      };
      promptInput.value='Check the timeout';promptInput.dispatchEvent(new Event('input'));
      promptSendOptions.click();promptSendCurrent.click();""")
    wait("packets.some(packet=>packet.type==='steer-prompt')")
    js('replyToSteer()')
    wait('!promptBusy')
    assert js("promptSteerFallback.hidden")
    assert js("!promptUnconfirmed.hidden")


def test_steer_menu_aligns_above_draft_and_respects_reduced_motion(cockpit):
    js, _, client = steer_terminal(cockpit)
    js("""promptInput.value='Check the timeout path first.';promptInput.dispatchEvent(new Event('input'));
      promptSendOptions.click();""")
    assert js("getComputedStyle(promptSendMenu).animationName") == 'prompt-send-menu-open'
    assert js("""Promise.all(promptSendMenu.getAnimations().map(animation=>animation.finished)).then(()=>{
      const menu=promptSendMenu.getBoundingClientRect(),draft=promptInput.getBoundingClientRect();
      return menu.bottom<draft.top&&Math.abs(menu.right-promptSendBtn.getBoundingClientRect().right)<1;
    })""")
    js("""promptSendQueue.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true}));""")
    assert js("promptSendMenu.hidden&&document.activeElement===promptSendOptions")
    client.call('Emulation.setEmulatedMedia', features=[{'name': 'prefers-reduced-motion', 'value': 'reduce'}])
    js("promptSendOptions.click()")
    assert js("getComputedStyle(promptSendMenu).animationName") == 'none'


SLASH_PROGRAMS = {'claude': '/', 'codex': '$', 'agy': '/', 'dsh': '/', 'hermes': '/'}


def slash_composer(cockpit, program):
    """A synthetic pane whose catalog lists /logout before the skill `log`."""
    js, wait, client = terminal(cockpit)
    js("""((program,prefix)=>{
      currentAgents=[{name:'ReviewFixture',running:true,program}];rosterAnnotationEpoch++;
      const base=window.fetch;
      window.fetch=(url,options)=>new URL(url,location.href).pathname==='/telemetry/skills'
        ?Promise.resolve(Response.json({prefix,skills:[{name:'logout',kind:'builtin'},{name:'model',kind:'builtin'},{name:'log',kind:'skill'}]}))
        :base(url,options);
      skillCatalogs.clear();skillRequests.clear();
      window.sent=()=>packets.filter(packet=>packet.type==='submit-prompt').map(packet=>packet.data);
      promptInput.value='';promptInput.focus();loadSkills();
    })(%s,%s)""" % (json.dumps(program), json.dumps(SLASH_PROGRAMS[program])))
    wait("skillCatalogs.size>0&&!skillRequests.size")

    def key(name, code):
        extra = {'text': '\r'} if name == 'Enter' else {}
        client.call('Input.dispatchKeyEvent', type='keyDown', key=name, code=name, windowsVirtualKeyCode=code, **extra)
        client.call('Input.dispatchKeyEvent', type='keyUp', key=name, code=name, windowsVirtualKeyCode=code)

    def write(text):
        js("promptInput.value='';promptInput.dispatchEvent(new Event('input'))")
        for char in text:
            client.call('Input.insertText', text=char)
        assert js('promptInput.value') == text

    return js, wait, client, key, write


SELECTED = "slashMenu.hidden?null:slashMenu.querySelector('.sm-it.sel .sm-name').textContent"


@pytest.mark.parametrize('program', SLASH_PROGRAMS)
def test_enter_sends_a_command_that_is_already_typed_in_full(cockpit, program):
    js, wait, _, key, write = slash_composer(cockpit, program)
    command = SLASH_PROGRAMS[program] + 'log'
    write(command)
    assert js(SELECTED) == command
    key('Enter', 13)
    wait('sent().length===1')
    assert js('sent()') == [command]
    assert js('slashMenu.hidden')


@pytest.mark.parametrize('program', ['claude', 'codex'])
def test_enter_still_completes_a_partial_command_first(cockpit, program):
    js, wait, _, key, write = slash_composer(cockpit, program)
    write('/mod')
    key('Enter', 13)
    assert js('promptInput.value') == '/model '
    assert js('sent()') == []
    key('Enter', 13)
    wait('sent().length===1')
    assert js('sent()[0].trim()') == '/model'


def test_an_arrow_choice_wins_over_the_typed_command(cockpit):
    js, _, _, key, write = slash_composer(cockpit, 'claude')
    write('/log')
    key('ArrowDown', 40)
    assert js(SELECTED) == '/logout'
    key('Enter', 13)
    assert js('promptInput.value') == '/logout '
    assert js('sent()') == []
    # Sending it still stops at the confirmation for destructive commands.
    key('Enter', 13)
    assert js('!sendGuard.hidden') and js('sent()') == []


def test_an_earlier_arrow_choice_does_not_follow_a_command_typed_in_full(cockpit):
    js, wait, _, key, write = slash_composer(cockpit, 'claude')
    write('/lo')
    key('ArrowDown', 40)
    js("document.execCommand('insertText',false,'g')")
    assert js(SELECTED) == '/log'
    key('Enter', 13)
    wait('sent().length===1')
    assert js('sent()') == ['/log']


def test_the_wrong_sigil_is_corrected_instead_of_sent(cockpit):
    js, _, _, key, write = slash_composer(cockpit, 'codex')
    write('/log')
    assert js(SELECTED) == '$log'
    key('Enter', 13)
    assert js('promptInput.value') == '$log ' and js('sent()') == []


def test_tab_completes_and_the_ime_enter_sends_nothing(cockpit):
    js, _, _, key, write = slash_composer(cockpit, 'claude')
    write('/log')
    js("promptInput.dispatchEvent(new CompositionEvent('compositionstart'))")
    key('Enter', 13)
    js("promptInput.dispatchEvent(new CompositionEvent('compositionend'))")
    assert js('sent()') == [] and js('promptInput.value') == '/log'
    time.sleep(.1)
    key('Tab', 9)
    assert js('promptInput.value') == '/log ' and js('sent()') == []
