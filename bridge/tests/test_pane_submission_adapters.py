"""Cockpit supplies process identity and question detection at the point of use."""
import os
from pathlib import Path
import runpy
import subprocess
import sys
from types import SimpleNamespace

import pytest

import pane_submission as submission


RULE = '─' * 80
ROWS = ['⣯  Running command... 2s', RULE, '> draft', RULE, 'plan']
META = '/tmp/fixture.sock\t100\t%1\t200\t2\t0\t7\t1\tagy\t0\t17:100:%1:$7:@8:200:2:7:80:24:0:0:0'


def test_runpy_and_import_share_the_physical_sibling_without_telemetry(tmp_path):
    bridge = Path(submission.__file__).resolve().parent
    for name in ('pane_submission.py', 'pane_submission_core.py'):
        (tmp_path / name).write_bytes((bridge / name).read_bytes())
    subprocess.run([sys.executable, '-I', '-S', '-B', '-c', """
import sys
# Python 3.14's pathlib also probes for optional fcntl support.
sys.modules['fcntl'] = None
import runpy
original = sys.path[:]
loaded = runpy.run_path('pane_submission.py')
assert sys.path == original
sys.path.insert(0, '.')
import pane_submission
assert sys.path == ['.', *original]
assert loaded['_core'] is pane_submission._core
assert 'mobile_input' not in sys.modules and 'question_screen' not in sys.modules
"""], check=True, cwd=tmp_path, env={})


def test_missing_or_broken_sibling_cannot_use_another_checkouts_core(tmp_path):
    facade = tmp_path / 'pane_submission.py'
    facade.write_bytes(Path(submission.__file__).read_bytes())
    with pytest.raises(ImportError, match='pane_submission_core.py'):
        runpy.run_path(str(facade))
    core = tmp_path / 'pane_submission_core.py'
    core.write_text('import sys\nassert __name__ in sys.modules\nraise RuntimeError("broken core")\n')
    with pytest.raises(RuntimeError, match='broken core'):
        runpy.run_path(str(facade))
    assert not any(getattr(module, '__file__', None) == str(core) for module in list(sys.modules.values()))


@pytest.mark.parametrize('answer,allowed', [(False, True), (True, False), (None, False)])
def test_injected_question_checks_see_only_the_surrounding_screen(monkeypatch, answer, allowed):
    monkeypatch.setitem(sys.modules, 'question_screen', None)
    seen = []

    def check(chrome):
        seen.append(chrome)
        return answer

    assert submission.frame(META, ROWS, '%1', steer_question_blocked=check).draft == 'draft'
    assert not seen
    view = submission.frame(META + '\t', ROWS, '%1', steer=True, steer_question_blocked=check)
    retry = submission.agy_spinner_screen(ROWS, ROWS, 2, has_question_screen=check)
    assert seen == ['\n'.join([ROWS[0], RULE, RULE, 'plan'])] * 2
    assert view.steer_editor is allowed and view.native_queue_ready is allowed
    assert (retry is not None) is allowed


def test_known_menu_blocks_steer_but_is_not_a_spinner_question():
    rows = [*ROWS, 'Allow this read outside the working directories?']
    view = submission.frame(META + '\t', rows, '%1', steer=True)
    assert view.running and not view.steer_editor and not view.native_queue_ready
    assert submission.agy_spinner_screen(rows, rows, 2) is not None


def test_omitted_checks_resolve_at_call_time_but_none_blocks(monkeypatch):
    monkeypatch.setitem(sys.modules, 'question_screen', None)
    monkeypatch.setattr(submission, '_steer_question_blocked', lambda chrome: False)
    monkeypatch.setattr(submission, '_has_question_screen', lambda chrome: False)
    assert submission.frame(META + '\t', ROWS, '%1', steer=True).steer_editor
    assert submission.agy_spinner_screen(ROWS, ROWS, 2) is not None
    view = submission.frame(META + '\t', ROWS, '%1', steer=True, steer_question_blocked=None)
    assert not view.steer_editor and not view.native_queue_ready
    assert submission.agy_spinner_screen(ROWS, ROWS, 2, has_question_screen=None) is None


def test_process_checks_resolve_the_current_observer(monkeypatch):
    view = submission.frame(META, ROWS, '%1')
    process = dict(pid=200, uid=os.getuid(), group=200, foreground=200, tty=42, birth='now', executable='/bin/agy')

    class Observer:
        def process(self, pid, *, terminal):
            assert pid == 200 and terminal
            return process

    monkeypatch.setitem(sys.modules, 'mobile_input', SimpleNamespace(OSObserver=Observer))
    expected = (200, 'now', 'now', '/bin/agy')
    assert submission.foreground_job(view, 'agy') == submission.steer_process(view) == expected

    class NewObserver:
        def process(self, pid, *, terminal):
            assert pid == 200 and terminal
            return replacement

    replacement = dict(process, birth='later')
    monkeypatch.setitem(sys.modules, 'mobile_input', SimpleNamespace(OSObserver=NewObserver))
    expected = (200, 'later', 'later', '/bin/agy')
    assert submission.foreground_job(view, 'agy') == submission.steer_process(view) == expected
    replacement = None
    assert submission.foreground_job(view, 'agy') is None
    assert submission.steer_process(view) is None


@pytest.mark.parametrize('error', [KeyError, TypeError])
def test_unreadable_observer_data_cannot_prove_a_darwin_executable(monkeypatch, error):
    class Observer:
        def process(self, pid, *, terminal):
            raise error

    monkeypatch.setitem(sys.modules, 'mobile_input', SimpleNamespace(OSObserver=Observer))
    monkeypatch.setattr(sys, 'platform', 'darwin')
    assert submission._process_executable(200) == ''


@pytest.mark.parametrize('comm,expected', [
    ('mainthread', True),
    ('node-mainthread', True),
    ('other-mainthread', False),
])
def test_editor_process_accepts_linux_node26_mainthread_name(monkeypatch, comm, expected):
    monkeypatch.setattr(submission._core, 'process_argv',
                        lambda pid: ['node', '/fixture/node_modules/@deepseek-ai/dsh/lib/bin.js'])
    assert submission._editor_process('dsh', 200, comm) is expected
