"""The comment box beside a selected passage: writing, reopening and staying in place."""
import json

import pytest

from selecting import PRESS, RELEASE
from test_conversation_inline_images import message, prepare
from test_conversation_review_regressions import cockpit

FIRST, SECOND = 'The cache grows with open files.', 'The first read takes 200 ms.'
FILLER = '\n\n'.join(f'Paragraph {n} of the report.' for n in range(60))
BOX = "document.querySelector('.conversation-panel .conversation-pdf-region-editor')"
INPUT = BOX + ".querySelector('textarea')"
OPEN = 'Boolean(' + BOX + ')'
SCROLL = "document.querySelector('.conversation-scroll')"
MARKS = "[...document.querySelectorAll('.conversation-quote-marks .conversation-pdf-region-highlight')]"
TAGS = "[...document.querySelectorAll('.conversation-quote-marks .conversation-pdf-region-tag')]"
CHIPS = "[...document.querySelectorAll('.conversation-reply-reference:not([hidden]) .conversation-reply-chip')]"
SETTLE = 'new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(done)))'


def scroll_to(js, top):
    """Scroll as a person does, so that the Reader keeps the new place."""
    js("(()=>{const s=%s;s.dispatchEvent(new WheelEvent('wheel',{deltaY:1,bubbles:true}));s.scrollTop=%d})();%s.then(()=>%s)" % (SCROLL, top, SETTLE, SETTLE))


@pytest.fixture
def reader(cockpit):
    js, wait, client = prepare(cockpit, [message('one', FIRST + '\n\n' + SECOND + '\n\n' + FILLER), message('two', 'Done.')])
    scroll_to(js, 0)

    def select(text, event='one', opens=True):
        assert js(PRESS + """(()=>{const walk=document.createTreeWalker(document.querySelector('[data-event-id=%s] .conversation-text'),
            NodeFilter.SHOW_TEXT);let node;
          while(node=walk.nextNode()){const at=node.textContent.indexOf(%s);if(at<0)continue;
            const range=document.createRange();range.setStart(node,at);range.setEnd(node,at+%d);
            window.passage=range.cloneRange();getSelection().removeAllRanges();getSelection().addRange(range);
            return true;}})()""" % (event, json.dumps(text), len(text)))
        js(RELEASE + SETTLE)
        assert js(OPEN) == opens

    def key(name, code, **more):
        for kind in ('keyDown', 'keyUp'):
            client.call('Input.dispatchKeyEvent', type=kind, key=name, code=name, windowsVirtualKeyCode=code, **more)

    def write(text):
        assert js(f"{OPEN}&&document.activeElement==={INPUT}")
        client.call('Input.insertText', text=text)

    return js, wait, client, select, write, key


def inside(js):
    """The box lies within the messages."""
    return js("(()=>{const a=%s.getBoundingClientRect(),b=%s.getBoundingClientRect();"
              "return a.width>0&&a.left>=b.left&&a.right<=b.right&&a.top>=b.top&&a.bottom<=b.bottom})()" % (BOX, SCROLL))


def covers(js):
    """The colour lies on the passage."""
    return js("(()=>{const a=%s[0].getBoundingClientRect(),b=passage.getBoundingClientRect();"
              "return ['left','top','width','height'].every(k=>Math.abs(a[k]-b[k])<1.5)})()" % MARKS)


def test_nothing_is_left_in_the_page_without_quotes(reader):
    js, wait, client, select, write, key = reader
    parts = "document.querySelectorAll('.conversation-panel [class*=conversation-pdf-region],.conversation-quote-marks').length"
    assert js(parts) == 0
    select(FIRST)
    write('Per file?')
    key('Enter', 13)
    assert js(parts) > 0
    js("document.querySelector('.conversation-reply-remove').click();" + SETTLE)
    assert js(parts) == 0


