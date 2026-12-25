"""Fixes for what Kanaria writes: acronyms, terms and model numbers. Text only, no model.

A suspicious word alone proves nothing, because people do say 祝い and 用意.
Whisper hears the same audio again and has to confirm the acronym or term.
"""
from difflib import SequenceMatcher
from pathlib import Path
import re

import voice_files

# The written form, and what Kanaria wrote when somebody said it. The part
# before "|" has to come first and stays: エレン alone is a person's name.
TERMS = {
    "UI": ["友愛", "祝い", "用意", "ユーエ"],
    "LLM": ["lm", "エルエルム", "エルエレム", "エルエレムm", "ローカル|エレン", "ローカル|エレム"],
}
# Kanaria turns LLM after ローカル into varied katakana such as エレーレム or エレウェブ.
# Sometimes only the last letter is left, as in ローカルエレm or ローカルm.
# Matching the katakana run lets Whisper confirm it; trailing words are kept in confirm().
_LOCAL_LLM = re.compile(r"(?:(?<=ローカル)|(?<=ローカルの)|(?<=ローカル ))(?!エルエルエム)"
    r"(?:(?:エレ|エル)[ァ-ヴー]*(?:[lm]{1,2}(?![a-z0-9]))?|m(?![a-z0-9]))", re.IGNORECASE)
# Whisper has to hear it in the same place: LLM elsewhere in the sentence proves nothing about エルメス.
_LOCAL_HEARD = re.compile(r"(?:ローカル|local)[の\s]*LLM", re.IGNORECASE)
_LONGEST = 6  # a longer run also holds the next word, such as サーバー
# Phrases where the ordinary word is certain. Whisper turned 友愛の精神 into
# "UI の精神" in every test, so these are never sent for a second opinion.
ORDINARY = re.compile(
    "友愛の?(?:精神|心|情|念|絆|思想|理念|気持ち)"
    "|[お御]祝い|祝い(?:金|酒|膳|返し|事|ごと|の(?:席|品|会|言葉|花))"
    "|[ご御]用意|用意(?:し|す|さ|せ|周到)")
USER_FILE = Path("~/.orrery/voice_terms.json")
MAX_WORDS = 200
# Below this the two results are different sentences, such as an invented one.
SAME_SENTENCE = 0.5
# A term of the user is an acronym, or a Japanese word of two characters or more.
_WRITTEN = re.compile(r"[A-Za-z][A-Za-z0-9.+#-]{0,31}|(?=.*[ぁ-ゖァ-ヺ一-鿿])[\w・.+#-]{2,32}")
_SKIPPED = re.compile(r"[\W_]+|えっと|あの|その|なんか")


def load():
    """The built-in words and the user's own. A broken file adds nothing."""
    terms = {written: list(words) for written, words in TERMS.items()}
    try:
        own = voice_files.table(USER_FILE.expanduser())
    except (OSError, ValueError, RuntimeError):
        return terms
    count = 0
    for written, words in own.items():
        if not _WRITTEN.fullmatch(written) or not isinstance(words, list):
            continue
        for word in words:
            if isinstance(word, str) and "|" not in word and 2 <= len(word.strip()) <= 20 and count < MAX_WORDS:
                terms.setdefault(written, []).append(word.strip())
                count += 1
    return terms


def _pattern(word):
    """Latin words match whole, because "lm" is also inside "film"."""
    before, _, word = word.rpartition("|")
    if before:
        return f"(?<={re.escape(before)}){re.escape(word)}"
    start = "(?<![A-Za-z0-9])" if re.match("[A-Za-z0-9]", word) else ""
    end = "(?![A-Za-z0-9])" if re.search("[A-Za-z0-9]$", word) else ""
    return start + re.escape(word) + end


def _any(words):
    return re.compile("|".join(map(_pattern, sorted(words, key=len, reverse=True))), re.IGNORECASE)


def _whole(written):
    """A term in Whisper's text. ノード inside アノード is another word."""
    start = "(?<![ァ-ヺー])" if re.match("[ァ-ヺ]", written) else ""
    end = "(?![ァ-ヺー])" if re.search("[ァ-ヺー]$", written) else ""
    return re.compile(start + _pattern(written) + end, re.IGNORECASE)


def _misheard(written, words, text):
    """Matches of the words, except in certain phrases and in the term itself."""
    pattern = _any(words)
    certain = [match.span() for known in (ORDINARY, _whole(written)) for match in known.finditer(text)]
    found = list(pattern.finditer(text))
    if written == "LLM":
        for match in _LOCAL_LLM.finditer(text):
            if not any(old.start() < match.end() and match.start() < old.end() for old in found):
                found.append(match)
        found.sort(key=lambda match: match.start())
    return [match for match in found
            if not any(start < match.end() and match.start() < end for start, end in certain)]


def _kept_tail(word, heard, written):
    """Keep a trailing katakana word when Whisper wrote it right after the term."""
    tails = re.findall(rf"{_whole(written).pattern} ?([ァ-ヴー]+)", heard, re.IGNORECASE)
    return max((tail for tail in tails if len(word) > len(tail) and word.endswith(tail)), key=len, default="")


def suspicious(text, terms):
    """Words in Kanaria's text that may be a misheard acronym or term."""
    return [match.group() for written, words in terms.items() for match in _misheard(written, words, text)]


