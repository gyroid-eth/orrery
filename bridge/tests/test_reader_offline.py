"""A transient poll must not tear down a loaded desktop preview."""
import json

import pytest
from test_conversation_preview_head import prepare, open_ref
from test_conversation_review_regressions import cockpit
from test_conversation_pdf_edit import pdf_edit
from test_markdown_edit import note
from test_markdown_refresh import edited
from test_pdf_refresh import paper
from pdf_note_steps import press


@pytest.mark.parametrize("code",["peer_relay_unavailable","history_unavailable","history_slow","history_changed","history_unconfirmed",
                                  "agent_unavailable","provider_unavailable","claude_next_phase","dashboard_upgrade_required","history_unreadable"])
def test_preview_poll(cockpit,code):
    js,wait,_=prepare(cockpit)
    open_ref(js,wait,1)
    js("""window.original=document.querySelector('.conversation-preview-content');
      window.errorSeen=false;
      OrreryConversationSource.Source.prototype.read=async()=>{
        errorSeen=true;throw Object.assign(Error('Synthetic outage'),{code:'%s'});
      };
      conversationView.refresh()""" % code)
    wait("errorSeen")
    kept=js("original.isConnected&&!original.closest('[hidden]')")
    assert kept == (code in ('peer_relay_unavailable','history_unavailable','history_slow','agent_unavailable',
                             'history_changed','history_unconfirmed'))


@pytest.mark.parametrize("code", ["history_changed", "history_unconfirmed"])
@pytest.mark.parametrize("roster_gap", [False, True])
def test_switch_same_reader(cockpit, code, roster_gap):
    js, wait, _ = prepare(cockpit)
    open_ref(js, wait, 1)
    js("""window.original=document.querySelector('.conversation-preview-content');
      permissionRestarts.set('ReviewFixture',{held:true});
      document.dispatchEvent(new Event('oc:agents'));
      permissionRestarts.delete('ReviewFixture')""")
    for error in (['agent_unavailable',code] if roster_gap else [code]):
        fail_read(js,wait,error)
        assert js("original.isConnected&&!original.closest('[hidden]')"), error
        assert not js("canAddDocumentNotes('ReviewFixture')")
    js("""OrreryConversationSource.Source.prototype.read=async()=>({
      events:[{...hdEvents[0],text:'Resumed'}],before:'start',after:'end'});
      conversationView.refresh()""")
    wait("document.querySelector('.conversation-event')?.textContent.includes('Resumed')")
    assert js("original.isConnected&&!original.closest('[hidden]')")
    fail_read(js,wait,'history_unconfirmed')
    assert js("original.isConnected&&!canAddDocumentNotes('ReviewFixture')")


def fail_read(js,wait,code):
    js("""window.errorSeen=false;
      OrreryConversationSource.Source.prototype.read=async()=>{
        errorSeen=true;throw Object.assign(Error('Synthetic outage'),{code:'%s'});
      };
      conversationView.refresh()""" % code)
    wait("errorSeen")


