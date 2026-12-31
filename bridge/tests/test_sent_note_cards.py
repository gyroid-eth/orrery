import base64
import json
import os
from pathlib import Path

import pytest
from test_conversation_review_regressions import cockpit
from test_sticker_reply_row import _event, _open_events


def pasted_wire(case):
    intro = ('Read the handwritten marks and numbered comments. List the edits by number before revising. '
             'Highlights may be for emphasis only. Ask about unclear marks.')
    marker = " [image: '/fixture/.orrery-input-images/"+'a'*32+".png']"
    point = '; point x,y=1,2' if case == 'point' else ''
    area = ('File: "Image 1" | Heading: "Image area" | Quote: "Image area: pixels x0,y0,x1,y1=0,0,64,64 '
            'of 64x64'+point+'; oriented top-left; SHA-256 '+'a'*64+'; crop: '+'b'*32+'.png." | Instruction: "Check here"')
    ink = 'File: "Image 1" | Heading: "Ink · 1" | Quote: "Annotated page 1 · '+'c'*32+'.png" | Instruction: "'+intro+'"'
    notes = [area, ink] if case in ('both','summary') else [ink] if case=='ink' else [area]
    originals = 2 if case=='two' else 1
    count = originals+len(notes)
    wire = ('Overall: "First words" | ' if case=='summary' else '')+'Overall attachments: '+', '.join(
        '"Shot.png ('+str(i)*32+'.png)"' for i in range(originals))
    wire += ''.join(f' | Note {i}: '+note for i,note in enumerate(notes,1))+marker*count
    if case=='legacy':
        wire = marker.strip()+' Note 1: File: "Image 1" | Heading: "Image area" | Quote: "2913, 1651, 2914, 1652" | Instruction: "Check here"'+marker
    if case in ('missing','partial','partial-pair','document','file'):
        wire,count=pasted_wire('both' if case=='partial-pair' else 'ink')
        if case=='partial-pair':
            wire=wire.replace('; oriented top-left','; point x,y=32,32; oriented top-left')
        if case=='document':
            wire=wire.replace('Note 1:', 'Note 1: File: "plan.md" | Quote: "Keep this note" | Note 2:')
        if case=='file':
            wire=wire.replace('Overall attachments: ', 'Overall attachments: "Readme (readme.txt)", ').replace('"Image 1"', '"Image 2"')
            wire=wire.replace(marker," [file: '/fixture/readme.txt']"+marker,1)
        if case.startswith('partial'):
            count-=1
        if case=='missing':
            count=0
    return wire, count


def test_legacy_caption_without_last_marker(cockpit):
    from test_conversation_inline_images import prepare
    wire,_=pasted_wire('legacy')
    ref=dict(id='a'*32,label='Crop',kind='image',input_image=True,input_image_slot=1)
    event=_event('notes',wire,input_display_text=wire.rsplit(' [image:',1)[0],input_images=True,
                 input_image_marker='none',input_image_count=1,references=[ref])
    js,wait,_=prepare(cockpit,[event])
    wait("!!document.querySelector('.sent-notes')")
    assert js("document.querySelector('.sent-notes').innerText").splitlines()==['1','Check here','Original']
    assert not js("document.querySelector('.conversation-inline-image').offsetWidth")


def test_accepted_ink_keeps_local_preview_without_placeholder(cockpit):
    wire,_=pasted_wire('ink')
    js,wait=_open_events(cockpit,[_event('before','Earlier')])
    js("""(()=>{
      const image=new File(['<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16"/>'],
        'local.svg',{type:'image/svg+xml'});
      window.sendInk={name:'Example',attemptId:'ink-send',id:'ink-receipt',startedAt:Date.now(),
        text:"""+json.dumps(wire)+""",attachments:[1,2].map(()=>({kind:'image',file:image}))};
      document.dispatchEvent(new CustomEvent('oc:prompt-sending',{detail:sendInk}));
    })()""")
    wait("document.querySelector('.conversation-submission .sent-crop img')?.naturalWidth===16")
    js("""document.dispatchEvent(new CustomEvent('oc:prompt-submitted',{detail:sendInk}));
      const record="""+json.dumps(_event('received',wire))+""";
      record.ts=new Date().toISOString();
      OrreryConversationSource.Source.prototype.read=async()=>({mode:'cursor',after:'sent',events:[record]});
      conversationView.refresh()""")
    wait("document.querySelector('[data-event-id=received] .sent-crop img')?.naturalWidth===16")
    assert 'Annotated image' not in js("document.querySelector('[data-event-id=received]').innerText")


