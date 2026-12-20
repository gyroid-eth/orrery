"""Install the optional Mac release after the cockpit checkout is current."""
from contextlib import ExitStack
from datetime import date
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile
import time
import zipfile

RELEASE = "https://github.com/gyroid-eth/orrery/releases/download"
WAIT_SECONDS = 30
DEFERRED = "will retry after ORRERY and all stickers close"
MARK = "Contents/Resources/orrery-release"


def release_tag(root):
    tags = subprocess.check_output(["git", "tag", "--merged", "HEAD", "--sort=-refname", "--list",
                                    "[0-9][0-9][0-9][0-9].[0-9][0-9].[0-9][0-9]*"], cwd=root, text=True)
    best = None
    for tag in tags.splitlines():
        match = re.fullmatch(r"([0-9]{4})\.([0-9]{2})\.([0-9]{2})(?:\.([1-9][0-9]*))?", tag)
        if not match:
            continue
        year, month, day, suffix = match.groups()
        try:
            released = date(int(year), int(month), int(day))
        except ValueError:
            continue
        key = (released, int(suffix or 0))
        if best is None or key > best[0]:
            best = (key, tag)
    return best[1] if best else None


def download(folder, tag, name):
    path = folder / name
    status = subprocess.check_output(["curl", "-q", "-sSL", "--proto", "=https", "--max-time", "120",
                                      "-w", "%{http_code}", "-o", path, f"{RELEASE}/{tag}/{name}"], text=True)
    if status == "404":  # Releases before Mac distribution have no app.
        return None
    if status != "200":
        raise ValueError(f"download failed (HTTP {status})")
    return path


def revision(app):
    if not os.path.lexists(app):
        return None
    if not app.is_symlink() and (app / MARK).is_file():
        sha = (app / MARK).read_text().strip()
        if re.fullmatch("[0-9a-f]{40}", sha):
            return sha
    raise ValueError("keeping the existing unmanaged app")


def running():
    code = subprocess.run(["pgrep", "-x", "orrery|orrery-annotate"], stdout=subprocess.DEVNULL).returncode
    if code not in (0, 1):
        raise ValueError("cannot check running apps")
    return code == 0


def wait_for_quit():
    while running():
        time.sleep(WAIT_SECONDS)


def retry_after_quit(app, root, expected):
    # Repeated updates share one waiter per installed bundle.
    if revision(app) != expected:
        return
    with (app / MARK).open() as marker:
        try:
            fcntl.flock(marker, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        wait_for_quit()
        install(app, root, expected)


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


def install(app, root, expected=None):
    tag = release_tag(root)
    if not tag:
        return
    new = subprocess.check_output(["git", "rev-parse", "--verify", f"refs/tags/{tag}^{{commit}}"],
                                  cwd=root, text=True).strip()
    old = revision(app)
    if expected and old != expected:
        return
    if not expected and running():
        if not old:
            raise ValueError("quit ORRERY and close stickers before updating the app")
        if old == new:
            return "already current"
        subprocess.Popen([sys.executable, sys.argv[0], "--wait", old], start_new_session=True,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return DEFERRED
    if old == new:
        save_root(root)
        return "already current"
    with tempfile.TemporaryDirectory(dir=app.parent, prefix=".orrery-") as folder:
        stage = Path(folder)
        sums = download(stage, tag, "SHA256SUMS")
        if sums is None:
            return
        name = f"ORRERY-mac-{new}.zip"
        entry = re.fullmatch(r"([0-9a-f]{64})  " + re.escape(name), sums.read_text().strip())
        if not entry:
            raise ValueError("SHA256SUMS does not match the checkout tag")
        archive = download(stage, tag, name)
        if archive is None:
            return
        if hashlib.sha256(archive.read_bytes()).hexdigest() != entry[1]:
            raise ValueError("SHA-256 mismatch")
        with zipfile.ZipFile(archive) as bundle:
            if any(not item.filename.startswith("ORRERY.app/") or ".." in Path(item.filename).parts
                   or stat.S_ISLNK(item.external_attr >> 16) for item in bundle.infolist()):
                raise ValueError("unexpected archive path")
        subprocess.run(["ditto", "-xk", archive, stage], check=True)
        incoming = stage / app.name
        if revision(incoming) != new or revision(app) != old:
            raise ValueError("unexpected app revision")
        if expected:
            # The app or a sticker may have reopened during the download.
            wait_for_quit()
            if revision(app) != old:
                return
        elif running():
            raise ValueError("quit ORRERY and close stickers before updating the app")
        # Only hand the old app to temporary cleanup after the swap succeeds.
        backup = stage.with_suffix(".previous")

        def restore():
            try:
                backup.rename(app)
            except OSError as error:
                raise OSError(f"restore failed, previous app saved at {backup}") from error

        with ExitStack() as rollback:
            if old:
                app.rename(backup)
                rollback.callback(restore)
            incoming.rename(app)
            rollback.callback(app.rename, incoming)
            save_root(root)
            rollback.pop_all()
        if old:
            try:
                backup.rename(stage / "previous")
            except OSError:
                return f"updated (previous app saved at {backup})"
    return "updated" if old else "installed"


def main(app, root):
    try:
        if sys.argv[1:2] == ["--wait"]:
            return retry_after_quit(app, root, sys.argv[2])
        status = install(app, root)
        if status == DEFERRED:
            print(f"  Mac app: {status}.")
        elif status:
            print(f"  Mac app: {status}. Open ORRERY.app to reply from stickers.")
    except (OSError, ValueError, subprocess.CalledProcessError, zipfile.BadZipFile) as error:
        print(f"  Mac app: skipped ({error}). Browser access is unchanged.")


if __name__ == "__main__":
    main(Path("/Applications/ORRERY.app"), Path(__file__).resolve().parents[1])
