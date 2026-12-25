"""Optional offline speech recognizer. Run this file with 'install' to prefetch."""
import argparse
from array import array
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import io
import itertools
import json
import os
from pathlib import Path
import platform
import re
import shutil
import signal
import stat
import tempfile
import time
import subprocess
import sys
import unicodedata
import urllib.request
import wave

import voice_setup as setup
import voice_terms
import voice_tts

ROOT = Path.home() / ".cache" / "orrery" / "voice"
KANARIA = "Kanaria"
KANARIA_LICENSE = "Apache-2.0 (ModernBERT-Ja-70M: MIT)"
PROFILES = ("MLX", "CPU-Light", "CUDA")
MODEL_CHOICES = ("auto", "whisper", "kanaria")
WARM_COMMANDS = {b"warm\n": "auto", **{f"warm {name}\n".encode(): name for name in MODEL_CHOICES[1:]}}
MANIFEST = {
    "MLX": ("mlx-community/whisper-large-v3-turbo", "a4aaeec0636e6fef84abdcbe3544cb2bf7e9f6fb", {
        "config.json": (268, "6ac9a52a28f70a2e5681c250a470eca6e9c8cc3e"),
        "weights.safetensors": (1613977612, "951ed3fc1203e6a62467abb2144a96ce7eafca8fa77e3704fdb8635ff3e7f8a6"),
    }),
    "CUDA": ("mobiuslabsgmbh/faster-whisper-large-v3-turbo", "0a363e9161cbc7ed1431c9597a8ceaf0c4f78fcf", {
        "config.json": (2263, "0351d1d6870005e865747b781b5d7c23ea0459cd"),
        "model.bin": (1617884929, "e76620f83d5f5b69efd3d87e3dc180c1bd21df9fbebacfd4335e5e1efcc018da"),
        "preprocessor_config.json": (340, "931c77a740890c46365c7ae0c9d350ba3cca908f"),
        "tokenizer.json": (2710337, "17456db595adc78a973f97d69d8cb50bc87c0b1c"),
        "vocabulary.json": (1068114, "0adcd01e7c237205d593b707e66dd5d7bc785d2d"),
    }),
    "CPU-Light": ("Systran/faster-whisper-small", "536b0662742c02347bc0e980a01041f333bce120", {
        "config.json": (2370, "e5047537059bd8f182d9ca64c470201585015187"),
        "model.bin": (483546902, "3e305921506d8872816023e4c273e75d2419fb89b24da97b4fe7bce14170d671"),
        "tokenizer.json": (2203239, "7818adb6de9fa3064d3ff81226fdd675be1f6344"),
        "vocabulary.txt": (459861, "c9074644d9d1205686f16d411564729461324b75"),
    }),
    KANARIA: ("Parakeet-Inc/kanaria", "3aa46a13011f357e7acb029e1ab0b4fa0986036a", {
        "encoder.q8.onnx": (264416316, "462b7554baad4a64ec9272cfe5126904c296c5be7e6ca6ada9aa4709d33af115"),
        "decoder.onnx": (11796276, "c707b1ec5a984187731492ffe7fdcf71d07c3100d00994df95407dd0814b456b"),
        "joiner.onnx": (10748942, "d5adbd7cc44de800307c89b55dfc3f6aa7888b071c553e367618c563d5f9071e"),
        "tokens.txt": (45861, "591d1ef10411dda0bda1d01c3d7f17d3e6b9bdf4127b617186fae724fd1ba254"),
    }),
}


MANIFEST.update(voice_tts.MODELS)


def detect():
    if platform.system() == "Darwin" and platform.machine() == "arm64":
        return "MLX"
    try:
        smi = shutil.which("nvidia-smi") or str(setup.WSL_LIB / "nvidia-smi")
        memory = subprocess.check_output(
            [smi, "--query-gpu=memory.total", "--format=csv,noheader,nounits"],
            timeout=2, stderr=subprocess.DEVNULL)
        if int(memory.splitlines()[0]) >= 4096 and os.environ.get("CUDA_VISIBLE_DEVICES") != "":
            return "CUDA"
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        pass
    return "CPU-Light"


UnsafeCache = setup.UnsafeEnvironment
check_entry = setup.check_entry


def checked_file(path, create=False):
    if not create:
        check_entry(path.lstat())
    flags = os.O_NOFOLLOW | os.O_NONBLOCK | (os.O_CREAT | os.O_RDWR if create else os.O_RDONLY)
    fd = os.open(path, flags, 0o600)
    try:
        check_entry(os.fstat(fd))
    except BaseException:
        os.close(fd)
        raise
    return os.fdopen(fd, "rb")


def verify(src, entry, dest=None):
    size, expected = entry
    digest = hashlib.sha256() if len(expected) == 64 else hashlib.sha1(f"blob {size}\0".encode())
    total = 0
    while block := src.read(1024 * 1024):
        total += len(block)
        if total > size:
            raise UnsafeCache("Unexpected model size")
        digest.update(block)
        if dest is not None:
            dest.write(block)
    if total != size or digest.hexdigest() != expected:
        raise UnsafeCache("Model verification failed")


