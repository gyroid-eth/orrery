"""Optional English voices for agents named after scientists. The files here are a few made-up bytes."""
import hashlib
import io
import json
from pathlib import Path
import sys
import tarfile
import threading
import wave

import pytest
from test_voice_scientists import PACK as JAPANESE, MODEL, pages

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import voice_files  # noqa: E402
import voice_profiles as cache  # noqa: E402
import voice_scientists as japanese  # noqa: E402
import voice_scientists_english as english  # noqa: E402
import voice_tts as tts  # noqa: E402

RULES = {}
exec(english.SPELL, RULES)


FILES = {"NOTICE.txt": b"terms", "config.json": b"{}", "model.safetensors": b"model", "tokenizer.json": b"[]",
         "Curie.safetensors": b"curie", "Darwin.safetensors": b"darwin"}


def pack(tmp_path, files, extra=None):
    """An archive of these files, and what a release would say about it."""
    stream = io.BytesIO()
    with tarfile.open(fileobj=stream, mode="w") as tar:
        for name, data in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
        if extra:
            tar.addfile(extra)
    folder = tmp_path / "expected"
    folder.mkdir(mode=0o700, exist_ok=True)
    for name, data in files.items():
        (folder / name).write_bytes(data)
        (folder / name).chmod(0o600)
    raw = stream.getvalue()
    return raw, {"url": "https://example.invalid/english.tar", "version": "1", "size": len(raw),
                 "sha256": hashlib.sha256(raw).hexdigest(), "tree": cache.setup.tree_hash(folder).hex(),
                 "voices": ["Curie", "Darwin"]}


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(cache, "ROOT", tmp_path / "voice")
    monkeypatch.setattr(english, "_checked", {})
    return tmp_path


def publish(home, monkeypatch, files=FILES, extra=None):
    raw, data = pack(home, files, extra)
    monkeypatch.setattr(english, "PACK", data)
    monkeypatch.setattr(voice_files.urllib.request, "urlopen", lambda *_, **__: io.BytesIO(raw))


def test_nothing_is_offered_before_it_is_published(home, monkeypatch):
    monkeypatch.setattr(english, "PACK", None)
    assert english.pack() is None and english.find("Darwin") is None
    with pytest.raises(ValueError):
        english.install(cache)


def test_install_then_use(home, monkeypatch):
    publish(home, monkeypatch)
    assert english.find("Darwin") is None
    path = english.install(cache)
    assert {p.name: p.read_bytes() for p in path.iterdir()} == FILES
    assert english.find("Darwin") == (path, path / "Darwin.safetensors") and english.find("Koch") is None
    monkeypatch.setattr(voice_files.urllib.request, "urlopen", None)
    assert english.install(cache) == path  # Nothing is fetched again.


@pytest.mark.parametrize("files, extra", [
    ({**FILES, "more.txt": b""}, None),
    ({k: v for k, v in FILES.items() if k != "Darwin.safetensors"}, None),
    (FILES, tarfile.TarInfo("../outside")),
    (FILES, tarfile.TarInfo("config.json")),
], ids=["extra", "missing", "outside", "twice"])
def test_a_wrong_archive_leaves_nothing(home, monkeypatch, files, extra):
    publish(home, monkeypatch, files, extra)
    with pytest.raises((ValueError, cache.UnsafeCache)):
        english.install(cache)
    assert english.find("Curie") is None and not list(cache.ROOT.glob("scientists-en-*"))


@pytest.mark.parametrize("change", ["voice", "missing", "folder"])
def test_changed_files_are_not_used_until_they_are_installed_again(home, monkeypatch, change):
    publish(home, monkeypatch)
    path = english.install(cache)
    if change == "voice":
        (path / "Darwin.safetensors").write_bytes(b"another")
    elif change == "missing":
        (path / "Darwin.safetensors").unlink()
    else:
        path.rename(home / "elsewhere")
        path.symlink_to(home / "elsewhere")
    assert english.find("Curie") is None
    assert english.install(cache) == path and english.find("Curie") and not path.is_symlink()


def test_only_an_installed_scientist_changes_the_english_request(home, monkeypatch):
    monkeypatch.setattr(tts, "speech_snapshot", lambda root, english=True: [1, 2] if english else [1])
    monkeypatch.setattr(tts.setup, "environment", lambda *_: home)
    monkeypatch.setattr(tts.setup, "runtime", lambda *_: ("python", {}))

    def request(key):
        args, body = tts.speech_request(cache.ROOT, [1, 2], "All done.", key)
        return args[5:], json.loads(body)["voice"]
    usual = [cache.ROOT / "Phonon", cache.ROOT / "Edwin" / next(iter(tts.MODELS["Edwin"][2]))]
    assert request("Edwin+Darwin") == (usual, "Edwin")
    publish(home, monkeypatch)
    path = english.install(cache)
    assert request("Edwin+Darwin") == ([path, path / "Darwin.safetensors", english.SPELL], "Darwin")
    assert request("Edwin+Goodall") == request("Edwin") == (usual, "Edwin")


