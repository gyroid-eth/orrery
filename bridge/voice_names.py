"""Agent names in speech: fix misheard ones and give their readings. Text only, no model."""
from collections import defaultdict
from functools import lru_cache
import re


def _table(text):
    return {word: readings.split("|") for word, readings in (row.split(":") for row in text.split())}


# Generated agent names are one word from each table. Readings let katakana,
# which Kanaria writes for names, match without a table entry per agent.
FIRST = _table("""
    Red:レッド Orange:オレンジ Pink:ピンク Black:ブラック Purple:パープル Blue:ブルー Brown:ブラウン White:ホワイト
    Green:グリーン Gold:ゴールド Gray:グレー Navy:ネイビー Silver:シルバー Amber:アンバー Coral:コーラル Crimson:クリムゾン
    Cyan:シアン Indigo:インディゴ Jade:ジェイド Olive:オリーブ Rose:ローズ Ruby:ルビー Sage:セージ Scarlet:スカーレット
    Teal:ティール Violet:バイオレット Copper:コッパー Bronze:ブロンズ Emerald:エメラルド Azure:アジュール Sunny:サニー
    Foggy:フォギー Stormy:ストーミー Windy:ウィンディ Frosty:フロスティ Cloudy:クラウディ Rainy:レイニー Misty:ミスティ
    Hazy:ヘイジー Dusty:ダスティ Breezy:ブリージー Snowy:スノーウィ Starry:スターリー Wintry:ウィントリー Sandy:サンディ
    Rocky:ロッキー Leafy:リーフィー Mossy:モッシー Swift:スウィフト Quiet:クワイエット Bold:ボールド Calm:カーム Bright:ブライト
    Dark:ダーク Wild:ワイルド Brave:ブレイブ Noble:ノーブル Curious:キュリアス Sharp:シャープ Gentle:ジェントル Silent:サイレント
    Keen:キーン Vivid:ビビッド Sturdy:スターディ Lucky:ラッキー Happy:ハッピー Merry:メリー Jolly:ジョリー Lively:ライブリー
    Clever:クレバー Nimble:ニンブル Hardy:ハーディ Mighty:マイティ Sleek:スリーク Cozy:コージー Grand:グランド Royal:ロイヤル
    Loyal:ロイヤル Proud:プラウド Humble:ハンブル Eager:イーガー Warm:ウォーム Cool:クール Fresh:フレッシュ Crisp:クリスプ
    Pure:ピュア Kind:カインド Quick:クイック Wise:ワイズ Witty:ウィッティ Spry:スプライ Brisk:ブリスク Steady:ステディ
    Mellow:メロウ Agile:アジャイル Trusty:トラスティ Tan:タン Mint:ミント Lime:ライム Aqua:アクア Slate:スレート Ash:アッシュ
    Hazel:ヘーゼル Cream:クリーム Peach:ピーチ Steel:スチール Brass:ブラス Plum:プラム Cherry:チェリー Cocoa:ココア Icy:アイシー
    Balmy:バーミー Chilly:チリー Gusty:ガスティ Dewy:デューイ Polar:ポーラー Solar:ソーラー Lunar:ルナー Cosmic:コズミック
    Stellar:ステラー Jovial:ジョビアル Cheery:チアリー Plucky:プラッキー Deft:デフト Astute:アスチュート Dapper:ダッパー
    Neat:ニート Smart:スマート Hearty:ハーティ Snug:スナッグ Zesty:ゼスティ Jaunty:ジョーンティ Rosy:ロージー Lush:ラッシュ
    Pro:プロ Air:エア|エアー Mini:ミニ Win:ウィン
""")
LAST = _table("""
    Pascal:パスカル Hooke:フック Einstein:アインシュタイン Feynman:ファインマン Darwin:ダーウィン Tesla:テスラ Gauss:ガウス
    Euler:オイラー Bohr:ボーア Curie:キュリー Faraday:ファラデー Planck:プランク Newton:ニュートン Pasteur:パスツール
    Linnaeus:リンネウス Arrhenius:アレニウス Langmuir:ラングミュア Boltzmann:ボルツマン Ostwald:オストワルト
    Vesalius:ベサリウス Guericke:ゲーリケ Fabre:ファーブル Leeuwenhoek:レーウェンフック Turing:チューリング Mendel:メンデル
    Kepler:ケプラー Maxwell:マクスウェル Ramanujan:ラマヌジャン Hubble:ハッブル Galileo:ガリレオ Copernicus:コペルニクス
    Archimedes:アルキメデス Mendeleev:メンデレーエフ Fermi:フェルミ Dirac:ディラック Franklin:フランクリン Edison:エジソン
    Koch:コッホ Bell:ベル Yukawa:ユカワ Lovelace:ラブレース Noether:ネーター Somerville:サマヴィル Pauling:ポーリング
    Watt:ワット Hopper:ホッパー Lavoisier:ラボアジエ Bose:ボース Lamarr:ラマー Goodall:グドール
    Opus:オーパス|オプス Sonnet:ソネット Haiku:ハイク Fable:フェイブル Bot:ボット
""")
GENERIC = {"Pro", "Air", "Mini", "Win"}
# "Mini Opus" with a space may mean the model, so only the joined form is a name.
MODELS = {"Opus", "Sonnet", "Haiku", "Fable"}
# Every dictionary word within one letter of a possible name. The tables are
# closed, so this list replaces a system dictionary that many hosts lack.
WORDS = frozenset("""
    airable aquabelle blackball blackbelly bluebell bluebill bluenose coppernose cyanose
    grandiose grasshopper greenbone plumose probable propus provable redbelly redbill redbone
    robot rockbell sagerose silverbelly silverbill snowbell whitebelly whitebill whitenose
    wildbore windable wingable winnable
""".split())
# The same for katakana, found by comparing 39,000 words with every possible
# name. Compounds in モデル are too many to list.
KATAKANA_WORDS = """
    アクアポリン アクアリウス イントラムロス エメラルドグリーン オリーブオイル カインドネス キロニュートン
    クラウディア クラウドフォルダ クールダウン グラフポーリング グランドプラン グレースリング グレンデル
    クリースベクトル コールドフォーミング ゴールドメダル サイレントストール サンディスク スプライス スプライト
    スプリットリング フラグポーリング ブライトネス ブライトフィールド フレッシュペア ヘクトパスカル ホワイトハウス
    ホワイトバランス ホワイトベリー ホワイトペーパー ホワイトボード ミスティック メガニュートン ロイヤルパープル
"""
_ENDS_IN_O = tuple("オコソトノホモヨロヲゴゾドボポョ")
_TOKEN = re.compile(r"[A-Za-z]+|[ァ-ヴー]+")
_GAP = re.compile(r"[ \u3000・]?")
# Kanaria hears the レーウェン of レーウェンフック as れいてん and writes 0点.
_ZERO_POINT = "[ \u3000・]?(?:[0０零〇]|ゼロ|レイ)点フック"
_SEPARATOR = re.compile(r"[ \u3000・]")


