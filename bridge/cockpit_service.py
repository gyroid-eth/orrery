"""Record the running cockpit backend generation for the B4 capability check."""
from __future__ import annotations
import json
import os
import stat
import tempfile
from pathlib import Path
from runtime_target import (
    INHERITED_SESSION_ENV,
    SESSION_CONDITIONAL_ENV,
    SESSION_MARKER_ENV,
    child_codex_home,
)
CAPABILITY = "cockpit_clean_env_v1"
RECORD = Path("runtime") / "cockpit-service.json"

def session_problem(environ=None):
    env = os.environ if environ is None else environ
    keys = list(INHERITED_SESSION_ENV)
    if any(key in env for key in SESSION_MARKER_ENV):
        keys += list(SESSION_CONDITIONAL_ENV)
    return sorted(key for key in keys if key in env
                  and (key != "CODEX_HOME" or child_codex_home(env[key])))

def write_service_record(home=None, *, pid=None, clean=None, environ=None, commit=""):
    env = os.environ if environ is None else environ
    root = Path(os.path.expanduser(str(home or env.get("AGENTSTACK_HOME") or "~/.agentstack"))).absolute()
    runtime = root / "runtime"
    if root.is_symlink() or runtime.is_symlink(): return None
    try: runtime.mkdir(parents=True, exist_ok=True, mode=0o700)
    except OSError: return None
    payload = {"pid": int(pid if pid is not None else os.getpid())}
    if clean is None: clean = not session_problem(env)
    if clean: payload["installed_capabilities"] = {CAPABILITY: True}
    if commit: payload["commit"] = commit  # Telemetry reports it to connected machines.
    target = root / RECORD
    try: descriptor, temporary = tempfile.mkstemp(prefix=".cockpit-service.", dir=str(runtime))
    except OSError: return None
    try:
        with os.fdopen(descriptor, "wb") as stream:
            os.fchmod(stream.fileno(), 0o600)
            stream.write((json.dumps(payload, sort_keys=True) + "\n").encode())
            stream.flush(); os.fsync(stream.fileno())
        os.replace(temporary, target)
        return target
    except OSError:
        return None
    finally:
        if os.path.exists(temporary):
            try: os.unlink(temporary)
            except OSError: pass

def remove_service_record(home=None, *, pid=None):
    root = Path(os.path.expanduser(str(home or os.environ.get("AGENTSTACK_HOME") or "~/.agentstack"))).absolute()
    target = root / RECORD
    try: info = os.lstat(target)
    except OSError: return
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1: return
    try: recorded = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError): return
    if pid is not None and recorded.get("pid") != int(pid): return
    try: os.unlink(target)
    except OSError: pass
