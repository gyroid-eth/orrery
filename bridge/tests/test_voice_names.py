import asyncio
import json
from pathlib import Path
import sys
import time

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import voice_gateway  # noqa: E402
import voice_names  # noqa: E402
import voice_profiles  # noqa: E402

LIVE = ["SunnyEuler", "QuietCurie", "MiniOpus", "MiniSonnet", "AshBell", "BlueBell", "AmberNoether", "web", "BuildRunner"]


def test_address_readings():
    assert voice_names.address_names("サニーオイラーさん、確認して") == ["SunnyEuler"]
    assert not voice_names.address_names("サニーオイラーさん確認して")
    assert set(voice_names.address_names("ロイヤルオイラー、確認して")) == {"RoyalEuler", "LoyalEuler"}
    assert not voice_names.address_names("オリーブメンデルに頼んで")


@pytest.mark.parametrize("heard, fixed", [
    ("Sunny Euler に聞いて", "SunnyEuler に聞いて"),
    ("SunnyEular に聞いて", "SunnyEuler に聞いて"),
    ("サニーオイラーに聞いて", "SunnyEuler に聞いて".replace(" ", "")),
    ("サニー・オイラに聞いて", "SunnyEulerに聞いて"),
    ("クワイエットキュリーとミニオーパスに伝えて", "QuietCurieとMiniOpusに伝えて"),
    ("ask MiniOps now", "ask MiniOpus now"),
])
def test_near_miss_becomes_the_live_name(heard, fixed):
    text, changes = voice_names.correct(heard, LIVE)
    assert text == fixed and changes
    # Already correct text stays as it is.
    assert voice_names.correct(text, LIVE) == (text, [])


@pytest.mark.parametrize("text", [
    "", "普通の日本語の文です。", "プロセスを確認して", "オーパスの新しい版",
    "Mini Opus と Mini Sonnet を比べて", "ミニ オーパスを使って",  # The model, not the agent.
    "open a shell", "the bluebells and a robot", "Props を渡す", "the terminal", "present",
    "BuildRuner を実行", "web",  # Custom names are not in the tables.
])
def test_ordinary_text_is_untouched(text):
    assert voice_names.correct(text, LIVE) == (text, [])


def test_ambiguous_name_and_absent_agent_are_untouched():
    text = "ロイヤルオイラーに聞いて"
    assert voice_names.correct(text, ["RoyalEuler"])[0] == "RoyalEulerに聞いて"
    assert voice_names.correct(text, ["RoyalEuler", "LoyalEuler"]) == (text, [])
    assert voice_names.correct(text, []) == (text, [])
    assert voice_names.correct(text, LIVE) == (text, [])


def test_two_o_sounds_run_together(monkeypatch):
    # An invented first word, as short as the shortest real one.
    monkeypatch.setitem(voice_names.FIRST, "Neo", ["ネオ"])
    monkeypatch.setattr(voice_names, "GENERIC", voice_names.GENERIC | {"Neo"})
    live = ["NeoOpus", "SunnyEuler"]
    for heard in ("ネオーパス", "ネオプス", "ネオオーパス"):
        assert voice_names.correct(heard + "に送って", live)[0] == live[0] + "に送って"
        assert voice_names.correct(heard, ["SunnyEuler"]) == (heard, [])
    ordinary = "ネオパス ネオン ネオンサイン ネオプレン ネオーパスワード オーパス"
    assert voice_names.correct(ordinary, live) == (ordinary, [])


@pytest.mark.parametrize("heard, name", [
    ("サニードーデンフック", "SunnyLeeuwenhoek"), ("サミーローウェンフック", "SunnyLeeuwenhoek"),
    ("サニーゴペルミクス", "SunnyCopernicus"), ("サイレントネンデレーエブ", "SilentMendeleev"),
    ("クワイエットダマヌシャン", "QuietRamanujan"), ("ブライトアルギメテス", "BrightArchimedes"),
])
def test_long_names_may_differ_more(heard, name):
    live = [*LIVE, name]
    assert voice_names.correct(heard + "に聞いて", live) == (name + "に聞いて", [[heard, name]])
    assert voice_names.correct(heard, LIVE) == (heard, [])


