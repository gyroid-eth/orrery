"""Exercise the desktop Reader with generated history and previews only."""
import base64
import json
from pathlib import Path

import pytest

from page_reload import reload_page
from test_conversation_input_images import png
from test_conversation_pdf_page import small_pdf
from test_conversation_review_regressions import cockpit, stable_roster
from test_mesh_preview import OBJ, record


def reader(cockpit, *, reload=False):
    js, wait, client, _, enable = cockpit
    client.call('Page.bringToFront')
    if reload:
        client.call('Page.removeScriptToEvaluateOnNewDocument', identifier=js.storage_bootstrap)
        reload_page(client, "typeof conversationView!=='undefined'&&typeof createPane==='function'")
        js("clearTimeout(reconnectTimer);scheduleReconnect=()=>{}")
    wait('!document.hidden')
    stable_roster(js)
    enable(count=1)
    js("""conversationView.close();
      window.files={scope:'a'.repeat(64),prefix:'1'.repeat(24),reads:[],opened:[],refs:[
        {label:'Research.md',kind:'file',file_pin_key:'b'.repeat(64),id:'M'.repeat(32)},
        {label:'Samples.csv',kind:'file',file_pin_key:'c'.repeat(64),id:'C'.repeat(32)}]};
      files.row={id:'120',role:'assistant',kind:'text',text:'The notes and measurements are ready.',references:files.refs};
      files.tail={id:'500',role:'assistant',kind:'text',text:'Latest message.'};
      files.page=events=>({events,mode:'cursor',after:files.prefix+':600',before:files.prefix+':120',
        file_pin_scope:files.scope,has_older:false,has_newer:false});
      files.source=OrreryConversationSource.Source.prototype;
      files.source.read=async(name,options)=>{
        if(options.after===files.prefix+':120'){
          files.reads.push(options.limit);
          if(files.hold)await new Promise(done=>files.finish=done);
          return files.page([files.row]);
        }
        if(options.after)return {...files.page([]),unchanged:true};
        return files.page(files.older?[files.tail]:[files.row,files.tail]);
      };
      files.source.reference=async id=>{
        files.opened.push(id);
        return {kind:'text',text:id.startsWith('M')?'# Research':'updated sample'};
      };
    """)
    if reload:
        js("files.refs[1].id='N'.repeat(32);files.older=true;files.prefix='9'.repeat(24)")
    js('conversationView.open()')
    wait("document.querySelector('[data-event-id=\"500\"]')!==null")
    return js, wait


def pin(js, wait, index=0, ready=None):
    js(f"document.querySelectorAll('.conversation-files .conversation-file')[{index}].click()")
    wait_preview(js, wait, ready)
    assert js("!!document.querySelector('.conversation-file-pin-action')"), 'The open file cannot be pinned'
    js.press('.conversation-file-pin-action')
    js.press('.file-pin-menu:popover-open button:first-child')
    assert js("document.querySelector('.conversation-file-pin-action').getAttribute('aria-pressed')") == 'true'
    js.press('.conversation-preview-close')


def wait_preview(js, wait, ready):
    if ready is None:
        wait("document.querySelector('.conversation-preview-content')?.textContent.includes('Loading preview')===false")
        return
    message = "document.querySelector('.conversation-preview-content')?.textContent"
    wait(f"{ready}||/unavailable|invalid|failed|unsupported/i.test({message})")
    # Only the 3D view says this, on a machine without WebGL 2.
    if js(message) == 'WebGL 2 unavailable.':
        pytest.skip('WebGL 2 unavailable in this browser')
    assert js(ready), js(message)


def test_escape_closes_pin_menu_before_preview(cockpit):
    js, wait = reader(cockpit)
    js.press('.conversation-files .conversation-file')
    wait_preview(js, wait, None)
    js.press('.conversation-file-pin-action')
    assert js("document.activeElement.matches('.file-pin-menu:popover-open button')")

    def escape():
        for event in ('keyDown', 'keyUp'):
            cockpit[2].call('Input.dispatchKeyEvent', type=event, key='Escape', windowsVirtualKeyCode=27)

    escape()
    assert js("!document.querySelector('.file-pin-menu:popover-open')")
    assert js("document.activeElement.matches('.conversation-preview:not([hidden]) .conversation-file-pin-action')")
    escape()
    wait("!document.querySelector('.conversation-preview:not([hidden])')")


