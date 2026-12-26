"""Read a PDF aloud: a page as short texts with their places, and each text as sound.

The voices are those of Converse, and are only used here. Nothing opens the
microphone, installs a voice or writes a sound to a file.
"""
import asyncio
import re
import sys
import tempfile
from contextlib import suppress

from aiohttp import web

import sound_output
from voice_tts import number_groups, number_only

TEXT_MAX = 400  # Characters in one request. A page's own texts are shorter.
AT_ONCE = 2
# About 13 seconds of speech: 80 kana or kanji, or 160 letters.
CLIP_WEIGHT = 160
SHORT_FORM = re.compile(r"(?:^|[\s(])(?:Figs?|Eqs?|Refs?|Secs?|Dr|Mr|Mrs|Ms|Prof|al|vs|cf|e\.g|i\.e|[A-Z])$")


def _wide(char):
    return char >= "\u2e80"


def _weight(char):
    if char.isalpha():
        return 2 if _wide(char) else 1
    if char.isspace() or char in ".,;:'\"()-":
        return 1
    # Digits and signs are read out as whole words.
    return 5 if char.isascii() or char.isnumeric() else 2


def _joined(lines):
    """The wrapped lines of one paragraph as one, each a list of (character, place).

    Japanese goes on without a space, and a word divided by a hyphen is put together.
    A gap inside a line of Japanese divides a heading or a table cell from what
    follows, so it becomes a pause.
    """
    out = []
    for line in lines:
        words = [[]]
        for item in line:
            if item[0] == " ":
                words.append([])
            else:
                words[-1].append(item)
        for number, word in enumerate(filter(None, words)):
            if out:
                last, first = out[-1][0], word[0][0]
                if not (_wide(last) and _wide(first)):
                    if not number and last in "-\u2010" and len(out) > 1 and out[-2][0].isalpha() and first.islower():
                        out.pop()
                    else:
                        out.append((" ", None))
                elif number and last.isalnum() and first.isalnum():
                    out.append(("、", None))
            out += word
    return out


def _end(line):
    """How much of the line makes the longest natural beginning that fits one clip.

    The two languages have voices of their own, so a sentence in the other one is the next clip.
    """
    used = sentence = pause = 0

    def turns(to):
        before, after = ({_wide(char) for char, _ in part if char.isalpha()} for part in (line[:sentence], line[sentence:to]))
        # A number alone, as in a heading, belongs to either.
        return before and after and (True in before) != (True in after)

    for at, (char, _) in enumerate(line):
        used += _weight(char)
        if used > CLIP_WEIGHT:
            if not sentence and pause and number_only("".join(c for c, _ in line[:pause])):
                return max(at, 1)
            return sentence or pause or max(at, 1)
        after = line[at + 1][0] if at + 1 < len(line) else ""
        if (char in "。！？!?" or char == "．" and not after.isnumeric()
                or char == "." and after.isspace()
                and not SHORT_FORM.search("".join(c for c, _ in line[max(0, at - 6):at]))):
            # A list marker starts the next item, even when the language changes.
            if char in ".．" and number_only("".join(c for c, _ in line[sentence:at])):
                continue
            if turns(at + 1):
                return sentence
            sentence = at + 1
        elif char in "、，;；:： " or char == "," and not after.isnumeric():
            pause = at + 1
    return sentence if turns(len(line)) else len(line)


def clips(text, runs):
    """The page reader's text cut into what is said at once, with the characters it reads.

    `runs` are its [start, count] pairs: the places of the visible characters of
    `text` on the page. `spans` are half-open [from, to) pairs of the same places, in
    reading order.
    """
    places = [place for start, count in runs for place in range(start, start + count)]
    if len(places) != sum(char not in " \n" for char in text):
        raise ValueError("The places do not belong to this text")
    places = iter(places)
    page = [(char, None if char in " \n" else next(places)) for char in text]
    lines = [[]]
    for item in page:
        if item[0] == "\n":
            lines.append([])
        else:
            lines[-1].append(item)
    found, paragraph = [], []
    for line in [*lines, []]:
        if line:
            paragraph.append(line)
            continue
        rest, paragraph = _joined(paragraph), []
        while rest:
            end = _end(rest)
            clip, rest = rest[:end], rest[end:]
            spans = []
            for _, place in clip:
                if place is None:
                    continue
                if spans and spans[-1][1] == place:
                    spans[-1][1] += 1
                else:
                    spans.append([place, place + 1])
            said = "".join(char for char, _ in clip).strip()
            if any(char.isalnum() for char in said):
                found.append({"text": said, "spans": spans})
    result = []
    for start, end in number_groups([clip["text"] for clip in found]):
        group = found[start:end]
        said = " ".join(c["text"] for c in group)
        if len(group) == 1 or len(said) > TEXT_MAX or sum(map(_weight, said)) > CLIP_WEIGHT:
            result.extend(group)
        else:
            result.append({"text": said, "spans": [s for c in group for s in c["spans"]]})
    return result


def _answer(data, status=200):
    return web.json_response(data, status=status, headers={"Cache-Control": "no-store"})