def test_a_comment_is_written_beside_the_passage_and_reopened(reader):
    js, wait, client, select, write, key = reader
    select(FIRST)
    write('Per file?')
    assert inside(js) and covers(js) and js(CHIPS + '.length') == 0
    assert js(TAGS + ".map(tag=>[tag.tagName,tag.textContent])") == [['SPAN', '1']]
    assert js(f"{BOX}.getBoundingClientRect().bottom<=passage.getBoundingClientRect().top||"
              f"{BOX}.getBoundingClientRect().top>=passage.getBoundingClientRect().bottom")
    key('Enter', 13)
    assert not js(OPEN) and js("document.activeElement===promptInput")
    select(SECOND)
    write('')
    js(BOX + ".querySelector('.conversation-pdf-region-add').click()")
    assert js(CHIPS + '.map(chip=>chip.textContent)') == ['1 · ' + FIRST, '2 · ' + SECOND]
    assert js(TAGS + ".map(tag=>[tag.tagName,tag.textContent])") == [['BUTTON', '1'], ['BUTTON', '2']]
    # The number and the chip open the same box, with what was written.
    js(TAGS + '[0].click()')
    assert js(f'[{INPUT}.value,document.activeElement==={INPUT}]') == ['Per file?', True]
    client.call('Input.insertText', text=' Or in total?')
    key('Escape', 27)
    assert not js(OPEN) and js('conversationView.openState?.("ReviewFixture")!==false')
    js(CHIPS + '[0].click()')
    assert js(INPUT + '.value') == 'Per file?'
    client.call('Input.insertText', text=' Or in total?')
    key('Enter', 13)
    assert 'Comment on quote 1:\nPer file? Or in total?\n' in js("readerReply.compose('Go')")
    assert not js("packets.some(p=>p.type==='submit-prompt')")
    # Removing a quote takes its colour away and numbers the rest again.
    js("document.querySelector('.conversation-reply-remove').click();" + SETTLE)
    assert js(TAGS + '.map(tag=>tag.textContent)') == ['1'] and js(MARKS + '.length') == 1
    assert js("readerReply.compose('Go')").endswith(f'> {SECOND}\n\nGo')


def test_one_quote_without_a_comment_sends_the_same_text_as_before(reader):
    js, wait, _, select, write, key = reader
    select(FIRST)
    write('')
    key('Enter', 13)
    assert js("readerReply.compose('Yes')") == (
        f'Reference: ReviewFixture · assistant · 2026-11-01T04:00:00Z\nRecorded message: one\n> {FIRST}\n\nYes')


def test_enter_that_ends_a_japanese_conversion_does_not_add_the_quote(reader):
    js, wait, client, select, write, key = reader
    select(FIRST)
    write('')
    client.call('Input.imeSetComposition', text='ふやす', selectionStart=3, selectionEnd=3)
    for event in ("{key:'Enter',isComposing:true}", "{key:'Enter',keyCode:229}", "{key:'Escape',keyCode:229}"):
        js(f"{INPUT}.dispatchEvent(new KeyboardEvent('keydown',{{bubbles:true,cancelable:true,...{event}}}))")
        assert js(OPEN) and js(CHIPS + '.length') == 0
    client.call('Input.insertText', text='増やす')
    key('Enter', 13)
    assert 'Comment on quote 1:\n増やす\n' in js("readerReply.compose('Go')")


