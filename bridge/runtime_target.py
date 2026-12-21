"""Legacy cockpit adapter for Telemetry's single target admission boundary.

Global terminal protocol belongs to a later change. Missing/old helpers only
retain the old behavior when fixed-layout absence has been proved here.
"""
from __future__ import annotations

import copy
import os
import hashlib
import json
import logging
from pathlib import Path
import re
import runpy
import shlex
import stat
import subprocess
import sys
import threading
import time

# At most one roster interval; destructive operations never reuse a proof.
PANE_PROOF_SECONDS = 5.0

logger = logging.getLogger('orrery.runtime_target')


def _safe_error_text(exc: BaseException) -> str:
    if isinstance(exc, KeyError):
        key = str(exc.args[0]) if exc.args else ''
        return f'KeyError({key!r})' if key and re.fullmatch(r'[A-Za-z0-9_.-]{1,80}', key) else 'KeyError'
    return type(exc).__name__


class TargetRefused(RuntimeError):
    def __init__(self, code: str, detail: str | None = None):
        super().__init__(code)
        self.code = code
        self.detail = detail


STARTUP_KEYS = ('AGENTSTACK_RUNTIME_MODE', 'AGENTSTACK_FRESH_CLIENT_CONTEXT',
    'ORRERY_FRESH_MAIL_INSTANCE_ID', 'AGENTSTACK_HOME', 'AGENTSTACK_PYTHON',
    'AGENTSTACK_CLIENT_CONFIG', 'AGENTSTACK_GLOBAL_SERVER_CONFIG', 'TMUX_TMPDIR')

# The same three groups the desktop launcher and start-cockpit.sh apply: a
# terminal/agent session leaves these behind, and the Tauri side declares the
# same lists. Keeping them here lets Python code record the same generation
# instead of inventing a second definition. CODEX_HOME is only a session value
# when it names an agent-spawned child's private Codex home; the launcher and
# the record check both test the value before treating it as inherited.
INHERITED_SESSION_ENV = (
    'TMUX', 'TMUX_PANE', 'LC_ALL', 'AGENT_NAME', 'CLAUDECODE',
    'MCP_AGENT_MAIL_TOKEN', 'CHILD_REGISTRATION_TOKEN', 'PARENT_AGENT',
    'PROJECT_KEY', 'PYTHONPATH', 'VIRTUAL_ENV', 'CODEX_HOME',
)
SESSION_MARKER_ENV = ('AGENT_NAME', 'CLAUDECODE', 'TMUX')
SESSION_CONDITIONAL_ENV = (
    'AGENTSTACK_RUNTIME_MODE', 'AGENTSTACK_FRESH_CLIENT_CONTEXT',
    'ORRERY_FRESH_MAIL_INSTANCE_ID', 'AGENTSTACK_CLIENT_CONFIG',
    'AGENTSTACK_GLOBAL_SERVER_CONFIG', 'AGENTSTACK_PROJECT_KEY', 'TMUX_TMPDIR',
    'AGENTSTACK_HOME',
)


def child_codex_home(value):
    """Whether a CODEX_HOME path is an agent-spawned child's private home.

    The launchers give a Codex child either ``child-agents/<name>.codex-home``
    or ``clients/<id>/providers/codex`` (the fresh provider home). A user's own
    ``CODEX_HOME`` (``~/.codex`` or a custom directory) never has that shape,
    so it stays an ordinary setting instead of being reported as session state.
    """
    if not value: return False
    path = Path(value)
    return ((path.name.endswith('.codex-home') and path.parent.name == 'child-agents')
            or (path.name == 'codex' and path.parent.name == 'providers'
                and path.parent.parent.parent.name == 'clients'))


def utf8_ctype(platform=None):
    """A UTF-8 ctype the host's libc and tmux both accept."""
    return 'en_US.UTF-8' if (sys.platform if platform is None else platform) == 'darwin' else 'C.UTF-8'


