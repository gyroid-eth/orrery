"""Optional English voices for agents named after scientists.

One small model and one short file for each voice, read by the English runtime
that Converse already has. Without them, or when anything about them is wrong,
English keeps the voice it always had.
"""
from contextlib import suppress
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tarfile
import tempfile
import urllib.request

import voice_files

# The published archive: url, size, sha256, tree, version and voices. A new one
# changes only this. Nothing is offered until it is published.
PACK = None
# An archive on this machine instead: {"file": "/path/english.tar", "size": 1, ...}
USER_FILE = Path("~/.orrery/voice_scientists_english.json")
MAX_BYTES = 128_000_000
MODEL_FILES = ("NOTICE.txt", "config.json", "model.safetensors", "tokenizer.json")
# NOTICE.txt in the archive. It stays beside the installed model.
INVENTED = """\
この音声はQwen3-TTSで作った架空の合成音声をもとにしています。実在の科学者の声を再現したものではなく、
本人や遺族、関係者の承認や推薦を示すものでもありません。

These voices are invented. They were made from synthetic speech by Qwen3-TTS. They do not reproduce the
voices of the real scientists. No endorsement by the scientists, their families or estates is implied.

"""
SOURCES = """\
The speech model is english_18m_2026-10 from Pocket TTS by Kyutai (https://huggingface.co/kyutai/pocket-tts,
revision 64d365c78d353ddeadadf12dd2a2baaeeb7ae602), licensed under CC BY 4.0
(https://creativecommons.org/licenses/by/4.0/). It comes without warranties. Kyutai does not endorse ORRERY.
ORRERY changed it: the numbers are stored in half precision, the parts that copy a voice from a
recording are left out, and a file for each scientist's voice is added. These files are under CC BY 4.0 too.
The speech behind the voices was made with Qwen3-TTS (https://github.com/QwenLM/Qwen3-TTS, Apache License 2.0).

Kyutai asks that its model is not used for anything illegal, harmful or deceptive. That includes
impersonating or cloning a voice without lawful consent, and presenting generated speech as a genuine
recording of a real person. The full text is on the page above.

Training data: Kyutai says that it trained its small models on HiFi-TTS-2, public audiobook speech
(https://kyutai.org/blog/2026-10-20-pocket-tts-small). ORRERY has not confirmed the data behind the larger
model that taught them, or behind the audio codec.
"""
NOTICE = INVENTED + SOURCES
_checked = {}

# The model reads digits wrongly ("250" as "twenty fifty"), but reads words well.
# This runs in the speech worker: prepare, the runtime's own normalize, spell, then pieces.
SPELL = '''
import re

ONES = """zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen
    fifteen sixteen seventeen eighteen nineteen""".split()
TENS = "twenty thirty forty fifty sixty seventy eighty ninety".split()


def words(number):
    if number < 20:
        return ONES[number]
    if number < 100:
        return TENS[number // 10 - 2] + (" " + ONES[number % 10] if number % 10 else "")
    for size, name in ((1000, "thousand"), (100, "hundred")):
        if number >= size:
            rest = number % size
            return words(number // size) + " " + name + (" " + words(rest) if rest else "")


def year(match):
    century, rest = int(match[1]), int(match[2])
    if century == 20 and rest < 10:
        said = "two thousand" + (" " + words(rest) if rest else "")
    else:
        said = words(century) + " " + ("hundred" if not rest else "oh " + words(rest) if rest < 10 else words(rest))
    return said if not match[3] else said[:-1] + "ies" if said[-1] == "y" else said + "s"


def clock(match):
    hour, minute, half = int(match[1]), int(match[2]), match[3]
    said = words(hour) + (" oh " + words(minute) if 0 < minute < 10 else " " + words(minute) if minute else "")
    return said + (" " + half if half else "" if minute else " o'clock")


def prepare(text):
    """What ptts.normalize leaves as digits, in the way people say it."""
    text = re.sub(r"\\b(?=[0-9a-f]*[a-f])(?=[0-9a-f]*[0-9])[0-9a-f]{7,40}\\b",
                  lambda m: " ".join(ONES[int(c)] if c.isdigit() else c.upper() for c in m[0]), text)
    text = re.sub(r"\\b([0-9]{4})([.-])([0-9]{1,2})\\2([0-9]{1,2})\\b", r"\\1, \\3, \\4", text)
    text = re.sub(r"(?<![0-9-])([0-9]+)[-\\u2013]([0-9]+)(?![0-9-])", r"\\1 to \\2", text)
    text = re.sub(r"\\b([01]?[0-9]|2[0-3]):([0-5][0-9])\\b(?: ?([AaPp]\\.?[Mm])\\b)?(?!:)", clock, text)
    text = re.sub(r"(?<![0-9.,$:/-])(19|20)([0-9]{2})(s?)\\b(?![:/%]|[.,][0-9])", year, text)
    text = re.sub(r"(?<=[0-9])%", " percent", text)
    text = re.sub(r"(?<![0-9./])([0-9]+)/([0-9]+)(?![0-9/])",
                  lambda m: f"{m[1]} of {m[2]}" if int(m[1]) <= int(m[2]) else f"{m[1]} {m[2]}", text)
    return text


def spell(text):
    def number(match):
        digits = match[0]
        one_by_one = len(digits) > 6 or (digits[0] == "0" and len(digits) > 1) or match[1] is not None
        said = " ".join(ONES[int(d)] for d in digits) if one_by_one else words(int(digits))
        return said + (" " if text[match.end():match.end() + 1].isalpha() else "")
    text = re.sub(r"(?<=[0-9])[.](?=[0-9])", " dot ", text)
    text = re.sub(r"(?<=[0-9])[:/-](?=[0-9])", " ", text)
    text = re.sub(r"(?<=[A-Za-z])(?=[0-9])", " ", text)
    return re.sub(r"(?:(?<=point )())?[0-9]+(?!(?:st|nd|rd|th)\\b|[0-9])", number, text)


def pieces(text, most=40):
    """A long sentence in parts, at commas if possible. In one go the model loses its way after 20 seconds."""
    left = text.split()
    while len(left) > most:
        middle = len(left) // -(-len(left) // most)
        commas = [i for i in range(middle // 2, most + 1) if left[i - 1][-1] in ",;:"]
        cut = min(commas, key=lambda i: abs(i - middle), default=middle)
        yield " ".join(left[:cut])
        left = left[cut:]
    yield " ".join(left)
'''


