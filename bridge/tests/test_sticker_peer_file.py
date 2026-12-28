"""The file of a sticker from another computer, on the real cockpit page."""
import base64
import hashlib
import json
import os
from pathlib import Path

from test_conversation_review_regressions import cockpit, open_agents_fixture  # noqa: F401

ORIGIN = 'lab-instance'
LEDGER = hashlib.sha256(ORIGIN.encode()).hexdigest()[:32]
REQUEST = {'peerSender': 'Example@Lab', 'attachment': json.dumps(
    {'key': {'origin_instance': ORIGIN, 'sender_id': 7, 'request_id': 'one'}, 'revision': 9007199254740993},
    separators=(',', ':'))}
PNG = 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=='


def test_the_relay_offers_one_sticker_and_no_answer():
    import orrery_backend as backend
    assert 'view/stickers' in backend.PEER_RELAY_GET_TAILS
    assert not any('sticker' in tail for tail in backend.PEER_RELAY_POST_TAILS)


def test_a_peer_stickers_file(cockpit):  # noqa: F811
    js, wait = open_agents_fixture(cockpit, {'Example': 'codex'})
    js("""window.reads=[];window.windowEvents=[];
      window.__TAURI__={window:{getCurrentWindow:()=>({unminimize(){},show:()=>windowEvents.push('show'),setFocus(){}})}};
      window.row={origin_instance:%s,revision:1,name:'Example',file:{label:'plan.md',ref:'3'.repeat(32)}};
      window.list=()=>Response.json({items:[row]});
      window.preview=()=>Response.json({ok:true,kind:'text',mime:'text/plain',label:'plan.md',text:'# Next step'});
      const real=window.fetch;
      window.fetch=async(url,...rest)=>{
        if(!String(url).startsWith('/telemetry/peer-relay/lab/'))return real(url,...rest);
        reads.push(url);return url.includes('/view/stickers?')?list():preview();
      };
      window.ask=async open=>{reads.length=0;return peerStickerFile({...%s,open});};
    """ % (json.dumps(LEDGER), json.dumps(REQUEST)))

    def ask(open_, setup=''):
        return js('(async()=>{%s;return ask(%s)})()' % (setup, json.dumps(open_)))

    # The card opens: the name alone. No precision is lost in the number.
    assert ask(False) == {'status': 'here', 'name': 'plan.md'}
    assert js('reads') == ['/telemetry/peer-relay/lab/view/stickers?before=9007199254740994']
    # A note of a vault here comes with its path here. Without one the name still shows, with no null for the Mac helper.
    js("window.named=[];window.place='/here/Vault/plan.md';window.OrreryVaultNotes={named:async note=>{named.push(note);return place;}}")
    assert ask(False, "row.file.note='Vault/plan.md'") == {'status': 'here', 'name': 'plan.md', 'note': '/here/Vault/plan.md'}
    assert js('named') == ['Vault/plan.md']
    assert ask(False, 'place=null') == ask(False, 'delete row.file.note') == {'status': 'here', 'name': 'plan.md'}
    # A press: the content, as a document, in front.
    assert ask(True) == {'status': 'opened'}
    assert js('reads.length') == 2 and js('reads[1]').endswith('?name=Example&ref=' + '3' * 32)
    assert js("document.querySelector('.mail-file-panel .conversation-preview-markdown h1')?.textContent") == 'Next step'
    assert js("document.querySelector('.mail-file-panel .conversation-preview-title')?.textContent") == 'plan.md'
    assert js("!document.querySelector('.mail-file-panel .conversation-preview-notice').textContent") is True
    assert js("!document.querySelector('.mail-file-panel .conversation-reveal')") is True
    assert js('windowEvents') == ['show']
    ask(True, "const whole=preview;preview=()=>whole().json().then(data=>Response.json({...data,truncated:true}))")
    assert js("document.querySelector('.mail-file-panel .conversation-preview-notice').textContent") == 'Showing the start of the file.'
    # A picture replaces it.
    assert ask(True, "row.file.label='chart.png';preview=()=>Response.json({ok:true,kind:'image',width:1,height:1,data:%s})"
               % json.dumps(PNG)) == {'status': 'opened'}
    wait("document.querySelector('.mail-file-panel .conversation-preview-image')?.naturalWidth===1")
    for kind in ("kind:'pdf'", "kind:'archive',media_ref:'4'.repeat(32)"):
        assert ask(True, "preview=()=>Response.json({ok:true,%s})" % kind) == {
            'status': 'failed', 'reason': 'Can’t preview this file type'}
    if SHOT := os.environ.get('SHOT'):
        ask(True, "row.file.label='plan.md';preview=()=>Response.json({ok:true,kind:'text',label:'plan.md',text:'# Next step\\n\\n- One\\n- Two'})")
        Path(SHOT, 'peer-file.png').write_bytes(base64.b64decode(cockpit[2].call('Page.captureScreenshot')['data']))

    # Two presses: the file of the last one stays, also when the first is slower to arrive.
    assert js("""(async()=>{
      const file=text=>Response.json({ok:true,kind:'text',label:text,text:'# '+text});
      let slow;row.file.label='slow.md';preview=()=>new Promise(done=>slow=()=>done(file('Slow')));
      const first=ask(true);while(!slow)await new Promise(done=>setTimeout(done,5));
      row.file.label='last.md';preview=()=>file('Last');
      const last=await ask(true);windowEvents.length=0;slow();
      return [last.status,(await first).status,windowEvents,
        document.querySelector('.mail-file-panel .conversation-preview-markdown h1').textContent,
        document.querySelector('.mail-file-panel .conversation-preview-title').textContent];
    })()""") == ['opened', 'opened', [], 'Last', 'last.md']
    # A failure of this page does not blame the other computer.
    assert js("""(async()=>{
      preview=()=>Response.json({ok:true,kind:'text',label:'plan.md',text:'Plan'});
      const real=loadCockpitMarkdown;loadCockpitMarkdown=async()=>{throw Error('fixture')};
      try{return await ask(true);}finally{loadCockpitMarkdown=real;}
    })()""") == {'status': 'failed', 'reason': 'Couldn’t open the file'}
    assert ask(True, "preview=()=>{throw new TypeError('offline')}") == {'status': 'failed', 'reason': 'Computer offline'}

    for code, reason in [('preview_not_found', 'File not found'), ('preview_too_large', 'File too large'),
                         ('preview_not_text', 'Can’t preview this file type'),
                         ('preview_expired', 'No longer available'), ('other', 'Couldn’t open the file')]:
        assert ask(True, "preview=()=>Response.json({ok:false,error:%s})" % json.dumps(code)) == {
            'status': 'failed', 'reason': reason}
    # Answered, without a file, of another agent or of another ledger: no button, and a late press says so.
    for change in ("list=()=>Response.json({items:[]})", "list=()=>Response.json({items:[{...row,file:null}]})",
                   "list=()=>Response.json({items:[{...row,name:'Other'}]})",
                   "list=()=>Response.json({items:[{...row,origin_instance:'0'.repeat(32)}]})"):
        assert ask(False, change)['status'] == 'none'
        assert ask(True) == {'status': 'failed', 'reason': 'No longer available'}
        assert js('reads.length') == 1
    for code, status, reason in [('peer_relay_unavailable', 503, 'Computer offline'),
                                 ('mobile_relay_unavailable', 503, 'Phone access is off there')]:
        assert ask(False, "list=()=>Response.json({ok:false,error:%s},{status:%d})" % (json.dumps(code), status)) == {
            'status': 'offline'}
        assert ask(True) == {'status': 'failed', 'reason': reason}
    # An older dashboard, or a computer joined as Mail only.
    for code in ('request_denied', 'mail_only', 'not_found'):
        assert ask(False, "list=()=>Response.json({ok:false,error:%s},{status:403})" % json.dumps(code))['status'] == 'none'
    assert ask(False, "list=()=>{throw new TypeError('offline')}") == {'status': 'offline'}