class Pages:
    """The cockpit's way to hear a text. `allowed` tells whether a request comes from its
    own page on this machine, `may_watch` the same for a plain read, which names no origin,
    `talking` whether a voice conversation is going on."""

    def __init__(self, allowed, may_watch, talking):
        self._allowed, self._may_watch, self._talking = allowed, may_watch, talking
        self._making, self._snapshot, self._closing = asyncio.Semaphore(AT_ONCE), None, False

    def _gone(self, request):
        """Nobody waits for the answer any more, or the backend is about to end."""
        return self._closing or request.transport is None or request.transport.is_closing()

    async def close(self, _):
        self._closing = True

    async def _payload(self, request, limit=8 * TEXT_MAX):
        if not self._allowed(request):
            raise web.HTTPForbidden()
        if (request.content_length or 0) > limit or len(await request.read()) > limit:
            raise web.HTTPRequestEntityTooLarge(limit, request.content_length or limit + 1)
        with suppress(ValueError, RecursionError):
            payload = await request.json()
            if isinstance(payload, dict):
                return payload
        raise web.HTTPBadRequest()

    async def split(self, request):
        """Cut a page laid out by the local PDF.js viewer, without making audio."""
        data = await self._payload(request, 256 * 1024)
        text, runs = data.get("text"), data.get("runs")
        if (not isinstance(text, str) or len(text) > 32000
                or re.search(r"[\x00-\x09\x0b-\x1f\x7f-\x9f\ud800-\udfff\u2028\u2029]", text)
                or not isinstance(runs, list) or len(runs) > 2000):
            raise web.HTTPBadRequest()
        # Bound expansion before clips builds a list of individual positions.
        total = 0
        for pair in runs:
            if (not isinstance(pair, list) or len(pair) != 2
                    or any(type(n) is not int for n in pair)
                    or pair[0] < 0 or pair[1] <= 0 or sum(pair) > 1000000):
                raise web.HTTPBadRequest()
            total += pair[1]
        if total != sum(c not in " \n" for c in text):
            raise web.HTTPBadRequest()
        return _answer({"clips": await asyncio.to_thread(clips, text, runs)})

    async def voices(self, request):
        await self._payload(request)
        import voice_scientists as voices
        return _answer(await asyncio.to_thread(lambda: {"ja": voices.names(), "en": voices.english.names()}))

    async def say(self, request):
        data = await self._payload(request)
        text, voice = data.get("text"), data.get("voice", "")
        if not isinstance(voice, str) or voice and not re.fullmatch("[A-Za-z]{2,32}", voice):
            return _answer({"error": "invalid_voice"}, 400)
        if (not isinstance(text, str) or len(text) > TEXT_MAX or not any(char.isalnum() for char in text)
                or re.search(r"[\x00-\x1f\x7f-\x9f\u2028\u2029]", text)):
            return _answer({"error": "invalid_text"}, 400)
        if self._talking():
            return _answer({"error": "voice_in_use"}, 409)
        task = asyncio.create_task(self._make(text, "Preston+" + voice if voice else "Preston"))
        try:
            while not (await asyncio.wait({task}, timeout=0.25))[0]:
                if self._gone(request) or self._talking():
                    return _answer({"error": "voice_in_use"}, 409)
            audio = task.result()
        except Exception as error:
            self._snapshot = None
            print(f"voice: a text of a PDF was not read: {type(error).__name__}", file=sys.stderr)
            return _answer({"error": "speech_failed"}, 502)
        finally:
            task.cancel()
        if audio is None:
            return _answer({"error": "speech_missing"}, 409)
        return web.Response(body=audio, content_type="audio/wav", headers={"Cache-Control": "no-store"})

    async def _make(self, text, key):
        import voice_profiles as cache
        import voice_tts
        async with self._making:
            if self._snapshot is None:
                # The full check, once. Every text still notices a replaced file.
                self._snapshot = await asyncio.to_thread(voice_tts.prepare, cache, False)
            if self._snapshot is None:
                return None
            with tempfile.TemporaryDirectory(prefix="voice-") as cwd:
                return await voice_tts.synthesize(cache.ROOT, cwd, self._snapshot, text, key)

    async def watch(self, request):
        """Why reading has to pause: a conversation began, or the sound goes elsewhere than `now`.
        With `now`, empty if not known, the answer comes when there is news, or after a while."""
        if not self._may_watch(request):
            raise web.HTTPForbidden()
        before = request.query.get("now") or None
        output = await (sound_output.follow(before, lambda: self._talking() or self._gone(request))
                        if "now" in request.query else asyncio.to_thread(sound_output.name))
        stop = "conversation" if self._talking() else "output" if before and output != before else None
        return _answer({"stop": stop, "output": output})

    def add_to(self, app):
        app.router.add_post("/voice/pdf/voices", self.voices)
        app.router.add_post("/voice/pdf/say", self.say)
        app.router.add_post("/voice/pdf/split", self.split)
        app.router.add_get("/voice/pdf/watch", self.watch, allow_head=False)  # A write would hold up a restart of the backend.
        app.on_shutdown.append(self.close)
