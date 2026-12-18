"""Optional offline speech recognizer. Run this file with 'install' to prefetch."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import urllib.request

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
        memory = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=memory.total", "--format=csv,noheader,nounits"],
            timeout=2, stderr=subprocess.DEVNULL)
        if int(memory.splitlines()[0]) >= 4096 and os.environ.get("CUDA_VISIBLE_DEVICES") != "":
            return "CUDA"
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        pass
    return "CPU-Light"


def download(url, path, entry):
    size, expected = entry
    digest = hashlib.sha256() if len(expected) == 64 else hashlib.sha1(f"blob {size}\0".encode())
    with urllib.request.urlopen(url, timeout=45) as src, path.open("xb") as dest:
        while block := src.read(1024 * 1024):
            if dest.tell() + len(block) > size:
                raise ValueError("Unexpected model size")
            digest.update(block)
            dest.write(block)
        if dest.tell() != size or digest.hexdigest() != expected:
            raise ValueError("Model verification failed")


def install(profile):
    import fcntl

    repo, revision, required = MANIFEST[profile]
    target = ROOT / profile
    ROOT.mkdir(parents=True, exist_ok=True)
    with (ROOT / ".install.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if target.is_dir():
            return target
        staging = ROOT / (profile + ".partial")
        if staging.exists():
            shutil.rmtree(staging)
        staging.mkdir()
        try:
            base = "https://huggingface.co/"
            for name in required:
                download(f"{base}{repo}/resolve/{revision}/{name}", staging / name, required[name])
            staging.rename(target)
        finally:
            shutil.rmtree(staging, ignore_errors=True)
    return target


def recognizer(profile):
    import numpy as np

    if profile == "MLX":
        import mlx_whisper
        path = str(install(profile))
        recognize = lambda samples: mlx_whisper.transcribe(samples, path_or_hf_repo=path)["text"]
    else:
        from faster_whisper import WhisperModel
        gpu = profile == "CUDA"
        model = WhisperModel(str(install(profile)), device="cuda" if gpu else "cpu",
                             compute_type="int8_float16" if gpu else "int8", local_files_only=True)
        def recognize(samples):
            segments, _ = model.transcribe(samples, beam_size=1, vad_filter=True)
            return "".join(segment.text for segment in segments)
    return lambda pcm: recognize(np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768).strip()


def worker():
    import sys
    profile = detect()
    while True:
        try:
            print(json.dumps({"loading": profile}), flush=True)
            transcribe = recognizer(profile)
            print(json.dumps({"ready": profile}), flush=True)
            while line := sys.stdin.buffer.readline():
                generation, length = map(int, line.split())
                pcm = sys.stdin.buffer.read(length)
                text = transcribe(pcm)
                print(json.dumps({"generation": generation, "text": text}), flush=True)
            return
        except Exception as exc:
            if profile == "CPU-Light":
                if isinstance(exc, ImportError):
                    reason = "Missing speech dependencies"
                elif isinstance(exc, OSError):
                    reason = "Check model download and storage"
                else:
                    reason = "Could not load or run speech model"
                print(json.dumps({"error": reason + " · Use text"}), flush=True)
                return
            profile = "CPU-Light"
            print('{"fallback":"Accelerator unavailable. Switching to CPU-Light."}', flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["install", "worker"])
    parser.add_argument("--profile", choices=MANIFEST)
    args = parser.parse_args()
    if args.action == "install":
        print(install(args.profile or detect()))
    else:
        worker()
