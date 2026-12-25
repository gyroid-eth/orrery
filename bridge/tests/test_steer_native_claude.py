"""Steer must recognise a version-named Claude binary, and say what blocked it."""
import os
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

import mobile_input
import pane_submission as submission


TTY = 42
SHELL_PID = 5100
EDITOR_PID = 5200
NATIVE_CLAUDE = '/fixture/claude/versions/2.1.337'


def launcher_view():
    return submission.Frame(
        Path('/tmp/fixture.sock'), 100, '%1', SHELL_PID, draft='', waiting=False,
        editor='claude', running=True, steer_editor=True, bracketed=True,
        foreground_command='bash', steer_draft_visible=True)


def launcher_processes(shell_pid=SHELL_PID, editor_pid=EDITOR_PID, comm='2.1.337'):
    shell = f'{shell_pid} 1 {shell_pid} {shell_pid} pts/7 Ss bash'
    editor = f'{editor_pid} {shell_pid} {shell_pid} {shell_pid} pts/7 S+ {comm}'
    return shell + '\n' + editor


@pytest.fixture
def launcher(monkeypatch):
    state = SimpleNamespace(editor_executable=NATIVE_CLAUDE, editor_comm='2.1.337')
    info = {
        SHELL_PID: dict(pid=SHELL_PID, uid=os.getuid(), tty=TTY, group=SHELL_PID,
                        foreground=SHELL_PID, executable='/usr/bin/bash', birth='shell-birth'),
        EDITOR_PID: dict(pid=EDITOR_PID, ppid=SHELL_PID, uid=os.getuid(), tty=TTY, group=SHELL_PID,
                         foreground=SHELL_PID, executable=NATIVE_CLAUDE, birth='editor-birth'),
    }
    def process(_, pid, terminal=False):
        if pid == EDITOR_PID:
            return dict(info[pid], executable=state.editor_executable, comm=state.editor_comm)
        return info.get(pid)

    monkeypatch.setattr(submission._core, 'process_columns',
                        lambda *_: launcher_processes(comm=state.editor_comm))
    monkeypatch.setattr(submission, '_darwin_child_pids',
                        lambda pid: [EDITOR_PID] if pid == SHELL_PID else [])
    monkeypatch.setattr(mobile_input.OSObserver, 'process', process)
    monkeypatch.setattr(submission._core, 'editor_has_terminal_input', lambda *_: True)
    monkeypatch.setattr(submission, '_process_executable', lambda pid: state.editor_executable)
    return state


@pytest.mark.parametrize('platform', ['linux', 'darwin'])
@pytest.mark.parametrize('name,comm,accepted', [
    ('agy.123456789.old', 'agy', True),
    ('agy.123456789.old', 'python', False),
    ('agy.123.old.js', 'agy', False),
    ('agy.x.old', 'agy', False),
    ('agy.old', 'agy', False),
])
def test_updated_agy_behind_shell(monkeypatch, launcher, platform, name, comm, accepted):
    monkeypatch.setattr(submission.sys, 'platform', platform)
    launcher.editor_comm = comm
    launcher.editor_executable = '/opt/bin/' + name
    process = submission.steer_process(replace(launcher_view(), editor='agy'))
    assert process == ((EDITOR_PID, 'editor-birth', 'shell-birth', launcher.editor_executable)
                       if accepted else None)


@pytest.mark.parametrize('editor,image,script', [
    ('agy', '/bin/agy', ''),
    ('claude', NATIVE_CLAUDE, ''),
    ('codex', '/bin/codex', ''),
    ('dsh', '/bin/node', '/bin/dsh'),
    ('hermes', '/bin/python3.14', '/bin/hermes'),
])
def test_deleted_direct_editor_keeps_raw_identity(monkeypatch, editor, image, script):
    monkeypatch.setattr(submission.sys, 'platform', 'linux')
    path = image + ' (deleted)'
    entry = dict(pid=SHELL_PID, uid=os.getuid(), tty=TTY, group=SHELL_PID,
                 foreground=SHELL_PID, executable=path, birth='now')
    monkeypatch.setattr(mobile_input.OSObserver, 'process', lambda *a, **kw: entry)
    monkeypatch.setattr(submission._core, 'process_argv', lambda _: [image, script])
    monkeypatch.setattr(submission._core, 'process_columns', lambda *_: '')
    fake_os = SimpleNamespace(getuid=os.getuid, stat=lambda _: SimpleNamespace(st_nlink=0))
    monkeypatch.setattr(submission, 'os', fake_os)
    monkeypatch.setattr(submission._core, 'os', fake_os)
    assert submission.steer_process(replace(launcher_view(), editor=editor)) == (
        SHELL_PID, 'now', 'now', path)


