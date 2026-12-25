import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import voice_profiles  # noqa: E402
import voice_terms  # noqa: E402
from test_voice import fake_mlx_recognizer  # noqa: E402,F401

PCM = b"\x01\x10" * 800


@pytest.fixture(autouse=True)
def home(monkeypatch, tmp_path):
    home = tmp_path / "home"
    (home / ".orrery").mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))
    return home


@pytest.mark.parametrize("text, heard, fixed", [
    ("祝いの色を直す", "UI の色を直す", "UIの色を直す"),
    ("多分友愛だから、友愛の説明を読んで", "多分UIだから、UIの説明を読んで。", "多分UIだから、UIの説明を読んで"),
    ("ローカルのlm一覧を開いて", "ローカルの LLM一覧を開いて", "ローカルのLLM一覧を開いて"),
    ("別のエルエレムmが側も試す", "別のLLM側も試す", "別のLLMが側も試す"),
    ("ローカルエレンを止める", "ローカルLLMを止める", "ローカルLLMを止める"),
    ("ローカルエレムを試す", "ローカルLLMを試す", "ローカルLLMを試す"),
    ("ローカルエレーレムを使う", "ローカルLLMを使う", "ローカルLLMを使う"),
    ("ローカルエレウェブを使う", "ローカルLLMを使う", "ローカルLLMを使う"),
    ("ローカルのエレウェブを使う", "ローカルの LLM を使う", "ローカルのLLMを使う"),
    ("ローカルエレウェブサーバーを止める", "ローカルLLMサーバーを止める", "ローカルLLMサーバーを止める"),
    ("ローカルのエレウェブサーバーを止める", "ローカルの LLM サーバーを止める", "ローカルのLLMサーバーを止める"),
    ("ローカルエレーレムとローカルエレウェブサーバー", "ローカルLLMとローカルLLMサーバー", "ローカルLLMとローカルLLMサーバー"),
    ("ローカルエルエレムと、ローカルのエレベーター", "ローカルLLMと、ローカルのエレベーター", "ローカルLLMと、ローカルのエレベーター"),
    ("ローカルLLMとローカルエレーレムと、ローカルのエレベーター", "ローカルLLMとローカルLLMと、ローカルのエレベーター", "ローカルLLMとローカルLLMと、ローカルのエレベーター"),
    ("ローカルエレベーターを使う", "ローカルエレベーターを使う", None),
    # The next word stays, however Whisper writes it.
    ("ローカルエレムサーバーを止めて", "ローカルLLM serverを止めて", "ローカルLLMサーバーを止めて"),
    ("ローカルエレンサーバーを止めて", "ローカルLLMサーバを止めて", "ローカルLLMサーバーを止めて"),
    ("ローカルエレウェブエージェントに聞いて", "ローカルLLM・エージェントに聞いて", None),
    # Only the last letter is left.
    ("ローカルエレmのモデル", "ローカルLLMのモデル", "ローカルLLMのモデル"),
    ("ローカルmのサーバーと、ローカルのエレベーター", "ローカル LLMのサーバーと、ローカルのエレベーター", "ローカルLLMのサーバーと、ローカルのエレベーター"),
    ("ローカルmのモデル", "ローカルのモデル", None),
    # LLM was said somewhere else in the sentence.
    ("ローカルのエルメスとLLMを起こして", "ローカルのヘルメスとLLMを起こして", None),
    ("ローカルのエレメントとLLMの話", "ローカルの要素とLLMの話", None),
    ("ローカルのエレベーターを使う", "ローカルのエレベーターを使う", None),
    # Whisper heard the ordinary word as well.
    ("会議の用意はできましたか", "会議の用意はできましたか?", None),
    ("祝いの曲をUIに流す", "祝いの曲をUIに流す", None),
    # An invented sentence, an empty result and an acronym inside another word.
    ("祝いは来週です", "こんにちは。PR を merge して、UI を確認します。", None),
    ("祝いを直す", "", None),
    ("祝いを直す", "BUILDを直す", None),
])
def test_only_a_confirmed_word_changes(text, heard, fixed):
    terms = voice_terms.load()
    assert voice_terms.suspicious(text, terms)
    assert voice_terms.confirm(text, heard, terms) == (fixed or text)


