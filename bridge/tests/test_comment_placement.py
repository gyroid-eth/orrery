"""Comment boxes follow their selection without crossing it as the text grows."""
import json

from test_conversation_image_region_browser import _drag, _img_payload, _setup_image_reader
from test_conversation_pdf_edit import pdf_edit
from test_conversation_quote_comment import reader
from test_conversation_review_regressions import cockpit
from test_markdown_edit import EDIT, VIEW, WORDS, note, select


def short_window(client):
    client.call('Emulation.setDeviceMetricsOverride', width=993, height=575, deviceScaleFactor=1, mobile=False)


def check_position(js, wait, *, hides):
    wait("document.querySelector('.conversation-pdf-region-editor:not([hidden])')?.offsetHeight>0")
    js("""window.editor=document.querySelector('.conversation-pdf-region-editor:not([hidden])');
      window.field=editor.querySelector('textarea');
      window.bounds=()=>{const r=editor.getBoundingClientRect();return [r.top,r.bottom]}""")
    for value in ['one', 'one\ntwo', 'long\n' * 15, 'short']:
        js(f"""(async()=>{{field.value={json.dumps(value)};field.dispatchEvent(new Event('input'));
          await new Promise(requestAnimationFrame)}})()""")
        _, bottom = js('bounds()')
        assert bottom <= js('anchor')
        if len(value) > 20:
            assert js('field.scrollHeight>field.clientHeight')
    js('viewport.scrollTop-=12')
    wait(f"Math.abs(bounds()[1]-{bottom+12})<2")
    js('viewport.scrollTop+=300')
    wait("getComputedStyle(editor).visibility==='hidden'" if hides else
         "Math.abs(bounds()[0]-viewport.getBoundingClientRect().top-4)<2")
    js('viewport.scrollTop-=300')
    wait(f"getComputedStyle(editor).visibility==='visible' && Math.abs(bounds()[1]-{bottom+12})<2")


def test_image_comment_side(cockpit):
    js, wait, client = _setup_image_reader(cockpit, _img_payload(1200, 2400))
    short_window(client)
    js("document.querySelector('.conversation-preview-add-image-note').click()")
    x, y = js(f"""(()=>{{window.viewport={VIEW};viewport.scrollTop=150;
        const r=document.querySelector('.conversation-preview-image').getBoundingClientRect();
        window.anchor=viewport.getBoundingClientRect().top+110;
        return [r.left+r.width*.25,anchor]}})()""")
    _drag(client, x, y, x+100, y+35)
    check_position(js, wait, hides=True)


def test_markdown_comment_side(note):
    js, wait, client = note
    short_window(client)
    js(f"{EDIT}.click()")
    select(js, WORDS[20])
    wait("document.activeElement.tagName==='TEXTAREA'")
    js(f"""window.viewport={VIEW};window.anchor=viewport.getBoundingClientRect().top+114;
      viewport.scrollTop+=document.querySelectorAll('.conversation-preview-markdown p')[20].getBoundingClientRect().top-anchor""")
    check_position(js, wait, hides=False)


def assert_inside(js, scroll, inset=4):
    js("new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(done)))")
    bounds = js(f"""(()=>{{
      const clip={scroll}.getBoundingClientRect();
      const box=document.querySelector('.conversation-pdf-region-editor:not([hidden])');
      const rects=[box,...box.querySelectorAll('.conversation-comment-actions button:not([hidden])')]
        .map(e=>e.getBoundingClientRect());
      return [clip.top+{inset},Math.min(...rects.map(r=>r.top)),Math.max(...rects.map(r=>r.bottom)),clip.bottom-{inset}];
    }})()""")
    top, first, last, bottom = bounds
    assert top-1 <= first < last <= bottom+1, bounds


def test_markdown_attachment_and_scroll_below(note):
    from test_comment_files import _attach_file_in_comment_box
    js, wait, client = note
    short_window(client)
    js(f"{EDIT}.click()")
    select(js, WORDS[20])
    wait("document.activeElement.tagName==='TEXTAREA'")
    js(f"""{VIEW}.scrollTop+=document.querySelectorAll('.conversation-preview-markdown p')[20].getBoundingClientRect().top
        -{VIEW}.getBoundingClientRect().top-114""")
    _attach_file_in_comment_box(js, wait)
    assert_inside(js, VIEW)
    js(f"{VIEW}.scrollTop=0")
    assert_inside(js, VIEW)


def test_conversation_selection_below_view(reader):
    from test_conversation_quote_comment import SCROLL, scroll_to
    js, wait, client, choose, write, _ = reader
    short_window(client)
    scroll_to(js, 800)
    choose('Paragraph 25 of the report.')
    write('Keep this text')
    scroll_to(js, 0)
    assert_inside(js, SCROLL)


def test_fullscreen_pdf_attachments_while_dictating(pdf_edit):
    from test_comment_files import _attach_file_in_comment_box
    from test_comment_voice import _install_fake_voice_in_cockpit, _start_and_speak_in_comment
    from test_pdf_everywhere import FULL
    js, wait, client, drag, at = pdf_edit
    client.call('Emulation.setDeviceMetricsOverride', width=993, height=500, deviceScaleFactor=1, mobile=False)
    js(FULL + '.click()')
    _install_fake_voice_in_cockpit(js)
    scroll = "document.querySelector('.conversation-pdf-region-scroll')"
    top, bottom = js(f"(()=>{{const r={scroll}.getBoundingClientRect();return [r.top,r.bottom]}})()")
    x, _ = at(1, 600, 900)
    _drag(client, x, top+45, x+110, bottom-85)
    wait("!!document.querySelector('.conversation-pdf-region-editor:not([hidden])')")
    _start_and_speak_in_comment(js, wait)
    for n in range(3):
        _attach_file_in_comment_box(js, wait, f'long-attachment-name-for-wrapping-{n}.png')
    wait("document.querySelectorAll('.conversation-pdf-region-editor:not([hidden]) .prompt-attachment').length===3")
    assert js("!!document.querySelector('.conversation-pdf-region-editor[data-comment-voice]')")
    assert_inside(js, scroll, 0)


def test_reopened_long_pdf_comment(pdf_edit):
    from test_conversation_pdf_edit import EDITOR, add_note
    js, wait, client, drag, _ = pdf_edit
    short_window(client)
    drag(1, (800, 900), (4700, 900))
    wait(f"!{EDITOR}.hidden")
    text = 'a long comment\n' * 16
    add_note(js, wait, text, 1)
    js("document.querySelector('button.conversation-pdf-region-tag').click()")
    wait(f"!{EDITOR}.hidden")
    assert_inside(js, "document.querySelector('.conversation-pdf-region-scroll')", 0)
    assert js(f"{EDITOR}.querySelector('textarea').value.trim()") == text.strip()
