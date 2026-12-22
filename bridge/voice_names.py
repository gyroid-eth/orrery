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
_ENDS_IN_O = tuple("オコソトノホモヨロヲゴゾドボポョ")
_TOKEN = re.compile(r"[A-Za-z]+|[ァ-ヴー]+")
_GAP = re.compile(r"[ \u3000・]?")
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
    if latin and kana or len(word) < 5:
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
    if len(found) != 1:
        return None
    name, = found
    return None if separated and _parts(name)[1] in MODELS else name


_NAME = re.compile(r"(?<![A-Za-z0-9_])(?:[A-Z][a-z]+){2}(?![A-Za-z0-9_])")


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