def test_long_names_need_a_clear_lead():
    heard = "サミーローウェンフック"
    assert voice_names.correct(heard, ["SunnyLeeuwenhoek", "SunnyEuler"])[1]
    assert voice_names.correct(heard, ["SunnyLeeuwenhoek", "SandyLeeuwenhoek"]) == (heard, [])


@pytest.mark.parametrize("text, name", [
    ("ゴールドメダル", "GoldMendel"), ("クラウドモデル", "CloudyMendel"), ("ホワイトバランス", "WhitePlanck"),
    ("ヘクトパスカル", "DeftPascal"), ("エメラルドグリーン", "EmeraldDarwin"), ("アラン・チューリング", "GreenTuring"),
    ("ホワイトハウス", "WhiteGauss"), ("アクアポリン", "AquaPauling"), ("オリーブオイル", "OliveEuler"),
    ("インフラストラクチャー", "SunnyLeeuwenhoek"),
])
def test_ordinary_long_words_are_not_names(text, name):
    assert voice_names.correct(text, [name]) == (text, [])


def test_word_list_never_hides_a_name():
    readings = {voice_names._kana(a + b) for first, a_ in voice_names.FIRST.items() for last, b_ in voice_names.LAST.items()
                if voice_names._parts(first + last) for a in a_ for b in b_}
    assert not readings & voice_names.KATAKANA_WORDS


@pytest.mark.parametrize("heard, fixed", [
    ("サニー0点フックに聞いて", "SunnyLeeuwenhoekに聞いて"), ("サニー・零点フック", "SunnyLeeuwenhoek"),
    # No such agent, no first half, two agents that sound alike, and an ordinary phrase.
    ("レッド0点フック", None), ("0点フックに聞いて", None), ("ロイヤル0点フック", None), ("サニー10点フック", None),
])
def test_leeuwenhoek_heard_as_zero_points(heard, fixed):
    names = ["SunnyLeeuwenhoek", "RoyalLeeuwenhoek", "LoyalLeeuwenhoek", "RedHooke"]
    assert voice_names.correct(heard, names)[0] == (fixed or heard)


def test_sounds():
    for kana, sounds in (("ウィティ", "witi"), ("レウェンフク", "reweNhuku"), ("フィ", "hi"), ("キュリ", "kyuri"), ("ジェ", "ze")):
        assert voice_names._sounds(kana) == sounds


def test_near_matches_edit_distance_one():
    for a, b, expected in (("abc", "abc", True), ("abc", "abd", True), ("abc", "ab", True), ("bc", "abc", True),
                           ("abc", "acb", False), ("abc", "a", False), ("abcd", "abxy", False)):
        assert voice_names._near(a, b) is voice_names._near(b, a) is expected


def text_event(**extra):
    return {"generation": 0, "text": "サニーオイラーに聞いて", **extra}


def test_gateway_never_waits_for_the_roster_and_expires_it(monkeypatch):
    async def run():
        release, calls = asyncio.Event(), []

        async def live_names():
            calls.append(1)
            await release.wait()
            return LIVE

        gateway = voice_gateway.Gateway(None, None, live_names=live_names)
        assert calls == []  # Nothing is fetched before voice is used.
        for _ in range(50):
            gateway.refresh_names()
        await asyncio.sleep(0)
        event = text_event()
        started = time.monotonic()
        gateway.correct_names(event)  # The first roster is still on its way.
        assert time.monotonic() - started < .1
        assert event == text_event() and calls == [1]
        release.set()
        await gateway._names_task
        gateway.correct_names(event)
        assert event["text"] == "SunnyEulerに聞いて"
        gateway.refresh_names()
        assert calls == [1]  # Still fresh.
        gateway._names_at -= voice_gateway.NAMES_EXPIRE + 1
        event = text_event()
        gateway.correct_names(event)
        assert event == text_event()

    asyncio.run(run())