def test_a_peer_stickers_pdf_and_video(cockpit):  # noqa: F811
    js, wait = open_agents_fixture(cockpit, {'Example': 'codex'})
    js("""window.reads=[];window.row={origin_instance:%s,revision:1,name:'Example',file:{label:'report.pdf',ref:'3'.repeat(32)}};
      window.preview=(kind,mime,label)=>Response.json({ok:true,kind,mime,label,media_ref:'4'.repeat(32)});
      window.byte=(mime,size)=>new Response('%%',{status:206,headers:{'Content-Type':mime,'Content-Range':'bytes 0-0/'+size}});
      window.refuse=(error,status)=>Response.json({ok:false,error},{status});
      const real=window.fetch;
      window.fetch=async(url,options)=>{
        if(!String(url).startsWith('/telemetry/peer-relay/lab/'))return real(url,options);
        reads.push([url,options?.method||'GET',options?.headers?.Range||null]);
        return url.includes('/view/stickers?')?Response.json({items:[row]}):url.includes('/preview?')?file():media();
      };
      window.ask=()=>{reads.length=0;return peerStickerFile({...%s,open:true});};
      window.shown=q=>document.querySelector('.mail-file-panel '+q);
    """ % (json.dumps(LEDGER), json.dumps(REQUEST)))

    def ask(setup):
        return js('(async()=>{%s;return ask()})()' % setup)

    url = '/telemetry/peer-relay/lab/view/conversation/document-media?name=Example&ref=' + '4' * 32
    for kind, mime, label, element in [('pdf', 'application/pdf', 'report.pdf', 'iframe.conversation-markdown-pdf'),
                                       ('video', 'video/mp4', 'clip.mp4', 'video'),
                                       ('video', 'video/quicktime', 'clip.mov', 'video'),
                                       ('video', 'video/webm', 'clip.webm', 'video')]:
        kind, mime, label = json.dumps(kind), json.dumps(mime), json.dumps(label)
        assert ask('row.file.label=%s;file=()=>preview(%s,%s,%s);media=()=>byte(%s,16*1024*1024)'
                   % (label, kind, mime, label, mime)) == {'status': 'opened'}
        assert js("shown(%s).getAttribute('src')" % json.dumps(element)) == url + ('#t=0.001' if element == 'video' else '')
        assert js("shown('.conversation-preview-title').textContent") == json.loads(label)
        # The sticker asks for one byte. The rest is read only by the viewer.
        assert js('reads.slice(2)') == [[url, 'GET', 'bytes=0-0']]
    assert ask("file=()=>preview('video','video/webm','clip.webm');media=()=>byte('video/webm',512*1024*1024)") == {'status': 'opened'}
    assert ask("media=()=>byte('video/webm',512*1024*1024+1)") == {'status': 'failed', 'reason': 'File too large'}
    # A PDF has the full screen that a PDF of this computer has.
    assert ask("row.file.label='report.pdf';file=()=>preview('pdf','application/pdf','report.pdf');media=()=>byte('application/pdf',9)") == {
        'status': 'opened'}
    js("shown('.conversation-preview-fullscreen').click()")
    assert js("document.querySelector('dialog.conversation-pdf-fullscreen iframe').getAttribute('src')").endswith(url)
    js("document.querySelector('dialog.conversation-pdf-fullscreen .conversation-preview-close').click();shown('.conversation-preview-close').click()")

    # The sticker says why, and no empty window opens.
    for answer, reason in [("byte('application/pdf',16*1024*1024+1)", 'File too large'),
                           ("byte('text/html',9)", 'Can’t preview this file type'),
                           ("refuse('preview_expired',410)", 'No longer available'),
                           ("refuse('preview_too_large',400)", 'File too large'),
                           ("refuse('peer_relay_unavailable',503)", 'Computer offline'),
                           ("Promise.reject(new TypeError('offline'))", 'Computer offline'),
                           ("new Response('',{status:502})", 'Couldn’t open the file')]:
        assert ask('media=()=>' + answer) == {'status': 'failed', 'reason': reason}
        assert js("document.querySelector('.mail-file-panel').hidden") is True
    # An older computer there refuses the type, or takes the file for a long text.
    for label, code, reason in [('report.pdf', 'preview_type_denied', 'Can’t preview this file type'),
                                ('report.pdf', 'preview_text_too_large', 'Can’t preview this file type'),
                                ('report.pdf', 'preview_too_large', 'File too large'),
                                ('notes.txt', 'preview_text_too_large', 'File too large')]:
        assert ask("row.file.label='%s';file=()=>refuse('%s',200)" % (label, code)) == {'status': 'failed', 'reason': reason}

    # A slow PDF does not cover the file pressed after it.
    assert js("""(async()=>{
      let slow;file=()=>preview('pdf','application/pdf','report.pdf');
      media=()=>new Promise(done=>slow=()=>done(byte('application/pdf',9)));
      const first=ask();while(!slow)await new Promise(done=>setTimeout(done,5));
      row.file.label='last.md';file=()=>Response.json({ok:true,kind:'text',label:'last.md',text:'# Last'});
      const last=await ask();slow();
      return [last.status,(await first).status,shown('h1').textContent,shown('iframe')===null];
    })()""") == ['opened', 'opened', 'Last', True]


