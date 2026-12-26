"""The approved PDF preview keeps its browsing context when the original Composer sends."""
import pytest

from test_conversation_review_regressions import cockpit, stable_roster


@pytest.fixture
def pdf_cockpit(cockpit):
    js, wait, client, _, enable = cockpit
    client.call('Page.bringToFront')
    # The fixture clears storage in every new document. In the PDF frame, which has
    # the page's origin, that would switch the Reader off at the next roster poll.
    client.call('Page.removeScriptToEvaluateOnNewDocument', identifier=js.storage_bootstrap)
    wait('!document.hidden')
    stable_roster(js)
    enable(count=1)
    js("conversationView.close()")
    # Keep the synthetic owner stable from before the first PDF grant. An
    # in-flight startup roster response must not replace the fixture identity.
    js("""(() => {
      rosterAnnotationEpoch++;
      const agent={name:'ReviewFixture',program:'codex',provider:'openai',running:true,
        act_state:'wait',history_binding:'bound',transcript_path:'/fixture/one.jsonl'};
      liveRosterAgents=[agent];currentAgents=[agent];
      sessionGroups.get('ReviewFixture').incarnation='b'.repeat(32);
      const prior=window.fetch;
      window.fetch=(url,...args)=>String(url).startsWith('/telemetry/agents')
        ?Promise.resolve(Response.json({agents:[{...agent}]})):prior(url,...args);
      renderRoster();
    })()""")
    js("""(() => {
      const objects = [
        '<< /Type /Catalog /Pages 2 0 R >>',
        '<< /Type /Pages /Count 3 /Kids [3 0 R 4 0 R 5 0 R] /MediaBox [0 0 200 200] >>',
        ...Array(3).fill('<< /Type /Page /Parent 2 0 R >>')
      ];
      let bytes = '%PDF-1.4\\n';
      const offsets = [];
      objects.forEach((object,index)=>{
        offsets.push(bytes.length);
        bytes += (index+1)+' 0 obj\\n'+object+'\\nendobj\\n';
      });
      const xref = bytes.length;
      bytes += 'xref\\n0 6\\n0000000000 65535 f \\n' +
        offsets.map(offset=>String(offset).padStart(10,'0')+' 00000 n \\n').join('') +
        'trailer\\n<< /Root 1 0 R /Size 6 >>\\nstartxref\\n'+xref+'\\n%%EOF\\n';
      const pdf=new Blob([bytes],{type:'application/pdf'});
      window.pdfFixture = {pdf,url:URL.createObjectURL(pdf),reads:0,sends:0};
      document.addEventListener('oc:prompt-submitted',event=>{
        if(event.detail.name==='ReviewFixture')pdfFixture.sends++;
      });
      const source=OrreryConversationSource.Source.prototype;
      const noteRef='a'.repeat(32),scope='d'.repeat(32);
      source.read=async()=>({ok:true,agent:'ReviewFixture',mode:'cursor',before:'start',after:'end',
        events:[{id:'pdf-guide',kind:'text',role:'assistant',text:'Report note',
          references:[{id:noteRef,label:'rollout.md',kind:'file'}]}]});
      source.reference=async(id,options)=>{
        if(id!==noteRef||options.reveal)throw Error('Wrong recorded note fixture');
        return {ok:true,kind:'text',text:'# Report\\n\\n[[report.pdf#page=3]]',
          document:scope,document_path:'/workspace/docs/rollout.md'};
      };
      source.documentLinks=async(id,links)=>({available:links.map(link=>id==='d'.repeat(32)&&link==='report.pdf')});
      source.documentNote=async({document,target,wiki})=>{
        if(document!=='d'.repeat(32)||target!=='report.pdf'||wiki===false)throw Error('Wrong PDF fixture');
        return {kind:'pdf',mime:'application/pdf',label:'report.pdf'};
      };
      source.documentMedia=async(ref,options)=>{
        if(ref.document!=='d'.repeat(32)||ref.target!=='report.pdf'||options.metadata!==true)
          throw Error('Wrong PDF grant fixture');
        pdfFixture.reads++;
        return {url:pdfFixture.url,mime:'application/pdf'};
      };
    })()""")
    try:
        js("conversationView.open()")
        wait("document.querySelector('.conversation-files .conversation-file') !== null")
        js("document.querySelector('.conversation-files .conversation-file').click()")
        wait("document.querySelector('.conversation-preview-markdown a:not([aria-disabled])') !== null")
        js("document.querySelector('.conversation-preview-markdown a').click()")
        wait("document.querySelector('.conversation-preview iframe')?.src.endsWith('#page=3')")
        yield js, wait
    finally:
        js("URL.revokeObjectURL(pdfFixture.url)")


