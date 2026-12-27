"""Reader Markdown images use the validated local preview route."""
import json
from pathlib import Path
import sys

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from conversation_preview import PreviewUnavailable, clicked_path
from test_conversation_review_regressions import cockpit, stable_roster


def reply(path):
    try:
        return {'ok': True, **clicked_path(path)}
    except PreviewUnavailable as error:
        return {'ok': False, 'error': str(error)}


def prepare(cockpit, text, previews, *, delayed=False, report=None, document_media=None):
    js, wait, client, _, enable = cockpit
    stable_roster(js)
    js('window.fixtures='+json.dumps(previews)+';window.reportPath='+json.dumps(report)+';window.delayImage='+json.dumps(delayed)+
       ';window.documentFixtures='+json.dumps(document_media or {})+''';
      window.previewPosts=[];window.documentFetches=[];window.originalFixtureFetch=window.fetch;
      window.fetch=(url,options)=>{
        if(typeof url==='string'&&url.startsWith('/telemetry/conversation/markdown-media?')){
          const params=Object.fromEntries(new URL(url,location.href).searchParams);
          documentFetches.push(params);
          const fixture=documentFixtures[params.target];
          if(!fixture)return Promise.resolve(new Response(null,{status:400,headers:{'X-Orrery-Preview-Error':'preview_not_found'}}));
          const response=new Response(JSON.stringify(fixture));
          if(params.target===window.heldTarget)return pictureGate.then(()=>response);
          return Promise.resolve(response);
        }
        if(url==='/telemetry/conversation/path-image'){
          const payload=JSON.parse(options.body);
          const {method,signal,backgroundPreview}=options;
          previewPosts.push({method,signal,payload,backgroundPreview,userRequest:OrreryConversation.userRequest(url,options)});
          const data=fixtures[payload.path];
          const result=()=>new Response(JSON.stringify(data),{status:data.ok?200:400});
          if(delayImage)return new Promise(resolve=>window.finishImage=()=>resolve(result()));
          return Promise.resolve(result());
        }
        if(url==='/telemetry/conversation/path-probe'){
          const paths=JSON.parse(options.body).texts.map(text=>text===reportPath?{shown:text,path:text}:null);
          return Promise.resolve(new Response(JSON.stringify({ok:true,paths})));
        }
        return originalFixtureFetch(url,options);
      };
      const _origPathRequest=OrreryConversationSource.Source.prototype.pathRequest;
      OrreryConversationSource.Source.prototype.pathRequest=function(...args){
        this.fetcher=window.fetch.bind(window);
        return _origPathRequest.apply(this,args);
      };
      const _origDocumentMedia=OrreryConversationSource.Source.prototype.documentMedia;
      OrreryConversationSource.Source.prototype.documentMedia=function(...args){
        this.fetcher=window.fetch.bind(window);
        return _origDocumentMedia.apply(this,args);
      };
    ''')
    enable(count=1)
    js('conversationView.close();window.fixtureText='+json.dumps(text)+''';
      OrreryConversationSource.Source.prototype.read=async()=>({provider:'codex',mode:'cursor',after:'tail',events:[{
        id:'markdown-image',kind:'text',role:'assistant',text:fixtureText,ts:'2026-11-23T13:00:00Z'
      }]});
      conversationView.open();''')
    wait("Boolean(document.querySelector('[data-event-id=markdown-image]'))")
    return js, wait, client