@pytest.mark.parametrize("text", [
    "友愛の精神を大切にしたい", "友愛精神です", "誕生日のお祝いを買った", "祝い金を送る", "花を用意して",
    "ご用意ください", "filmを見た", "エレンに聞いて", "エレムを試す", "エレベーター", "エレガント", "エルボー", "ローカルのエラー", "ローカルmacで動かす", "長さは3m", "こんにちは"])
def test_certain_words_are_not_checked_again(text):
    terms = voice_terms.load()
    assert voice_terms.suspicious(text, terms) == []
    assert voice_terms.confirm(text, text.replace("友愛", "UI"), terms) == text


def test_own_words_are_added_and_a_broken_file_is_ignored(home):
    path = home / ".orrery" / "voice_terms.json"
    path.write_text(json.dumps({"CI": ["試合", 3, "x"], "UI": ["有愛"], "bad key": ["言葉"], "PR": "text"}))
    path.chmod(0o600)
    terms = voice_terms.load()
    assert terms["CI"] == ["試合"] and terms["UI"] == [*voice_terms.TERMS["UI"], "有愛"]
    assert "bad key" not in terms and "PR" not in terms
    assert "有愛" not in voice_terms.TERMS["UI"]
    for broken in ("{", "[]", '{"CI": ["\\ud800\\ud800"]}'):
        path.write_text(broken)
        voice_terms.confirm("祝い", "UI", voice_terms.load())
    path.write_text('{"CI": ["試合"]}')
    path.chmod(0o666)
    assert voice_terms.load() == voice_terms.TERMS


def run(monkeypatch, root, heard, text="新しい祝いを確認して", profile="MLX"):
    calls = []

    def whisper(*_args, **options):
        calls.append(options)
        if isinstance(heard, Exception):
            raise heard
        return {"segments": [{"text": heard, "no_speech_prob": 0.0}], "language": "ja"}

    monkeypatch.setattr(sys.modules["mlx_whisper"], "transcribe", whisper)
    monkeypatch.setattr(voice_profiles, "kanaria_helper", lambda: lambda pcm: text)
    (root / "capture").mkdir(mode=0o700)
    result = voice_profiles.recognizer("MLX")(PCM, "ja", 60)
    meta, = [json.loads(path.read_text()) for path in (root / "capture").glob("*.json")]
    assert meta["text"] == text and meta["engine"] == "kanaria"
    return result, calls, meta


def test_second_listen_corrects_and_leaves_both_in_the_capture(fake_mlx_recognizer, monkeypatch):
    result, calls, meta = run(monkeypatch, fake_mlx_recognizer, "新しいUIを確認して。")
    assert result == meta["corrected_text"] == "新しいUIを確認して"
    assert len(calls) == 1 and calls[0]["temperature"] == 0.0 and calls[0]["language"] == "ja"
    assert meta["recheck"].pop("seconds") >= 0
    assert meta["recheck"] == {"words": ["祝い"], "heard": "新しいUIを確認して。", "used": True}


def test_unconfirmed_sentence_stays(fake_mlx_recognizer, monkeypatch):
    result, calls, meta = run(monkeypatch, fake_mlx_recognizer, "新しい祝いを確認して。")
    assert result == meta["text"] and len(calls) == 1
    assert meta["recheck"]["used"] is False and "corrected_text" not in meta


def test_failure_keeps_kanaria(fake_mlx_recognizer, monkeypatch):
    result, calls, meta = run(monkeypatch, fake_mlx_recognizer, RuntimeError("no memory"))
    assert result == meta["text"] and len(calls) == 1 and "recheck" not in meta


def test_ordinary_sentence_is_heard_once(fake_mlx_recognizer, monkeypatch):
    result, calls, meta = run(monkeypatch, fake_mlx_recognizer, "x", text="次の作業に進んで")
    assert result == "次の作業に進んで" and calls == [] and "recheck" not in meta


