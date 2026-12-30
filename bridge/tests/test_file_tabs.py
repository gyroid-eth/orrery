"""Use synthetic recorded files and the cockpit's local submit acknowledgement fixture."""
import base64
import json
from pathlib import Path

import pytest

from selecting import PRESS, RELEASE
from test_conversation_file_pin_browser import reader
from test_conversation_image_region_browser import _drag, _img_payload
from test_conversation_ink_browser import take
from test_conversation_review_regressions import cockpit
from test_mesh_preview import OBJ, record


def open_file(cockpit, tmp_path, ext, *, pin=False, move=False):
    js, wait = reader(cockpit)
    client = cockpit[2]
    client.call('Page.removeScriptToEvaluateOnNewDocument', identifier=js.storage_bootstrap)
    js('conversationView.close()')
    if ext == 'obj':
        store, owner, ref = record(tmp_path, 'sample.obj', OBJ)
        meta = store.read(ref['id'], owner)
        content = store.read(ref['id'], owner, mesh=meta['mesh_version'])
        js('files.model=' + json.dumps(dict(meta=meta, content=base64.b64encode(content).decode())))
    if ext == 'mp4':
        clip = base64.b64encode(Path(__file__).with_name('video-vfr.mp4').read_bytes()).decode()
        js("files.movie=URL.createObjectURL(new Blob([Uint8Array.from(atob('" + clip +
           "'),c=>c.charCodeAt(0))],{type:'video/mp4'}))")
    js("files.ext=" + json.dumps(ext) + ";files.image=" + json.dumps(_img_payload(1000, 720)))
    js("""(async()=>{
      await hostPlatformReady;hostPlatform={...hostPlatform,host:'mac'};
      Object.assign(currentAgents[0],{mail_instance_id:'test',mail_agent_id:33,act_state:'wait',running:true});
      liveRosterAgents=currentAgents;pinDeck.refresh();
      const prior=window.fetch;
      files.uploads=[];
      window.fetch=(url,opts)=>{
        if(String(url).includes('/telemetry/prompt-attachment')){
          files.uploads.push(JSON.parse(opts.body));
          return Promise.resolve(Response.json({ok:true,path:'./.orrery-input-images/'+'b'.repeat(32)+'.png'}));
        }
        return prior(url,opts);
      };
      const s=files.source,ext=files.ext,label='Sample.'+ext,ref=files.refs[0],media='m'.repeat(32);
      files.row.references=[ref];ref.label=label;
      if(ext==='pdf')ref.pdf_location='1'.repeat(64);
      if(ext==='html')ref.format='html';
      const base={ok:true,label,document_path:'/fixture/'+label};
      s.reference=async(id,options)=>{
        if(id!==ref.id)throw Error('Unexpected file');
        if(ext==='obj')return options?.mesh?Uint8Array.from(atob(files.model.content),c=>c.charCodeAt(0)).buffer:files.model.meta;
        if(ext==='pdf')return {...base,kind:'pdf',mime:'application/pdf',media,location:ref.pdf_location};
        if(ext==='mp4')return {...base,kind:'video',mime:'video/mp4',media_ref:media};
        if(ext==='png')return {...base,...files.image};
        return {...base,kind:'text',text:'# Map\\n\\nReadings at the pier.'+(files.extra||'')};
      };
      s.documentMedia=async()=>ext==='mp4'?{url:files.movie,mime:'video/mp4'}:
        {url:'/telemetry/conversation/markdown-media?media='+media,mime:'application/pdf'};
      s.pathRequest=async(path,body)=>{
        if(ext==='png'&&path==='/telemetry/conversation/image-region'){
          if(body.ref!==ref.id||body.image_version!==files.image.image_version)throw Error('Unexpected image');
          if(!body.box)return {ok:true};
          if(body.box.join(',')!=='0,0,10000,10000')throw Error('Expected full image for ink');
          const {orig_width:w,orig_height:h}=files.image;
          return {...files.image,kind:'image-crop',crop_width:w,crop_height:h,pixels:[0,0,w,h]};
        }
        if(ext==='html')return {...base,kind:'html',text:'<h1 style="margin:0">Original</h1><p>Readings at the pier.</p>',editable:['Original']};
        if(body.pdf_version)return {ok:true};
        return {...files.image,kind:'pdf-page',page:body.pdf_page,pdf_version:'c'.repeat(64),pages:files.pages||1,lines:[]};
      };
      conversationView.open();
    })()""")
    wait("pinDeck.enabled()&&!!document.querySelector('.conversation-files .conversation-file')")
    if move and ext == 'md':
        js("files.extra='\\n\\nA new entry.'.repeat(100)")
    js.press('.conversation-files .conversation-file')
    wait("!!document.querySelector('.conversation-file-pin-action')")
    if pin:
        js.press('.conversation-file-pin-action')
        js.press('.file-pin-menu:popover-open button:first-child')
    js.press('.conversation-file-pin-action')
    js.press('.file-pin-menu:popover-open [aria-label=Split]' if move else '.file-pin-menu:popover-open [aria-label=Tab]')
    ready = """!!document.querySelector('.file-sheet [aria-label="Add notes"],.file-sheet .conversation-preview-add-video-note')"""
    if ext == 'obj':
        unavailable = "document.querySelector('.file-sheet .conversation-preview-content')?.textContent==='WebGL 2 unavailable.'"
        wait(f"{ready}||{unavailable}")
        if js(unavailable):
            pytest.skip('WebGL 2 unavailable in this browser')
    else:
        wait(ready)
    return js, wait, client


