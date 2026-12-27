"""Optional voices for agents named after scientists. The model here is a few made-up bytes."""
import asyncio
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import voice_files  # noqa: E402
import voice_profiles as cache  # noqa: E402
import voice_scientists as scientists  # noqa: E402
import voice_tts as tts  # noqa: E402

MODEL = b"a small made-up model"
PACK = {"url": "https://example.invalid/voices.gguf", "version": "1", "size": len(MODEL),
        "sha256": hashlib.sha256(MODEL).hexdigest(), "voices": {"Curie": "curie", "Darwin": "darwin"}}


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(cache, "ROOT", tmp_path / "voice")
    monkeypatch.setattr(scientists, "PACK", PACK)
    monkeypatch.setattr(scientists.english, "PACK", None)
    monkeypatch.setattr(scientists, "_checked", {})
    monkeypatch.setattr(voice_files.urllib.request, "urlopen", lambda *_, **__: io.BytesIO(MODEL))
    return tmp_path


def test_install_then_use(home):
    assert scientists.names() == [] and scientists.find("Darwin") is None
    path = scientists.install(cache)
    assert path.read_bytes() == MODEL and path.stat().st_mode & 0o777 == 0o600
    assert scientists.names() == ["Curie", "Darwin"]
    assert scientists.find("Darwin") == (path, "darwin") and scientists.find("Koch") is None
    assert "架空の合成音声" in (path.parent / "NOTICE.txt").read_text()
    assert "END OF TERMS AND CONDITIONS" in (path.parent / "LICENSE.txt").read_text()
    assert scientists.install(cache) == path  # Nothing is fetched again.


@pytest.mark.parametrize("answer", [b"another model of any length", MODEL[:-1], MODEL[:-1] + b"?", OSError("offline")])
def test_failed_install_leaves_nothing(home, monkeypatch, answer):
    def fetch(*_, **__):
        if isinstance(answer, Exception):
            raise answer
        return io.BytesIO(answer)
    monkeypatch.setattr(voice_files.urllib.request, "urlopen", fetch)
    with pytest.raises((OSError, cache.UnsafeCache)):
        scientists.install(cache)
    assert scientists.names() == [] and not list(cache.ROOT.glob("scientists-*"))


@pytest.mark.parametrize("change", ["model", "missing", "link", "folder"])
def test_a_changed_model_is_not_used_until_it_is_installed_again(home, monkeypatch, change):
    path = scientists.install(cache)
    assert scientists.find("Curie")
    if change == "model":
        path.write_bytes(MODEL[::-1])
    elif change == "missing":
        path.unlink()
    elif change == "link":
        path.rename(home / "elsewhere")
        path.symlink_to(home / "elsewhere")
    else:
        path.parent.rename(home / "elsewhere")
        path.parent.symlink_to(home / "elsewhere")
    assert scientists.find("Curie") is None and scientists.names() == []
    monkeypatch.setattr(voice_files.urllib.request, "urlopen", lambda *_, **__: io.BytesIO(b"wrong"))
    with pytest.raises(cache.UnsafeCache):
        scientists.install(cache)
    assert scientists.names() == [] and not list(cache.ROOT.glob("*.partial"))
    monkeypatch.setattr(voice_files.urllib.request, "urlopen", lambda *_, **__: io.BytesIO(MODEL))
    assert scientists.install(cache) == path and path.read_bytes() == MODEL and not path.parent.is_symlink()
    assert scientists.find("Curie") == (path, "curie") and not list(cache.ROOT.glob("*.partial"))


def test_new_words_in_the_notice_keep_the_voices(home, monkeypatch):
    path = scientists.install(cache)
    monkeypatch.setattr(voice_files.urllib.request, "urlopen", lambda *_, **__: pytest.fail("fetched"))
    monkeypatch.setattr(scientists, "NOTICE", "The next version says it differently.")
    scientists._checked.clear()  # The next start of the backend.
    assert scientists.find("Curie") == (path, "curie")
    assert (path.parent / "NOTICE.txt").read_text() == "The next version says it differently."


