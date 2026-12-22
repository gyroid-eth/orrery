"""Read the voice settings that a user keeps in ~/.orrery."""
import json
import os
import stat

MAX_JSON_BYTES = 64_000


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
