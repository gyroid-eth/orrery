"""Optional Japanese voices for agents named after scientists, and the settings page for every language.

One small model holds all of them. Without it, or when anything about it is
wrong, every agent keeps the voice it always had.
"""
import asyncio
from contextlib import suppress
import io
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
import urllib.request
import wave

import voice_files
import voice_scientists_english as english

try:
    from aiohttp import web
except ImportError:  # The command line needs no web server.
    web = None

# Everyone the published model speaks for. Its voices are the names in lower case.
SCIENTISTS = """
    Archimedes Arrhenius Bell Bohr Boltzmann Bose Copernicus Curie Darwin
    Dirac Edison Einstein Euler Fabre Faraday Fermi Feynman Franklin Galileo
    Gauss Goodall Guericke Hooke Hopper Hubble Kepler Koch Lamarr Langmuir
    Lavoisier Leeuwenhoek Linnaeus Lovelace Maxwell Mendel Mendeleev Newton
    Noether Ostwald Pascal Pasteur Pauling Planck Ramanujan Somerville Tesla
    Turing Vesalius Watt Yukawa
""".split()
# The published model. A new model changes only this.
PACK = {
    "url": "https://github.com/gyroid-eth/orrery/releases/download/voices-scientists-v1/voices.gguf",
    "size": 3_178_112,
    "sha256": "9cefa4c5ce9611ff96f9ccbd1dd873534da03a0b449e9323edf1c07b223808aa",
    "version": "1.0.0",
    "voices": {name: name.lower() for name in SCIENTISTS},
}
# A model file on this machine instead, for trying one before it is published:
# {"file": "/path/model.gguf", "size": 1, "sha256": "...", "voices": {...}}
USER_FILE = Path("~/.orrery/voice_scientists.json")
MAX_BYTES = 64_000_000
MODEL = "voices.gguf"
LICENSE = Path(__file__).with_name("vendor") / "chibi-tts" / "LICENSE"
NOTICE = """\
この音声はQwen3-TTSで作った架空の合成音声をもとにしています。実在の科学者の声を再現したものではなく、
本人や遺族、関係者の承認や推薦を示すものでもありません。

These voices are invented. They were made from synthetic speech by Qwen3-TTS. They do not reproduce the
voices of the real scientists. No endorsement by the scientists, their families or estates is implied.

This model is a changed version of chibi-tts (https://github.com/simulacra-inc/chibi-tts). ORRERY
fine-tuned chibi-tts on synthetic speech, calibrated phase noise for the added voices, and exported
an int4 GGUF. The speech was made with Qwen3-TTS (https://github.com/QwenLM/Qwen3-TTS).
chibi-tts and Qwen3-TTS are licensed under the Apache License, Version 2.0. LICENSE.txt beside the
installed model has its full text, also at https://www.apache.org/licenses/LICENSE-2.0
"""
_checked = {}


def pack():
    """The model to use, or None. Raise if the user's file is not valid."""
    data = voice_files.table(USER_FILE.expanduser()) or PACK
    if not data:
        return None
    voices = data["voices"]
    if not (type(data["size"]) is int and 0 < data["size"] <= MAX_BYTES
            and re.fullmatch("[0-9a-f]{64}", data["sha256"]) and voices
            and all(re.fullmatch("[A-Z][A-Za-z]{1,31}", name) and re.fullmatch("[a-z][a-z0-9_-]{0,31}", voice)
                    for name, voice in voices.items())):
        raise ValueError("Invalid scientist voices")
    return data


def folder(root, data):
    return root / ("scientists-" + data["sha256"][:12])


def installed(cache, data):
    """The verified model file, or None when there is none. Raise if it changed."""
    target = folder(cache.ROOT, data)
    if not os.path.lexists(target):
        return None
    cache.check_entry(target.lstat(), directory=True)
    path = target / MODEL
    info = path.lstat()
    # Everything that changes when somebody replaces the file.
    state = info.st_dev, info.st_ino, info.st_ctime_ns, info.st_size
    if _checked.get(target) != state:
        with cache.checked_file(path) as src:
            cache.verify(src, (data["size"], data["sha256"]))
        with suppress(OSError):
            _write_terms(target)
        _checked[target] = state
    return path