def test_move_keeps_unconfirmed_html_text(cockpit, tmp_path):
    js, wait, client = open_file(cockpit, tmp_path, 'html')
    wait("""!!document.querySelector('.file-sheet [aria-label="Select area"]')""")
    js('new Promise(done=>setTimeout(done,350))')  # let the HTML frame and toolbar settle
    if js("""document.querySelector('.file-sheet [aria-label="Add notes"]').ariaPressed""") != 'true':
        js.press('.file-sheet [aria-label="Add notes"]')
    x, y = js("""(()=>{const r=document.querySelector('.file-sheet iframe[title="HTML preview"]').getBoundingClientRect();
        return [r.x+24,r.y+22]})()""")
    for kind, held in [('mousePressed', 1), ('mouseReleased', 0)]:
        client.call('Input.dispatchMouseEvent', type=kind, x=x, y=y, clickCount=2, button='left', buttons=held)
    wait("""!!document.querySelector('[title="Edit text"]')""")
    js.press('[title="Edit text"]')
    client.call('Input.insertText', text='half')
    for target in ('Split', 'ReviewFixture'):
        js.press('.file-sheet .conversation-file-pin-action')
        js.press('.file-pin-menu:popover-open [aria-label=' + target + ']')
        assert js("""document.querySelector('.file-sheet [aria-label="Replace text"]')?.value""") == 'half'
        assert js('!!fileTabs.active&&!splitVisible')
    js.press('[aria-label="Cancel text edit"]')
    js.press('.file-sheet .conversation-file-pin-action')
    js.press('.file-pin-menu:popover-open [aria-label=Split]')
    wait("!!document.querySelector('.file-cell .conversation-file-pin-action')")


@pytest.mark.parametrize('ext', ['md', 'pdf', 'png'])
def test_move_file(cockpit, tmp_path, ext):
    js, wait, client = open_file(cockpit, tmp_path, ext, move=True)
    if ext == 'md':
        js("document.querySelector('.file-sheet .conversation-preview-content').scrollTop=340")
    if ext == 'pdf':
        js("""files.pages=3;document.querySelector('.file-sheet [aria-label="PDF page"]').value=2""")
        js.press('.file-sheet .conversation-preview-add-pdf-note')
    if ext == 'png':
        draw(js, wait, client, 0)
        wait('pinDeck.reader.notes.length===1')
    for target, sheet in [('Tab', '.screen>.file-sheet'), ('ReviewFixture', '.conversation-panel:not(.file-sheet)'),
                          ('Tab', '.screen>.file-sheet'), ('Split', '.file-cell'), ('ReviewFixture', '.conversation-panel:not(.file-sheet)')]:
        js.press('.conversation-file-pin-action')
        assert js("!!document.querySelector('.file-pin-menu:popover-open')")
        js.press('.file-pin-menu:popover-open [aria-label=' + target + ']')
        wait("!!document.querySelector('" + sheet + " .conversation-file-pin-action')")
        assert js("document.querySelectorAll('.file-tab').length===1")
        if ext == 'md':
            assert js("document.querySelector('" + sheet + " .conversation-preview-content').scrollTop") == 340
        if ext == 'png':
            assert js('pinDeck.reader.notes.length===1')
        if ext == 'pdf':
            wait("""document.querySelector('[data-pdf-pages] [aria-label="PDF page"]')?.value==='2'""")
    assert js("!!document.querySelector('.conversation-file-pins button')")