def test_multiple_files_reload_reauthorize_and_unpin(cockpit):
    js, wait = reader(cockpit)
    assert js("!document.querySelector('.conversation-file-pin')")
    pin(js, wait)
    assert js("document.querySelector('.conversation-file-pin span').textContent") == 'Research.md'
    pin(js, wait, 1)
    assert js("document.querySelectorAll('.conversation-file-pin:not([hidden])').length") == 1
    assert js("[...document.querySelectorAll('.conversation-file-pin [data-demo-path]')].map(n=>n.textContent)") == [
        'Research.md', 'Samples.csv']
    # Another tab saving the same pin repaints the row without taking the focus.
    js("""document.querySelector('.conversation-file-pin button').focus();
        dispatchEvent(new StorageEvent('storage',{key:'oc-pinned-file:'+files.scope}))""")
    assert js("document.activeElement===document.querySelector('.conversation-file-pin button')")
    stored = js("localStorage.getItem('oc-pinned-file:'+files.scope)")
    assert json.loads(stored) == [{'row': '120', 'label': 'Research.md', 'key': 'b' * 64},
                                  {'row': '120', 'label': 'Samples.csv', 'key': 'c' * 64}]
    js, wait = reader(cockpit, reload=True)
    assert js("!document.querySelector('[data-event-id=\"120\"]')")
    assert js('files.reads') == []
    js.press('.conversation-file-pins > div:nth-child(2) button')
    wait("document.querySelector('.conversation-preview-text')?.textContent==='updated sample'")
    assert js('[files.reads,files.opened]') == [[1], ['N' * 32]]
    assert js("!document.querySelector('[data-event-id=\"120\"]')")
    assert js("document.querySelector('.conversation-file-pin [aria-current]').textContent") == 'Samples.csv'
    js.press('.conversation-file-pin-action')
    js.press('.file-pin-menu:popover-open button:first-child')
    js.press('.conversation-preview-close')
    assert js("document.querySelector('.conversation-file-pin span').textContent") == 'Research.md'
    js.press('.conversation-file-pin button:last-of-type')
    assert js("!document.querySelector('.conversation-file-pin')")
    assert js("localStorage.getItem('oc-pinned-file:'+files.scope)") is None
    js("""localStorage.setItem('oc-pinned-file:'+files.scope,
          JSON.stringify({row:'120',label:'Coastal-current-observations_R07.csv',key:'b'.repeat(64)}));
          dispatchEvent(new StorageEvent('storage',{key:'oc-pinned-file:'+files.scope}))""")
    assert js("""(()=>{const b=document.querySelector('.conversation-file-pins button');
        return b.title==='Coastal-current-observations_R07.csv'&&b.title===b.getAttribute('aria-label')
          &&b.textContent.includes('…');})()""")


def test_global_file_tab_reopens_only_on_demand(cockpit):
    js, wait = reader(cockpit)
    pin(js, wait, 1)
    js.press('.conversation-file-pins button')
    wait("!!document.querySelector('.conversation-file-pin-action')")
    js.press('.conversation-file-pin-action')
    js.press('.file-pin-menu:popover-open [aria-label=Tab]')
    wait("document.querySelector('.file-sheet .conversation-file-pin-action')?.dataset.location==='tab'")
    assert js("!!localStorage.getItem('oc-pinned-file:'+files.scope)")
    assert 'C' * 32 not in js("localStorage.getItem('oc-file-tabs-v1')")
    js, wait = reader(cockpit, reload=True)
    assert js('[files.reads,files.opened]') == [[], []]
    js.press('.file-tab button')
    wait("document.querySelector('.file-sheet .conversation-preview-text')?.textContent==='updated sample'")
    assert js('[files.reads,files.opened]') == [[1], ['N' * 32]]
    js.press('.file-sheet .conversation-preview-close')
    js("files.refs[1].file_pin_key='d'.repeat(64)")
    js.press('.file-tab button')
    wait("document.querySelector('.file-sheet-status')?.textContent.includes('unavailable')")
    js.press('.file-tab button:last-child')
    assert js("!document.querySelector('.file-tab')&&!!document.querySelector('.conversation-file-pins')")


