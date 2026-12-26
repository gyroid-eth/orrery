"""Desktop pin uploads through native records and the actual Reader."""
import base64
import json
from pathlib import Path
import subprocess

import pytest

from conversation_history import open_reader
from conversation_preview import ReferenceStore, attachment_trailer
from mobile_image import save_image
from test_conversation_antigravity import log, step
from test_conversation_input_images import codex, png
from test_conversation_providers import claude, dsh, line, make_db, page, row
from test_conversation_review_regressions import cockpit
from test_pin_card import staged, draw
from test_conversation_image_region_browser import _drag


def upload(root):
    return Path(save_image(root, base64.b64encode(png()).decode()))


def pins(paths):
    script = """
      require('./conversation_document_quote.js');
      const q=OrreryDocumentQuote;
      const notes=JSON.parse(process.argv[1]).map((path,i)=>{
        const cropRef="[image: '"+path+"']";
        const area=q.formatImageAreaNote({x0:i,y0:0,x1:i+1,y1:1,width:640,height:400,
          sha256:'a'.repeat(64),cropRef,cropLabel:path.split('/').pop()});
        return {...area,path:'boat.png',cropRef,comment:'確認'+i};
      });
      const {body,markers}=q.formatPins({notes,summary:'全体'});
      console.log(JSON.stringify([body,[body,...markers].join(' ')]));
    """
    return json.loads(subprocess.check_output(['node','-e',script,json.dumps(paths)],
                                              cwd=Path(__file__).resolve().parents[1]))


@pytest.mark.parametrize('program',['claude-code','codex','antigravity-cli','dsh','hermes'])
def test_pin_record(tmp_path,log,program):
    root=tmp_path.resolve()
    paths=[upload(root),upload(root)]
    relative=['./'+str(p.relative_to(root)) for p in paths]
    caption,sent=pins(relative)
    path=root/'history.jsonl'
    binding=row(path,program)
    if program=='claude-code':
        path.write_bytes(line(claude('user',sent,cwd=str(root))))
    elif program=='codex':
        path.write_bytes(line(dict(type='session_meta',payload=dict(cwd=str(root))))+
                         line(codex([dict(type='input_text',text=sent)])))
    elif program=='antigravity-cli':
        path,binding=log
        path.write_bytes(line(step(0,'USER_INPUT','USER_EXPLICIT',f'<USER_REQUEST>\n{sent}\n</USER_REQUEST>')))
    elif program=='dsh':
        path.write_bytes(line(dict(type='session',version=4,id='fixture-session',cwd=str(root)))+
                         line(dsh('user/message',dict(source=dict(kind='user'),content=[dict(type='text',text=sent)]))))
    else:
        path=root/'state.db'
        binding=row(path,program)
        db=make_db(path)
        db.execute("UPDATE sessions SET cwd=? WHERE id='fixture-session'",(str(root),))
        db.execute("INSERT INTO messages(session_id,role,content,timestamp) VALUES('fixture-session','user',?,1)",(sent,))
        db.commit()
        db.close()
    store=ReferenceStore()
    if program=='antigravity-cli':
        for rel,p in zip(relative,paths):
            store.remember_upload(binding['name'],rel,p)
    events=page(binding)['events']
    with open_reader(binding) as reader:
        store.decorate_all(binding,reader,events)
    event,=events
    assert event['input_display_text']==caption and event['input_images']
    assert len(event['references'])==2
    for ref,path in zip(event['references'],paths):
        assert store.refs[ref['id']]['attachment']['path']==str(path)
        assert ref['input_image'] and store.read(ref['id'],binding,thumbnail=True)['kind']=='image'


