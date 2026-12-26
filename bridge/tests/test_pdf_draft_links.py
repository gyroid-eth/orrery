"""Two Markdown pages; the relative link name is identical in two folders."""
import time,json,pytest
from test_conversation_pdf_edit import cockpit, pdf_edit
from test_pdf_drafts import CLOSE,EDITOR,TYPE
from test_pdf_draft_isolation import log,MARK
def test_relative_links(pdf_edit):
    js,wait,client,drag,at=pdf_edit
    js(CLOSE)
    js('conversationView.close()')
    client.call('Emulation.setDeviceMetricsOverride',width=1550,height=1250,deviceScaleFactor=1,mobile=False)
    js("""(()=>{
        const s=OrreryConversationSource.Source.prototype;
        s.read=async name=>({ok:true,agent:name,mode:'cursor',before:'start',after:'end',
          events:[{id:'linkpair',kind:'text',role:'assistant',text:'Notes',references:['a','b'].map(k=>({id:k.repeat(32),label:k+'.md',kind:'file'}))}]});
        s.reference=async id=>({ok:true,kind:'text',text:'# Note\\n\\n[[report.pdf#page=1]]',document:id,document_path:'/fixture/'+id[0]+'/'+id[0]+'.md'});
        s.documentLinks=async(id,links)=>({available:links.map(x=>true)});
        s.documentNote=async x=>({kind:'pdf',mime:'application/pdf',label:'report.pdf',location:x.document.repeat(2)});
        s.documentMedia=async x=>({url:'/telemetry/conversation/markdown-media?media='+x.document,mime:'application/pdf'});
        s.pathRequest=async(path,body)=>{edit.requests.push(body);return {...editPages[body.pdf_page-1],pdf_version:body.document[0].repeat(64)}};
    })()""")
    js('conversationView.open()')
    wait("document.querySelectorAll('.conversation-files .conversation-file').length===2")
    def show(i):
        js(f"document.querySelectorAll('.conversation-files .conversation-file')[{i}].click()")
        wait("document.querySelector('.conversation-preview-markdown a:not([aria-disabled])')!==null")
        js("document.querySelector('.conversation-preview-markdown a').click()")
        wait("document.querySelector('.conversation-preview-add-pdf-note')!==null")
    show(0)
    js("""document.querySelector('.conversation-preview-add-pdf-note').click();
""")
    wait("""document.querySelector('[data-page="1"] img')?.naturalWidth===600""")
    js("document.querySelector('.conversation-pdf-region-scroll').scrollIntoView({block:'center'})")
    time.sleep(.12)
    js("document.querySelector('.conversation-pdf-region-scroll').scrollTop=0")
    time.sleep(.15)
    print('HIT',js("""(()=>{const s=document.querySelector('.conversation-pdf-region-scroll'),r=document.querySelector('.conversation-pdf-region-surface').getBoundingClientRect();return [s.getBoundingClientRect().toJSON(),r.toJSON(),document.elementFromPoint(r.x+55,r.y+75)?.className]})()"""),flush=True)
    drag(1,(1750,1450),(4150,2300))
    wait(f"!{EDITOR}.hidden")
    js(f"{TYPE}.value='{MARK}';{TYPE}.dispatchEvent(new Event('input',{{bubbles:true}}))")
    js(CLOSE)
    show(1)
    js("document.querySelector('.conversation-preview-add-pdf-note').click()")
    wait("""document.querySelector('[data-page="1"] img')?.naturalWidth===600""")
    time.sleep(.45)
    state=js(f"""[{EDITOR}?.hidden,{TYPE}?.value,{EDITOR}?.querySelector('.conversation-pdf-region-add')?.disabled,
        document.querySelector('.conversation-pdf-region-status')?.textContent,document.querySelector('.conversation-preview-add-pdf-note').getAttribute('aria-expanded'),
        edit.requests.filter(r=>r.document).map(r=>r.document[0])]""")
    log('wiki other version',state)
    assert state[1]!=MARK
    js(CLOSE);show(0)
    wait(f"{EDITOR}?.hidden===false&&{TYPE}.value==={MARK!r}")



def test_the_link_now_leads_to_another_file(pdf_edit):
    """#222: pages come from a link that is resolved again each time."""
    js,wait,client,drag,at=pdf_edit
    js(CLOSE)
    js('conversationView.close()')
    client.call('Emulation.setDeviceMetricsOverride',width=1550,height=1250,deviceScaleFactor=1,mobile=False)
    js("""(()=>{
        const s=OrreryConversationSource.Source.prototype;
        window.target='1';window.served=null;  // served: where pages resolve after the preview opened
        s.read=async name=>({ok:true,agent:name,mode:'cursor',before:'start',after:'end',
          events:[{id:'moved',kind:'text',role:'assistant',text:'Notes',references:[{id:'a'.repeat(32),label:'a.md',kind:'file'}]}]});
        s.reference=async()=>({ok:true,kind:'text',text:'# Note\\n\\n[[report.pdf#page=1]]',document:'a'.repeat(32),document_path:'/fixture/a/a.md'});
        s.documentLinks=async(id,links)=>({available:links.map(()=>true)});
        s.documentNote=async()=>({kind:'pdf',mime:'application/pdf',label:'report.pdf',location:target.repeat(64)});
        s.documentMedia=async()=>({url:'/telemetry/conversation/markdown-media?media='+target,mime:'application/pdf'});
        s.pathRequest=async(path,body)=>{const now=served||target;return body.pdf_version?{ok:body.pdf_version===now.repeat(64)}:
          {...editPages[body.pdf_page-1],pdf_version:now.repeat(64),location:now.repeat(64)}};
    })()""")
    js('conversationView.open()')
    wait("document.querySelectorAll('.conversation-files .conversation-file').length===1")

    def open_link():
        js("document.querySelector('.conversation-files .conversation-file').click()")
        wait("document.querySelector('.conversation-preview-markdown a:not([aria-disabled])')!==null")
        js("document.querySelector('.conversation-preview-markdown a').click()")
        wait("document.querySelector('.conversation-preview-add-pdf-note')!==null")

    def pages():
        js("""document.querySelector('.conversation-preview-add-pdf-note').click();
""")

    loaded="""document.querySelector('[data-page="1"] img')?.naturalWidth===600"""
    refused="document.querySelector('.conversation-pdf-region-status')?.textContent.includes('Reopen the PDF')"
    open_link();pages();wait(loaded)
    js("document.querySelector('.conversation-pdf-region-scroll').scrollIntoView({block:'center'})")
    time.sleep(.12)
    js("document.querySelector('.conversation-pdf-region-scroll').scrollTop=0")
    time.sleep(.15)
    drag(1,(1750,1450),(4150,2300))
    wait(f"!{EDITOR}.hidden")
    js(f"{TYPE}.value='{MARK}';{TYPE}.dispatchEvent(new Event('input',{{bubbles:true}}))")
    js(CLOSE)
    # The unfinished note opens the pages by itself; the link has moved meanwhile.
    js("served='2'")
    open_link()
    wait(refused)
    assert js("document.querySelector('.conversation-pdf-region-surface img')===null")
    # The text was not used up: it comes back once the link leads to its file again.
    js(CLOSE);js("served=null");open_link()
    wait(f"{EDITOR}?.hidden===false&&{TYPE}.value==={MARK!r}")
    # Opened again after the move, the view and its drafts are for the new file.
    js(CLOSE);js("target='2'");open_link();pages()
    wait(loaded)
    assert js(f"!{EDITOR}||{EDITOR}.hidden")