def test_the_box_and_its_text_stay_while_messages_move_and_are_drawn_again(reader):
    js, wait, client, select, write, key = reader
    select(FIRST)
    write('Half writ')
    # A new reply arrives, and the row of the passage is replaced.
    js("inlineEvents.push(%s);conversationView.refresh()" % json.dumps(message('three', 'A new reply.')))
    wait("Boolean(document.querySelector('[data-event-id=three]'))")
    js("""(()=>{const row=document.querySelector('[data-event-id=one]'),copy=row.cloneNode(true);row.replaceWith(copy);
      const text=document.createTreeWalker(copy.querySelector('.conversation-text'),NodeFilter.SHOW_TEXT).nextNode();
      window.passage=document.createRange();passage.setStart(text,0);passage.setEnd(text,%d);})();%s""" % (len(FIRST), SETTLE))
    scroll_to(js, 0)
    assert covers(js) and inside(js)
    # Scrolled far away, it waits at the edge and keeps the keys.
    scroll_to(js, 100000)
    assert js("%s[0].getBoundingClientRect().bottom<%s.getBoundingClientRect().top" % (MARKS, SCROLL)) and inside(js)
    assert js(f'document.activeElement==={INPUT}')
    client.call('Input.insertText', text='ten')
    # Another passage does not take its place, and stays selected for Cmd+C.
    select('Done.', 'two')
    assert js(INPUT + '.value') == 'Half written' and js('getSelection().toString()') == 'Done.'
    js(INPUT + '.focus()')
    key('Enter', 13)
    assert 'Comment on quote 1:\nHalf written\n' in js("readerReply.compose('Go')")
    # The chip brings the passage back into view.
    js(CHIPS + '[0].click();' + SETTLE)
    shown = js("(()=>{const a=%s[0].getBoundingClientRect(),b=%s.getBoundingClientRect();return [a.top,a.bottom,b.top,b.bottom,%s]})()" % (MARKS, SCROLL, OPEN))
    assert shown[0] >= shown[2] and shown[1] <= shown[3] and shown[4], shown


def test_a_chip_opens_in_place_when_its_message_is_not_loaded(reader):
    js, wait, _, select, write, key = reader
    scroll_to(js, 100000)
    select('Done.', 'two')
    write('Sure?')
    key('Enter', 13)
    js("document.querySelector('[data-event-id=two]').remove();" + SETTLE)
    assert js(TAGS + '.length') == 0
    js(CHIPS + '[0].click()')
    assert not js(OPEN)
    assert js("(()=>{const box=document.querySelector('.conversation-reply-note textarea');return [box.value,box.offsetHeight>0]})()") == ['Sure?', True]


def test_text_changed_while_the_quote_was_sent_stays_as_a_new_quote(reader):
    js, wait, client, select, write, key = reader
    select(FIRST)
    write('Per file?')
    key('Enter', 13)
    js(TAGS + '[0].click()')
    client.call('Input.insertText', text=' Newer.')
    js("promptInput.value='Go';sendPrompt()")
    wait('!readerReply.hasReference')
    js(SETTLE)
    assert js(f'[{OPEN},{INPUT}.value]') == [True, 'Per file? Newer.']
    key('Enter', 13)
    assert 'Comment on quote 1:\nPer file? Newer.\n' in js("readerReply.compose('Again')")


@pytest.mark.parametrize('cockpit', [True], indirect=True, ids=['phone'])
def test_the_box_fits_a_phone_and_needs_no_pointer(reader):
    js, wait, client, select, write, key = reader
    client.call('Emulation.setDeviceMetricsOverride', width=390, height=844, deviceScaleFactor=1, mobile=True)
    wait('innerWidth===390')
    select(FIRST)
    assert js(f"{OPEN}&&document.activeElement==={INPUT}") and inside(js)
    client.call('Input.insertText', text='A long comment that needs more than one line on a phone. ' * 3)
    js(SETTLE)
    assert inside(js) and js(INPUT + '.offsetHeight') > 40
    for name in ('Attach files', 'Start voice input', 'Read selection', 'Cancel', 'Add quote'):
        key('Tab', 9)
        assert js('document.activeElement.getAttribute("aria-label")') == name
    key('Enter', 13, text='\r')
    assert js(CHIPS + '.length') == 1
    js(TAGS + '[0].focus()')
    key('Enter', 13, text='\r')
    assert js(OPEN) and js("document.documentElement.scrollWidth") <= 390


