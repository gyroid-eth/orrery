"""The texts of a PDF page that are said, and the cockpit's way to hear them."""
import asyncio
import json

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
import pytest

import orrery_backend as backend
import pdf_reading
import voice_tts
from test_conversation_pdf_page import note_pdf, served
from test_markdown_document_media import vault


def cut(text, start=0):
    return pdf_reading.clips(text, [[start, sum(char not in " \n" for char in text)]])


def test_japanese_lines_are_joined_and_cut_at_sentences():
    first, second = "あ" * 50 + "。", "い" * 50 + "。"
    text = first[:30] + "\n" + first[30:] + second[:10] + "\n" + second[10:]
    assert cut(text, 7) == [dict(text=first, spans=[[7, 58]]), dict(text=second, spans=[[58, 109]])]


def test_english_words_divided_over_lines_are_put_together():
    (clip,) = cut("Paper boats are remark-\nably stable, see Fig. 2 for\nthe result.")
    assert clip["text"] == "Paper boats are remarkably stable, see Fig. 2 for the result."
    # The hyphen has a place on the page but is not said.
    assert clip["spans"] == [[0, 19], [20, 52]]


def test_long_english_is_cut_after_a_sentence_and_not_after_a_short_form():
    one = "The boats were tested in a tank as shown in Fig. 3 and by Smith et al. in an earlier work on the same shape."
    two = "They floated for a whole day without any change in the depth or in the angle."
    assert [clip["text"] for clip in cut(one + " " + two)] == [one, two]
    # No sentence ends in time: at a pause, and never inside a word.
    words = ("floating " * 40).strip()
    parts = [clip["text"] for clip in cut(words)]
    assert len(parts) > 1 and " ".join(parts) == words


def test_numeric_table_keeps_the_speech_time_limit():
    table = "結果。\n\n" + "\n\n".join(str(i) for i in range(60))
    parts = cut(table)
    assert all(sum(map(pdf_reading._weight, c["text"])) <= pdf_reading.CLIP_WEIGHT for c in parts)
    assert "".join(c["text"].replace(" ", "") for c in parts) == table.replace("\n", "")
    assert [c["text"] for c in cut("Done. 1.1. 次の章。")] == ["Done.", "1.1. 次の章。"]


def test_number_belongs_to_the_following_item_and_keeps_its_places():
    assert [c["text"] for c in cut("Done. 1. 速い。2. Fast.")] == ["Done.", "1. 速い。", "2. Fast."]
    assert cut("3.\n\n速い。\n\n100%") == [dict(text="3. 速い。 100%", spans=[[0, 2], [2, 5], [5, 9]])]
    parts = cut("1. " + "速" * 90)
    assert parts[0]["text"].startswith("1. 速")
    assert [c["text"] for c in cut("1. Fast. 2. Light.")] == ["1. Fast. 2. Light."]


def test_a_sentence_in_the_other_language_is_said_on_its_own():
    parts = ["船は浮いた。", "The next step is to test other paper.", "A4 の紙も試す。これから行う。"]
    assert [clip["text"] for clip in cut(" ".join(parts))] == parts
    # The number of a heading stays with it.
    assert [clip["text"] for clip in cut("1. はじめに\n\n2. Methods")] == ["1. はじめに", "2. Methods"]


def test_paragraphs_and_separate_runs_keep_their_places():
    assert pdf_reading.clips("見出し 一\n\n本文です。", [[0, 4], [20, 5]]) == [
        dict(text="見出し、一", spans=[[0, 4]]), dict(text="本文です。", spans=[[20, 25]])]
    assert cut("* * *\n\n—") == []
    with pytest.raises(ValueError):
        pdf_reading.clips("本文", [[0, 5]])


def reply(**change):
    return json.dumps(dict(dict(page=1, page_count=3, text="本文です。", at=[[4, 5]], layout="one_column", warnings=[]),
                           **change)).encode()


@pytest.fixture
def reader(monkeypatch):
    calls = []
    monkeypatch.setenv("ORRERY_PDF_PAGE_READER", "/fixture/reader")

    def run(raw, page, command=None):
        calls.append(command)
        return calls_reply[0]

    calls_reply = [reply()]
    monkeypatch.setattr(backend, "_run_pdf_note_renderer", run)
    return calls, calls_reply


