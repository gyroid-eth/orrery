"""Actual browser requests to the fixture server, including an interrupted draft."""
import base64
import json

import pytest

from test_conversation_input_images import png
from test_conversation_review_regressions import cockpit  # noqa: F401
from test_prompt_composer import recipients


class Uploads:
    fail_at = 2

    def upload(self, path, body):
        self.calls.append((path, body))
        if len(self.calls) == self.fail_at:
            return 403, {'error': 'file_folder_full'}
        return 200, {'path': './.orrery-input-files/'+format(len(self.calls), '032x')+'.txt'}


server = Uploads()


def choose(cockpit):
    server.calls = []
    server.fail_at = 2
    js, wait, client = recipients(cockpit)
    js("""promptInput.value='Compare these';promptInput.dispatchEvent(new Event('input'));
      promptFiles.add([new File([Uint8Array.from(atob(%s),c=>c.charCodeAt(0))],'Lake.png',{type:'image/png'}),
                       new File(['Plan'],'Plan.pdf'),new File(['Notes'],'Notes.md')])"""
       % json.dumps(base64.b64encode(png()).decode()))
    return js, wait, client


@pytest.mark.parametrize('cockpit', [server], indirect=True)
@pytest.mark.parametrize('remote', [False, True])
def test_send_retries_only_the_failed_file(cockpit, remote):
    js, wait, _ = choose(cockpit)
    if remote:
        js("""window.remoteUpload=()=>uploadRemoteAttachments({machine:'lab',name:'Sample'},promptFiles.entries,
            {mode:'mobile_input',epoch:'one',choice:'choice',revision:'rev'});
            void remoteUpload().catch(()=>{})""")
    else:
        js('void sendPrompt()')
    wait("!promptBusy&&!!document.querySelector('#promptFiles .prompt-upload-note.failed')")
    assert js("promptInput.value") == 'Compare these'
    assert not js("packets.some(p=>p.type==='submit-prompt')")
    assert js("document.querySelectorAll('#promptFiles .prompt-upload-note.failed').length") == 1
    assert len(server.calls) == 3
    if remote:
        assert len(js('remoteUpload()')) == 3
        assert all(path.startswith('/telemetry/peer-relay/lab/view/terminal/') for path, _ in server.calls)
    else:
        js('void sendPrompt()')
        wait("!promptBusy&&!promptFiles.entries.length")
        assert js("packets.filter(p=>p.type==='submit-prompt').map(p=>p.data)") == [
            'Compare these\n\n'+'\n'.join('./.orrery-input-files/'+format(i, '032x')+'.txt' for i in [1,4,3])]
    assert len(server.calls) == 4 and server.calls[1] == server.calls[3]
    assert not js("document.querySelector('#promptFiles .prompt-upload-note.failed')")


@pytest.mark.parametrize('cockpit', [server], indirect=True)
def test_retry_cannot_follow_a_different_recipient(cockpit):
    js, wait, _ = choose(cockpit)
    js('void sendPrompt()')
    wait("!promptBusy&&!!document.querySelector('#promptFiles .prompt-upload-note.failed')")
    js("promptRecipients.set(['QuietCopernicus'])")
    js.press()
    wait('!promptBusy&&!promptFiles.entries.length')
    assert [b['session'] for _, b in server.calls] == ['ReviewFixture']*3+['QuietCopernicus']*3
    assert js("packets.filter(p=>p.type==='submit-prompt').map(p=>p.paneId)") == ['%902']


@pytest.mark.parametrize('cockpit', [server], indirect=True)
@pytest.mark.parametrize('first', [True, False])
def test_partial_send_only_retries_the_missing_recipient(cockpit, first):
    js, wait, _ = choose(cockpit)
    server.fail_at = 2 if first else 5
    js("promptRecipients.set(['ReviewFixture','QuietCopernicus']);void sendPrompt()")
    wait("!promptBusy&&!!document.querySelector('#promptFiles .prompt-upload-note.failed')")
    assert js('promptRecipients.names') == ['ReviewFixture' if first else 'QuietCopernicus']
    assert js('promptInput.value') == 'Compare these'
    assert len(server.calls) == 6
    assert js("packets.filter(p=>p.type==='submit-prompt').map(p=>p.paneId)") == ['%902' if first else '%901']
    js.press()
    wait('!promptBusy&&!promptFiles.entries.length')
    assert len(server.calls) == 7 and server.calls[-1] == server.calls[server.fail_at-1]
    assert sorted(js("packets.filter(p=>p.type==='submit-prompt').map(p=>p.paneId)")) == ['%901', '%902']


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
    assert [body['label'] for _, body in server.calls] == ['Keep.md']
    js.press()
    wait('!promptBusy&&!promptFiles.entries.length')
    assert len(server.calls) == 1
    assert js("packets.filter(p=>p.type==='submit-prompt').length") == 1
