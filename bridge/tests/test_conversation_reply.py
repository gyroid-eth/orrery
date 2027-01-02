"""Select a real Reader passage, stage it, and use the guarded original composer."""
import base64
import json
import os
from pathlib import Path
import subprocess

import pytest

from selecting import ADD, BOX, PRESS, RELEASE, add_quote
from test_conversation_review_regressions import cockpit, stable_roster
from test_conversation_inline_images import message, prepare, shown
from test_markdown_local_images import prepare as prepare_document

PASSAGE='Keep the original image pixels unchanged.'
DOCUMENT_PATH='/workspace/docs/rollout.md'
DOCUMENT_REPLY='Please verify | Reply: literally.'


def ready_document(cockpit,program='codex'):
    path=DOCUMENT_PATH
    markdown='# Rollout\n\n## Before switching\n\n'+PASSAGE
    result=dict(ok=True,kind='text',text=markdown,document='D'*32,document_path=path)
    js,wait,client=prepare_document(cockpit,f'[Rollout]({path})',{path:result},report=path)
    js('currentAgents[0].running=true;currentAgents[0].program='+json.dumps(program)+';conversationView.close();conversationView.open()')
    wait("Boolean(document.querySelector('.conversation-text a[data-local-path]'))")
    return js,wait,client


def select_document(js,wait):
    js("document.querySelector('.conversation-text a[data-local-path]').click()")
    wait("Boolean(document.querySelector('.conversation-preview-markdown p'))")
    js(PRESS+"""(()=>{const line=document.querySelector('.conversation-preview-markdown p');const range=document.createRange();
      range.selectNodeContents(line);getSelection().removeAllRanges();getSelection().addRange(range);})();"""+RELEASE)
    wait('Boolean('+BOX+')')


@pytest.mark.parametrize('program',['claude','codex','dsh','hermes','antigravity'])
def test_document_selection_uses_the_existing_composer_and_target(cockpit,program):
    path=DOCUMENT_PATH
    js,wait,client=ready_document(cockpit,program)
    js('promptInput.value='+json.dumps(DOCUMENT_REPLY))
    select_document(js,wait)
    add_quote(js,wait)
    wait("document.activeElement===promptInput && !document.querySelector('[aria-label=\"Selected file preview\"]').hidden")
    assert not js("packets.some(p=>p.type==='submit-prompt')")
    expected=f'Overall: "Please verify \\u007c Reply: literally." | Note 1: File: "{path}" | Heading: "Before switching" | Quote: "{PASSAGE}"'
    assert js('promptInput.value')==DOCUMENT_REPLY
    assert path in js("document.querySelector('.pin-number').title")
    assert js("document.querySelector('.pin-number').title").endswith(PASSAGE)
    assert js("pinDeck.visible&&!!document.querySelector('.file-notes .pin-card')?.offsetHeight")
    js("saveDraft()")
    assert js('localStorage.getItem(PROMPT_DRAFT_KEY)')==DOCUMENT_REPLY
    if program=='codex':
        js("document.querySelector('.pin-remove').click()")
        assert js('promptInput.value')==DOCUMENT_REPLY
        assert js("document.querySelector('.conversation-reply-reference').hidden")
        select_document(js,wait)
        add_quote(js,wait)
    js.press()
    wait("packets.filter(p=>p.type==='submit-prompt').length===1")
    packet=js("packets.find(p=>p.type==='submit-prompt')")
    assert packet['paneId']=='%901'
    assert packet['data']==expected
    wait("!promptBusy&&document.querySelector('.pin-card').hidden")
    assert js('promptInput.value')==''
    assert js("!pinDeck.reader.hasReference")
    assert not js('Object.values(localStorage).some(value=>value.includes('+json.dumps(path)+'))')
    if program=='codex':
        js("createPane('OtherFixture',{paneId:'%902',windowId:'@902',width:80,height:20});setActive('%902');promptInput.focus()")
        client.call('Input.dispatchKeyEvent',type='keyDown',key='ArrowUp',code='ArrowUp',windowsVirtualKeyCode=38)
        client.call('Input.dispatchKeyEvent',type='keyUp',key='ArrowUp',code='ArrowUp',windowsVirtualKeyCode=38)
        assert js('promptInput.value')==DOCUMENT_REPLY
        js('sendPrompt()')
        wait("packets.filter(p=>p.type==='submit-prompt').length===2")
        packet=js("packets.filter(p=>p.type==='submit-prompt').at(-1)")
        assert packet['paneId']=='%902' and packet['data']==DOCUMENT_REPLY


# Install the synthetic path routes before the Reader captures its fetch function.
def test_pin_list_comment_tools(cockpit):
    js,wait,_=ready_document(cockpit)
    select_document(js,wait)
    add_quote(js,wait)
    js("""window.OrreryVoiceInput={
      startComment(s){window.currentSink=s;s.onState('listening');return true},
      releaseComment(s,finish){if(currentSink===s){if(finish)window.finishing=true;else window.currentSink=null}}
    };
    window.completeVoice=text=>{
      const s=currentSink;window.currentSink=null;window.finishing=false;
      s.insert(text);s.onRelease(false)
    };
    window.discardedPins=[];
    window.OrreryInk={...OrreryInk,discard:notes=>discardedPins.push(...notes.map(n=>n.path))};
    const imageNotes=OrreryImageRegionNote;
    window.OrreryImageRegionNote={...imageNotes,syncNotes(notes,actions){
      window.redrawPins=actions.repaint;
      return imageNotes.syncNotes(notes,actions);
    }};
    const original=pinDeck.reader.notes[0];
    pinDeck.reader.restore([
      {...original,path:'pen.png',imageRegionProof:OrreryImageRegionNote.restore({ink:{items:[{point:true,note:'Mark'}]}})},
      {...original,path:'region.pdf',pdfRegionProof:OrreryPdfRegionNote.restore({page:1,rect:[0,0,10,10]})},
      {...original,text:'Whole document'}
    ]);
    window.pinAt=i=>document.querySelectorAll('.pin-line')[i];
    window.dictate=i=>{
      const row=pinAt(i);
      row.querySelector('textarea').focus();
      row.querySelector('.conversation-comment-mic').click();
    };""")
    assert js("pinAt(0).querySelector('textarea').placeholder.includes('#1 Mark')")
    for i in range(3):
        if i:
            js("completeVoice('')")
        js(f'dictate({i})')
        assert js("""Array.from(document.querySelectorAll('.pin-line')).map(row=>
          !!row.querySelector('.conversation-comment-actions').offsetHeight)""")==[j==i for j in range(3)]
        js(f"""{{currentSink.insert('spoken {i}');
          const row=pinAt({i}),picker=row.querySelector('input[type=file]');
          picker.click=()=>picker.dispatchEvent(new Event('click'));
          row.querySelector('.conversation-comment-clip').click();
          const dt=new DataTransfer();dt.items.add(new File(['fixture'],'note{i}.txt'));
          picker.files=dt.files;picker.dispatchEvent(new Event('change'))}}""")
    assert js("pinDeck.reader.notes.map(n=>[n.comment,n.attachments[0].name])")==[
        [f'spoken {i}',f'note{i}.txt'] for i in range(3)]
    js("pinAt(0).querySelector('textarea').focus();pinAt(0).querySelector('.pin-remove').click()")
    assert js("window.finishing && currentSink.canAccept() && pinDeck.reader.notes.length===3")
    assert js("discardedPins")==[]
    js("window.oldRow=pinAt(2);redrawPins()")
    assert js("oldRow.isConnected && currentSink.canAccept()")
    js("completeVoice('late')")
    wait("!oldRow.isConnected")
    js("pinAt(0).querySelector('.pin-remove').click()")
    assert js("discardedPins")==['pen.png']
    assert js("pinDeck.reader.notes[1].comment==='spoken 2 late'")
    assert js("pinAt(1).querySelector('.prompt-attachments').textContent.includes('note2.txt')")
    js("""window.sendNotes=()=>pinDeck.submit(reader=>{
      window.sentNote=reader.notes[1].comment;return 'refused'
    },()=>{});
    dictate(1);void sendNotes();""")
    assert js("finishing && currentSink.canAccept() && !pinAt(1).closest('[inert]')")
    js("document.querySelector('.pin-head [aria-label=Collapse]').click()")
    assert js("!document.querySelector('.pin-card').classList.contains('folded')")
    js("""completeVoice('final');pinAt(1).querySelector('textarea').focus();
      const fileChoice=pinAt(1).querySelector('input[type=file]');
      fileChoice.click=()=>fileChoice.dispatchEvent(new Event('click'));
      pinAt(1).querySelector('.conversation-comment-clip').click();
      pinAt(0).querySelector('.pin-remove').click();void sendNotes()""")
    assert js("pinDeck.reader.notes.length===2 && !window.sentNote && !pinAt(1).closest('[inert]')")
    js("fileChoice.dispatchEvent(new Event('cancel'));void sendNotes()")
    wait("window.sentNote==='spoken 2 late final'")