@pytest.mark.parametrize('ext', ['png', 'pdf', 'md', 'html', 'mp4', 'obj'])
def test_file_tab_ink_delivery(cockpit, tmp_path, ext):
    js, wait, client = open_file(cockpit, tmp_path, ext)
    if ext == 'mp4':
        js("window.movie=document.querySelector('.file-sheet video');movie.play()")
        wait("movie.currentTime>.45")
    edit = {'mp4': '.conversation-preview-add-video-note', 'obj': '.conversation-preview-add-mesh-note'}
    js.press('.file-sheet ' + edit.get(ext, '[aria-label="Add notes"]'))
    wait("""(()=>{const b=document.querySelector('.file-sheet [data-ink=bead]'),r=b?.getBoundingClientRect();
        return !!r?.width&&b.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2))})()""")
    take(js, wait)
    wait("!!document.querySelector('.file-sheet .conversation-ink-layer.drawing')?.offsetWidth")
    x, y, w, h = js("""(()=>{const r=document.querySelector('.conversation-ink-layer.drawing').getBoundingClientRect();
        return [r.left,r.top,r.width,r.height]})()""")
    _drag(client, x+w*.16, y+h*.32, x+w*.47, y+h*.36)
    wait("pinDeck.reader.notes.length===1")
    if ext == 'png':
        js.press('.file-tab button:last-child')
        assert js("pinDeck.reader.notes.length===1&&!document.querySelector('.file-tab')")
        js.press('.conversation-files .conversation-file')
        wait("!!document.querySelector('.conversation-preview-add-image-note')")
        js.press('.conversation-preview-add-image-note')
        wait("!!document.querySelector('.conversation-ink-layer')")
    js.press('#promptInput')
    client.call('Input.insertText', text='Check the line')
    js.press()
    wait("!promptBusy&&packets.some(p=>p.type==='submit-prompt')")
    text = js("packets.find(p=>p.type==='submit-prompt').data")
    assert 'Check the line' in text and '.orrery-input-images/' in text
    assert js("files.uploads.length") == 1