@pytest.mark.parametrize('cockpit,width', [(False, 1440), (True, 390)], indirect=['cockpit'], ids=['desktop', 'phone'])
def test_the_numbers_hide_no_words(cockpit, width):
    text = ('The saved file is opened once and its size is compared before the picture is shown on the screen. '
            'Two windows side by side are not covered yet, so each window keeps its own copy of the picture for now.')
    js, wait, client = prepare(cockpit, [message('one', text + '\n\n' + text)])
    client.call('Emulation.setDeviceMetricsOverride', width=width, height=900, deviceScaleFactor=1, mobile=width < 500)
    wait(f'innerWidth==={width}')
    for passage in ('its size is compared before the picture is shown on the screen. Two windows', 'not covered', 'yet', 'its own copy of'):
        js("""(()=>{const node=document.createTreeWalker(document.querySelector('[data-event-id=one] .conversation-text'),
            NodeFilter.SHOW_TEXT).nextNode(),at=node.data.indexOf(%s),range=document.createRange();
          range.setStart(node,at);range.setEnd(node,at+%d);""" % (
            json.dumps(passage), len(passage)) + PRESS + "getSelection().removeAllRanges();getSelection().addRange(range)})();" + RELEASE + SETTLE)
        js("document.querySelector('.conversation-panel .conversation-pdf-region-add').click();" + SETTLE)
    assert js(TAGS + '.length') == 4
    # Overlaps of a number with a word or another number, in square pixels.
    hidden = js("""(()=>{const tags=%s.map(tag=>tag.getBoundingClientRect()),words=[];
      const walk=document.createTreeWalker(document.querySelector('[data-event-id=one]'),NodeFilter.SHOW_TEXT);
      for(let node;(node=walk.nextNode());){const range=document.createRange();range.selectNodeContents(node);words.push(...range.getClientRects());}
      const over=(a,b)=>Math.max(0,Math.min(a.right,b.right)-Math.max(a.left,b.left))*Math.max(0,Math.min(a.bottom,b.bottom)-Math.max(a.top,b.top));
      return tags.map((tag,i)=>[...words,...tags.slice(0,i)].reduce((most,rect)=>Math.max(most,over(tag,rect)),0))})()""" % TAGS)
    where = js(TAGS + ".map(tag=>{const r=tag.getBoundingClientRect();return [r.left,r.top]})")
    assert max(hidden) < 60, (hidden, where)


def place(js, text, event='one'):
    """The ends of a passage on one line, from the middle of its first letter to just after its last."""
    return js("""(()=>{const walk=document.createTreeWalker(document.querySelector('[data-event-id=%s] .conversation-text'),NodeFilter.SHOW_TEXT);
      for(let node;(node=walk.nextNode());){const at=node.data.indexOf(%s);if(at<0)continue;const range=document.createRange();
        range.setStart(node,at);range.setEnd(node,at+%d);const box=range.getBoundingClientRect();
        return {left:box.left+1,right:box.right+3,middle:box.left+box.width/2,y:box.top+box.height/2};}})()""" % (event, json.dumps(text), len(text)))


def press(client, x, y, count=1, button='left', **more):
    for kind in ('mousePressed', 'mouseReleased'):
        client.call('Input.dispatchMouseEvent', type=kind, x=x, y=y, button=button, clickCount=count,
                    buttons=int(kind == 'mousePressed') * (2 if button == 'right' else 1), **more)


def test_the_box_opens_when_the_drag_ends_and_a_press_outside_leaves_nothing(reader):
    js, wait, client, select, write, key = reader
    at = place(js, FIRST)
    client.call('Input.dispatchMouseEvent', type='mousePressed', x=at['left'], y=at['y'], button='left', buttons=1, clickCount=1)
    for step in range(1, 9):
        client.call('Input.dispatchMouseEvent', type='mouseMoved', x=at['left'] + (at['right'] - at['left']) * step / 8, y=at['y'], button='left', buttons=1)
    js(SETTLE)
    assert not js(OPEN) and js('getSelection().toString()') == FIRST
    client.call('Input.dispatchMouseEvent', type='mouseReleased', x=at['right'], y=at['y'], button='left', buttons=0, clickCount=1)
    wait(OPEN)
    assert js(f'document.activeElement==={INPUT}')
    # The press that takes the box away does nothing else: a click on a message otherwise shows it in the terminal.
    js("window.delays=[];const wait=setTimeout;window.setTimeout=(run,ms,...rest)=>{delays.push(ms);return wait(run,ms,...rest);}")
    other = place(js, 'Paragraph 3')
    press(client, other['middle'], other['y'])
    js(SETTLE)
    assert js("document.querySelectorAll('.conversation-panel [class*=conversation-pdf-region],.conversation-quote-marks').length") == 0
    assert js(CHIPS + '.length') == 0 and js('getSelection().isCollapsed') and 600 not in js('delays')
    press(client, other['middle'], other['y'])
    assert 600 in js('delays')