def test_pdf_and_conversation_stay_side_by_side_after_send(pdf_cockpit):
    js, wait = pdf_cockpit
    assert js("""(() => {
          const panel=document.querySelector('.conversation-panel:not([hidden])');
          const thread=panel.querySelector('.conversation-thread');
          const preview=panel.querySelector('.conversation-preview');
          const left=thread.getBoundingClientRect(),right=preview.getBoundingClientRect();
          const frame=preview.querySelector('iframe');
          Object.assign(pdfFixture,{frame,window:frame.contentWindow,src:frame.getAttribute('src')});
          return getComputedStyle(thread).visibility==='visible'&&left.width>280&&right.width>280&&
            left.right<=right.left+1&&Math.abs(left.top-right.top)<=1;
        })()""")
    for i in range(1, 3):
        js(f"promptInput.value='Review PDF fixture {i}';sendPrompt()")
        wait(f"!promptBusy&&pdfFixture.sends==={i}")
        state = js("""(() => {
              const preview=document.querySelector('.conversation-preview');
              const frame=document.querySelector('.conversation-preview iframe');
              return {
                sameFrame:frame===pdfFixture.frame,
                sameWindow:Boolean(frame&&frame.contentWindow===pdfFixture.window),
                sameSrc:Boolean(frame&&frame.getAttribute('src')===pdfFixture.src),
                metadataReads:pdfFixture.reads,
                originalAttached:pdfFixture.frame.isConnected,
                previewHidden:preview?.hidden??null,
                pdfMode:preview?.classList.contains('conversation-preview-pdf')??null,
                mediaError:preview?.querySelector('.conversation-preview-content')?.textContent.includes('Media playback unavailable.')??false,
              };
            })()""")
        expected = {'sameFrame': True, 'sameWindow': True, 'sameSrc': True, 'metadataReads': 1}
        assert {key: state[key] for key in expected} == expected, f"PDF state after send {i}: {state}"
    assert js("packets.filter(p=>p.type==='submit-prompt').map(p=>[p.paneId,p.data])") == [
        ['%901', 'Review PDF fixture 1'], ['%901', 'Review PDF fixture 2']]
    js("document.querySelector('.conversation-preview-close').click()")
    wait("document.querySelector('.conversation-preview iframe')===null")


STAGE = """window.pdfNoteToken=Symbol('pdf');window.stagePdfNote=(page,text)=>{
  const frame=document.querySelector('.conversation-preview iframe'),src=frame.src;
  return readerReply.add({agent:'ReviewFixture',kind:'document',path:'report.pdf',text,documentToken:pdfNoteToken,
    heading:'PDF text · page '+page+' · TeX location unverified',
    isCurrent:()=>frame.isConnected&&frame.src===src},()=>{},{append:true});};"""