def _kana(text):
    return re.sub(r"[ー・ \u3000ッ]", "", text).replace("ヴァ", "バ").replace("ヴ", "ブ")


def _parts(name):
    parts = re.findall(r"[A-Z][a-z]+", name)
    if len(parts) == 2 and "".join(parts) == name and parts[0] in FIRST and parts[1] in LAST:
        # Colors and adjectives pair with people, Pro and Air with models.
        if (parts[0] in GENERIC) == (parts[1] in MODELS | {"Bot"}):
            return parts


def _shorter(word):
    """The word and every form with one letter removed."""
    return {word, *(word[:i] + word[i + 1:] for i in range(len(word)))}


def _near(a, b):
    """Whether at most one insertion, deletion or substitution separates two words."""
    if abs(len(a) - len(b)) > 1:
        return False
    i = 0
    while i < min(len(a), len(b)) and a[i] == b[i]:
        i += 1
    return a[i + (len(a) >= len(b)):] == b[i + (len(b) >= len(a)):]


_SOUNDS = {kana: consonant + vowel for consonant, row in {
    "": "アイウエオ", "k": "カキクケコ", "s": "サシスセソ", "t": "タチツテト", "n": "ナニヌネノ", "h": "ハヒフヘホ",
    "m": "マミムメモ", "r": "ラリルレロ", "g": "ガギグゲゴ", "z": "ザジズゼゾ", "d": "ダヂヅデド", "b": "バビブベボ",
    "p": "パピプペポ"}.items() for kana, vowel in zip(row, "aiueo")} | {
    "ヤ": "ya", "ユ": "yu", "ヨ": "yo", "ワ": "wa", "ヲ": "o", "ン": "N"}
