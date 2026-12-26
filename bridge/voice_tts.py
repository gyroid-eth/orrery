"""Optional offline speech worker. Only the gateway owns this process group."""
import asyncio
import base64
from contextlib import suppress
import io
import json
import os
from pathlib import Path
import re
import shutil
import signal
import wave
import sys
import tarfile
import tempfile
import urllib.request

import voice_names
import voice_scientists
import voice_scientists_english
import voice_setup as setup

MODELS = {
    "chibi-tts": ("simulacra-inc/chibi-tts", "f1d97065f3bd87586e2af41aef24e9acc8569c95", {
        "chibi-tts-int4.gguf": (3100096, "1679d028b8a70e3fe5838b1b96be94ec3f97dd375dfd7122b038b9cdd1004fe2"),
    }),
    "chibi-yomi": ("simulacra-inc/chibi-yomi", "d76d99c3c193db5bdd3086cb1723e80fb70749fd", {
        "chibi-yomi-int4.gguf": (6764960, "a3257c28c7c8666c9918bcd59e9865098d94382af58bb515198816bade85a873"),
        "words.tsv": (193974, "81fe65501b38d1428b8b23b721163d4cd80a2add9789f30fa1b66f799c0e5c3e"),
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

BIN = "chibi-runtime-0.2.0"
URL = f"https://registry.npmjs.org/chibi-runtime/-/{BIN}.tgz"
ARCHIVE = (789394, "84d35bed5483a762f103d247095cb7b6b78c976309bcb18d0f1ef3adcd44235f")
TREE = bytes.fromhex("e03f12c0e74ac4947bf844c03a6fc66d7ec588e56e5816c434cdabe8b059969f")
# Official nodejs.org tarballs and the bin/node file in each.
NODE_VERSION = "v22.23.4"
NODE_BUILDS = {
    "darwin-arm64": (
        (49996369, "c9e1dbc748b33ed2d14f42445191ecaf14c56259c7a9a26d0042c49ec2b66428"),
        (113002944, "2cc28a1880d0774616959f2210ee739bffa6ac695c887e8988a496a21271f6c0")),
    "linux-arm64": (
        (56697252, "f7a1e486dbc8b286847815b477d4fb5e9fb963ed4489c3e1588853d685f589f9"),
        (122293360, "7e48183361053f039294fbbc3ba586722fe756bf296d6cb8195356d10819cd16")),
    "linux-x86_64": (
        (56807066, "b8492284c76a54baf58d61668dd0e41ee0fc98adabf9503d30f05d08f55b4406"),
        (124902584, "94efd062ed066c1a0b332e18249859c905e920eeada5df55d24c99b919629a90")),
}
NODE = f"node-{NODE_VERSION}-" + setup.PLATFORM.replace("x86_64", "x64")
NODE_URL = f"https://nodejs.org/dist/{NODE_VERSION}/{NODE}.tar.gz"
NODE_ARCHIVE, NODE_BINARY = NODE_BUILDS.get(setup.PLATFORM, (None, None))
NODE_FILES = {
    "node": NODE_BINARY,
    "LICENSE": (145485, "c738ae413cf561f174e34f6961f8ca458aae2369a73640dda6234c629b98bcc4"),
}

VOICES = {"Edwin": "yamato", "Preston": "yamato", "Easton": "yamato",
          "Hadley": "mio", "Harper": "mio"}


def details():
    return [dict(name=name, repo=repo, revision=revision,
                 size=sum(size for size, _ in files.values()),
                 purpose="Japanese speech" if name.startswith("chibi-") else "English speech",
                 license="Apache-2.0", path="~/.cache/orrery/voice/" + name)
            for name, (repo, revision, files) in MODELS.items()]


def legacy_paths(root):
    names = ["irodori", "irodori-speaker-v1", "speech-" + setup.PLATFORM + "-0.2.0"]
    names.extend("irodori-speaker-v2-" + voice for voice in ("m_elderly", "m_middle", "f_middle"))
    return ["~/.cache/orrery/voice/" + name for name in names if (root / name).is_dir()]


def install_runtime(cache):
    target = cache.ROOT / BIN
    if not os.path.lexists(target):
        staging = Path(tempfile.mkdtemp(dir=cache.ROOT, prefix=BIN, suffix=".partial"))
        # Use the pinned npm archive without npm scripts or a global installation.
        with urllib.request.urlopen(URL, timeout=45) as src, io.BytesIO() as buf:
            cache.verify(src, ARCHIVE, buf)
            buf.seek(0)
            with tarfile.open(fileobj=buf, mode="r:gz") as tar:
                for member in tar:
                    name = member.name.removeprefix("package/")
                    if name in ("LICENSE", "package.json") or name.startswith(("js/", "dist/tts/", "dist/yomi/")):
                        path = staging / name
                        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                        with tar.extractfile(member) as raw, path.open("xb") as dest:
                            os.fchmod(dest.fileno(), 0o600)
                            shutil.copyfileobj(raw, dest)
        if os.path.lexists(target):
            raise cache.UnsafeCache("Speech runtime already exists")
        staging.rename(target)
    setup.private(target)
    if setup.tree_hash(target) != TREE:
        raise cache.UnsafeCache("Speech runtime changed")


def install_node(cache):
    target = cache.ROOT / NODE
    if not os.path.lexists(target):
        staging = Path(tempfile.mkdtemp(dir=cache.ROOT, prefix=NODE, suffix=".partial"))
        with urllib.request.urlopen(NODE_URL, timeout=90) as src, tempfile.TemporaryFile(dir=staging) as buf:
            cache.verify(src, NODE_ARCHIVE, buf)
            buf.seek(0)
            with tarfile.open(fileobj=buf, mode="r:gz") as tar:
                for name in ("bin/node", "LICENSE"):
                    member = tar.getmember(f"{NODE}/{name}")
                    dest = staging / Path(name).name
                    with tar.extractfile(member) as raw, dest.open("xb") as out:
                        cache.verify(raw, NODE_FILES[dest.name], out)
                        os.fchmod(out.fileno(), 0o700 if dest.name == "node" else 0o600)
        (staging / ".revision").write_text(NODE_VERSION)
        (staging / ".revision").chmod(0o600)
        if os.path.lexists(target):
            raise cache.UnsafeCache("Node runtime already exists")
        staging.rename(target)
    setup.private(target)
    cache.validate(target, NODE_VERSION, NODE_FILES)


def prepare(cache, install):
    if setup.PLATFORM not in setup.PTTS_WHEELS or not NODE_ARCHIVE:
        raise RuntimeError("Platform unavailable")
    with cache.installation_lock():
        missing = [name for name in (*MODELS, BIN, NODE) if not os.path.lexists(cache.ROOT / name)]
        env = setup.environment(cache.ROOT, "Phonon")
        installed = setup.installed(env, "Phonon")
        if (missing or not installed) and not install:
            return None
        install_runtime(cache)
        install_node(cache)
        for name in MODELS:
            setup.private(cache.model(name))
        if not installed:
            setup.build(env, "Phonon", lambda _: None)
        return speech_snapshot(cache.ROOT)


def speech_snapshot(root, english=True):
    files = setup.speech_snapshot((root / BIN, root / NODE), root, MODELS)
    if not english:
        return files
    env = setup.environment(root, "Phonon")
    setup.private(env)
    return files + [(setup.tree_hash(env, metadata_only=True).hex(),)]


JAPANESE = r"[\u3040-\u30ff\u3400-\u9fff]"


def number_only(text):
    return any(c.isnumeric() for c in text) and not any(c.isalpha() for c in text)


def number_groups(parts):
    """Group number-only fragments with the next words, or the last words at the end."""
    first = last = 0
    for i, text in enumerate(parts):
        if number_only(text):
            continue
        if last:
            yield first, last
            first = last
        last = i + 1
    if last:
        yield first, len(parts)
    else:  # No words to borrow a voice from. Keep the original breaks.
        for i in range(len(parts)):
            yield i, i + 1


def sentences(text):
    text = re.sub(r"(?s)(```|~~~).*?(?:\1|$)|`[^`]*`", " ", text)
    text = re.sub(r"!?\[([^\]]+)\]\([^)]+\)|https?://\S+", r"\1", text)
    text = re.sub(r"[*_#~>|\[\]`]", "", text)
    parts = [s.strip() for s in re.split(r"(?<=[。！？!?])|(?<=\.)\s+|\n+", text) if any(c.isalnum() for c in s)]
    for start, end in number_groups(parts):
        part = " ".join(parts[start:end])
        while part:
            cut = 180
            if len(part) > cut and not re.search(JAPANESE, part):  # Not inside a word, at a comma if possible.
                cut = part.rfind(", ", 90, cut) + 1 or part.rfind(" ", 90, cut + 1) + 1 or cut
            sentence, part = part[:cut].strip(), part[cut:]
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
tts.add_voice(voice, sys.argv[2])
texts = [request["text"]]
if len(sys.argv) > 3:  # A model that needs help with digits and long sentences. See voice_scientists_english.
    exec(sys.argv[3])
    texts = pieces(spell(ptts.normalize(prepare(texts[0]), lang="en")))
print(json.dumps(dict(type="ready", model=dict(sample_rate=tts.sample_rate))))
for text in texts:
    for chunk in tts.stream(text, voice=voice):
        pcm = (np.clip(chunk, -1, 1) * 32767).astype("<i2").tobytes()
        for i in range(0, len(pcm), 96000):
            data = base64.b64encode(pcm[i:i+96000]).decode()
            print(json.dumps(dict(type="chunk", pcm=data)), flush=True)
print(json.dumps(dict(type="end")))
"""


JAPANESE_WORKER = """
import { readFileSync as read } from "node:fs";
import { pathToFileURL } from "node:url";

const runtime = pathToFileURL(process.argv[1] + "/js/");
const {load} = await import(new URL("tts.mjs", runtime));
const {load: yomi} = await import(new URL("yomi.mjs", runtime));
const reader = await yomi(read(process.argv[2]), {words: read(process.argv[3], "utf8")});
const readings = {
    Claude: "クロード", Codex: "コーデックス", Gemini: "ジェミニ",
    ORRERY: "オーラリー", Mail: "メール", GitHub: "ギットハブ",
    "Biomatter Lab": "バイオマターラボ", Biomatter: "バイオマター", BiomatterLab: "バイオマターラボ"
};
for (const [word, kana] of Object.entries(readings)) reader.add_word(word, kana);
const tts = await load(read(process.argv[4]), {reader});
const {text, voice} = JSON.parse(read(0, "utf8"));
const {audio, sampleRate} = tts.speak(text, {voice});
console.log(JSON.stringify({type: "ready", model: {sample_rate: sampleRate}}));
for (let i = 0; i < audio.length; i += 48000) {
    const samples = audio.subarray(i, i + 48000);
    const pcm = Buffer.alloc(samples.length * 2);
    for (let j = 0; j < samples.length; j++) pcm.writeInt16LE(Math.round(samples[j] * 32767), j * 2);
    console.log(JSON.stringify({type: "chunk", pcm: pcm.toString("base64")}));
}
console.log(JSON.stringify({type: "end"}));
"""


def valid_key(key):
    """An English speaker, and maybe a scientist: Edwin or Edwin+Darwin."""
    speaker, plus, scientist = key.partition("+")
    return speaker in VOICES and (not plus or re.fullmatch("[A-Za-z]{2,32}", scientist) is not None)


def speech_request(root, snapshot, sentence, key="Preston"):
    key, _, scientist = key.partition("+")
    japanese_voice = VOICES[key]
    english = not re.search(JAPANESE, sentence)
    # Only the last snapshot entry describes the Phonon Python environment.
    expected = snapshot if english else snapshot[:-1]
    if speech_snapshot(root, english) != expected:
        raise setup.UnsafeEnvironment("Speech files changed")
    if english:
        python, _ = setup.runtime(setup.environment(root, "Phonon"), "Phonon")
        if scientist and (found := voice_scientists_english.find(scientist)):
            args = [python, "-I", "-B", "-c", ENGLISH_WORKER, *found, voice_scientists_english.SPELL]
            return args, (json.dumps({"text": sentence, "voice": scientist}) + "\n").encode()
        voice = root / key / next(iter(MODELS[key][2]))
        args = [python, "-I", "-B", "-c", ENGLISH_WORKER, root / "Phonon", voice]
        return args, (json.dumps({"text": sentence, "voice": key}) + "\n").encode()
    sentence = voice_names.spoken(sentence)  # Only the voice sees the readings.
    yomi = root / "chibi-yomi"
    model = root / "chibi-tts" / "chibi-tts-int4.gguf"
    if scientist and (found := voice_scientists.find(scientist)):
        model, japanese_voice = found
    args = [root / NODE / "node", "--input-type=module", "-e", JAPANESE_WORKER, root / BIN,
            yomi / "chibi-yomi-int4.gguf", yomi / "words.tsv", model]
    return args, (json.dumps({"text": sentence, "voice": japanese_voice}) + "\n").encode()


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
    try:
        request = await asyncio.to_thread(speech_request, root, snapshot, sentence, key)
        return await run_worker(cwd, *request)
    except Exception as error:
        speaker, _, scientist = key.partition("+")
        if not scientist:
            raise
        print(f"voice: {scientist} could not speak: {type(error).__name__}", file=sys.stderr)
        return await synthesize(root, cwd, snapshot, sentence, speaker)


async def run_worker(cwd, args, body):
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
    os.umask(0o077)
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