def test_html_box(cockpit):
    def drag(x0,y0,x1,y1):
        for kind,x,y,held in [('mouseMoved',x0,y0,0),('mousePressed',x0,y0,1),
                              ('mouseMoved',x1,y1,1),('mouseReleased',x1,y1,0)]:
            client.call('Input.dispatchMouseEvent',type=kind,x=x,y=y,button='left',buttons=held,clickCount=1)
    js,wait,client=prepare(cockpit,width=1440)
    html='''<style>body{margin:0;font:18px system-ui;color:#203856;background:#fffdfa}
        section{padding:24px;height:110vh}h1{font-size:26px;margin:0 0 12px}
        svg{display:block;background:#eef6fa;border-radius:12px}</style>
        <section><h1>River flow</h1><svg id="delta" width="260" height="110">
        <path d="M0 95 Q100 90 130 63 T260 24" stroke="#228083" fill="none" stroke-width="5"/>
        <text x="24" y="34">Spring</text></svg></section>
        <section hidden><h1>Wind map</h1><canvas id="gust" width="260" height="110"></canvas>
        <iframe id="legend" style="position:absolute;top:140px;left:180px;width:100px;height:40px"></iframe></section>
        <script>
        const c=gust.getContext('2d');c.fillStyle='#ecf6fa';c.fillRect(0,0,260,110);
        c.lineWidth=3;c.lineCap='round';
        for(let i=0;i<5;i++){
          c.strokeStyle=['#1a657e','#218d91','#20adab','#edac4d','#ef804b'][i];
          const y=i*14+25;c.beginPath();c.moveTo(12,y);
          c.bezierCurveTo(118,y+48,130,y-47,247,y);c.stroke();
        }
        function next(){document.querySelector('section').hidden=true;
        document.querySelectorAll('section')[1].hidden=false}
        document.onclick=next;document.onkeydown=e=>{if(e.key==='ArrowRight')next()}</script>'''
    js("""hdEvents[0].references=[{kind:'file',format:'html',label:'map.html',id:'a'.repeat(32)}];
      OrreryConversationSource.Source.prototype.pathRequest=async()=>({
        document_path:'/test/map.html',text:%s,editable:[]});0""" % json.dumps(html))
    registered(js,wait)
    js("Object.assign(currentAgents[0],{act_state:'wait',running:true});pinDeck.refresh()")
    def button(name):
        expr=f"""document.querySelector('.conversation-preview [aria-label="{name}"]')"""
        assert js(expr+'?.getBoundingClientRect().width>0'),name
        press(js,client,expr)
    def save(text):
        wait("document.querySelector('.conversation-pdf-region-editor:not([hidden]) textarea')===document.activeElement")
        client.call('Input.insertText',text=text)
        button('Select area')
        assert js("""document.querySelector('[aria-label="Select area"]').getAttribute('aria-pressed')==='false'""")
        button('Add quote')
        wait("!document.querySelector('.conversation-pdf-region-editor:not([hidden])')")
    x,y,w,h=js("""(()=>{const r=document.querySelector('iframe[title="HTML preview"]').getBoundingClientRect();return [r.x,r.y,r.width,r.height]})()""")
    def area(text):
        button('Add notes')
        button('Select area')
        js("new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(()=>r(true))))")
        drag(x+27,y+76,x+265,y+167)
        save(text)
    area('Label the curve')
    button('Add notes')
    drag(x+55,y+90,x+55,y+90)
    area('Draw the wind')
    drag(x+27,y+39,x+166,y+39)
    save('Shorten the heading')
    drag(x+200,y+300,x+200,y+300)
    save('Move this point')
    js.press('.conversation-preview-close')
    wait("document.querySelector('.conversation-preview').hidden")
    js.press()
    wait("packets.some(p=>p.type==='submit-prompt')")
    sent=js("packets.filter(p=>p.type==='submit-prompt').map(p=>p.data)")
    expected=f'Box left {round(2700/w)}–{round(26500/w)}%, top {round(7600/h)}–{round(16700/h)}%'
    assert len(sent)==1 and sent[0].count(expected)==2
    for part in ['Slide 1','River flow','Spring','svg#delta','Slide 2','canvas#gust','iframe#legend','Wind map','Point ',
                 'Label the curve','Draw the wind','Shorten the heading','Move this point']:
        assert part in sent[0]