def test_hundred_pdf_notes_one_attachment_and_ack(pdf_cockpit, cockpit):
    import base64
    import json

    js, wait = pdf_cockpit
    client = cockpit[2]
    js(r"""(() => {
      const host=document.querySelector('.conversation-preview');
      const frame=host.querySelector('iframe');
      Object.assign(pdfFixture,{bulkFrame:frame,bulkWindow:frame.contentWindow,bulkSrc:frame.getAttribute('src'),uploads:[]});
      const fetchBefore=window.fetch;
      window.fetch=(input,options)=>{
        const url=new URL(typeof input==='string'?input:input.url,location.href);
        if(url.origin!==location.origin||url.pathname!=='/telemetry/prompt-attachment')return fetchBefore(input,options);
        pdfFixture.uploads.push({method:options.method,body:JSON.parse(options.body),
          submitsBefore:packets.filter(p=>p.type==='submit-prompt').length});
        return Promise.resolve(Response.json({ok:true,path:'./.orrery-input-files/'+'a'.repeat(32)+'.txt'}));
      };
    })()""")
    js(STAGE)
    assert js(r"""(() => {
      const rows=()=>[...document.querySelectorAll('.conversation-reply-note')];
      for(let i=1;i<=101;i++){
        const page=(i-1)%3+1, body='合成引用 '+i+'：図📄 の説明。';
        stagePdfNote(page,body);
        if(rows().length!==i)return false;
        const instruction=rows()[i-1].querySelector('textarea');
        instruction.value='  指示 '+i+'：根拠を残す 📄 | 注\n二行目に補足。  ';
        instruction.dispatchEvent(new Event('input',{bubbles:true}));
      }
      rows()[100].querySelector('[aria-label="Remove document note 101"]').click();
      return rows().length===100&&pdfFixture.uploads.length===0&&
        !packets.some(p=>p.type==='submit-prompt');
    })()""")
    wait('!promptSendBtn.disabled && !document.hidden && readerReply.document.quotes.every(n=>n.isCurrent())')
    point = js("""(() => {
      const r=promptSendBtn.getBoundingClientRect();
      return {x:r.left+r.width/2,y:r.top+r.height/2};
    })()""")
    client.call('Input.dispatchMouseEvent', type='mousePressed', button='left', buttons=1, clickCount=1, **point)
    client.call('Input.dispatchMouseEvent', type='mouseReleased', button='left', buttons=0, clickCount=1, **point)
    try:
        wait("!promptBusy && pdfFixture.uploads.length===1 && pdfFixture.sends===1 && "
             "packets.filter(p=>p.type==='submit-prompt').length===1")
    except AssertionError:
        pytest.fail(str(js("""({documentHidden:document.hidden, currentNotes:readerReply.document?.quotes?.filter(n=>n.isCurrent()).length, busy:promptBusy,uploads:pdfFixture.uploads.length,sends:pdfFixture.sends,
          submits:packets.filter(p=>p.type==='submit-prompt').length, title:promptSendBtn.title,
          disabled:promptSendBtn.disabled, active:activeSession(), names:promptRecipients.names,
          ready:documentNotesReady(readerReply.document),delivery:desktopNotePlan(readerReply.document,promptInput.value)?.mode,
          row:currentAgentNamed('ReviewFixture')?.act_state, inc:sessionGroups.get('ReviewFixture')?.incarnation,
          toast:[...document.querySelectorAll('[role=alert],.toast')].map(e=>e.textContent).slice(-5),
          hit:document.elementFromPoint(promptSendBtn.getBoundingClientRect().x+5,promptSendBtn.getBoundingClientRect().y+5)?.outerHTML.slice(0,200)})""")))
    upload = js('pdfFixture.uploads[0]')
    assert upload['method'] == 'POST' and upload['submitsBefore'] == 0
    data = upload['body']
    assert set(data) == {'session', 'paneId', 'incarnation', 'kind', 'format', 'label', 'data'}
    assert (data['session'], data['paneId'], data['incarnation']) == ('ReviewFixture', '%901', 'b'*32)
    assert (data['kind'], data['format'], data['label']) == ('file', 'txt', 'orrery-document-notes.txt')
    raw = base64.b64decode(data['data'], validate=True)
    assert 4096 < len(raw) <= 2*1024*1024
    lines = raw.decode('utf-8', errors='strict').split('\n')
    assert lines[:2] == ['Document notes', 'File: "report.pdf"'] and lines[-1] == ''
    assert len(lines) == 503
    for i in range(1, 101):
        blank, number, heading, quote, comment = lines[2+5*(i-1):2+5*i]
        assert (blank, number) == ('', f'Note {i}:')
        assert heading.startswith('Heading: ') and quote.startswith('Quote: ') and comment.startswith('Instruction: ')
        assert json.loads(heading[len('Heading: '):]) == f'PDF text · page {(i-1)%3+1} · TeX location unverified'
        assert json.loads(quote[len('Quote: '):]) == f'合成引用 {i}：図📄 の説明。'
        assert json.loads(comment[len('Instruction: '):]) == f'  指示 {i}：根拠を残す 📄 | 注\n二行目に補足。  '
    sent = js("packets.filter(p=>['submit-prompt','steer-prompt','input','interrupt'].includes(p.type))")
    assert len(sent) == 1
    packet = sent[0]
    assert (packet['type'], packet['session'], packet['paneId'], packet['incarnation']) == (
        'submit-prompt', 'ReviewFixture', '%901', 'b'*32)
    assert packet.get('inputAck') and 'mode' not in packet
    assert packet['data'] == ('Read the attached document review notes and follow each instruction in order: '
                              './.orrery-input-files/' + 'a'*32 + '.txt')
    wait("document.querySelector('.conversation-reply-reference').hidden&&!readerReply.hasReference")
    result = js(r"""(() => {
      const frame=document.querySelector('.conversation-preview iframe');
      return {sameFrame:frame===pdfFixture.bulkFrame,sameWindow:frame?.contentWindow===pdfFixture.bulkWindow,
        sameSrc:frame?.getAttribute('src')===pdfFixture.bulkSrc,reads:pdfFixture.reads,
        hidden:document.querySelector('.conversation-reply-reference').hidden,hasReference:readerReply.hasReference};
    })()""")
    assert result == dict(sameFrame=True, sameWindow=True, sameSrc=True, reads=1, hidden=True, hasReference=False)


