"""Install the optional Mac release after the cockpit checkout is current."""
from contextlib import ExitStack
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import tempfile
import zipfile

RELEASE = "https://github.com/gyroid-eth/orrery/releases/latest/download"
MARK = "Contents/Resources/orrery-release"


def download(folder, name):
    path = folder / name
    subprocess.run(["curl", "-q", "-fsSL", "--proto", "=https", "--max-time", "120",
                    "-o", path, f"{RELEASE}/{name}"], check=True)
    return path


def revision(app):
    if not os.path.lexists(app):
        return None
    if not app.is_symlink() and (app / MARK).is_file():
        sha = (app / MARK).read_text().strip()
        if re.fullmatch("[0-9a-f]{40}", sha):
            return sha
    raise ValueError("keeping the existing unmanaged app")


def check_stopped():
    if subprocess.run(["pgrep", "-x", "orrery|orrery-annotate"], stdout=subprocess.DEVNULL).returncode != 1:
        raise ValueError("quit ORRERY and close stickers before updating the app")


def save_root(root):
    path = Path.home() / ".orrery/config.json"
    config = json.loads(path.read_text()) if path.exists() else {}
    if not isinstance(config, dict) or path.is_symlink():
        raise ValueError("check ~/.orrery/config.json")
    if "orrery_root" in config:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent) as folder:
        tmp = Path(folder) / path.name
        tmp.touch(mode=0o600)
        tmp.write_text(json.dumps(dict(config, orrery_root=str(root)), indent=2) + "\n")
        tmp.replace(path)


def install(app, root):
    old = revision(app)
    check_stopped()
    with tempfile.TemporaryDirectory(dir=app.parent, prefix=".orrery-") as folder:
        stage = Path(folder)
        sums = download(stage, "SHA256SUMS").read_text().strip()
        entry = re.fullmatch(r"([0-9a-f]{64})  (ORRERY-mac-([0-9a-f]{40})\.zip)", sums)
        if not entry:
            raise ValueError("invalid SHA256SUMS")
        digest, name, new = entry.groups()
        if old == new:
            save_root(root)
            return "already current"
        archive = download(stage, name)
        if hashlib.sha256(archive.read_bytes()).hexdigest() != digest:
            raise ValueError("SHA-256 mismatch")
        with zipfile.ZipFile(archive) as bundle:
            if any(not item.filename.startswith("ORRERY.app/") or ".." in Path(item.filename).parts
                   or stat.S_ISLNK(item.external_attr >> 16) for item in bundle.infolist()):
                raise ValueError("unexpected archive path")
        subprocess.run(["ditto", "-xk", archive, stage], check=True)
        incoming = stage / app.name
        if revision(incoming) != new or revision(app) != old:
            raise ValueError("unexpected app revision")
        check_stopped()
        # Keep the previous bundle outside the temporary directory, on the same volume.
        backup = stage.with_suffix(".previous")
        with ExitStack() as rollback:
            if old:
                app.rename(backup)
                rollback.callback(backup.rename, app)
            incoming.rename(app)
            rollback.callback(app.rename, incoming)
            save_root(root)
            rollback.pop_all()
    if old:
        return f"updated (previous app saved at {backup})"
    if os.environ.get("ORRERY_NO_OPEN") != "1" and subprocess.call(["open", app]):
        return "installed, but could not open it"
    return "installed"


def main(app, root):
    try:
        print("  Mac app:", install(app, root))
    except (OSError, ValueError, subprocess.CalledProcessError, zipfile.BadZipFile) as error:
        print(f"  Mac app skipped ({error}). Browser access is unchanged.")


if __name__ == "__main__":
    main(Path("/Applications/ORRERY.app"), Path(__file__).resolve().parents[1])