def test_the_windows_card_names_the_file_and_says_why(cockpit):  # noqa: F811
    js, wait, *_ = cockpit
    root = Path(__file__).resolve().parents[2] / 'app/sticker-win'
    # stickers.js talks to the app only when served from its own path.
    js("history.replaceState(null,'','/sticker-win/index.html');document.body.innerHTML='<div id=sticker-root></div>';document.head.insertAdjacentHTML('beforeend','<style>'+%s+'</style>')"
       % json.dumps((root / 'stickers.css').read_text(encoding='utf-8')))
    js("""window.native=[];window.asked=[];window.answers=[];
      window.__TAURI__={core:{invoke:async(cmd,args)=>{
        if(cmd!=='sticker_ui'||args.action!=='attachment')return null;
        native.push(args.payload.id);return %s;}}};
      window.desk=new BroadcastChannel('orrery-sticker-file');
      desk.onmessage=({data})=>{if(!data.ask)return;asked.push(data.request);desk.postMessage({answer:data.ask,result:answers.shift()});};"""
       % json.dumps(REQUEST))
    js((root / 'stickers.js').read_text(encoding='utf-8'))
    js("""OrreryStickers.render({oneList:true,items:[
        {id:'far',agent:'Peer Mail',text:'Review?',forwardedFrom:'Example@Lab',verifiedPeer:true,replyReady:true,readerAvailable:true,
         detail:'［添付はスマホの付箋でも開けます］ 見本です。'},
        {id:'near',agent:'Example',text:'Start?'}]});
      window.card=()=>document.querySelector('[data-id=far]');window.file=()=>card().querySelector('.sticker-attachment-btn');
      window.reopen=answer=>{if(OrreryStickers.getSnapshot().selected==='far')OrreryStickers.toggleExpand('far');
        answers.push(answer);const before=asked.length;OrreryStickers.toggleExpand('far');return before;};""")

    def reopen(answer):
        before = js('reopen(%s)' % json.dumps(answer))
        wait('asked.length===%d&&!answers.length' % (before + 1))
        js('new Promise(done=>setTimeout(done,60))')

    assert js('file().hidden') is True
    reopen({'status': 'none'})
    assert js('file().hidden') is True
    reopen({'status': 'offline'})
    assert js('[file().hidden,file().textContent]') == [False, 'Attachment  ↗']
    reopen({'status': 'here', 'name': '図 1.png'})
    assert js('[file().hidden,file().textContent]') == [False, '図 1.png  ↗']
    assert js('asked.every(request=>request.open===false)') is True
    wait("OrreryStickers.getSnapshot().selected==='far'")
    js('new Promise(done=>setTimeout(done,700))')
    reader, name, reply = js("""['.sticker-relay-btn','.sticker-attachment-btn','.sticker-reply'].map(q=>{
      const r=card().querySelector(q).getBoundingClientRect();return [r.left,r.right,r.top,r.bottom]})""")
    assert reader[2] == name[2] and reader[1] < name[0] and reply[2] - reader[3] == 10
    assert js("card().querySelector('textarea').getBoundingClientRect().left-card().querySelector('.sticker-reply-box').getBoundingClientRect().left") < 20
    for answer, text in [({'status': 'failed', 'reason': 'Computer offline'}, 'Computer offline'), ({'status': 'opened'}, None)]:
        assert js("answers.push(%s);file().click();card().querySelector('.sticker-subtitle-override').textContent"
                  % json.dumps(answer)) == 'Opening…'
        wait("(card().querySelector('.sticker-subtitle-override')?.textContent??null)===%s" % json.dumps(text))
    assert js('asked.at(-1)') == {**REQUEST, 'open': True} and set(js('native')) == {'far'}
    if SHOT := os.environ.get('SHOT'):
        Path(SHOT, 'win-peer-file.png').write_bytes(base64.b64decode(cockpit[2].call('Page.captureScreenshot')['data']))
    # A note that a vault here holds has the same mark as a file of this computer. A press asks only the cockpit.
    gem = lambda: js("(()=>{const b=card().querySelector('.sticker-vault-btn'),r=b.getBoundingClientRect(),n=file().getBoundingClientRect();"
                     "return [b.hidden,b.title,Math.round(r.left-n.right),r.top-n.top,Math.round(n.right-card().getBoundingClientRect().right)]})()")
    assert gem()[0] is True
    whole = gem()[4]
    reopen({'status': 'here', 'name': 'plan.md', 'note': '/here/Vault/plan.md'})
    js('new Promise(done=>setTimeout(done,700))')
    assert gem() == [False, 'Open in Obsidian', 6, 0, whole - 38]
    js("card().querySelector('textarea').value='Half a rep'")
    native = js('native.length')
    js("answers.push({status:'opened'});card().querySelector('.sticker-vault-btn').click()")
    wait('!answers.length')
    assert js('asked.at(-1)') == {'file': '/here/Vault/plan.md', 'open': True} and js('native.length') == native
    assert js("[OrreryStickers.getSnapshot().selected,card().querySelector('textarea').value]") == ['far', 'Half a rep']
    if SHOT:
        Path(SHOT, 'win-peer-note.png').write_bytes(base64.b64decode(cockpit[2].call('Page.captureScreenshot')['data']))
    js("answers.push({status:'failed'});card().querySelector('.sticker-vault-btn').click()")
    wait("card().querySelector('.sticker-subtitle-override')?.textContent==='Couldn’t open in Obsidian'")
    for answer in ({'status': 'here', 'name': 'plan.md'}, {'status': 'offline'}):
        reopen(answer)
        assert gem()[0] is True and js('file().hidden') is False
    # A card of this computer has no such button and asks nothing.
    count = js('asked.length')
    js("OrreryStickers.toggleExpand('near')")
    js('new Promise(done=>setTimeout(done,60))')
    assert js("!document.querySelector('[data-id=near] .sticker-attachment-btn')") and js('asked.length') == count