def validate(target, revision, required):
    check_entry(target.lstat(), directory=True)
    if set(os.listdir(target)) != set(required) | {".revision"}:
        raise UnsafeCache("Unexpected model contents")
    with checked_file(target / ".revision") as src:
        if src.read(len(revision) + 1) != revision.encode():
            raise UnsafeCache("Wrong model revision")
    for name, entry in required.items():
        with checked_file(target / name) as src:
            verify(src, entry)


@contextmanager
def installation_lock():
    import fcntl

    try:
        ROOT.mkdir(mode=0o700, parents=True, exist_ok=True)
        setup.private(ROOT)
        lock_path = ROOT / ".install.lock"
        if os.path.lexists(lock_path):
            check_entry(lock_path.lstat())
        lock = checked_file(lock_path, create=True)
    except (OSError, UnsafeCache) as exc:
        raise UnsafeCache("Invalid cache or lock") from exc
    with lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def install(profile):
    with installation_lock():
        return model(profile)


def model(profile):
    repo, revision, required = MANIFEST[profile]
    target = ROOT / profile
    if os.path.lexists(target):
        try:
            validate(target, revision, required)
        except OSError as exc:
            raise UnsafeCache("Unreadable cached model") from exc
        return target
    staging = Path(tempfile.mkdtemp(dir=ROOT, prefix=profile + "-", suffix=".partial"))
    base = f"https://huggingface.co/{repo}/resolve/{revision}/"
    for name, entry in required.items():
        source = "voices/" + name if profile in voice_tts.VOICES else name
        if profile == KANARIA:
            source = "onnx/v1_0/" + name
        elif profile.startswith("chibi-") and name.endswith(".gguf"):
            source = "chibi-runtime/" + name
        with urllib.request.urlopen(base + source, timeout=45) as src, (staging / name).open("xb") as dest:
            os.fchmod(dest.fileno(), 0o600)
            verify(src, entry, dest)
    with (staging / ".revision").open("xb") as marker:
        os.fchmod(marker.fileno(), 0o600)
        marker.write(revision.encode())
    if os.path.lexists(target):
        raise UnsafeCache("Model directory already exists")
    staging.rename(target)
    return target


TECH_TERMS = "UI, PR, merge, ORRERY"
TECH_TERMS_JA = "こんにちは。PR を merge して、UI を確認します。ORRERY の画面です。"


def recognition_options(language, voiced):
    if language == "ja":
        prompt = TECH_TERMS_JA
    elif language == "en":
        prompt = TECH_TERMS
    else:
        prompt = None
    return {"language": None if language == "auto" else language,
            "initial_prompt": prompt if voiced >= 12 else None}


CAPTURE_LIMIT = 50
_CAPTURE_SEQ = itertools.count(1)
_CAPTURE_NAME = re.compile(r"^\d{8}T\d{6}_\d{6}Z-\d+-\d{6}$")


def capture_dir():
    """Return ROOT/capture as a verified dir_fd when opted in, else None."""
    try:
        dir_fd = os.open(ROOT / "capture", os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except OSError:
        return None
    try:
        info = os.fstat(dir_fd)
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o700:
            os.close(dir_fd)
            return None
        return dir_fd
    except OSError:
        os.close(dir_fd)
        return None


def _write_private(dir_fd, name, data):
    fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=dir_fd)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "wb") as out:
            fd = -1
            out.write(data)
    finally:
        if fd >= 0:
            os.close(fd)


def _save_capture(pcm, language, voiced, options, text, *, engine, profile, **extra):
    dir_fd = capture_dir()
    if dir_fd is None:
        return
    try:
        stamp = datetime.now(timezone.utc)
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(16000)
            wav.writeframes(pcm)
        model_key = KANARIA if engine == "kanaria" else profile
        meta = {
            "timestamp": stamp.isoformat(timespec="milliseconds"),
            "profile": profile,
            "engine": engine,
            "model": MANIFEST.get(model_key, (model_key,))[0],
            "host": platform.node(),
            "platform": f"{platform.system()} {platform.machine()}",
            "language": options.get("language"),
            "requested_language": language,
            "voiced": voiced,
            "initial_prompt": options.get("initial_prompt"),
            "duration_s": round(len(pcm) / 32000, 3),
            "bytes": len(pcm),
            "text": text,
            **extra,
        }
        payload = json.dumps(meta, ensure_ascii=False, indent=2).encode("utf-8")
        for _ in range(100):
            stem = f"{stamp.strftime('%Y%m%dT%H%M%S_%fZ')}-{os.getpid()}-{next(_CAPTURE_SEQ):06d}"
            wav_name, json_name = f"{stem}.wav", f"{stem}.json"
            try:
                _write_private(dir_fd, wav_name, buf.getvalue())
                try:
                    _write_private(dir_fd, json_name, payload)
                except BaseException:
                    try:
                        os.unlink(wav_name, dir_fd=dir_fd)
                    except OSError:
                        pass
                    raise
                break
            except FileExistsError:
                continue
        else:
            return
        stems = sorted(
            name[:-5] for name in os.listdir(dir_fd)
            if name.endswith(".json") and _CAPTURE_NAME.fullmatch(name[:-5])
        )
        for old in stems[:-CAPTURE_LIMIT]:
            for ext in (".wav", ".json"):
                try:
                    os.unlink(f"{old}{ext}", dir_fd=dir_fd)
                except FileNotFoundError:
                    pass
        return stem
    except OSError:
        return
    finally:
        os.close(dir_fd)