def installed_literal(path, name):
    """The value of one literal ``export NAME=value`` line in env.sh, or None.

    Reads as the installed literal reader does: the first declaration wins and
    nothing in the file is executed.
    """
    path = Path(path)
    try:
        if not path.is_file(): return None
        lines = path.read_text(encoding='utf-8').splitlines()
    except (OSError, UnicodeError):
        return None
    pattern = re.compile(r'^\s*export\s+' + re.escape(name) + r'=(.*)$')
    for line in lines:
        match = pattern.match(line)
        if match is None: continue
        try:
            values = shlex.split(match.group(1), comments=True, posix=True)
        except ValueError:
            return None
        return values[0] if len(values) == 1 else None
    return None


def startup_environment(*, environ=None, config=None):
    """Read only installed literal settings; never load a binding or a DB."""
    env=dict(os.environ if environ is None else environ)
    config={} if config is None else config
    chosen=config.get('telemetry_home')
    if chosen is not None and (not isinstance(chosen,str) or not chosen.strip()):
        raise TargetRefused('FRESH_HOST_PREPARATION_REQUIRED')
    home=Path(env.get('AGENTSTACK_HOME') or chosen or Path(env.get('HOME',str(Path.home())))/'.agentstack')
    saved={};path=home/'env.sh'
    if path.exists() or path.is_symlink():
        reader=home/'hooks/project-context.sh'
        try:
            # Old/default cockpit installs may have only the legacy env file.
            # Parse the mode and tmux temp directory as literal data before
            # permitting that absence; a saved fresh selection must never fall
            # back to legacy.
            if not reader.exists() and not reader.is_symlink():
                for line in path.read_text().splitlines():
                    words=shlex.split(line,comments=True)
                    if len(words)==2 and words[0]=='export':
                        for key in ('AGENTSTACK_RUNTIME_MODE','TMUX_TMPDIR'):
                            if words[1].startswith(key+'='):
                                saved[key]=words[1].split('=',1)[1]
                if env.get('AGENTSTACK_RUNTIME_MODE',saved.get('AGENTSTACK_RUNTIME_MODE','legacy'))=='fresh':raise ValueError
                mode=env.get('AGENTSTACK_RUNTIME_MODE',saved.get('AGENTSTACK_RUNTIME_MODE','legacy'))
                if mode not in {'legacy','global'}:raise ValueError
                values={key:env[key] for key in STARTUP_KEYS if key in env} | {'AGENTSTACK_RUNTIME_MODE':mode}
                values['AGENTSTACK_HOME']=str(home)
                if 'TMUX_TMPDIR' not in values and 'TMUX_TMPDIR' in saved:
                    values['TMUX_TMPDIR']=saved['TMUX_TMPDIR']
                return values
            stamps=[]
            for item in (path,reader):
                info=item.lstat()
                if (item.resolve()!=item or not stat.S_ISREG(info.st_mode)
                        or info.st_uid!=os.getuid() or info.st_mode&0o022):raise ValueError
                stamps.append((info.st_dev,info.st_ino,info.st_mtime_ns,info.st_ctime_ns,info.st_size))
            keys=(*STARTUP_KEYS,'AGENTSTACK_PORT')
            result=subprocess.run(['/bin/bash','-c',
                '. "$1"; shift; file="$1"; shift; for key do '
                'agentstack_installed_env_value "$key" "$file" --shell || exit 2; printf "\\n"; done',
                'cockpit-startup',str(reader),str(path),*keys],env=env,capture_output=True,text=True,timeout=10)
            if result.returncode:raise ValueError
            for line in result.stdout.splitlines():
                if not line:continue
                words=shlex.split(line)
                if len(words)!=2 or words[0]!='export' or '=' not in words[1]:raise ValueError
                key,value=words[1].split('=',1)
                if key not in keys or key in saved:raise ValueError
                saved[key]=value
            for item,expected in zip((path,reader),stamps):
                info=item.lstat()
                if expected!=(info.st_dev,info.st_ino,info.st_mtime_ns,info.st_ctime_ns,info.st_size):raise ValueError
        except (OSError,ValueError,subprocess.SubprocessError):
            raise TargetRefused('FRESH_STARTUP_SETTINGS_UNAVAILABLE') from None
    values={key:env[key] if key in env else saved[key] for key in STARTUP_KEYS if key in env or key in saved}
    values['AGENTSTACK_HOME']=str(home)
    mode=values.get('AGENTSTACK_RUNTIME_MODE','legacy')
    if mode=='fresh':
        raise TargetRefused('FRESH_HOST_PREPARATION_REQUIRED')
    if mode not in {'legacy','global'}:
        raise TargetRefused('FRESH_CONTEXT_REQUIRED')
    values['AGENTSTACK_RUNTIME_MODE']=mode
    if env.get('ORRERY_DASHBOARD_URL'):values['ORRERY_DASHBOARD_URL']=env['ORRERY_DASHBOARD_URL']
    return values