def test_multiple_document_notes_send_one_guarded_reply(cockpit):
    js,wait,_=ready_document(cockpit)
    select_document(js,wait)
    add_quote(js,wait)
    assert js("!document.querySelector('[aria-label=\"Selected file preview\"]').hidden")
    assert js("!promptSendBtn.disabled && !packets.some(p=>p.type==='submit-prompt')")
    js("""const comment=document.querySelector('.pin-line textarea');
      comment.value='Check the figure';comment.dispatchEvent(new Event('input',{bubbles:true}));""")
    js(PRESS+"""(()=>{const range=document.createRange(),line=document.querySelector('.conversation-preview-markdown p').firstChild;
      range.setStart(line,9);range.setEnd(line,17);getSelection().removeAllRanges();getSelection().addRange(range);})();"""+RELEASE)
    add_quote(js,wait)
    assert js("document.querySelectorAll('.pin-line').length===2 && !promptSendBtn.disabled")
    js("document.querySelector('[aria-label=\"Remove document note 1\"]').click()")
    assert js("pinDeck.reader.document.quotes[0].text")=='original'
    assert not js("packets.some(p=>p.type==='submit-prompt')")
    js(PRESS+"""(()=>{const range=document.createRange(),line=document.querySelector('.conversation-preview-markdown p').firstChild;
      range.selectNodeContents(line);getSelection().removeAllRanges();getSelection().addRange(range);})();"""+RELEASE)
    add_quote(js,wait)
    js("""document.querySelectorAll('.pin-line textarea').forEach((input,i)=>{
        input.value=['Explain the wording','👋'.repeat(1100)][i];input.dispatchEvent(new Event('input',{bubbles:true}));
      });""")
    # Notes too long for one message become a text file, which only the Send button may share.
    assert js("pinDeck.reader.document.quotes[1].comment==='👋'.repeat(1100)")
    assert js("document.querySelectorAll('.pin-line').length===2 && !packets.some(p=>p.type==='submit-prompt')")
    js("""const last=document.querySelectorAll('.pin-line textarea')[1];
      last.value='Check the full sentence';last.dispatchEvent(new Event('input',{bubbles:true}))""")
    js.press()
    wait("!promptBusy && packets.filter(p=>p.type==='submit-prompt').length===1")
    packet=js("packets.find(p=>p.type==='submit-prompt')")
    assert packet['paneId']=='%901'
    assert packet['data']==(
        f'Note 1: File: "{DOCUMENT_PATH}" | Heading: "Before switching" | Quote: "original" | Instruction: "Explain the wording"'
        f' | Note 2: File: "{DOCUMENT_PATH}" | Heading: "Before switching" | Quote: "{PASSAGE}" | Instruction: "Check the full sentence"'
    )
    assert js("document.querySelector('.pin-card').hidden")


def test_document_reply_uses_one_send_and_checks_commands_after_formatting(cockpit):
    js,wait,client=ready_document(cockpit)
    select_document(js,wait)
    add_quote(js,wait)
    js("""window.documentUploads=[];const normalFetch=window.fetch;
      window.fetch=(url,options)=>{
        if(url!=='/telemetry/prompt-attachment')return normalFetch(url,options);
        documentUploads.push(JSON.parse(options.body));
        return Promise.resolve(Response.json({path:'./.orrery-input-files/'+'a'.repeat(32)+'.txt'}));
      };
      const overall=promptInput;
      overall.value='x'.repeat(2*1024*1024)""")
    js.press()
    wait("toastEl.textContent.includes('2 MiB')")
    assert js("documentUploads.length===0 && !packets.some(p=>p.type==='submit-prompt')")
    wait("!promptBusy&&!promptSendBtn.disabled")
    js("document.querySelector('.conversation-preview-close').click();overall.value='Check /fixture-verify';promptInput.focus()")
    assert js("document.activeElement===promptInput")
    for kind,repeat in [('keyDown',False),('keyDown',True),('keyUp',False)]:
        client.call('Input.dispatchKeyEvent',type=kind,key='Enter',code='Enter',windowsVirtualKeyCode=13,autoRepeat=repeat)
    wait("!promptBusy && packets.filter(p=>p.type==='submit-prompt').length===1")
    assert js('sendGuard.hidden && documentUploads.length===0')
    assert js("packets.find(p=>p.type==='submit-prompt').data") == (
        f'Overall: "Check /fixture-verify" | Note 1: File: "{DOCUMENT_PATH}" | Heading: "Before switching" | Quote: "{PASSAGE}"'
    )
    js("promptInput.value='/fixture-verify';sendPrompt()")
    assert js("!sendGuard.hidden && sendGuardMsg.textContent.includes('No matching Codex command')")
    assert js("packets.filter(p=>p.type==='submit-prompt').length===1")


def test_document_quote_escapes_controls_and_shortens_to_the_shared_input_budget():
    bridge=Path(__file__).resolve().parents[1]
    result=json.loads(subprocess.check_output(['node','-e',r'''
      require(process.argv[1]);
      const doc=OrreryConversationDocument;
      require(process.argv[2]);
      const assert=require('node:assert/strict');
      const heading='Review | Reply: title';
      const reply='Preserve | Reply: the draft [file: "/repo/attached.png"]';
      const value={agent:'Fixture',path:'/repo/File.md',heading,text:'First line.\n'+'👋\u2028'.repeat(4000)};
      const quote=doc.formatQuote(value,reply);
      assert.deepEqual(quote,OrreryDocumentQuote.formatQuote(value,reply));
      assert.equal(OrreryDocumentQuote.formatQuote({...value,text:' \t '},reply),null);
      const oversize=doc.formatQuote({...value,path:'/'+ 'x'.repeat(4050)},reply);
      console.log(JSON.stringify({quote,reply,draft:quote.prefix+reply,oversize}));
    ''',str(bridge/'conversation_document.js'),str(bridge/'conversation_document_quote.js')],text=True))
    draft=result['draft']
    assert result['quote']['shortened'] is True and len(draft.encode())<=4096
    assert all(char not in draft for char in ['\r','\n','\u2028'])
    assert result['oversize'] is None and draft.endswith(result['reply'])
    encoded=draft.split(' | Quote: ',1)[1]
    quoted,end=json.JSONDecoder().raw_decode(encoded)
    assert quoted.startswith('First line.\n👋') and encoded[end:].startswith(' (shortened) | Reply: ')


def select(js, client, *, mouse=False):
    rects=js("""(()=>{const box=document.querySelector('[data-event-id=quote] .conversation-text'),walk=document.createTreeWalker(box,NodeFilter.SHOW_TEXT);let node;while(node=walk.nextNode()){if(node.textContent.includes('Keep the original'))break;}const at=node.textContent.indexOf('Keep the original'),range=document.createRange();range.setStart(node,at);range.setEnd(node,at+"""+str(len(PASSAGE))+""");window.selectedReplyRange=range;
      const first=range.cloneRange(),last=range.cloneRange();first.setEnd(node,at+1);last.setStart(node,at+"""+str(len(PASSAGE)-1)+""");
      const a=first.getBoundingClientRect(),b=last.getBoundingClientRect();return {x:a.left+1,y:a.top+a.height/2,endX:b.right-1,endY:b.top+b.height/2};})()""")
    if mouse:
        client.call('Input.dispatchMouseEvent',type='mouseMoved',x=rects['x'],y=rects['y'])
        client.call('Input.dispatchMouseEvent',type='mousePressed',button='left',buttons=1,clickCount=1,x=rects['x'],y=rects['y'])
        for step in range(1,13):
            client.call('Input.dispatchMouseEvent',type='mouseMoved',button='left',buttons=1,x=rects['x']+(rects['endX']-rects['x'])*step/12,y=rects['y']+(rects['endY']-rects['y'])*step/12)
        client.call('Input.dispatchMouseEvent',type='mouseReleased',button='left',buttons=0,clickCount=1,x=rects['endX'],y=rects['endY'])
    else:
        js(PRESS+'getSelection().removeAllRanges();getSelection().addRange(selectedReplyRange);'+RELEASE)