@pytest.mark.parametrize('owner',['same','missing'])
def test_html_refresh_uses_the_same_file_after_switch(cockpit,owner):
    js,wait,_=prepare(cockpit)
    js("""Object.assign(currentAgents[0],{mail_instance_id:'inst-1',mail_agent_id:101});
      conversationView.close();conversationView.open();
      window.calls=[];window.allowed='a';window.html='<h1>Original</h1><p>Same</p>';
      window.card=(id,location='1')=>{
        hdEvents.push({...hdEvents[0],id:'card'+id,references:[{kind:'file',id:id.repeat(32),
          format:'html',label:'sample.html',html_location:location.repeat(64)}]});
        conversationView.refresh();
      };
      OrreryConversationSource.Source.prototype.pathRequest=async(path,{ref})=>{
        calls.push(ref[0]);if(ref[0]!==allowed)throw Error('expired');
        return {text:html,document_path:'/test/sample.html',editable:html.includes('Original')?
          ['Original','Same']:['Updated','Same','Repeated','12:00','Moving']};
      };
      window.work=state=>{for(const rows of [liveRosterAgents,currentAgents])
        for(const a of rows)Object.assign(a,{running:true,act_state:state});
        document.dispatchEvent(new Event('oc:reader-activity'))};
      0""")
    wait("document.querySelectorAll('.conversation-file').length===2")
    js("card('a')")
    wait("document.querySelectorAll('.conversation-file').length===3")
    open_ref(js,wait,2)
    js("""window.frame0=document.querySelector('.conversation-preview-content iframe');
      window.message0=()=>document.querySelector('.conversation-preview-notice').textContent;
      allowed='';work('work');permissionRestarts.set('ReviewFixture',{held:true});
      document.dispatchEvent(new Event('oc:reader-activity'))""")
    assert js("calls.length===1&&!message0()")
    js("permissionRestarts.delete('ReviewFixture');work('')")
    wait("message0().includes('Could not refresh')")
    js("allowed='b';card('c','2');0")
    wait("document.querySelectorAll('.conversation-file').length===4")
    if owner=='missing':
        js("delete currentAgents[0].mail_agent_id;0")
    js("card('b')")
    wait("document.querySelectorAll('.conversation-file').length===5")
    if owner=='missing':
        assert js("!calls.includes('b')&&frame0.isConnected")
        return
    assert js("calls.at(-1)==='b'&&!calls.includes('c')&&frame0.isConnected&&!message0()")
    js("""addEventListener('message',e=>{if(e.data?.painted)window.painted=e.data.painted});
      html='<h1>Updated</h1><p>Same</p><p>Repeated</p><p>Repeated</p><time>12:00</time><i>Moving</i>'+
        '<script>const clock=document.querySelector("time"),moving=document.querySelector("i");'+
        'let tick=0;function animate(){clock.textContent=String(++tick);moving.textContent="Frame "+tick;'+
        'const mark=CSS.highlights.get("orrery-change");'+
        'if(mark)parent.parent.postMessage({painted:[...mark].map(r=>r.toString())},"*");'+
        'else requestAnimationFrame(animate)}animate()</script>';
      work('work');work('')""")
    wait("!frame0.isConnected&&message0().includes('File changed')")
    wait("!!window.painted")
    assert js("painted")==['Updated']


def test_markdown_image_survives_missing_agent(cockpit,tmp_path):
    from test_markdown_picture_returns import open_file,read_halfway,PICTURE
    js,wait,_=open_file(cockpit,tmp_path)
    read_halfway(js,wait)
    js('window.oldImage='+PICTURE+';0')
    fail_read(js,wait,'agent_unavailable')
    assert js('oldImage.isConnected&&oldImage.naturalWidth===300')


