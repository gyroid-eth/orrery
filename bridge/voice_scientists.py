"""Optional Japanese voices for agents named after scientists.

One small model holds all of them. Without it, or when anything about it is
wrong, every agent keeps the voice it always had.
"""
import io
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
import urllib.request

import voice_files

# The published model: url, size, sha256, version, and {"Curie": "curie", ...},
# the voice in the model for each surname. A new model changes only this.
PACK = None
# A model file on this machine instead, for trying one before it is published:
# {"file": "/path/model.gguf", "size": 1, "sha256": "...", "voices": {...}}
USER_FILE = Path("~/.orrery/voice_scientists.json")
MAX_BYTES = 64_000_000
MODEL = "voices.gguf"
NOTICE = """\
この音声はQwen3-TTSで作った架空の合成音声をもとにしています。実在の科学者の声を再現したものではなく、
本人や遺族、関係者の承認や推薦を示すものでもありません。

These voices are invented. They were made from synthetic speech by Qwen3-TTS. They do not reproduce the
voices of the real scientists, and no scientist, family or estate has approved or endorsed them.

The model is chibi-tts (https://github.com/simulacra-inc/chibi-tts) with voices added.
chibi-tts and Qwen3-TTS are licensed under the Apache License, Version 2.0:
https://www.apache.org/licenses/LICENSE-2.0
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


def _state(target):
    """Everything that changes when somebody replaces a file."""
    return [(info.st_dev, info.st_ino, info.st_ctime_ns, info.st_size)
            for info in (path.lstat() for path in (target, target / MODEL, target / "NOTICE.txt"))]


def installed(cache, data):
    """The verified model file, or None when there is none. Raise if it changed."""
    target = folder(cache.ROOT, data)
    if not os.path.lexists(target):
        return None
    state = _state(target)
    if _checked.get(target) != state:
        notice = NOTICE.encode()
        cache.validate(target, data["sha256"], {
            MODEL: (data["size"], data["sha256"]),
            "NOTICE.txt": (len(notice), cache.hashlib.sha256(notice).hexdigest())})
        _checked[target] = state
    return target / MODEL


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
        if installed(cache, data) is None:
            staging = Path(tempfile.mkdtemp(dir=cache.ROOT, prefix="scientists-", suffix=".partial"))
            try:
                with _open(data) as src:
                    _write(cache, staging / MODEL, src, (data["size"], data["sha256"]))
                for name, text in (("NOTICE.txt", NOTICE), (".revision", data["sha256"])):
                    raw = text.encode()
                    _write(cache, staging / name, io.BytesIO(raw), (len(raw), cache.hashlib.sha256(raw).hexdigest()))
                staging.rename(folder(cache.ROOT, data))
            except BaseException:
                shutil.rmtree(staging, ignore_errors=True)
                raise
        return installed(cache, data)


def _write(cache, path, src, entry):
    with path.open("xb") as dest:
        os.fchmod(dest.fileno(), 0o600)
        cache.verify(src, entry, dest)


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
    """Scientists that have a voice on this machine now."""
    return sorted(_usable()[1])


def find(scientist):
    """The model file and the voice in it, or None."""
    path, voices = _usable()
    return (path, voices[scientist]) if scientist in voices else None


def main(arguments):
    import voice_profiles as cache
    if arguments == ["install"]:
        print(install(cache))
    elif arguments == ["status"]:
        data = pack()
        print(json.dumps({"available": bool(data), "installed": bool(data and installed(cache, data)),
                          "voices": sorted(data["voices"]) if data else []}))
    else:
        raise SystemExit("usage: voice_scientists.py install|status")


if __name__ == "__main__":
    main(sys.argv[1:])
