"""Optional offline speech recognizer. Run this file with 'install' to prefetch."""
import argparse
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import stat
import subprocess
import sys
import urllib.request

import voice_setup as setup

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


class UnsafeCache(ValueError):
    """Untrusted cache entries must never trigger a fallback or repair."""


def check_entry(info, directory=False):
    expected_type = stat.S_ISDIR if directory else stat.S_ISREG
    if (not expected_type(info.st_mode) or info.st_uid != os.getuid()
            or info.st_mode & 0o022 or (not directory and info.st_nlink != 1)):
        raise UnsafeCache("Unexpected model cache permissions or type")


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
    except (OSError, setup.UnsafeEnvironment) as exc:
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
    staging = ROOT / (profile + ".partial")
    if os.path.lexists(staging):
        check_entry(staging.lstat(), directory=True)
        shutil.rmtree(staging)
    staging.mkdir(mode=0o700)
    try:
        base = f"https://huggingface.co/{repo}/resolve/{revision}/"
        for name, entry in required.items():
            with urllib.request.urlopen(base + name, timeout=45) as src, (staging / name).open("xb") as dest:
                os.fchmod(dest.fileno(), 0o600)
                verify(src, entry, dest)
        with (staging / ".revision").open("xb") as marker:
            os.fchmod(marker.fileno(), 0o600)
            marker.write(revision.encode())
        staging.rename(target)
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    return target


def recognizer(profile):
    import numpy as np

    if profile == "MLX":
        import mlx_whisper
        path = str(ROOT / profile)
        recognize = lambda samples: mlx_whisper.transcribe(samples, path_or_hf_repo=path)["text"]
    else:
        from faster_whisper import WhisperModel
        gpu = profile == "CUDA"
        model = WhisperModel(str(ROOT / profile), device="cuda" if gpu else "cpu",
                             compute_type="int8_float16" if gpu else "int8", local_files_only=True)
        def recognize(samples):
            segments, _ = model.transcribe(samples, beam_size=1, vad_filter=True)
            return "".join(segment.text for segment in segments)
    return lambda pcm: recognize(np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768).strip()


def details(profile):
    repo, revision, required = MANIFEST[profile]
    return {
        "profile": profile, "repo": repo, "revision": revision,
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
    if not provision(profile, True):
        return
    python, env = setup.runtime(setup.environment(ROOT, profile), profile)
    emit(loading=profile)
    os.execve(python, [python, "-s", str(Path(__file__).resolve()), "worker", "--profile", profile], env)


def worker(profile):
    try:
        transcribe = recognizer(profile)
    except Exception:
        if profile == "CPU-Light":
            raise
        emit(fallback="Accelerator unavailable. Switching to CPU-Light.")
        launch("CPU-Light")
        return
    emit(ready=profile)
    while line := sys.stdin.buffer.readline():
        generation, length = map(int, line.split())
        pcm = sys.stdin.buffer.read(length)
        emit(generation=generation, text=transcribe(pcm))


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["install", "launch", "worker"])
    parser.add_argument("--profile", choices=MANIFEST)
    args = parser.parse_args(argv)
    profile = args.profile or detect()
    old = os.umask(0o077)
    try:
        if args.action == "install":
            provision(profile, False)
            print(ROOT / profile)
        elif args.action == "launch":
            launch(profile)
        else:
            worker(profile)
    except (UnsafeCache, setup.UnsafeEnvironment):
        if args.action == "install":
            raise
        emit(error="Voice cache verification failed · Use text")
    except Exception:
        if args.action == "install":
            raise
        emit(error="Voice setup failed · Check storage and network, then retry")
    finally:
        os.umask(old)


if __name__ == "__main__":
    main()
