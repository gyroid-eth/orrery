import json

import pytest

from test_conversation_inline_images import prepare, message
from test_conversation_review_regressions import cockpit

SAMPLES = [
    'サンプルの保存先を確認します。/Users/example/Sample Projects/demo/notes/index.txt',
    'See this report https://example.test/dashboard/history/items?session=abc1234567890',
    '確認してください ' + '01abcDEF' * 9,
    '短い文',
    'Ordinary English sentences should wrap between words even on narrow screens.',
    '改行を残す。\n- list item\n```sh\necho test\n```',
]
REFERENCE='Reference: SampleAgent · assistant\nRecorded message: question\n> Prior question\n\n'+SAMPLES[0]


def measure(js, selector="[data-event-id^=wrap] .conversation-text"):
    return js("""(() => Array.from(document.querySelectorAll('TARGET'), el => {
      const r=document.createRange();r.selectNodeContents(el);
      const lines=new Map(),box=el.getBoundingClientRect();
      for(const rect of r.getClientRects()){
        if(!rect.width)continue;
        const key=Math.round(rect.bottom);
        lines.set(key,Math.max(lines.get(key)||0,rect.right));
      }
      return [r.toString(),box.width,Array.from(lines.values(),x=>Math.round(box.right-x))];
    }))()""".replace("TARGET",selector))


@pytest.mark.parametrize('width',[360,800,1500])
def test_user_bubble_wrap(cockpit,width):
    events=[dict(message(f'wrap{i}',t),role='user') for i,t in enumerate(SAMPLES)]
    events.append(dict(message('quoted',REFERENCE),role='user',input_images=True,
                       references=[dict(id='c'*32,label='Chart.png',kind='image',input_image=True)]))
    js,wait,client=prepare(cockpit,events)
    client.call('Emulation.setDeviceMetricsOverride',width=width,height=960,deviceScaleFactor=1,mobile=False)
    js("document.fonts.ready.then(()=>new Promise(done=>requestAnimationFrame(()=>done(true))))")
    js("window.wrapSample=document.querySelector('[data-event-id=wrap0] .conversation-text').textContent")
    js("promptInput.value=wrapSample;sendPrompt()")
    wait("!!document.querySelector('.conversation-submission .conversation-text')")
    js("window.withQuote=document.querySelector('[data-event-id=quoted] .conversation-reference-body .conversation-text').textContent")
    js("window.quotedInput='Reference: SampleAgent · assistant\\nRecorded message: question\\n> Prior question\\n\\n'+withQuote")
    wait("!promptBusy")
    js("promptInput.value=quotedInput;sendPrompt()")
    wait("!!document.querySelector('.conversation-submission .conversation-reference-body .conversation-text')")
    assert js("""(() => {
      const el=document.querySelector('[data-event-id=wrap4] .conversation-text'),r=document.createRange();
      for(const m of el.textContent.matchAll(/[A-Za-z]+/g)){
        r.setStart(el.firstChild,m.index);r.setEnd(el.firstChild,m.index+m[0].length);
        if(r.getClientRects().length!==1)return false;
      }
      return true;
    })()""")
    for theme in ('dark','light'):
        js(f"document.documentElement.dataset.colorTheme='{theme}'")
        rows=measure(js)
        assert [r[0] for r in rows]==SAMPLES
        assert measure(js,'.conversation-submission:not(.conversation-has-reference) .conversation-text')[0][2]==rows[0][2]
        quoted=measure(js,'[data-event-id=quoted] .conversation-reference-body .conversation-text')
        assert quoted[0][0]==SAMPLES[0] and all(-2<=gap<=17 for gap in quoted[0][2][:-1]),quoted
        assert measure(js,'.conversation-submission .conversation-reference-body .conversation-text')[0][2]==quoted[0][2]
        assert rows[3][1]<100
        for value,_,gaps in rows[:3]:
            assert all(-2<=gap<=17 for gap in gaps[:-1]),(value,gaps)
        assert all(min(gaps,default=0)>=-2 for _,_,gaps in rows)


DEMO_PATHS = [
    r'C:\Users\Sample Person\Secret\doc.txt',
    '/tmp/Acme Corp/report.md',
    '/Users/Sample Person/Sample Projects/demo/notes/index.txt',
    '/mnt/c/Users/Sample Person/Sample Projects/demo/file.txt',
    '/home/example/Sample Projects/demo/index.txt',
]


@pytest.mark.parametrize('cockpit',['reply-demo'],indirect=True)
def test_demo_wrap(cockpit):
    js,wait,*_=cockpit
    wait("window.OrreryDemo?.known")
    js("""localStorage.removeItem('orrery.demo-mask-locations.v1');
          OrreryDemo.refresh({on:true,identity:{users:['Sample Person'],hosts:[]},words:['Acme Corp']})""")
    prepare(cockpit,[dict(message(f'mask{i}',t),role='user') for i,t in enumerate(DEMO_PATHS)])
    selector='[data-event-id^=mask] .conversation-text'
    for locations in (False,True):
        if locations:
            js("""OrreryDemo.project=OrreryDemoMask.create({users:['Sample Person'],words:['Acme Corp'],hideLocations:true}).project;
                  OrreryDemo.maskContent(document.body)""")
        expected=js(json.dumps(DEMO_PATHS)+'.map(t=>OrreryDemo.mask(t))')
        assert expected[0]!=DEMO_PATHS[0] and expected[1]!=DEMO_PATHS[1]
        assert [r[0] for r in measure(js,selector)]==expected
    js("OrreryDemo.refresh({on:false})")
    assert [r[0] for r in measure(js,selector)]==DEMO_PATHS
    js("""window.offscreen=document.createElement('div');
        OrreryConversationMarkdown.renderText('/tmp/Acme Corp/report.md',offscreen,true);
        OrreryDemo.refresh({on:true,identity:{users:['example']},words:['Acme Corp']});
        document.body.append(offscreen)""")
    wait("offscreen.textContent===OrreryDemo.mask('/tmp/Acme Corp/report.md')")


def test_user_wrap_survives_partial_path_probe(cockpit):
    js,wait,*_=cockpit
    js("""window.sampleBox=document.createElement('div');
      window.partialPath='/tmp/example.txt';
      window.sampleSuffix=' abcdefghijklmnopqrstuvwxyz';
      OrreryConversationMarkdown.renderText(partialPath+sampleSuffix,sampleBox,true);
      window.stopProbe=OrreryConversationMarkdown.observePaths(sampleBox,{
        probePaths:async()=>[{path:partialPath,shown:partialPath}]
      })""")
    wait("!!sampleBox.querySelector('a[data-local-path]')")
    assert js("sampleBox.querySelector('.conversation-token')?.textContent===sampleSuffix.trim()")
    assert js("sampleBox.textContent===partialPath+sampleSuffix")
    js("stopProbe()")
