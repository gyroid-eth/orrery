"""Private pasted originals in the desktop composer."""
import base64
import io
import json

from PIL import Image
import pytest
from page_reload import reload_page
from test_conversation_ink_browser import take

from test_conversation_review_regressions import cockpit
from test_conversation_image_region_browser import _setup_image_reader, _img_payload, _drag
from test_pin_card import peer_reader


def setup_paste(cockpit, peer=False):
    if peer:
        js, wait, client = peer_reader(cockpit)
    else:
        js, wait, client = _setup_image_reader(cockpit, _img_payload(400, 300))
        js("""Object.assign(currentAgents[0],{mail_instance_id:'fixture',mail_agent_id:33,act_state:'wait',running:true});
          window.delivered=[];
          requestComposerInput=async(t,r)=>{delivered.push(r.data);return {status:'accepted'}};
          pinDeck.refresh()""")
    js("""conversationView.close();window.hashes=0;
      const hash=crypto.subtle.digest.bind(crypto.subtle);
      crypto.subtle.digest=(...a)=>{hashes++;return hash(...a)};
      window.pasteShot=()=>promptFiles.add([new File([Uint8Array.from(atob(__imgPayload.data),x=>x.charCodeAt(0))],
        'shot.png',{type:'image/png',lastModified:123})]);
      window.panel=sel=>document.querySelector('.pasted-panel '+sel);
      void 0""")
    js.route_uploads()
    wait("pinDeck.enabled()")
    return js, wait, client


def annotate(js, wait, client, key='Enter', pen=False):
    js("pasteShot();document.querySelector('#promptFiles li:last-child img').focus()")
    client.call('Input.dispatchKeyEvent', type='keyDown', key=key)
    client.call('Input.dispatchKeyEvent', type='keyUp', key=key)
    wait("panel('.conversation-preview-image')?.naturalWidth>0")
    js("panel('.conversation-preview-add-image-note').click()")
    wait("panel('[data-image-edit]')!==null")
    x,y,w,h = js("(()=>{const r=panel('img').getBoundingClientRect();return [r.x,r.y,r.width,r.height]})()")
    if pen:
        take(js,wait)
        _drag(client,x+w*.2,y+h*.2,x+w*.5,y+h*.6)
        wait("pinDeck.reader.notes.some(n=>OrreryImageRegionNote.inkFor(n.imageRegionProof))")
        js("panel('.conversation-preview-close').click()")
        return
    _drag(client,x+w*.2,y+h*.2,x+w*.5,y+h*.6)
    wait("!!panel('.conversation-pdf-region-editor:not([hidden]) textarea')")
    client.call('Input.insertText', text='Check contrast')
    wait("pinDeck.reader.notes.at(-1)?.comment==='Check contrast'")
    js("panel('.conversation-preview-close').click()")


@pytest.mark.parametrize('program', ['claude','codex','agy','dsh','hermes','peer'])
def test_send_pasted(cockpit, program):
    peer=program=='peer'
    js,wait,client = setup_paste(cockpit, peer)
    if not peer:
        js("currentAgents[0].program="+json.dumps(program))
    annotate(js,wait,client,' ' if peer else 'Enter')
    js("""promptInput.value='Together';promptInput.dispatchEvent(new Event('input',{bubbles:true}));
          void sendPrompt({fromSendButton:true});void sendPrompt({fromSendButton:true})""")
    wait("!promptBusy&&!pinDeck.pending")
    assert js("!pinDeck.reader.hasReference&&!promptFiles.entries.length"), js("toastEl.textContent")
    sent = js("sent" if peer else "delivered")
    assert len(sent)==1 and sent[0].count('Together')==1 and 'Check contrast' in sent[0]
    assert js("commits===1" if peer else "__img.uploads.length===2&&!__img.calls.length")