def test_inline_image_uses_validated_png_and_opens_the_existing_preview(cockpit, tmp_path, monkeypatch):
    monkeypatch.setenv('HOME', str(tmp_path))
    path = '~/Tall chart.png'
    missing = str(tmp_path / 'missing.png')
    oversize = tmp_path / 'over-limit.png'
    with oversize.open('wb') as out:
        out.truncate(8 * 1024 * 1024 + 1)
    Image.new('RGB', (650, 1200), '#83aacd').save(tmp_path / 'Tall chart.png')
    text = (f'![Tall chart](<{path}>)\n\n![Missing]({missing})\n\n![Too large]({oversize})'
            '\n\n![Remote chart](https://fixture.invalid/never.png)'
            '\n\n<img src="https://fixture.invalid/raw.png" onerror="window.rawImageRan=true">')
    js, wait, _ = prepare(cockpit, text, {value: reply(value) for value in (path, missing, str(oversize))})
    # The picture stays hidden until it is decoded.
    wait("(()=>{const image=document.querySelector('[data-markdown-image=\"Tall chart\"] img');"
         "return image?.naturalHeight>320&&!image.hidden&&previewPosts.length>=3})()")
    assert js("""(()=>{const link=document.querySelector('[data-markdown-image="Tall chart"]'),image=link.querySelector('img');
      const rect=image.getBoundingClientRect(),body=link.closest('.conversation-text');
      return image.alt==='Tall chart'&&image.src.startsWith('blob:')&&
        rect.height>0&&rect.height<=320&&rect.width<=body.clientWidth;
    })()""")
    assert js("document.querySelector('[data-markdown-image=Missing] .markdown-image-label').textContent") == f'Missing · {missing}'
    assert js("document.querySelector('[data-markdown-image=\"Too large\"] .markdown-image-label').textContent") == f'Too large · {oversize}'
    assert js("!document.querySelector('[data-markdown-image=Missing] img').hasAttribute('src')")
    assert js("!document.querySelector('[data-markdown-image=\"Too large\"] img').hasAttribute('src')")
    assert js("[...document.querySelectorAll('.conversation-text a[href^=https]')].some(a=>a.textContent==='Remote chart · https://fixture.invalid/never.png')")
    assert '<img src="https://fixture.invalid/raw.png" onerror="window.rawImageRan=true">' in js("document.querySelector('.conversation-text').textContent")
    assert js("!document.querySelector('.conversation-text img[onerror]')&&!window.rawImageRan")
    assert js("performance.getEntriesByType('resource').every(entry=>!entry.name.startsWith('https://fixture.invalid/'))")
    assert js("previewPosts.every(call=>call.method==='POST'&&Object.keys(call.payload).join(',')==='path')")
    assert js('previewPosts.every(call=>call.backgroundPreview===true&&!call.userRequest)')

    js("document.querySelector('[data-markdown-image=\"Tall chart\"]').click()")
    wait("document.querySelector('.conversation-preview-image')?.naturalHeight>0")
    assert js("document.querySelector('.conversation-preview-title').textContent") == 'Tall chart.png'
    assert js('previewPosts.at(-1).payload.path') == path
    assert js('previewPosts.at(-1).userRequest')
    js("document.querySelector('[data-markdown-image=Missing]').click()")
    wait("document.querySelector('.conversation-preview-notice')?.textContent.length>0")
    assert js("document.querySelector('.conversation-preview-text').textContent") == missing


def test_local_images_in_markdown_file_preview_share_the_same_action(cockpit, tmp_path):
    path = str(tmp_path / 'chart.png')
    report = str(tmp_path / 'report.md')
    Image.new('RGB', (640, 400), '#61c1ab').save(path)
    document = 'a' * 32
    previews = {report: {'ok': True, 'kind': 'text', 'document': document,
                         'text': '# Report\n\n![[chart.png|300x200]]\n\n![[missing.png]]\n\n'
                                 '![Remote](https://fixture.invalid/never.png)'}}
    js, wait, _ = prepare(cockpit, f'[Report]({report})', previews, report=report, document_media={'chart.png': reply(path)})
    wait("Boolean(document.querySelector('.conversation-text [data-local-path]'))")
    js("document.querySelector('.conversation-text [data-local-path]').click()")
    wait("(()=>{const image=document.querySelector('.conversation-preview-markdown [data-document-embed] img');"
         "return image?.naturalWidth===640&&!image.hidden})()")
    wait("document.querySelector('[data-document-embed][title=\"missing.png\"]').textContent.includes('Not found')")
    assert js("""(()=>{const r=document.querySelector('[data-document-embed] img').getBoundingClientRect();
      return [r.width,r.height];})()""") == [300, 200]
    # An opened file shows web images too (#299). They load lazily, so that request may have left by now.
    assert js("performance.getEntriesByType('resource').every(entry=>!entry.name.startsWith('https://fixture.invalid/')||entry.name==='https://fixture.invalid/never.png')")
    js("document.querySelector('.conversation-preview-markdown [data-document-embed] img').click()")
    wait("document.querySelector('.conversation-preview-image')?.naturalWidth===640")
    assert js('previewPosts.map(call=>call.payload.path)') == [report]
    assert js('documentFetches.filter(call=>call.target==="chart.png")') == [
        {'document': document, 'target': 'chart.png', 'wiki': '1'},
        {'document': document, 'target': 'chart.png', 'wiki': '1'},
    ]


