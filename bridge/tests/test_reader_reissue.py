"""An open Reader can outlive the backend that issued its chips."""
import base64

import pytest

from test_conversation_file_pin_browser import reader
from test_conversation_input_images import png
from test_conversation_review_regressions import cockpit


@pytest.mark.parametrize('change', ['restart', 'conversation', 'row', 'file', 'expired-again'])
def test_reissue_visible_chip_once(cockpit, change):
    js, wait = reader(cockpit)
    js("files.image='" + base64.b64encode(png()).decode() + "'")
    js("""files.row={...files.row,references:[{...files.refs[0],id:'Z'.repeat(32)}]};
        files.source.reference=async id=>{
          files.opened.push(id);
          if(id==='M'.repeat(32)||files.expire)throw Object.assign(Error('expired'),{code:'reference_expired'});
          return {kind:'image',mime:'image/png',data:files.image,width:640,height:400};
        };
        document.dispatchEvent(new Event('oc:reader-connection'))""")
    js({'restart': 'files.older=true', 'conversation': "files.scope='e'.repeat(64)",
        'row': "files.row.id='121'", 'file': "files.row.references[0].file_pin_key='e'.repeat(64)",
        'expired-again': 'files.expire=true'}[change])
    js.press('.conversation-files .conversation-file')
    wait("""document.querySelector('.conversation-preview-image')?.naturalWidth>0||
        document.querySelector('.conversation-preview-content')?.textContent==='expired'""")
    assert js('files.opened') == ['M' * 32] + (['Z' * 32] if change in ('restart', 'expired-again') else [])
    assert js('files.reads') == [1]
    assert js("!!document.querySelector('.conversation-preview-image')") == (change == 'restart')
    if change == 'restart':
        js.press('.conversation-preview-close')
        js.press('.conversation-files .conversation-file')
        wait("document.querySelector('.conversation-preview-image')?.naturalWidth>0")
        assert js('files.reads') == [1]
        assert js('files.opened.at(-1)') == 'Z' * 32