def test_view_delete_and_plain_send(cockpit):
    js,wait,_ = setup_paste(cockpit)
    js("""window.confirms=0;window.confirm=()=>{confirms++;return false};
        pasteShot();pasteShot();document.querySelector('#promptFiles img').click()""")
    wait("panel('img')?.naturalWidth>0")
    assert js("!panel('[data-image-edit]')&&!panel('.conversation-image-region-surface')&&!hashes")
    js("panel('.conversation-preview-close').click();document.querySelector('#promptFiles .prompt-file-remove').click()")
    assert js("!hashes&&!confirms&&promptFiles.entries.length===1&&!pinDeck.reader.hasReference")
    js("void sendPrompt({fromSendButton:true})")
    wait("delivered.length===1")
    assert js("!hashes&&!confirms&&__img.uploads.length===1")


@pytest.mark.parametrize('reload', [False, True], ids=['before-reload', 'after-reload'])
def test_reopen_pasted_ink_from_thumbnail(cockpit, reload):
    js,wait,client = setup_paste(cockpit)
    annotate(js,wait,client,pen=True)
    wait("document.querySelector('#promptFiles img')?.naturalWidth===144")
    if reload:
        client.call("Page.removeScriptToEvaluateOnNewDocument",identifier=js.storage_bootstrap)
        reload_page(client,"typeof pinIdentity==='function'&&!window.__img")
        js("clearTimeout(reconnectTimer);scheduleReconnect=()=>{}")
        setup_paste(cockpit)
        wait("document.querySelector('#promptFiles img')?.naturalWidth===144")
    js.press('#promptFiles img')
    wait("panel('.conversation-preview-image')?.naturalWidth>0")
    wait("""(()=>{
        const c=panel('.conversation-ink-layer canvas');
        if(!c?.checkVisibility({opacityProperty:true,visibilityProperty:true})||!c.offsetWidth)return false;
        const pixels=c.getContext('2d').getImageData(0,0,c.width,c.height).data;
        return pixels.some((v,i)=>i%4===3&&v>0);
    })()""")


@pytest.mark.parametrize('failure', ['changed', 'removed-during-hash'])
def test_first_pasted_preview_failure_keeps_composer_accessible(cockpit, failure):
    js,wait,client = setup_paste(cockpit)
    annotate(js,wait,client)
    wait("document.querySelector('#promptFiles img')?.naturalWidth===144")
    client.call("Page.removeScriptToEvaluateOnNewDocument",identifier=js.storage_bootstrap)
    reload_page(client,"typeof pinIdentity==='function'&&!window.__img")
    js("clearTimeout(reconnectTimer);scheduleReconnect=()=>{}")
    setup_paste(cockpit)
    wait("document.querySelector('#promptFiles img')?.naturalWidth===144")
    assert js("!document.querySelector('.pasted-panel')")
    if failure=='changed':
        js("""const entry=promptFiles.entries[0];
            entry.file=new File([entry.file,'x'],entry.name,{type:entry.file.type});void 0""")
    else:
        js("""const digest=crypto.subtle.digest.bind(crypto.subtle);
            crypto.subtle.digest=(...args)=>new Promise(resolve=>{
              window.finishHash=()=>resolve(digest(...args));
            });void 0""")
    js.press('#promptFiles img')
    if failure=='removed-during-hash':
        wait("!!window.finishHash")
        js("""window.confirm=()=>true;
            document.querySelector('#promptFiles .prompt-file-remove').click();finishHash()""")
        wait("!promptFiles.entries.length")
    wait("toastEl.textContent.includes('Original image unavailable')")
    assert js("document.querySelector('.pasted-panel').hidden")
    js.press('#promptInput')
    assert js("document.activeElement===promptInput")