@pytest.mark.parametrize('change',['mail_agent_id','mail_instance_id','created','unregistered','absent','failed'])
def test_real_roster_change(cockpit,change):
    js,wait,_=prepare(cockpit)
    if change!='unregistered':
        js("Object.assign(currentAgents[0],{mail_instance_id:'inst-1',mail_agent_id:101});0")
    js("""currentAgents[0].created=1700000001;window.binding='a';
      OrreryConversationSource.Source.prototype.read=async()=>({
        binding_id:binding.repeat(24),events:[{...hdEvents[0],text:'Launch '+binding}],before:'start',after:binding});
      document.dispatchEvent(new Event('oc:agents'));0""")
    wait("document.querySelector('.conversation-event')?.textContent.includes('Launch a')")
    open_ref(js,wait,1)
    js("window.original=document.querySelector('.conversation-preview-content');0")
    if change=='absent':
        js("""OrreryConversationSource.Source.prototype.read=async()=>{throw Object.assign(Error(),{code:'agent_unavailable'})};
          currentAgents.splice(0,1);document.dispatchEvent(new Event('oc:agents'));0""")
        assert js("original.isConnected&&!original.closest('[hidden]')")
        assert not js("canAddDocumentNotes('ReviewFixture')")
        return
    js("""permissionRestarts.set('ReviewFixture',{held:true});document.dispatchEvent(new Event('oc:agents'));
      permissionRestarts.delete('ReviewFixture');0""")
    if change=='failed':
        js("document.dispatchEvent(new Event('oc:agents'));0")
        fail_read(js,wait,'history_unconfirmed')
    else:
        if change=='mail_agent_id':
            js("currentAgents[0].mail_agent_id=202")
        if change=='mail_instance_id':
            js("currentAgents[0].mail_instance_id='inst-2'")
        js("binding='b';currentAgents[0].created+=15;document.dispatchEvent(new Event('oc:agents'));0")
        wait("document.querySelector('.conversation-event')?.textContent.includes('Launch b')")
        if change=='created':
            assert js("original.isConnected&&canAddDocumentNotes('ReviewFixture')")
            return
    assert js("original.isConnected")== (change in ('unregistered','failed'))
    if change in ('unregistered','failed'):
        assert not js("canAddDocumentNotes('ReviewFixture')")


@pytest.mark.parametrize('code',['history_unconfirmed','history_pending','provider_unavailable','agent_unavailable'])
def test_no_document_does_not_block_notes(cockpit,code):
    js,wait,_=prepare(cockpit)
    assert js("canAddDocumentNotes()")
    fail_read(js,wait,code)
    assert js("canAddDocumentNotes()")
    js("conversationView.close()")
    assert js("canAddDocumentNotes()")


@pytest.mark.parametrize('known_owner',[False,True])
def test_new_binding_after_agent_gap(cockpit,known_owner):
    js,wait,_=prepare(cockpit)
    if known_owner:
        js("Object.assign(currentAgents[0],{created:100,mail_agent_id:101,mail_instance_id:'inst-1'});0")
    js("""window.binding='a';
      OrreryConversationSource.Source.prototype.read=async()=>({
        binding_id:binding.repeat(24),events:[{...hdEvents[0],text:'Launch '+binding}],before:'start',after:binding});
      conversationView.close();conversationView.open()""")
    wait("document.querySelector('.conversation-event')?.textContent.includes('Launch a')")
    open_ref(js,wait,1)
    js("window.original=document.querySelector('.conversation-preview-content');0")
    fail_read(js,wait,'agent_unavailable')
    assert js('original.isConnected')
    assert not js("canAddDocumentNotes('ReviewFixture')")
    js("""OrreryConversationSource.Source.prototype.read=async()=>({
        binding_id:'b'.repeat(24),events:[{...hdEvents[0],text:'Launch b'}],before:'start',after:'b'});
      conversationView.refresh()""")
    wait("document.querySelector('.conversation-event')?.textContent.includes('Launch b')")
    assert js("original.isConnected")
    if not known_owner:assert not js("canAddDocumentNotes('ReviewFixture')")


def registered(js, wait, local=False):
    js("""conversationView.close();
      Object.assign(currentAgents[0],{mail_instance_id:'inst-1',mail_agent_id:101,created:100});
      if(%s)delete currentAgents[0].mail_agent_id;
      window.binding='a';pinDeck.refresh();
      (s=>{
        const read=s.read,open=s.reference;
        s.read=async(...args)=>{
          const reply=structuredClone(await read(...args));
          reply.binding_id=binding.repeat(24);reply.after=binding;
          const event=reply.events[0];event.text='Launch '+binding;
          const ref=event.references[0];ref.id=binding.repeat(32);ref.file='/fixture/'+ref.label;
          return reply;
        };
        s.reference=async(id,...args)=>{
          if(id!==binding.repeat(32))throw Object.assign(Error(),{code:'reference_expired'});
          return open(id,...args);
        };
      })(OrreryConversationSource.Source.prototype);
      conversationView.open()""" % json.dumps(local))
    wait("document.querySelector('.conversation-event')?.textContent.includes('Launch a')")
    open_ref(js,wait,0)


