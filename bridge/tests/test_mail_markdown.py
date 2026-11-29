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
          mailBody.querySelector('a[data-local-path]').click()""")
        wait('mailOpened!==null')
        assert js('mailOpened') == {'path': PATH, 'literal': True}
        enable(count=1)
        assert requests.count('/conversation_markdown.js') == 1
        assert requests.count('/conversation_view.css') == 1


@pytest.mark.parametrize('cockpit',['disabled'],indirect=True)
def test_mail_links_use_the_central_preview_without_starting_a_reader(cockpit):
    js,wait,_,requests,_=cockpit
    png='iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+WQ2kAAAAASUVORK5CYII='
    js("""window.revealed=[];revealLocalPath=(path)=>revealed.push(path);
      const original=window.fetch;
      window.fetch=(url,options)=>{
        if(url==='/telemetry/conversation/path-probe')return Promise.resolve(Response.json({ok:true,
          paths:JSON.parse(options.body).texts.map(text=>({shown:text,path:text}))}));
        if(url==='/telemetry/conversation/mail-path'){
          const path=JSON.parse(options.body).path;
          if(path==='/fixture/report.md')return Promise.resolve(Response.json({ok:true,kind:'text',label:'report.md',text:'# Shared report'}));
          if(path==='/fixture/chart.png')return Promise.resolve(Response.json({ok:true,kind:'image',mime:'image/png',label:'chart.png',width:1,height:1,data:"""+json.dumps(png)+"""}));
          return Promise.resolve(Response.json({ok:false,error:'preview_type_denied'},{status:400}));
        }
        return original(url,options);
      };
      document.dispatchEvent(new CustomEvent('oc:mail',{detail:{messages:[{id:318,sender:'FixturePeer',
        recipients:['ReviewFixture'],subject:'Published files',body_md:'[Report](/fixture/report.md) [Chart](/fixture/chart.png) [Folder](/fixture/folder)',ts:2000000001}]}}));""")
    wait("Boolean(document.querySelector('.mail-request'))")
    js("document.querySelector('.mail-request').click()")
    wait("document.querySelectorAll('.mail-md [data-local-path]').length===3")
    def click(kind):
        js("[...document.querySelectorAll('.mail-md [data-local-path]')].find(x=>x.textContent==="+json.dumps(kind)+").click()")
    click('Report')
    wait("document.querySelector('.mail-file-panel h1')?.textContent==='Shared report'")
    assert js("document.querySelector('.mail-file-panel .conversation-reveal').title")=='Reveal in file manager'
    click('Chart')
    wait("Boolean(document.querySelector('.mail-file-panel .conversation-preview-image'))")
    js("document.activeElement.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true,cancelable:true}))")
    assert js("document.querySelector('.mail-file-panel').hidden && document.activeElement.textContent==='Chart'")
    click('Folder')
    wait("revealed[0]==='/fixture/folder'")
    assert js("!conversationEnabled.checked&&document.querySelector('.mail-md').isConnected")
    assert '/conversation_view.js' not in requests