def test_restore_delete_and_changed_bytes(cockpit):
    js,wait,client = setup_paste(cockpit)
    annotate(js,wait,client)
    js("currentAgents[0].mail_agent_id=34;pinDeck.refresh()")
    wait("pinDeck.enabled()&&!pinDeck.reader.hasReference&&!promptFiles.entries.length")
    client.call("Page.removeScriptToEvaluateOnNewDocument", identifier=js.storage_bootstrap)
    reload_page(client,"typeof pinIdentity==='function'&&!window.__img")
    js("clearTimeout(reconnectTimer);scheduleReconnect=()=>{}")
    setup_paste(cockpit)
    wait("pinDeck.reader.hasReference&&promptFiles.entries.length===1")
    js("""window.confirm=()=>false;document.querySelector('#promptFiles .prompt-file-remove').click();
      const entry=promptFiles.entries[0];
      entry.file=new File([entry.file.slice(0,-1),'x'],entry.name,{type:entry.file.type});
      void sendPrompt({fromSendButton:true})""")
    wait("!!document.querySelector('.image-text-review')")
    assert js("!__img.uploads.length&&!delivered.length")
    js("document.querySelector('.image-text-review button:last-child').click()")
    wait("!pinDeck.pending")
    js("window.confirm=()=>true;document.querySelector('#promptFiles .prompt-file-remove').click()")
    assert js("!pinDeck.reader.hasReference&&!promptFiles.entries.length")


def test_oriented_pen_and_comment(cockpit):
    js,wait,client = setup_paste(cockpit)
    buf=io.BytesIO()
    exif=Image.Exif()
    exif[274]=6
    Image.new('RGB',(400,300),'blue').save(buf,'JPEG',exif=exif)
    js("window.__imgPayload.data="+json.dumps(base64.b64encode(buf.getvalue()).decode()))
    js("""window.pasteShot=()=>promptFiles.add([new File([Uint8Array.from(atob(__imgPayload.data),x=>x.charCodeAt(0))],
          'photo.jpg',{type:'image/jpeg',lastModified:123})]);void 0""")
    annotate(js,wait,client)
    assert js("pinDeck.reader.notes[0].text.includes('300x400')")
    annotate(js,wait,client,pen=True)
    assert js("new Set(promptFiles.entries.map(e=>e.pasteId)).size===2")
    js("void sendPrompt({fromSendButton:true})")
    wait("!pinDeck.pending")
    assert js("delivered.length===1&&__img.uploads.length===4"), js("toastEl.textContent")


@pytest.mark.parametrize('change',['session','peer','disconnect'])
def test_paste_does_not_follow_session_change(cockpit, change):
    js,wait,client = setup_paste(cockpit,change!='session')
    annotate(js,wait,client)
    if change=='session':
        js("currentAgents[0].session_action_revision='new';pinDeck.refresh()")
    elif change=='peer':
        js("activeRemoteTab().agent.agent_id=15;pinDeck.refresh()")
    else:
        js("cycle(true,false)")
    js("void sendPrompt({fromSendButton:true})")
    assert js("!__img.uploads.length&&!(window.delivered||window.sent).length")
    if change=='session':
        wait("!pinDeck.restoring&&!promptFiles.entries.length&&!pinDeck.reader.hasReference")
        js("delete currentAgents[0].session_action_revision;pinDeck.refresh()")
        wait("pinDeck.enabled()&&pinDeck.reader.hasReference&&promptFiles.entries.length===1")


