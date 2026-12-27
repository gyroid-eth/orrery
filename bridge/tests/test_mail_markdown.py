"""Both cockpit Mail bodies use the Reader's inert Markdown document renderer."""
import json

import pytest

from test_conversation_review_regressions import cockpit, stable_roster


PATH = '/fixture/export notes.md'
RAW_HTML = '<img src="/fixture/pixel" onerror="window.fixtureExecuted=true">'
BODY = '\n'.join([
    '## Export review', '',
    '| ' + ' | '.join(f'Column {i}' for i in range(1, 9)) + ' |',
    '| ' + ' | '.join(['---'] * 8) + ' |',
    '| **PDF** | high | keep | pass | crisp | vector | proof | archive |', '',
    '- Preserve the original.', '- Check `--scale 2`.', '',
    '```sh', 'export-chart --format pdf', '```', '',
    '[Reference](https://example.com/fixture)', f'[Export notes](<{PATH}>)', '',
    RAW_HTML, '<script>window.fixtureExecuted=true</script>',
    '[Unsafe](javascript:alert(1))', '![Remote image](https://example.com/fixture.png)',
])


@pytest.mark.parametrize('cockpit,view', [(False, 'reader'), ('disabled', 'drawer')], indirect=['cockpit'])
def test_mail_body_renders_safe_markdown_and_scrolls_wide_tables(cockpit, view):
    js, wait, client, requests, enable = cockpit
    # At the default 1,600px the Reader table fits without a scrollbar.
    if view == 'reader':
        client.call('Emulation.setDeviceMetricsOverride',width=1080,height=1000,deviceScaleFactor=1,mobile=False)
    stable_roster(js)
    js("""document.querySelector('.grid').style.gridTemplateColumns='250px minmax(0,1fr) 300px';
      window.mailPathHits=[];window.originalMailFetch=window.fetch;
      window.fetch=(url,options)=>String(url)==='/telemetry/conversation/path-probe'
        ?Promise.resolve(new Response(JSON.stringify({ok:true,paths:JSON.parse(options.body).texts.map(text=>{
          mailPathHits.push(text);return text===MAIL_PATH?{shown:text,path:text}:null;
        })}))):originalMailFetch(url,options);
      window.MAIL_PATH=""" + json.dumps(PATH) + ';window.mailText=' + json.dumps(BODY))
    if view == 'reader':
        enable(count=1)
        js("""conversationView.close();
          OrreryConversationSource.Source.prototype.read=async()=>({provider:'codex',mode:'cursor',after:'end',
            events:[{id:'mail-markdown',kind:'mail',role:'user',text:'',ts:'2026-11-09T13:20:00Z',
              mail:[{direction:'sent',subject:'Generated export notes',recipients:['FixturePeer'],body:mailText,coverage:'request'}]}]});
          conversationView.open();""")
        wait("Boolean(document.querySelector('.conversation-mail'))")
        js("document.querySelector('.conversation-mail').open=true;window.mailBody=document.querySelector('.conversation-mail-text')")
        assert js("mailBody.closest('details').querySelector('summary').textContent.includes('Generated export notes')")
    else:
        assert not js('conversationEnabled.checked')
        assert '/conversation_markdown.js' not in requests
        js("""document.dispatchEvent(new CustomEvent('oc:mail',{detail:{messages:[{id:317,
          sender:'FixturePeer',recipients:['ReviewFixture'],subject:'Generated export notes',
          body_md:mailText,excerpt:'Fixture export summary',ts:2000000001}]}}));""")
        wait("Boolean(document.querySelector('.mail-request'))")
        js("document.querySelector('.mail-request').click();window.mailBody=document.querySelector('.mail-md')")
        assert js("mailBody.previousElementSibling.textContent") == 'Generated export notes'
        assert not js('conversationEnabled.checked')

    wait("Boolean(mailBody.querySelector('a[data-local-path]'))")
    assert js("mailBody.querySelector('h2').textContent") == 'Export review'
    assert js("mailBody.querySelectorAll('thead th').length") == 8
    assert js("mailBody.querySelector('tbody strong').textContent") == 'PDF'
    assert js("mailBody.querySelectorAll('ul li').length") == 2
    assert js("mailBody.querySelector('li code').textContent") == '--scale 2'
    assert js("mailBody.querySelector('pre code').textContent") == 'export-chart --format pdf\n'
    assert js("mailBody.querySelector('a[href^=https]').href") == 'https://example.com/fixture'
    assert js("mailBody.querySelector('a[data-local-path]').dataset.localPath") == PATH
    assert js("mailBody.querySelector('a[data-local-path]').textContent") == 'Export notes'
    assert js("mailPathHits.includes(MAIL_PATH)")
    assert js('mailBody.textContent').count(RAW_HTML) == 1
    assert '<script>window.fixtureExecuted=true</script>' in js('mailBody.textContent')
    assert js("!mailBody.querySelector('img,script,[onerror],a[href^=javascript]')&&!window.fixtureExecuted")
    assert js("""(()=>{const table=mailBody.querySelector('.conversation-table-scroll'),style=getComputedStyle(table);
      const scroller=mailBody.closest('.drawer-scroll,.conversation-scroll');
      table.scrollLeft=80;
      return table.scrollWidth>table.clientWidth&&table.clientWidth<=mailBody.clientWidth&&
        scroller.scrollWidth<=scroller.clientWidth+1&&table.scrollLeft>0&&style.overflowX==='auto'&&table.tabIndex===0;
    })()""")
    if view == 'drawer':
        assert '/conversation_view.js' not in requests
        assert not any(path.startswith('/telemetry/conversation?') for path in requests)
        js("""window.mailOpened=null;revealLocalPath=(path,options)=>mailOpened={path,...options};
          const fetchBeforeClick=window.fetch;window.fetch=(url,options)=>url==='/telemetry/conversation/mail-path'
            ?Promise.resolve(Response.json({ok:false,error:'preview_type_denied'},{status:400})):fetchBeforeClick(url,options);
          mailBody.querySelector('a[data-local-path]').click()""")
        wait('mailOpened!==null')
        assert js('mailOpened') == {'path': PATH, 'literal': True}
        enable(count=1)
        assert requests.count('/conversation_markdown.js') == 1
        assert requests.count('/conversation_view.css') == 1


