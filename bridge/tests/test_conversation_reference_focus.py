"""Reference selection and the draft use the real cockpit and isolated CDP."""
import base64
import json
import os
from pathlib import Path

import pytest

from test_conversation_inline_images import message, prepare, shown
from selecting import BOX, PRESS, RELEASE
from test_conversation_review_regressions import cockpit
from test_split_pane_headers import setup


DRAFT = 'A reply to this passage'


def click(client, js, selector):
    point = js('(()=>{const r=document.querySelector('+json.dumps(selector)+
               ').getBoundingClientRect();return{x:r.x+r.width/2,y:r.y+r.height/2}})()')
    for event in ('mousePressed', 'mouseReleased'):
        client.call('Input.dispatchMouseEvent', type=event, **point, button='left', clickCount=1)


def select_passage(js, wait, selector, opens=True):
    js(PRESS+'(()=>{const range=document.createRange();range.selectNodeContents(document.querySelector('+
       json.dumps(selector)+'));getSelection().removeAllRanges();getSelection().addRange(range);})();'+RELEASE)
    if opens:
        wait('Boolean('+BOX+')')


def show_preview(js, wait):
    js("document.querySelector('.conversation-inline-image').click()")
    wait("document.querySelector('.conversation-preview-image')?.naturalWidth>0")


def capture(client, name):
    if folder := os.environ.get('REFERENCE_FOCUS_CAPTURE_DIR'):
        data = client.call('Page.captureScreenshot', format='png')['data']
        (Path(folder) / f'{name}.png').write_bytes(base64.b64decode(data))


@pytest.mark.parametrize('cockpit', [False, True], indirect=True, ids=['desktop', 'narrow'])
def test_reference_stays_above_the_editor_when_the_theme_changes(cockpit):
    quote = 'Keep the selected message visible while writing a reply. ' * 5
    js, wait, client = prepare(cockpit, [message('source', quote.strip())])
    placement = """(()=>{
        const reference=document.querySelector('.conversation-reply-reference').getBoundingClientRect();
        const editor=promptInput.getBoundingClientRect();
        return {above:reference.bottom<=editor.top,visible:reference.height>0,draft:promptInput.value};
    })()"""
    js("OrreryColorTheme.setPreference('light')")
    padding_top = "getComputedStyle(promptInput.closest('.promptbar')).paddingTop"
    empty_padding = js(padding_top)
    select_passage(js, wait, '[data-event-id=source] .conversation-text')
    click(client, js, '.conversation-panel .conversation-pdf-region-add')
    wait("!document.querySelector('.conversation-reply-reference').hidden")
    for theme in ('light', 'dark', 'light'):
        js('OrreryColorTheme.setPreference('+json.dumps(theme)+')')
        assert js(placement) == dict(above=True, visible=True, draft=''), theme
    click(client, js, '.conversation-reply-remove')
    assert js("document.querySelector('.conversation-reply-reference').hidden")
    assert js(padding_top) == empty_padding


@pytest.mark.parametrize('entry', ['text', 'preview', 'split'])
def test_reference_moves_caret_to_end_of_the_correct_composer(cockpit, entry):
    if entry == 'split':
        js, wait, client = setup(cockpit, 2)
        js("document.querySelector('.split-cell[data-session=ReviewFixture] .split-history-toggle').click()")
        wait("!!document.querySelector('.split-cell[data-session=ReviewFixture] .conversation-text')")
        js("focusSplitSession('OtherFixture')")
    else:
        js, wait, client = prepare(cockpit, [message('source', 'Use the exact number.'), shown()])
    js('promptInput.value='+json.dumps(DRAFT)+';promptInput.setSelectionRange(3,3)')
    if entry == 'preview':
        show_preview(js, wait)
        button = '.conversation-preview-reply'
    else:
        panel = '.split-cell[data-session=ReviewFixture] ' if entry == 'split' else ''
        select_passage(js, wait, panel+'.conversation-event .conversation-text')
        assert js("document.activeElement.placeholder") == 'Add a comment…'
        button = panel+'.conversation-pdf-region-add'
    click(client, js, button)
    wait("!document.querySelector('.conversation-reply-reference').hidden")
    before = js("[document.activeElement.id,promptInput.selectionStart,promptInput.selectionEnd,activeSession()]")
    assert before == ['promptInput', len(DRAFT), len(DRAFT), 'ReviewFixture']
    assert js("getSelection().isCollapsed")
    if entry == 'preview':
        assert js("document.querySelector('.conversation-preview').hidden")
    capture(client, 'desktop-caret-'+entry)
    client.call('Input.insertText', text='!')
    assert js("promptInput.value") == DRAFT+'!'
    assert js("packets.filter(p=>p.type==='input').length") == 0


def test_stale_reference_keeps_focus_and_selection(cockpit):
    js, wait, client = prepare(cockpit, [message('source', 'Use the exact number.')])
    # The agent list is read again every 3 s. Once it names the new file, the conversation starts over
    # and the selection goes with it: hold the list while this looks at the time before that.
    js("window.fetch=(url,...args)=>String(url).startsWith('/telemetry/agents')?new Promise(()=>{}):originalFetch(url,...args)")
    js("document.querySelector('.conversation-scroll').focus()")
    js("window.beforeFocus=document.activeElement;currentAgents[0].transcript_path='/fixture/replaced.jsonl'")
    select_passage(js, wait, '[data-event-id=source] .conversation-text', opens=False)
    js('new Promise(done=>setTimeout(done,700))')
    assert js("document.activeElement===beforeFocus")
    assert js("getSelection().toString()") == 'Use the exact number.'
    assert js("document.querySelector('.conversation-reply-reference').hidden")
    assert not js("Boolean(document.querySelector('.conversation-panel .conversation-pdf-region-editor:not([hidden])'))")