def annotate_capture(stem, **extra):
    """Add fields to a saved capture. The recognizer's own text stays in "text"."""
    if not _CAPTURE_NAME.fullmatch(stem):
        return
    dir_fd = capture_dir()
    if dir_fd is None:
        return
    name, staging = f"{stem}.json", f".{stem}.partial"
    try:
        with os.fdopen(os.open(name, os.O_RDONLY | os.O_NOFOLLOW, dir_fd=dir_fd), "rb") as src:
            meta = json.load(src)
        _write_private(dir_fd, staging, json.dumps(meta | extra, ensure_ascii=False, indent=2).encode("utf-8"))
        os.replace(staging, name, src_dir_fd=dir_fd, dst_dir_fd=dir_fd)
    except (OSError, ValueError, TypeError):
        try:
            os.unlink(staging, dir_fd=dir_fd)
        except OSError:
            pass
    finally:
        os.close(dir_fd)


# Whisper's own failure threshold. A lower score survives only when every
# fallback temperature failed, so the text is a random sample.
MIN_LOGPROB = -1.0
# Whisper's other one: such text repeats itself.
MAX_COMPRESSION = 2.4
# Fewer voiced 20 ms frames than this is a very short sound (under 240 ms).
SHORT_VOICED = 12
# Under half a second that never gets this loud is a faint tone, not a reply.
# The microphone marks a frame as voiced above 0.018. Measured room noise peaked at
# 0.054 and the quietest real reply at 0.084.
FAINT_VOICED = 25
FAINT_PEAK = 0.06


def faint(pcm, voiced):
    """Whether a short sound stays below FAINT_PEAK in every 20 ms frame."""
    if voiced >= FAINT_VOICED:
        return False
    energies, limit = _energies(pcm), 320 * (FAINT_PEAK * 32768) ** 2
    return bool(energies) and all(energy < limit for energy in energies)


# The level above which the microphone marks a 20 ms frame as voiced.
VOICED_LEVEL = 0.018
# Clicks and taps stay loud for 40-80 ms, sometimes several in a row. The
# shortest real reply, "はい", lasted 140 ms, so the line favors speech.
STEADY_FRAMES = 5