def test_paste_storage_failure_and_demo(cockpit):
    js,wait,client = setup_paste(cockpit)
    js("""const store=IDBObjectStore.prototype.put;
      IDBObjectStore.prototype.put=function(value,key){
        if(Array.isArray(key)&&key[1]==='paste'){this.transaction.abort();return;}
        return store.call(this,value,key);
      };void 0""")
    annotate(js,wait,client)
    wait("toastEl.textContent.includes('Draft not saved')")
    assert js("promptFiles.entries.length===1&&pinDeck.reader.hasReference")
    js("""document.querySelector('#promptFiles [role=button]').click()""")
    wait("panel('.conversation-preview-image')?.naturalWidth>0")
    js("""localStorage.setItem('orrery.demo-mode.v1','1');
      const prior=fetch;
      window.fetch=(url,opts)=>url==='/telemetry/identity'?Promise.resolve(Response.json({hosts:['fixture-host']})):prior(url,opts);
      if(OrreryDemo.refresh)OrreryDemo.refresh({on:true,identity:{hosts:['fixture-host']},words:[]});
      else document.head.appendChild(Object.assign(document.createElement('script'),{src:'demo_mode.js'}));
      true""")
    wait("document.documentElement.dataset.demo==='on'")
    assert js("""!document.querySelector('#promptFiles').innerHTML.includes('shot.png')&&
      !!document.querySelector('.pasted-panel:not([hidden])')&&
      getComputedStyle(document.querySelector('.pasted-panel')).display!=='none'""")
    assert js("!!document.querySelector('#promptFiles [role=button]')")
    js("panel('.conversation-preview-close').click()")
    wait("document.querySelector('.pasted-panel').hidden")
    js.press('#promptFiles [role=button]')
    wait("panel('.conversation-preview-image')?.naturalWidth>0")
    js("panel('.conversation-preview-close').click()")
    wait("document.querySelector('.pasted-panel').hidden")
    js("document.querySelector('#promptFiles [role=button]').focus()")
    client.call('Input.dispatchKeyEvent', type='keyDown', key='Enter')
    client.call('Input.dispatchKeyEvent', type='keyUp', key='Enter')
    wait("panel('.conversation-preview-image')?.naturalWidth>0")
    js("panel('.conversation-preview-close').click()")
    js("OrreryDemo.refresh({on:false,identity:{},words:[]});true")
    wait("!!document.querySelector('#promptFiles img')")
    assert js("pinDeck.reader.notes[0].comment==='Check contrast'")
    # The standalone ?demo=1 sample page remains blocked.
    js("window.OrreryDemoBootstrap=true;OrreryPastedImage.open(promptFiles.entries[0],null);true")
    assert js("document.querySelector('.pasted-panel').hidden")
    js("window.OrreryDemoBootstrap=false;true")


def test_pasted_partial_receipt(cockpit):
    js,wait,client = setup_paste(cockpit)
    annotate(js,wait,client)
    js("""currentAgents.push({...currentAgents[0],name:'SecondFixture',mail_agent_id:34});
      createPane('SecondFixture',{paneId:'%902',windowId:'@902',width:80,height:20});
      setActive('%901');
      requestComposerInput=async(target,request)=>{
        delivered.push(target.session);
        return {status:delivered.length===2?'refused':'accepted'};
      };
      promptRecipients.set(['ReviewFixture','SecondFixture']);
      window.startHashes=hashes;
      void sendPrompt({fromSendButton:true})""")
    wait("!pinDeck.pending&&!promptBusy")
    assert js("delivered.length===2&&hashes===startHashes+1&&__img.uploads.length===4"), js("[toastEl.textContent,delivered,hashes,startHashes]")
    assert js("pinDeck.reader.hasReference&&promptFiles.entries.length===1&&promptRecipients.names.length===1")
    js("void sendPrompt({fromSendButton:true})")
    wait("!pinDeck.pending&&!promptBusy")
    assert js("delivered.length===3&&delivered[1]===delivered[2]&&!promptFiles.entries.length")


def test_two_boxes_hash_once_after_reload(cockpit):
    js,wait,client = setup_paste(cockpit)
    annotate(js,wait,client)
    js("document.querySelector('#promptFiles img').click()")
    wait("panel('img')?.naturalWidth>0")
    wait("panel('.conversation-pdf-region-tag')?.offsetWidth>0")
    js("panel('.conversation-preview-add-image-note').click()")
    wait("!!panel('[data-image-edit]')")
    x,y,w,h = js("(()=>{const r=panel('img').getBoundingClientRect();return [r.x,r.y,r.width,r.height]})()")
    _drag(client,x+w*.6,y+h*.2,x+w*.9,y+h*.6)
    wait("!!panel('.conversation-pdf-region-editor:not([hidden]) textarea')")
    client.call('Input.insertText', text='Move right')
    wait("pinDeck.reader.notes.length===2")
    js("panel('.conversation-preview-close').click()")
    client.call("Page.removeScriptToEvaluateOnNewDocument",identifier=js.storage_bootstrap)
    reload_page(client,"typeof pinIdentity==='function'&&!window.__img")
    js("clearTimeout(reconnectTimer);scheduleReconnect=()=>{}")
    setup_paste(cockpit)
    wait("pinDeck.reader.notes.length===2&&promptFiles.entries.length===1")
    wait("document.querySelector('#promptFiles img')?.naturalWidth===144")
    js("void sendPrompt({fromSendButton:true})")
    wait("!pinDeck.pending")
    assert js("hashes===1&&delivered.length===1&&__img.uploads.length===3"), js("toastEl.textContent")
    assert js("delivered[0].includes('Check contrast')&&delivered[0].includes('Move right')")