@pytest.mark.parametrize('text,event', [(SECOND, 'one'), ('Done.', 'two')], ids=['between-paragraphs', 'last-paragraph'])
def test_more_clicks_select_more(reader, text, event):
    """The box that a double click opened gives way to the third click."""
    js, wait, client, select, write, key = reader
    if event == 'two':
        scroll_to(js, 100000)
    at = place(js, text, event)
    press(client, at['left'] + 4, at['y'])
    press(client, at['left'] + 4, at['y'], 2)
    wait(OPEN)
    press(client, at['left'] + 4, at['y'], 3)
    js(SETTLE)
    assert js(OPEN)
    key('Enter', 13)
    assert js(CHIPS + '.map(chip=>chip.textContent)') == ['1 · ' + text]


def test_a_press_with_shift_extends_the_selection(reader):
    js, wait, client, select, write, key = reader
    at = place(js, 'The cache')
    press(client, at['left'] + 2, at['y'], 1)
    press(client, at['left'] + 2, at['y'], 2)
    wait(OPEN)
    press(client, place(js, 'The cache grows')['right'] - 6, at['y'], modifiers=8)
    js(SETTLE)
    key('Enter', 13)
    assert js(CHIPS + '.length') == 1 and js(CHIPS + '[0].textContent').startswith('1 · The cache gro')


def test_copy_in_an_open_box_takes_the_passage(reader):
    """The copy event selects the passage again, and the browser then copies what is selected."""
    js, wait, client, select, write, key = reader
    copy = """(()=>{const data=new DataTransfer(),event=new ClipboardEvent('copy',{bubbles:true,cancelable:true,clipboardData:data}),seen=[];
      const asked=!%s.dispatchEvent(new Event('beforecopy',{bubbles:true,cancelable:true}));
      const see=event=>seen.push(event.target.className);window.addEventListener('copy',see);
      %s.dispatchEvent(event);window.removeEventListener('copy',see);
      return [asked,event.defaultPrevented,getSelection().toString(),seen.length]})()""" % (INPUT, INPUT)
    select(FIRST)
    # Other listeners, as of the demo mode, are told of a copy from the message.
    assert js(copy) == [True, False, FIRST, 2]
    wait(f'getSelection().isCollapsed&&document.activeElement==={INPUT}')
    client.call('Input.insertText', text='Per file?')
    assert js(INPUT + '.value') == 'Per file?' and js(copy)[2] == FIRST
    # Words selected in the comment are copied as usual.
    wait('getSelection().isCollapsed')
    js(INPUT + '.select()')
    assert js(copy)[:2] == [False, False] and js(OPEN)


def test_the_right_button_gets_the_selection_back(reader):
    js, wait, client, select, write, key = reader
    select(FIRST)
    js("""(()=>{const box=passage.getClientRects()[0],row=document.querySelector('[data-event-id=one] .conversation-text');
      for(const type of ['pointerdown','pointerup'])row.dispatchEvent(new PointerEvent(type,{bubbles:true,button:2,clientX:box.left+5,clientY:box.top+5}))})();""" + SETTLE)
    assert not js(OPEN) and js('getSelection().toString()') == FIRST


def test_a_selection_made_with_the_keyboard_waits_for_the_shift_key(reader):
    js, wait, client, select, write, key = reader
    shift = "document.dispatchEvent(new KeyboardEvent('%s',{key:'Shift',shiftKey:%s,bubbles:true}));"
    js(shift % ('keydown', 'true') + """(()=>{const n=document.createTreeWalker(document.querySelector('[data-event-id=one] .conversation-text'),NodeFilter.SHOW_TEXT).nextNode();
      getSelection().setBaseAndExtent(n,0,n,%d)})();""" % len(FIRST) + SETTLE)
    assert not js(OPEN) and js('getSelection().toString()') == FIRST
    js(shift % ('keyup', 'false') + SETTLE)
    assert js(OPEN)