def test_closing_reader_aborts_a_pending_markdown_image(cockpit, tmp_path):
    path = str(tmp_path / 'chart.png')
    Image.new('RGB', (640, 400), '#61c1ab').save(path)
    js, wait, _ = prepare(cockpit, f'![Chart]({path})', {path: reply(path)}, delayed=True)
    wait('Boolean(window.finishImage)')
    js("""window.createdImages=0;const create=URL.createObjectURL.bind(URL);
      URL.createObjectURL=blob=>{createdImages++;return create(blob);};
      conversationView.close();finishImage();""")
    assert js('previewPosts[0].signal.aborted')
    assert js('createdImages') == 0


def test_extensionless_http_image_loads_in_the_open_markdown_document(cockpit, tmp_path):
    report = str(tmp_path / 'report.md')
    remote = 'http://fixture.invalid/document?format=png'
    image = f'![Chart]({remote})'
    previews = {report: {'ok': True, 'kind': 'text', 'text': '# Report\n\n'+image}}
    js, wait, _ = prepare(cockpit, f'{image}\n\n[Report]({report})', previews, report=report)
    assert js("!document.querySelector('.conversation-text img')&&performance.getEntriesByName("+json.dumps(remote)+").length===0")
    js("""(() => {
      window.remoteImageRequests=[];
      const original=Object.getOwnPropertyDescriptor(HTMLImageElement.prototype,'src');
      Object.defineProperty(HTMLImageElement.prototype,'src',{...original,set(src){
        if(src===remoteTarget){
          remoteImageRequests.push({src,policy:this.referrerPolicy,loading:this.loading});
          return original.set.call(this,'data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7');
        }
        return original.set.call(this,src);
      }});
    })()""".replace('remoteTarget', json.dumps(remote)))
    wait("Boolean(document.querySelector('.conversation-text [data-local-path]'))")
    js("document.querySelector('.conversation-text [data-local-path]').click()")
    wait("document.querySelector('.conversation-preview-markdown img')?.naturalWidth===1")
    assert js('remoteImageRequests') == [{'src':remote, 'policy':'no-referrer', 'loading':'lazy'}]


DOCUMENT = "document.querySelector('.conversation-preview-content')"
NOTE = "[...document.querySelectorAll('.conversation-preview-markdown p')].find(p=>p.textContent.startsWith('Line 8.'))"


def long_document(cockpit, tmp_path, monkeypatch, *, hold_chart=None):
    """A Markdown file with ten tall pictures by absolute path, each followed by text."""
    monkeypatch.setenv('HOME', str(tmp_path))
    report, pictures, parts = str(tmp_path / 'report.md'), {}, ['# Report']
    for index in range(10):
        path = str(tmp_path / f'chart-{index}.png')
        Image.new('RGB', (600, 300), (20 * index, 120, 160)).save(path)
        pictures[path] = reply(path)
        parts += [f'![Chart {index}]({path})', f'Line {index}. ' + 'More text. ' * 40]
    previews = {report: {'ok': True, 'kind': 'text', 'document': 'a' * 32, 'document_path': report, 'text': '\n\n'.join(parts)}}
    js, wait, client = prepare(cockpit, f'[Report]({report})', previews, report=report, document_media=pictures)
    if hold_chart is not None:
        # Nearby images can be requested as soon as the document opens.
        js("window.heldTarget=" + json.dumps(str(tmp_path / f'chart-{hold_chart}.png')) +
           ";window.pictureGate=new Promise(resolve=>window.releasePicture=resolve);void 0")
    wait("Boolean(document.querySelector('.conversation-text [data-local-path]'))")
    js("document.querySelector('.conversation-text [data-local-path]').click()")
    wait("document.querySelector('.conversation-preview-markdown [data-document-embed] img')?.naturalWidth===600")
    return js, wait, client


def scroll_through(js, wait):
    for index in range(10):
        js(f"document.querySelectorAll('.conversation-preview-markdown [data-document-embed]')[{index}].scrollIntoView()")
        wait(f"document.querySelectorAll('.conversation-preview-markdown [data-document-embed] img')[{index}].getBoundingClientRect().height>200")