def test_a_page_is_returned_as_texts_with_the_version_of_its_file(note_pdf, reader):
    store, document, *_ = note_pdf
    calls, answer = reader

    async def check():
        async with served(store) as post:
            ask = lambda **body: post(dict(document=document, target="report.pdf", **body))
            status, page = await ask(pdf_speech=2)
            assert status == 200 and page["pages"] == 3 and page["clips"] == [dict(text="本文です。", spans=[[4, 9]])]
            assert len(page["pdf_version"]) == 64 and page["skipped"] is False
            await ask(pdf_speech=2, start=40)
            assert calls == [["/fixture/reader", "2"], ["/fixture/reader", "2", "40"]]
            # A picture has nothing to read; text whose order is not known is left out and told.
            answer[0] = reply(text="", at=[], layout="error", warnings=["no_text_layer"])
            assert (await ask(pdf_speech=2))[1]["clips"] == []
            answer[0] = reply(at=[], layout="source_order", warnings=["unverified_line_geometry"])
            page = (await ask(pdf_speech=2))[1]
            assert page["clips"] == [] and page["skipped"] is True
            for broken in (reply(text="", at=[], layout="error", warnings=["locked_pdf"]), b"no", reply(at=[[0, 2]])):
                answer[0] = broken
                status, page = await ask(pdf_speech=2)
                assert status != 200 and page["error"] == "pdf_text_unavailable"
    asyncio.run(check())


@pytest.mark.parametrize("change", [dict(pdf_speech=0), dict(pdf_speech="1"), dict(pdf_speech=1, start=-1),
                                    dict(pdf_speech=1, start="1"), dict(pdf_speech=1, pdf_page=1), dict(pdf_page=1, start=1)])
def test_malformed_requests_for_texts_are_refused(note_pdf, reader, change):
    store, document, *_ = note_pdf

    async def check():
        async with served(store) as post:
            status, page = await post(dict(document=document, target="report.pdf", **change))
            assert status != 200 and page["error"] == "invalid_query" and reader[0] == []
    asyncio.run(check())


class Voice:
    """The voice's own program, replaced: it counts what is made and never starts one."""

    def __init__(self, monkeypatch):
        self.talking, self.allowed, self.snapshot, self.making, self.most, self.said = False, True, "files", 0, 0, []
        self.go = asyncio.Event()
        self.keys = []
        self.go.set()
        monkeypatch.setattr(voice_tts, "prepare", lambda cache, install: self.snapshot if install is False else 1 / 0)
        monkeypatch.setattr(voice_tts, "synthesize", self.synthesize)

    async def synthesize(self, root, cwd, snapshot, text, key="Preston"):
        self.making += 1
        self.most = max(self.most, self.making)
        try:
            await self.go.wait()
        finally:
            self.making -= 1
        if text == "broken":
            raise RuntimeError(text)
        self.said.append(text)
        self.keys.append(key)
        return b"RIFF" + text.encode()


def heard(monkeypatch, scenario):
    async def run():
        voice = Voice(monkeypatch)
        app = web.Application()
        pdf_reading.Pages(lambda request: voice.allowed, lambda request: voice.allowed, lambda: voice.talking).add_to(app)
        async with TestClient(TestServer(app)) as client:
            async def say(text):
                async with client.post("/voice/pdf/say", json=dict(text=text)) as answer:
                    return answer.status, await (answer.read() if answer.status == 200 else answer.json())
            await scenario(voice, client, say)
    asyncio.run(asyncio.wait_for(run(), 20))


def test_reading_voices_by_language_and_choice_for_each_clip(monkeypatch):
    import voice_scientists as voices
    monkeypatch.setattr(voices, "names", lambda: ["Curie", "Euler"])
    monkeypatch.setattr(voices.english, "names", lambda: ["Curie"])

    async def scenario(voice, client, say):
        async with client.post("/voice/pdf/voices", json={}) as answer:
            assert answer.status == 200
            assert await answer.json() == {"ja": ["Curie", "Euler"], "en": ["Curie"]}
        for clip in cut("波を測る。 Measure the wave."):
            async with client.post("/voice/pdf/say", json={"text": clip["text"], "voice": "Curie"}) as answer:
                assert answer.status == 200
        assert voice.keys == ["Preston+Curie"] * 2
        assert (await say("Default."))[0] == 200 and voice.keys[-1] == "Preston"
        for invalid in [None, [], "x+y", "../file", "x"*33]:
            async with client.post("/voice/pdf/say", json={"text":"Test.", "voice":invalid}) as answer:
                assert answer.status == 400
        voice.allowed = False
        async with client.post("/voice/pdf/voices", json={}) as answer:
            assert answer.status == 403
    heard(monkeypatch, scenario)


def test_viewer_page_split_only_accepts_bounded_local_positions(monkeypatch):
    async def scenario(voice, client, say):
        path = "/voice/pdf/split"
        data = dict(text="紙の\n船", runs=[[8, 2], [1, 1]])
        response = await client.post(path, json=data)
        assert await response.json() == {"clips": [{"text": "紙の船", "spans": [[8, 10], [1, 2]]}]}
        for runs in ([[1, 2]], [[-1, 3]], [[True, 3]], [[1, 10**9]], [[0, 1]] * 2001):
            assert (await client.post(path, json=dict(data, runs=runs))).status == 400
        assert (await client.post(path, json=dict(data, text="a"*32001))).status == 400
        voice.allowed = False
        assert (await client.post(path, json=data)).status == 403
    heard(monkeypatch, scenario)