@pytest.mark.parametrize('phase,uploads', [('encode', 0), ('save', 1)])
def test_large_pdf_notes_stop_when_the_agent_starts_working(pdf_cockpit, phase, uploads):
    js, wait = pdf_cockpit
    js(STAGE)
    js(r"""(() => {
      const fetchBefore=window.fetch,encode=FileReader.prototype.readAsDataURL;
      const work={...currentAgentNamed('ReviewFixture'),act_state:'work'};
      Object.assign(pdfFixture,{uploads:0,working:false,release:null,polled:null});
      window.fetch=(input,options)=>{
        const path=new URL(typeof input==='string'?input:input.url,location.href).pathname;
        if(path==='/telemetry/agents'&&pdfFixture.working)return Promise.resolve(Response.json({agents:[work]}));
        if(path!=='/telemetry/prompt-attachment')return fetchBefore(input,options);
        pdfFixture.uploads++;
        return new Promise(resolve=>{pdfFixture.release=()=>resolve(
          Response.json({ok:true,path:'./.orrery-input-files/'+'a'.repeat(32)+'.txt'}));});
      };
      pdfFixture.startWork=()=>{pdfFixture.working=true;pdfFixture.polled=pollAgents();return pdfFixture.polled;};
      // Hold the encoded file until the roster has reported the new turn.
      if(PHASE==='encode')FileReader.prototype.readAsDataURL=function(file){
        if(file.name!=='orrery-document-notes.txt')return encode.call(this,file);
        FileReader.prototype.readAsDataURL=encode;
        pdfFixture.startWork().then(()=>encode.call(this,file));
      };
      stagePdfNote(2,'Quoted text');
      const note=document.querySelector('.conversation-reply-note textarea');
      note.value='x'.repeat(5000);note.dispatchEvent(new Event('input',{bubbles:true}));
    })()""".replace('PHASE', repr(phase)))
    wait('!promptSendBtn.disabled && readerReply.document.quotes.every(n=>n.isCurrent())')
    assert js("desktopNotePlan(readerReply.document,promptInput.value).mode") == 'attachment'
    js('promptSendBtn.click()')
    if phase == 'save':
        wait('pdfFixture.uploads===1')
        js('pdfFixture.startWork()')
        js('pdfFixture.release()')
    wait('!promptBusy && pdfFixture.polled!==null')
    assert js("currentAgentNamed('ReviewFixture').act_state") == 'work'
    assert js('pdfFixture.uploads') == uploads
    assert not js("packets.some(p=>['submit-prompt','steer-prompt'].includes(p.type))")
    assert js("document.querySelector('.conversation-reply-note textarea').value.length") == 5000
