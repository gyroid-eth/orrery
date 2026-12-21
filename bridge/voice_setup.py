"""Private, versioned voice environments. No package imports on the cached path."""
from email.parser import BytesHeaderParser
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time

PLATFORM = sys.platform + "-" + platform.machine().lower().replace("aarch64", "arm64")
PTTS_WHEELS = {
    "darwin-arm64": (
        "https://files.pythonhosted.org/packages/4e/87/bd532005832a840d128da8e37b9a9bc8aa4601f1e7fac4884254fb370b42/ptts-0.9.0-cp39-abi3-macosx_11_0_arm64.whl"
        "#sha256=44a688dfe9ad897edc86a5fba84c531483a524e36993f352b3221bd256e4f894"),
    "linux-arm64": (
        "https://files.pythonhosted.org/packages/70/2d/e8425e11975a61c00b8684ff1acd9aaebc484aaa8bbda3a83fb0ad7db92d/ptts-0.9.0-cp39-abi3-manylinux2014_aarch64.manylinux_2_17_aarch64.whl"
        "#sha256=98e38a947b3b70cc69b4a735c019994a7b5ae1d5a349c824021c06f7b6326d24"),
    "linux-x86_64": (
        "https://files.pythonhosted.org/packages/cf/1f/5dc6c59b55e55a9682eccf5ea2669b7cd38e8bcc1afb217be4c2cd832d2d/ptts-0.9.0-cp39-abi3-manylinux2014_x86_64.manylinux_2_17_x86_64.whl"
        "#sha256=f6c214d54e3926f6ced0b69cc2eeed6f995f98df8926e3ef08ca735e2c199ec0"),
}

WSL_LIB = Path("/usr/lib/wsl/lib")
BASE = Path(sys._base_executable).resolve()
VERSION = f"{sys.version_info.major}.{sys.version_info.minor}"
NUMPY = "numpy==2.2.6" if sys.version_info < (3, 14) else "numpy==2.3.5"
PACKAGES = {
    "Phonon": ("ptts==0.9.0", NUMPY),
    "MLX": ("mlx-whisper==0.4.3", NUMPY),
    "CPU-Light": ("faster-whisper==1.2.1", NUMPY),
}
PACKAGES["CUDA"] = PACKAGES["CPU-Light"] + (
    "nvidia-cublas-cu12==12.9.3.13", "nvidia-cudnn-cu12==9.29.0.40")
DOWNLOAD = {"MLX": "2.5 GB", "CPU-Light": "800 MB", "CUDA": "4 GB"}


class UnsafeEnvironment(ValueError):
    pass


def check_entry(info, directory=False, *, name=None):
    kind = stat.S_ISDIR if directory else stat.S_ISREG
    if (not kind(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o022
            or (not directory and info.st_nlink != 1)):
        detail = f" {name!r} (mode {stat.S_IMODE(info.st_mode):04o}, links {info.st_nlink})" if name else ""
        raise UnsafeEnvironment("Invalid voice cache entry" + detail)


def owned(path, directory=False):
    check_entry(path.lstat(), directory)


def private(path):
    info = path.lstat()
    check_entry(info, True)
    if stat.S_IMODE(info.st_mode) != 0o700:
        raise UnsafeEnvironment("Expected a private voice directory")


def fingerprint(profile):
    specs = PACKAGES[profile]
    if profile == "Phonon":
        specs += (PTTS_WHEELS.get(PLATFORM),)
    return json.dumps(specs).encode()


def environment(root, profile):
    spec = hashlib.sha256(fingerprint(profile)).hexdigest()[:12]
    return root / f"venv-{profile}-{VERSION}-{spec}"


def clean_env():
    # Positive list: neither package-manager overrides nor loader paths cross over.
    env = {"PATH": os.defpath, "HOME": str(Path.home()), "LC_CTYPE": "UTF-8" if sys.platform == "darwin" else "C.UTF-8"}
    if "CUDA_VISIBLE_DEVICES" in os.environ:
        env["CUDA_VISIBLE_DEVICES"] = os.environ["CUDA_VISIBLE_DEVICES"]
    return env


def runtime(folder, profile):
    private(folder)
    owned(folder / "bin", True)
    owned(folder / "pyvenv.cfg")
    python = folder / "bin" / "python"
    owned(python)
    env = clean_env()
    if profile == "CUDA":
        base = folder
        for part in ("lib", "python" + VERSION, "site-packages", "nvidia"):
            base /= part
            owned(base, True)
        libs = []
        for path in sorted(base.glob("*/lib")):
            owned(path.parent, True)
            owned(path, True)
            libs.append(str(path))
        if WSL_LIB.is_dir() and WSL_LIB.resolve() == WSL_LIB and not WSL_LIB.stat().st_mode & 0o022:
            libs.append(str(WSL_LIB))
        if not libs or any(os.pathsep in path for path in libs):
            raise UnsafeEnvironment("Invalid CUDA library path")
        env["LD_LIBRARY_PATH"] = os.pathsep.join(libs)
    return str(python), env


def digest(path):
    result = hashlib.sha256()
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW), "rb") as src:
        while block := src.read(1024 * 1024):
            result.update(block)
    return result.digest()