def test_file_split_uses_existing_grid_and_preserves_conversation(cockpit):
    js, wait = reader(cockpit)
    agent = js('activeSession()')
    js("""const getFile=files.source.reference;
      files.source.reference=async id=>({...await getFile(id),document_path:'Research.md'})""")
    for index in range(2):
        js(f"document.querySelectorAll('.conversation-files .conversation-file')[{index}].click()")
        wait("!!document.querySelector('.conversation-file-pin-action')")
        js.press('.conversation-file-pin-action')
        js.press('.file-pin-menu:popover-open [aria-label=Split]')
        wait(f"document.querySelectorAll('.file-cell .conversation-preview-close').length==={index + 1}")
        assert js("splitSessions.slice()") == [agent]
        assert js("activeSession()") == agent
        assert js("document.querySelectorAll('.split-cell').length") == index + 2
    js("selectSplitPreset('main-left')")
    assert js("!!document.querySelector('.split-cell.main-span')")
    js.press('.file-cell .conversation-preview-close')
    wait("splitCount()===2")
    js.press('.file-tab button')
    wait("!!document.querySelector('.screen>.file-sheet .conversation-preview-close')")
    assert js("document.querySelectorAll('.tabs .active-session').length===1&&!!document.querySelector('.file-tab.active-session')")
    assert js("!!document.querySelector('.file-sheet .conversation-preview-edit-markdown')")
    assert js("!document.querySelector('.file-cell')")
    js.press('#splitChip')
    wait("!!document.querySelector('.file-cell .conversation-preview-close')")
    assert js("!!document.querySelector('.file-tab.split-member')&&!document.querySelector('.file-tab.active-session')")
    assert js("!!document.querySelector('.session-group .active-session')")
    js.press('.file-cell .conversation-preview-close')
    assert js("!splitVisible&&document.querySelectorAll('.file-tab').length===2")
    js.press('.file-tab button')
    wait("!!document.querySelector('.screen>.file-sheet .conversation-preview-close')")
    js("toggleSplitSession(activeSession())")
    wait("!!document.querySelector('.file-cell .conversation-preview-close')")
    assert js("splitCount()===2&&splitSessions.length===1")
    js("toggleSplitSession(activeSession())")
    assert js("splitCount()===1&&splitSessions.length===0&&!!document.querySelector('.file-cell')")
    js.press('.file-cell .conversation-preview-close')
    assert js("!splitVisible")


def test_legacy_pin_survives_adding_an_identically_named_file(cockpit):
    js, wait = reader(cockpit)
    js("""localStorage.setItem('oc-pinned-file:'+files.scope,
          JSON.stringify({row:'120',label:'Samples.csv',key:'b'.repeat(64)}));
          dispatchEvent(new StorageEvent('storage',{key:'oc-pinned-file:'+files.scope}))""")
    pin(js, wait, 1)
    assert js("[...document.querySelectorAll('.conversation-file-pins small')].map(s=>s.textContent)") == ['#1', '#2']
    js("document.querySelector('.conversation-file-pins button').focus()")
    for kind in ('keyDown', 'keyUp'):
        cockpit[2].call('Input.dispatchKeyEvent', type=kind, key='Delete', code='Delete')
    assert js("document.activeElement===document.querySelector('.conversation-file-pins button')")
    assert js("JSON.parse(localStorage.getItem('oc-pinned-file:'+files.scope)).map(p=>p.key)") == ['c' * 64]


def test_same_name_changed_grant_and_conversation_switch(cockpit):
    js, wait = reader(cockpit)
    pin(js, wait)
    js("files.refs[0].file_pin_key='d'.repeat(64);files.opened=[]")
    js.press('.conversation-file-pin button')
    wait("document.querySelector('.conversation-file-pin [role=status]')?.textContent.includes('original message')")
    assert js("files.opened") == []
    js("files.refs[0].file_pin_key='b'.repeat(64);files.hold=true")
    js.press('.conversation-file-pin button')
    wait("typeof files.finish==='function'")
    js("""conversationView.close();files.scope='f'.repeat(64);files.row.text='Other session.';
        conversationView.open();files.finish()""")
    wait("document.querySelector('.conversation-events').textContent.includes('Other session.')")
    assert js("!document.querySelector('.conversation-file-pin')&&document.querySelector('.conversation-preview').hidden")
    assert js("files.opened") == []
    js("conversationView.close();files.scope='a'.repeat(64);conversationView.open()")
    wait("document.querySelector('.conversation-file-pin:not([hidden]) span')?.textContent==='Research.md'")