@pytest.mark.parametrize("text, fixed", [
    ("型番は三千九十", "型番は3090"), ("三千六十と八千七百七十番", "3060と8770番"),
    ("二千二十六年に千五百円", "2026年に1500円"), ("三千百十一", "3111"), ("千九百", "1900"), ("三千四", "3004"),
])
def test_model_numbers_become_digits(text, fixed):
    assert voice_terms.digits(text) == fixed


@pytest.mark.parametrize("text", [
    "四十五万三千九十を選ぶ", "三千四、五百人", "四、五千百円", "二、三千人", "三千人", "千葉と万一", "千一夜", "千十", "一つ", "二、三日",
    "一騎当千", "海千山千", "千差万別", "八百屋", "五十人", "三千九十万", "四千五千"])
def test_other_numbers_and_words_stay(text):
    assert voice_terms.digits(text) == text


def test_a_number_alone_needs_no_second_listen(fake_mlx_recognizer, monkeypatch):
    result, calls, meta = run(monkeypatch, fake_mlx_recognizer, "x", text="型番は三千九十")
    assert result == meta["corrected_text"] == "型番は3090"
    assert calls == [] and "recheck" not in meta


def test_a_number_and_an_acronym_are_both_corrected(fake_mlx_recognizer, monkeypatch):
    result, _, meta = run(monkeypatch, fake_mlx_recognizer, "3090のUIの色を直す", text="三千九十の祝いの色を直す")
    assert result == meta["corrected_text"] == "3090のUIの色を直す"


def test_whisper_text_keeps_its_numbers(fake_mlx_recognizer, monkeypatch):
    monkeypatch.setattr(sys.modules["mlx_whisper"], "transcribe", lambda *_args, **_options: {
        "segments": [{"text": "三千九十です", "no_speech_prob": 0.0}], "language": "ja"})
    assert voice_profiles.recognizer("MLX", "whisper")(PCM, "ja", 60) == "三千九十です"


@pytest.mark.parametrize("text, fixed", [
    ("右上のユーアイを隠す", "右上のUIを隠す"), ("ダブルエスエルを再起動", "WSLを再起動"),
    ("ユーアールエルとエーピーアイ", "URLとAPI"), ("軽いエルエルエム", "軽いLLM"),
    ("ユーアイランドに行く", "ユーアイランドに行く"), ("自己ピーアールとシーアイ", "自己ピーアールとシーアイ"),
    ("ローカルエルエルエムサーバー", "ローカルLLMサーバー"), ("ユーアイデザインとユーアイコンポーネント", "UIデザインとUIコンポーネント"),
    ("ジーユーアイ", "ジーユーアイ"), ("ユーアイディー", "ユーアイディー"), ("ユーアイコンを押す", "ユーアイコンを押す"),
    ("ブイエルエルエム", "ブイエルエルエム"),
    ("広報のエスエヌエスに載せます", "広報のSNSに載せます"),
])
def test_spelled_acronyms(text, fixed):
    assert voice_terms.spelled(text) == fixed


def test_a_spelled_acronym_needs_no_second_listen(fake_mlx_recognizer, monkeypatch):
    result, calls, meta = run(monkeypatch, fake_mlx_recognizer, "x", text="三千九十のユーアイ")
    assert result == meta["corrected_text"] == "3090のUI" and calls == []


@pytest.mark.parametrize("text, fixed", [
    ("古才類似度を計算する", "コサイン類似度を計算する"), ("二つの湖際類似度", "二つのコサイン類似度"),
    ("コサイ類似度とコサイン類似度", "コサイン類似度とコサイン類似度"),
    # Other similarities, and the same sounds elsewhere.
    ("文字列類似度と画像類似度", None), ("国際類似度調査", None), ("最類似度", None),
    ("個祭りの準備", None), ("小細工をしない", None), ("古細菌の類似度", None),
])
def test_cosine_similarity(text, fixed):
    assert voice_terms.spelled(text) == (fixed or text)