def switch_record(js, wait, who=101):
    js("""permissionRestarts.set('ReviewFixture',{held:true});document.dispatchEvent(new Event('oc:agents'));
      permissionRestarts.delete('ReviewFixture');binding='b';
      Object.assign(currentAgents[0],{created:115,history_session_id:'session-b',mail_agent_id:%d});
      pinDeck.refresh();document.dispatchEvent(new Event('oc:agents'));0""" % who)
    wait("document.querySelector('.conversation-event')?.textContent.includes('Launch b')")


@pytest.mark.parametrize('case',['comment','refresh','other','different_folder','pin','gap','new_identity'])
def test_switch_record_markdown(edited,case):
    from test_markdown_refresh import BOX, EDIT, NOTE, NOTICE, QUOTES, TEXT, WORDS, select, works, SETTLE
    js,wait,client=edited
    registered(js,wait)
    js(f"if({EDIT}.getAttribute('aria-pressed')!=='true'){EDIT}.click();{SETTLE}")
    if case=='different_folder':
        js("""(s=>{const read=s.read;s.read=async(...args)=>{
          const reply=await read(...args);reply.events[0].references[0].file='/elsewhere/note.md';return reply;
        }})(OrreryConversationSource.Source.prototype)""")
    if case not in ('refresh','different_folder'):
        select(js,WORDS[3])
        wait(f"document.activeElement==={BOX}?.querySelector('textarea')")
        client.call('Input.insertText',text='half')
    if case=='pin':
        js(f"{BOX}.querySelector('.conversation-pdf-region-add').click()")
        wait("document.querySelector('.pin-number')!==null")
        js("document.querySelector('.conversation-preview-close').click();document.querySelector('.pin-number').click()")
        wait(f"{BOX}?.querySelector('textarea')?.value==='half'")
    if case in ('gap','new_identity'):
        js("delete currentAgents[0].mail_agent_id;pinDeck.refresh();document.dispatchEvent(new Event('oc:agents'));0")
        js(SETTLE)
        assert js(f"{BOX}?.querySelector('textarea')?.value==='half'&&!canAddDocumentNotes('ReviewFixture')")
    switch_record(js,wait,202 if case in ('other','new_identity') else 101)
    js(SETTLE)
    if case in ('other','new_identity'):
        assert not js("document.querySelector('.conversation-preview-markdown')")
        return
    if case in ('comment','pin','gap'):
        assert js(f"{BOX}?.querySelector('textarea')?.getBoundingClientRect().width>0")
        js(f"{BOX}.querySelector('.conversation-pdf-region-add').click()")
        assert js(QUOTES)==[['Report',WORDS[3],'half']]
    works(js,'work')
    js("disk="+json.dumps(NOTE.replace('day 1 ','Monday ')))
    works(js,'wait')
    js(SETTLE)
    if case=='different_folder':
        assert not js(f"{TEXT}.includes('Monday')")
        assert js(NOTICE)=='Could not refresh this file.'
        return
    assert js(f"{TEXT}.includes('Monday')")
    if case in ('comment','pin','gap'):
        from test_conversation_pdf_edit import notes_in, send
        assert notes_in(send(js,wait,1))[0][1:]==(WORDS[3],'half')