def open_mail_paths(js,wait,paths):
    body=' '.join(f'[{label}](<{path}>)' for label,path in paths.items())
    js("""document.dispatchEvent(new CustomEvent('oc:mail',{detail:{messages:[{id:318,sender:'FixturePeer',
      recipients:['ReviewFixture'],subject:'Published files',ts:2000000001,body_md:"""+json.dumps(body)+"""}]}}));""")
    wait("Boolean(document.querySelector('.mail-request'))")
    js("document.querySelector('.mail-request').click()")
    wait(f"document.querySelectorAll('.mail-md [data-local-path]').length==={len(paths)}")


def click_mail_path(js,label):
    js("[...document.querySelectorAll('.mail-md [data-local-path]')].find(x=>x.textContent==="+json.dumps(label)+").click()")


@pytest.mark.parametrize('cockpit,reader',[('disabled',False),(False,True)],indirect=['cockpit'])
def test_narrow_mail_file_is_in_front_and_closes_back_to_its_link(cockpit,reader):
    js,wait,client,_,enable=cockpit
    if reader:
        stable_roster(js)
        enable(count=1)
        js("if(!document.querySelector('.screen.conversation-full'))document.querySelector('.conversation-expand').click()")
        wait("!!document.querySelector('.screen.conversation-open.conversation-full')")
    client.call('Emulation.setDeviceMetricsOverride',width=988,height=760,deviceScaleFactor=1,mobile=False)
    js("""document.dispatchEvent(new CustomEvent('oc:filter-agent',{detail:{agent:'FixturePeer',openMail:true}}));
      const original=window.fetch;
      window.fetch=(url,options)=>url==='/telemetry/conversation/path-probe'
        ?Promise.resolve(Response.json({ok:true,paths:[{shown:'/fixture/report.md',path:'/fixture/report.md'}]}))
        :url==='/telemetry/conversation/mail-path'
        ?Promise.resolve(Response.json({ok:true,kind:'text',label:'report.md',text:'# Report'})):original(url,options)""")
    wait("!!document.querySelector('#mailRail.mail-phone-open')")
    open_mail_paths(js,wait,{'Report':'/fixture/report.md'})
    wait("""(()=>{const link=document.querySelector('.mail-md [data-local-path]'),r=link.getBoundingClientRect();
      return link.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2))})()""")
    js.press('.mail-md [data-local-path]')
    wait("!!document.querySelector('.mail-file-panel h1')")
    assert js("document.querySelector('.mail-file-panel').getBoundingClientRect().bottom") == js("innerHeight")
    js.press('.mail-file-panel .conversation-preview-close')
    wait("document.querySelector('.mail-file-panel').hidden && document.activeElement.matches('#mailRail.mail-phone-open .mail-md [data-local-path]')")