def _write_terms(target):
    """Keep this version's notice and license beside the model. They never decide whether it is used."""
    for file, text in (("NOTICE.txt", NOTICE), ("LICENSE.txt", LICENSE.read_text(encoding="utf-8"))):
        path = target / file
        with suppress(OSError, UnicodeError):
            if path.read_text(encoding="utf-8") == text:
                continue
        fd, name = tempfile.mkstemp(dir=target, prefix=path.stem + "-")  # Private, like the model.
        with os.fdopen(fd, "w", encoding="utf-8") as dest:
            dest.write(text)
        os.replace(name, path)


def _open(data):
    if "file" not in data:
        if not data["url"].startswith("https://"):
            raise ValueError("Expected an https address")
        return urllib.request.urlopen(data["url"], timeout=45)
    path = Path(data["file"])
    voice_files.check(path)
    return path.open("rb")


def install(cache):
    """Fetch the model, check it, and only then put it in place."""
    data = pack()
    if data is None:
        raise ValueError("No scientist voices to install")
    with cache.installation_lock():
        try:
            if path := installed(cache, data):
                return path
        except (OSError, cache.UnsafeCache):
            pass  # Damaged. The new copy takes its place once it is complete.
        target = folder(cache.ROOT, data)
        staging = Path(tempfile.mkdtemp(dir=cache.ROOT, prefix="scientists-", suffix=".partial"))
        try:
            with _open(data) as src, (staging / MODEL).open("xb") as dest:
                os.fchmod(dest.fileno(), 0o600)
                cache.verify(src, (data["size"], data["sha256"]), dest)
            _write_terms(staging)
            if target.is_symlink():
                target.unlink()
            elif os.path.lexists(target):
                shutil.rmtree(target)
            staging.rename(target)
        finally:
            shutil.rmtree(staging, ignore_errors=True)
        return installed(cache, data)


def _usable():
    import voice_profiles as cache
    try:
        data = pack()
        path = data and installed(cache, data)
        return (path, data["voices"]) if path else (None, {})
    except Exception as error:
        print(f"voice: the scientist voices are not used: {type(error).__name__}", file=sys.stderr)
        return None, {}


def names():
    """Scientists that have a Japanese voice on this machine now."""
    return sorted(_usable()[1])


def speakers():
    """Scientists that have a voice in any language on this machine now."""
    return sorted({*names(), *english.names()})


def find(scientist):
    """The model file and the voice in it, or None."""
    path, voices = _usable()
    return (path, voices[scientist]) if scientist in voices else None


def status():
    """What the settings page shows. A broken pack is the same as none."""
    offers, voices, notice = [], set(), NOTICE
    for language, module in LANGUAGES.items():
        try:
            data = module.pack()
        except Exception as error:
            print(f"voice: the {language} scientist voices are not offered: {type(error).__name__}", file=sys.stderr)
            continue
        if data:
            voices.update(data["voices"])
            offers.append({"language": language, "installed": bool(module.names()), "count": len(data["voices"]),
                           "size": data["size"], "version": data.get("version", ""),
                           "source": data.get("url") or "A model file on this machine"})
            if module is english:
                notice += "\nEnglish\n" + english.SOURCES
    return {"languages": offers, "voices": sorted(voices), "ready": speakers(), "notice": notice}


LANGUAGES = {"Japanese": sys.modules[__name__], "English": english}
SAMPLES = {"Japanese": "作業が終わりました。次は何をしましょうか。", "English": "The work is done. What should I do next?"}


def _joined(sounds):
    """One sound after another."""
    out = io.BytesIO()
    with wave.open(out, "wb") as joined:
        for sound in sounds:
            with wave.open(io.BytesIO(sound)) as part:
                if not joined.getnframes():
                    joined.setparams(part.getparams())
                elif part.getframerate() != joined.getframerate():
                    raise ValueError("The languages use different rates")
                joined.writeframes(part.readframes(part.getnframes()))
    return out.getvalue()


