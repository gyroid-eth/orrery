"""Optional offline speech worker. Only the gateway owns this process group."""
import io
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
import tarfile
import tempfile
import urllib.request

import voice_setup as setup

MODELS = {
    "irodori": ("sakasegawa/Irodori-TTS-v5-Small-MF-GGUF", "6b7f6db8ff613a2c176af66abca74abef3164246", {
        "Irodori-TTS-1.3B-MF-v5-Q8_0.gguf": (1647491296, "4f490910588f6ca63165a397c822f7435d438830bbcbb68b36682c96b163d507"),
    }),
    "Phonon": ("gradium/phonon-31m-en", "0a1604157a6c659480e779361a61f809451d0d49", {
        "config.json": (4634, "b5d0f88353638370d94035b7d73d7d6577c0554d78f8d7ecfd40490aae39ae85"),
        "default-voice.safetensors": (256136, "dc537478eaadc1a5257fcda2e3501ab81e14c111a5d95a5838f350db2afd0f1a"),
        "generation_config.json": (220, "ffb086e8f531b10a43bfd17a56069f90b649171a55aae98b5e9a28c8411cffc0"),
        "model.q8.gguf": (64512352, "a7d9aad2cd6dc66473f24a08bc6d2939030ef4d751ef82349361fbef3272dbae"),
        "tokenizer.json": (277967, "691a00068fa7b989f2f3e5ae5daa2d1a5bb319f2d5360deafcfb19a8bb6e7936"),
    }),
}

RUNTIMES = {
    "linux-x86_64": {
        "irodori-cpu": (
            "https://github.com/nyosegawa/irodori-cpu/releases/download/v0.2.0/irodori-cpu-0.2.0-linux-x64.tar.gz",
            (1584556, "8aed51f6419d0510b4c0e318039138c20f334a30371776168053483a963a049b"),
            (4054168, "a0a1bc86c0959478ac7f6143552b31147af793b5a1ed1244969da95e91ea68e2")),
        "ptts": (
            "https://github.com/gradium-ai/xn-ptts/releases/download/v0.9.0/ptts-0.9.0-x86_64-unknown-linux-gnu.tar.gz",
            (9604141, "29ef8439d772bc67420f51279647fa6491bab4abac8c1e68de61a09b498bfdec"),
            (31214144, "a9889ae75051bf4a663eb5d72a643cb9569fc6216a616217088ec613191fa3b5")),
    },
    "linux-arm64": {
        "irodori-cpu": (
            "https://github.com/nyosegawa/irodori-cpu/releases/download/v0.2.0/irodori-cpu-0.2.0-linux-arm64.tar.gz",
            (1415990, "505e38f8b30a212db0dd019772c8a81b687457601a4caa5df806055e74c7ddf8"),
            (3546248, "6b5d6bb395d5df8a81160e1eb07081079003bad85d2f836fb0392bdbebb26eec")),
        "ptts": (
            "https://github.com/gradium-ai/xn-ptts/releases/download/v0.9.0/ptts-0.9.0-aarch64-unknown-linux-gnu.tar.gz",
            (9291174, "b463a12780c40ca01636352bf76caa5dd9fb0e461a3d048ff3e5451ee4c1cd39"),
            (27828560, "197e5f39f0e3c8380dbe2720478142d02475a5c0518d17968beae559c621e6d0")),
    },
    "darwin-arm64": {
        "irodori-cpu": (
            "https://github.com/nyosegawa/irodori-cpu/releases/download/v0.2.0/irodori-cpu-0.2.0-macos-arm64.tar.gz",
            (704374, "7346fd2e949ec5513785cbdda39b41dfaf26faa62fab40cd47ffbd49203e2e09"),
            (1556552, "090eff928d0d40545f64931b1ce3f5dacc2d2891f9699370dfc652250459664f")),
        "ptts": (
            "https://github.com/gradium-ai/xn-ptts/releases/download/v0.9.0/ptts-0.9.0-aarch64-apple-darwin.tar.gz",
            (8739553, "18acf6351ddee4c8aa91459a2844319276b2c619c1cd35cbd647920f0d34b01a"),
            (25841872, "ef4d055019e3f7bf5cc1ce6ba1ed92248520a7655f25aa9127cd8c41e2c16c1b")),
    },
}

PLATFORM = sys.platform + "-" + platform.machine().lower().replace("aarch64", "arm64")
TOOLS = RUNTIMES.get(PLATFORM, {})
BIN = "speech-" + PLATFORM + "-0.2.0-0.9.0"