def test_closing_a_picture_returns_to_its_place_in_the_document(cockpit, tmp_path, monkeypatch):
    js, wait, client = long_document(cockpit, tmp_path, monkeypatch)
    scroll_through(js, wait)
    js(NOTE + ".scrollIntoView()")
    wait("document.querySelector('img[alt=\"Chart 9\"]').getBoundingClientRect().height>200")
    place = js(f"{NOTE}.getBoundingClientRect().top")
    for close in ('button', 'Escape'):
        js("document.querySelector('img[alt=\"Chart 9\"]').click()")
        wait("document.querySelector('.conversation-preview-image')?.naturalWidth===600")
        assert not js("Boolean(document.querySelector('.conversation-preview-back'))")
        if close == 'button':
            js("document.querySelector('.conversation-preview-close').click()")
        else:
            for kind in ('keyDown', 'keyUp'):
                client.call('Input.dispatchKeyEvent', type=kind, key='Escape', code='Escape', windowsVirtualKeyCode=27)
        wait("Boolean(document.querySelector('.conversation-preview-markdown'))")
        wait("document.querySelector('img[alt=\"Chart 9\"]')?.getBoundingClientRect().height>200")
        assert abs(js(f"{NOTE}.getBoundingClientRect().top") - place) <= 1
    js("document.querySelector('.conversation-preview-close').click()")
    assert js("document.querySelector('.conversation-preview').hidden")


def test_pictures_leaving_and_entering_do_not_move_the_document(cockpit, tmp_path, monkeypatch):
    js, wait, _ = long_document(cockpit, tmp_path, monkeypatch)
    scroll_through(js, wait)
    height = js(DOCUMENT + '.scrollHeight')
    js(DOCUMENT + '.scrollTop=0')
    wait("!document.querySelector('img[alt=\"Chart 9\"]').hasAttribute('src')")
    assert js(DOCUMENT + '.scrollHeight') == height
    # Look right after each picture is shown again, before the browser draws a frame.
    js("""window.heights=new Set();new MutationObserver(()=>heights.add(document.querySelector('.conversation-preview-content').scrollHeight))
      .observe(document.querySelector('.conversation-preview-markdown'),{subtree:true,attributeFilter:['hidden']})""")
    scroll_through(js, wait)
    assert js('[...heights]') == [height]


def test_a_picture_loading_above_keeps_the_text_being_read(cockpit, tmp_path, monkeypatch):
    js, wait, _ = long_document(cockpit, tmp_path, monkeypatch, hold_chart=4)
    line = NOTE.replace('Line 8.', 'Line 4.')
    js(line + ".scrollIntoView();" + DOCUMENT + ".scrollTop-=30")
    wait("documentFetches.some(call=>call.target===heldTarget)")
    assert js("document.querySelector('img[alt=\"Chart 4\"]').getBoundingClientRect().height===0")
    assert js("document.querySelector('img[alt=\"Chart 4\"]').parentElement.getBoundingClientRect().top<" + DOCUMENT + '.getBoundingClientRect().top')
    place = js(f"{line}.getBoundingClientRect().top")
    js("releasePicture()")
    wait("document.querySelector('img[alt=\"Chart 4\"]').getBoundingClientRect().height>200")
    assert abs(js(f"{line}.getBoundingClientRect().top") - place) <= 1


def test_a_picture_leaving_the_conversation_keeps_its_height(cockpit, tmp_path, monkeypatch):
    monkeypatch.setenv('HOME', str(tmp_path))
    path = str(tmp_path / 'chart.png')
    Image.new('RGB', (600, 300), '#61c1ab').save(path)
    text = f'![Chart]({path})\n\n' + 'More text.\n\n' * 120
    js, wait, _ = prepare(cockpit, text, {path: reply(path)})
    wait("document.querySelector('.conversation-panel').dataset.conversationLayout==='settled'")
    js("document.querySelector('.conversation-scroll').dispatchEvent(new WheelEvent('wheel'));document.querySelector('.conversation-scroll').scrollTop=0")
    wait("document.querySelector('img[alt=Chart]')?.getBoundingClientRect().height>100")
    height = js("document.querySelector('.conversation-text').offsetHeight")
    js("document.querySelector('.conversation-scroll').scrollTop=2500")
    wait("!document.querySelector('img[alt=Chart]').hasAttribute('src')")
    assert js("document.querySelector('.conversation-text').offsetHeight") == height