def test_unsupported_headers_are_not_decoded(cockpit):
    js,wait,_ = setup_paste(cockpit)
    js("""window.decoded=0;
        window.createImageBitmap=()=>{decoded++;throw Error()};
        const bytes=Uint8Array.from(atob(__imgPayload.data),x=>x.charCodeAt(0));
        const jumbo=bytes.slice();new DataView(jumbo.buffer).setUint32(16,999999);
        const animation=bytes.slice();animation.set([97,99,84,76],37);
        promptFiles.add([jumbo,animation].map(b=>new File([b],'sample.png',{type:'image/png'})));
        void 0""")
    for i in range(2):
        js("toastEl.textContent='';document.querySelectorAll('#promptFiles img')["+str(i)+"].click()")
        wait("toastEl.textContent.includes('single PNG')")
    assert js("!decoded&&!hashes&&promptFiles.entries.length===2&&!pinDeck.reader.hasReference")


def test_late_paste_receipt_preserves_new_text(cockpit):
    js,wait,client = setup_paste(cockpit)
    annotate(js,wait,client)
    js("""requestComposerInput=async(target,request,late)=>{
        delivered.push(request.data);window.ack=()=>late({status:'accepted'});
        return {status:'unknown'};
      };void sendPrompt({fromSendButton:true})""")
    wait("!!window.ack&&!promptBusy&&pinDeck.pending")
    assert js("pinDeck.reader.hasReference&&promptFiles.entries.length===1")
    js("""void sendPrompt({fromSendButton:true});
      promptInput.value='Next message';promptInput.dispatchEvent(new Event('input',{bubbles:true}));ack()""")
    wait("!pinDeck.pending")
    assert js("promptInput.value==='Next message'&&!promptFiles.entries.length&&delivered.length===1")


def switch_mail(js, wait, agent_id):
    js(f"""Object.assign(currentAgents[0],{{mail_instance_id:{repr('fixture') if agent_id else 'null'},
        mail_agent_id:{agent_id or 'null'}}});pinDeck.refresh()""")
    wait("!pinDeck.restoring")


@pytest.mark.parametrize('existing',[False,True])
def test_paste_mail_resolution(cockpit,existing):
    js,wait,client=setup_paste(cockpit)
    # A fresh recording without a Reader preview's pending document owner.
    js("currentAgents[0].transcript_path='paste-record.jsonl';pinDeck.refresh()")
    if existing:
        annotate(js,wait,client)
        # Simulate a later window before Mail supplies its durable identity.
        client.call("Page.removeScriptToEvaluateOnNewDocument",identifier=js.storage_bootstrap)
        reload_page(client,"typeof pinIdentity==='function'&&!window.__img")
        js("clearTimeout(reconnectTimer);scheduleReconnect=()=>{}")
        _setup_image_reader(cockpit,_img_payload(400,300))
        js("""conversationView.close();Object.assign(currentAgents[0],{transcript_path:'paste-record.jsonl',act_state:'wait',running:true});
          window.pasteShot=()=>promptFiles.add([new File([Uint8Array.from(atob(__imgPayload.data),x=>x.charCodeAt(0))],
            'second.png',{type:'image/png'})]);
          window.panel=sel=>document.querySelector('.pasted-panel '+sel);void 0""")
    switch_mail(js,wait,None)
    annotate(js,wait,client)
    assert js("!!pinWindow().draft")
    switch_mail(js,wait,33)
    count=2 if existing else 1
    assert js("pinDeck.enabled()&&pinDeck.reader.notes.length")==count
    wait("!pinWindow().draft")
    switch_mail(js,wait,34)
    assert js("!pinDeck.reader.hasReference&&!promptFiles.entries.length")
    switch_mail(js,wait,33)
    assert js("promptFiles.entries.length")==count
    assert js("""pinDeck.reader.notes.every(n=>{
        const image=OrreryImageRegionNote.snapshot(n.imageRegionProof);
        return image.owner===imageReadOwner()&&image.target.pasted.owner===pastedOwner();
    })""")