def test_sticker_matches_only_loaded_shown_paths(tmp_path):
    from conversation_preview import ReferenceStore
    from test_conversation_show_files_pdf import chips, codex
    store = ReferenceStore()
    for name in ('deck.pptx', 'part.obj', 'page.html'):
        path = tmp_path.resolve() / name
        path.write_bytes(b'fixture')
        ref, = chips(codex(path.parent, path), store)
        ids = [ref['id']]
        assert store.shown_ref(str(path.parent) + '//' + name, ids) == ref['id']
        assert store.shown_ref(str(path.parent / 'other' / name), ids) is None
        assert store.shown_ref(str(path), []) is None


def test_sticker_opens_loaded_chips(cockpit):  # noqa: F811
    js, wait = open_agents_fixture(cockpit, {'Example': 'codex'})
    js("""applyHostPlatform({host:'mac'});
      openFixtureAgent('Example');finishAgentAttach('Example',1);
      window.pressed=[];
      const chip=(id,label)=>({id:id.repeat(32),label,kind:'file',...(label.endsWith('.html')?{format:'html'}:{})});
      const files=[chip('a','deck.pptx'),chip('b','part.obj'),chip('c','page.html'),chip('d','deck.pptx')];
      const proto=OrreryConversationSource.Source.prototype;
      proto.read=async()=>({mode:'cursor',after:'end',events:files.map((ref,i)=>({
        id:String(i+1),kind:'text',role:'assistant',text:'Shown',references:[ref]}))});
      proto.pathRequest=async(url,body)=>{
        if(url.endsWith('/html-document')){
          pressed.push(body.ref);return {ok:true,text:'<p>Example</p>',document_path:'/work/page.html',editable:[]};
        }
        if(!body.refs)throw Error('unsupported');
        return {ref:body.refs.find(id=>files.some(f=>f.id===id&&body.path==='/work/'+f.label))};
      };
      proto.reference=async(id,{mesh})=>{
        if(mesh)return new TextEncoder().encode('v 0 0 0\\nv 1 0 0\\nv 0 1 0\\nf 1 2 3').buffer;
        pressed.push(id);
        return id.startsWith('b')?{kind:'mesh',format:'obj',mesh_version:'f'.repeat(64),document_path:'/work/part.obj'}:
          {kind:'pdf',label:'deck.pptx',mime:'application/pdf',media:'m'.repeat(32)};
      };
      proto.documentMedia=async({media})=>({url:'/telemetry/conversation/markdown-media?media='+media,mime:'application/pdf'});
      window.openFile=path=>localStickerFile({file:path,session:'Example',open:'preview'});
      conversationView.open();""")
    wait("document.querySelectorAll('.conversation-files .conversation-file').length===4")
    assert js("openFile('/other/deck.pptx')")['status'] == 'failed'
    assert js("openFile('/work/missing.pptx')")['status'] == 'failed'
    assert js('pressed') == []
    assert js("openFile('/work/deck.pptx')") == {'status': 'opened'}
    assert js('pressed.at(-1)') == 'd' * 32
    wait("!!document.querySelector('.conversation-preview-add-pdf-note')")
    assert js("openFile('/work/page.html')") == {'status': 'opened'}
    assert js('pressed.at(-1)') == 'c' * 32
    wait("""document.querySelector('iframe[title="HTML preview"]')?.contentDocument
         ?.querySelector('iframe')?.getAttribute('sandbox')==='allow-scripts'""")
    assert js("openFile('/work/part.obj')") == {'status': 'opened'}
    assert js('pressed.at(-1)') == 'b' * 32
    wait("!!document.querySelector('.conversation-preview-content canvas')")


