"""Edit PDF: select text or an area beside the conversation, comment there, send many at once."""
import base64
import json
import struct
import zlib

import pytest

from test_conversation_review_regressions import cockpit, stable_roster

WIDTH, HEIGHT, PAGES = 600, 800, 3


def white_png():
    def chunk(kind, data):
        return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data))
    rows = (b'\0' + b'\xff' * WIDTH * 3) * HEIGHT
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', WIDTH, HEIGHT, 8, 2, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(rows)) + chunk(b'IEND', b''))


def page_text(page):
    """Two columns of 20 lines, in the reader's order: all of the left, then the right."""
    lines, start = [], 0
    for side, x0 in (('左', 800), ('右', 5200)):
        for row in range(20):
            text = f'{side}段の{row + 1:02}行目{page}頁の本文。'
            y0 = 800 + row * 400
            step = 4000 // len(text)
            lines.append(dict(text=text, start=start, box=[x0, y0, x0 + step * len(text), y0 + 200],
                              x=[x0 + step * i for i in range(len(text))]))
            start += len(text)
    return lines


def note_pages():
    png = base64.b64encode(white_png()).decode()
    return [dict(ok=True, kind='pdf-page', mime='image/png', data=png, page=page, width=WIDTH, height=HEIGHT,
                 pdf_version='c' * 64, pages=PAGES, lines=page_text(page)) for page in range(1, PAGES + 1)]


@pytest.fixture
def pdf_edit(cockpit):
    js, wait, client, _, enable = cockpit
    client.call('Page.bringToFront')
    # The fixture clears storage in every new document. In the PDF frame, which has
    # the page's origin, that would switch the Reader off at the next roster poll.
    client.call('Page.removeScriptToEvaluateOnNewDocument', identifier=js.storage_bootstrap)
    wait('!document.hidden')
    stable_roster(js)
    enable(count=1)
    client.call("Emulation.setDeviceMetricsOverride",width=1800,height=1050,deviceScaleFactor=1,mobile=False)
    js("conversationView.close()")
    js("window.editPages=" + json.dumps(note_pages()))
    js("(async()=>{await hostPlatformReady;hostPlatform={...hostPlatform,host:'mac'};})()")
    js("""(() => {
      rosterAnnotationEpoch++;
      const agent={name:'ReviewFixture',program:'codex',provider:'openai',running:true,
        act_state:'wait',history_binding:'bound',transcript_path:'/fixture/one.jsonl'};
      liveRosterAgents=[agent];currentAgents=[agent];
      sessionGroups.get('ReviewFixture').incarnation='b'.repeat(32);
      window.edit={requests:[],uploads:[],sends:0};
      const prior=window.fetch;
      window.fetch=(input,options)=>{
        const url=new URL(typeof input==='string'?input:input.url,location.href);
        if(url.pathname.startsWith('/telemetry/agents'))return Promise.resolve(Response.json({agents:currentAgents.map(a=>({...a}))}));
        if(url.pathname==='/telemetry/prompt-attachment'){
          edit.uploads.push(JSON.parse(options.body));
          return Promise.resolve(Response.json({ok:true,path:'./.orrery-input-files/'+'a'.repeat(32)+'.txt'}));
        }
        return prior(input,options);
      };
      renderRoster();
      document.addEventListener('oc:prompt-submitted',event=>{if(event.detail.name==='ReviewFixture')edit.sends++;});
      const source=OrreryConversationSource.Source.prototype,media='m'.repeat(32);
      source.read=async(name)=>({ok:true,agent:name,mode:'cursor',before:'start',after:'end',
        events:[{id:'pdf',kind:'text',role:'assistant',text:'Paper',
          references:name==='OtherFixture'?[{id:'b'.repeat(32),label:'paper.pdf',kind:'file',pdf_location:'b'.repeat(64)}]:Array.from({length:window.docN||2},(_,i)=>({id:String.fromCharCode(97+(i?i+1:0)).repeat(32),label:i===0||i===1&&!window.differentName?'paper.pdf':'other'+i+'.pdf',kind:'file',pdf_location:String.fromCharCode(97+(i?i+1:0)).repeat(64)}))}]});
      source.reference=async(id)=>({ok:true,kind:'pdf',mime:'application/pdf',media:id,location:id[0].repeat(64),label:id[0]==='a'||id[0]==='b'||id[0]==='c'&&!window.differentName?'paper.pdf':'other'+(id.charCodeAt(0)-98)+'.pdf'});
      source.documentMedia=async(token)=>({url:'/telemetry/conversation/markdown-media?media='+token.media,mime:'application/pdf'});
      source.pathRequest=async(path,body)=>{
        edit.requests.push(body);
        if(path!=='/telemetry/conversation/markdown-note'||!body.media)throw Error('Wrong grant');
        const digest=window.signatures?.[body.media[0]]||'c'.repeat(64);
        if(body.pdf_version)return {ok:body.pdf_version===digest};
        return {...editPages[body.pdf_page-1],pdf_version:digest};
      };
    })()""")
    js("conversationView.open()")
    wait("document.querySelector('.conversation-files .conversation-file') !== null")
    js("document.querySelector('.conversation-files .conversation-file').click()")
    wait("document.querySelector('.conversation-preview iframe') !== null")

    def mouse(kind, x, y, down=True):
        client.call('Input.dispatchMouseEvent', type=kind, x=x, y=y, clickCount=1,
                    button='left', buttons=1 if down else 0)

    def at(page, x, y):
        """Viewport position of a page point in 0..10000 units."""
        spot = js(f"""(() => {{
          const r=document.querySelector('.conversation-pdf-region-surface[data-page="{page}"]').getBoundingClientRect();
          return [r.left+r.width*{x}/10000,r.top+r.height*{y}/10000];
        }})()""")
        return spot

    def drag(page, start, end):
        mouse('mousePressed', *at(page, *start))
        mouse('mouseMoved', *at(page, *[(a + b) / 2 for a, b in zip(start, end)]))
        mouse('mouseMoved', *at(page, *end))
        mouse('mouseReleased', *at(page, *end), down=False)

    js("document.querySelector('.conversation-preview-add-pdf-note').click()")
    wait("document.querySelectorAll('.conversation-pdf-region-surface').length===" + str(PAGES))
    wait("document.querySelector('[data-page=\"1\"] img').naturalWidth===" + str(WIDTH))
    js("edit.frame=document.querySelector('.conversation-preview iframe')")
    yield js, wait, client, drag, at