def tree_hash(folder, *, metadata_only=False):
    # Only the two standard interpreter aliases and lib64 may be links.
    result = hashlib.sha256()
    aliases = {"lib64": "lib", "bin/python3": "python", "bin/python" + VERSION: "python"}
    def visit(directory):
        for path in sorted(directory.iterdir()):
            name = path.relative_to(folder).as_posix()
            if name == ".packages":
                continue
            result.update(os.fsencode(name) + b"\0")
            info = path.lstat()
            if stat.S_ISLNK(info.st_mode) and os.readlink(path) == aliases.get(name):
                continue
            directory_entry = stat.S_ISDIR(info.st_mode)
            check_entry(info, directory_entry, name=name)
            if directory_entry:
                visit(path)
            else:
                if metadata_only:
                    result.update(str((info.st_dev, info.st_ino, info.st_ctime_ns, info.st_size)).encode())
                else:
                    result.update(digest(path))
    visit(folder)
    return result.digest()


def static_check(folder, profile):
    private(folder)
    tree = tree_hash(folder)
    python = folder / "bin" / "python"
    if digest(python) != digest(BASE):
        raise UnsafeEnvironment("Unexpected voice interpreter")
    config = {}
    for line in (folder / "pyvenv.cfg").read_text().splitlines():
        key, sep, value = line.partition("=")
        key = key.strip().lower()
        if not sep or key in config:
            raise UnsafeEnvironment("Invalid virtual environment configuration")
        config[key] = value.strip()
    home = Path(config.get("home", ""))
    # Homebrew's bin directory links into the Python framework.
    executable = home / BASE.name
    if (not home.is_absolute() or not executable.is_file() or not executable.samefile(BASE)
            or config.get("include-system-site-packages") != "false"):
        raise UnsafeEnvironment("Invalid virtual environment base")
    site = folder / "lib" / ("python" + VERSION) / "site-packages"
    versions = {}
    for metadata in site.glob("*.dist-info/METADATA"):
        with metadata.open("rb") as src:
            fields = BytesHeaderParser().parse(src)
        name = re.sub(r"[-_.]+", "-", fields.get("Name", "").lower())
        if not name or name in versions:
            raise UnsafeEnvironment("Ambiguous package metadata")
        versions[name] = fields.get("Version")
    for spec in PACKAGES[profile]:
        name, version = spec.split("==")
        if versions.get(name) != version:
            raise UnsafeEnvironment("Unexpected package version")
        module = site / name.replace("-", "_")
        if name.startswith("nvidia-"):
            module = site / "nvidia" / name.split("-")[1] / "lib"
            if not any(module.glob("*.so*")):
                raise UnsafeEnvironment("Missing GPU library")
        else:
            owned(module / "__init__.py")
        owned(module, True)
    return fingerprint(profile) + tree


RACY_NS = 1_000_000_000


def entry_stat(info):
    return [info.st_dev, info.st_ino, info.st_ctime_ns, info.st_mtime_ns,
            info.st_size, stat.S_IMODE(info.st_mode), info.st_uid, info.st_nlink]