def pack():
    data = voice_files.table(USER_FILE.expanduser()) or PACK
    if not data:
        return None
    if not (type(data["size"]) is int and 0 < data["size"] <= MAX_BYTES
            and all(re.fullmatch("[0-9a-f]{64}", data[key]) for key in ("sha256", "tree")) and data["voices"]
            and all(re.fullmatch("[A-Z][A-Za-z]{1,31}", name) for name in data["voices"])):
        raise ValueError("Invalid English scientist voices")
    return data


def _files(data):
    return {*MODEL_FILES, *(f"{name}.safetensors" for name in data["voices"])}


def folder(root, data):
    return root / ("scientists-en-" + data["sha256"][:12])


def installed(cache, data):
    """The verified folder, or None when there is none. Raise if it changed."""
    target = folder(cache.ROOT, data)
    if not os.path.lexists(target):
        return None
    cache.setup.private(target)
    state = cache.setup.tree_hash(target, metadata_only=True)
    if _checked.get(target) != state:
        if cache.setup.tree_hash(target).hex() != data["tree"]:
            raise cache.UnsafeCache("The English scientist voices changed")
        _checked[target] = state
    return target


def _voice(path):
    """The values in one voice file, and how many bytes the first frame has."""
    raw = path.read_bytes()
    start = 8 + int.from_bytes(raw[:8], "little")
    entry = json.loads(raw[8:start])["emb"]
    if entry["dtype"] != "F16" or len(entry["shape"]) != 3 or entry["shape"][0] != 1:
        raise ValueError("Unexpected voice file")
    return raw[start:], entry["shape"][2] * 2


def _check_starts(staging, data):
    """Every voice begins with the same start mark. Without it the speech does not stop."""
    marks = set()
    for name in data["voices"]:
        values, width = _voice(staging / f"{name}.safetensors")
        marks.add(values[:width])
    if len(marks) != 1 or not any(marks.pop()):
        raise ValueError("A voice has no start mark")


def _open(data):
    if "file" not in data:
        if not data["url"].startswith("https://"):
            raise ValueError("Expected an https address")
        return urllib.request.urlopen(data["url"], timeout=45)
    path = Path(data["file"])
    voice_files.check(path)
    return path.open("rb")


def install(cache):
    """Fetch the archive, check it, and only then put its files in place."""
    data = pack()
    if data is None:
        raise ValueError("No English scientist voices to install")
    with cache.installation_lock():
        with suppress(OSError, cache.UnsafeCache, cache.setup.UnsafeEnvironment):
            if path := installed(cache, data):
                return path
        target = folder(cache.ROOT, data)
        staging = Path(tempfile.mkdtemp(dir=cache.ROOT, prefix="scientists-en-", suffix=".partial"))
        try:
            with _open(data) as src, tempfile.TemporaryFile(dir=cache.ROOT) as archive:
                cache.verify(src, (data["size"], data["sha256"]), archive)
                archive.seek(0)
                with tarfile.open(fileobj=archive, mode="r:") as tar:
                    members = tar.getmembers()
                    if len(members) != len(_files(data)) or {m.name for m in members} != _files(data):
                        raise ValueError("Unexpected files")
                    for member in members:
                        if not member.isfile():
                            raise ValueError("Unexpected files")
                        with tar.extractfile(member) as raw, (staging / member.name).open("xb") as dest:
                            os.fchmod(dest.fileno(), 0o600)
                            shutil.copyfileobj(raw, dest)
            _check_starts(staging, data)
            if cache.setup.tree_hash(staging).hex() != data["tree"]:
                raise cache.UnsafeCache("Unexpected files")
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
        return (path, data["voices"]) if path else (None, [])
    except Exception as error:
        print(f"voice: the English scientist voices are not used: {type(error).__name__}", file=sys.stderr)
        return None, []


def names():
    """Scientists that have an English voice on this machine now."""
    return sorted(_usable()[1])


def find(scientist):
    """The model folder and the voice file, or None."""
    path, voices = _usable()
    return (path, path / f"{scientist}.safetensors") if scientist in voices else None


if __name__ == "__main__":
    import voice_profiles
    if sys.argv[1:] != ["install"]:
        raise SystemExit("usage: voice_scientists_english.py install")
    print(install(voice_profiles))