@pytest.mark.parametrize('action', ['button', 'desktop', 'split', 'all'])
def test_unsubmitted_file_comment_survives_tab_close(cockpit, tmp_path, action):
    js, wait, client = open_file(cockpit, tmp_path, 'md', pin=action == 'all')
    session = js('activeSession()')
    if action == 'all':
        js("""const other=fileTabs.mailPin({mailPath:true,path:'/fixture/Other.md',label:'Other.md'});
          other.attach(document.body.appendChild(document.createElement('button')));
          files.tab=()=>{other.click();document.querySelector('.file-pin-menu:popover-open [aria-label=Tab]').click()};
          files.tab();document.querySelector('.file-tab button').click();files.owner=pinIdentity()""")
        wait("!!document.querySelector('.file-sheet .conversation-preview-edit-markdown')")
        saved = js("localStorage.getItem('oc-pinned-file:'+files.scope)")
        assert saved and js("JSON.parse(localStorage.getItem('oc-file-tabs-v1')).length===2")
    if action in ('split', 'all'):
        js("toggleSplitSession(activeSession())")
        wait("!!document.querySelector('.file-cell .conversation-preview-edit-markdown')")
    js.press('.conversation-preview-edit-markdown')
    js(PRESS + """(()=>{const r=document.createRange();
      r.selectNodeContents(document.querySelector('.conversation-preview-markdown p'));
      getSelection().removeAllRanges();getSelection().addRange(r);})();""" + RELEASE)
    wait("document.activeElement.matches('.conversation-pdf-region-editor textarea')")
    client.call('Input.insertText', text='Keep this unfinished')
    wait("pinDeck.reader.notes[0]?.comment==='Keep this unfinished'")
    if action == 'all':
        assert js("splitSessions.length===1&&splitFiles.length===1")
        js("closeAllDesktopPanes()")
        assert js("!sessionGroups.size&&!splitCount()&&!document.querySelector('.file-tab,.file-cell')")
        assert js("localStorage.getItem('oc-file-tabs-v1')") is None
        assert js("localStorage.getItem('oc-pinned-file:'+files.scope)") == saved
        js("files.tab()")
        assert js("!!document.querySelector('.file-tab')")
        js("closeAllDesktopPanes()")
        assert js("!document.querySelector('.file-tab')&&!localStorage.getItem('oc-file-tabs-v1')")
        wait("""new Promise(resolve=>{
          const req=indexedDB.open('orrery.desktop.pins.v1');
          req.onsuccess=()=>{const db=req.result,get=db.transaction('drafts').objectStore('drafts').get(files.owner);
            get.onsuccess=()=>{db.close();resolve(get.result?.notes[0]?.comment==='Keep this unfinished')}}})""")
        return
    if action == 'button':
        js.press('.file-tab button:last-child')
    else:
        assert js('closeDesktopPane()')
        assert js('[activeSession(),!!document.querySelector(".file-tab"),splitVisible]') == [session, False, False]
    wait("!!document.querySelector('.conversation-scroll .pin-card:not([hidden])')")
    assert js("pinDeck.reader.notes[0].comment") == 'Keep this unfinished'


def test_pin_menu_beside_peer_and_at_limit(cockpit, tmp_path):
    js, wait, _ = open_file(cockpit, tmp_path, 'md')
    js("""currentAgents[0].machine_slug='node-a';
        openRemoteAgentTab({name:'PeerFixture',program:'codex',running:true,history_binding:'bound'},
          {slug:'node-b',name:'node-b'},null,false)""")
    wait("activeSession()==='PeerFixture@node-b'")
    js.press('.file-tab button')
    wait("!!document.querySelector('.file-sheet .conversation-file-pin-action')")
    js.press('.file-sheet .conversation-file-pin-action')
    js.press('.file-pin-menu:popover-open [aria-label=Split]')
    wait("!!document.querySelector('.file-cell .conversation-file-pin-action')")
    assert js("splitSessions.slice()") == ['PeerFixture@node-b']
    js.press('.file-cell .conversation-file-pin-action')
    assert js("document.querySelector('.file-pin-menu:popover-open button').ariaLabel") == 'ReviewFixture'
    js.press('.file-pin-menu:popover-open [aria-label=Tab]')
    wait("!!document.querySelector('.screen>.file-sheet .conversation-file-pin-action')")
    js("""focusSession('ReviewFixture');
      for(let i=0;i<MAX_SPLIT_SESSIONS;i++){
        const name='Pane'+i;
        createPane(name,{paneId:'%'+(920+i),windowId:'@'+(920+i),width:80,height:20},{render:false});
        toggleSplitSession(name);
    }""")
    assert js('splitCount()===MAX_SPLIT_SESSIONS')
    js.press('.file-tab button')
    wait("!!document.querySelector('.screen>.file-sheet .conversation-file-pin-action')")
    js.press('.file-sheet .conversation-file-pin-action')
    js.press('.file-pin-menu:popover-open [aria-label=Split]')
    assert js('!!fileTabs.active&&splitCount()===MAX_SPLIT_SESSIONS')


def test_desktop_close_follows_touch_back_to_conversation(cockpit, tmp_path):
    js, wait, _ = open_file(cockpit, tmp_path, 'md')
    js("toggleSplitSession(activeSession())")
    wait("!!document.querySelector('.file-cell .conversation-preview-markdown p')")
    js.press('.file-cell .conversation-preview-markdown p')
    js.press('.split-cell:not(.file-cell) .conversation-files .conversation-file')
    assert js('closeDesktopPane()')
    assert js('!splitSessions.length && !!document.querySelector(".file-cell")')
    assert js('closeDesktopPane()')
    assert js('!document.querySelector(".file-tab") && !splitVisible')