def details():
    return [dict(name=name, repo=repo, revision=revision,
                 size=sum(size for size, _ in files.values()),
                 purpose="Japanese speech" if name == "irodori" else "English speech",
                 license="MIT" if name == "irodori" else "Apache-2.0",
                 path="~/.cache/orrery/voice/" + name)
            for name, (repo, revision, files) in MODELS.items()]


def binaries(cache):
    target = cache.ROOT / BIN
    expected = {name: item[2] for name, item in TOOLS.items()}
    if not os.path.lexists(target):
        staging = Path(tempfile.mkdtemp(dir=cache.ROOT, prefix=BIN, suffix=".partial"))
        for name, (url, archive, executable) in TOOLS.items():
            with urllib.request.urlopen(url, timeout=45) as src, io.BytesIO() as buf:
                cache.verify(src, archive, buf)
                buf.seek(0)
                with tarfile.open(fileobj=buf, mode="r:gz") as tar:
                    member = tar.getmember(Path(url).name[:-7] + "/" + name)
                    if not member.isfile():
                        raise cache.UnsafeCache("Expected a regular executable")
                    with tar.extractfile(member) as raw, (staging / name).open("xb") as dest:
                        cache.verify(raw, executable, dest)
                        os.fchmod(dest.fileno(), 0o700)
        (staging / ".revision").write_text(BIN)
        (staging / ".revision").chmod(0o600)
        if os.path.lexists(target):
            raise cache.UnsafeCache("Speech runtime already exists")
        staging.rename(target)
    setup.private(target)
    cache.validate(target, BIN, expected)
    return target


def prepare(cache, install):
    if not TOOLS:
        raise RuntimeError("Platform unavailable")
    with cache.installation_lock():
        missing = [name for name in (*MODELS, BIN) if not os.path.lexists(cache.ROOT / name)]
        if missing and not install:
            return None
        folder = binaries(cache)
        for name in MODELS:
            setup.private(cache.model(name))
        return setup.speech_snapshot(folder, cache.ROOT, MODELS, TOOLS)


def sentences(text):
    text = re.sub(r"(?s)(```|~~~).*?(?:\1|$)|`[^`]*`", " ", text)
    text = re.sub(r"!?\[([^\]]+)\]\([^)]+\)|https?://\S+", r"\1", text)
    text = re.sub(r"[*_#~>|\[\]`]", "", text)
    for part in re.split(r"(?<=[。！？!?])|(?<=\.)\s+|\n+", text):
        for i in range(0, len(part), 180):
            sentence = part[i:i+180].strip()
            if any(c.isalnum() for c in sentence):
                yield sentence


def synthesize(root, cwd, snapshot, sentence):
    folder = root / BIN
    if setup.speech_snapshot(folder, root, MODELS, TOOLS) != snapshot:
        raise setup.UnsafeEnvironment("Speech files changed")
    output = cwd / "speech.wav"
    if re.search(r"[\u3040-\u30ff\u3400-\u9fff]", sentence):
        weights = root / "irodori" / next(iter(MODELS["irodori"][2]))
        args = [folder / "irodori-cpu", "say", weights, "--voice", "none",
                "--text", sentence, "-o", output]
    else:
        args = [folder / "ptts", "--model", root / "Phonon", "--lang", "en",
                "--quant", "q8", "-o", output, "--", sentence]
    env = dict(setup.clean_env(), HOME=str(cwd), HF_HUB_OFFLINE="1")
    subprocess.run(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                   cwd=cwd, env=env, check=True, timeout=90)
    if output.stat().st_size > 12_000_000:
        raise ValueError("Speech output too long")
    audio = output.read_bytes()
    output.unlink()
    return audio


def run():
    import voice_profiles as cache
    cwd = Path.cwd()
    snapshot = prepare(cache, False)
    if snapshot is None:
        cache.emit(tts="install")
        if sys.stdin.buffer.readline() != b"install\n":
            return
        snapshot = prepare(cache, True)
    cache.emit(tts="ready")
    remaining = iter(())
    for line in sys.stdin.buffer:
        generation, text = json.loads(line)
        if text is not None:
            remaining = sentences(text)
        sentence = next(remaining, None)
        if sentence is None:
            cache.emit(tts="end", generation=generation)
            continue
        audio = synthesize(cache.ROOT, cwd, snapshot, sentence)
        cache.emit(tts="audio", generation=generation, length=len(audio), caption=sentence)
        sys.stdout.buffer.write(audio)
        sys.stdout.buffer.flush()


if __name__ == "__main__":
    run()