def test_under_a_finger_the_selection_stays_and_can_be_extended(reader):
    """A finger moves the ends of a selection without a press or a release that the page sees."""
    js, wait, client, select, write, key = reader
    js("document.body.dispatchEvent(new PointerEvent('pointerdown',{bubbles:true,button:0,pointerType:'touch'}))")
    extend = """(()=>{const n=document.createTreeWalker(document.querySelector('[data-event-id=one] .conversation-text'),NodeFilter.SHOW_TEXT).nextNode();
      getSelection().setBaseAndExtent(n,0,n,%d)})()"""
    for end in (9, len(FIRST)):
        js(extend % end)
        wait(f"{OPEN}&&{MARKS}.length===1&&Math.abs({MARKS}[0].getBoundingClientRect().width-getSelection().getRangeAt(0).getBoundingClientRect().width)<1.5")
        assert js(f'getSelection().toString()==={json.dumps(FIRST)}.slice(0,{end})&&document.activeElement!=={INPUT}')
    # The phone's own Copy stands above the selection, so the box goes below it.
    assert js(f'{BOX}.getBoundingClientRect().top>getSelection().getRangeAt(0).getBoundingClientRect().bottom') and inside(js)
    js(INPUT + '.focus()')
    client.call('Input.insertText', text='Per file?')
    js(BOX + ".querySelector('.conversation-pdf-region-add').click()")
    assert 'Comment on quote 1:\nPer file?\n' in js("readerReply.compose('Go')")


def test_the_page_keeps_its_shortcuts_while_the_box_has_the_keys(reader):
    js, wait, client, select, write, key = reader
    select(FIRST)
    seen = js("""(()=>{const seen=[],see=event=>seen.push(event.key);window.addEventListener('keydown',see);
      for(const init of [{key:'j'},{key:'j',metaKey:true}])%s.dispatchEvent(new KeyboardEvent('keydown',{bubbles:true,...init}));
      window.removeEventListener('keydown',see);return seen.length;})()""" % INPUT)
    assert seen == 1 and js(OPEN)


def test_a_passage_quoted_before_opens_without_moving_the_messages(reader):
    js, wait, client, select, write, key = reader
    select(FIRST)
    write('Per file?')
    key('Enter', 13)
    top = js(f"(()=>{{const s={SCROLL},b={MARKS}[0].getBoundingClientRect();return s.scrollTop+b.top-s.getBoundingClientRect().top-20;}})()")
    scroll_to(js, top)
    before = js(SCROLL + '.scrollTop')
    select(FIRST)
    assert js(INPUT + '.value') == 'Per file?' and js(SCROLL + '.scrollTop') == before and inside(js)


def test_a_half_written_comment_waits_for_its_conversation(reader):
    js, wait, client, select, write, key = reader
    leave = "document.body.dispatchEvent(new PointerEvent('pointerdown',{bubbles:true,button:0}));"
    select(FIRST)
    write('Per fi')
    # Another conversation in the same Reader: the same agent name with another recording.
    switch = """(()=>{for(const list of [liveRosterAgents,currentAgents])list[0]={...list[0],transcript_path:'%s'};
      rosterAnnotationEpoch++;renderRoster();conversationView.close();conversationView.open()})()"""
    first = js("currentAgents[0].transcript_path||''")
    wait('liveRosterAgents.length>0')  # The first 3s roster poll fills this list.
    js(switch % '/fixture/other.jsonl')
    wait(f"!({OPEN})&&document.querySelector('[data-event-id=one] .conversation-text')!==null")
    # A passage selected there and left without a word takes nothing away.
    select(SECOND)
    assert js(INPUT + '.value') == ''
    js(leave + SETTLE)
    assert not js(OPEN)
    js(switch % first)
    wait(OPEN)
    assert js(INPUT + '.value') == 'Per fi' and js(MARKS + '.length') == 1