def test_recorded_reply_image_and_plain_link(cockpit):
    js, wait = reader(cockpit)
    image = base64.b64encode(png()).decode()
    js(f"files.image={{kind:'image',mime:'image/png',data:'{image}',width:640,height:400}}")
    js("""conversationView.close();
        files.row.text='![Chart](/fixture/chart.png) [Other](/fixture/other.png)';
        files.row.markdown_images=[{target:'/fixture/chart.png',id:'I'.repeat(32),file_pin_key:'4'.repeat(64)}];
        files.source.probePaths=async texts=>texts.map(path=>path==='/fixture/other.png'?{shown:path,path}:null);
        files.source.pathPreview=async()=>files.image;
        files.source.reference=async id=>{files.opened.push(id);return files.image;};
        conversationView.open()""")
    for name, pinned in (('other', False), ('chart', True)):
        wait(f"""!!document.querySelector('a[data-local-path="/fixture/{name}.png"]')""")
        js(f"""document.querySelector('a[data-local-path="/fixture/{name}.png"]').click()""")
        wait("!!document.querySelector('.conversation-preview-image')")
        js.press('.conversation-file-pin-action')
        assert js("!!document.querySelector('.file-pin-menu:popover-open button:first-child[aria-label=ReviewFixture]')") is pinned
        if pinned:
            js.press('.file-pin-menu:popover-open button:first-child')
        js.press('.conversation-preview-close')
    js.press('.conversation-file-pin button')
    wait("!!document.querySelector('.conversation-preview-image')")
    assert js("files.opened.at(-1)") == 'I' * 32


def test_hiding_locations_hides_each_pinned_name_and_never_brings_one_back(cockpit):
    js, wait = reader(cockpit)
    # The second name reads like the mask of the first one, on the same button.
    js("conversationView.close();files.refs[1].label='[path]';conversationView.open()")
    wait("document.querySelectorAll('.conversation-files .conversation-file').length===2")
    js("""localStorage.setItem('orrery.demo-mode.v1','1');localStorage.setItem('orrery.demo-mask-locations.v1','1');
        const real=window.fetch;window.fetch=(url,options)=>url==='/telemetry/identity'
          ?Promise.resolve(Response.json({hosts:['fixture-host']})):real(url,options);
        document.head.append(Object.assign(document.createElement('script'),{src:'demo_mode.js'}));""")
    wait('OrreryDemo.on&&OrreryDemo.known')
    for index in range(2):
        pin(js, wait, index)
        assert js("""(()=>{const open=document.querySelector('.conversation-file-pin button');
            return [open.textContent,open.title,open.getAttribute('aria-label')];})()""") == [
            '[path]', 'Open pinned file', 'Open pinned file']
        assert 'Research' not in js("document.querySelector('.conversation-file-pin').outerHTML")


def test_image_heading_keeps_its_buttons_in_order_around_the_pin(cockpit):
    js, wait = reader(cockpit)
    image = base64.b64encode(png()).decode()
    js(f"files.image={{kind:'image',mime:'image/png',data:'{image}',width:640,height:400,image_version:'e'.repeat(64)}}")
    js("""conversationView.close();files.refs[0].label='0123456789abcdef0123456789abcdef.png';
        files.source.reference=async()=>files.image;conversationView.open()""")
    chip = "document.querySelector('.conversation-files .conversation-file')"
    wait(chip + "?.textContent.includes('abcdef.png')")
    js(chip + '.click()')
    wait_preview(js, wait, "!!document.querySelector('.conversation-file-pin-action')")
    # Images have no Read aloud. The pin goes in front of Reveal and moves nothing else.
    for width in (180, 240, 460, 306):
        assert js("""(() => {
          const head=document.querySelector('.conversation-preview-head'),title=head.querySelector('h3');
          head.closest('.conversation-preview').style.cssText='flex:none;width:%dpx';
          const rows=new Set([...head.querySelectorAll('button')].map(b=>b.offsetTop));
          return rows.size===1&&title.title===files.refs[0].label&&title.clientHeight<36&&
            head.offsetHeight<95&&head.scrollWidth<=head.clientWidth+1;
        })()""" % width)
    assert js("""[...document.querySelectorAll('.conversation-preview-head .oc-tray > button')]
        .map(button=>button.getAttribute('aria-label'))""") == [
        'Reply with reference', 'Add notes', 'Full screen', 'Pin file',
        'Reveal in file manager', 'Close preview']