def test_scope_and_limit(tmp_path):
    root=tmp_path.resolve()
    other=root/'other'
    other.mkdir()
    path=upload(root)
    rel='./'+str(path.relative_to(root))
    absolute=upload(root)
    caption,text=pins([rel,str(absolute)])
    body,refs=attachment_trailer(text,root)
    assert body==caption and [r['path'] for r in refs]==[str(path),str(absolute)]
    _,single=pins([rel])
    assert not attachment_trailer(single,other)[1]
    assert attachment_trailer(single,other,{rel[2:]:path})[1][0]['path']==str(path)
    for bad in ['../'+rel, './other/../'+rel, '@'+rel, str(path)]:
        assert not attachment_trailer(single.replace(rel,bad),other)[1]
    markers=[rel]+['./'+str(upload(root).relative_to(root)) for _ in range(8)]
    _,eight=pins(markers[:8])
    assert len(attachment_trailer(eight,root)[1])==8
    _,many=pins(markers)
    assert not attachment_trailer(many,root)[1]
    assert not attachment_trailer(single.replace('[image:', '[file:'),root)[1]
    assert not attachment_trailer(single.replace(rel,'./other/../'+rel),root)[1]
    assert not attachment_trailer(single.replace(rel,'@'+rel),root)[1]
    path.unlink()
    path.symlink_to(absolute)
    assert not attachment_trailer(single,root)[1]


def test_changed_workspace_upload_is_agent_bound(tmp_path):
    root=tmp_path.resolve()
    other=root/'other'
    other.mkdir()
    saved=upload(root)
    rel='./'+str(saved.relative_to(root))
    _,sent=pins([rel])
    path=root/'history.jsonl'
    path.write_bytes(line(claude('user',sent,cwd=str(other))))
    binding=row(path,'claude-code')
    store=ReferenceStore()
    for agent,expected in [('Other',False),(binding['name'],True)]:
        store.remember_upload(agent,rel,saved)
        events=page(binding)['events']
        with open_reader(binding) as reader:
            store.decorate_all(binding,reader,events)
        assert bool(events[0].get('references'))==expected


def test_pin_pending_to_record(staged,tmp_path):
    js,wait,client=staged
    root=tmp_path.resolve()
    paths=['./'+str(upload(root).relative_to(root)) for _ in range(2)]
    js("""(()=>{
      const prior=window.fetch, paths="""+json.dumps(paths)+""";
      window.fetch=(url,opts)=>String(url).endsWith('/telemetry/prompt-attachment')
        ?Promise.resolve(Response.json({ok:true,path:paths.shift()})):prior(url,opts);
    })()""")
    draw(staged)
    client.call('Input.insertText',text='左')
    js("document.activeElement.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true}))")
    x,y,w,h=js("(()=>{const r=document.querySelector('.conversation-preview-image').getBoundingClientRect();return [r.x,r.y,r.width,r.height]})()")
    _drag(client,x+w*.62,y+h*.65,x+w*.82,y+h*.85)
    wait("document.querySelectorAll('.pin-card .pin-number').length===2")
    client.call('Input.insertText',text='右')
    js("document.querySelector('.conversation-preview-close').click()")
    js.press()
    wait("packets.some(p=>p.type==='submit-prompt')")
    wait("[...document.querySelectorAll('.conversation-submission .sent-crop img')].filter(i=>i.naturalWidth).length===2")
    text=js("packets.find(p=>p.type==='submit-prompt').data")
    path=root/'history.jsonl'
    path.write_bytes(line(claude('user',text,cwd=str(root))))
    binding=row(path,'claude-code')
    store=ReferenceStore()
    events=page(binding)['events']
    with open_reader(binding) as reader:
        store.decorate_all(binding,reader,events)
    record,=events
    refs=[ref['id'] for ref in record['references']]
    images={ref:store.read(ref,binding,thumbnail=True) for ref in refs}
    js("""(()=>{
      const record="""+json.dumps(record)+""",images="""+json.dumps(images)+""";
      record.ts=new Date().toISOString();
      const source=OrreryConversationSource.Source.prototype;
      source.read=async()=>({mode:'cursor',after:'sent',events:[record]});
      source.reference=async id=>images[id]||__imgPayload;
      conversationView.refresh();
    })()""")
    wait("!document.querySelector('.conversation-submission')&&[...document.querySelectorAll('button.sent-crop img.conversation-inline-thumbnail:not([hidden])')].filter(i=>i.naturalWidth).length===2")
    assert js("[...document.querySelectorAll('button.sent-crop')].map(b=>b.dataset.refId)")==refs
