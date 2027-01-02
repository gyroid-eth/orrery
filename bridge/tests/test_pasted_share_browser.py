"""Exercise the desktop half of the paste wire with a second device's events."""
import pytest

from test_conversation_review_regressions import cockpit
from test_pasted_image import setup_paste, annotate, reload_page


def setup(cockpit,peer=False):
    js,wait,client=setup_paste(cockpit,peer)
    js("""window.ops=[];window.tickets=[];
    const real=window.fetch;
    window.fetch=async(url,opts)=>{
      const b=String(url).includes('/conversation/')&&opts?.body?JSON.parse(opts.body):{};
      if(!b.target?.pasted&&!b.room)return real(url,opts);
      ops.push(b);
      const ok=obj=>Response.json({ok:true,...obj});
      switch(b.action){
        case 'join':if(window.failJoin)return Response.json({ok:false,error:'unavailable'},{status:503});if(window.legacy)return Response.json({ok:false},{status:400});return ok({pasted:1,room:'a'.repeat(64),seq:0,items:window.snapshotItems||[]});
        case 'wait':return new Promise(resolve=>window.emit=event=>resolve(ok({events:[JSON.stringify(event)]})));
        case 'put':
          if(window.loseReply)throw Error('Disconnected');
          if(window.delay)await new Promise(r=>window.resumePut=r);
          window.item={id:b.id,rev:1,sha256:b.sha256,bytes:atob(b.data).length,mime:b.mime,
            width:400,height:300,state:'ready',notes:[],expires:2000000000};
          return ok({item});
        case 'get':if(window.gone)return Response.json({ok:false,error:'removed'},{status:410});return ok({item,data:__imgPayload.data});
        case 'push':if(window.offline)return Response.json({ok:false,error:'unavailable'},{status:503});Object.assign(item,b.delta,{rev:b.delta.rev+1});return ok({item});
        case 'remove':if(window.newEdit)return Response.json({ok:false,error:'version_conflict'},{status:409});return ok({});
        case 'claim':return ok({taken:'f'.repeat(48)});
        default:return ok({});
      }
    };
    requestComposerInput=async(t,r)=>{tickets.push(r.inkTicket);return {status:'accepted'}};void 0""")
    if not peer:
        js("""Object.assign(currentAgents[0],{mail_instance_id:'a'.repeat(32),history_binding:'bound'});
          pinDeck.refresh()""")
        wait("typeof window.emit==='function'")
    return js,wait,client


def test_zero_stroke_waits_for_registration(cockpit):
    js,wait,_=setup(cockpit)
    js("window.delay=true;pasteShot();void sendPrompt({fromSendButton:true})")
    wait("!!window.resumePut")
    assert js("tickets.length===0")
    js("resumePut()")
    wait("!promptBusy")
    assert js("tickets")==['f'*48],js("[ops.map(b=>b.action),toastEl.textContent]")
    assert js("ops.find(b=>b.action==='claim').pastes[0].rev===1")


def test_share_comment_and_release(cockpit):
    js,wait,client=setup(cockpit)
    annotate(js,wait,client)
    wait("window.item?.notes[0]?.comment==='Check contrast'")
    assert js("!JSON.stringify(ops).includes('shot.png')")
    js("void sendPrompt({fromSendButton:true})")
    wait("!promptBusy&&!pinDeck.pending")
    assert js("tickets")==['f'*48],js("[ops.map(b=>b.action),toastEl.textContent]")
    assert js("ops.filter(b=>b.action==='claim').length===1")