def ready(cockpit):
    return prepare(cockpit,[message('quote',PASSAGE+'\n\nUse the saved source when checking the result.'),message('other','The reference will stay above your reply.')])


def stage(js,wait,client):
    select(js,client)
    add_quote(js,wait)
    wait("!document.querySelector('.conversation-reply-reference').hidden")


@pytest.mark.parametrize('cockpit,layout',[(False,'desktop'),(True,'phone')],indirect=['cockpit'])
def test_selection_stages_without_sending_and_reply_uses_original_target(cockpit,layout):
    js,wait,client=ready(cockpit)
    js("promptInput.value='Please check this part again.'")
    select(js,client,mouse=layout=='desktop')
    wait('Boolean('+BOX+')')
    capture=os.environ.get('ORRERY_REPLY_SCREENSHOTS')
    if capture:
        folder=Path(capture);folder.mkdir(parents=True,exist_ok=True)
        (folder/(layout+'-selection.png')).write_bytes(base64.b64decode(client.call('Page.captureScreenshot',format='png')['data']))
    add_quote(js,wait)
    wait("!document.querySelector('.conversation-reply-reference').hidden")
    js('document.fonts.ready;new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))')
    assert js('promptInput.value')=='Please check this part again.'
    assert js("packets.filter(p=>p.type==='submit-prompt').length")==0
    assert js("document.querySelector('.conversation-reply-chip').textContent").startswith('1 · Keep the original')
    assert 'Keep the original image pixels unchanged' in js("document.querySelector('.conversation-reply-quote').textContent")
    if layout=='phone':
        assert js("document.querySelector('.conversation-panel').getBoundingClientRect().bottom<=document.querySelector('.promptbar').getBoundingClientRect().top+1")
        assert js("promptInput.getBoundingClientRect().bottom<=visualViewport.height+1")
    if capture:
        (folder/(layout+'-reply.png')).write_bytes(base64.b64decode(client.call('Page.captureScreenshot',format='png')['data']))
    js('sendPrompt()')
    wait("packets.filter(p=>p.type==='submit-prompt').length===1")
    sent=js("packets.filter(p=>p.type==='submit-prompt')")
    assert sent[0]['paneId']=='%901'
    assert '> Keep the original image pixels unchanged' in sent[0]['data']
    assert 'Recorded message: quote' in sent[0]['data']
    assert 'Use the saved source' not in sent[0]['data']
    assert sent[0]['data'].endswith('Please check this part again.')
    assert js("document.querySelector('.conversation-reply-reference').hidden")


@pytest.mark.parametrize('explicit', [False, True], ids=['switch-pane', 'address'])
@pytest.mark.parametrize('program',['claude','codex','dsh','hermes','antigravity'])
def test_message_quote_follows_the_destination(cockpit,explicit,program):
    js,wait,client=ready(cockpit)
    js('const destinationProgram='+json.dumps(program)+";")
    js("""currentAgents[0].machine_slug='node-a';
          currentAgents.push({name:'OtherFixture',running:true,program:destinationProgram});
          createPane('OtherFixture',{paneId:'%902',windowId:'@902',width:80,height:20});
          setActive('%901')""")
    stage(js,wait,client)
    js("promptRecipients.set(['OtherFixture'])" if explicit else "setActive('%902')")
    js("promptInput.value='Review this';packets.length=0;sendPrompt()")
    wait("packets.some(p=>p.type==='submit-prompt')")
    sent=js("packets.filter(p=>p.type==='submit-prompt')")
    assert len(sent)==1 and sent[0]['paneId']=='%902'
    assert sent[0]['data']==('Reference: ReviewFixture@node-a · assistant · 2026-11-01T04:00:00Z\n'
                             f'Recorded message: quote\n> {PASSAGE}\n\nReview this')


def add_peer(js):
    js("""currentAgents[0].machine_slug='node-a';
          const peers={configured:true,messages:[],machines:[{id:'a',slug:'node-a',name:'node-a',isLocal:true,shareable:true},
              {id:'b',slug:'node-b',name:'node-b',isLocal:false,shareable:true}],
            agents:[{name:'PeerFixture',agent_id:2,mail_agent_id:2,mail_instance_id:'b',machine_id:'b',isLocal:false,
              shareable:true,program:'codex',running:true,act_state:'wait'}]};
          const fetchBeforePeer=window.fetch;
          window.fetch=(url,...args)=>url==='/telemetry/peer-snapshot'
            ?Promise.resolve(Response.json(peers)):fetchBeforePeer(url,...args);
          OrreryPeerFixture.setLiveSnapshot(peers);OrreryPeerFixture.setEnabled(true);
          window.peer=OrreryPromptRecipients.buildCandidates(currentAgents,OrreryPeerFixture).find(a=>a.name==='PeerFixture')""")


def pending_batch(cockpit,peer=False):
    js,wait,_=ready(cockpit)
    # Hold each input-ack independently and advance just the composer's wait.
    js("""Object.assign(currentAgents[0],{running:true,created:1});
          currentAgents.push({name:'OtherFixture',running:true,program:'codex',created:1});
          createPane('OtherFixture',{paneId:'%902',windowId:'@902',width:80,height:20});setActive('%901');
          window.slowTimers=[];const liveTimeout=window.setTimeout;
          window.setTimeout=(callback,delay,...rest)=>{
            if(delay===6500){slowTimers.push(callback);return -1;}
            return liveTimeout(callback,delay,...rest);};
          packets.length=0;window.late={};send=p=>{packets.push(p);if(p.type==='submit-prompt')
            late[p.paneId]=()=>handle({type:'input-ack',paneId:p.paneId,id:p.inputAck,status:'accepted'});return true};
          relayRemoteBatch=async([tab])=>[{tab,lost:true,message:'No answer'}]""")
    if peer:add_peer(js)
    js("promptRecipients.set(['ReviewFixture',"+('peer' if peer else "'OtherFixture'")+"]);promptInput.value='Review this';void sendPrompt()")
    wait("Boolean(late['%901'])")
    return js,wait


@pytest.mark.parametrize('unknown', [['%902'], ['%901','%902']], ids=['one-unknown', 'both-unknown'])
def test_late_receipts_leave_only_the_unconfirmed_recipients(cockpit,unknown):
    js,wait=pending_batch(cockpit)
    for pane in ('%901','%902'):
        wait(f"Boolean(late['{pane}'])")
        js("slowTimers.shift()()" if pane in unknown else f"slowTimers.shift();late['{pane}']()")
    wait('Boolean(unconfirmedSend)&&!promptBusy')
    names={'%901':'ReviewFixture','%902':'OtherFixture'}
    assert js('promptRecipients.names')==[names[pane] for pane in unknown]
    for index,pane in enumerate(unknown):
        js(f"late['{pane}']()")
        left=[names[pane] for pane in unknown[index+1:]]
        assert js('promptRecipients.names')==left
        assert js('promptInput.value')==('Review this' if left else '')
        assert js('promptUnconfirmed.hidden')==(not left)
        assert [name for name in names.values() if js(f"promptUnconfirmed.title.includes('{name}')")]==left
    assert js("packets.filter(p=>p.type==='submit-prompt').length")==2