def fresh_stat(entries):
    now = time.time_ns()
    return all(now - max(item[2], item[3]) >= RACY_NS for item in entries)


def read_stamp(path):
    try:
        if not os.path.lexists(path):
            return None
        check_entry(path.lstat())
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        try:
            check_entry(os.fstat(fd))
        except BaseException:
            os.close(fd)
            raise
        with os.fdopen(fd, "r", encoding="utf-8") as src:
            return json.load(src)
    except (OSError, ValueError, TypeError, UnsafeEnvironment):
        return None


def write_stamp(path, payload):
    private(path.parent)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".tmp")
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as dst:
            json.dump(payload, dst, separators=(",", ":"), sort_keys=True)
        os.replace(tmp, path)
    except BaseException:
        from contextlib import suppress
        with suppress(OSError):
            os.unlink(tmp)
        raise


def env_entries(folder, profile):
    private(folder)
    site = folder / "lib" / ("python" + VERSION) / "site-packages"
    paths = {
        ".": (folder, True),
        ".packages": (folder / ".packages", False),
        "bin": (folder / "bin", True),
        "bin/python": (folder / "bin" / "python", False),
        "pyvenv.cfg": (folder / "pyvenv.cfg", False),
        "BASE": (BASE, False),
        "site": (site, True),
    }
    for metadata in sorted(site.glob("*.dist-info/METADATA")):
        paths[metadata.relative_to(folder).as_posix()] = (metadata, False)
    for spec in PACKAGES[profile]:
        name, _ = spec.split("==")
        module = site / name.replace("-", "_")
        if name.startswith("nvidia-"):
            module = site / "nvidia" / name.split("-")[1] / "lib"
            paths[module.relative_to(folder).as_posix()] = (module, True)
            for lib in sorted(module.glob("*.so*")):
                paths[lib.relative_to(folder).as_posix()] = (lib, False)
        else:
            paths[module.relative_to(folder).as_posix()] = (module, True)
            paths[(module / "__init__.py").relative_to(folder).as_posix()] = (module / "__init__.py", False)
    entries = {}
    for key, (path, directory) in paths.items():
        info = path.lstat()
        check_entry(info, directory, name=key)
        entries[key] = entry_stat(info)
    return entries


def installed(folder, profile, *, cache=False):
    if not os.path.lexists(folder):
        return False
    stamp_path = folder.parent / f".{folder.name}.verified"
    try:
        private(folder)
        marker = folder / ".packages"
        owned(marker)
        expected = None
        if cache:
            expected = {"fingerprint": fingerprint(profile).decode(), "entries": env_entries(folder, profile)}
            stamp = read_stamp(stamp_path)
            if stamp == expected and fresh_stat(expected["entries"].values()):
                return True
        if marker.read_bytes() != static_check(folder, profile):
            stamp_path.unlink(missing_ok=True)
            raise UnsafeEnvironment("Voice environment changed")
        if cache and expected is not None:
            write_stamp(stamp_path, expected)
    except (OSError, UnicodeError) as exc:
        raise UnsafeEnvironment("Unreadable voice environment") from exc
    return True


class AcceleratorLoadError(RuntimeError):
    """The new environment passed verification but cannot load its accelerator."""


def probe(folder, profile, cwd):
    python, env = runtime(folder, profile)
    imports = "import numpy\n"
    if profile == "Phonon":
        imports += "import ptts\n"
    elif profile != "MLX":
        imports += "import faster_whisper\n"
    accelerator = "import mlx_whisper"
    if profile == "CUDA":
        accelerator = "import ctypes; ctypes.CDLL('libcublas.so.12'); ctypes.CDLL('libcudnn.so.9')"
    if profile in ("MLX", "CUDA"):
        imports += f"try:\n    {accelerator}\nexcept Exception:\n    raise SystemExit(42)"
    try:
        subprocess.run([python, "-I", "-B", "-c", imports], env=env, cwd=cwd,
                       stdout=subprocess.DEVNULL, timeout=90, check=True)
    except subprocess.CalledProcessError as exc:
        if profile in ("MLX", "CUDA") and exc.returncode == 42:
            raise AcceleratorLoadError(profile) from exc
        raise


