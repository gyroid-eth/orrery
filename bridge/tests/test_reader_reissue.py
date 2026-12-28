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


def test_expired_html_retries_open_only(cockpit):
    js, wait = reader(cockpit)
    js("""conversationView.close();
      Object.assign(files.refs[0],{label:'sample.html',format:'html',html_location:'1'.repeat(64)});
      files.calls=[];
      files.source.pathRequest=async(url,body)=>{
        const op=body.edit?'save':body.html?'browser':'read';
        files.calls.push([op,body.ref]);
        if(op!=='read'||body.ref==='M'.repeat(32))
          throw Object.assign(Error('expired'),{code:'reference_expired'});
        return {document_path:'/fixture/sample.html',text:'<h1>Sample</h1>',editable:['Sample']};
      };
      const html=window.OrreryHtml;
      window.OrreryHtml={...html,open(options,signal){
        files.viewer=options;return html.open(options,signal);
      }};
      conversationView.open()""")
    wait("!!document.querySelector('.conversation-files .conversation-file')")
    js("files.row={...files.row,references:[{...files.refs[0],id:'Z'.repeat(32)}]}")
    js.press('.conversation-files .conversation-file')
    wait("""!!document.querySelector('iframe[title="HTML preview"]')||
        document.querySelector('.conversation-preview-content')?.textContent==='expired'""")
    fresh = 'Z' * 32
    assert js('files.calls') == [['read', 'M' * 32], ['read', fresh]]
    assert js('files.viewer.pinSource.id') == fresh
    js("files.viewer.browser()")
    assert js("files.viewer.read(new AbortController().signal,{old:'Sample',new:'Draft'}).catch(e=>e.code)") == 'reference_expired'
    assert js('files.calls.slice(2)') == [['browser', fresh], ['save', fresh]]
    assert js('files.reads') == [1]