@pytest.mark.parametrize('box,expected,size', [
    ([500,600,3000,4000], '20,18,120,120', (100,102)),
    ([5000,5000,5001,5001], '136,86,264,214', (128,128)),
    ([9999,0,10000,1], '272,0,400,128', (128,128)),
])
def test_pasted_pixels(cockpit, box, expected, size):
    import base64
    import io
    import json
    from PIL import Image
    js,wait,_=setup(cockpit)
    js("""void (async()=>{
        const bytes=Uint8Array.from(atob(__imgPayload.data),c=>c.charCodeAt(0));
        window.item={id:'b'.repeat(48),rev:2,bytes:bytes.length,sha256:await OrreryPastedImage.digest(bytes),
          mime:'image/png',width:400,height:300,state:'ready',expires:2000000000,
          notes:[{id:'c'.repeat(48),comment:'Tablet',box:BOX,lines:[]}]};
        emit(['paste',1,'set',item])})()""".replace('BOX',json.dumps(box)))
    wait("pinDeck.reader.notes[0]?.comment==='Tablet'")
    js("""requestComposerInput=async(t,r)=>{delivered.push(r.data);return {status:'accepted'}};
          void sendPrompt({fromSendButton:true})""")
    wait("delivered.length===1")
    wire=js("delivered[0]")
    assert 'Note 1: File: "Image 1"' in wire, wire
    sizes=[Image.open(io.BytesIO(base64.b64decode(d))).size for d in js("__img.uploads.map(x=>x.data)")]
    assert size in sizes, (sizes,wire)
    assert 'pixels x0,y0,x1,y1='+expected+' of 400x300' in wire and '; crop: ' in wire, wire
    assert ('point x,y=' in wire) == (box[2]-box[0] == 1)


def test_receive_and_stop(cockpit):
    js,wait,_=setup(cockpit)
    js("""void (async()=>{
        const bytes=Uint8Array.from(atob(__imgPayload.data),c=>c.charCodeAt(0));
        window.item={id:'b'.repeat(48),rev:2,bytes:bytes.length,sha256:await OrreryPastedImage.digest(bytes),
          mime:'image/png',width:400,height:300,state:'ready',expires:2000000000,
          notes:[{id:'c'.repeat(48),comment:'Tablet',box:[500,600,3000,4000],lines:[]}]};
        emit(['paste',1,'set',item])})()""")
    wait("pinDeck.reader.notes[0]?.comment==='Tablet'")
    wait("document.querySelector('#promptFiles img')?.src!==promptFiles.entries[0].preview")
    js("emit(['paste',2,'drop',{id:item.id,rev:3,reason:'removed'}])")
    wait("!promptFiles.entries.length&&!pinDeck.reader.hasReference")
    js("""Object.defineProperty(document,'hidden',{value:true});document.dispatchEvent(new Event('visibilitychange'))""")
    wait("ops.at(-1).action==='leave'")
    js("document.dispatchEvent(new Event('oc:agents'));pinDeck.refresh()")
    assert js("ops.map(x=>x.action)")==['join','wait','get','wait','wait','leave']


def test_peer_private(cockpit):
    js,wait,_=setup(cockpit,True)
    js("pasteShot()")
    assert js("document.querySelector('#promptFiles .paste-status').textContent")=='This device only · remote conversation'
    assert js("document.querySelector('#promptFiles img').ariaLabel.includes('remote conversation')&&!ops.length")


def test_remove_during_put(cockpit):
    js,wait,_=setup(cockpit)
    js("window.delay=true;pasteShot()")
    wait("!!window.resumePut")
    js("document.querySelector('#promptFiles .prompt-file-remove').click()")
    wait("!promptFiles.entries.length")
    assert js("ops.at(-1).action==='remove'&&ops.at(-1).rev===0&&!ops.at(-1).confirmed")
    js("resumePut()")
    wait("!!window.item")
    assert js("!promptFiles.entries.length&&!tickets.length")


def test_drawing_changed_during_confirmation(cockpit):
    js,wait,client=setup(cockpit)
    annotate(js,wait,client,pen=True)
    wait("!!window.item?.notes[0]?.lines.length")
    js("""window.confirm=()=>{window.newEdit=true;return true};
        document.querySelector('#promptFiles .prompt-file-remove').click()""")
    wait("ops.some(x=>x.action==='remove')")
    assert js("ops.at(-1).confirmed&&ops.at(-1).rev===item.rev&&pinDeck.reader.hasReference&&promptFiles.entries.length===1")


def test_legacy_and_hidden_tab(cockpit):
    js,wait,_=setup(cockpit)
    js("""Object.defineProperty(document,'hidden',{value:true,configurable:true});OrreryPasteShare.refresh();window.legacy=true;pasteShot()""")
    assert js("ops.at(-1).action==='leave'&&!ops.some(o=>o.action==='put')")
    js("delete document.hidden;OrreryPasteShare.refresh();pasteShot()")
    wait("document.querySelector('#promptFiles li:last-child .paste-status')?.textContent.includes('update required')")
    assert js("!ops.some(o=>o.action==='put')")