def own(home, **changes):
    (home / ".orrery").mkdir(exist_ok=True)
    model = home / "trial.gguf"
    model.write_bytes(MODEL + b"2")
    model.chmod(0o600)
    data = {"file": str(model), "size": len(MODEL) + 1, "sha256": hashlib.sha256(MODEL + b"2").hexdigest(),
            "voices": {"Turing": "turing"}, **changes}
    path = home / ".orrery" / "voice_scientists.json"
    path.write_text(json.dumps(data))
    path.chmod(0o600)


def test_a_local_model_replaces_the_published_one(home):
    old = scientists.install(cache)
    own(home)
    assert scientists.names() == []
    assert scientists.install(cache).read_bytes() == MODEL + b"2"
    assert scientists.names() == ["Turing"] and old.exists()


@pytest.mark.parametrize("changes", [
    {"voices": {}}, {"voices": {"../x": "x"}}, {"voices": {"Turing": "a b"}}, {"size": 0}, {"size": 10**12},
    {"sha256": "x"}, {"file": "/missing"},
])
def test_an_invalid_local_model_keeps_the_usual_voices(home, changes):
    own(home, **changes)
    with pytest.raises((ValueError, OSError)):
        scientists.install(cache)
    assert scientists.names() == []


def test_every_portrait_has_one_voice(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    portraits = Path(__file__).resolve().parents[2] / "assets" / "portraits_px"
    assert scientists.SCIENTISTS == sorted(path.stem for path in portraits.glob("*.png"))
    assert scientists.PACK["voices"] == {name: name.lower() for name in scientists.SCIENTISTS}
    assert scientists.english.pack()["voices"] == scientists.SCIENTISTS


def test_no_model_is_offered_yet(home, monkeypatch):
    monkeypatch.setattr(scientists, "PACK", None)
    assert scientists.names() == []
    with pytest.raises(ValueError):
        scientists.install(cache)


def test_only_japanese_uses_the_scientist(home, monkeypatch):
    path = scientists.install(cache)
    monkeypatch.setattr(tts, "speech_snapshot", lambda root, english=True: [1, 2] if english else [1])
    monkeypatch.setattr(tts.setup, "environment", lambda *_: home)
    monkeypatch.setattr(tts.setup, "runtime", lambda *_: ("python", {}))

    def request(sentence, key):
        args, body = tts.speech_request(cache.ROOT, [1, 2], sentence, key)
        return args[-1], json.loads(body)["voice"]
    usual = cache.ROOT / "chibi-tts" / "chibi-tts-int4.gguf"
    assert request("確認しました。", "Edwin+Darwin") == (path, "darwin")
    assert request("確認しました。", "Edwin") == (usual, "yamato")
    assert request("確認しました。", "Hadley+Goodall") == (usual, "mio")
    assert request("All done.", "Edwin+Darwin")[1] == "Edwin"


@pytest.mark.parametrize("key, valid", [
    ("Edwin", True), ("Edwin+Darwin", True), ("Edwin+", False), ("Darwin", False), ("Edwin+a/b", False),
    ("Edwin+Darwin+Bell", False), ("", False), ("+Darwin", False),
])
def test_keys(key, valid):
    assert tts.valid_key(key) is valid


def test_a_failing_model_falls_back_to_the_usual_voice(tmp_path, monkeypatch):
    seen = []

    async def worker(cwd, key):
        seen.append(key)
        if "+" in key:
            raise ValueError("broken model")
        return b"sound"
    monkeypatch.setattr(tts, "speech_request", lambda root, snapshot, sentence, key: (key,))
    monkeypatch.setattr(tts, "run_worker", worker)
    assert asyncio.run(tts.synthesize(tmp_path, tmp_path, [], "確認", "Edwin+Darwin")) == b"sound"
    assert seen == ["Edwin+Darwin", "Edwin"]


def test_browser_names_the_scientist_only_when_the_machine_has_the_voice():
    script = """
    const source=require('fs').readFileSync(process.argv[1],'utf8');
    const make=hidden=>new Function('OrreryDemo',source.slice(source.indexOf('const speakers='),
      source.indexOf('const el='))+';return speakerFor')({mask:name=>hidden?name.replaceAll(hidden,'***'):name});
    const have=['Curie','Darwin'],pick=make(''),demo=make('Bold');
    console.log(JSON.stringify([pick('BoldDarwin',have),pick('BoldDarwin@peer',have),pick('BoldDarwin'),pick('BoldDarwin',[]),
      pick('BoldKoch',have),pick('helper',have),demo('CalmDarwin',have),demo('BoldDarwin',have)]))
    """
    done = subprocess.run(["node", "-e", script, str(Path(tts.__file__).with_name("voice_ui.js"))],
                          capture_output=True, text=True, check=True)
    assert json.loads(done.stdout) == ["Edwin+Darwin", "Edwin+Darwin", "Edwin", "Edwin", "Preston", "Preston",
                                       "Edwin+Darwin", "Preston"]


def test_a_chosen_voice_comes_before_the_name():
    script = """
    const source=require('fs').readFileSync(process.argv[1],'utf8');
    const store={},localStorage={getItem:key=>store[key]??null};
    const demo={mask:name=>name};
    const pick=new Function('OrreryDemo','localStorage',source.slice(source.indexOf('const speakers='),
      source.indexOf('const el='))+';return Object.assign(speakerFor,{voiceOf:scientistOf})')(demo,localStorage);
    const have=['Curie','Darwin'],out=[];
    store['oc-voice-own']=JSON.stringify([['BoldDarwin','Curie'],['helper','Darwin'],['CalmCurie','Euler'],[1,2],'x']);
    out.push(pick('BoldDarwin',have),pick('helper',have),pick('CalmCurie',have),pick('QuietDarwin',have));
    store['oc-voice-own']=JSON.stringify([['CalmEuler','Curie'],['BoldDarwin','Curie']]);
    out.push(pick('CalmEuler',have),pick('CalmEuler@peer',have),pick('BoldDarwin@peer',have),pick('CalmEuler',have,true));
    store['oc-voice-scientists']='off';out.push(pick('BoldDarwin',have));
    demo.mask=()=>'*';
    const assert=require('node:assert/strict');
    assert.equal(pick('BoldDarwin',have),'Preston');
    store['oc-voice-scientists']='on';
    assert.equal(pick('BoldDarwin',have),'Preston+Curie');
    assert.equal(pick.voiceOf('TestCurie',have),null);
    store['oc-voice-own']=JSON.stringify([['BoldDarwin','Curie'],['TestCurie','Curie']]);
    assert.equal(pick.voiceOf('TestCurie',have),'Curie');
    assert.equal(pick('TestCurie',have),'Preston+Curie');
    assert.equal(pick('BoldDarwin@peer',have),'Preston');
    assert.equal(pick('BoldDarwin',['Darwin']),'Preston');
    demo.mask=name=>name;
    store['oc-voice-scientists']='on';store['oc-voice-own']='broken';out.push(pick('BoldDarwin',have));
    console.log(JSON.stringify(out))
    """
    done = subprocess.run(["node", "-e", script, str(Path(tts.__file__).with_name("voice_ui.js"))],
                          capture_output=True, text=True, check=True)
    assert json.loads(done.stdout) == ["Edwin+Curie", "Preston+Darwin", "Hadley", "Edwin+Darwin",
                                       "Preston+Curie", "Preston", "Edwin+Darwin", "Preston", "Edwin", "Edwin+Darwin"]


def pages(home, scenario):
    from aiohttp import web
    from aiohttp.test_utils import TestClient, TestServer

    async def run():
        app = web.Application()
        scientists.Pages().add_to(app.router)
        async with TestClient(TestServer(app)) as client:
            await scenario(client)
    asyncio.run(run())


def test_settings_page_installs_and_plays_a_sample(home, monkeypatch):
    said = []

    async def worker(cwd, args, body):
        said.append((args[-1].name, json.loads(body)))
        return b"RIFF"
    monkeypatch.setattr(tts, "prepare", lambda cache, install: [1])
    monkeypatch.setattr(tts, "speech_snapshot", lambda *_: [])
    monkeypatch.setattr(tts, "run_worker", worker)

    async def scenario(client):
        before = await (await client.get("/voice/scientists")).json()
        assert before["ready"] == [] and before["languages"] == [{"language": "Japanese", "installed": False, "count": 2,
                                                                "size": len(MODEL), "version": "1", "source": PACK["url"]}]
        assert (await client.post("/voice/scientists/sample", json={"name": "Curie"})).status == 404
        after = await (await client.post("/voice/scientists/install", json={"language": "Japanese"})).json()
        assert after["languages"][0]["installed"] and after["ready"] == ["Curie", "Darwin"] and "Qwen3-TTS" in after["notice"]
        answer = await client.post("/voice/scientists/sample", json={"name": "Curie", "text": "ignored"})
        assert answer.content_type == "audio/wav" and await answer.read() == b"RIFF"
        assert said == [("voices.gguf", {"text": scientists.SAMPLES["Japanese"], "voice": "curie"})]
        for body in ({}, [], {"name": ["Curie"]}, {"name": "../Curie"}):
            assert (await client.post("/voice/scientists/sample", json=body)).status in (400, 404)
    pages(home, scenario)


def test_settings_page_says_why_nothing_plays(home, monkeypatch):
    async def scenario(client):
        monkeypatch.setattr(voice_files.urllib.request, "urlopen", lambda *_, **__: io.BytesIO(b"wrong"))
        answer = await client.post("/voice/scientists/install", json={"language": "Japanese"})
        assert answer.status == 502 and "usual voices" in (await answer.json())["error"]
        scientists._checked.clear()
        monkeypatch.setattr(voice_files.urllib.request, "urlopen", lambda *_, **__: io.BytesIO(MODEL))
        assert (await client.post("/voice/scientists/install", json={"language": "Japanese"})).status == 200
        monkeypatch.setattr(tts, "prepare", lambda cache, install: None)
        answer = await client.post("/voice/scientists/sample", json={"name": "Curie"})
        assert answer.status == 409 and "Converse" in (await answer.json())["error"]
    pages(home, scenario)


def test_the_last_sample_stops_the_one_before(home, monkeypatch):
    scientists.install(cache)
    waiting = []

    async def speak(self, name):
        if name == "Curie":
            waiting.append(name)
            await asyncio.sleep(30)
        return b"RIFF"
    monkeypatch.setattr(scientists.Pages, "_speak", speak)

    async def scenario(client):
        first = asyncio.create_task(client.post("/voice/scientists/sample", json={"name": "Curie"}))
        while not waiting:
            await asyncio.sleep(0.01)
        assert (await client.post("/voice/scientists/sample", json={"name": "Darwin"})).status == 200
        assert (await asyncio.wait_for(first, 2)).status == 409
    pages(home, scenario)


def test_only_the_cockpit_may_ask(home, monkeypatch):
    from aiohttp.test_utils import TestClient, TestServer
    import orrery_backend
    monkeypatch.setattr(voice_files.urllib.request, "urlopen", lambda *_, **__: pytest.fail("fetched"))

    async def run():
        async with TestClient(TestServer(orrery_backend.create_app())) as client:
            assert (await (await client.get("/voice/scientists")).json())["languages"]
            other = {"Origin": "https://invalid.example"}
            assert (await client.get("/voice/scientists", headers=other)).status == 403
            for action in ("install", "sample"):
                assert (await client.post("/voice/scientists/" + action, json={}, headers=other)).status == 403
                assert (await client.post("/voice/scientists/" + action, data="{}")).status == 415
    asyncio.run(run())