def test_version_named_claude_behind_the_launcher_shell_is_the_editor(launcher):
    process = submission.steer_process(launcher_view())
    assert process == (EDITOR_PID, 'editor-birth', 'shell-birth', NATIVE_CLAUDE)
    assert submission.steer_key(launcher_view(), process, '') == 'C-m'


def test_version_named_binary_is_not_claude_without_claudes_versions_path(launcher):
    launcher.editor_executable = '/tmp/2.1.337'
    assert submission.steer_process(launcher_view()) is None
    assert not submission._editor_process('claude', EDITOR_PID, '2.1.337', '/tmp/2.1.337')
    assert submission._editor_process('claude', EDITOR_PID, '2.1.337', NATIVE_CLAUDE)
    assert not submission._editor_process('codex', EDITOR_PID, '2.1.337', NATIVE_CLAUDE)


def test_argv_alone_does_not_prove_a_version_named_claude(monkeypatch):
    monkeypatch.setattr(submission, '_process_executable', lambda _: '')
    monkeypatch.setattr(submission._core, 'process_argv', lambda _: [NATIVE_CLAUDE])
    assert not submission._editor_process('claude', EDITOR_PID, '2.1.337')


@pytest.mark.parametrize('change,expected', [
    (dict(running=False), 'turn-ended'),
    (dict(steer_editor=False), 'editor-hidden'),
    (dict(scrolled=True), 'screen-busy'),
    (dict(bash_mode=True), 'shell-mode'),
    (dict(bracketed=False), 'paste-mode'),
    (dict(draft='held'), 'draft-present'),
    (dict(steer_draft_visible=False), 'draft-hidden'),
    (dict(editor='unknown'), 'editor-unsupported'),
    (dict(), None),
])
def test_steer_refusal_names_the_blocking_condition(change, expected):
    view = submission.Frame(
        Path('/tmp/fixture.sock'), 100, '%1', 200, draft='', waiting=False,
        editor='claude', running=True, steer_editor=True, bracketed=True,
        foreground_command='claude', steer_draft_visible=True)
    view = replace(view, **change)
    process = (200, 'birth', 'root-birth', 'claude')
    assert submission.steer_unavailable(view, process, '') == expected
    assert (submission.steer_key(view, process, '') is None) == bool(expected)


@pytest.mark.parametrize('comm', ['2.1.337', 'claude'])
@pytest.mark.parametrize('allow_unlinked_agy', [False, True])
def test_darwin_unlinked_claude_with_unknown_executable_is_refused(monkeypatch, comm, allow_unlinked_agy):
    import ctypes as c
    import errno

    boot = b'12345678-1234-1234-1234-123456789abc'
    uid = os.getuid()
    procs = {
        SHELL_PID: dict(ppid=1, comm=b'bash', path=b'/usr/bin/bash', unlinked=False),
        EDITOR_PID: dict(ppid=SHELL_PID, comm=comm.encode(), path=b'', unlinked=True),
    }

    class Function:
        def __init__(self, fn):
            self.fn = fn
            self.argtypes = None
            self.restype = None

        def __call__(self, *args):
            return self.fn(*args)

    def sysctlbyname(name, buffer, size, old, new):
        c.memmove(buffer, boot + b'\0', len(boot) + 1)
        size._obj.value = 37
        return 0

    def proc_pidinfo(pid, flavor, arg, buffer, size):
        entry = procs[pid]
        info = buffer._obj
        info.pid = pid
        info.ppid = entry['ppid']
        info.uid = uid
        info.status = 2
        info.comm = entry['comm']
        info.name = entry['comm']
        info.pgid = SHELL_PID
        info.tdev = TTY
        info.tpgid = SHELL_PID
        info.sec = 100 + pid
        info.usec = 456
        return size

    def proc_pidpath(pid, buffer, size):
        entry = procs[pid]
        if entry['unlinked']:
            c.set_errno(errno.ENOENT)
            return 0
        raw = entry['path'] + b'\0'
        c.memmove(buffer, raw, len(raw))
        return len(raw) - 1

    system = SimpleNamespace(sysctlbyname=Function(sysctlbyname))
    library = SimpleNamespace(proc_pidinfo=Function(proc_pidinfo), proc_pidpath=Function(proc_pidpath))
    monkeypatch.setattr(c, 'CDLL', lambda path, **_: system if path == '/usr/lib/libSystem.B.dylib' else library)
    monkeypatch.setattr(mobile_input.sys, 'platform', 'darwin')
    monkeypatch.setattr(submission.sys, 'platform', 'darwin')
    monkeypatch.setattr(submission, '_darwin_child_pids',
                        lambda pid: [EDITOR_PID] if pid == SHELL_PID else [])

    process = submission.steer_process(launcher_view(), allow_unlinked_agy=allow_unlinked_agy)
    assert process is None
    assert submission.steer_unavailable(launcher_view(), process, '') == 'editor-missing'
    assert submission.steer_key(launcher_view(), process, '') is None
