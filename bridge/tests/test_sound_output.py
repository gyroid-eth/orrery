"""Where the Mac plays sound. CoreAudio is a stand-in that calls back from its own thread, as the real one does."""
import asyncio
import threading
import time

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

import sound_output

OUTPUT, JACK, WIRE = b"dOut", b"ssrc", b"tran"
SPEAKERS, PLUGGED, AIRPODS, SCREEN = "50.ispk.bltn", "50.hdpn.bltn", "60..blue", "70..hdmi"


class CoreAudio:
    def __init__(self):
        word = lambda text: int.from_bytes(text, "big")
        self.values = {(1, OUTPUT): 50, (50, JACK): word(b"ispk"), (50, WIRE): word(b"bltn"),
                       (60, WIRE): word(b"blue"), (70, WIRE): word(b"hdmi")}
        self.heard, self.deaf = {}, False

    @staticmethod
    def key(thing, address):
        return thing.value, address._obj.selector.to_bytes(4, "big")

    def AudioObjectAddPropertyListener(self, thing, address, proc, _):
        if self.deaf:
            return 1
        assert self.key(thing, address) not in self.heard
        self.heard[self.key(thing, address)] = proc
        return 0

    def AudioObjectGetPropertyData(self, thing, address, _size, _data, size, value):
        found = self.values.get(self.key(thing, address))
        value._obj.value = found or 0
        return 0 if found is not None else 1

    def change(self, thing, selector, value):
        self.values[thing, selector] = value if isinstance(value, int) else int.from_bytes(value, "big")
        proc = self.heard.get((thing, selector))
        if proc:
            thread = threading.Thread(target=proc, args=(thing, 1, None, None))
            thread.start()
            thread.join()


@pytest.fixture
def core(monkeypatch):
    core = CoreAudio()
    monkeypatch.setattr(sound_output, "_core_audio", lambda: core)
    monkeypatch.setattr(sound_output.sys, "platform", "darwin")
    sound_output._listen.cache_clear()
    yield core
    sound_output._listen.cache_clear()
    assert not sound_output._waiting


def test_only_what_one_person_hears_counts_as_earphones():
    assert [sound_output.earphones(name) for name in (SPEAKERS, PLUGGED, AIRPODS, "61..blea", "62..usb", SCREEN, "0..")] == [
        False, True, True, True, True, False, False]


@pytest.mark.parametrize("deaf", (False, True))
def test_a_change_is_told_at_once_and_noticed_without_word(core, monkeypatch, deaf):
    core.deaf = deaf
    monkeypatch.setattr(sound_output, "PAUSE", 0.4 if deaf else 5)

    async def scenario():
        before = await sound_output.follow(None)
        assert before == SPEAKERS
        for change, after in (((50, JACK, b"hdpn"), PLUGGED), ((1, OUTPUT, 60), AIRPODS), ((1, OUTPUT, 70), SCREEN)):
            waiting = asyncio.create_task(sound_output.follow(before))
            await asyncio.sleep(0.1)
            assert not waiting.done()
            began = time.monotonic()
            await asyncio.to_thread(core.change, *change)
            assert await asyncio.wait_for(waiting, 3) == after
            assert time.monotonic() - began < (1.5 if deaf else 0.5)
            before = after
    asyncio.run(scenario())
    core.change(1, OUTPUT, 50)  # Nobody waits any more.


def served(scenario, allowed=lambda request: True):
    async def run():
        app = web.Application()
        sound_output.add_to(app, allowed)
        async with TestClient(TestServer(app)) as client:
            await scenario(client)
    asyncio.run(run())


def test_the_page_is_told_where_the_sound_goes(core):
    async def scenario(client):
        async def ask(output):
            async with client.get("/voice/output", params=output and {"now": output}) as answer:
                assert answer.status == 200 and answer.headers["Cache-Control"] == "no-store"
                return await answer.json()
        core.change(1, OUTPUT, 60)
        assert await ask(None) == dict(output=AIRPODS, earphones=True)
        waiting = asyncio.create_task(ask(AIRPODS))
        await asyncio.sleep(0.2)
        assert not waiting.done()
        core.change(1, OUTPUT, 50)
        assert await waiting == dict(output=SPEAKERS, earphones=False)
        # Changed between two questions.
        assert await ask(AIRPODS) == dict(output=SPEAKERS, earphones=False)
        # A page that waits does not hold up the end of the backend.
        waiting = asyncio.create_task(client.get("/voice/output", params={"now": SPEAKERS}))
        await asyncio.sleep(0.2)
        began = time.monotonic()
        await client.server.close()
        assert time.monotonic() - began < 3
        await asyncio.gather(waiting, return_exceptions=True)
    served(scenario)


def test_other_pages_get_no_answer(core):
    async def scenario(client):
        async with client.get("/voice/output") as answer:
            assert answer.status == 403
    served(scenario, lambda request: False)


def test_other_systems_have_no_answer(monkeypatch):
    monkeypatch.setattr(sound_output.sys, "platform", "linux")
    monkeypatch.setattr(sound_output, "_core_audio", lambda: pytest.fail("no CoreAudio here"))

    async def scenario(client):
        async with client.get("/voice/output") as answer:
            assert await answer.json() == dict(output=None, earphones=False)
    served(scenario)


def test_the_backend_answers_its_own_page_only(monkeypatch):
    import orrery_backend
    monkeypatch.setattr(sound_output, "name", lambda: AIRPODS)

    async def run():
        async with TestClient(TestServer(orrery_backend.create_app("tmux"))) as client:
            own = str(client.make_url("")).rstrip("/")
            for path in ("/voice/output", "/voice/pdf/watch"):
                # A browser names no origin when its own page only reads.
                for headers, status in (({"Sec-Fetch-Site": "same-origin"}, 200), ({"Origin": own}, 200),
                                        ({"Sec-Fetch-Site": "cross-site"}, 403), ({"Origin": "http://example.invalid"}, 403)):
                    async with client.get(path, headers=headers) as answer:
                        assert answer.status == status
                # A page that waits is no work that a restart has to wait for.
                waiting = asyncio.create_task(client.get(path, params={"now": AIRPODS}))
                await asyncio.sleep(0.2)
                assert not waiting.done() and not client.app[orrery_backend.BACKEND_ACTIVITY_KEY].operations
                waiting.cancel()
                await asyncio.gather(waiting, return_exceptions=True)
    asyncio.run(run())