@pytest.mark.parametrize('cockpit',['disabled'],indirect=True)
def test_mail_links_use_the_central_preview_without_starting_a_reader(cockpit):
    js,wait,client,requests,_=cockpit
    png='iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+WQ2kAAAAASUVORK5CYII='
    js("""window.revealed=[];revealLocalPath=(path)=>revealed.push(path);
      const original=window.fetch;
      window.fetch=(url,options)=>{
        if(url==='/telemetry/conversation/path-probe')return Promise.resolve(Response.json({ok:true,
          paths:JSON.parse(options.body).texts.map(text=>({shown:text,path:text}))}));
        if(String(url).startsWith('/telemetry/conversation/markdown-media?')&&options?.method==='HEAD')
          return Promise.resolve(new Response(null,{headers:{'Content-Type':'application/pdf'}}));
        if(url==='/telemetry/conversation/mail-path'){
          const path=JSON.parse(options.body).path;
          if(path==='/fixture/report.md')return Promise.resolve(Response.json({ok:true,kind:'text',label:'report.md',text:'# Shared report'}));
          if(path==='/fixture/chart.png')return Promise.resolve(Response.json({ok:true,kind:'image',mime:'image/png',label:'chart.png',width:1,height:1,data:"""+json.dumps(png)+"""}));
          if(path==='/fixture/report.pdf')return Promise.resolve(Response.json({ok:true,kind:'pdf',label:'report.pdf',mime:'application/pdf',media:'M'.repeat(32)}));
          if(path==='/fixture/offline.md')return Promise.reject(new TypeError('Network error'));
          const error=path==='/fixture/denied.md'?'preview_permission_denied':
            path==='/other/report.md'?'preview_outside_home':
            path==='/fixture/folder-link'?'preview_path_denied':
            path==='/fixture/large.md'?'preview_text_too_large':'preview_type_denied';
          return Promise.resolve(Response.json({ok:false,error},{status:400}));
        }
        return original(url,options);
      };""")
    open_mail_paths(js,wait,{'Report':'/fixture/report.md','Chart':'/fixture/chart.png','PDF':'/fixture/report.pdf',
                             'Folder':'/fixture/folder','Outside':'/other/report.md',
                             'Folder link':'/fixture/folder-link','Large note':'/fixture/large.md',
                             'Denied':'/fixture/denied.md','Offline':'/fixture/offline.md'})
    click_mail_path(js,'Report')
    wait("document.querySelector('.mail-file-panel h1')?.textContent==='Shared report'")
    assert js("document.querySelector('.mail-file-panel .conversation-reveal').title")=='Reveal in file manager'
    click_mail_path(js,'Chart')
    wait("Boolean(document.querySelector('.mail-file-panel .conversation-preview-image'))")
    js("document.activeElement.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true,cancelable:true}))")
    assert js("document.querySelector('.mail-file-panel').hidden && document.activeElement.textContent==='Chart'")
    click_mail_path(js,'PDF')
    wait("Boolean(document.querySelector('.mail-file-panel .conversation-preview-fullscreen'))")
    js("window.pdfButton=document.querySelector('.mail-file-panel .conversation-preview-fullscreen');pdfButton.focus();pdfButton.click()")
    wait("Boolean(document.querySelector('.conversation-pdf-fullscreen[open]'))")
    client.call('Input.dispatchKeyEvent',type='keyDown',key='Escape',code='Escape',windowsVirtualKeyCode=27)
    client.call('Input.dispatchKeyEvent',type='keyUp',key='Escape',code='Escape',windowsVirtualKeyCode=27)
    wait("!document.querySelector('.conversation-pdf-fullscreen')")
    assert js("!document.querySelector('.maildrawer').inert && !document.querySelector('.mail-file-panel').hidden && document.activeElement===pdfButton")
    js("document.activeElement.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true,cancelable:true}))")
    assert js("document.querySelector('.mail-file-panel').hidden && document.activeElement.textContent==='PDF'")
    click_mail_path(js,'Folder')
    wait("revealed[0]==='/fixture/folder'")
    assert 'cannot be previewed' in js("document.querySelector('.mail-path-status').textContent")
    click_mail_path(js,'Outside')
    wait("revealed[1]==='/other/report.md'")
    assert 'outside your home folder' in js("document.querySelector('.mail-path-status').textContent")
    click_mail_path(js,'Folder link')
    wait("revealed[2]==='/fixture/folder-link'")
    assert 'could not preview' in js("document.querySelector('.mail-path-status').textContent")
    click_mail_path(js,'Large note')
    wait("revealed[3]==='/fixture/large.md'")
    assert 'preview limit' in js("document.querySelector('.mail-path-status').textContent")
    click_mail_path(js,'Denied')
    wait("document.querySelector('.mail-path-status').textContent.includes('OS permissions')")
    click_mail_path(js,'Offline')
    wait("document.querySelector('.mail-path-status').textContent.includes('Could not load')")
    assert js('revealed[4]')=='/fixture/denied.md'
    assert js('revealed.length')==5
    assert js("!conversationEnabled.checked&&document.querySelector('.mail-md').isConnected")
    assert '/conversation_view.js' not in requests


