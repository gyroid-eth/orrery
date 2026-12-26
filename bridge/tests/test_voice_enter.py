"""Enter during Dictation sends the last spoken words too, and only once."""
import asyncio
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import orrery_backend  # noqa: E402
import voice_gateway  # noqa: E402
from test_voice_follow import run  # noqa: E402

FRAME = bytes(640)


def feed(turns, voiced, frames):
    for _ in range(frames):
        turns.add(voiced, FRAME)


def drain(turns, *texts):
    """Answer each recognition with the next text. Return the events in order."""
    events, texts = [], list(texts)
    while (item := turns.advance()) is not None:
        if isinstance(item, dict):
            events.append(item)
        else:
            turns.resolve({"generation": turns.generation, "text": texts.pop(0)})
    return [event.get("text", "finished") for event in events]


@pytest.mark.parametrize("pause", [0, 10, 60, 74])
def test_finish_ends_speech_without_the_pause(pause):
    turns = voice_gateway.Turns()
    feed(turns, True, 30)
    feed(turns, False, pause)
    turns.finish()
    # Unfinished wording would normally wait for more.
    assert drain(turns, "この画面の") == ["この画面の", "finished"]


def test_finish_answers_at_once_without_speech():
    turns = voice_gateway.Turns()
    turns.finish()
    assert drain(turns) == ["finished"]
    assert drain(turns) == []


def test_later_speech_stays_out_of_the_finished_part():
    turns = voice_gateway.Turns()
    feed(turns, True, 30)
    turns.finish()
    assert not isinstance(turns.advance(), dict)
    feed(turns, True, 30)
    turns.resolve({"generation": 0, "text": "one"})
    assert drain(turns) == ["one", "finished"]
    feed(turns, False, 80)
    assert drain(turns, "two") == ["two"]


def test_reset_forgets_the_finish():
    turns = voice_gateway.Turns()
    feed(turns, True, 30)
    turns.finish()
    turns.reset()
    assert drain(turns) == []


ENTER = """
      click('Dict');ws.sent.length=0;promptInput.value='最初の文。';
      const enter=()=>sendPrompt({fromEnter:true}),asked=()=>ws.sent.filter(s=>s==='finish').length;
      const text=value=>emit({generation:generation(),text:value}),end=()=>emit({generation:generation(),finished:true});
      // click() above moved the generation once.
      generation=()=>base+ws.sent.filter(s=>['playback','barge_in','playback_end'].includes(s)).length;
"""


def enter(body):
    run("enter", "let base=generation()+1;" + ENTER + body, "{}")


def test_enter_waits_for_the_last_words_and_sends_once():
    enter("""
      say(10);enter();enter();
      assert.deepEqual([submitted,asked()],[[],1]);
      text('最後の言葉。');assert.deepEqual(submitted,[]);
      end();end();
      assert.deepEqual(submitted,[['QuietCurie','最初の文。最後の言葉。']]);
      // Nothing new was said, so the next Enter does not wait.
      promptInput.value='typed';enter();
      assert.deepEqual([submitted.at(-1),asked()],[['QuietCurie','typed'],1]);
    """)


def test_enter_without_speech_does_not_wait():
    enter("""
      quiet(100);frames(2,1);enter();
      assert.deepEqual([submitted,asked()],[[['QuietCurie','最初の文。']],0]);
    """)


@pytest.mark.parametrize("change, reason", [
    ("click('Talk');", "Voice mode changed"),
    ("click('Close');", "Voice closed"),
    ("emit({generation:generation(),too_long:true});", "Too long"),
])
def test_a_change_while_waiting_keeps_the_draft(change, reason):
    enter("""
      say(10);enter();%s
      text('最後の言葉。');end();await settle();
      assert.deepEqual(submitted,[]);
      assert.ok(promptInput.value.startsWith('最初の文。'));
      assert.deepEqual(toasts.filter(t=>t.startsWith('Not sent')),['Not sent · %s']);
    """ % (change, reason))


def test_a_new_recipient_while_waiting_is_explained():
    enter("""
      say(10);enter();front='SunnyEuler';
      text('最後の言葉。');end();await settle();
      assert.deepEqual([submitted,promptInput.value],[[],'最初の文。最後の言葉。']);
      assert.equal(notice(),moved('QuietCurie','SunnyEuler'));
      enter();
      assert.deepEqual([submitted,notice()],[[],moved('QuietCurie','SunnyEuler')]);
    """)