@pytest.mark.parametrize("text, fixed", [
    ("プロムタボックスを広げる", "プロンプトボックスを広げる"), ("青いプロンプボックス", "青いプロンプトボックス"),
    ("プロンプトボックスとプロムトボックス", "プロンプトボックスとプロンプトボックス"),
    ("プロントボックスを買う", None), ("プロムのボックス席", None), ("プロンプトとボックス", None), ("プロのボックス", None),
    ("音声ディキテーションを開く", "音声ディクテーションを開く"), ("ディクテションとデクテーション", "ディクテーションとディクテーション"),
    ("ディクテーション", None), ("インディケーション", None), ("アディクション", None), ("デコレーション", None),
])
def test_garbled_terms(text, fixed):
    assert voice_terms.spelled(text) == (fixed or text)


@pytest.mark.parametrize("text, fixed", [
    ("ホレリーの画面", "ORRERYの画面"), ("このホリリーとオレリを比べる", "このORRERYとORRERYを比べる"), ("オラリーで開く", "ORRERYで開く"),
    ("オレリー・ルブランの絵", None), ("オレリーさんに会う", None), ("オレリアンの町", None), ("カオレリー", None),
    ("オーラリーの服", None), ("ウェリーを待つ", None), ("オーレリーの歌", None),
    ("コレリーメールが届いた", "ORRERYメールが届いた"), ("オレリーメールを読む", "ORRERYメールを読む"),
    ("コレリーの曲", None), ("オレリーのメール", "ORRERYのメール"), ("コレリーメールアドレス", None),
])
def test_orrery(text, fixed):
    assert voice_terms.spelled(text) == (fixed or text)


@pytest.mark.parametrize("text, fixed", [
    ("オーパス四十八で書く", "オーパス4.8で書く"), ("sonet 四十六", "sonet 4.6"), ("ソネット四十八から五十五に替える", "ソネット4.8から5.5に替える"),
    ("Opus 56とハイク45", "Opus 5.6とハイク4.5"), ("opus56", "opus5.6"),
    ("オーパス四十八回目", None), ("オーパスを四十八個", None), ("四十八のオーパス", None), ("オーパス五十", None),
    ("オーパス百四十八", None), ("オーパス5.6", None), ("オーパス560", None), ("ハイク五十五六", None),
    ("Opus 5.6と五十五人", None), ("駅まで五十六", None),
])
def test_model_versions(text, fixed):
    assert voice_terms.spelled(text) == (fixed or text)


def own(home, terms):
    path = home / ".orrery" / "voice_terms.json"
    path.write_text(json.dumps(terms))
    path.chmod(0o600)
    return voice_terms.load()


def test_own_terms_may_be_japanese(home):
    terms = own(home, {"ノード": ["濃度"], "細胞骨格": ["再訪骨格"], "微小管": ["微小感"], "ノ": ["脳"], "語 句": ["ゴク"], "・": ["てん"]})
    assert {*terms} - {*voice_terms.TERMS} == {"ノード", "細胞骨格", "微小管"}


@pytest.mark.parametrize("text, heard, fixed", [
    ("赤い濃度を消す", "赤いノードを消す。", "赤いノードを消す"),
    ("濃度の濃度を測る", "ノードの濃度を測る", None),  # Both were said, so nobody knows which is which.
    ("塩の濃度を測る", "塩の濃度を測る", None),
    ("濃度を測る", "アノードを測る", None),
    # A misheard word that is also a part of the term.
    ("ノードを消す", "ノードを消す", None), ("ノーを消す", "ノードを消す", "ノードを消す"),
])
def test_own_terms_need_whisper(home, text, heard, fixed):
    terms = own(home, {"ノード": ["濃度", "ノー"]})
    assert bool(voice_terms.suspicious(text, terms)) == (text != "ノードを消す")
    assert voice_terms.confirm(text, heard, terms) == (fixed or text)