def draw(js, wait, client, index):
    js(f"window.sheet=document.querySelectorAll('.file-sheet')[{index}];sheet.querySelector('.conversation-preview-add-image-note').click()")
    wait("!!sheet.querySelector('.conversation-ink:not([hidden])')")
    js("sheet.querySelector('[data-ink=bead]').click();sheet.querySelector('[data-ink=Pen]').click()")
    wait("""(()=>{const image=sheet.querySelector('.conversation-preview-image'),
        r=sheet.querySelector('.conversation-ink-layer.drawing')?.getBoundingClientRect();
        return image?.complete&&image.naturalWidth>0&&r?.width>1&&r.height>1})()""")
    x, y, w, h = js("""(()=>{const r=sheet.querySelector('.conversation-ink-layer.drawing').getBoundingClientRect();
        return [r.left,r.top,r.width,r.height]})()""")
    _drag(client, x+w*.42, y+h*.32, x+w*.65, y+h*.36)


def test_shared_file_tab_ink_stays_with_its_composer(cockpit, tmp_path):
    js, wait, client, *_ = cockpit
    js("""(()=>{
        const prior=window.fetch,points=new Float32Array([40,50,160,240]);
        const mark=['a'.repeat(48),1,{type:0,w:4,color:'#123456',alpha:90},
          btoa(String.fromCharCode(...new Uint8Array(points.buffer)))];
        window.fetch=(url,opts)=>{
          if(!String(url).endsWith('/conversation/ink'))return prior(url,opts);
          const req=JSON.parse(opts.body);
          if(req.action==='wait')return new Promise(()=>{});
          const draft=req.session==='ReviewFixture'?[mark]:[];
          return Promise.resolve(Response.json({ok:true,others:[],draft}));
        };
    })()""")
    open_file(cockpit, tmp_path, 'png')
    wait("pinDeck.reader.notes.length===1")
    js("""currentAgents.push({...currentAgents[0],name:'SecondFixture',mail_agent_id:34,transcript_path:'/fixture/B.jsonl'});
        createPane('SecondFixture',{paneId:'%902',windowId:'@902',width:80,height:20},{render:false});
        files.sent=[];
        requestComposerInput=async(target,request)=>{
            files.sent.push([target.session,request.data]);return {status:'accepted'};
        };
        setActive('%902')""")
    wait("activeSession()==='SecondFixture'&&pinDeck.owner()?.endsWith(':34')&&!pinDeck.reader.hasReference")
    assert js("!!document.querySelector('.file-tab')")
    js.press('#promptInput')
    client.call('Input.insertText',text='Second only')
    js.press()
    wait("!promptBusy&&files.sent.length===1")
    assert js("files.sent")==[['SecondFixture','Second only']]
    assert js("!files.uploads.length")
    js("setActive('%901')")
    wait("activeSession()==='ReviewFixture'&&pinDeck.reader.notes.length===1")


def test_file_tab_ink_to_two_mentions(cockpit, tmp_path):
    js, wait, client = open_file(cockpit, tmp_path, 'png')
    js("""currentAgents.push({...currentAgents[0],name:'SecondFixture',mail_agent_id:34});
        createPane('SecondFixture',{paneId:'%902',windowId:'@902',width:80,height:20},{render:false});
        files.sent=[];
        requestComposerInput=async(target,request)=>{
            files.sent.push([target.session,request.data]);return {status:'accepted'};
        }""")
    draw(js, wait, client, 0)
    wait("pinDeck.reader.notes.length===1")
    js.press('#promptInput')
    for name in ['ReviewFixture', 'SecondFixture']:
        client.call('Input.insertText', text='@' + name)
        wait(f"document.querySelector('.prompt-mention-row[aria-selected=true] .prompt-mention-name')?.textContent==='{name}'")
        js("promptInput.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',bubbles:true,cancelable:true}))")
    assert js("[...document.querySelectorAll('.prompt-party-name')].filter(n=>n.offsetWidth).map(n=>n.textContent)") == [
        'ReviewFixture', 'SecondFixture']
    client.call('Input.insertText', text='Check both')
    js.press()
    wait("!promptBusy&&files.sent.length===2")
    assert js("files.sent.map(s=>s[0])") == ['ReviewFixture', 'SecondFixture']
    assert js("files.sent.every(s=>s[1].includes('Check both')&&s[1].includes('.orrery-input-images/'))")
    assert js("files.uploads.length===2&&files.uploads[0].data===files.uploads[1].data")
    assert js("!pinDeck.reader.hasReference&&!promptRecipients.names.length")