def test_a_receipt_that_arrives_during_a_batch_counts_as_accepted(cockpit):
    js,wait=pending_batch(cockpit)
    js('slowTimers.shift()()')
    wait("Boolean(late['%902'])")
    js("late['%901']();late['%902']()")
    wait('!promptBusy')
    assert js('[promptInput.value,promptRecipients.names,promptUnconfirmed.hidden]')==['',[],True]


def test_a_late_local_receipt_leaves_only_the_unconfirmed_peer(cockpit):
    js,wait=pending_batch(cockpit,peer=True)
    js('slowTimers.shift()()')
    wait('Boolean(unconfirmedSend)&&!promptBusy')
    assert js('[promptRecipients.names,unconfirmedSend.names]')==[['ReviewFixture','PeerFixture'],['ReviewFixture','PeerFixture@node-b']]
    js("late['%901']()")
    assert js('[promptInput.value,promptRecipients.names,unconfirmedSend.names]')==['Review this',['PeerFixture'],['PeerFixture@node-b']]


def test_late_receipts_leave_a_new_draft_alone(cockpit):
    js,wait=pending_batch(cockpit)
    js('slowTimers.shift()()')
    wait("Boolean(late['%902'])")
    js('slowTimers.shift()()')
    wait('Boolean(unconfirmedSend)&&!promptBusy')
    js("""promptInput.value='Another draft';promptInput.dispatchEvent(new Event('input',{bubbles:true}));
          promptRecipients.set(['ReviewFixture']);late['%901']();late['%902']()""")
    assert js('[promptInput.value,promptRecipients.names,promptUnconfirmed.hidden]')==['Another draft',['ReviewFixture'],True]


def both_unconfirmed(js,wait):
    for pane in ('%901','%902'):
        wait(f"Boolean(late['{pane}'])")
        js('slowTimers.shift()()')
    wait('Boolean(unconfirmedSend)&&!promptBusy')


def test_a_receipt_for_an_earlier_try_leaves_the_resend_alone(cockpit):
    js,wait=pending_batch(cockpit)
    both_unconfirmed(js,wait)
    js('window.first=late;late={};promptUnconfirmedAgain.click();void sendPrompt()')
    # While the new try is on its way, the earlier one counts for nothing.
    wait("Boolean(late['%901'])")
    js("first['%901']()")
    assert js('[promptInput.value,promptRecipients.names]')==['Review this',['ReviewFixture','OtherFixture']]
    both_unconfirmed(js,wait)
    js("first['%902']()")
    assert js('[promptRecipients.names,unconfirmedSend.names]')==[['ReviewFixture','OtherFixture']]*2


@pytest.mark.parametrize('appended',[False,True],ids=['untouched','appended'])
def test_late_receipts_after_back_to_draft_drop_only_delivered_recipients(cockpit,appended):
    js,wait=pending_batch(cockpit)
    both_unconfirmed(js,wait)
    js('promptUnconfirmedAgain.click()')
    if appended:
        js("promptInput.value+=' more';promptInput.dispatchEvent(new Event('input',{bubbles:true}))")
    js("late['%901']()")
    assert js('promptRecipients.names')==(['ReviewFixture','OtherFixture'] if appended else ['OtherFixture'])
    assert js('promptInput.value')==('Review this more' if appended else 'Review this')
    js("late['%902']()")
    assert js('promptRecipients.names')==(['ReviewFixture','OtherFixture'] if appended else [])
    assert js('promptInput.value')==('Review this more' if appended else '')
    assert js('promptUnconfirmed.hidden')
    assert js("packets.filter(p=>p.type==='submit-prompt').length")==2


def test_late_receipts_keep_the_draft_while_a_file_is_being_chosen(cockpit):
    js,wait=pending_batch(cockpit)
    both_unconfirmed(js,wait)
    js("HTMLInputElement.prototype.click=()=>{};document.getElementById('promptClip').click();late['%901']();late['%902']()")
    assert js('[promptInput.value,promptFiles.choosing,promptUnconfirmed.hidden]')==['Review this',True,True]


@pytest.mark.parametrize('from_peer', [True, False], ids=['peer-to-local', 'local-to-peer'])
def test_message_quote_crosses_machines(cockpit,from_peer):
    js,wait,client=ready(cockpit)
    js("""currentAgents[0].machine_slug='node-a';
        window.relayCommits=[];
        const original=window.fetch;
        window.fetch=(url,options)=>{
          if(String(url).startsWith('/telemetry/peer-relay/node-b/view/conversation'))
            return Promise.resolve(Response.json({ok:true,events:inlineEvents,after:'end'}));
          if(String(url).endsWith('/view/terminal/commit')){
            relayCommits.push(JSON.parse(options.body));
            return Promise.resolve(Response.json({ok:true,state:'accepted'}));
          }
          return original(url,options);
        };
        window.openPeer=()=>openRemoteAgentTab(
          {name:'PeerFixture',program:'codex',running:true,history_binding:'bound'},
          {slug:'node-b',name:'node-b'});""")
    if from_peer:
        js("openPeer();conversationView.open()")
        wait("activeSession()==='PeerFixture@node-b'&&Boolean(document.querySelector('.conversation-panel:not([hidden]) [data-event-id=quote]'))")
    stage(js,wait,client)
    js("setActive('%901')" if from_peer else "openPeer()")
    js("promptInput.value='Review this';packets.length=0;sendPrompt()")
    wait("!promptBusy")
    local=js("packets.filter(p=>p.type==='submit-prompt').map(p=>[p.paneId,p.data])")
    remote=js("relayCommits.map(p=>[p.agent,p.text])")
    origin='PeerFixture@node-b' if from_peer else 'ReviewFixture@node-a'
    expected=(f'Reference: {origin} · assistant · 2026-11-01T04:00:00Z\n'
              f'Recorded message: quote\n> {PASSAGE}\n\nReview this')
    assert local==([['%901',expected]] if from_peer else [])
    assert remote==([] if from_peer else [['PeerFixture',expected]])


@pytest.mark.parametrize('mixed', [False, True], ids=['peer-only', 'local-and-peer'])
def test_words_dictated_while_another_machine_answers_stay(cockpit,mixed):
    js,wait,_=ready(cockpit)
    js("currentAgents[0].running=true")
    add_peer(js)
    wait("peerSnapshotPending === 0 && OrreryPeerFixture.isLiveMode()")
    js("""relayRemoteBatch=([tab],payload)=>new Promise(resolve=>{
            window.sentDraft=payload.draft;window.acceptPeer=()=>resolve([{tab,ok:true}]);});
          promptRecipients.set("""+("['ReviewFixture',peer]" if mixed else "[peer]")+""");
          promptInput.value='Review this';void sendPrompt()""")
    wait('Boolean(window.acceptPeer)')
    assert js('sentDraft')=='Review this'
    # Dictation can still append text while the input is read-only.
    assert js('promptInput.readOnly')
    js("promptInput.value+=' and add the results';promptInput.dispatchEvent(new Event('input',{bubbles:true}));acceptPeer()")
    wait('!promptBusy')
    names=['ReviewFixture'] if mixed else []
    assert js('toastEl.textContent')=='Sent to '+', '.join([*names,'PeerFixture@node-b'])
    assert js('[promptInput.value,promptRecipients.names]')==['Review this and add the results',[*names,'PeerFixture']]


@pytest.mark.parametrize('choosing', [False, True], ids=['idle', 'choosing-a-file'])
def test_a_late_receipt_clears_the_draft_unless_a_file_is_being_chosen(cockpit,choosing):
    js,wait,_=ready(cockpit)
    js("""Object.assign(currentAgents[0],{running:true,created:1});
          const liveTimeout=window.setTimeout;
          window.setTimeout=(callback,delay,...rest)=>{
            if(delay===6500){window.stopWaiting=callback;return -1;}
            return liveTimeout(callback,delay,...rest);};
          send=p=>{if(p.type==='submit-prompt')
            window.receive=()=>handle({type:'input-ack',paneId:p.paneId,id:p.inputAck,status:'accepted'});return true};
          promptInput.value='Review this';void sendPrompt()""")
    wait('Boolean(window.receive)')
    js('stopWaiting()')
    wait('Boolean(unconfirmedSend)&&!promptBusy')
    if choosing:
        js("HTMLInputElement.prototype.click=()=>{};document.getElementById('promptClip').click()")
    js('receive()')
    assert js('[promptInput.value,promptFiles.choosing]')==(['Review this',True] if choosing else ['',False])


