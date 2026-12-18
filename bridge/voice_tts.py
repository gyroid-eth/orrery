"""Optional offline speech worker. Only the gateway owns this process group."""
import asyncio
import base64
from contextlib import suppress
import io
import json
import os
from pathlib import Path
import platform
import re
import signal
import wave
import sys
import tarfile
import tempfile
import urllib.request

import voice_setup as setup

MODELS = {
    "irodori": ("sakasegawa/Irodori-TTS-v5-Small-MF-GGUF", "6b7f6db8ff613a2c176af66abca74abef3164246", {
        "Irodori-TTS-1.3B-MF-v5-Q8_0.gguf": (1647491296, "4f490910588f6ca63165a397c822f7435d438830bbcbb68b36682c96b163d507"),
    }),
}

RUNTIMES = {
    "linux-x86_64": {
        "irodori-cpu": (
            "https://github.com/nyosegawa/irodori-cpu/releases/download/v0.2.0/irodori-cpu-0.2.0-linux-x64.tar.gz",
            (1584556, "8aed51f6419d0510b4c0e318039138c20f334a30371776168053483a963a049b"),
            (4054168, "a0a1bc86c0959478ac7f6143552b31147af793b5a1ed1244969da95e91ea68e2")),
    },
    "linux-arm64": {
        "irodori-cpu": (
            "https://github.com/nyosegawa/irodori-cpu/releases/download/v0.2.0/irodori-cpu-0.2.0-linux-arm64.tar.gz",
            (1415990, "505e38f8b30a212db0dd019772c8a81b687457601a4caa5df806055e74c7ddf8"),
            (3546248, "6b5d6bb395d5df8a81160e1eb07081079003bad85d2f836fb0392bdbebb26eec")),
    },
    "darwin-arm64": {
        "irodori-cpu": (
            "https://github.com/nyosegawa/irodori-cpu/releases/download/v0.2.0/irodori-cpu-0.2.0-macos-arm64.tar.gz",
            (704374, "7346fd2e949ec5513785cbdda39b41dfaf26faa62fab40cd47ffbd49203e2e09"),
            (1556552, "090eff928d0d40545f64931b1ce3f5dacc2d2891f9699370dfc652250459664f")),
    },
}

PLATFORM = sys.platform + "-" + platform.machine().lower().replace("aarch64", "arm64")
TOOLS = RUNTIMES.get(PLATFORM, {})
BIN = "speech-" + PLATFORM + "-0.2.0"


def details():
    return [dict(name=name, repo=repo, revision=revision,
                 size=sum(size for size, _ in files.values()),
                 purpose="Japanese speech",
                 license="MIT",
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


def speakable(sentence):
    return re.search(r"[\u3040-\u30ff\u3400-\u9fff]", sentence)


def speech_request(root, snapshot, sentence):
    folder = root / BIN
    if setup.speech_snapshot(folder, root, MODELS, TOOLS) != snapshot:
        raise setup.UnsafeEnvironment("Speech files changed")
    # ptts 0.9 requires a positional transcript. Never expose it to process listings.
    if not speakable(sentence):
        return None
    weights = root / "irodori" / next(iter(MODELS["irodori"][2]))
    args = [folder / "irodori-cpu", "worker", weights]
    request = dict(type="synthesize", id="one", voice="none", text=sentence)
    return args, (json.dumps(request, ensure_ascii=False) + "\n").encode()


MAX_LINE_BYTES = 256 * 1024
MAX_WAV_BYTES = 12_000_000
PCM_HEADER_BYTES = 44


async def read_event(stream):
    line = await stream.readline()
    if len(line) > MAX_LINE_BYTES or not line.endswith(b"\n"):
        raise ValueError("Invalid speech event")
    return json.loads(line)


async def exchange(child, body):
    child.stdin.write(body)
    await child.stdin.drain()
    child.stdin.close()
    ready = await read_event(child.stdout)
    if ready["type"] != "ready" or ready["model"]["sample_rate"] != 48000:
        raise ValueError("Unexpected worker format")
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wav:
        wav.setparams((1, 2, 48000, 0, "NONE", ""))
        while True:
            event = await read_event(child.stdout)
            if event["type"] == "end" and wav.getnframes():
                break
            if event["type"] != "chunk":
                raise ValueError("Invalid speech output")
            pcm = base64.b64decode(event["pcm"], validate=True)
            size = PCM_HEADER_BYTES + 2 * wav.getnframes() + len(pcm)
            if not pcm or len(pcm) % 2 or size > MAX_WAV_BYTES:
                raise ValueError("Invalid speech chunk")
            wav.writeframesraw(pcm)
    if await child.stdout.read(1) or await child.wait():
        raise ValueError("Speech worker failed")
    return buf.getvalue()


async def synthesize(root, cwd, snapshot, sentence):
    request = speech_request(root, snapshot, sentence)
    if request is None:
        return None
    args, body = request
    env = dict(setup.clean_env(), HOME=str(cwd), HF_HUB_OFFLINE="1")
    # Finish spawning even on immediate interruption, so the group always has an owner.
    spawn = asyncio.create_task(asyncio.create_subprocess_exec(
        *args, limit=MAX_LINE_BYTES, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL, cwd=cwd, env=env, start_new_session=True))
    try:
        child = await asyncio.shield(spawn)
        return await asyncio.wait_for(exchange(child, body), 90)
    finally:
        child = await spawn
        with suppress(ProcessLookupError):
            os.killpg(child.pid, signal.SIGKILL)
        while await child.stdout.read(65536):
            pass
        await child.wait()


def run():
    import voice_profiles as cache
    snapshot = prepare(cache, False)
    if snapshot is None:
        cache.emit(tts="install")
        if sys.stdin.buffer.readline() != b"install\n":
            return
        snapshot = prepare(cache, True)
    cache.emit(tts="ready", snapshot=snapshot)


if __name__ == "__main__":
    run()