def test_conversation_attachment_stays_with_owner_when_sending_file_ink(cockpit, tmp_path):
    js, wait, client = open_file(cockpit, tmp_path, 'png')
    js("""currentAgents.push({...currentAgents[0],name:'SecondFixture',mail_agent_id:34});
        createPane('SecondFixture',{paneId:'%902',windowId:'@902',width:80,height:20},{render:false});
        const entry={file:new File(['private'],'private.txt'),name:'private.txt',kind:'file',extension:'txt'};
        readerReply.add({kind:'text',agent:activeSession(),eventId:'evt-a',role:'assistant',
          text:'Original message',comment:'For A',attachments:[entry],isCurrent:()=>true})""")
    draw(js, wait, client, 0)
    wait("pinDeck.reader.notes.length===1&&readerReply.hasNoteAttachments")
    js("promptRecipients.set(['SecondFixture']);sendPrompt({fromSendButton:true})")
    assert js("toastEl.textContent.includes('belong to ReviewFixture')"), js('toastEl.textContent')
    assert js("!files.uploads.length&&!packets.some(p=>p.type==='submit-prompt')")
    assert js("readerReply.hasNoteAttachments&&pinDeck.reader.hasReference")


def test_split_undo_only_last_image(cockpit, tmp_path):
    js, wait, client = open_file(cockpit, tmp_path, 'png')
    js("""const second=files.refs[1],getFile=files.source.reference;
        second.label='Second.png';files.row.references.push(second);
        files.source.reference=async id=>id!==second.id?getFile(id):{...files.image,
          label:second.label,document_path:'/fixture/Second.png',image_version:'d'.repeat(64)};
        fileTabs.splitRecord({...fileTabs.active.file,label:second.label,key:second.file_pin_key})""")
    wait("document.querySelectorAll('.file-sheet .conversation-preview-add-image-note').length===2")
    draw(js, wait, client, 0)
    wait("pinDeck.reader.notes.length===1")
    draw(js, wait, client, 1)
    wait("pinDeck.reader.notes.length===2")
    for index, modifier in [(1, 2), (0, 4)]:
        client.call('Input.dispatchKeyEvent', type='keyDown', key='z', modifiers=modifier)
        client.call('Input.dispatchKeyEvent', type='keyUp', key='z')
        assert js("pinDeck.reader.notes.length") == index
        if index:
            assert js("pinDeck.reader.notes[0].path").endswith('Sample.png')
            js("document.querySelector('.file-sheet .conversation-ink').dispatchEvent(new PointerEvent('pointerdown'))")


def test_terminal_split_keeps_send_card_visible(cockpit, tmp_path):
    js, wait, client = open_file(cockpit, tmp_path, 'png')
    js("toggleSplitSession(activeSession())")
    wait("splitVisible&&!!document.querySelector('.file-cell .conversation-preview-add-image-note')")
    js("conversationView.close()")
    draw(js, wait, client, 0)
    visible = "!!document.querySelector('.file-notes .pin-card')?.offsetHeight&&composerPins('')===pinDeck"
    wait(visible)
    js('conversationView.open()')
    wait(visible)
    js("conversationView.close();files.source.read=()=>new Promise((_,reject)=>files.fail=reject)")
    js.press('.file-tab button')
    wait("!!files.fail")
    assert js(visible)
    js("files.fail(Error('Missing file'))")
    wait("!!document.querySelector('.file-sheet-status button')")
    assert js(visible)