def test_changed_binding_blocks_same_agent_reply(cockpit):
    js,wait,client=ready(cockpit);stage(js,wait,client)
    js("promptInput.value='Preserve this draft';currentAgents[0].history_session_id='new';packets.length=0;sendPrompt()")
    assert js("packets.filter(p=>p.type==='submit-prompt').length")==0
    assert js('promptInput.value')=='Preserve this draft'
    assert not js("document.querySelector('.conversation-reply-reference').hidden")


def test_reference_does_not_hide_destructive_command_guard_or_clear_draft(cockpit):
    js,wait,client=ready(cockpit);stage(js,wait,client)
    js("promptInput.value='/logout';sendPrompt()")
    assert js('!sendGuard.hidden')
    assert js("packets.filter(p=>p.type==='submit-prompt').length")==0
    js("sendGuardCancel.click();document.querySelector('.conversation-reply-remove').click()")
    assert js('promptInput.value')=='/logout'
    assert js("document.querySelector('.conversation-reply-reference').hidden")


def test_file_preview_reference_is_explicit_and_does_not_send(cockpit):
    js,wait,_=prepare(cockpit,[shown()])
    js("document.querySelector('.conversation-inline-image').click()")
    wait("document.querySelector('.conversation-preview-image')?.naturalWidth>0")
    js("document.querySelector('.conversation-preview-reply').click()")
    wait("!document.querySelector('.conversation-reply-reference').hidden")
    assert js("document.querySelector('.conversation-reply-quote').textContent")=='figure.png'
    assert 'File reference' in js("document.querySelector('.conversation-reply-label').textContent")
    assert js("packets.filter(p=>p.type==='submit-prompt').length")==0


def test_binding_change_before_dispatch_cancels_submission(cockpit):
    js,wait,client=ready(cockpit);stage(js,wait,client)
    js("promptInput.value='Check this reference';sendPrompt();currentAgents[0].history_session_id='changed-before-submit'")
    js('new Promise(resolve=>setTimeout(resolve,350))')
    sent=js("packets.filter(p=>p.type==='submit-prompt')")
    assert sent==[]
    assert js("promptInput.value")=='Check this reference'


@pytest.mark.parametrize('cockpit',[True],indirect=True)
def test_reference_keeps_the_original_composer_visible_in_light_theme(cockpit):
    js,wait,client=ready(cockpit)
    js("OrreryColorTheme.setPreference('light');promptInput.value='Keep this part unchanged.'")
    stage(js,wait,client)
    wait("document.querySelector('.conversation-reply-reference').getBoundingClientRect().bottom<=promptInput.getBoundingClientRect().top")
    assert js('promptInput.getBoundingClientRect().top')>0
    assert js('promptInput.getBoundingClientRect().bottom<=visualViewport.height')
    capture=os.environ.get('ORRERY_REPLY_SCREENSHOTS')
    if capture:
        js('new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))')
        (Path(capture)/'phone-reply-light.png').write_bytes(base64.b64decode(client.call('Page.captureScreenshot',format='png')['data']))


def recorded_reply(id, origin, *, timestamp=' · 2026-11-01T04:00:00Z', **extra):
    text = ('Reference: ReviewFixture · assistant' + timestamp + '\r\n'
            + 'Recorded message: ' + origin + '\r\n'
            + '> <img src=x onerror=alert(1)>\r\n> \r\n> Second line\r\n\r\n'
            + 'Keep `label` and https://example.test/path intact.')
    return dict(message(id, text), role='user', **extra)


CARD = 'document.querySelector("[data-event-id=reply] .conversation-reference-link")'
READER = 'document.querySelector(".conversation-panel:not([hidden]) .conversation-scroll")'
ORIGIN = 'document.querySelector("[data-event-id=source]")'


def test_other_agents_message_id_cannot_jump_in_this_history(cockpit):
    reply=recorded_reply('reply','source')
    reply['text']=reply['text'].replace('ReviewFixture','OtherFixture@node-b')
    js,wait,_=prepare(cockpit,[message('source','Unrelated local event'),reply])
    wait(CARD + '.getAttribute("aria-disabled")==="true"')
    assert js(CARD + '.querySelector(".conversation-reference-name").textContent')=='OtherFixture@node-b'


def test_recorded_reference_shows_one_line_and_keyboard_jumps_to_source(cockpit):
    events = [message('source', PASSAGE), message('gap', 'Additional context.\n' * 60), recorded_reply('reply', 'source')]
    js, wait, client = prepare(cockpit, events)
    assert js(CARD + '.querySelector(".conversation-reference-quote").textContent') == '<img src=x onerror=alert(1)>'
    assert js(CARD + '.querySelectorAll("img:not(.conversation-avatar img), .conversation-reference-quote img").length') == 0
    assert js(CARD + '.querySelector("svg").getAttribute("stroke-width")') == '1.5'
    assert js(CARD + '.title').endswith('<img src=x onerror=alert(1)>\n\nSecond line')
    assert js(CARD + '.ariaLabel') == 'Jump to quoted message from ReviewFixture at 13:00 JST'
    assert js(CARD + '.nextElementSibling.querySelector(".conversation-text").textContent') == 'Keep `label` and https://example.test/path intact.'
    assert js(CARD + '.nextElementSibling.querySelector(".conversation-text a").href') == 'https://example.test/path'
    assert js(READER + '.scrollTop') > 200
    js(CARD + '.focus({preventScroll:true})')
    client.call('Input.dispatchKeyEvent', type='keyDown', key='Enter', code='Enter', windowsVirtualKeyCode=13, text='\r')
    client.call('Input.dispatchKeyEvent', type='keyUp', key='Enter', code='Enter', windowsVirtualKeyCode=13)
    wait(ORIGIN + '.classList.contains("conversation-reference-target")')
    assert js('document.activeElement.dataset.eventId') == 'source'
    assert js(READER + '.scrollTop') < 40
    assert js("packets.filter(p=>p.type==='submit-prompt').length") == 0
    wait('!' + ORIGIN + '.classList.contains("conversation-reference-target")')


def test_recorded_mobile_reference_shows_the_quote_and_jumps_to_source(cockpit):
    quote = 'Keep "quoted text" | Reply: inside the quote.\nSecond line.'
    body = 'Check again | Reply: this is still the reply.'
    text = ('Reference: ReviewFixture · assistant · 2026-11-01T04:00:00Z | Recorded message: source'
            f' | Quote: {json.dumps(quote)} | Reply: {body}')
    js, wait, _ = prepare(cockpit, [message('source', quote), dict(message('reply', text), role='user')])
    assert js(CARD + '.querySelector(".conversation-reference-quote").textContent') == quote.splitlines()[0]
    assert js(CARD + '.title').endswith(quote)
    assert js(CARD + '.nextElementSibling.querySelector(".conversation-text").textContent') == body
    js(CARD + '.click()')
    wait(ORIGIN + '.classList.contains("conversation-reference-target")')


def test_recorded_mobile_reference_with_newlines_and_pasted_document_quote(cockpit):
    quote = 'The signed package is ready.'
    body = 'First line\nSecond line | Reply: still reply'
    text = ('Reference: ReviewFixture · assistant · 2026-11-01T04:00:00Z | Recorded message: source'
            f' | Quote: {json.dumps(quote)} | Reply: {body}')
    leading_nl = ('Reference: ReviewFixture · assistant · 2026-11-01T04:00:00Z | Recorded message: source'
                  f' | Quote: {json.dumps(quote)} | Reply:\nSecond line only')
    pasted = ('Reference: ReviewFixture · assistant | Recorded message: source | Quote: "said" | Reply: '
              'my own words Reference: ReviewFixture · document | File: "/w/a.md" | Quote: "old q" | Reply: old')
    js, _, _ = prepare(cockpit, [message('source', quote), dict(message('reply', text), role='user'),
                                 dict(message('leading', leading_nl.replace('\n', '\r\n')), role='user'),
                                 dict(message('pasted', pasted), role='user')])
    assert js(CARD + '.querySelector(".conversation-reference-quote").textContent') == quote
    assert js(CARD + '.nextElementSibling.querySelector(".conversation-text").textContent') == body
    assert js('document.querySelector("[data-event-id=leading] .conversation-text").textContent') == '\nSecond line only'
    assert js('document.querySelector("[data-event-id=pasted] .conversation-text").textContent').startswith('my own words Reference:')