@pytest.mark.parametrize('changed',['none','created','binding','reopen','reopen_changed'])
def test_switch_record_late_mail(edited,changed):
    from test_markdown_refresh import BOX,EDIT,SETTLE,WORDS,select
    from test_conversation_pdf_edit import notes_in,send
    js,wait,client=edited
    registered(js,wait,local=True)
    js(f"if({EDIT}.getAttribute('aria-pressed')!=='true'){EDIT}.click();{SETTLE}")
    select(js,WORDS[3])
    wait(f"document.activeElement==={BOX}?.querySelector('textarea')")
    client.call('Input.insertText',text='local draft')
    wait("pinDeck.reader.hasReference")
    if changed.startswith('reopen'):
        js("document.querySelector('.conversation-preview-close').click();document.querySelector('.pin-number').click()")
        wait(f"{BOX}?.querySelector('textarea')?.value==='local draft'")
    if changed in ('binding','reopen_changed'):
        js("binding='b';conversationView.refresh()")
        js(SETTLE)
    if changed=='created':js("currentAgents[0].created++")
    js("""currentAgents[0].mail_agent_id=101;pinDeck.refresh();
      document.dispatchEvent(new Event('oc:agents'));0""")
    js(SETTLE)
    assert js(f"{BOX}?.querySelector('textarea')?.value")=='local draft'
    if changed in ('none','reopen'):
        wait("pinDeck.enabled()&&canAddDocumentNotes('ReviewFixture')")
        js(f"{BOX}.querySelector('.conversation-pdf-region-add').click()")
        assert notes_in(send(js,wait,1))[0][1:]==(WORDS[3],'local draft')
    else:
        js("document.querySelector('.conversation-preview-close').click();pinDeck.refresh()")
        assert js("pinDeck.reader.hasReference&&!canAddDocumentNotes('ReviewFixture')&&edit.sends===0")


def test_switch_record_pdf(paper):
    from test_pdf_refresh import EDIT, OLD, NEW, shows, rebuild, work_ends, SCROLL, place
    js,wait,*_=paper
    registered(js,wait)
    js(f"if(!document.querySelector('.conversation-pdf-region-surface')){EDIT}.click()")
    wait(shows(1,OLD))
    js(f"{SCROLL}.scrollTop=800")
    wait(shows(2,OLD))
    before=place(js)
    switch_record(js,wait)
    rebuild(js)
    work_ends(js)
    wait(shows(2,NEW))
    assert place(js)==before


@pytest.mark.parametrize('case',['history_stale','demo','other'])
def test_switch_record_html(cockpit,case):
    js,wait,client=prepare(cockpit)
    js("""hdEvents[0].references=[{kind:'file',format:'html',label:'sample.html',id:'a'.repeat(32),html_location:'1'.repeat(64)}];
      OrreryConversationSource.Source.prototype.pathRequest=async(path,body)=>{
        if(body.edit)window.lastEdit=body;
        return {document_path:'/test/sample.html',text:'<h1 style="margin:0">Original</h1>',editable:['Original']};
      };0""")
    registered(js,wait)
    wait("""!!document.querySelector('.conversation-preview [aria-label="Select area"]')""")
    press(js,client,"document.querySelector('.conversation-preview [aria-label=\"Add notes\"]')")
    # The sandbox receives notes mode over a MessagePort and rebuilds the text hit targets.
    js("new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(()=>done(true))))")
    x,y=js("""(()=>{const r=document.querySelector('iframe[title="HTML preview"]').getBoundingClientRect();return [r.x+24,r.y+22]})()""")
    for kind,held in [('mousePressed',1),('mouseReleased',0)]:
        client.call('Input.dispatchMouseEvent',type=kind,x=x,y=y,clickCount=2,button='left',buttons=held)
    button="document.querySelector('[title=\"Edit text\"]')"
    wait(button+"!==null")
    press(js,client,button)
    client.call('Input.insertText',text='half')
    field="document.querySelector('textarea[aria-label=\"Replace text\"]')?.value"
    assert js(field)=='half'
    if case=='demo':
        js("document.documentElement.setAttribute('data-demo','on')")
        assert js(field)=='half'
        return
    if case=='history_stale':
        js("""window.firstRead=OrreryConversationSource.Source.prototype.read;
          permissionRestarts.set('ReviewFixture',{held:true});document.dispatchEvent(new Event('oc:agents'));
          permissionRestarts.delete('ReviewFixture');0""")
        fail_read(js,wait,'history_stale')
        assert js(field)=='half'
        js('OrreryConversationSource.Source.prototype.read=firstRead;0')
    switch_record(js,wait,202 if case=='other' else 101)
    assert js(field)==(None if case=='other' else 'half')
    if case=='history_stale':
        press(js,client,"document.querySelector('[title=\"Save text\"]')")
        wait("window.lastEdit?.edit.new==='half'&&lastEdit.ref==='b'.repeat(32)")
