"""Read the voice settings that a user keeps in ~/.orrery, and install the voices they or a release name."""
from contextlib import suppress
import json
import os
from pathlib import Path
import shutil
import stat
import tempfile
import urllib.request

MAX_JSON_BYTES = 64_000
# Everyone the published models speak for.
SCIENTISTS = """
    Archimedes Arrhenius Bell Bohr Boltzmann Bose Copernicus Curie Darwin
    Dirac Edison Einstein Euler Fabre Faraday Fermi Feynman Franklin Galileo
    Gauss Goodall Guericke Hooke Hopper Hubble Kepler Koch Lamarr Langmuir
    Lavoisier Leeuwenhoek Linnaeus Lovelace Maxwell Mendel Mendeleev Newton
    Noether Ostwald Pascal Pasteur Pauling Planck Ramanujan Somerville Tesla
    Turing Vesalius Watt Yukawa
""".split()


def check(path, directory=False):
    """The size of a file that only its owner can change. Raise for any other."""
    info = path.lstat()
    kind = stat.S_ISDIR if directory else stat.S_ISREG
    if not kind(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o022:
        raise ValueError("Voice files must be your own, without links or shared write access")
    return info.st_size


def table(path, required=False):
    """The JSON object in a file. A missing optional file is empty."""
    try:
        if check(path) > MAX_JSON_BYTES:
            raise ValueError("Too large")
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("Expected an object")
        return data
    except FileNotFoundError:
        if required:
            raise
        return {}


def _open(data):
    if "file" not in data:
        if not data["url"].startswith("https://"):
            raise ValueError("Expected an https address")
        return urllib.request.urlopen(data["url"], timeout=45)
    path = Path(data["file"])
    check(path)
    return path.open("rb")


def install(cache, module):
    """Fetch what the module's pack names, check it, and only then put it in place."""
    data = module.pack()
    if data is None:
        raise ValueError("No scientist voices to install")

    def current():
        with suppress(OSError, cache.UnsafeCache, cache.setup.UnsafeEnvironment):
            return module.installed(cache, data)
        return None  # Damaged. The new copy takes its place once it is complete.

    with cache.installation_lock():
        if path := current():
            return path
    # Speech and recognition wait for the lock too, so it is not held during the download.
    target = module.folder(cache.ROOT, data)
    staging = Path(tempfile.mkdtemp(dir=cache.ROOT, prefix=target.name + "-", suffix=".partial"))
    try:
        with _open(data) as src:
            module.unpack(cache, data, src, staging)
        with cache.installation_lock():
            if path := current():
                return path
            if target.is_symlink():
                target.unlink()
            elif os.path.lexists(target):
                shutil.rmtree(target)
            staging.rename(target)
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    return module.installed(cache, data)