def test_recorded_document_quote_shows_the_passage_above_the_reply(cockpit):
    quote = 'Keep "quoted text" | Reply: inside the quote.\nSecond line.'
    body = 'Check again | Reply: this is still the reply.\nNext line.'
    field = json.dumps(quote).replace('|', '\\u007c')
    text = f'Reference: ReviewFixture · document | File: "{DOCUMENT_PATH}" | Heading: "Before switching" | Quote: {field} | Reply: {body}'
    shortened = text.replace(' | Heading: "Before switching"', '').replace(' | Reply: Check', ' (shortened) | Reply: Check')
    broken = text.replace('"Keep ', '"Keep \\q')
    js, _, _ = prepare(cockpit, [dict(message(id, value), role='user') for id, value in
                                 [('reply', text), ('shortened', shortened), ('broken', broken)]])
    for id in ['reply', 'shortened']:
        row = f'document.querySelector("[data-event-id={id}]")'
        line = row + '.querySelector(":scope > .conversation-reference-link")'
        assert js(line + '?.querySelector(".conversation-reference-name").textContent') == 'rollout.md'
        assert js(line + '.querySelector(".conversation-reference-quote").textContent') == quote.splitlines()[0]
        assert js(line + '.title') == DOCUMENT_PATH + '\n' + quote
        assert js(row + '.querySelector(".conversation-text").textContent') == body
        # The text does not say where the passage is, so the row itself is not a button.
        assert js(line + '.matches("button,[tabindex],[role]")') is False
        assert js(f'{line}.getBoundingClientRect().right === {row}.getBoundingClientRect().right')
    assert js('document.querySelector("[data-event-id=broken] .conversation-text").textContent') == broken
    assert js('document.querySelectorAll(".conversation-reference-link").length') == 2


@pytest.mark.parametrize('theme', ['dark', 'light'])
def test_human_bubble_text_aligns_at_start_while_bubble_stays_right(cockpit, theme):
    numbered = '1. First check\n2. Second longer check with English and 日本語\n3. Done'
    quoted = ('Reference: ReviewFixture · assistant · 2026-11-01T04:00:00Z\n'
              'Recorded message: source\n> The signed package is ready.\n\n1. OK\n2. Next step')
    js, _, client = prepare(cockpit, [
        message('source', 'The signed package is ready.'),
        dict(message('short', '了解'), role='user'),
        dict(message('list', numbered), role='user'),
        dict(message('reply', quoted), role='user'),
    ])
    if theme == 'light':
        js("""document.documentElement.dataset.colorTheme='light';
          if(window.OrreryThemeCore?.deriveWarmPaperLightTheme)
            Object.entries(OrreryThemeCore.deriveWarmPaperLightTheme().cssVariables).forEach(([k,v])=>document.documentElement.style.setProperty(k,v));""")
    client.call('Emulation.setDeviceMetricsOverride', width=900, height=700, deviceScaleFactor=1, mobile=False)
    assert js("getComputedStyle(document.querySelector('[data-event-id=short] .conversation-text')).textAlign") == 'start'
    assert js("getComputedStyle(document.querySelector('[data-event-id=list] .conversation-text')).textAlign") == 'start'
    assert js("getComputedStyle(document.querySelector('[data-event-id=reply] .conversation-reference-body .conversation-text')).textAlign") == 'start'
    assert js("""(()=>{const list=document.querySelector('.conversation-events').getBoundingClientRect();
      const rights=['short','list','reply'].map(id=>document.querySelector('[data-event-id='+id+']').getBoundingClientRect().right);
      return rights[0]>list.left+list.width/2 && rights.every(r=>Math.abs(r-rights[0])<=1);})()""")


def test_document_quote_link_opens_and_demo_hides_paths(cockpit):
    open_path = DOCUMENT_PATH
    missing_path = '/workspace/docs/missing.md'
    win_path = 'C:\\Users\\fixture\\docs\\notes.md'
    quote = 'Keep the original image pixels unchanged.'
    body = 'Please check this passage.'
    def quote_msg(eid, path):
        text = f'Reference: ReviewFixture · document | File: {json.dumps(path)} | Heading: "Before switching" | Quote: "{quote}" | Reply: {body}'
        return dict(message(eid, text), role='user')
    doc = '# Rollout\n\n## Before switching\n\n' + quote
    result = dict(ok=True, kind='text', text=doc, document='D'*32, document_path=open_path)
    js, wait, _ = prepare_document(cockpit, f'[Rollout]({open_path})', {open_path: result}, report=open_path)
    events = [quote_msg('open', open_path), quote_msg('missing', missing_path), quote_msg('win', win_path)]
    js('window.quoteEvents=' + json.dumps(events) + ''';
      OrreryConversationSource.Source.prototype.read=async()=>({provider:'codex',mode:'cursor',after:'tail',events:quoteEvents});
      document.documentElement.dataset.colorTheme='light';
      if(window.OrreryThemeCore?.deriveWarmPaperLightTheme){
        Object.entries(OrreryThemeCore.deriveWarmPaperLightTheme().cssVariables).forEach(([k,v])=>document.documentElement.style.setProperty(k,v));
      }
      conversationView.close();conversationView.open();''')
    wait("Boolean(document.querySelector('[data-event-id=open] .conversation-reference-name a[data-local-path]'))")
    wait("Boolean(document.querySelector('[data-event-id=missing] .conversation-reference-name')) && !document.querySelector('[data-event-id=missing] [data-path-candidate]')")
    wait("Boolean(document.querySelector('[data-event-id=win] .conversation-reference-name')) && !document.querySelector('[data-event-id=win] [data-path-candidate]')")
    assert js("document.querySelector('[data-event-id=open] .conversation-reference-name a').textContent") == 'rollout.md'
    assert js("document.querySelector('[data-event-id=open] .conversation-reference-link').title") == open_path + '\n' + quote
    assert js("document.querySelector('[data-event-id=missing] .conversation-reference-name').textContent") == 'missing.md'
    assert js("document.querySelector('[data-event-id=missing] .conversation-reference-name a')") is None
    assert js("document.querySelector('[data-event-id=win] .conversation-reference-name').textContent") == 'notes.md'
    assert js("document.querySelector('[data-event-id=win] .conversation-reference-name a')") is None
    # Clicking the document name opens the preview; reopening keeps the link.
    js("document.querySelector('[data-event-id=open] .conversation-reference-name a').click()")
    wait("document.querySelector('.conversation-preview-markdown')?.textContent.includes('Keep the original image')")
    js("document.querySelector('.conversation-preview-close, .document-preview-close')?.click()")
    js("conversationView.close();conversationView.open()")
    wait("Boolean(document.querySelector('[data-event-id=open] .conversation-reference-name a[data-local-path]'))")
    # Demo mode with hideLocations masks file names and title paths, while keeping the link openable.
    js("""localStorage.setItem('orrery.demo-mode.v1','1');
      localStorage.setItem('orrery.demo-mask-locations.v1','1');
      delete window.OrreryDemoBootstrap;
      const _demoFetch=window.fetch;
      window.fetch=(url,opts)=>url==='/telemetry/identity'
        ?Promise.resolve(new Response(JSON.stringify({hosts:['fixture-host']})))
        :_demoFetch(url,opts);
      const _flush=window.OrreryPrefs?.flush;
      window.OrreryPrefs={...(window.OrreryPrefs||{}),flush:async()=>({prefs:{'orrery.demo.shared.v1':localStorage.getItem('orrery.demo.shared.v1')}})};
      if(typeof OrreryDemo?.refresh==='function'){
        OrreryDemo.refresh({on:true,identity:{hosts:['fixture-host']},words:[]});
      }else{
        document.head.appendChild(Object.assign(document.createElement('script'),{src:'demo_mode.js'}));
      }true""")
    wait("OrreryDemo?.on&&OrreryDemo?.known&&!document.querySelector('[data-event-id=open] .conversation-reference-name').textContent.includes('rollout.md')")
    assert 'rollout.md' not in js("document.querySelector('[data-event-id=open] .conversation-reference-name').textContent")
    assert open_path not in js("document.querySelector('[data-event-id=open] .conversation-reference-link').title")
    assert 'missing.md' not in js("document.querySelector('[data-event-id=missing] .conversation-reference-name').textContent")
    assert missing_path not in js("document.querySelector('[data-event-id=missing] .conversation-reference-link').title")
    assert 'notes.md' not in js("document.querySelector('[data-event-id=win] .conversation-reference-name').textContent")
    assert 'fixture' not in js("document.querySelector('[data-event-id=win] .conversation-reference-link').title")
    assert quote in js("document.querySelector('[data-event-id=open] .conversation-reference-link').title")
    js("document.querySelector('[data-event-id=open] .conversation-reference-name a').click()")
    wait("document.querySelector('.conversation-preview-markdown')?.textContent.includes('Keep the original image')")
    # Turning Demo off restores the original file names and titles.
    js("OrreryDemo.refresh({on:false,identity:{},words:[]});true")
    wait("document.querySelector('[data-event-id=open] .conversation-reference-name').textContent==='rollout.md'")
    assert js("document.querySelector('[data-event-id=open] .conversation-reference-link').title") == open_path + '\n' + quote
    assert js("document.querySelector('[data-event-id=missing] .conversation-reference-name').textContent") == 'missing.md'
    assert js("document.querySelector('[data-event-id=win] .conversation-reference-name').textContent") == 'notes.md'