def build(folder, profile, progress):
    if os.path.lexists(folder):
        raise UnsafeEnvironment("Refusing to replace an existing environment")
    with tempfile.TemporaryDirectory(prefix=folder.name + "-", suffix=".partial", dir=folder.parent) as stage:
        _build(Path(stage), folder, profile, progress)


def copy_libpython(partial):
    # Standalone macOS Python loads libpython via @executable_path/../lib.
    library = BASE.parent.parent / "lib" / f"libpython{VERSION}.dylib"
    if PLATFORM.startswith("darwin-") and library.is_file() and not library.is_symlink():
        lib = partial / "lib"
        lib.mkdir(mode=0o700, exist_ok=True)
        owned(lib, True)
        with library.open("rb") as src, (lib / library.name).open("xb") as dst:
            shutil.copyfileobj(src, dst)


def _build(partial, folder, profile, progress):
    python = partial / "bin" / "python"
    # Match start-cockpit.sh when a desktop launch omits the user bin directory.
    uv = shutil.which("uv") or shutil.which(str(Path.home() / ".local" / "bin" / "uv"))
    if uv:
        create = [uv, "--no-config", "venv", "--no-project", "--no-python-downloads", "--python", str(BASE), str(partial)]
        # A shared uv cache can retain group-writable files even with copy mode
        # and umask 077. Unpack fresh wheels before validating the private tree.
        install = [uv, "--no-config", "--no-cache", "pip", "install", "--python", str(python), "--link-mode", "copy"]
    else:
        # venv starts the copy during ensurepip, before creation returns.
        copy_libpython(partial)
        create = [str(BASE), "-I", "-m", "venv", "--copies", str(partial)]
        install = [str(python), "-I", "-m", "pip", "--isolated", "install"]
    with tempfile.TemporaryDirectory(dir=folder.parent) as cwd:
        env = clean_env()
        if not uv:
            env["PIP_CONFIG_FILE"] = os.devnull
        progress("Creating private environment")
        subprocess.run(create, env=env, cwd=cwd, check=True, stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT, timeout=120)
        private(partial)
        owned(partial / "bin", True)
        if uv:
            copy_libpython(partial)
        if python.is_symlink():
            if not python.samefile(BASE):
                raise UnsafeEnvironment("Unexpected interpreter")
            python.unlink()
            shutil.copy2(BASE, python)
        owned(python)
        if digest(python) != digest(BASE):
            raise UnsafeEnvironment("Unexpected interpreter")
        progress("Installing speech packages")
        packages = (PTTS_WHEELS[PLATFORM], NUMPY) if profile == "Phonon" else PACKAGES[profile]
        subprocess.run([*install, "--only-binary", ":all:", *packages],
                       env=env, cwd=cwd, check=True, stdout=subprocess.DEVNULL, timeout=1800)
        # uv leaves an empty shared lock with mode 0666 even under a private umask.
        if uv:
            (partial / ".lock").unlink(missing_ok=True)
        marker = static_check(partial, profile)
        probe(partial, profile, cwd)
        (partial / ".packages").write_bytes(marker)
        if os.path.lexists(folder):
            raise UnsafeEnvironment("Voice environment already exists")
        partial.rename(folder)


def speech_snapshot(runtimes, root, models):
    """Check the private tree and detect replacements since the pinned hash check."""
    private(root)
    result = []
    for folder in runtimes:
        private(folder)
        result.append((tree_hash(folder, metadata_only=True).hex(),))
    paths = []
    for name, (_, _, files) in models.items():
        private(root / name)
        if set(os.listdir(root / name)) != set(files) | {".revision"}:
            raise UnsafeEnvironment("Unexpected speech model files")
        paths.extend(root / name / f for f in (*files, ".revision"))
    for path in paths:
        info = path.lstat()
        check_entry(info)
        result.append((info.st_dev, info.st_ino, info.st_ctime_ns, info.st_size))
    return result