def test_failed_paste_save_survives_switch(cockpit):
    js,wait,client=setup_paste(cockpit)
    js("""window.originalPut=IDBObjectStore.prototype.put;
      IDBObjectStore.prototype.put=function(value,key){
        if(Array.isArray(key)&&key[1]==='paste'){this.transaction.abort();return;}
        return originalPut.call(this,value,key);
      };void 0""")
    annotate(js,wait,client)
    wait("toastEl.textContent.includes('Draft not saved')")
    switch_mail(js,wait,34)
    assert js("!pinDeck.reader.hasReference&&!promptFiles.entries.length")
    js("IDBObjectStore.prototype.put=originalPut;void 0")
    switch_mail(js,wait,33)
    assert js("pinDeck.reader.notes[0]?.comment==='Check contrast'&&promptFiles.entries[0]?.file instanceof File")
    js("void sendPrompt({fromSendButton:true})")
    wait("!pinDeck.pending&&!promptBusy")
    assert js("delivered.length===1&&!promptFiles.entries.length&&!pinDeck.reader.hasReference")


def test_paste_conflict_keeps_other_windows_revision(cockpit):
    js,wait,client=setup_paste(cockpit)
    annotate(js,wait,client)
    js("""window.updateStored=change=>new Promise(resolve=>{
      const req=indexedDB.open('orrery.desktop.pins.v1');
      req.onsuccess=()=>{
        const db=req.result,tx=db.transaction('drafts','readwrite'),store=tx.objectStore('drafts');
        const key=pinIdentity(),get=store.get(key);
        get.onsuccess=()=>{if(change)store.put({...get.result,revision:'other-window'},key)};
        tx.oncomplete=()=>{db.close();resolve(get.result?.revision)};
      };
    });void 0""")
    wait("updateStored(false).then(Boolean)")
    js("updateStored(true)")
    js("void sendPrompt({fromSendButton:true})")
    wait("!pinDeck.pending&&toastEl.textContent.includes('another window')")
    switch_mail(js,wait,34)
    switch_mail(js,wait,33)
    assert js("pinDeck.reader.hasReference&&promptFiles.entries.length===1&&!pinDeck.pending")
    js("void sendPrompt({fromSendButton:true})")
    wait("!pinDeck.pending")
    assert js("updateStored(false)")=="other-window"
    assert js("!delivered.length&&!__img.uploads.length")


def test_paste_migration_rejects_changed_launch(cockpit):
    js,wait,client=setup_paste(cockpit)
    js("currentAgents[0].transcript_path='paste-record.jsonl'")
    switch_mail(js,wait,None)
    annotate(js,wait,client)
    js("currentAgents[0].session_action_revision='different'")
    switch_mail(js,wait,33)
    assert js("!!pinWindow().draft&&!pinDeck.reader.hasReference&&!promptFiles.entries.length")
    js("delete currentAgents[0].session_action_revision;pinDeck.refresh()")
    wait("!pinWindow().draft&&pinDeck.reader.hasReference&&promptFiles.entries.length===1")


