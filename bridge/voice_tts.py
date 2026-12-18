"""Optional offline speech worker. Only the gateway owns this process group."""
import asyncio
import base64
from contextlib import suppress
import io
import hashlib
import subprocess
import json
import os
from pathlib import Path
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
    "Phonon": ("gradium/phonon-31m-en", "0a1604157a6c659480e779361a61f809451d0d49", {
        "config.json": (4634, "b5d0f88353638370d94035b7d73d7d6577c0554d78f8d7ecfd40490aae39ae85"),
        "default-voice.safetensors": (256136, "dc537478eaadc1a5257fcda2e3501ab81e14c111a5d95a5838f350db2afd0f1a"),
        "generation_config.json": (220, "ffb086e8f531b10a43bfd17a56069f90b649171a55aae98b5e9a28c8411cffc0"),
        "model.q8.gguf": (64512352, "a7d9aad2cd6dc66473f24a08bc6d2939030ef4d751ef82349361fbef3272dbae"),
        "tokenizer.json": (277967, "691a00068fa7b989f2f3e5ae5daa2d1a5bb319f2d5360deafcfb19a8bb6e7936"),
    }),
    "Preston": ("gradium/phonon-voices", "48cc4f312168a83651a71485b58640f09ad4bc36", {
        "qIxlZ7Ei8KvWlyQH.safetensors": (256136, "6e04b84d3ae8751b22bca0a4f63936f9cb648f4f2182b2d0788071ea1c0b68a1"),
    }),
    "Harper": ("gradium/phonon-voices", "48cc4f312168a83651a71485b58640f09ad4bc36", {
        "4SZHfMpw-p46Ywgs.safetensors": (256136, "6b3da6e2d796a20c51af892c482bd6509fb88267a221aff83c870843dee2a123"),
    }),
    "Easton": ("gradium/phonon-voices", "48cc4f312168a83651a71485b58640f09ad4bc36", {
        "LMDIYE0Oa377Qh6Z.safetensors": (256136, "45c582673cb20edb04ddcca2b5a8865ddfb0a82599efadb269021e87d20fbdd4"),
    }),
    "Hadley": ("gradium/phonon-voices", "48cc4f312168a83651a71485b58640f09ad4bc36", {
        "bXwrkHhURL1VFJdG.safetensors": (256136, "a879938aa9a2df0a8220bdadef88137929f71e887bd91e7db205bd5fa11661d2"),
    }),
    "Edwin": ("gradium/phonon-voices", "48cc4f312168a83651a71485b58640f09ad4bc36", {
        "zUCxzrOrugTSis03.safetensors": (256136, "ff1d0735b8b45710462b1d1f846da040f970c6eb62c7c2f36dbfb8e5bde74f1e"),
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

PLATFORM = setup.PLATFORM
TOOLS = RUNTIMES.get(PLATFORM, {})
BIN = "speech-" + PLATFORM + "-0.2.0"


VOICES = {"Edwin": "m_elderly", "Preston": "m_middle", "Easton": "m_middle",
          "Hadley": "f_middle", "Harper": "f_middle"}
REFERENCES = {
    "m_elderly": (1001, "落ち着いた年配男性の低く温かみのある話し声、ゆっくり明瞭な日本語"),
    "m_middle": (1002, "落ち着いた中年男性の自然な話し声、はっきり聞き取りやすい日本語"),
    "f_middle": (1004, "落ち着いた知的な大人の女性の自然な話し声、明瞭な日本語"),
}
SPEAKER = "irodori-speaker-v2-"


def details():
    return [dict(name=name, repo=repo, revision=revision,
                 size=sum(size for size, _ in files.values()),
                 purpose="Japanese speech" if name == "irodori" else "English speech",
                 license="MIT" if name == "irodori" else "Apache-2.0",
                 path="~/.cache/orrery/voice/" + name + (("\n~/.cache/orrery/voice/" + SPEAKER + "*") if name == "irodori" else ""))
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


def speaker_digest(cache, path):
    with cache.checked_file(path) as src:
        if not 4 < os.fstat(src.fileno()).st_size <= 16_000_000 or src.read(4) != b"GGUF":
            raise cache.UnsafeCache("Invalid speaker")
        digest = hashlib.sha256(b"GGUF")
        while block := src.read(65536):
            digest.update(block)
        return digest.hexdigest().encode()


def generate_speaker(root, cwd, dest):
    binary = root / BIN / "irodori-cpu"
    weights = root / "irodori" / next(iter(MODELS["irodori"][2]))
    # This fixed reference never includes user or agent content. Keep both
    # children in the speaker preparation process group for cancellation.
    seed, caption = REFERENCES[dest.name.removesuffix(".voice.gguf")]
    request = dict(type="synthesize", id="reference", voice="none", language="ja", seed=seed,
                   instructions=caption,
                   text="こんにちは。今日はいい天気ですね。これから作業の内容をわかりやすく、丁寧に説明します。")
    body = (json.dumps(request, ensure_ascii=False) + "\n").encode()
    audio = asyncio.run(run_worker(cwd, [binary, "worker", weights], body, own_group=False))
    ref = cwd / "reference.wav"
    with ref.open("xb") as out:
        out.write(audio)
    subprocess.run([binary, "voice", "--model", weights, "--lufs", "-21", ref, dest],
                   cwd=cwd, env=dict(setup.clean_env(), HOME=str(cwd)), timeout=90,
                   stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, check=True)


def clear_speaker_stage(stage, filename):
    # Only the process holding the cache lock owns this exact directory.
    if not os.path.lexists(stage):
        return
    setup.private(stage)
    fd = os.open(stage, os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY)
    try:
        entries = set(os.listdir(fd))
        if entries - {"reference.wav", filename, ".sha256"}:
            raise setup.UnsafeEnvironment("Unexpected speaker staging files")
        for name in entries:
            setup.check_entry(os.stat(name, dir_fd=fd, follow_symlinks=False))
        for name in entries:
            os.unlink(name, dir_fd=fd)
    finally:
        os.close(fd)
    stage.rmdir()


def speaker_paths(root, key):
    voice = VOICES[key]
    return root / (SPEAKER + voice), voice + ".voice.gguf"


def prepare_speaker(cache, key):
    root = cache.ROOT
    target, filename = speaker_paths(root, key)
    stage = root / ("." + target.name + ".partial")
    clear_speaker_stage(stage, filename)
    if not os.path.lexists(target):
        stage.mkdir(mode=0o700)
        try:
            generate_speaker(root, stage, stage / filename)
            (stage / "reference.wav").unlink(missing_ok=True)
            digest = speaker_digest(cache, stage / filename)
            with (stage / ".sha256").open("xb") as marker:
                os.fchmod(marker.fileno(), 0o600)
                marker.write(digest)
            if os.path.lexists(target):
                raise cache.UnsafeCache("Speaker already exists")
            stage.rename(target)
        finally:
            clear_speaker_stage(stage, filename)
    verify_speaker(cache, target, filename)


def verify_speaker(cache, target, filename):
    setup.private(target)
    with cache.checked_file(target / ".sha256") as marker:
        if marker.read(65) != speaker_digest(cache, target / filename):
            raise cache.UnsafeCache("Speaker changed")


def prepare(cache, install):
    if not TOOLS:
        raise RuntimeError("Platform unavailable")
    with cache.installation_lock():
        for voice in REFERENCES:
            target = cache.ROOT / (SPEAKER + voice)
            filename = voice + ".voice.gguf"
            clear_speaker_stage(cache.ROOT / ("." + target.name + ".partial"), filename)
            if os.path.lexists(target):
                verify_speaker(cache, target, filename)
        missing = [name for name in (*MODELS, BIN) if not os.path.lexists(cache.ROOT / name)]
        env = setup.environment(cache.ROOT, "Phonon")
        installed = setup.installed(env, "Phonon")
        if (missing or not installed) and not install:
            return None
        binaries(cache)
        for name in MODELS:
            setup.private(cache.model(name))
        if not installed:
            setup.build(env, "Phonon", lambda _: None)
        return speech_snapshot(cache.ROOT)


def speech_snapshot(root, english=True):
    files = setup.speech_snapshot(root / BIN, root, MODELS, TOOLS)
    if not english:
        return files
    env = setup.environment(root, "Phonon")
    setup.private(env)
    return files + [(setup.tree_hash(env, metadata_only=True).hex(),)]


def sentences(text):
    text = re.sub(r"(?s)(```|~~~).*?(?:\1|$)|`[^`]*`", " ", text)
    text = re.sub(r"!?\[([^\]]+)\]\([^)]+\)|https?://\S+", r"\1", text)
    text = re.sub(r"[*_#~>|\[\]`]", "", text)
    for part in re.split(r"(?<=[。！？!?])|(?<=\.)\s+|\n+", text):
        for i in range(0, len(part), 180):
            sentence = part[i:i+180].strip()
            if any(c.isalnum() for c in sentence):
                yield sentence


# Run in the verified environment with isolated imports. Only stdin contains text.
ENGLISH_WORKER = """
import base64, json, sys
import numpy as np
import ptts

request = json.loads(sys.stdin.buffer.readline())
tts = ptts.TTS(sys.argv[1], lang="en", device="cpu", quant="q8_0")
voice = request["voice"]
if voice not in ("Preston", "Edwin", "Easton", "Hadley", "Harper"):
    raise ValueError("Unknown voice")
tts.add_voice(voice, sys.argv[2])
with tts.stream(request["text"], voice=voice) as stream:
    print(json.dumps(dict(type="ready", model=dict(sample_rate=stream.sample_rate))))
    for chunk in stream:
        pcm = (np.clip(chunk, -1, 1) * 32767).astype("<i2").tobytes()
        for i in range(0, len(pcm), 96000):
            data = base64.b64encode(pcm[i:i+96000]).decode()
            print(json.dumps(dict(type="chunk", pcm=data)), flush=True)
print(json.dumps(dict(type="end")))
"""


def speech_request(root, snapshot, sentence, key="Preston"):
    target, filename = speaker_paths(root, key)
    folder = root / BIN
    english = not re.search(r"[\u3040-\u30ff\u3400-\u9fff]", sentence)
    # Only the last snapshot entry describes the Phonon Python environment.
    expected = snapshot if english else snapshot[:-1]
    if speech_snapshot(root, english) != expected:
        raise setup.UnsafeEnvironment("Speech files changed")
    if english:
        python, _ = setup.runtime(setup.environment(root, "Phonon"), "Phonon")
        voice = root / key / next(iter(MODELS[key][2]))
        args = [python, "-I", "-B", "-c", ENGLISH_WORKER, root / "Phonon", voice]
        return args, (json.dumps({"text": sentence, "voice": key}) + "\n").encode()
    import voice_profiles as cache
    if not os.path.lexists(target):
        return None
    verify_speaker(cache, target, filename)
    weights = root / "irodori" / next(iter(MODELS["irodori"][2]))
    args = [folder / "irodori-cpu", "worker", weights, "--add-voice", f"default={target / filename}"]
    request = dict(type="synthesize", id="one", voice="default", language="ja", text=sentence)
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
    rate = ready["model"]["sample_rate"]
    if ready["type"] != "ready" or rate not in (24000, 48000):
        raise ValueError("Unexpected worker format")
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wav:
        wav.setparams((1, 2, rate, 0, "NONE", ""))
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


async def synthesize(root, cwd, snapshot, sentence, key="Preston"):
    request = await asyncio.to_thread(speech_request, root, snapshot, sentence, key)
    if request is None:
        # Keep reference synthesis and encoding in a cancellable process group.
        args = [sys.executable, "-B", "-s", str(Path(__file__).resolve()), "speaker"]
        body = json.dumps([key, snapshot[:-1]]).encode()
        await run_worker(cwd, args, body, speaker=True)
        request = await asyncio.to_thread(speech_request, root, snapshot, sentence, key)
    return await run_worker(cwd, *request)


async def run_worker(cwd, args, body, *, own_group=True, speaker=False):
    env = dict(setup.clean_env(), HOME=str(cwd), HF_HUB_OFFLINE="1")
    if speaker:
        env = setup.clean_env()
    # Finish spawning even on immediate interruption, so the group always has an owner.
    spawn = asyncio.create_task(asyncio.create_subprocess_exec(
        *args, limit=MAX_LINE_BYTES, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL, cwd=cwd, env=env, start_new_session=own_group))
    try:
        child = await asyncio.shield(spawn)
        if speaker:
            await asyncio.wait_for(child.communicate(body), 185)
            if child.returncode:
                raise ValueError("Speaker preparation failed")
            return
        return await asyncio.wait_for(exchange(child, body), 90)
    finally:
        child = await spawn
        with suppress(ProcessLookupError):
            if own_group:
                os.killpg(child.pid, signal.SIGKILL)
            else:
                child.kill()
        while await child.stdout.read(65536):
            pass
        await child.wait()


def run():
    os.umask(0o077)
    import voice_profiles as cache
    if sys.argv[1:] == ["speaker"]:
        key, expected = json.load(sys.stdin)
        with cache.installation_lock():
            if speech_snapshot(cache.ROOT, False) != [tuple(row) for row in expected]:
                raise setup.UnsafeEnvironment("Speech files changed")
            prepare_speaker(cache, key)
        return
    snapshot = prepare(cache, False)
    if snapshot is None:
        cache.emit(tts="install")
        if sys.stdin.buffer.readline() != b"install\n":
            return
        snapshot = prepare(cache, True)
    cache.emit(tts="ready", snapshot=snapshot)


if __name__ == "__main__":
    run()