@pytest.mark.parametrize('case', ['area','ink','both','summary','two','point','legacy',
                                  'missing','partial','partial-pair','document','file'])
def test_pasted_cards(cockpit,case):
    from test_conversation_inline_images import prepare
    wire,count=pasted_wire(case)
    refs=[dict(id=str(i)*32,label='Upload.png',kind='image',input_image=True,input_image_slot=i+1) for i in range(count)]
    event=_event('notes',wire,input_images=True,input_image_marker='none',input_image_count=count,references=refs)
    js,wait,_=prepare(cockpit,[event])
    wait("!!document.querySelector('.sent-notes')")
    text = js("document.querySelector('.sent-notes').parentElement.innerText")
    assert not any(k in text for k in ('Note 1:', '[image:', 'pixels ', '/fixture/', 'Annotated page', '2913,', 'Read the handwritten')), text
    assert 'Shot.png' not in text
    if case=='document':
        assert 'Keep this note' in text
    if case in ('missing','partial','partial-pair'):
        assert 'Annotated image' in text
        assert not js("document.querySelector('.sent-crop')")
        return
    assert 'Annotated image' not in text
    assert case not in ('area','point','both','summary','two','legacy') or 'Check here' in text
    if case=='summary':
        assert text.index('First words') < text.index('Check here')
    assert js("document.querySelectorAll('.sent-notes details img').length")==1
    assert js("document.querySelectorAll('.sent-crop').length")==count-(2 if case=='two' else 1)
    assert js("document.querySelectorAll('.conversation-inline-images .conversation-inline-image').length")==int(case=='two')


@pytest.mark.parametrize('count', [3, 4, 20])
def test_sent_notes_disclosure(cockpit, count):
    names = ['field-notes-'*9+'guide.md', 'tides.md']
    raw = ' | '.join(f'Note {n}: File: "/work/{names[int(n>1)]}" | Quote: "Section {n}" | Instruction: "Review paragraph {n}."'
                     for n in range(1, count+1))
    client = cockpit[2]
    js,wait = _open_events(cockpit, [_event('review',raw)])
    js("""window.cards=()=>[...document.querySelectorAll('.sent-notes b')].filter(b=>b.getClientRects().length).length;
          window.more=()=>document.querySelector('.sent-notes button[aria-expanded]')""")
    assert js('cards()') == 3
    assert js("""(()=>{
          const box=document.querySelector('.sent-notes'),title=box.querySelector('small'),toggle=box.querySelector('summary');
          const rect=toggle.getBoundingClientRect(),name=title.getBoundingClientRect();
          return toggle.title==='Original'&&toggle.getAttribute('aria-label')==='Original'&&
            toggle.textContent==='Original'&&rect.height>=24&&rect.left>=name.right&&
            rect.right<=box.getBoundingClientRect().right+1&&Math.abs(name.top+name.height/2-rect.top-rect.height/2)<6;
        })()""")
    js("document.querySelector('.sent-notes summary').click()")
    wait("!!document.querySelector('.sent-notes details[open]')")
    assert js("document.querySelector('.sent-notes details div').textContent") == raw
    def capture(mode):
        if out := os.getenv('NOTES_SCREENSHOTS'):
            js("document.fonts.ready")
            shot = client.call('Page.captureScreenshot',format='png')
            with open(f'{out}/pc-{count}-{mode}.png','wb') as f:
                f.write(base64.b64decode(shot['data']))
    wait("document.querySelector('.sent-notes').closest('.conversation-panel').dataset.conversationLayout==='settled'")
    capture('closed')
    if count == 3:
        assert js('more()===null')
        return
    assert js('more().textContent') == f'+{count-3} more'
    js('more().focus()')
    client.call('Input.dispatchKeyEvent',type='keyDown',key='Enter',windowsVirtualKeyCode=13,text='\r')
    client.call('Input.dispatchKeyEvent',type='keyUp',key='Enter',windowsVirtualKeyCode=13)
    wait("more().getAttribute('aria-expanded')==='true'")
    assert js('cards()') == count
    assert js('more().textContent') == 'Show less'
    assert js('more().getBoundingClientRect().top') > 0
    capture('open')
    js('conversationView.close();conversationView.open()')
    wait("!!more()")
    assert js("document.querySelector('.sent-notes details').open")
    assert js('cards()') == count
    js('more().click()')
    assert js('cards()') == 3
    assert js("more().getAttribute('aria-expanded')") == 'false'