def test_malformed_and_truncated_references_stay_in_the_original_body(cockpit):
    truncated = recorded_reply('truncated', 'source', truncated=True)
    invalid_date = recorded_reply('bad-date', 'source', timestamp=' · yesterday')
    missing_id = dict(recorded_reply('bad-id', 'source'), text=truncated['text'].replace('Recorded message: source\r\n', ''))
    non_user = dict(recorded_reply('assistant-quote', 'source'), role='assistant')
    empty_body = dict(recorded_reply('empty-body', 'source'), text=truncated['text'].split('\r\n\r\n')[0] + '\r\n\r\n  ')
    malformed_mobile = dict(message('bad-mobile', 'Reference: ReviewFixture · assistant | Recorded message: source'
                                                   ' | Quote: "\\q" | Reply: answer'), role='user')
    js, _, _ = prepare(cockpit, [truncated, invalid_date, missing_id, non_user, empty_body, malformed_mobile])
    assert js("document.querySelectorAll('.conversation-reference-link').length") == 0
    for event in [truncated, invalid_date, missing_id, non_user, empty_body, malformed_mobile]:
        assert 'Reference: ReviewFixture' in js(f'document.querySelector("[data-event-id={event["id"]}] .conversation-text").textContent')


@pytest.mark.parametrize('available', [True, False], ids=['older-source', 'unavailable'])
def test_recorded_reference_uses_older_pages_in_same_conversation(cockpit, available):
    js, wait, _, _, enable = cockpit
    stable_roster(js)
    enable(count=1)
    replies = [message('gap', 'More detail.\n' * 60), recorded_reply('reply', 'source', timestamp='')]
    older = [message('source', PASSAGE)] if available else [message('other-record', 'No source in this record.')]
    js('conversationView.close();window.quoteTail=' + json.dumps(replies) + ';window.quoteOlder=' + json.dumps(older) + ''';
      window.quoteReads=[];OrreryConversationSource.Source.prototype.read=async(name,options)=>{
        quoteReads.push([name,options.before||null]);
        if(options.after)return {unchanged:true,events:[],after:'tail'};
        if(options.before)return {events:quoteOlder,before:'head',after:'tail',has_older:false};
        return {events:quoteTail,before:'previous',after:'tail',has_older:true};
      };conversationView.open();''')
    wait('Boolean(' + CARD + ')')
    assert js(CARD + '.ariaLabel') == 'Jump to quoted message from ReviewFixture'
    js(CARD + '.click()')
    wait('quoteReads.some(([,cursor])=>cursor==="previous") && !' + CARD + '.hasAttribute("aria-busy")')
    names = js('quoteReads.map(([name])=>name)')
    assert len(set(names)) == 1
    if available:
        assert js(ORIGIN + '.classList.contains("conversation-reference-target")')
        assert js('document.activeElement.dataset.eventId') == 'source'
    else:
        assert js(CARD + '.getAttribute("aria-disabled")') == 'true'
        assert 'not in the loaded part of this conversation' in js(CARD + '.title')
        js(CARD + '.click()')
        assert js('quoteReads.filter(([,cursor])=>cursor).length') == 1


def test_selecting_text_does_not_move_the_document(cockpit):
    js, wait, client = ready_document(cockpit)
    # In this window, with short words that fill the line, there is no room beside the text.
    client.call('Emulation.setDeviceMetricsOverride', width=1280, height=760, deviceScaleFactor=1, mobile=False)
    js('fixtures[' + json.dumps(DOCUMENT_PATH) + '].text=' + json.dumps('# Rollout\n\n' + 'so it is as we do it ' * 30))
    js("document.querySelector('.conversation-text a[data-local-path]').click()")
    wait("Boolean(document.querySelector('.conversation-preview-markdown p'))")
    place = """(()=>{const r=document.querySelector('.conversation-preview-markdown').getBoundingClientRect(),
      s=getComputedStyle(document.querySelector('.conversation-preview-content'));
      return {left:r.left,width:r.width,height:r.height,margins:[parseFloat(s.paddingLeft),parseFloat(s.paddingRight)]};})()"""
    before = js(place)
    assert before['margins'] == [36.0, 36.0]
    # Drag along the first line, from its second word to its end.
    line = js("""(()=>{const node=document.querySelector('.conversation-preview-markdown p').firstChild,range=document.createRange();
      const at=index=>{range.setStart(node,index);range.setEnd(node,index+1);return range.getBoundingClientRect();};
      const first=at(3);let end=3;while(at(end+1).top<first.top+4)end++;while(node.data[end]===' ')end--;
      return {text:node.data.slice(3,end+1),y:first.top+first.height/2,left:first.left+1,right:at(end).right};})()""")
    def mouse(kind, x, buttons):
        client.call('Input.dispatchMouseEvent', type=kind, x=x, y=line['y'], button='left', buttons=buttons, clickCount=1)
    mouse('mousePressed', line['left'], 1)
    for step in range(1, 9):
        mouse('mouseMoved', line['left'] + (line['right'] - line['left']) * step / 8, 1)
        js('new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))')
    mouse('mouseReleased', line['right'], 0)
    wait('Boolean('+BOX+')')
    assert js('getSelection().toString()') == line['text'] or js(BOX+".querySelector('textarea')===document.activeElement")
    assert js(place) == before
    # The comment box stays inside the file, and the text does not show through it.
    assert js("""(()=>{const b="""+BOX+""".getBoundingClientRect(),
      v=document.querySelector('.conversation-preview-content').getBoundingClientRect();
      return b.left>=v.left&&b.right<=v.right&&b.top>=v.top&&b.bottom<=v.bottom;})()""")
    assert not js("/rgba|[/]/.test(getComputedStyle("+BOX+").backgroundColor)")


def test_notes_continue_after_the_same_file_is_opened_again(cockpit):
    js,wait,_=ready_document(cockpit)
    for count,token in enumerate(['D'*32,'E'*32],1):
        js('fixtures['+json.dumps(DOCUMENT_PATH)+'].document='+json.dumps(token))
        select_document(js,wait)
        # Another passage each time: the same one would open its own comment again.
        js(PRESS+"(()=>{const range=document.createRange(),line=document.querySelector('.conversation-preview-markdown p').firstChild;"
           "range.setStart(line,%d);range.setEnd(line,%d);getSelection().removeAllRanges();getSelection().addRange(range);})();"%(count*5,count*5+6)+RELEASE)
        add_quote(js,wait)
        assert js("document.querySelectorAll('.pin-line').length || Number(!document.querySelector('.conversation-reply-reference').hidden)")==count
        js("document.querySelector('.conversation-preview-close').click()")