def test_unmarked_original_stays_with_its_launch(cockpit):
    js,wait,_=setup(cockpit)
    js("pasteShot()")
    wait("!!window.item")
    js("currentAgents[0].session_action_revision='next';pinDeck.refresh()")
    wait("!promptFiles.entries.length&&ops.filter(b=>b.action==='join').length===2")
    js("window.snapshotItems=[item];delete currentAgents[0].session_action_revision;pinDeck.refresh()")
    wait("promptFiles.entries[0]?.pasteId===item.id&&ops.filter(b=>b.action==='join').length===3")
    assert js("ops.filter(b=>b.action==='put').length===1&&!tickets.length")


def test_unsynced_reload(cockpit):
    js,wait,client=setup(cockpit)
    js("window.offline=true")
    annotate(js,wait,client)
    wait("ops.some(o=>o.action==='push')")
    js("currentAgents[0].mail_agent_id=34;pinDeck.refresh()")
    wait("!pinDeck.restoring&&!promptFiles.entries.length")
    client.call("Page.removeScriptToEvaluateOnNewDocument",identifier=js.storage_bootstrap)
    reload_page(client,"typeof pinIdentity==='function'&&!window.__img")
    js("clearTimeout(reconnectTimer);scheduleReconnect=()=>{};window.gone=true")
    js,wait,_=setup(cockpit)
    assert js("pinDeck.reader.notes[0]?.comment==='Check contrast'&&promptFiles.entries.length===1"),js("ops.map(o=>o.action)")
    js("emit(['paste',1,'drop',{id:promptFiles.entries[0].pasteId,rev:2,reason:'sent'}])")
    wait("ops.filter(o=>o.action==='wait').length===2")
    assert js("pinDeck.reader.notes[0]?.comment==='Check contrast'&&promptFiles.entries.length===1")


@pytest.mark.parametrize('pin', [False,True])
def test_local_ink_receipt(cockpit,pin):
    import base64
    import io
    from PIL import Image
    js,wait,client=setup(cockpit)
    annotate(js,wait,client,pen=True)
    wait("!!window.item?.notes[0]?.lines.length")
    if pin:
        js("""const a=OrreryImageRegionNote.inkFor(pinDeck.reader.notes[0].imageRegionProof).ink.items[0];
              a.point=[380,285];a.note='Badge';OrreryPasteShare.edited()""")
        wait("item.notes.some(n=>n.comment==='Badge')")
    js("""requestComposerInput=async(t,r)=>{delivered.push(r.data);return {status:'accepted'}};
          void sendPrompt({fromSendButton:true})""")
    wait("delivered.length===1")
    wire=js("delivered[0]")
    assert 'Read the handwritten marks and numbered comments.' in wire
    assert 'Annotated page 1 · ' in wire and 'Note 1: File: "Image 1"' in wire
    sizes=[Image.open(io.BytesIO(base64.b64decode(d))).size for d in js("__img.uploads.map(x=>x.data)")]
    assert sizes.count((400,300))==2
    if pin:
        assert 'point x,y=200,150' in wire and '#1 Badge' in wire and (128,128) in sizes
    else:
        assert len(sizes)==2


def test_loop(cockpit):
    js,wait,client=setup(cockpit)
    annotate(js,wait,client,pen=True)
    wait("!!window.item?.notes[0]?.lines.length")
    js("""const a=OrreryImageRegionNote.inkFor(pinDeck.reader.notes[0].imageRegionProof).ink.items[0];
        a.point=[100,150];a.note='Badge';OrreryPasteShare.edited()""")
    wait("item.notes.some(n=>n.comment==='Badge')")
    assert js("item.notes.length===2&&item.notes[1].lines[0][0]!==item.notes[0].id")
    js("""item={...item,id:'d'.repeat(48)};emit(['paste',1,'set',item])""")
    wait("promptFiles.entries.length===2&&pinDeck.reader.notes.length===3")
    assert js("""pinDeck.reader.notes[1].comment==='Badge'&&
      OrreryImageRegionNote.inkFor(pinDeck.reader.notes[2].imageRegionProof).ink.items[0].line.length>0""")
    wait("document.querySelector('#promptFiles li:last-child img').src!==promptFiles.entries[1].preview")


