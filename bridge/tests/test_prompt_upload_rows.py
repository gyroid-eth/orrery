"""Actual browser requests to the fixture server, including an interrupted draft."""
import base64
import json

import pytest

from test_conversation_input_images import png
from test_conversation_review_regressions import cockpit  # noqa: F401
from test_prompt_composer import recipients


class Uploads:
    def upload(self, path, body):
        self.calls.append((path, body))
        if len(self.calls) == 2:
            return 403, {'error': 'file_folder_full'}
        return 200, {'path': './.orrery-input-files/'+format(len(self.calls), '032x')+'.txt'}


server = Uploads()


def choose(cockpit):
    server.calls = []
    js, wait, client = recipients(cockpit)
    js("""promptInput.value='Compare these';promptInput.dispatchEvent(new Event('input'));
      promptFiles.add([new File([Uint8Array.from(atob(%s),c=>c.charCodeAt(0))],'Lake.png',{type:'image/png'}),
                       new File(['Plan'],'Plan.pdf'),new File(['Notes'],'Notes.md')])"""
       % json.dumps(base64.b64encode(png()).decode()))
    return js, wait, client


@pytest.mark.parametrize('cockpit', [server], indirect=True)
@pytest.mark.parametrize('remote', [False, True])
def test_retry_stages_only_the_failed_file(cockpit, remote):
    js, wait, _ = choose(cockpit)
    if remote:
        js("""window.remoteUpload=()=>uploadRemoteAttachments({machine:'lab',name:'Sample'},promptFiles.entries,
            {mode:'mobile_input',epoch:'one',choice:'choice',revision:'rev'});
            void remoteUpload().catch(()=>{})""")
    else:
        js('void sendPrompt()')
    wait("!promptBusy&&!!document.querySelector('#promptFiles .prompt-upload-retry:not([hidden])')")
    assert js("promptInput.value") == 'Compare these'
    assert not js("packets.some(p=>p.type==='submit-prompt')")
    assert js("document.querySelectorAll('#promptFiles .prompt-upload-retry:not([hidden])').length") == 1
    assert len(server.calls) == 3
    js.press('#promptFiles .prompt-upload-retry:not([hidden])')
    wait("!promptFiles.pending&&!document.querySelector('#promptFiles .prompt-upload-retry:not([hidden])')")
    assert len(server.calls) == 4 and server.calls[1] == server.calls[3]
    assert not js("packets.some(p=>p.type==='submit-prompt')")
    if remote:
        assert len(js('remoteUpload()')) == 3
        assert all(path.startswith('/telemetry/peer-relay/lab/view/terminal/') for path, _ in server.calls)
    else:
        js('void sendPrompt()')
        wait("!promptBusy&&!promptFiles.entries.length")
        assert js("packets.filter(p=>p.type==='submit-prompt').map(p=>p.data)") == [
            'Compare these\n\n'+'\n'.join('./.orrery-input-files/'+format(i, '032x')+'.txt' for i in [1,4,3])]
    assert len(server.calls) == 4


@pytest.mark.parametrize('cockpit', [server], indirect=True)
def test_retry_cannot_follow_a_different_recipient(cockpit):
    js, wait, _ = choose(cockpit)
    js('void sendPrompt()')
    wait("!promptBusy&&!!document.querySelector('#promptFiles .prompt-upload-retry:not([hidden])')")
    js("promptRecipients.set(['QuietCopernicus'])")
    js.press('#promptFiles .prompt-upload-retry:not([hidden])')
    wait("toastEl.textContent.includes('Recipient changed')")
    assert len(server.calls) == 3 and js("promptFiles.entries.length") == 3
    assert not js("packets.some(p=>p.type==='submit-prompt')")


@pytest.mark.parametrize('cockpit', ['reply-demo'], indirect=True)
def test_demo_masks_names_and_previews_without_disabling_remove(cockpit):
    js, wait, _ = choose(cockpit)
    wait('OrreryDemo.on')
    assert not js("document.querySelector('#promptFiles img')")
    assert 'Lake.png' not in js("document.querySelector('#promptFiles').outerHTML")
    js.press('#promptFiles .prompt-file-remove')
    assert js('promptFiles.entries.length') == 2


@pytest.mark.parametrize('cockpit', [server], indirect=True)
def test_cancel_during_real_upload_keeps_the_other_files(cockpit):
    js, wait, client = choose(cockpit)
    client.call('Network.emulateNetworkConditions', offline=False, latency=0,
                downloadThroughput=-1, uploadThroughput=32000)
    js("""promptFiles.clear();promptFiles.add([new File([new Uint8Array(400000)],'Movie.mp4'),
      new File(['Kept'],'Keep.md')]);void sendPrompt()""")
    wait("!!document.querySelector('#promptFiles progress:not([hidden])')?.value")
    js.press('#promptFiles .prompt-file-remove')
    wait('!promptBusy')
    assert js('promptFiles.entries.map(e=>e.name)') == ['Keep.md']
    assert js('promptInput.value') == 'Compare these'
    assert not js("packets.some(p=>p.type==='submit-prompt')")
