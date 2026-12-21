"""Optional offline speech recognizer. Run this file with 'install' to prefetch."""
import argparse
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import signal
import tempfile
import subprocess
import sys
import urllib.request

import voice_setup as setup
import voice_tts

ROOT = Path.home() / ".cache" / "orrery" / "voice"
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
        if profile.startswith("chibi-") and name.endswith(".gguf"):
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


def recognition_options(language, voiced):
    return {"language": None if language == "auto" else language,
            "initial_prompt": TECH_TERMS if voiced >= 12 else None}


def transcript(segments, voiced):
    parts = []
    for segment in segments:
        if isinstance(segment, dict):
            text, probability = segment["text"], segment.get("no_speech_prob")
        else:
            text, probability = segment.text, segment.no_speech_prob
        if probability is not None and probability >= (0.55 if voiced < 12 else 0.8):
            continue
        parts.append(text)
    return "".join(parts).strip()


def recognizer(profile):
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

        def recognize(samples, options):
            result = mlx_whisper.transcribe(samples, path_or_hf_repo=str(ROOT / profile), **options)
            return result["segments"]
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

        def recognize(samples, options):
            load()
            segments, _ = holder[0].transcribe(samples, beam_size=1, vad_filter=True,
                                               vad_parameters={"min_speech_duration_ms": 60}, **options)
            return segments

    def transcribe(pcm, language, voiced):
        samples = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768
        return transcript(recognize(samples, recognition_options(language, voiced)), voiced)

    transcribe.load = load
    transcribe.unload = unload
    return transcribe


def details(profile):
    repo, revision, required = MANIFEST[profile]
    return {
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


def emit(**data):
    print(json.dumps(data), flush=True)


def provision(profile, interactive):
    folder = setup.environment(ROOT, profile)

    def progress(message):
        if interactive:
            emit(progress=message)
        else:
            print(message, flush=True)

    if interactive:
        emit(details=details(profile))
    progress("Checking voice setup")
    with installation_lock():
        present = os.path.lexists(ROOT / profile)
        if present:
            model(profile)
        installed = setup.installed(folder, profile)
    if not present or not installed:
        if interactive:
            emit(install=setup.DOWNLOAD[profile])
            if sys.stdin.buffer.readline() != b"install\n":
                return False
        progress("Preparing voice setup")
        with installation_lock():
            if not installed and not setup.installed(folder, profile):
                setup.build(folder, profile, progress)
            if not present:
                progress("Downloading and verifying model")
                model(profile)
    return True


def launch(profile):
    try:
        prepared = provision(profile, True)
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
    os.execve(python, [python, "-B", "-s", str(Path(__file__).resolve()), "worker", "--profile", profile], env)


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
    emit(generation=int(generation), text=transcribe(pcm, language, int(voiced)))


def worker(profile):
    try:
        try:
            snapshot = _verified_snapshot(profile)
        except OSError as exc:
            raise UnsafeCache("Unreadable voice cache") from exc
        verified = False
        transcribe = recognizer(profile)
        emit(ready=profile, standby=True)
        while line := sys.stdin.buffer.readline():
            if line == b"warm\n":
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


def install_timeout(*_):
    raise TimeoutError("Voice installation exceeded 30 minutes")


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["install", "launch", "worker"])
    parser.add_argument("--profile", choices=setup.DOWNLOAD)
    args = parser.parse_args(argv)
    profile = args.profile or detect()
    old = os.umask(0o077)
    try:
        if args.action == "install":
            previous = signal.signal(signal.SIGALRM, install_timeout)
            signal.alarm(1800)
            try:
                provision(profile, False)
            finally:
                signal.alarm(0)
                signal.signal(signal.SIGALRM, previous)
            print(ROOT / profile)
        elif args.action == "launch":
            launch(profile)
        else:
            worker(profile)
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