@pytest.mark.parametrize('label,visible', [
    ('page.html', 'iframe'), ('sheet.xlsx', '.workbook td'), ('paper.pdf', '.conversation-markdown-pdf'),
    ('plan.docx', '.conversation-markdown-pdf'), ('slides.pptx', '.conversation-markdown-pdf'),
    ('clip.mp4', '.conversation-markdown-video'), ('part.obj', 'canvas[aria-label="3D model"]'),
])
def test_same_pin_on_document_and_media_previews(cockpit, tmp_path, label, visible):
    js, wait = reader(cockpit)
    cockpit[2].call('Page.removeScriptToEvaluateOnNewDocument', identifier=js.storage_bootstrap)
    js("conversationView.close();files.label=" + json.dumps(label))
    if label == 'part.obj':
        store, bound, ref = record(tmp_path, label, OBJ)
        meta = store.read(ref['id'], bound)
        mesh = store.read(ref['id'], bound, mesh=meta['mesh_version'])
        js("files.model=" + json.dumps(dict(meta=meta, content=base64.b64encode(mesh).decode())))
    if label.endswith(('.pdf', '.docx', '.pptx', '.mp4')):
        video = label.endswith('.mp4')
        data = Path(__file__).with_name('video-vfr.mp4').read_bytes() if video else small_pdf()
        mime = 'video/mp4' if video else 'application/pdf'
        js(f"""files.media=URL.createObjectURL(new Blob([Uint8Array.from(atob('{base64.b64encode(data).decode()}'),
            c=>c.charCodeAt(0))],{{type:'{mime}'}}))""")
    js("""(() => {
        const label=files.label,video=label==='clip.mp4',mime=video?'video/mp4':'application/pdf';
        const item={label,id:'R'.repeat(32),kind:'file',file_pin_key:'7'.repeat(64)};
        if(label==='page.html')item.format='html';
        if(files.media&&!video)item.pdf_location='e'.repeat(64);
        files.row.references=[item];
        files.source.pathRequest=async(url,body)=>{
          if(!url.endsWith('/html-document')||body.ref!==item.id)throw Error('Expected recorded HTML');
          return {ok:true,text:'<h1>Outline</h1>',document_path:label,editable:[]};
        };
        files.source.reference=async(id,options)=>{
          if(id!==item.id)throw Error('Unexpected grant');
          if(options?.mesh){
            if(options.mesh!==files.model.meta.mesh_version)throw Error('Unexpected version');
            return Uint8Array.from(atob(files.model.content),c=>c.charCodeAt(0)).buffer;
          }
          if(label==='part.obj')return files.model.meta;
          if(label==='sheet.xlsx')return {kind:'workbook',label,version:'1',document_path:label,
            sheets:[{name:'Samples',rows:[[['1'],['2']]]}]};
          return {kind:video?'video':'pdf',label,mime,media:id};
        };
        files.source.documentMedia=async()=>({url:files.media,mime});
        conversationView.open();
    })()""")
    wait("document.querySelector('.conversation-files .conversation-file')?.textContent.includes(files.label)")
    # The content node empties before the workbook module has loaded.
    ready = f"""!!document.querySelector('.conversation-preview-content {visible}')"""
    pin(js, wait, ready=ready)
    assert js("document.querySelector('.conversation-file-pin span').textContent") == label
    js.press('.conversation-file-pin button')
    wait_preview(js, wait, ready)
    assert js("document.querySelector('.conversation-file-pin-action')?.getAttribute('aria-pressed')") == 'true'
    assert js("document.querySelector('.conversation-preview-title').textContent") == label
    js.press('.conversation-preview-close')
    js('if(files.media)URL.revokeObjectURL(files.media)')