def test_join_outage(cockpit):
    js,wait,_=setup(cockpit)
    js("""Object.defineProperty(document,'hidden',{value:true,configurable:true});OrreryPasteShare.refresh();
        delete document.hidden;window.failJoin=true;OrreryPasteShare.refresh();pasteShot()""")
    wait("!!document.querySelector('#promptFiles .paste-status')")
    js("document.querySelector('#promptFiles .prompt-file-remove').click()")
    assert js("!promptFiles.entries.length")
    js("pasteShot();void sendPrompt({fromSendButton:true})")
    wait("tickets.length===1&&!promptBusy")
    assert js("!tickets[0]&&!ops.some(o=>o.action==='put')")
    js("pasteShot();window.failJoin=false")
    wait("!!window.item")
    assert js("ops.filter(b=>b.action==='put').length===1")


def test_lost_put_response_does_not_register_again(cockpit):
    js,wait,_=setup(cockpit)
    js("window.loseReply=true;pasteShot()")
    wait("document.querySelector('#promptFiles .paste-status')?.textContent.includes('Draft kept')")
    js("""Object.defineProperty(document,'hidden',{value:true,configurable:true});OrreryPasteShare.refresh();
          delete document.hidden;window.loseReply=false;OrreryPasteShare.refresh()""")
    wait("ops.filter(o=>o.action==='wait').length===2")
    js("void sendPrompt({fromSendButton:true})")
    wait("!promptBusy")
    assert js("ops.filter(o=>o.action==='put').length===1&&!tickets.length&&promptFiles.entries.length===1")


@pytest.mark.parametrize('local', [True, False])
def test_set_reuses_verified_original(cockpit, local):
    js,wait,_=setup(cockpit)
    if local:
        js("pasteShot()")
        wait("!!window.item")
    else:
        js("""void (async()=>{
          const bytes=Uint8Array.from(atob(__imgPayload.data),c=>c.charCodeAt(0));
          window.item={id:'a'.repeat(48),rev:1,bytes:bytes.length,sha256:await OrreryPastedImage.digest(bytes),
            mime:'image/png',width:400,height:300,state:'ready',expires:2000000000,notes:[]};
        })()""")
        wait("!!window.item")
    js("""window.decodes=0;
        const decode=OrreryPastedImage.decode;
        OrreryPastedImage.decode=(...args)=>{decodes++;return decode(...args)};
        window.updatePaste=n=>{
          const raw=btoa(String.fromCharCode(...new Uint8Array(new Float32Array([10,20,100+n,100]).buffer)));
          const line=[n.toString(16).padStart(48,'0'),1,{type:0,w:3,color:'#ffaabb',alpha:100},raw];
          item.notes=[{id:'b'.repeat(48),box:[0,0,10000,10000],comment:'Tablet '+n,
            lines:[...(item.notes[0]?.lines||[]),line]}];
          item.rev++;
          emit(['paste',n,'set',item]);
        };void 0""")
    for n in range(1,13):
        js(f"updatePaste({n})")
        wait(f"pinDeck.reader.notes[0]?.comment==='Tablet {n}'&&ops.filter(o=>o.action==='wait').length==={n+1}")
    assert js("OrreryImageRegionNote.inkFor(pinDeck.reader.notes[0].imageRegionProof).ink.items.length")==12
    assert js("ops.filter(o=>o.action==='get').length")==int(not local)
    assert js("decodes")==1
    # The same ID cannot authorize changed dimensions or a replacement file.
    if local:
        js("item.width++;updatePaste(13)")
    else:
        js("""const e=promptFiles.entries[0];
            e.file=new File([new Uint8Array(e.file.size)],e.name,{type:e.file.type});
            updatePaste(13)""")
    wait("ops.filter(o=>o.action==='join').length===2")
    assert js("pinDeck.reader.notes[0].comment==='Tablet 12'")
    assert js("decodes")== (1 if local else 2)
