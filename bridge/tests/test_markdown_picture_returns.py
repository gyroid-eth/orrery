"""Closing a picture opened from a Markdown file returns to the same place in the file."""
import json

from PIL import Image
import pytest

from test_conversation_review_regressions import cockpit
from test_markdown_local_images import prepare, reply

PICTURE = "document.querySelector('.conversation-preview-markdown [data-document-embed] img')"
LINE = "[...document.querySelectorAll('.conversation-preview-markdown p')].find(p=>p.textContent==='Line 36.')"


def open_file(cockpit, tmp_path, linked=False):
    """A Markdown file with a picture in the middle, opened from the conversation or from a link in another note."""
    chart, report = str(tmp_path / 'chart.png'), str(tmp_path / 'report.md')
    Image.new('RGB', (300, 200), '#61c1ab').save(chart)
    lines = [f'Line {index}.' for index in range(80)]
    text = '\n\n'.join(lines[:40] + [f'![Chart]({chart})'] + lines[40:])
    note = {'ok': True, 'kind': 'text', 'document': 'a' * 32, 'text': '# First note\n\n[[child]]' if linked else text}
    js, wait, client = prepare(cockpit, f'[Report]({report})', {report: note}, report=report, document_media={chart: reply(chart)})
    js("""OrreryConversationSource.Source.prototype.documentLinks=async(id,links)=>({available:links.map(()=>true)});
      OrreryConversationSource.Source.prototype.documentNote=async()=>({kind:'text',document:'b'.repeat(32),label:'child.md',
        text:""" + json.dumps(text) + '});0')
    wait("Boolean(document.querySelector('.conversation-text [data-local-path]'))")
    js("document.querySelector('.conversation-text [data-local-path]').click()")
    if linked:
        wait("Boolean(document.querySelector('.markdown-wikilink[href]'))")
        js("document.querySelector('.markdown-wikilink[href]').click()")
    return js, wait, client


def read_halfway(js, wait):
    wait(f'Boolean({LINE})')
    js(LINE + '.scrollIntoView()')
    wait(PICTURE + '.getBoundingClientRect().height===200')
    return js(LINE + '.getBoundingClientRect().top')


def open_picture(js, wait):
    js(PICTURE + '.click()')
    wait("document.querySelector('.conversation-preview-image')?.naturalWidth===300")


@pytest.mark.parametrize('close', ['button', 'Escape'])
def test_closing_a_picture_returns_to_its_place_in_the_file(cockpit, tmp_path, close):
    js, wait, client = open_file(cockpit, tmp_path)
    place = read_halfway(js, wait)
    open_picture(js, wait)
    if close == 'button':
        js("document.querySelector('.conversation-preview-close').click()")
    else:
        for kind in ('keyDown', 'keyUp'):
            client.call('Input.dispatchKeyEvent', type=kind, key='Escape', code='Escape', windowsVirtualKeyCode=27)
    wait(f'Boolean({LINE})&&{PICTURE}.getBoundingClientRect().height===200')
    assert abs(js(LINE + '.getBoundingClientRect().top') - place) <= 1
    js("document.querySelector('.conversation-preview-close').click()")
    assert js("document.querySelector('.conversation-preview').hidden")


def test_a_picture_in_a_linked_note_keeps_the_way_back_to_the_first_note(cockpit, tmp_path):
    js, wait, _ = open_file(cockpit, tmp_path, linked=True)
    read_halfway(js, wait)
    open_picture(js, wait)
    js("document.querySelector('.conversation-preview-close').click()")
    wait(f"Boolean({LINE})&&document.querySelector('.conversation-preview-title').textContent==='child.md'")
    js("document.querySelector('.conversation-preview-back').click()")
    wait("document.querySelector('.conversation-preview-markdown h1')?.textContent==='First note'")