def _energies(pcm):
    samples = array("h", pcm[:len(pcm) // 640 * 640])
    return [sum(x * x for x in samples[i:i + 320]) for i in range(0, len(samples), 320)]


def click(pcm, voiced):
    """Whether a very short sound never stays voiced for STEADY_FRAMES in a row."""
    energies = _energies(pcm)
    if voiced >= SHORT_VOICED or not energies:
        return False
    limit, run = 320 * (VOICED_LEVEL * 32768) ** 2, 0
    for energy in energies:
        run = run + 1 if energy > limit else 0
        if run >= STEADY_FRAMES:
            return False
    return True


def decoded(segments):
    """Normalize MLX dicts and faster-whisper objects, which may be a generator."""
    names = ("text", "no_speech_prob", "avg_logprob", "compression_ratio", "temperature")
    return [{name: segment.get(name) if isinstance(segment, dict) else getattr(segment, name, None)
             for name in names} for segment in segments]


# Short breaths can be transcribed as just one of these words.
BREATH_WORDS = frozenset({"ふ", "ふっ"})


def breath(text):
    """Whether the whole text, ignoring punctuation and spaces, is a short breath."""
    normalized = unicodedata.normalize("NFC", text)
    stripped = "".join(c for c in normalized if not c.isspace() and unicodedata.category(c)[0] not in ("P", "Z"))
    return stripped in BREATH_WORDS


def transcript(segments, voiced):
    """Return the text to keep and the reasons for anything dropped."""
    parts, dropped = [], []
    for segment in segments:
        silence, logprob = segment["no_speech_prob"], segment["avg_logprob"]
        # The turbo models report almost zero here, even for noise.
        if silence is not None and silence >= (0.55 if voiced < SHORT_VOICED else 0.8):
            dropped.append("no_speech")
        elif logprob is not None and logprob < MIN_LOGPROB:
            dropped.append("low_confidence")
        else:
            parts.append(segment["text"])
    text = "".join(parts).strip()
    # Nobody speaks 50 characters a second. "はい" in 3 frames stays, while a
    # sentence from a click goes, without a list of banned phrases.
    if voiced < SHORT_VOICED and sum(map(str.isalnum, text)) > voiced:
        dropped.append("too_fast")
        text = ""
    elif breath(text):
        dropped.append("breath")
        text = ""
    return text, dropped


# Language detection is unreliable under one second of voice. Short Japanese
# replies scored 0.24-0.60 for a wrong language. Clear short English scored
# 0.77 or more, and noisy English that a retry would spoil scored 0.65-0.69.
BRIEF_VOICED = 50
SURE_LANGUAGE = 0.6
# Below this the detected language is a guess (CUDA heard "ありがとう" as Tamil
# at 0.24), so a near tie goes to the recent language.
GUESSED_LANGUAGE = 0.3
NEAR_TIE = 0.1


def confidence(segments):
    """The weakest segment score, or -inf when nothing was decoded."""
    return min((float("-inf") if segment["avg_logprob"] is None else segment["avg_logprob"]
                for segment in segments), default=float("-inf"))


# Below this a sentence set to one language may be in the other. Measured English
# scored -0.68 or more, and Japanese forced into English -0.91 or less. A second
# listen in the other language has to reach it too, or its words are wrong.
UNSURE = -0.8
# Most accented English scored 0.59 or more here. Some scored 0.16-0.45 and stays as
# heard, because Japanese heard as a sentence reached 0.24. Japanese clips with almost
# no words reached 0.59 and noise 0.8, so the words heard in English have to pass as well.
LIKELY_ENGLISH = 0.5
# English heard as Japanese is katakana with at most a few hiragana (0.15 measured).
# Japanese made of kanji or loanwords can be as low, so the sound decides.
FEW_HIRAGANA = 0.2


def japanese_share(text):
    letters = [c for c in text if c.isalnum()]
    return sum("\u3040" <= c <= "\u30ff" or "\u3400" <= c <= "\u9fff" for c in letters) / max(1, len(letters))


def other_language(language, text, voiced, score=None):
    """The other language when a sentence may be in it, or None. Costs no listening."""
    if voiced < BRIEF_VOICED:
        return None
    if language == "en" and score is not None and score < UNSURE:
        return "ja"
    letters = [c for c in text if c.isalnum()]
    if language == "ja" and sum("\u3040" <= c <= "\u309f" for c in letters) <= FEW_HIRAGANA * len(letters):
        return "en"
    return None


def use_kanaria(profile, model_choice, language):
    return language == "ja" and model_choice != "whisper"


def validated_kanaria():
    _, revision, required = MANIFEST[KANARIA]
    target = ROOT / KANARIA
    validate(target, revision, required)
    return target


def kanaria_recognizer():
    import sherpa_onnx

    target = validated_kanaria()
    recognizer = sherpa_onnx.OfflineRecognizer.from_transducer(
        encoder=str(target / "encoder.q8.onnx"),
        decoder=str(target / "decoder.onnx"),
        joiner=str(target / "joiner.onnx"),
        tokens=str(target / "tokens.txt"),
        num_threads=min(4, os.cpu_count() or 1),
        sample_rate=16000,
        feature_dim=80,
        dither=0.0,
        decoding_method="greedy_search",
        provider="cpu",
        model_type="transducer",
    )

    def recognize_ja(samples):
        stream = recognizer.create_stream()
        stream.accept_waveform(16000, samples)
        recognizer.decode_stream(stream)
        return stream.result.text.strip()

    return recognize_ja


def kanaria_helper():
    import atexit

    folder = setup.environment(ROOT, KANARIA)
    if not setup.installed(folder, KANARIA) or not os.path.lexists(ROOT / KANARIA):
        raise setup.UnsafeEnvironment("Kanaria environment or model not installed")
    # The child validates the model files once before loading them.
    python, env = setup.runtime(folder, KANARIA)
    proc = subprocess.Popen(
        [python, "-B", "-s", str(Path(__file__).resolve()), "kanaria-worker"],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env,
    )

    def close():
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()

    atexit.register(close)

    def recognize_pcm(pcm):
        if proc.poll() is not None:
            raise RuntimeError("Kanaria worker exited")
        proc.stdin.write(f"{len(pcm)}\n".encode("ascii"))
        proc.stdin.write(pcm)
        proc.stdin.flush()
        line = proc.stdout.readline()
        if not line:
            raise RuntimeError("Kanaria worker closed")
        event = json.loads(line)
        if "error" in event:
            raise RuntimeError(event["error"])
        return event.get("text", "")

    recognize_pcm.close = close
    return recognize_pcm


def recognizer(profile, model_choice="auto"):
    import gc
    import numpy as np

    if profile == "MLX":
        import mlx_whisper

        def load():
            import mlx.core as mx
            from mlx_whisper.transcribe import ModelHolder
            if ModelHolder.model is None:
                ModelHolder.get_model(str(ROOT / profile), mx.float16)
                mx.eval(ModelHolder.model.parameters())

        def unload():
            import mlx.core as mx
            from mlx_whisper.transcribe import ModelHolder
            ModelHolder.model = None
            ModelHolder.model_path = None
            gc.collect()
            mx.clear_cache()

        def identify(samples):
            import mlx.core as mx
            from mlx_whisper.audio import N_FRAMES, N_SAMPLES, log_mel_spectrogram, pad_or_trim
            from mlx_whisper.transcribe import ModelHolder
            load()
            whisper = ModelHolder.model
            mel = log_mel_spectrogram(samples, n_mels=whisper.dims.n_mels, padding=N_SAMPLES)
            _, scores = whisper.detect_language(pad_or_trim(mel, N_FRAMES, axis=-2).astype(mx.float16))
            language = max(scores, key=scores.get)
            return language, scores[language]

        def recognize(samples, options, score=False):
            probability = None
            if score:
                # transcribe() hides the probability. Passing the language on
                # skips its own detection, so this adds no encoder pass.
                language, probability = identify(samples)
                options = dict(options, language=language)
            result = mlx_whisper.transcribe(samples, path_or_hf_repo=str(ROOT / profile), **options)
            return result["segments"], result["language"], probability
    else:
        from faster_whisper import WhisperModel
        gpu = profile == "CUDA"
        holder = [None]

        def load():
            if holder[0] is None:
                holder[0] = WhisperModel(str(ROOT / profile), device="cuda" if gpu else "cpu",
                                         compute_type="int8_float16" if gpu else "int8", local_files_only=True)

        def unload():
            holder[0] = None
            gc.collect()

        def identify(samples):
            load()
            return holder[0].detect_language(samples)[:2]

        def recognize(samples, options, score=False):
            load()
            segments, info = holder[0].transcribe(samples, beam_size=1, vad_filter=True,
                                                  vad_parameters={"min_speech_duration_ms": 60}, **options)
            return segments, info.language, info.language_probability

    kanaria = None
    # Language of the last long Auto turn in this session.
    recent = None

    def listen_again(text, samples, language, voiced):
        """Let Whisper check a sentence where Kanaria may have misheard an acronym."""
        # Whisper small on a CPU is too slow and was not measured for this.
        if profile == "CPU-Light":
            return text, {}
        try:
            terms = voice_terms.load()
            words = voice_terms.suspicious(text, terms)
            if not words:
                return text, {}
            started = time.monotonic()
            # One greedy pass, without the retries that could delay the reply.
            found = recognize(samples, dict(recognition_options(language, voiced), temperature=0.0))[0]
            heard, _ = transcript(decoded(found), voiced)
            result = voice_terms.confirm(text, heard, terms)
        except Exception as error:
            print(f"voice: the second listen failed: {type(error).__name__}", file=sys.stderr)
            return text, {}
        return result, {"recheck": {"words": words, "heard": heard, "used": result != text,
                                    "seconds": round(time.monotonic() - started, 3)}}

    def try_other(samples, language, text, voiced, score=None):
        """Listen once more when a sentence is probably not in the chosen language.

        Return the better text or None, and what the capture should record.
        """
        other = other_language(language, text, voiced, score)
        # Whisper on a CPU is slow. There, only words that would be lost are worth the wait.
        if other is None or (text and profile == "CPU-Light"):
            return None, {}
        started = time.monotonic()
        try:
            detected, probability = identify(samples)
            # Whisper often takes unclear Japanese for a third language, but noise for English.
            if detected == language or other == "en" and (detected != "en" or probability < LIKELY_ENGLISH):
                return None, {}
            # One greedy pass bounds the added delay.
            segments = decoded(recognize(
                samples, dict(recognition_options(other, voiced), temperature=0.0))[0])
            found, _ = transcript(segments, voiced)
            # A name or a loanword is not a sentence in English.
            fits = japanese_share(found) >= 0.5 if other == "ja" else len(found.split()) >= 3
            repeats = any((segment["compression_ratio"] or 0) > MAX_COMPRESSION for segment in segments)
            used = bool(found) and fits and not repeats and confidence(segments) >= UNSURE
        except Exception as error:
            print(f"voice: the other language failed: {type(error).__name__}", file=sys.stderr)
            return None, {}
        return found if used else None, {"other_language": {
            "language": other, "detected": detected, "probability": probability, "used": used,
            "score": confidence(segments), "seconds": round(time.monotonic() - started, 3)}}

    def transcribe(pcm, language, voiced):
        nonlocal kanaria, recent
        transcribe.capture, transcribe.note = None, {}
        samples = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768
        noise = "click" if click(pcm, voiced) else "faint" if faint(pcm, voiced) else None
        if use_kanaria(profile, model_choice, language) and kanaria is not False:
            if not samples.any():
                return ""
            if noise:
                # Kanaria turns noise into words such as "うん".
                transcribe.capture = _save_capture(
                    pcm, language, voiced, {"language": "ja", "initial_prompt": None},
                    "", engine="kanaria", profile=profile, dropped=[noise])
                return ""
            try:
                if kanaria is None:
                    kanaria = kanaria_helper()
                text = kanaria(pcm)
            except Exception:
                # Missing, corrupt or failing Kanaria falls back to the profile's Whisper model.
                kanaria = False
            else:
                if breath(text):
                    # "text" in a capture stays what Kanaria wrote.
                    transcribe.capture = _save_capture(
                        pcm, language, voiced, {"language": "ja", "initial_prompt": None},
                        text, engine="kanaria", profile=profile, corrected_text="", dropped=["breath"])
                    return ""
                result, extra = try_other(samples, language, text, voiced)
                if result is None:
                    result, checked = listen_again(text, samples, language, voiced)
                    result = voice_terms.spelled(voice_terms.digits(result))
                    extra |= checked
                else:
                    transcribe.note = {"sounds": "en"}
                if result != text:
                    # "text" in a capture stays what Kanaria wrote.
                    extra["corrected_text"] = result
                transcribe.capture = _save_capture(
                    pcm, language, voiced, {"language": "ja", "initial_prompt": None},
                    text, engine="kanaria", profile=profile, **extra)
                return result
        options = recognition_options(language, voiced)
        extra = {}
        if noise:
            # Skip decoding too: retries on noise would delay the next real turn.
            segments, text, dropped = [], "", [noise]
        else:
            brief = voiced < BRIEF_VOICED
            score = language == "auto" and brief and recent is not None
            # With a chosen language, look at the first pass before Whisper's
            # retries. They take seconds and cannot help words in another one.
            first = language != "auto" and not brief
            found, detected, probability = recognize(
                samples, dict(options, temperature=0.0) if first else options, score)
            segments = decoded(found)
            text, dropped = transcript(segments, voiced)
            if language == "auto":
                extra = {"detected_language": detected, "language_probability": probability}
                if score and text and detected != recent and probability < SURE_LANGUAGE:
                    # Let the audio decide: the recent language has to fit
                    # better, or about as well as a mere guess. One greedy pass bounds the added delay.
                    retry = decoded(recognize(samples, dict(options, language=recent, temperature=0.0))[0])
                    retry_text, retry_dropped = transcript(retry, voiced)
                    margin = NEAR_TIE if probability < GUESSED_LANGUAGE else 0.0
                    use_retry = bool(retry_text) and confidence(retry) + margin > confidence(segments)
                    extra["retry"] = {"language": recent, "used": use_retry, "segments": segments if use_retry else retry}
                    if use_retry:
                        segments, text, dropped = retry, retry_text, retry_dropped
                elif not brief and text:
                    recent = detected
            elif "breath" not in dropped:
                failed = confidence(segments) < MIN_LOGPROB or any(
                    (segment["compression_ratio"] or 0) > MAX_COMPRESSION for segment in segments)
                found, extra = try_other(samples, language, text, voiced,
                                         float("-inf") if failed else confidence(segments))
                if found is None and first and failed and segments:
                    segments = decoded(recognize(samples, options)[0])
                    text, dropped = transcript(segments, voiced)
                if found is not None:
                    text, dropped = found, []
                    transcribe.note = {"sounds": "en" if language == "ja" else "ja"}
                elif language == "en" and not brief and japanese_share(text) >= 0.5:
                    transcribe.note = {"sounds": "ja"}  # Whisper wrote the Japanese anyway.
            if not text and not brief and "low_confidence" in dropped and "breath" not in dropped:
                transcribe.note = {"unheard": True}
        transcribe.capture = _save_capture(
            pcm, language, voiced, options, text, engine="whisper", profile=profile,
            dropped=dropped, segments=segments, **extra)
        return text

    def start_session():
        # The gateway sends "warm" once per session, also to a reused worker.
        nonlocal recent
        recent = None
        load()

    def select(choice):
        nonlocal model_choice
        model_choice = choice

    def unload_all():
        nonlocal kanaria, recent
        recent = None
        if callable(getattr(kanaria, "close", None)):
            kanaria.close()
        kanaria = None
        unload()

    transcribe.select = select
    transcribe.load = start_session
    transcribe.unload = unload_all
    return transcribe


def details(profile, model_choice="auto"):
    repo, revision, required = MANIFEST[profile]
    data = {
        "profile": profile, "repo": repo, "revision": revision,
        "english": setup.PACKAGES["Phonon"],
        "english_env": "~/.cache/orrery/voice/" + setup.environment(ROOT, "Phonon").name,
        "legacy": voice_tts.legacy_paths(ROOT),
        "node": "~/.cache/orrery/voice/" + voice_tts.NODE,
        "speech": voice_tts.details(), "runtime": "~/.cache/orrery/voice/" + voice_tts.BIN,
        "size": sum(size for size, _ in required.values()),
        "license": "Whisper MIT · conversion unspecified" if profile == "MLX" else "MIT",
        "packages": setup.PACKAGES[profile], "download": setup.DOWNLOAD[profile],
        "model": "~/.cache/orrery/voice/" + profile,
        "venv": "~/.cache/orrery/voice/" + setup.environment(ROOT, profile).name,
    }
    if use_kanaria(profile, model_choice, "ja"):
        ja_repo, ja_revision, ja_required = MANIFEST[KANARIA]
        data["japanese"] = {
            "repo": ja_repo, "revision": ja_revision,
            "size": sum(size for size, _ in ja_required.values()),
            "license": KANARIA_LICENSE,
            "model": "~/.cache/orrery/voice/" + KANARIA,
            "packages": setup.PACKAGES[KANARIA],
            "venv": "~/.cache/orrery/voice/" + setup.environment(ROOT, KANARIA).name,
        }
    return data


def emit(**data):
    print(json.dumps(data), flush=True)


class InstallTimeout(TimeoutError):
    """Raised when the CLI installation deadline expires."""


def provision(profile, interactive, model_choice="auto", *, remote=False, language="auto"):
    folder = setup.environment(ROOT, profile)
    want_ja_env = model_choice == "kanaria" or (
        model_choice == "auto" and (language == "ja" or not interactive)
    )
    ja_folder = setup.environment(ROOT, KANARIA) if want_ja_env else None
    declined = ROOT / ".kanaria-declined"

    def progress(message):
        if interactive:
            emit(progress=message)
        else:
            print(message, flush=True)

    if interactive:
        emit(details=details(profile, model_choice))
    progress("Checking voice setup")
    ja_present = True
    ja_installed = True
    ja_invalid = False
    with installation_lock():
        present = os.path.lexists(ROOT / profile)
        if present:
            model(profile)
        installed = setup.installed(folder, profile)
        if want_ja_env:
            try:
                ja_present = os.path.lexists(ROOT / KANARIA)
                if ja_present:
                    validated_kanaria()
                ja_installed = setup.installed(ja_folder, KANARIA)
            except InstallTimeout:
                raise
            except Exception as exc:
                if not interactive and model_choice == "kanaria":
                    raise
                ja_invalid = True
                progress(f"Japanese model unavailable ({type(exc).__name__}) · using Whisper")

    def ensure_kanaria():
        if ja_invalid:
            return
        try:
            if not setup.installed(ja_folder, KANARIA):
                progress("Preparing Japanese voice setup")
                setup.build(ja_folder, KANARIA, progress)
            if not os.path.lexists(ROOT / KANARIA):
                progress("Downloading and verifying Japanese model")
            model(KANARIA)
            declined.unlink(missing_ok=True)
        except InstallTimeout:
            raise
        except Exception as exc:
            if not interactive and model_choice == "kanaria":
                raise
            progress(f"Japanese model unavailable ({type(exc).__name__}) · using Whisper")

    skip_ja = interactive and model_choice == "auto" and os.path.lexists(declined)
    need_main = not present or not installed
    need_ja = (want_ja_env and not remote and not ja_invalid and not skip_ja
               and (not ja_present or not ja_installed))
    if need_main or need_ja:
        if interactive:
            optional_only = not need_main and need_ja
            if need_main and need_ja:
                estimate = f"{setup.DOWNLOAD[profile]} + {setup.DOWNLOAD[KANARIA]}"
            elif need_ja:
                estimate = setup.DOWNLOAD[KANARIA]
            else:
                estimate = setup.DOWNLOAD[profile]
            if optional_only:
                emit(install=estimate, optional=True)
            else:
                emit(install=estimate)
            reply = sys.stdin.buffer.readline()
            if reply == b"skip\n" and optional_only:
                if model_choice == "auto":
                    try:
                        with installation_lock():
                            with checked_file(declined, create=True):
                                pass
                    except (OSError, UnsafeCache):
                        pass
                progress("Japanese model skipped · using Whisper")
                return True
            if reply != b"install\n":
                return False
        progress("Preparing voice setup")
        with installation_lock():
            if not installed and not setup.installed(folder, profile):
                setup.build(folder, profile, progress)
            if not present:
                progress("Downloading and verifying model")
                model(profile)
            if want_ja_env and not skip_ja:
                ensure_kanaria()
    elif not interactive and want_ja_env:
        with installation_lock():
            ensure_kanaria()
    return True


def launch(profile, model_choice="auto", *, remote=False, language="auto"):
    try:
        prepared = provision(profile, True, model_choice, remote=remote, language=language)
    except setup.AcceleratorLoadError:
        emit(restart_cpu=True)
        return
    if not prepared:
        return
    python, env = setup.runtime(setup.environment(ROOT, profile), profile)
    emit(loading=profile)
    # Only setup diagnostics belong in the backend log. The recognizer handles private audio.
    with open(os.devnull, "wb") as sink:
        os.dup2(sink.fileno(), 2)
    args = [python, "-B", "-s", str(Path(__file__).resolve()), "worker", "--profile", profile]
    if model_choice != "auto":
        args.extend(["--model", model_choice])
    os.execve(python, args, env)


def _verified_snapshot(profile):
    _, _, required = MANIFEST[profile]
    target = ROOT / profile
    check_entry(target.lstat(), directory=True)
    if set(os.listdir(target)) != set(required) | {".revision"}:
        raise UnsafeCache("Unexpected model contents")
    model_meta = []
    for name in (".revision", *sorted(required)):
        info = (target / name).lstat()
        check_entry(info)
        model_meta.append((name, info.st_dev, info.st_ino, info.st_ctime_ns, info.st_mtime_ns, info.st_size))
    folder = setup.environment(ROOT, profile)
    setup.private(folder)
    env_meta = setup.tree_hash(folder, metadata_only=True)
    return tuple(model_meta), env_meta


def _handle_turn(line, transcribe):
    generation, length, language, voiced = line.decode("ascii").split()
    pcm = sys.stdin.buffer.read(int(length))
    text = transcribe(pcm, language, int(voiced))
    capture = getattr(transcribe, "capture", None)
    emit(generation=int(generation), text=text, **({"capture": capture} if capture else {}),
         **getattr(transcribe, "note", {}))


def worker(profile, model_choice="auto"):
    try:
        try:
            snapshot = _verified_snapshot(profile)
        except OSError as exc:
            raise UnsafeCache("Unreadable voice cache") from exc
        verified = False
        transcribe = recognizer(profile, model_choice)
        emit(ready=profile, standby=True)
        while line := sys.stdin.buffer.readline():
            if line in WARM_COMMANDS:
                # Every session states its model, so a reused worker cannot keep the last one.
                transcribe.select(WARM_COMMANDS[line])
                try:
                    current = _verified_snapshot(profile)
                except (OSError, UnsafeCache):
                    current = None
                if current != snapshot:
                    emit(stale=profile)
                    break
                transcribe.load()
                verified = True
                emit(warmed=profile)
                continue
            if line == b"unload\n":
                transcribe.unload()
                verified = False
                emit(unloaded=profile)
                continue
            if line == b"quit\n":
                break
            if not verified:
                try:
                    current = _verified_snapshot(profile)
                except (OSError, UnsafeCache):
                    current = None
                if current != snapshot:
                    emit(stale=profile)
                    break
                verified = True
            _handle_turn(line, transcribe)
    except UnsafeCache:
        raise
    except Exception:
        if profile == "CPU-Light":
            raise
        # A fresh session discards all queued PCM, including the failed turn.
        emit(restart_cpu=True)


def kanaria_worker():
    import numpy as np

    transcribe_ja = kanaria_recognizer()
    while line := sys.stdin.buffer.readline():
        pcm = sys.stdin.buffer.read(int(line.decode("ascii").strip()))
        samples = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768
        emit(text="" if not samples.any() else transcribe_ja(samples))


def install_timeout(*_):
    raise InstallTimeout("Voice installation exceeded 30 minutes")


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["install", "launch", "worker", "kanaria-worker"])
    parser.add_argument("--profile", choices=PROFILES)
    parser.add_argument("--model", choices=MODEL_CHOICES, default="auto")
    parser.add_argument("--language", choices=("auto", "ja", "en"), default="auto")
    parser.add_argument("--remote", action="store_true")
    args = parser.parse_args(argv)
    profile = args.profile or detect()
    old = os.umask(0o077)
    try:
        if args.action == "install":
            previous = signal.signal(signal.SIGALRM, install_timeout)
            signal.alarm(1800)
            try:
                provision(profile, False, args.model, language=args.language)
            finally:
                signal.alarm(0)
                signal.signal(signal.SIGALRM, previous)
            print(ROOT / profile)
        elif args.action == "launch":
            launch(profile, args.model, remote=args.remote, language=args.language)
        elif args.action == "kanaria-worker":
            kanaria_worker()
        else:
            worker(profile, args.model)
    except Exception as exc:
        if args.action == "install":
            raise
        message = "Voice setup failed · Check storage and network, then retry"
        if isinstance(exc, UnsafeCache):
            message = f"Voice cache verification failed · {exc}"
        if args.action == "launch":
            print(f"[orrery voice setup] {profile} {type(exc).__name__}: {exc}", file=sys.stderr, flush=True)
            if isinstance(exc, subprocess.CalledProcessError):
                stage = "package installation" if "install" in exc.cmd else (
                    "environment creation" if "venv" in exc.cmd else "Python startup check")
                message = f"Voice {stage} failed (exit {exc.returncode})"
                if exc.output:
                    detail = exc.output.decode(errors="replace").strip()
                    print(detail, file=sys.stderr, flush=True)
                    if "ensurepip" in detail:
                        message += " · Install uv or Python venv with ensurepip"
        emit(error=message)
    finally:
        os.umask(old)


if __name__ == "__main__":
    main()