@pytest.mark.parametrize('program',['claude','codex','antigravity','dsh','hermes'])
def test_sent_notes(cockpit,program):
    body = 'Overall: "比較" | Overall attachments: "photo.png (abc.png)" | Note 1: File: "/work/a.md" | Heading: "Findings" | Quote: "水平線の向こうには小島が見えた。" | Note 2: File: "/work/b.pdf" | Quote: "第二章" | Around: "前後の言葉" | Instruction: "直して"'
    events = [_event('bad',body+' | broken'),_event('note',body)]
    js,wait = _open_events(cockpit,events,program)
    assert js("document.querySelectorAll('.sent-notes').length")==1
    assert js("document.querySelector('.sent-notes details div').textContent")==body
    assert 'abc.png' not in js("document.querySelector('.sent-notes').innerText")
    assert 'photo.png' in js("document.querySelector('.sent-notes').innerText")
    assert '前後の言葉' not in js("document.querySelector('.sent-notes').innerText")
    if program=='codex' and (out := os.getenv('SENT_NOTES_OUT')):
        client = cockpit[2]
        js("document.querySelector('[data-event-id=bad]').hidden=true")
        for case,width in [('narrow',760),('wide',1440)]:
            client.call('Emulation.setDeviceMetricsOverride',width=width,height=915,deviceScaleFactor=1,mobile=False)
            if case=='wide':
                js("OrreryColorTheme.setPreference('light')")
            js('document.fonts.ready')
            shot=client.call('Page.captureScreenshot',format='png')
            (Path(out)/(case+'.png')).write_bytes(base64.b64decode(shot['data']))
    js("""document.dispatchEvent(new CustomEvent('oc:prompt-sending',{detail:{
      name:'Example',attemptId:'att-1',text:"""+json.dumps(body)+""",startedAt:Date.now(),attachments:[]}}))""")
    wait("Boolean(document.querySelector('.conversation-submission .sent-notes'))")


@pytest.mark.parametrize('tail,below', [
    ('\nAnd the helper is\nnot that', 'And the helper is\nnot that'),
    (' | Reply: Thanks\nAnd the helper is', 'Thanks\nAnd the helper is'),
    (" [file: './proof.txt']", '1The first itemGo on with both'),
], ids=['joined','reply-and-joined','attachment-only'])
def test_sends_joined_behind_notes_show_below_the_cards(cockpit, tail, below):
    wire = ('Document notes: "Example" | File: "/work/page.md" | Note 1: Heading: "Two items" | '
            'Quote: "The first item" | Instruction: "Go on with both"') + tail
    js,_ = _open_events(cockpit, [_event('note', wire)], 'antigravity')
    assert js("""(()=>{
          const text=document.querySelector('[data-event-id=note] .conversation-text'),box=text.querySelector('.sent-notes');
          if(!box)return ['raw',text.textContent];
          const details=box.querySelector('details');
          return [box.querySelectorAll('b').length,details.previousElementSibling.textContent,details.querySelector('div').textContent];
        })()""") == [1, below, wire]