def test_a_text_comes_back_as_sound_and_only_two_are_made_at_once(monkeypatch):
    async def scenario(voice, client, say):
        voice.go.clear()
        asked = [asyncio.create_task(say(text)) for text in ("一つ目。", "Two.", "三つ目。")]
        while voice.making < 2:
            await asyncio.sleep(0.01)
        await asyncio.sleep(0.05)
        voice.go.set()
        assert [status for status, _ in await asyncio.gather(*asked)] == [200] * 3
        assert voice.most == 2 and sorted(voice.said) == sorted(("一つ目。", "Two.", "三つ目。"))
        async with client.post("/voice/pdf/say", json=dict(text="本文。")) as answer:
            assert answer.content_type == "audio/wav" and answer.headers["Cache-Control"] == "no-store"
    heard(monkeypatch, scenario)


@pytest.mark.parametrize("text", ["", "。。。", 5, None, "あ" * 401, "一行目\n二行目", "a\x00b"])
def test_only_one_short_text_is_taken(monkeypatch, text):
    async def scenario(voice, client, say):
        assert await say(text) == (400, dict(error="invalid_text")) and voice.said == []
    heard(monkeypatch, scenario)


def test_other_pages_and_large_requests_are_refused(monkeypatch):
    async def scenario(voice, client, say):
        async with client.post("/voice/pdf/say", json=dict(text="あ" * 5000)) as answer:
            assert answer.status == 413
        voice.allowed = False
        for method, path in (("POST", "say"), ("GET", "watch")):
            async with client.request(method, "/voice/pdf/" + path, json=dict(text="本文。")) as answer:
                assert answer.status == 403
        assert voice.said == []
    heard(monkeypatch, scenario)


def test_a_missing_voice_is_told_and_found_once_it_is_installed(monkeypatch):
    async def scenario(voice, client, say):
        voice.snapshot = None
        assert await say("本文。") == (409, dict(error="speech_missing"))
        voice.snapshot = "files"
        assert (await say("broken")) == (502, dict(error="speech_failed"))
        assert (await say("本文。"))[0] == 200
    heard(monkeypatch, scenario)


def test_a_conversation_stops_what_is_being_made(monkeypatch):
    async def scenario(voice, client, say):
        voice.go.clear()
        asked = asyncio.create_task(say("本文。"))
        while not voice.making:
            await asyncio.sleep(0.01)
        voice.talking = True
        assert await asked == (409, dict(error="voice_in_use")) and voice.making == 0
        assert await say("本文。") == (409, dict(error="voice_in_use"))
    heard(monkeypatch, scenario)


def test_a_reading_that_is_closed_stops_what_is_being_made(monkeypatch):
    async def scenario(voice, client, say):
        voice.go.clear()
        asked = asyncio.create_task(say("本文。"))
        while not voice.making:
            await asyncio.sleep(0.01)
        asked.cancel()
        while voice.making:
            await asyncio.sleep(0.01)
    heard(monkeypatch, scenario)


def test_the_watch_tells_a_conversation_and_another_sound_output(monkeypatch):
    place = ["7.1"]
    monkeypatch.setattr(pdf_reading.sound_output, "name", lambda: place[0])

    async def scenario(voice, client, say):
        async def watch(**query):
            async with client.get("/voice/pdf/watch", params=query) as answer:
                return await answer.json()
        assert await watch() == await watch(now="") == dict(stop=None, output="7.1")
        waiting = asyncio.create_task(watch(now="7.1"))
        await asyncio.sleep(0.3)
        assert not waiting.done()
        place[0] = "7.2"  # The jack of one device gave way to its speakers.
        assert await waiting == dict(stop="output", output="7.2")
        # Changed between two watches.
        assert await watch(now="7.1") == dict(stop="output", output="7.2")
        voice.talking = True
        assert (await watch(now="7.2"))["stop"] == "conversation"
        # Where the output cannot be told, a conversation still is, at once.
        voice.talking, place[0] = False, None
        waiting = asyncio.create_task(watch(now=""))
        await asyncio.sleep(0.3)
        assert not waiting.done()
        voice.talking = True
        assert await asyncio.wait_for(waiting, 1) == dict(stop="conversation", output=None)
    heard(monkeypatch, scenario)


def test_reading_does_not_hold_up_the_end_of_the_backend(monkeypatch):
    async def scenario(voice, client, say):
        voice.go.clear()
        waiting = [asyncio.create_task(client.get("/voice/pdf/watch", params=dict(now=""))),
                   asyncio.create_task(say("本文。"))]
        while not voice.making:
            await asyncio.sleep(0.01)
        began = asyncio.get_running_loop().time()
        await client.server.close()
        assert asyncio.get_running_loop().time() - began < 3 and voice.making == 0
        await asyncio.gather(*waiting, return_exceptions=True)
    heard(monkeypatch, scenario)