@pytest.mark.parametrize("text, said", [
    ("In 2026", "In twenty twenty six"),
    ("2005, 1905 and 1900", "two thousand five, nineteen oh five and nineteen hundred"),
    ("the 1990s", "the nineteen nineties"),
    ("2025-2026", "twenty twenty five to twenty twenty six"),
    ("2026.12.23", "twenty twenty six, twelve, twenty three"),
    ("at 7:00", "at seven o'clock"),
    ("7:05 pm to 10:30", "seven oh five pm to ten thirty"),
    ("7:00-11:00", "seven o'clock to eleven o'clock"),
    ("100% of 12.5%", "one hundred percent of twelve dot five percent"),
    ("v2.5.1", "v two dot five dot one"),
    ("issue 1267", "issue one thousand two hundred sixty seven"),
    ("250 of 999999", "two hundred fifty of nine hundred ninety nine thousand nine hundred ninety nine"),
    ("5-10 minutes", "five to ten minutes"),
    ("3/5 passed, 24/7", "three of five passed, twenty four seven"),
    ("commit 8171c41b", "commit eight one seven one C four one B"),
    ("the 1st and 23rd", "the 1st and 23rd"),  # The model reads these well.
    ("3 point 14", "three point one four"),  # How the runtime writes 3.14.
    ("512MB", "five hundred twelve MB"),
    ("claude-opus-5-5", "claude-opus-five five"),
    ("Every facade added.", "Every facade added."),
])
def test_numbers_are_written_as_words(text, said):
    assert RULES["spell"](RULES["prepare"](text)) == said


def test_long_sentences_are_read_in_parts():
    def sizes(text):
        parts = list(RULES["pieces"](text))
        assert " ".join(parts) == " ".join(text.split())
        return [len(part.split()) for part in parts]
    assert sizes("word " * 40) == [40] and sizes("word " * 41) == [20, 21]
    assert sizes("word " * 24 + "word, " + "word " * 30) == [25, 30]  # At the comma near the middle.
    assert max(sizes("word " * 300)) <= 40 and max(sizes("a, " * 41 + "b " * 90)) <= 40


def sound(frames):
    out = io.BytesIO()
    with wave.open(out, "wb") as wav:
        wav.setparams((1, 2, 24000, 0, "NONE", ""))
        wav.writeframes(b"\1\0" * frames)
    return out.getvalue()


def test_speech_does_not_wait_for_a_download(home, monkeypatch):
    raw, data = pack(home, FILES)
    monkeypatch.setattr(english, "PACK", data)

    def fetch(*_, **__):
        with cache.installation_lock():  # As speech does. This would never return if the download held the lock.
            return io.BytesIO(raw)
    monkeypatch.setattr(voice_files.urllib.request, "urlopen", fetch)
    done = threading.Thread(target=english.install, args=(cache,), daemon=True)
    done.start()
    done.join(10)
    assert not done.is_alive() and english.names() == ["Curie", "Darwin"] and not list(cache.ROOT.glob("*.partial"))


@pytest.mark.parametrize("first, second", [("Japanese", "English"), ("English", "Japanese")])
def test_each_language_is_downloaded_only_when_asked(home, monkeypatch, first, second):
    raw, data = pack(home, FILES)
    monkeypatch.setattr(english, "PACK", data)
    monkeypatch.setattr(japanese, "PACK", JAPANESE)
    monkeypatch.setattr(japanese, "_checked", {})
    fetched, online = [], {data["url"]: raw, JAPANESE["url"]: MODEL}

    def fetch(url, **_):
        fetched.append(url)
        return io.BytesIO(online[url])
    monkeypatch.setattr(voice_files.urllib.request, "urlopen", fetch)
    address = {"Japanese": JAPANESE["url"], "English": data["url"]}
    spoken = []

    async def worker(cwd, args, body):
        spoken.append(json.loads(body)["text"])
        return sound(10)
    monkeypatch.setattr(tts, "prepare", lambda *_: [1, 2])
    monkeypatch.setattr(tts, "speech_snapshot", lambda root, english=True: [1, 2] if english else [1])
    monkeypatch.setattr(tts.setup, "environment", lambda *_: home)
    monkeypatch.setattr(tts.setup, "runtime", lambda *_: ("python", {}))
    monkeypatch.setattr(tts, "run_worker", worker)

    async def scenario(client):
        async def ready():
            state = await (await client.get("/voice/scientists")).json()
            return [offer["language"] for offer in state["languages"] if offer["installed"]], state["ready"]
        everyone = ["Curie", "Darwin"]
        for body in ({}, [], {"language": "French"}, {"language": []}):
            assert (await client.post("/voice/scientists/install", json=body)).status == 400
        assert await ready() == ([], []) and fetched == []
        assert (await client.post("/voice/scientists/install", json={"language": first})).status == 200
        # An update, the settings page, a sample and a reply all leave the other language where it is.
        assert await ready() == ([first], everyone) and japanese.speakers() == everyone
        assert (await client.post("/voice/scientists/sample", json={"name": "Darwin"})).status == 200
        assert spoken == [japanese.SAMPLES[first]]
        assert {"Japanese": japanese, "English": english}[second].find("Darwin") is None
        assert fetched == [address[first]]
        good = online[address[second]]
        online[address[second]] = b"wrong"
        assert (await client.post("/voice/scientists/install", json={"language": second})).status == 502
        assert await ready() == ([first], everyone)
        online[address[second]] = good
        assert (await client.post("/voice/scientists/install", json={"language": second})).status == 200
        assert await ready() == (["Japanese", "English"], everyone)
        spoken.clear()
        answer = await client.post("/voice/scientists/sample", json={"name": "Darwin"})
        with wave.open(io.BytesIO(await answer.read())) as wav:
            assert wav.getnframes() == 20 and spoken == list(japanese.SAMPLES.values())
    pages(home, scenario)


def test_long_text_is_not_cut_inside_a_word():
    text = "The second half of this sentence has no comma at all because it only lists " + "remaining sentences " * 12
    parts = list(tts.sentences(text))
    assert len(parts) > 1 and " ".join(parts) == text.strip() and all(len(p) <= 180 for p in parts)
    listed = "One " * 30 + "two, " + "three " * 30
    assert next(tts.sentences(listed)).endswith("two,")
    japanese = "Mail の返事, " * 40
    assert list(tts.sentences(japanese)) == [japanese[i:i + 180].strip() for i in range(0, len(japanese), 180)]