def test_a_comment_in_a_markdown_file_is_written_and_reopened_beside_the_passage(cockpit):
    js,wait,client=ready_document(cockpit)
    select_document(js,wait)
    assert not js("Boolean(document.querySelector('.document-quote-button,.document-note-button'))")
    covers="""(()=>{const a=document.querySelector('.conversation-preview .conversation-pdf-region-highlight').getBoundingClientRect(),r=document.createRange();
      r.selectNodeContents(document.querySelector('.conversation-preview-markdown p'));const b=r.getClientRects()[0];
      return ['left','top','width','height'].every(key=>Math.abs(a[key]-b[key])<1.5);})()"""
    assert js(covers)
    client.call('Input.insertText',text='Which file?')
    for kind in ('keyDown','keyUp'):
        client.call('Input.dispatchKeyEvent',type=kind,key='Enter',code='Enter',windowsVirtualKeyCode=13)
    wait("document.activeElement===promptInput")
    assert js('!'+BOX) and js("document.querySelector('.pin-number').title").endswith(PASSAGE)
    assert js("pinDeck.reader.document.quotes.map(note=>[note.comment,Object.hasOwn(note,'mark')])")==[['Which file?',False]]
    # The number, and the chip after the file was closed and opened again, open the same box.
    js("document.querySelector('.conversation-preview button.conversation-pdf-region-tag').click()")
    assert js(BOX+".querySelector('textarea').value")=='Which file?'
    js("document.querySelector('.conversation-preview-close').click()")
    js("document.querySelector('.conversation-text a[data-local-path]').click()")
    wait("Boolean(document.querySelector('.conversation-preview button.conversation-pdf-region-tag'))")
    assert js(covers) and js('!'+BOX)
    js("document.querySelector('.pin-number').click()")
    assert js(BOX+".querySelector('textarea').value")=='Which file?'


def test_many_notes_without_comments_leave_with_a_message(cockpit):
    js,wait,_=ready_document(cockpit)
    select_document(js,wait)
    add_quote(js,wait)
    for start in range(5):
        js(PRESS+"""(()=>{const range=document.createRange(),line=document.querySelector('.conversation-preview-markdown p').firstChild;
          range.setStart(line,%d);range.setEnd(line,%d);getSelection().removeAllRanges();getSelection().addRange(range);})();"""%(start,start+8)+RELEASE)
        add_quote(js,wait)
    assert js("document.querySelectorAll('.pin-number').length")==6
    js("promptInput.value='Check these'")
    js.press()
    wait("!promptBusy && packets.filter(p=>p.type==='submit-prompt').length===1")
    sent=js("packets.find(p=>p.type==='submit-prompt').data")
    assert sent.count('Quote: ')==6 and 'Instruction' not in sent and sent.startswith('Overall: "Check these" | Note 1: ')


def test_a_half_written_comment_waits_for_its_file(cockpit):
    js,wait,client=ready_document(cockpit)
    select_document(js,wait)
    wait('document.activeElement==='+BOX+".querySelector('textarea')")
    client.call('Input.insertText',text='Which fi')
    js("document.querySelector('.conversation-preview-close').click()")
    wait('!'+BOX)
    outside="document.body.dispatchEvent(new PointerEvent('pointerdown',{bubbles:true,button:0}));"
    # Another file, where a passage is selected and left without a word.
    first=js('fixtures['+json.dumps(DOCUMENT_PATH)+']')
    show=lambda file: js('fixtures['+json.dumps(DOCUMENT_PATH)+']='+json.dumps(file))
    show({**first,'text':'# Other\n\nOther words.','document_path':'/workspace/docs/other.md'})
    select_document(js,wait)
    assert js(BOX+".querySelector('textarea').value")==''
    js(outside);wait('!'+BOX)
    js("document.querySelector('.conversation-preview-close').click()")
    show(first)
    js(outside+"document.querySelector('.conversation-text a[data-local-path]').click()")
    wait("Boolean(document.querySelector('.conversation-preview button.conversation-pdf-region-tag'))")
    js("document.querySelector('.pin-number').click()")
    wait('Boolean('+BOX+')')
    assert js(BOX+".querySelector('textarea').value")=='Which fi'
    js(BOX+".querySelector('.conversation-pdf-region-add').click()")
    assert js("[...document.querySelectorAll('.pin-line')].length")==1
    assert js("pinDeck.reader.document.quotes.map(note=>[note.path,note.text,note.comment])")==[[DOCUMENT_PATH,PASSAGE,'Which fi']]


def test_long_notes_without_comments_leave_as_one_file_with_a_message(cockpit):
    path,words=DOCUMENT_PATH,'文を直す。'*300
    js,wait,_=ready_document(cockpit)
    js('fixtures['+json.dumps(path)+'].text='+json.dumps('# Rollout\n\n'+words+'\n\n'+words))
    js("""window.documentUploads=[];const normalFetch=window.fetch;
      window.fetch=(url,options)=>{
        if(url!=='/telemetry/prompt-attachment')return normalFetch(url,options);
        documentUploads.push(JSON.parse(options.body));
        return Promise.resolve(Response.json({path:'./.orrery-input-files/'+'a'.repeat(32)+'.txt'}));
      };Object.assign(currentAgents[0],{running:true,act_state:'wait'});""")
    for index in range(2):
        js("document.querySelector('.conversation-text a[data-local-path]').click()")
        wait("document.querySelectorAll('.conversation-preview-markdown p').length===2")
        js(PRESS+"(()=>{const range=document.createRange();range.selectNodeContents(document.querySelectorAll('.conversation-preview-markdown p')[%d]);"
           "getSelection().removeAllRanges();getSelection().addRange(range);})();"%index+RELEASE)
        add_quote(js,wait)
        # Alone it leaves as a plain quote, cut to what the terminal takes, and says so.
        assert js('pinDeck.reader.document.quotes.length')==index+1
    js("promptInput.value='Check these'")
    js.press()
    wait("!promptBusy && packets.filter(p=>p.type==='submit-prompt').length===1")
    assert js('documentUploads.length')==1
    notes=base64.b64decode(js('documentUploads[0].data')).decode()
    assert notes.count(words)==2 and 'Instruction' not in notes and notes.startswith('Overall: "Check these" | Note 1: ')


def test_a_comment_on_another_machines_file_goes_in_the_message(cockpit):
    js,wait,client=ready_document(cockpit)
    js("window.localDocumentNotesOrigin=()=>false;promptInput.value='First. '")
    select_document(js,wait)
    wait('document.activeElement==='+BOX+".querySelector('textarea')")
    client.call('Input.insertText',text='Which file?')
    js(BOX+".querySelector('.conversation-pdf-region-add').click()")
    wait('document.activeElement===promptInput&&!'+BOX)
    assert js('promptInput.value')=='First.\nWhich file?'
    assert js('[readerReply.document.quotes===undefined,readerReply.document.text]')==[True,PASSAGE]


def test_message_quotes_and_document_pins_are_independent(cockpit):
    js,wait,_=ready_document(cockpit)
    chips="[...document.querySelectorAll('.conversation-reply-chip')].map(chip=>chip.textContent)"
    def quote_message(comment=''):
        js(PRESS+"(()=>{const range=document.createRange();range.selectNodeContents(document.querySelector('.conversation-text a[data-local-path]'));"
           "getSelection().removeAllRanges();getSelection().addRange(range);})();"+RELEASE)
        add_quote(js,wait,comment)
    quote_message()
    assert js(chips)==['1 · Rollout']
    select_document(js,wait)
    add_quote(js,wait)
    assert js(chips)==['1 · Rollout']
    assert js("pinDeck.reader.document.quotes[0].text")==PASSAGE
    js("document.querySelector('.conversation-preview-close').click()")
    quote_message('Which one?')
    assert js(chips)==['1 · Rollout']
    select_document(js,wait)
    add_quote(js,wait,'Separate')
    assert js(chips)==['1 · Rollout']
    assert js("pinDeck.reader.document.quotes.at(-1).comment")=='Separate'