def test_a_chosen_recipient_is_not_said_to_have_changed():
    enter("""
      promptRecipients.names=['BoldBohr'];say(10);text('言葉。');front='SunnyEuler';enter();
      assert.deepEqual(submitted,[]);
      assert.equal(notice(),'Not sent. You switched agents after speaking. To send to BoldBohr, click the text box, then press Enter.');
    """)


def test_a_recipient_chosen_while_waiting_needs_only_enter():
    enter("""
      say(10);enter();promptRecipients.names=['BoldBohr'];promptRecipientRevision++;
      text('最後の言葉。');end();
      assert.deepEqual([submitted,notice()],[[],null]);
      assert.equal(toasts.at(-1),'Not sent. The recipient changed. Press Enter to send to BoldBohr.');
      enter();assert.equal(submitted.length,1);
    """)


def test_slow_recognition_keeps_the_draft():
    enter("""
      const real=global.setTimeout;say(10);
      global.setTimeout=(f,ms)=>real(f,ms===6000?5:ms);enter();global.setTimeout=real;
      await settle();
      assert.deepEqual([submitted,toasts.at(-1)],[[],'Not sent · Recognition is slow']);
      text('最後の言葉。');end();
      assert.deepEqual([submitted,promptInput.value],[[],'最初の文。最後の言葉。']);
    """)


def test_the_first_words_of_a_new_session_count():
    enter("""
      click('Close');click('Start');await settle();emit({ready:'MLX'});base=0;
      say(10);enter();
      assert.deepEqual([submitted,asked()],[[],1]);
    """)


def test_an_older_gateway_is_not_asked():
    enter("""
      click('Close');global.fetch=async()=>({ok:true,json:async()=>({ticket:'sample'})});
      click('Start');await settle();emit({ready:'MLX'});say(10);enter();
      assert.deepEqual([submitted.length,asked()],[1,0]);
    """)


@pytest.mark.parametrize("finish_action", [
    "end();",
    "click('Talk');",
    "click('Close');",
])
def test_refusal_strip_clears_when_untranscribed_speech_ends(finish_action):
    enter("""
      promptInput.value='';
      say(10);front='SunnyEuler';enter();
      assert.equal(get('promptVoiceRefusal').hidden,false);
      %s
      assert.equal(get('promptVoiceRefusal').hidden,true);
    """ % finish_action)


def test_a_real_session_reports_the_finish_after_the_text(monkeypatch):
    from aiohttp import web
    from aiohttp.test_utils import TestClient, TestServer

    script = """
import json, sys
print(json.dumps(dict(ready="MLX")), flush=True)
while line := sys.stdin.buffer.readline():
    generation, length, *_ = line.split()
    sys.stdin.buffer.read(int(length))
    print(json.dumps(dict(generation=int(generation), text="last words")), flush=True)
"""

    async def check():
        gateway = voice_gateway.Gateway(orrery_backend.request_from_own_page,
                                        orrery_backend.BackendActivity().prepare_websocket)
        app = web.Application()
        app.router.add_post("/voice/session", gateway.issue)
        app.router.add_get("/voice/ws", gateway.connect)
        app.on_shutdown.append(gateway.close)
        spawn = asyncio.create_subprocess_exec
        monkeypatch.setattr(asyncio, "create_subprocess_exec",
                            lambda *args, **kwargs: spawn(sys.executable, "-u", "-c", script, **kwargs))
        async with TestClient(TestServer(app)) as client:
            headers = {"Origin": str(client.make_url("/")).rstrip("/")}
            ticket = await (await client.post("/voice/session", headers=headers)).json()
            assert ticket["finish"] is True
            ws = await client.ws_connect("/voice/ws?profile=CPU-Light", headers=headers)
            await ws.send_str(ticket["ticket"])
            while "ready" not in await ws.receive_json():
                pass
            for _ in range(10):
                await ws.send_bytes(b"\x01" + FRAME)
            await ws.send_str("finish")
            events = [await asyncio.wait_for(ws.receive_json(), 5) for _ in range(2)]
            assert events == [{"generation": 0, "text": "last words"}, {"generation": 0, "finished": True}]
            await ws.close()

    asyncio.run(check())