def test_local_sticker_preview(cockpit):  # noqa: F811
    js, wait = open_agents_fixture(cockpit, {'Example': 'codex', 'Other': 'claude'})
    js("""window.requests=[];window.raised=[];
      window.__TAURI__={window:{getCurrentWindow:()=>({unminimize(){raised.push(1)},show(){raised.push(2)},setFocus(){raised.push(3)}})}};
      const real=window.fetch;
      window.fetch=async(url,options)=>{
        if(String(url)!=='/telemetry/conversation/mail-path')return real(url,options);
        requests.push(JSON.parse(options.body));return Response.json(window.result);
      };
      window.press=file=>localStickerFile({file,open:'preview'});
      window.result={ok:true,kind:'text',label:'plan.md',text:'# Plan'};""")
    assert js("press('/work/plan.md')") == {'status': 'opened'}
    assert js('requests') == [{'path': '/work/plan.md'}]
    assert js('raised') == [1, 2, 3]
    wait("document.querySelector('.mail-file-panel h1')?.textContent==='Plan'")
    assert js("!!document.querySelector('.mail-file-panel .conversation-reveal')")
    js("""applyHostPlatform({host:'mac'});
      openFixtureAgent('Example');finishAgentAttach('Example',1);
      openFixtureAgent('Other');finishAgentAttach('Other',2);
      window.local=file=>localStickerFile({file,open:'preview',session:'Example'});
      window.reader=q=>document.querySelector('.conversation-panel:not(.mail-file-panel):not([hidden]) '+q);
      window.result={ok:true,kind:'image',mime:'image/png',width:1,height:1,image_version:'a'.repeat(64),data:%s};""" % json.dumps(PNG))
    assert js('activeSession()') == 'Other'
    assert js("local('/work/chart.png')") == {'status': 'opened'}
    assert js('activeSession()') == 'Example'
    wait("reader('.conversation-preview-image')?.naturalWidth===1")
    assert js("!!reader('.conversation-preview-add-image-note')")
    js("""OrreryConversationSource.Source.prototype.documentMedia=async ({media})=>({
      url:'/telemetry/conversation/markdown-media?media='+media,mime:result.mime});""")
    for file, kind, mime, selector in [('plan.pdf', 'pdf', 'application/pdf', 'iframe'),
                                       ('clip.mp4', 'video', 'video/mp4', 'video')]:
        assert js("result={ok:true,kind:'%s',mime:'%s',media:'a'.repeat(32)};local('/work/%s')"
                  % (kind, mime, file)) == {'status': 'opened'}
        assert js("!!reader('.conversation-preview %s')" % selector)
        if kind == 'pdf':
            assert js("!!reader('.conversation-preview-add-pdf-note')")
    assert js("result={ok:true,kind:'text',label:'plan.md',text:'# Other'};"
              "localStickerFile({session:'Example',senderId:'99',file:'/work/plan.md',open:'preview'})") == {'status': 'opened'}
    wait("document.querySelector('.mail-file-panel h1')?.textContent==='Other'")
    for file, error in [('plan.docx', 'preview_type_denied'), ('plan.xyz', 'preview_type_denied'),
                        ('gone.md', 'preview_not_found')]:
        assert js("result={ok:false,error:'%s'};press('/work/%s')" % (error, file))['status'] == 'failed'