def startup_projection(*, environ=None, config=None):
    env=dict(os.environ if environ is None else environ)
    values=startup_environment(environ=env,config=config);env.update(values)
    return {'env':values,'identity':{'runtime_mode':values['AGENTSTACK_RUNTIME_MODE']}}


class LegacyTargetBoundary:
    """One frozen endpoint per consumer, with bounded pane proofs and fresh destructive admission."""

    _REQUIRED_SHARED_KEYS = (
        'legacy_transport', 'legacy_admission', 'result_schema', 'check_pinned_transport',
        'global_proofs', 'installed_hints', 'panes', 'REASONS', 'TargetError',
    )

    def __init__(self, binary, *, home=None, environ=None):
        self.binary = binary
        self._pin_lock = threading.RLock()  # ephemeral consumer pin, no lock file
        self.environment = dict(os.environ if environ is None else environ)
        self.home = Path(home or self.environment.get('AGENTSTACK_HOME') or Path.home() / '.agentstack')
        self.shared = None
        self.transport = None
        self.pin = None
        self.tmux_restarted = False
        self.generation = 0
        self._pane_proofs = {}
        self.validate = None
        self._settings_stamp = None
        self._settings_hint = False
        self.helper_error: str | None = None
        self._logged_errors: set[str] = set()
        module = self.home / 'bin/lib/runtime_tmux.py'
        if module.exists() or module.is_symlink():
            try:
                info = module.lstat()
                if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                        or info.st_mode & 0o022 or module.resolve() != module):
                    raise TargetRefused('GLOBAL_TARGET_HELPER_UNAVAILABLE',
                                        detail='runtime_tmux failed safety check')
                shared = runpy.run_path(str(module))
                if (shared.get('CONTRACT') != 'orrery-tmux-target-v1'
                        or not {'legacy-transport', 'legacy-target-admission', 'legacy-window-target-admission'} <= set(shared.get('CAPABILITIES', []))):
                    raise TargetRefused('GLOBAL_TARGET_HELPER_UNAVAILABLE',
                                        detail='incompatible runtime_tmux contract or capabilities')
                validator = runpy.run_path(str(module.with_name('schema_contract.py')))
                self.validate = validator['validate_schema']
                missing = [key for key in self._REQUIRED_SHARED_KEYS if key not in shared]
                if missing:
                    raise TargetRefused('GLOBAL_TARGET_HELPER_UNAVAILABLE',
                                        detail=f"missing shared helper keys: {', '.join(missing)}")
                self.shared = shared
            except (Exception, SystemExit) as exc:
                self.shared = None
                self._note_helper_error(
                    exc.detail if isinstance(exc, TargetRefused) and exc.detail
                    else f'runtime_tmux load failed: {_safe_error_text(exc)}'
                )
        if self.shared is not None:
            try:
                self.transport = self.shared['legacy_transport'](binary=binary, environ=self.environment)
                self.pin = self.transport.public()
                self.validate({'contract':self.shared['CONTRACT'],'ok':True,**self.pin}, self.shared['result_schema']('legacy-transport'))
                self.prefix = self.transport.argv
            except (Exception, SystemExit) as exc:
                self._helper_failure(exc)
                self.shared = None
                self.prefix = self._legacy_bootstrap()
        else:
            self.prefix = self._legacy_bootstrap()

    def __str__(self):
        return str(self.binary)

    def pinned_copy(self):
        """A control client keeps its own server pin until it is stopped."""
        if self.shared is None:
            return self
        with self._pin_lock:
            target = copy.copy(self)
            target._pin_lock = threading.RLock()
            target._pane_proofs = {}
            return target

    def history_server(self):
        if self.pin is None or self.pin['server_pid'] is None or self.transport.identity is None:
            return None
        return {'pid': self.pin['server_pid'], 'socket': list(self.transport.identity)}

    def socket_replaced(self):
        """Detect rollover of the default socket without changing admission."""
        if self.shared is None or self.pin['server_pid'] is None or self.environment.get('TMUX'):
            return False
        with self._pin_lock:
            try:
                current = self.shared['legacy_transport'](binary=self.binary, environ=self.environment)
                pid = current.public()['server_pid']
                # A successor can reuse the inode. Read its PID from tmux even
                # when the socket identity is unchanged, before using the roster.
                return pid is not None and (
                    pid != self.pin['server_pid'] or current.identity != self.transport.identity
                )
            except (Exception, SystemExit) as exc:
                self._helper_failure(exc)
                raise TargetRefused('TMUX_TARGET_UNAVAILABLE') from exc

    def rebind_server(self):
        """Verify a successor on the same default endpoint after retiring clients."""
        if self.shared is None or self.environment.get('TMUX'):
            raise TargetRefused('TMUX_SOCKET_CHANGED')
        with self._pin_lock:
            try:
                candidate = self.shared['legacy_transport'](binary=self.binary, environ=self.environment)
                public = candidate.public()
                self.validate({'contract':self.shared['CONTRACT'],'ok':True,**public},
                              self.shared['result_schema']('legacy-transport'))
                if any(public[key] != self.pin[key] for key in
                       ('transport', 'socket_path', 'argv', 'environment_unset')):
                    raise TargetRefused('TMUX_SOCKET_CHANGED')
                if candidate.identity is None or public['server_pid'] is None:
                    raise TargetRefused('TMUX_TARGET_UNAVAILABLE')
                self.shared['global_proofs'](self.home)
                confirmed = self.shared['legacy_transport'](binary=self.binary, environ=self.environment)
                if confirmed.identity != candidate.identity or confirmed.public() != public:
                    raise TargetRefused('TMUX_SOCKET_CHANGED')
                if candidate.identity == self.transport.identity and public == self.pin:
                    self.tmux_restarted = False
                    return False
                self.transport, self.pin = confirmed, public
                self.prefix = confirmed.argv
                self._pane_proofs.clear()
                self.tmux_restarted = False
                self.generation += 1
                return True
            except TargetRefused:
                raise
            except (Exception, SystemExit) as exc:
                self._helper_failure(exc)
                raise TargetRefused('TMUX_TARGET_UNAVAILABLE') from exc

    def env(self):
        # A terminal locale must never decide how tmux escapes its roster.
        # LC_ALL wins over LC_CTYPE in libc, so remove it in both endpoint
        # modes and pin a UTF-8 ctype for tab-separated list-sessions output.
        env = {k: v for k, v in self.environment.items() if k != 'LC_ALL'}
        if self.shared is not None:
            env.pop('TMUX', None)
            env.pop('TMUX_PANE', None)
        env['LC_CTYPE'] = utf8_ctype()
        return env

    def observe_server_pid(self, server_pid: int | None, *, generation=None) -> None:
        with self._pin_lock:
            if generation is not None and self.generation != generation:
                return
            if server_pid is not None and self.pin is not None:
                pinned_pid = self.pin['server_pid']
                if pinned_pid is not None and server_pid != pinned_pid:
                    self.tmux_restarted = True

    def _note_helper_error(self, detail: str, *, preserve: bool = False) -> None:
        if not (preserve and self.helper_error):
            self.helper_error = detail
        if detail not in self._logged_errors and len(self._logged_errors) < 32:
            self._logged_errors.add(detail)
            logger.warning('LegacyTargetBoundary helper unavailable: %s', detail)

    def _installed_hint(self):
        """Reuse the installed literal reader; never execute env.sh or parse it twice."""
        if self.shared is not None:
            try:
                values = self.shared['installed_hints'](self.home, time.monotonic()+5)
                return (values.get('AGENTSTACK_RUNTIME_MODE','legacy') not in ('','legacy')
                        or bool(values.get('AGENTSTACK_GLOBAL_SERVER_CONFIG'))
                        or bool(values.get('AGENTSTACK_CLIENT_CONFIG')))
            except (Exception, SystemExit) as exc:
                self._note_helper_error(f'installed_hints failed: {_safe_error_text(exc)}')
                raise TargetRefused('GLOBAL_TARGET_HELPER_UNAVAILABLE', detail=self.helper_error) from exc
        path = self.home / 'env.sh'
        if not path.exists() and not path.is_symlink():
            return False
        try:
            info = path.lstat()
            stamp = (info.st_dev, info.st_ino, info.st_mtime_ns, info.st_size)
            if stamp == self._settings_stamp:
                return self._settings_hint
            reader = self.home / 'hooks/project-context.sh'
            reader_info = reader.lstat()
            if (not stat.S_ISREG(info.st_mode) or not stat.S_ISREG(reader_info.st_mode)
                    or info.st_uid != os.getuid() or reader_info.st_uid != os.getuid()
                    or info.st_mode & 0o022 or reader_info.st_mode & 0o022
                    or path.resolve() != path or reader.resolve() != reader):
                self._note_helper_error('env.sh or project-context.sh failed safety check', preserve=True)
                return True
            result = subprocess.run(['/bin/bash', '-c',
                '. "$1"; for key in AGENTSTACK_RUNTIME_MODE AGENTSTACK_GLOBAL_SERVER_CONFIG AGENTSTACK_CLIENT_CONFIG; do '
                'agentstack_installed_env_value "$key" "$2" --shell || exit 2; printf "\\n"; done',
                'runtime-target-settings', str(reader), str(path)],
                capture_output=True, text=True, timeout=5, env=self.env())
            if result.returncode:
                self._note_helper_error(f'env.sh literal reader exited {result.returncode}', preserve=True)
                return True
            values = {}
            for line in result.stdout.splitlines():
                if not line:
                    continue
                tokens = shlex.split(line)
                if len(tokens) != 2 or tokens[0] != 'export' or '=' not in tokens[1]:
                    self._note_helper_error('env.sh literal reader returned invalid export syntax', preserve=True)
                    return True
                name, value = tokens[1].split('=', 1)
                if name in values:
                    self._note_helper_error(f'env.sh literal reader returned duplicate key: {name}', preserve=True)
                    return True
                values[name] = value
            hint = (values.get('AGENTSTACK_RUNTIME_MODE', 'legacy') not in ('', 'legacy')
                    or bool(values.get('AGENTSTACK_GLOBAL_SERVER_CONFIG'))
                    or bool(values.get('AGENTSTACK_CLIENT_CONFIG')))
            after = path.lstat()
            if stamp != (after.st_dev, after.st_ino, after.st_mtime_ns, after.st_size):
                self._note_helper_error('env.sh changed during literal read', preserve=True)
                return True
            self._settings_stamp, self._settings_hint = stamp, hint
            return hint
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            self._note_helper_error(f'env.sh literal read failed: {_safe_error_text(exc)}', preserve=True)
            return True

    def global_hint(self):
        # This is missing-helper admission, not a runtime mode selector.
        paths = [self.home / 'clients', self.home / 'runtime-client.json']
        for key in ('AGENTSTACK_CLIENT_CONFIG', 'AGENTSTACK_GLOBAL_SERVER_CONFIG'):
            if self.environment.get(key):
                return True
        if self.environment.get('AGENTSTACK_RUNTIME_MODE', 'legacy') not in ('', 'legacy'):
            return True
        try:
            return any(p.exists() or p.is_symlink() for p in paths) or self._installed_hint()
        except OSError:
            return True

    def _legacy_bootstrap(self):
        # Old installs retain their original tmux behavior. Do not copy the
        # shared endpoint resolver or invent a second socket/PID proof.
        inherited = self.environment.get('TMUX', '').rsplit(',', 2)[0]
        if Path(inherited).parent.resolve() == Path('/tmp').resolve() / ('orrery-tmux-' + str(os.getuid())):
            raise TargetRefused('GLOBAL_TMUX_LEGACY_CONSUMER_REFUSED')
        return [self.binary]

    def _fallback_admit(self):
        if self.global_hint():
            raise TargetRefused('GLOBAL_TARGET_HELPER_UNAVAILABLE', detail=self.helper_error)

    def _helper_failure(self, exc):
        # Only the shared helper defines domain refusals. Broken/old helpers
        # use the same negative admission as a missing helper.
        if self.shared is not None and isinstance(exc, self.shared['TargetError']):
            reason = str(exc)
            if self.shared['REASONS'].get(reason) in ('target', 'transport'):
                raise TargetRefused(reason) from exc
        self._note_helper_error(f'shared helper failed: {_safe_error_text(exc)}')
        if self.global_hint():
            raise TargetRefused('GLOBAL_TARGET_HELPER_UNAVAILABLE', detail=self.helper_error) from exc

    def allow_new_session(self):
        # No target exists yet. Establish placement completeness before the
        # atomic tmux new-session; never create first and discover uncertainty.
        if self.shared is None:
            if self.global_hint():
                raise TargetRefused('GLOBAL_TARGET_HELPER_UNAVAILABLE', detail=self.helper_error)
            return
        try:
            self.shared['global_proofs'](self.home)
        except (Exception, SystemExit) as exc:
            self._helper_failure(exc)

    def admit(self, operation, *, session=None, pane=None, window=None, reuse=False):
        if self.shared is None:
            self._fallback_admit()
            return  # Proven pure legacy; preserve its existing target rules.
        try:
            key = (session, pane, window)
            cacheable = reuse and window is None and operation in ('input', 'capture')
            with self._pin_lock:
                generation, transport = self.generation, self.transport
            # The cheap shared pane query validates the pinned socket inode
            # on both sides. PID/membership changes invalidate a cached proof.
            if cacheable and transport.identity is not None:
                rows = self.shared['panes'](transport, session=session, pane=pane)
                with self._pin_lock:
                    if generation != self.generation:
                        raise TargetRefused('TMUX_SOCKET_CHANGED')
                    cached = self._pane_proofs.get(key)
                    if cached and time.monotonic() < cached[0] and rows == cached[1]:
                        return {**cached[2], 'operation': operation}
            proof_started = time.monotonic()
            refreshed = self.shared['legacy_transport'](binary=self.binary, environ=self.environment)
            public = refreshed.public()
            self.validate({'contract':self.shared['CONTRACT'],'ok':True,**public},
                          self.shared['result_schema']('legacy-transport'))
            with self._pin_lock:
                if generation != self.generation:
                    raise TargetRefused('TMUX_SOCKET_CHANGED')
                self.observe_server_pid(public['server_pid'])
                self.pin = self.shared['check_pinned_transport'](self.pin, public)
                if self.transport.identity is None:
                    self.transport = refreshed
                transport = self.transport
            selector = {'window':window} if window is not None else {'session':session,'pane':pane}
            value = self.shared['legacy_admission'](transport, self.home,
                **selector, operation=operation)
            self.validate(value, self.shared['result_schema']('legacy-target'))
            with self._pin_lock:
                if generation != self.generation:
                    raise TargetRefused('TMUX_SOCKET_CHANGED')
                self.shared['check_pinned_transport'](self.pin, value)
                if cacheable:
                    rows = [{k:v for k,v in row.items() if k != 'process_start'} for row in value['panes']]
                    # Retain only active, bounded proofs in consumer memory.
                    now = time.monotonic()
                    self._pane_proofs = {k:v for k,v in self._pane_proofs.items() if v[0] > now}
                    self._pane_proofs[key] = (proof_started + PANE_PROOF_SECONDS, rows, value)
                else:
                    self._pane_proofs.clear()
            return value
        except TargetRefused:
            raise
        except (Exception, SystemExit) as exc:
            self._helper_failure(exc)
            self._fallback_admit()
            return  # Helper unavailable, and fixed layout proves pure legacy.


