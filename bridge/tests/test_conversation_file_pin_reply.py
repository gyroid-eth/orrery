"""Reopen an image from a reply and inspect the draft without submitting it."""
import base64

import pytest

from test_conversation_file_pin_browser import reader
from test_conversation_input_images import png
from test_conversation_review_regressions import cockpit


def reopened_image(cockpit, *, older=False):
    js, wait = reader(cockpit)
    data = base64.b64encode(png()).decode()
    js(f"files.image={{kind:'image',mime:'image/png',data:'{data}',width:640,height:400}}")
    js("""conversationView.close();
        files.row.text='![Chart](/fixture/chart.png)';
        files.row.references=[];
        files.row.markdown_images=[{target:'/fixture/chart.png',id:'I'.repeat(32),file_pin_key:'4'.repeat(64)}];
        files.source.pathPreview=async()=>files.image;
        files.source.reference=async id=>{files.opened.push(id);return files.image;};
        conversationView.open()""")
    link = 'a[data-local-path="/fixture/chart.png"]'
    wait(f"!!document.querySelector('{link}')")
    js(f"document.querySelector('{link}').click()")
    ready = "document.querySelector('.conversation-preview-image')?.naturalWidth>0"
    wait(ready)
    assert js("!!document.querySelector('.conversation-file-pin-action')"), 'The open image cannot be pinned'
    js.press('.conversation-file-pin-action')
    js.press('.file-pin-menu:popover-open button:first-child')
    js.press('.conversation-preview-close')
    # A read for a bookmark returns a new copy, independent of the visible row.
    js("files.visible=files.row;files.row=structuredClone(files.row)")
    if older:
        js("""conversationView.close();files.older=true;
            files.row.markdown_images[0].id='N'.repeat(32);conversationView.open()""")
        wait("!!document.querySelector('[data-event-id=\"500\"]')")
        assert js("!document.querySelector('[data-event-id=\"120\"]')")
    wait("!!document.querySelector('.conversation-file-pin:not([hidden]) button')")
    js.press('.conversation-file-pin button')
    wait(ready)
    assert js("files.opened.at(-1)") == ('N' if older else 'I') * 32
    js("promptInput.value='Keep this draft.'")
    return js


@pytest.mark.parametrize('older', [False, True])
def test_reply_to_pinned_image_uses_the_original_message(cockpit, older):
    js = reopened_image(cockpit, older=older)
    js.press('.conversation-preview-reply')
    assert js("!document.querySelector('.conversation-reply-reference').hidden"), 'No file reference was added'
    assert js("document.querySelector('.conversation-reply-quote').textContent") == 'chart.png'
    assert js("readerReply.compose(promptInput.value)") == (
        'Reference: ReviewFixture · assistant\nRecorded message: 120\n> chart.png\n\nKeep this draft.')
    assert js("promptInput.value") == 'Keep this draft.'
    assert not js("packets.some(p=>p.type==='submit-prompt')")


@pytest.mark.parametrize('change', ['other-row', 'expired'])
def test_reply_to_pinned_image_rejects_a_mismatched_grant(cockpit, change):
    js = reopened_image(cockpit)
    if change == 'other-row':
        js("files.tail.markdown_images=files.visible.markdown_images;files.visible.markdown_images=[]")
    else:
        js("files.row.markdown_images[0].id='X'.repeat(32)")
    js.press('.conversation-preview-reply')
    assert js("document.querySelector('.conversation-reply-reference').hidden")
    assert js("readerReply.compose(promptInput.value)") == 'Keep this draft.'
    assert js("promptInput.value") == 'Keep this draft.'
    assert not js("packets.some(p=>p.type==='submit-prompt')")