def test_only_marked_thumbnail_changes(cockpit):
    js,wait,client=setup_paste(cockpit)
    js("""window.revoked=[];window.confirms=0;
        const revoke=URL.revokeObjectURL.bind(URL);
        URL.revokeObjectURL=url=>{revoked.push(url);revoke(url)};
        window.confirm=()=>{confirms++;return false};
        window.thumb=i=>document.querySelectorAll('#promptFiles img')[i];
        pasteShot();window.original=thumb(0).src""")
    annotate(js,wait,client)
    wait("thumb(1).naturalWidth===144")
    assert js("""(()=>{
        const c=document.createElement('canvas'),g=c.getContext('2d');
        c.width=144;c.height=108;g.drawImage(thumb(1),0,0);
        return g.getImageData(29,40,1,1).data[0]>230&&thumb(0).src===original&&
          thumb(1).src!==promptFiles.entries[1].preview;
    })()""")
    js("""window.marked=thumb(1).src;
        document.querySelector('#promptFiles .prompt-file-remove').click()""")
    assert js("confirms===0&&thumb(0).src===marked&&revoked.includes(original)")
    js("document.querySelector('#promptFiles .prompt-file-remove').click()")
    assert js("confirms===1&&thumb(0).src===marked")
    js("pasteShot();void sendPrompt({fromSendButton:true})")
    wait("!pinDeck.pending&&!promptBusy")
    assert js("delivered.length===1&&__img.uploads.length===3&&revoked.includes(marked)")


def test_last_mark_restores_original_thumbnail(cockpit):
    js,wait,client=setup_paste(cockpit)
    annotate(js,wait,client)
    wait("document.querySelector('#promptFiles img')?.naturalWidth===144")
    js("""window.previous=document.querySelector('#promptFiles img').src;
          pinDeck.reader.removeNote(0)""")
    wait("document.querySelector('#promptFiles img')?.naturalWidth===400")
    assert js("document.querySelector('#promptFiles img').src===promptFiles.entries[0].preview")
    assert js("fetch(previous).then(()=>false,()=>true)")


def test_large_paste_pen_thumbnail(cockpit):
    js,wait,client=setup_paste(cockpit)
    size=js("""(async()=>{
        const canvas=document.createElement('canvas'),g=canvas.getContext('2d');
        canvas.width=3200;canvas.height=1800;
        const data=g.createImageData(3200,1800),pixels=new Uint32Array(data.data.buffer);
        let seed=17;
        for(let i=0;i<pixels.length;i++){
          seed=(Math.imul(1664525,seed)+1013904223)>>>0;
          pixels[i]=0xff000000|(seed>>>8);
        }
        g.putImageData(data,0,0);
        const blob=await new Promise(r=>canvas.toBlob(r,'image/jpeg',.85));
        const shot=new File([blob],'large.jpg',{type:'image/jpeg'});
        window.started=performance.now();promptFiles.add([shot]);
        document.querySelector('#promptFiles img').click();
        return shot.size;
    })()""")
    assert size>2_000_000
    wait("panel('.conversation-preview-image')?.naturalWidth===3200")
    preview=js("performance.now()-started")
    js("panel('.conversation-preview-add-image-note').click()")
    wait("!!panel('[data-image-edit]')")
    take(js,wait)
    x,y,w,h=js("(()=>{const r=panel('img').getBoundingClientRect();return [r.x,r.y,r.width,r.height]})()")
    js("started=performance.now()")
    _drag(client,x+w*.2,y+h*.2,x+w*.5,y+h*.6)
    js("panel('.conversation-preview-close').click()")
    wait("document.querySelector('#promptFiles img')?.naturalWidth===144")
    pen=js("performance.now()-started")
    print(f'RETINA {size} bytes, preview {preview:.1f} ms, pen {pen:.1f} ms')
    assert js("pinDeck.reader.notes.length===1&&panel('img')===null")


def test_thumbnail_composition_failure(cockpit):
    js,wait,client=setup_paste(cockpit)
    js("""const toBlob=HTMLCanvasElement.prototype.toBlob;
      window.miniatures=0;
      HTMLCanvasElement.prototype.toBlob=function(done,...args){
        if(this.width===144){miniatures++;done(null);return;}
        return toBlob.call(this,done,...args);
      };void 0""")
    annotate(js,wait,client)
    wait("miniatures===1")
    assert js("""document.querySelector('#promptFiles img').src===promptFiles.entries[0].preview&&
      pinDeck.reader.hasReference""")