def admit_creation(binary):
    if isinstance(binary, LegacyTargetBoundary):
        binary.allow_new_session()


def require_target(binary, operation, *, session=None, pane=None):
    if isinstance(binary, LegacyTargetBoundary):
        return binary.admit(operation, session=session, pane=pane)


def tmux_argv(binary, *args):
    """Transport is a value, never arguments hidden in an executable wrapper."""
    return [*(binary.prefix if isinstance(binary, LegacyTargetBoundary) else [binary]), *args]


def tmux_env(binary):
    return {'env': binary.env()} if isinstance(binary, LegacyTargetBoundary) else {}


def admit_command(binary, args, *, session):
    if not isinstance(binary, LegacyTargetBoundary):
        return  # Private pure helpers retain their legacy unit-test interface.
    target = None
    if '-t' in args and args.index('-t') + 1 < len(args):
        target = args[args.index('-t') + 1]
    if args[0] == 'refresh-client' and '-C' in args:
        index = args.index('-C') + 1
        size = args[index] if index < len(args) else ''
        match = re.fullmatch(r'(@[0-9]+):[0-9]+x[0-9]+', size)
        if match is None:
            raise TargetRefused('TMUX_TARGET_INPUT_INVALID')
        target = match[1]
    operation = ('split' if args[0] == 'split-window' else
                 'close' if args[0] == 'kill-pane' else
                 'kill-session' if args[0] == 'kill-session' else
                 'capture' if args[0] in ('capture-pane', 'list-panes', 'display-message') else 'input')
    if isinstance(target,str) and re.fullmatch(r'@[0-9]+',target):
        # A moved/linked window is not the bridge's configured session. Check
        # every current pane in the actual window; never reuse an old proof.
        binary.admit(operation, window=target)
    elif isinstance(target, str) and re.fullmatch(r'%[0-9]+', target):
        binary.admit(operation, pane=target, reuse=True)
    else:
        binary.admit(operation, session=session, reuse=True)


if __name__ == '__main__':
    import sys
    if sys.argv[1:] != ['--startup-json']:
        raise SystemExit('FRESH_STARTUP_ARGUMENTS_INVALID')
    try:
        path=Path.home()/'.orrery/config.json'
        try:
            settings=json.loads(path.read_text())
            if not isinstance(settings,dict):settings={}
        except (OSError,ValueError):settings={}
        print(json.dumps(startup_projection(config=settings),separators=(',',':')))
    except (TargetRefused,OSError,ValueError,KeyError,TypeError) as exc:
        print(str(exc) if isinstance(exc,TargetRefused) else 'FRESH_STARTUP_UNAVAILABLE',file=sys.stderr)
        raise SystemExit(2)