def test_a_windows_card_shows_its_file_and_opens_its_note(cockpit):  # noqa: F811
    js, wait = open_agents_fixture(cockpit, {'Example': 'codex'})
    root = Path(__file__).resolve().parents[2] / 'app/sticker-win'
    js("""window.posts=[];window.inVault=true;window.revealed=200;window.opened=true;
      const real=window.fetch;
      window.fetch=async(url,options)=>{
        if(String(url)==='/telemetry/conversation/mail-path')return Response.json({ok:false,error:'preview_type_denied'});
        if(String(url)!=='/telemetry/reveal-path')return real(url,options);
        posts.push(JSON.parse(options.body));return Response.json({ok:revealed===200},{status:revealed});};
      window.OrreryVaultNotes={sticker:async(path,open)=>{posts.push([path,open]);return open?opened?'opened':'failed':inVault?'here':'none';}};
      // The same code as the page of the cockpit, without the app.
      window.desk=new BroadcastChannel('orrery-sticker-file');
      desk.onmessage=async({data})=>{if(data.ask)desk.postMessage({answer:data.ask,result:await localStickerFile(data.request)});};""")
    js("""window.native=[];window.older=false;const paths={note:'/home/me/図 1/plan.md',page:'/mnt/c/work/page.html'};
      window.__TAURI__={core:{invoke:async(cmd,{action,payload}={})=>{
        if(cmd!=='sticker_ui')return null;native.push(action);
        return action==='attachment'?older?null:{file:paths[payload.id]}:action==='reveal_file'?false:null;}}};
      history.replaceState(null,'','/sticker-win/index.html');document.body.innerHTML='<div id=sticker-root></div>';
      document.head.insertAdjacentHTML('beforeend','<style>'+%s+'</style>');""" % json.dumps((root / 'stickers.css').read_text(encoding='utf-8')))
    js((root / 'stickers.js').read_text(encoding='utf-8'))
    js("""OrreryStickers.render({oneList:true,items:Object.entries(paths).map(([id,file])=>({id,file,agent:'Example',text:'Review?'}))});
      window.part=(id,name)=>document.querySelector(`[data-id=${id}] .sticker-${name}`);
      window.said=id=>part(id,'subtitle-override')?.textContent??null;posts.length=0;OrreryStickers.toggleExpand('note')""")
    wait("!part('note','vault-btn').hidden")
    js('new Promise(done=>setTimeout(done,700))')
    file, gem = js("['file-btn','vault-btn'].map(q=>{const r=part('note',q).getBoundingClientRect();return [r.left,r.right,r.top,r.height]})")
    assert gem[0] - file[1] == 6 and gem[2:] == file[2:]
    if SHOT := os.environ.get('SHOT'):
        Path(SHOT, 'win-file.png').write_bytes(base64.b64decode(cockpit[2].call('Page.captureScreenshot')['data']))
    js("part('note','vault-btn').click()")
    wait('posts.length===2')
    js("part('note','file-btn').click()")
    wait('posts.length===3')
    note = '/home/me/図 1/plan.md'
    assert js('posts') == [[note, False], [note, True], {'path': note, 'literal': True, 'reveal': True}]
    js("opened=false;part('note','vault-btn').click()")
    wait("said('note')==='Couldn’t open in Obsidian'")
    js("revealed=404;part('note','file-btn').click()")
    wait("said('note')==='File not found'")
    js("inVault=false;OrreryStickers.toggleExpand('note');OrreryStickers.toggleExpand('note')")
    wait("part('note','vault-btn').hidden")
    assert js("part('page','vault-btn')") is None
    # An app from before this gives no file: its own way to Explorer is used.
    js("older=true;posts.length=0;native.length=0;part('page','file-btn').click()")
    wait("said('page')==='Local file unavailable'")
    assert js('native') == ['attachment', 'reveal_file'] and js('posts') == []


def test_a_sticker_shows_a_page_in_its_folder(monkeypatch, tmp_path):
    import asyncio
    from types import SimpleNamespace
    import orrery_backend as backend
    page, calls = tmp_path / 'page.html', []
    page.write_text('x')
    monkeypatch.setattr(backend, 'reveal_in_finder', lambda path: calls.append(('folder', path)) or 'file')
    monkeypatch.setattr(backend, 'open_pane_path', lambda path: calls.append(('browser', path)) or 'html')
    for extra in ({}, {'reveal': True}):
        async def body():
            return {'path': str(page), 'literal': True, **extra}
        assert asyncio.run(backend.reveal_path(SimpleNamespace(json=body))).status == 200
    assert calls == [('browser', page), ('folder', page)]