def confirm(text, heard, terms):
    """Put in the acronyms and terms that Whisper heard. Everything else stays as Kanaria wrote it."""
    result = text
    for written, words in terms.items():
        rest, found = _whole(written).subn(" ", heard)
        if not found:
            continue
        for match in reversed(_misheard(written, words, result)):
            # Whisper wrote the word too, so it was really said.
            if not _any([match.group()]).search(rest):
                tail = ""
                if match.re is _LOCAL_LLM:
                    tail = _kept_tail(match.group(), heard, written)
                    if not _LOCAL_HEARD.search(heard) or len(match.group()) - len(tail) > _LONGEST:
                        continue
                result = result[:match.start()] + written + tail + result[match.end():]
    plain = [_SKIPPED.sub("", sentence).casefold() for sentence in (result, heard)]
    alike = SequenceMatcher(None, *plain, autojunk=False).ratio()
    return result if alike >= SAME_SENTENCE else text


_KANJI = "〇一二三四五六七八九十百千万億"
_DIGIT = {kanji: value for value, kanji in enumerate("〇一二三四五六七八九")}
# A whole number with thousands and something below, such as 三千九十 for 3090.
# Round numbers, 万 and above, and ranges such as 三千四、五百 stay in kanji.
# So do numbers of two characters, because of words such as 千一夜.
_THOUSANDS = re.compile(
    f"(?<![{_KANJI}])(?<![{_KANJI}][、・])"
    "(?=..[一二三四五六七八九十百])"
    "([二三四五六七八九]?)千(?:([二三四五六七八九]?)(百))?(?:([二三四五六七八九]?)(十))?([一二三四五六七八九]?)"
    f"(?![{_KANJI}])(?![、・][{_KANJI}])")


def digits(text):
    """Write four-digit numbers such as model numbers in digits."""
    def number(match):
        thousands, hundreds, has_hundreds, tens, has_tens, ones = match.groups()
        return str(1000 * _DIGIT.get(thousands, 1) + (100 * _DIGIT.get(hundreds, 1) if has_hundreds else 0)
                   + (10 * _DIGIT.get(tens, 1) if has_tens else 0) + _DIGIT.get(ones, 0))
    return _THOUSANDS.sub(number, text)


# Acronyms spelled out in katakana. No ordinary word sounds like these, so they
# need no second listen. ピーアール, シーアイ and エーアイ are left out: the first
# is also an ordinary word, and the others are short enough to be part of names.
SPELLED = {
    "ユーアイ": "UI", "エルエルエム": "LLM", "ダブリューエスエル": "WSL", "ダブルエスエル": "WSL",
    "ジーピーユー": "GPU", "シーピーユー": "CPU", "ユーアールエル": "URL", "エーピーアイ": "API",
    "シーエルアイ": "CLI", "エムシーピー": "MCP", "シーエスエス": "CSS", "ティーティーエス": "TTS",
    "ピーディーエフ": "PDF", "エスエヌエス": "SNS",
}
# Kanaria joins words, as in ローカルエルエルエム, so the long ones match anywhere.
# ユーアイ is short: ジーユーアイ (GUI), ユーアイディー (UID), ユーアイコン and
# ユーアイランド are something else. So is ブイエルエルエム (vLLM).
_SPELLED = re.compile(
    "(?<![ァ-ヴー])ユーアイ(?!ディ|ラ|コン(?![ポテト]))|(?<!ブイ)エルエルエム|"
    + "|".join(word for word in SPELLED if word not in ("ユーアイ", "エルエルエム")))


# Kanaria writes the コサイ of コサイン類似度 with any characters of that sound.
# No word that ends in こさい comes before 類似度, so this needs no second listen.
_COSINE = re.compile("(?:[個古故固湖戸呼小子庫孤己誇虎鼓枯雇]|コ)(?:[才歳際最催祭再細菜妻采彩済裁載西斎災砕栽採債宰]|サイ)ン?(?=類似度)")

# These are no words themselves. プロントボックス could be a name, so it stays.
_PROMPT_BOX = re.compile("(?<![ァ-ヺー])プロ(?:[ンム]プ[タト]?|ム[タト]|ンタ)ボックス")
_DICTATION = re.compile("(?:ディキテー?|デクテー?|ディクテ)ション")

# How Kanaria writes ORRERY. オーラリー is a brand, オーレリー is a person and
# ウェリー ends other words, so they stay. So does a name such as オレリー・ルブラン.
# コレリー is a composer, but nobody sends コレリーメール: that is ORRERY Mail.
_ORRERY = re.compile("(?<![ァ-ヺー])(?:(?:ホレリー|ホリリー|オレリー?|オラリー)(?!さん|氏|[ァ-ヺー・])"
                     "|(?:コレリー|ホレリー|ホリリー|オレリー?|オラリー)(?=メール(?![ァ-ヺー])))")
# The version after a model: オーパス四十八 is Opus 4.8. A counter after the
# number, as in 四十八回, makes it an ordinary number.
_TENS = "(?:[三四五六七八九]十[一二三四五六七八九]|(?<![0-9])[3-9][1-9](?![0-9.,]))(?![〇一二三四五六七八九十百千万億個回人本件枚台番度点分秒時日月年円歳行文字%])"
_VERSIONS = re.compile(f"(?:オーパス|ソネット|ハイク|フェイブル|Opus|Sonn?et|Haiku|Fable) ?{_TENS}(?:(?:から|より|と|か|や){_TENS})*", re.IGNORECASE)


def _version(match):
    tens, ones = (str(_DIGIT[char]) if char in _DIGIT else char for char in match.group().replace("十", ""))
    return f"{tens}.{ones}"


def spelled(text):
    """Write acronyms that Kanaria spelled out in katakana, and terms that it garbled."""
    text = _DICTATION.sub("ディクテーション", _PROMPT_BOX.sub("プロンプトボックス", text))
    text = _VERSIONS.sub(lambda match: re.sub(_TENS, _version, match.group()), _ORRERY.sub("ORRERY", text))
    return _COSINE.sub("コサイン", _SPELLED.sub(lambda match: SPELLED[match.group()], text))
