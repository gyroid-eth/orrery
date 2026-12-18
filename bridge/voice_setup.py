"""Provision the optional recognizer outside the cockpit Python environment."""
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys

WSL_LIB = Path("/usr/lib/wsl/lib")
NUMPY = "numpy==2.2.6" if sys.version_info < (3, 14) else "numpy==2.3.5"
PACKAGES = {
    "MLX": ("mlx-whisper==0.4.3", NUMPY),
    "CPU-Light": ("faster-whisper==1.2.1", NUMPY),
}
PACKAGES["CUDA"] = PACKAGES["CPU-Light"] + (
    "nvidia-cublas-cu12==12.9.3.13", "nvidia-cudnn-cu12==9.29.0.40")
DOWNLOAD = {"MLX": "2.5 GB", "CPU-Light": "800 MB", "CUDA": "4 GB"}


class UnsafeEnvironment(ValueError):
    pass


def private(path):
    info = path.lstat()
    if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid()
            or stat.S_IMODE(info.st_mode) != 0o700):
        raise UnsafeEnvironment("Expected a private voice directory")


def owned(path, directory=False):
    info = path.lstat()
    kind = stat.S_ISDIR if directory else stat.S_ISREG
    if not kind(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o022:
        raise UnsafeEnvironment("Invalid voice environment entry")


def environment(root, profile):
    return root / f"venv-{profile}-{sys.version_info.major}.{sys.version_info.minor}"


def runtime(folder, profile):
    private(folder)
    owned(folder / "bin", True)
    owned(folder / "pyvenv.cfg")
    python = folder / "bin" / "python"
    owned(python)
    env = os.environ.copy()
    for key in ("VIRTUAL_ENV", "PYTHONHOME", "PYTHONPATH", "__PYVENV_LAUNCHER__"):
        env.pop(key, None)
    env["PYTHONNOUSERSITE"] = "1"
    if profile == "CUDA":
        libs = []
        version = f"python{sys.version_info.major}.{sys.version_info.minor}"
        base = folder
        for part in ("lib", version, "site-packages", "nvidia"):
            base /= part
            owned(base, True)
        for path in sorted(base.glob("*/lib")):
            owned(path.parent, True)
            owned(path, True)
            libs.append(str(path))
        if WSL_LIB.is_dir():
            libs.append(str(WSL_LIB))
        if env.get("LD_LIBRARY_PATH"):
            libs.append(env["LD_LIBRARY_PATH"])
        env["LD_LIBRARY_PATH"] = os.pathsep.join(libs)
    return str(python), env


def probe(folder, profile):
    python, env = runtime(folder, profile)
    imports = "import numpy, " + ("mlx_whisper" if profile == "MLX" else "faster_whisper")
    if profile == "CUDA":
        imports += "; import ctypes; ctypes.CDLL('libcublas.so.12'); ctypes.CDLL('libcudnn.so.9')"
    return subprocess.run([python, "-I", "-c", imports], env=env, stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL, timeout=90).returncode == 0


def fingerprint(profile):
    return json.dumps(PACKAGES[profile]).encode()


def installed(folder, profile):
    if not os.path.lexists(folder):
        return False
    private(folder)
    marker = folder / ".packages"
    owned(marker)
    if marker.read_bytes() != fingerprint(profile):
        return False
    return probe(folder, profile)


def build(folder, profile, progress):
    # Caller holds the shared install lock. Rebuild only our own partial tree.
    partial = folder.with_suffix(folder.suffix + ".partial")
    if os.path.lexists(partial):
        private(partial)
        shutil.rmtree(partial)
    partial.mkdir(mode=0o700)
    python = partial / "bin" / "python"
    uv = shutil.which("uv")
    base = sys._base_executable
    packages = PACKAGES[profile]
    if uv:
        create = [uv, "venv", "--no-project", "--no-python-downloads", "--python", base, str(partial)]
        install = [uv, "pip", "install", "--python", str(python), "--link-mode", "copy"]
    else:
        create = [base, "-I", "-m", "venv", "--copies", str(partial)]
        install = [str(python), "-I", "-m", "pip", "--isolated", "install"]
    try:
        progress("Creating private environment")
        subprocess.run(create, check=True, stdout=subprocess.DEVNULL)
        private(partial)
        # uv creates a link to the chosen base interpreter. Only copy a known base.
        if python.is_symlink():
            if not python.samefile(base):
                raise UnsafeEnvironment("Unexpected interpreter")
            python.unlink()
            shutil.copy2(base, python)
        owned(python)
        progress("Installing speech packages")
        subprocess.run([*install, "--only-binary", ":all:", *packages],
                       check=True, stdout=subprocess.DEVNULL)
        if not probe(partial, profile):
            raise RuntimeError("Speech package check failed")
        (partial / ".packages").write_bytes(fingerprint(profile))
        if os.path.lexists(folder):
            private(folder)
            shutil.rmtree(folder)
        partial.rename(folder)
    finally:
        if os.path.lexists(partial):
            private(partial)
            shutil.rmtree(partial)