_SMALL = dict(zip("ァィゥェォャュョ", ("a", "i", "u", "e", "o", "ya", "yu", "yo")))
_ALIKE = {frozenset(pair) for pair in "wb bp bm rd td kg sz hp hw zd nm Nm Nn rw yi".split()}
# A long name may differ in this share of its sounds. Shorter names and a
# wider share would turn many ordinary words into names.
LONG_SOUNDS, FAR, LEAD = 13, 0.155, 0.1


def _sounds(kana):
    """Consonants and vowels of normalized katakana, one letter each."""
    out = ""
    for char in kana:
        if char in _SMALL:
            # ウィ is wi, フィ is hi, ティ is ti, キュ is kyu.
            glide = out.endswith("u") and (len(out) < 2 or out[-2] in "aiueoN") and char in "ァィゥェォ"
            out = out[:-1] + ("w" if glide else "") + _SMALL[char]
        else:
            out += _SOUNDS.get(char, "")
    return out


def _distance(a, b):
    """Edit distance in which two vowels, or two similar consonants, differ by a half."""
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        previous, row = row, [i]
        for j, y in enumerate(b, 1):
            alike = x in "aiueo" and y in "aiueo" or frozenset((x, y)) in _ALIKE
            row.append(min(previous[j] + 1, row[-1] + 1, previous[j - 1] + (0 if x == y else .5 if alike else 1)))
    return row[-1]


KATAKANA_WORDS = frozenset(map(_kana, KATAKANA_WORDS.split()))


@lru_cache(maxsize=4)
def _name_sounds(names):
    return [(_sounds(_kana(first + last)), name) for name in names if (parts := _parts(name))
            for first in FIRST[parts[0]] for last in LAST[parts[1]]]


def _long_name(heard, names):
    """The one long name that sounds like the heard word, well ahead of any other."""
    word = _sounds(_kana(heard))
    if len(word) < LONG_SOUNDS * (1 - FAR) or heard.endswith("モデル"):
        return None
    scores = {}
    for sounds, name in _name_sounds(names):
        # The difference in length alone is a lower bound.
        score = abs(len(word) - len(sounds)) / len(sounds)
        if score <= FAR + LEAD:
            score = _distance(word, sounds) / len(sounds)
        if score <= FAR + LEAD and score < scores.get(name, (9,))[0]:
            scores[name] = score, len(sounds)
    if not scores:
        return None
    (score, length), name = min((value, name) for name, value in scores.items())
    alone = all(other == name or value[0] - score >= LEAD for other, value in scores.items())
    return name if length >= LONG_SOUNDS and score <= FAR and alone else None


@lru_cache(maxsize=4)
def _index(names):
    spellings, shorter, joined = defaultdict(set), defaultdict(set), defaultdict(set)
    for name in names:
        parts = _parts(name)
        if parts:
            spellings[name.lower()].add(name)
            for first in FIRST[parts[0]]:
                for last in LAST[parts[1]]:
                    spellings[_kana(first + last)].add(name)
                    if first.endswith(_ENDS_IN_O) and last.startswith("オ"):
                        # Two o sounds run together, so only one is heard.
                        # Often too short for a near match, so only this exact form counts.
                        joined[first + last[1:]].add(name)
    for spelling in spellings:
        for form in _shorter(spelling):
            shorter[form].add(spelling)
    return spellings, shorter, joined