@pytest.mark.parametrize('cockpit',['disabled'],indirect=True)
@pytest.mark.parametrize('action',['close','replace'])
def test_mail_discards_a_stale_file_response(cockpit,action):
    js,wait,_,_,_=cockpit
    js("""const original=window.fetch;
      window.fetch=(url,options)=>{
        if(url==='/telemetry/conversation/path-probe')return Promise.resolve(Response.json({ok:true,
          paths:JSON.parse(options.body).texts.map(text=>({shown:text,path:text}))}));
        if(url!=='/telemetry/conversation/mail-path')return original(url,options);
        const path=JSON.parse(options.body).path;
        const reply=text=>Response.json({ok:true,kind:'text',label:path.split('/').pop(),text});
        if(path.endsWith('/slow.md')){
          window.slowSignal=options.signal;
          // Simulate a reply already on its way through a transport that ignores abort.
          return new Promise(resolve=>{window.finishSlow=()=>resolve(reply('# Stale document'));});
        }
        return Promise.resolve(reply('# Current document'));
      };""")
    open_mail_paths(js,wait,{'Slow':'/fixture/slow.md','Current':'/fixture/current.md'})
    click_mail_path(js,'Slow')
    wait('typeof finishSlow==="function"')
    if action=='close':
        js("document.querySelector('.maildrawer [data-action=close]').click();window.afterClose=document.activeElement")
    else:
        click_mail_path(js,'Current')
        wait("document.querySelector('.mail-file-panel h1')?.textContent==='Current document'")
    assert js('slowSignal.aborted')
    js('finishSlow();new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))')
    if action=='close':
        assert js("!document.querySelector('.mail-file-panel:not([hidden])') && document.activeElement===afterClose")
    else:
        assert js("document.querySelector('.mail-file-panel h1')?.textContent==='Current document'")