class Pages:
    """The settings page's own way to the voices. It never opens the microphone."""

    def __init__(self):
        self._installing, self._playing, self._snapshot = {}, None, None

    async def status(self, request):
        return self._answer(await asyncio.to_thread(status))

    def _answer(self, data, code=200):
        return web.json_response(data, status=code, headers={"Cache-Control": "no-store"})

    async def install(self, request):
        """Only the language that was asked for. The other one stays as it is."""
        import voice_profiles as cache
        try:
            language = (await request.json())["language"]
            module = LANGUAGES[language]
        except (ValueError, KeyError, TypeError):
            return self._answer({"error": "Unknown language"}, 400)
        if language not in self._installing or self._installing[language].done():
            self._installing[language] = asyncio.create_task(asyncio.to_thread(module.install, cache))
        try:
            # A closed page does not stop the installation. A second click joins it.
            await asyncio.shield(self._installing[language])
        except Exception as error:
            print(f"voice: installing the {language} scientist voices failed: {type(error).__name__}", file=sys.stderr)
            return self._answer({"error": "Not installed. Your agents keep their usual voices."}, 502)
        return self._answer(await asyncio.to_thread(status))

    async def sample(self, request):
        """One fixed sentence in one voice, in each installed language. The page chooses only whose."""
        try:
            name = (await request.json())["name"]
        except (ValueError, KeyError, TypeError):
            return self._answer({"error": "Unknown voice"}, 400)
        if name not in await asyncio.to_thread(speakers):
            return self._answer({"error": "Unknown voice"}, 404)
        if self._playing:
            self._playing.cancel()  # Only the last face that was clicked speaks.
        task = self._playing = asyncio.create_task(self._speak(name))
        try:
            audio = await task
        except asyncio.CancelledError:
            if self._playing is task:
                raise
            return self._answer({"error": "Another voice was chosen"}, 409)
        except Exception as error:
            self._snapshot = None
            print(f"voice: the sample failed: {type(error).__name__}", file=sys.stderr)
            return self._answer({"error": "Could not play this voice"}, 502)
        if audio is None:
            return self._answer({"error": "Turn on Converse once to install speech"}, 409)
        return web.Response(body=audio, content_type="audio/wav", headers={"Cache-Control": "no-store"})

    async def _speak(self, name):
        import voice_profiles as cache
        import voice_tts
        if self._snapshot is None:
            # The full check, once. Every sample still notices a replaced file.
            self._snapshot = await asyncio.to_thread(voice_tts.prepare, cache, False)
        if self._snapshot is None:
            return None
        sounds = []
        for language, module in LANGUAGES.items():
            found = await asyncio.to_thread(module.find, name)
            if found is None:
                continue
            with tempfile.TemporaryDirectory(prefix="voice-") as cwd:
                # No fallback here: the usual voice must not pass for this one.
                args, body = await asyncio.to_thread(
                    voice_tts.speech_request, cache.ROOT, self._snapshot, SAMPLES[language], "Preston+" + name)
                if found[0] not in args:
                    raise ValueError("The voice is gone")
                sounds.append(await voice_tts.run_worker(cwd, args, body))
        if not sounds:
            raise ValueError("The voice is gone")
        return sounds[0] if len(sounds) == 1 else _joined(sounds)

    def add_to(self, router):
        router.add_get("/voice/scientists", self.status, allow_head=False)
        router.add_post("/voice/scientists/install", self.install)
        router.add_post("/voice/scientists/sample", self.sample)


def main(arguments):
    import voice_profiles as cache
    if arguments == ["install"]:
        print(install(cache))
    elif arguments == ["status"]:
        data = pack()
        print(json.dumps({"available": bool(data), "installed": bool(names()),
                          "voices": sorted(data["voices"]) if data else []}))
    else:
        raise SystemExit("usage: voice_scientists.py install|status")


if __name__ == "__main__":
    main(sys.argv[1:])