def test_recorded_ink(cockpit):
    from test_conversation_inline_images import prepare
    intro = ('Read the handwritten marks and numbered comments. List the edits by number before revising. '
             'Highlights may be for emphasis only. Ask about unclear marks.')
    rows = [(ext, 'Ink · 1', 'Annotated page 1') for ext in ('png','pdf','docx','pptx')] + [
        ('html','Ink · HTML','HTML slide 1 · step 0 · 920×462 · scroll 0,0'),
        ('md','Ink · Markdown','Markdown · Notes · width 920 · scroll 21'),
        ('mp4','Video · 1:12.000','Video frame at 72.000000 s, top-left x0,y0,x1,y1=0,0,640,360 px of 640x360.'),
        ('obj','3D view','Orthographic view from (1, 0, 0), right (0, 1, 0), zoom 1, pan (0, 0).')]
    notes,refs = [],[]
    for i,(ext,heading,quote) in enumerate(rows,1):
        marker = (['','@./.orrery-input-images/','/host/.orrery-input-images/'][i%3]+str(i)*32+'.png')
        quote += ' Frame: '+marker+'.' if ext in ('mp4','obj') else ' · '+marker
        comment = intro+('\n#1 Keep this\n'+intro if i==2 else '')
        notes.append(f'Note {i}: File: "a.{ext}" | Heading: "{heading}" | Quote: "{quote}" | Instruction: '+json.dumps(comment))
        refs.append(dict(id=str(i)*32,label='Page.png',kind='image',input_image=True,input_image_slot=i))
    def event(key,text,images):
        return _event(key,text,input_images=True,input_image_marker='none',input_image_count=len(images),references=images)
    wire = ' | '.join(notes)
    js,wait,_ = prepare(cockpit, [event('missing',wire,refs[:1]),event('pages',wire,refs)])
    js("window.pages=document.querySelector('[data-event-id=pages] .sent-notes')")
    wait("pages.querySelectorAll('.sent-crop').length===8")
    assert js("pages.querySelector('details div').textContent")==wire
    assert js("pages.querySelectorAll('[data-crop]')[1].lastChild.textContent")=='#1 Keep this\n'+intro
    assert js("pages.querySelector('[data-crop]').lastChild.hidden")
    js("pages.querySelector('button[aria-expanded]').click()")
    assert js("[...pages.querySelectorAll('.sent-crop')].every(el=>el.offsetWidth>130)")
    assert '1:12' in js("pages.innerText")
    assert intro in js("document.querySelector('[data-event-id=missing] .sent-notes').innerText")


@pytest.mark.parametrize('marker', ['prefix','suffix','none'])
def test_recorded_crop(cockpit,marker):
    from test_conversation_inline_images import prepare
    body = 'Note 1: File: "/test.png" | Quote: "Image area: pixels x0,y0,x1,y1=1,2,3,4 of 64x64; oriented top-left; SHA-256 '+ 'a'*64 +'." | Instruction: "あ"'
    wire = {'prefix':'[Image #1] '+body, 'suffix':body+'\n[image attachment]', 'none':body}[marker]
    ref = dict(id='c'*32,label='Crop.png',kind='image',input_image=True,input_image_slot=1)
    event = _event('crop',wire,input_images=True,input_image_marker=marker,input_image_count=1,references=[ref])
    js,wait,_ = prepare(cockpit,[event])
    wait("document.querySelector('.sent-crop img')?.naturalWidth>0")
    assert js("inlineCalls.map(c=>c.id)")==[ref['id']]
    assert js("document.querySelector('.sent-notes details div').textContent")==wire


@pytest.mark.parametrize('quote', ['Section plane X = 4, model XYZ (4,2,1).', 'Slice Z = 1 · Model XYZ A (4,2,1), B (3,2,1).'])
def test_recorded_section(cockpit, quote):
    from test_conversation_inline_images import prepare
    wire = 'Note 1: File: "/plate.stl" | Quote: "'+quote+' Frame: example.png." | Instruction: "Check wall"'
    ref = dict(id='b'*32,label='Section.png',kind='image',input_image=True,input_image_slot=1)
    event = _event('section',wire,input_images=True,input_image_marker='none',input_image_count=1,references=[ref])
    js,wait,_ = prepare(cockpit,[event])
    wait("document.querySelector('button.sent-crop img')?.naturalWidth>0")
    assert js("document.querySelector('.sent-notes details div').textContent")==wire
    assert quote in js("document.querySelector('.sent-notes [data-crop]').textContent")


@pytest.mark.parametrize('cockpit',['reply-demo'],indirect=True)
def test_demo_masks_configured_words(cockpit):
    body = 'Overall: "比較" | Note 1: File: "/work/Fixture Person.md" | Quote: "公開の引用" | Instruction: "Fixture Person を確認"'
    js,wait = _open_events(cockpit,[_event('note',body)])
    wait("window.OrreryDemo?.on && !document.querySelector('.sent-notes').innerText.includes('Fixture Person')")
    js("document.querySelector('.sent-notes summary').click()")
    wait("!!document.querySelector('.sent-notes details[open]')")
    visible = js("document.querySelector('.sent-notes').innerText")
    assert 'Fixture Person' not in visible and 'Copy' in visible
    assert '.md' in visible and 'を確認' in visible and '公開の引用' in visible
    if out := os.getenv('SENT_NOTES_OUT'):
        js('document.fonts.ready')
        shot = cockpit[2].call('Page.captureScreenshot',format='png')
        (Path(out)/'pc-demo.png').write_bytes(base64.b64decode(shot['data']))