def _match(heard, names, spellings, shorter, joined):
    if heard in names:
        return None
    if len(joined.get(heard, ())) == 1:
        return next(iter(joined[heard]))
    latin = re.sub(r"[^A-Za-z]", "", heard).lower()
    kana = re.sub(r"[A-Za-z]", "", _kana(heard))
    word = latin or kana
    if latin and kana or len(word) < 5 or word in KATAKANA_WORDS:
        return None
    separated = _SEPARATOR.search(heard)
    if latin:
        if separated:
            if min(map(len, re.findall(r"[A-Za-z]+", heard))) < 3:
                return None  # "a shell" is not AshBell.
        elif latin in WORDS or latin.removesuffix("s") in WORDS:
            return None
    exact, close = set(spellings.get(word, ())), set()
    for spelling in set().union(*(shorter.get(form, ()) for form in _shorter(word))):
        if len(spelling) >= 6 and _near(word, spelling):
            close |= spellings[spelling]
    found = exact or close
    if not found and kana and not separated:
        return _long_name(heard, names)
    if len(found) != 1:
        return None
    name, = found
    return None if separated and _parts(name)[1] in MODELS else name


_NAME = re.compile(r"(?<![A-Za-z0-9_])(?:[A-Z][a-z]+){2}(?![A-Za-z0-9_])")


def address_names(text):
    """Only a complete reading, alone or before a comma, can address an agent."""
    head = re.split(r"[,、]", text.strip().rstrip("。.!！?？"), 1)[0].strip().removesuffix("さん").strip()
    if not re.fullmatch(r"[ァ-ヴー・ 　]{4,48}", head):
        return []
    key = _kana(head)
    return [first + last for first, starts in FIRST.items()
            for start in starts if key.startswith(_kana(start))
            for last, ends in LAST.items() if _parts(first + last)
            and any(key == _kana(start + end) for end in ends)]


def spoken(text):
    """Replace agent names with katakana. Left in Latin letters, they are read
    word by word, with a pause after some of them."""
    def reading(match):
        parts = _parts(match.group())
        return FIRST[parts[0]][0] + LAST[parts[1]][0] if parts else match.group()

    return _NAME.sub(reading, text)


def correct(text, names):
    """Return the text and [heard, name] pairs. Ambiguous or ordinary words stay."""
    names = frozenset(names)
    spellings, shorter, joined = _index(names)
    if not spellings:
        return text, []
    tokens = [match.span() for match in _TOKEN.finditer(text)]
    spans = []
    for i, (start, end) in enumerate(tokens):
        spans.append((start, end))
        for j in range(i + 1, min(i + 3, len(tokens))):
            if not _GAP.fullmatch(text, tokens[j - 1][1], tokens[j][0]):
                break
            spans.append((start, tokens[j][1]))
    changes = []
    for first, readings in FIRST.items():
        # "0点フック" alone may be anything. After the first half of one live name it is that name.
        found = {name for name in names if name.endswith("Leeuwenhoek") and (parts := _parts(name))
                 and set(FIRST[parts[0]]) & set(readings)}
        if len(found) == 1 and first + "Leeuwenhoek" in found:
            pattern = f"(?<![ァ-ヴー])(?:{'|'.join(readings)}){_ZERO_POINT}(?![ァ-ヴー])"
            changes += [(*match.span(), *found) for match in re.finditer(pattern, text)]
    # Longest first, so a whole name wins over one of its parts.
    for start, end in sorted(spans, key=lambda span: span[0] - span[1]):
        if all(end <= a or start >= b for a, b, _ in changes):
            if name := _match(text[start:end], names, spellings, shorter, joined):
                changes.append((start, end, name))
    pairs = []
    for start, end, name in sorted(changes, reverse=True):
        pairs.insert(0, [text[start:end], name])
        text = text[:start] + name + text[end:]
    return text, pairs