def test_gateway_failure_passes_text_through(monkeypatch):
    async def run():
        async def broken():
            raise OSError

        gateway = voice_gateway.Gateway(None, None, live_names=broken)
        gateway.refresh_names()
        await gateway._names_task
        event = text_event(capture="x")
        gateway.correct_names(event)
        assert event == text_event()
        gateway.refresh_names()
        assert gateway._names_task.done()  # A failure is not retried on every frame.

        gateway._names, gateway._names_at = frozenset(LIVE), time.monotonic()
        monkeypatch.setattr(voice_names, "correct", lambda *a: 1 / 0)
        gateway.correct_names(event)
        assert event == text_event()

    asyncio.run(run())


def test_capture_keeps_the_heard_text_beside_the_corrected_one(monkeypatch, tmp_path):
    monkeypatch.setattr(voice_profiles, "ROOT", tmp_path)
    capture = tmp_path / "capture"
    capture.mkdir(mode=0o700)
    stem = voice_profiles._save_capture(
        bytes(640), "ja", 20, {}, "サニーオイラーに聞いて", engine="kanaria", profile="MLX")

    async def run():
        gateway = voice_gateway.Gateway(None, None)
        gateway._names, gateway._names_at = frozenset(LIVE), time.monotonic()
        event = text_event(capture=stem)
        gateway.correct_names(event)
        assert event == {"generation": 0, "text": "SunnyEulerに聞いて"}
        await asyncio.gather(*gateway._annotations)

    asyncio.run(run())
    path = capture / f"{stem}.json"
    meta = json.loads(path.read_text(encoding="utf-8"))
    assert meta["text"] == "サニーオイラーに聞いて"
    assert meta["corrected_text"] == "SunnyEulerに聞いて"
    assert meta["corrected_names"] == [["サニーオイラー", "SunnyEuler"]]
    assert path.stat().st_mode & 0o777 == 0o600
    assert sorted(p.suffix for p in capture.iterdir()) == [".json", ".wav"]
    voice_profiles.annotate_capture("../escape", corrected_text="x")
    voice_profiles.annotate_capture("20260101T000000_000000Z-1-000001", corrected_text="x")
    assert len(list(capture.iterdir())) == 2


@pytest.mark.parametrize("saved", [True, False])
def test_worker_names_its_capture_only_when_saved(monkeypatch, tmp_path, capsys, saved):
    import io
    from types import SimpleNamespace

    def transcribe(pcm, language, voiced):
        transcribe.capture = "stem" if saved else None
        return "x"

    monkeypatch.setattr(sys, "stdin", SimpleNamespace(buffer=io.BytesIO(bytes(4))))
    voice_profiles._handle_turn(b"0 4 ja 20\n", transcribe)
    event = json.loads(capsys.readouterr().out)
    assert event == {"generation": 0, "text": "x", **({"capture": "stem"} if saved else {})}


@pytest.mark.parametrize("written, read", [
    ("QuietCurieです。", "クワイエットキュリーです。"),
    ("BoldPlanckから返事が来ています。", "ボールドプランクから返事が来ています。"),
    ("MiniOpusとAirSonnetに聞く", "ミニオーパスとエアソネットに聞く"),  # The first of several readings.
    ("QuietCurie、SunnyEuler。", "クワイエットキュリー、サニーオイラー。"),
])
def test_names_are_read_in_katakana(written, read):
    assert voice_names.spoken(written) == read


@pytest.mark.parametrize("text", [
    "GitHubのPullRequestを見る", "BuildRunnerは動いています", "MiniCurieは名前ではない",
    "Quiet Curieの本", "quietcurieの変数", "MyQuietCurieFactoryのクラス", "QuietCurie2の版", "",
])
def test_other_words_keep_their_spelling_when_read(text):
    assert voice_names.spoken(text) == text


def test_only_japanese_speech_receives_the_readings(monkeypatch, tmp_path):
    import voice_tts

    monkeypatch.setattr(voice_tts, "speech_snapshot", lambda root, english=True: [1, 2] if english else [1])
    monkeypatch.setattr(voice_tts.setup, "environment", lambda *a: tmp_path)
    monkeypatch.setattr(voice_tts.setup, "runtime", lambda *a: ("python", {}))

    def text(sentence):
        return json.loads(voice_tts.speech_request(tmp_path, [1, 2], sentence)[1])["text"]

    assert text("QuietCurieです。") == "クワイエットキュリーです。"
    assert text("QuietCurie replied.") == "QuietCurie replied."
