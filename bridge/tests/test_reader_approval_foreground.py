"""Reader approvals require the shell's live foreground editor."""
import contextlib
import json
from dataclasses import replace
import os
from types import SimpleNamespace

import pytest

import control_server
import mobile_input
import orrery_backend as backend
import pane_submission as submission
from test_mobile_input import bridge_fixture
from test_reader_approval import COMMAND as CODEX_COMMAND, MCP, CHOICE3, RUNNING, hermes_approval
from test_reader_approval_folded import ready_record, screen


PANE = '%3'
SHELL_PID = 5100
EDITOR_PID = 5200
TTY = 'pts/42'
COMMAND = 'echo fixture'
DIALOG = screen(folded=False, command=[COMMAND])


@pytest.fixture
def foreground(monkeypatch, tmp_path):
    bridge = bridge_fixture(tmp_path)
    state = SimpleNamespace(
        pane_pid=SHELL_PID, editor_pid=EDITOR_PID, birth='editor-first',
        parent=SHELL_PID, group=EDITOR_PID, tty=TTY, pane_tty=TTY, comm='9.8.7',
        editor_state='S+', uid=os.getuid(), input=True, ambiguous=False,
        replace_during_capture=False, replace_on_send=None, wrapped_capture=False,
        sent=[], width='80', height='24', dialog=DIALOG, shell='zsh', program='claude-code', provider='anthropic',
    )

    def processes(*_):
        shell = f'{SHELL_PID} 1 {SHELL_PID} {state.editor_pid} {TTY} Ss zsh'
        editor = (f'{state.editor_pid} {state.parent} {state.group} {state.editor_pid} '
                  f'{state.tty} {state.editor_state} {state.comm}')
        if state.ambiguous:
            editor += f'\n{EDITOR_PID + 1} {SHELL_PID} {state.group} {state.editor_pid} {TTY} S+ claude'
        return shell + '\n' + editor

    def process(_, pid, terminal=False):
        if pid == SHELL_PID:
            return dict(pid=pid, uid=os.getuid(), comm='zsh', birth='shell-first')
        if pid == state.editor_pid and state.birth is not None:
            return dict(pid=pid, uid=state.uid, comm=state.comm, birth=state.birth,
                        executable='/fixture/claude/versions/9.8.7')
        return None

    monkeypatch.setattr(submission, 'sys', SimpleNamespace(platform='darwin'))
    monkeypatch.setattr(submission._core, 'sys', SimpleNamespace(platform='darwin'))
    monkeypatch.setattr(submission._core, 'process_columns', processes)
    monkeypatch.setattr(submission._core, 'editor_has_terminal_input', lambda *_: state.input)
    monkeypatch.setattr(mobile_input.OSObserver, 'process', process)

    async def command(args, *, limit=65536, observe_pane=None):
        if args[0] == 'capture-pane':
            if state.wrapped_capture and state.replace_during_capture:
                state.birth = 'editor-replaced'
            lines = state.dialog.splitlines()
            return lines if observe_pane is None else (lines, bridge._approval_generation(observe_pane))
        assert args[:3] == ['display-message', '-p', '-t']
        pane, fields = args[3:]
        state.wrapped_capture = '#{pane_tty}' in fields
        metadata = {
            'session_id': '$2', 'session_name': bridge.config.session,
            'pane_id': pane, 'pane_pid': str(state.pane_pid), 'pane_tty': '/dev/' + state.pane_tty,
            'pane_width': state.width, 'pane_height': state.height, 'pane_in_mode': '0',
            'alternate_on': '0', 'pane_current_command': state.shell, 'pane_dead': '0',
        }
        return ['\t'.join(metadata[name[2:-1]] for name in fields.split('\t'))]

    def admit(_, args, **kwargs):
        if args[0] == 'send-keys' and state.replace_on_send:
            setattr(state, *state.replace_on_send)

    async def write(payload, *, before_first=None):
        if before_first:
            before_first()
        state.sent.append(payload)
        bridge._pending_blocks.popleft().set_result(control_server.CommandResult(True, []))

    async def capture(*args, **kwargs):
        return SimpleNamespace(lines=DIALOG.splitlines())

    async def roster(_):
        return {'agents': [dict(name=bridge.config.session, program=state.program,
                               provider=state.provider, running=True)]}

    async def record(_, _bridge, pane):
        assert pane == PANE
        return ready_record(COMMAND)

    bridge._approval_command_locked = command
    bridge._read_ready = lambda: None
    bridge._write_master = write
    bridge.capture_mobile_preview = capture
    monkeypatch.setattr(control_server, 'admit_command', admit)
    monkeypatch.setattr(backend, 'conversation_live_agents', roster)
    monkeypatch.setattr(backend, 'approval_record', record)
    return bridge, state


class Desktop:
    def __init__(self, bridge):
        self.name = bridge.config.session
        self.manager = backend.SessionBridgeManager('tmux')
        self.manager.states[self.name] = SimpleNamespace(bridge=bridge)
        self.messages = []
        bridge.send_json = self.send_json

    async def send_json(self, peer, value):
        assert peer is self
        self.messages.append(value)

    async def request(self, kind, pane=PANE, **fields):
        await self.manager.handle_message(
            self, {self.name}, dict(type='approval-' + kind, paneId=pane, **fields),
            approval_request=object(),
        )
        return self.messages[-1]

    async def review(self):
        return await self.request('inspect')

    async def submit(self, view, choice=2):
        return (await self.request('answer', token=view['token'], choice=choice, operation='fixture'))['state']


@pytest.fixture(params=['linux', 'darwin'])
def shell_editor(foreground, request, monkeypatch):
    bridge, state = foreground
    state.program, state.provider = 'codex', 'openai'
    state.shell = 'bash' if request.param == 'linux' else 'zsh'
    state.dialog, state.pane_tty = CODEX_COMMAND, 'null'
    state.image, state.npm, state.missing = 'codex', False, False
    monkeypatch.setattr(submission.sys, 'platform', request.param)
    monkeypatch.setattr(submission._core.sys, 'platform', request.param)
    import backend_lifecycle
    state.argv = ['python3', 'unrelated.py', 'hermes']
    monkeypatch.setattr(submission, '_process_argv', lambda pid: state.argv)
    monkeypatch.setattr(backend_lifecycle, '_darwin_argv', lambda pid: state.argv)
    node = EDITOR_PID - 1

    def children(pid):
        if pid == SHELL_PID and state.npm:
            return [node]
        if pid != (node if state.npm else SHELL_PID) or state.missing:
            return []
        return [EDITOR_PID, EDITOR_PID + 1] if state.ambiguous else [EDITOR_PID]

    def process(_, pid, terminal=False):
        if pid == SHELL_PID:
            parent, image, birth = 1, state.shell, 'shell'
        elif pid == node:
            parent, image, birth = SHELL_PID, 'node', 'npm'
        elif state.birth:
            parent, image, birth = node if state.npm else SHELL_PID, state.image, state.birth
        else:
            return None
        return dict(pid=pid, ppid=parent, uid=os.getuid() if pid == SHELL_PID else state.uid,
                    comm=image, executable='/fixture/' + image, birth=birth,
                    group=state.group, foreground=EDITOR_PID, tty=os.stat('/dev/null').st_rdev)

    def processes(*_):
        rows = []
        for pid in [SHELL_PID, *children(SHELL_PID), *(children(node) if state.npm else [])]:
            row = process(None, pid)
            if row:
                rows.append(f"{pid} {row['ppid']} {state.group} {EDITOR_PID} null S+ {row['comm']}")
        return '\n'.join(rows)

    monkeypatch.setattr(mobile_input.OSObserver, 'process', process)
    monkeypatch.setattr(submission, '_darwin_child_pids', children)
    monkeypatch.setattr(submission._core, 'process_columns', processes)
    return bridge, state


@pytest.mark.asyncio
@pytest.mark.parametrize('npm', [False, True])
@pytest.mark.parametrize('dialog,kind,key', [(CODEX_COMMAND, 'command', b'y'), (MCP, 'mcp', b'Enter')])
async def test_wrapped_codex_approval(shell_editor, npm, dialog, kind, key):
    bridge, state = shell_editor
    state.npm, state.dialog = npm, dialog
    if npm:
        state.image = 'codex-aarch64-apple-darwin'
    client = Desktop(bridge)
    view = await client.review()
    assert view['state'] == 'ready' and view['kind'] == kind
    result = await client.request('answer', token=view['token'], choice=1, operation='fixture')
    assert result['state'] == 'sent' and len(state.sent) == 1
    assert state.sent[0].endswith(key + b'\n')


@pytest.mark.asyncio
@pytest.mark.parametrize('height,history', [
    (42, '  >_ OpenAI Codex (v0.179.0)\n     ~/fixture/ws\n\n  Tip: ...\n\n\n› Run the fixture.'),
    (24, '  >_ OpenAI Codex (v0.179.0)\n     ~/fixture/ws\n\n  Tip: ...\n\n› Run the fixture.'),
    (24, '• Previous step completed.'),
])
async def test_wrapped_codex_command_after_history(shell_editor, height, history):
    bridge, state = shell_editor
    state.width, state.height = '140', str(height)
    state.dialog = history + '\n\n\n' + RUNNING + '\n\n\n  ' + CODEX_COMMAND
    state.dialog = '\n' * (height - len(state.dialog.splitlines())) + state.dialog
    client = Desktop(bridge)
    view = await client.review()
    assert view['state'] == 'ready' and view['kind'] == 'command'
    result = await client.request('answer', token=view['token'], choice=3, operation='fixture')
    assert result['state'] == 'sent' and len(state.sent) == 1 and state.sent[0].endswith(b' Escape\n')


@pytest.mark.asyncio
async def test_wrapped_codex_history_still_binds_the_approval(shell_editor):
    bridge, state = shell_editor
    state.dialog = '› First request\n' + RUNNING + '\n' + CODEX_COMMAND
    client = Desktop(bridge)
    view = await client.review()
    state.dialog = state.dialog.replace('First request', 'Other request')
    assert await client.submit(view) == 'changed'
    assert not state.sent


@pytest.fixture(params=['codex', 'hermes'])
def wrapped(shell_editor, request):
    bridge, state = shell_editor
    if request.param == 'hermes':
        state.program = state.image = 'hermes'
        state.dialog = hermes_approval()
    return bridge, state


@pytest.mark.asyncio
@pytest.mark.parametrize('argv', [None, ['python3', '/fixture/bin/hermes'], ['Python', '-m', 'hermes_cli.main']])
async def test_wrapped_hermes_approval(shell_editor, argv):
    bridge, state = shell_editor
    state.program, state.dialog = 'hermes', hermes_approval()
    state.image, state.argv = (argv[0] if argv else 'hermes'), argv
    client = Desktop(bridge)
    view = await client.review()
    assert view['state'] == 'ready' and view['harness'] == 'hermes'
    result = await client.request('answer', token=view['token'], choice=1, operation='fixture')
    assert result['state'] == 'sent' and len(state.sent) == 1
    assert state.sent[0].endswith(b'Enter\n')


@pytest.mark.asyncio
@pytest.mark.parametrize('field,value', [
    ('image', 'python3'), ('pane_tty', 'invalid'),
    ('missing', True), ('ambiguous', True), ('image', 'node'), ('image', 'sleep'),
    ('uid', -1), ('birth', None), ('group', SHELL_PID), ('replace_during_capture', True),
    ('dialog', CHOICE3.replace('  3. No', '  4. No')), ('dialog', 'Unknown screen'),
])
async def test_unproven_editor_never_offers_keys(wrapped, field, value):
    bridge, state = wrapped
    setattr(state, field, value)
    view = await Desktop(bridge).review()
    assert 'token' not in view and not state.sent


@pytest.mark.asyncio
@pytest.mark.parametrize('change', [('birth', 'new'), ('image', 'node'), ('ambiguous', True),
                                    ('pane_pid', SHELL_PID + 1)])
async def test_wrapped_editor_rechecked_before_send(wrapped, change):
    bridge, state = wrapped
    client = Desktop(bridge)
    view = await client.review()
    state.replace_on_send = change
    result = await client.request('answer', token=view['token'], choice=1, operation='fixture')
    assert result['state'] in {'refused', 'changed', 'terminal'}
    assert not state.sent


@pytest.mark.asyncio
async def test_wrapped_approval_does_not_retry_a_redraw(wrapped):
    bridge, state = wrapped
    client = Desktop(bridge)
    view = await client.review()

    def redraw():
        bridge._approval_revisions[PANE] = bridge._approval_revisions.get(PANE, 0) + 1

    bridge._read_ready = redraw
    result = await client.request('answer', token=view['token'], choice=1, operation='fixture')
    assert result['state'] in {'refused', 'terminal'}
    assert not state.sent


class Phone:
    def __init__(self, bridge):
        self.name = bridge.config.session

        class Resolver:
            def read(self, target, pane, deadline):
                return {'session': bridge.config.session, 'pane_id': pane,
                        'incarnation': bridge._incarnation, 'height': 24}

            @contextlib.contextmanager
            def admission(self, row, deadline):
                yield row['proof']

        async def get_bridge(name):
            return bridge if name == self.name else None

        self.coordinator = mobile_input.InputCoordinator(
            Resolver(), get_bridge, enabled=True,
            approval_for=lambda target: backend.approval_coordinator(object(), target),
        )
        self.scope = dict(contract=mobile_input.CONTRACT, owner='fixture@example.invalid',
                          reader_epoch='a' * 32, epoch=self.coordinator.epoch)

    async def review(self):
        targets = await self.coordinator.request('targets', dict(self.scope, name=self.name))
        assert len(targets['targets']) == 1
        self.choice = targets['targets'][0]['choice']
        preview = await self.coordinator.request('preview', dict(self.scope, choice=self.choice))
        self.revision = preview['target']['revision']
        return preview.get('approval', {'state': 'terminal'})

    async def submit(self, view, choice=2):
        prepared = await self.coordinator.request('prepare', dict(
            self.scope, choice=self.choice, revision=self.revision, text=view['choices'][choice - 1]['label'],
            question={'token': view['token'], 'choice': choice},
        ))
        receipt = await self.coordinator.request('commit', dict(
            self.scope, intent=prepared['intent'], confirmation=prepared['confirmation'],
        ))
        return receipt['state']


@pytest.mark.asyncio
@pytest.mark.parametrize('surface', [Desktop, Phone], ids=['desktop', 'phone'])
@pytest.mark.parametrize('change', ['none', 'pid-reused', 'foreground-replaced', 'before-keys', 'pane-replaced'])
async def test_reader_binds_the_approval_to_the_live_editor(foreground, surface, change):
    bridge, state = foreground
    client = surface(bridge)
    try:
        view = await client.review()
        assert view['state'] == 'ready' and view['body'] == COMMAND
        if change == 'pid-reused':
            state.birth = 'editor-replaced'
        elif change == 'foreground-replaced':
            state.editor_pid += 1
            state.group = state.editor_pid
        elif change == 'before-keys':
            state.replace_on_send = ('birth', 'editor-replaced')
        elif change == 'pane-replaced':
            state.replace_on_send = ('pane_pid', SHELL_PID + 1)
        result = await client.submit(view)
        if change == 'none':
            assert result == ('sent' if surface is Desktop else 'accepted')
            assert len(state.sent) == 1 and state.sent[0].endswith(b'Down Enter\n')
        else:
            assert result in {'refused', 'changed'}
            assert not state.sent
    finally:
        if surface is Phone:
            client.coordinator.close()


@pytest.mark.asyncio
@pytest.mark.parametrize('property,value', [
    ('comm', 'sleep'), ('group', SHELL_PID), ('tty', 'pts/43'), ('pane_tty', 'pts/43'),
    ('editor_state', 'T'), ('editor_state', 'Z'), ('parent', 1), ('input', False),
    ('uid', -1), ('birth', None), ('ambiguous', True), ('replace_during_capture', True),
])
async def test_unproven_foreground_keeps_the_shell_on_terminal_review(foreground, property, value):
    bridge, state = foreground
    setattr(state, property, value)
    view = await Desktop(bridge).review()
    assert view['state'] == 'terminal' and 'token' not in view
    assert not state.sent


@pytest.mark.asyncio
async def test_nonprimary_split_cannot_reuse_the_primary_foreground(foreground):
    bridge, state = foreground
    bridge.panes['%4'] = replace(bridge.panes[PANE], pane_id='%4', pane_index='1')
    client = Desktop(bridge)
    assert (await client.review())['state'] == 'ready'
    view = await client.request('inspect', pane='%4')
    assert view['state'] == 'terminal' and 'token' not in view
    assert not state.sent


# dsh 0.16.1, anonymized; status truncation is outside the request.
DSH = """    Bash(touch /var/tmp/fixture/probe.txt)
   ⎿ Running… (0s)

  ● Reading… (2s · ↓ ↑ 18.2k · ↓ 0 tokens · thinking)

    ─────────────────────── Awaiting approval · bash ───────────────────────

      touch /var/tmp/fixture/probe.txt
    Allow this operation with danger-full-access permissions: The user asked
    me to create /var/tmp/fixture/probe.txt, which is outside the
    session workspace, so it needs unsandboxed execution approval.
    Allow this operation?


    ❯1. Yes, allow once
     2. No

    ↑/↓ select · Enter confirm · Esc reject
                                                                18k/1.0M 1.8%
   deepseek-… · h… · cache 6 · ≈¥0.01 … ·project…       ctx 1.8% (18k/1.0m)
   esc to interrupt"""


@pytest.fixture
def dsh_editor(shell_editor):
    bridge, state = shell_editor
    state.program, state.provider, state.image = 'dsh', 'dsh', 'node'
    state.argv = ['node', '/fixture/node_modules/@deepseek-ai/dsh/lib/bin.js']
    state.dialog = DSH
    return bridge, state


@pytest.mark.asyncio
@pytest.mark.parametrize('surface', [Desktop, Phone])
@pytest.mark.parametrize('selected,choice', [(1, 1), (1, 2), (2, 1), (2, 2)])
@pytest.mark.parametrize('chinese', [False, True])
async def test_dsh_two_choices(dsh_editor, surface, selected, choice, chinese, monkeypatch):
    bridge, state = dsh_editor
    if selected == 2:
        state.dialog = DSH.replace('❯1.', ' 1.').replace(' 2. No', '❯2. No')
    if chinese:
        state.dialog = (state.dialog.replace('Awaiting approval', '⏳ 等待审批')
                        .replace('Allow this operation?', '要允许这次操作吗？')
                        .replace('Yes, allow once', '允许（仅本次）').replace('2. No', '2. 拒绝')
                        .replace('select · Enter confirm · Esc reject', '选择 · Enter 确认 · Esc 拒绝'))
    client = surface(bridge)
    try:
        view = await client.review()
        assert view['state'] == 'ready' and view['body'] == 'touch /var/tmp/fixture/probe.txt'
        assert view['selected'] == selected and view['default'] == 1
        assert view['reason'].splitlines() == [
            'Allow this operation with danger-full-access permissions: The user asked',
            'me to create /var/tmp/fixture/probe.txt, which is outside the',
            'session workspace, so it needs unsandboxed execution approval.',
        ]
        labels = ['允许（仅本次）', '拒绝'] if chinese else ['Yes, allow once', 'No']
        assert [option['label'] for option in view['choices']] == labels
        if surface is Phone and os.environ.get('ORRERY_TEST_TELEMETRY_ROOT'):
            monkeypatch.syspath_prepend(os.environ['ORRERY_TEST_TELEMETRY_ROOT'])
            from dashboard.mobile_input import _checked_approval
            _checked_approval(view)
        state.dialog = state.dialog.replace('Reading… (2s', 'Reading… (3s')
        assert await client.submit(view, choice) == ('sent' if surface is Desktop else 'accepted')
        move = {0: b'', 1: b'Down ', -1: b'Up '}[choice - selected]
        assert len(state.sent) == 1 and state.sent[0].endswith(b' ' + move + b'Enter\n')
        assert bool(move) == (b'Down ' in state.sent[0] or b'Up ' in state.sent[0])
    finally:
        if surface is Phone:
            client.coordinator.close()


@pytest.mark.asyncio
@pytest.mark.parametrize('field,value', [
    ('argv', ['node']), ('argv', ['node', 'other.js']), ('ambiguous', True),
    ('missing', True), ('replace_during_capture', True),
])
async def test_dsh_unverified_editor(dsh_editor, field, value):
    bridge, state = dsh_editor
    setattr(state, field, value)
    assert 'token' not in await Desktop(bridge).review()
    assert not state.sent


@pytest.mark.asyncio
@pytest.mark.parametrize('change', ['reason', 'birth'])
async def test_dsh_recheck(dsh_editor, change):
    bridge, state = dsh_editor
    state.image = 'dsh'
    client = Desktop(bridge)
    view = await client.review()
    if change == 'reason':
        state.dialog = DSH.replace('unsandboxed', 'different')
    else:
        state.replace_on_send = ('birth', 'replaced')
    assert await client.submit(view) in ('changed', 'refused')
    assert not state.sent


@pytest.mark.asyncio
@pytest.mark.parametrize('field', ['touch', 'unsandboxed'])
async def test_dsh_phone_masks_body_and_wrapped_reason(dsh_editor, field):
    bridge, state = dsh_editor
    state.dialog = DSH.replace(field, 'token=fixture123456789')
    client = Phone(bridge)
    try:
        card = await client.review()
        assert card['state'] == 'terminal' and 'complete request' in card['message']
        assert 'token' not in card and 'choices' not in card
        assert 'fixture123456789' not in str(card)
        assert not state.sent
    finally:
        client.coordinator.close()


@pytest.mark.asyncio
@pytest.mark.parametrize('wrapped', ['Bearer\nfixture123', 'token=abc\ndef', 'to\nken=fixture123'])
async def test_dsh_phone_hides_entire_reason_for_split_secret(dsh_editor, wrapped):
    bridge, state = dsh_editor
    state.dialog = DSH.replace('unsandboxed', wrapped)
    client = Phone(bridge)
    try:
        card = await client.review()
        assert card['state'] == 'terminal' and card['reason'] == ''
        assert 'token' not in card and 'choices' not in card
        assert all(part not in str(card) for part in ('fixture123', 'abc', 'def'))
        assert not state.sent
    finally:
        client.coordinator.close()


@pytest.mark.asyncio
@pytest.mark.parametrize('surface', [Desktop, Phone])
@pytest.mark.parametrize('case', [
    'one', 'two', 'limit', 'body', 'reason', 'selection', 'foreground', 'layout',
    'harness', 'invalid', 'incomplete', 'ack', 'timeout',
])
async def test_dsh_timer_before_first_byte(dsh_editor, surface, case):
    bridge, state = dsh_editor
    client = surface(bridge)
    try:
        view = await client.review()
        coordinator = bridge._approval_coordinator
        attempts = []
        send = bridge.approval_keys_locked

        async def counted(pane, keys, **kwargs):
            attempts.append(tuple(keys))
            await send(pane, keys, **kwargs)
            if case == 'ack':
                raise RuntimeError('missing acknowledgement')
            if case == 'timeout':
                raise TimeoutError

        def redraw():
            if len(attempts) > {'two': 2, 'limit': 3}.get(case, 1):
                return
            bridge._approval_revisions[PANE] = bridge._approval_revisions.get(PANE, 0) + 1
            state.dialog = DSH.replace('Reading… (2s', f'Reading… ({2 + len(attempts)}s')
            if case == 'body':
                state.dialog = state.dialog.replace('probe.txt', 'other.txt')
            elif case == 'reason':
                state.dialog = state.dialog.replace('unsandboxed', 'different')
            elif case == 'incomplete':
                state.dialog = state.dialog.replace('Esc reject', 'Esc…')
            elif case == 'selection':
                state.dialog = state.dialog.replace('❯1.', ' 1.').replace(' 2. No', '❯2. No')
            elif case == 'foreground':
                state.birth = 'new-editor'
            elif case == 'harness':
                state.program = 'codex'
            elif case == 'invalid':
                if surface is Phone:
                    client.coordinator.clock = lambda: float('inf')
                else:
                    coordinator.tokens.pop(view['token'])

        async def capture(*args, **kwargs):
            snapshot = await original_capture(*args, **kwargs)
            if case == 'layout' and attempts:
                bridge._approval_layout_revision += 1
            return snapshot

        original_capture = bridge.approval_capture_locked
        bridge.approval_capture_locked = capture
        bridge.approval_keys_locked = counted
        bridge._read_ready = redraw
        outcome = await client.submit(view, 2 if surface is Desktop else 1)
        receipt = next(iter(coordinator.receipts.values()))
        if case in ('one', 'two', 'ack', 'timeout'):
            assert len(attempts) == (3 if case == 'two' else 2)
            assert len(set(attempts)) == 1 and len(state.sent) == 1
            assert state.sent[0].endswith(b' Down Enter\n' if surface is Desktop else b' Enter\n')
            if case in ('ack', 'timeout'):
                assert outcome == 'unknown'
            else:
                assert outcome == ('sent' if surface is Desktop else 'accepted')
            if surface is Phone:
                assert sum(map(len, client.coordinator.rates.values())) == 1
        else:
            assert not state.sent and PANE not in coordinator.answered
            assert len(attempts) == (3 if case == 'limit' else 1)
            if case in ('limit', 'invalid'):
                assert receipt['state'] == outcome == 'refused'
            else:
                assert receipt['state'] == 'changed' and view['token'] not in coordinator.tokens
                assert outcome == ('changed' if surface is Desktop else 'refused')
    finally:
        if surface is Phone:
            client.coordinator.close()


@pytest.mark.asyncio
@pytest.mark.parametrize('surface', [Desktop, Phone])
@pytest.mark.parametrize('case,captures', [
    ('before-end', 1), ('recover', 4), ('exhaust', 6), ('layout', 1),
    ('metadata', 1), ('foreground', 1), ('unavailable', 1),
])
async def test_dsh_retry_capture_boundary(dsh_editor, surface, case, captures):
    bridge, state = dsh_editor
    client = surface(bridge)
    try:
        view = await client.review()
        coordinator = bridge._approval_coordinator
        command = bridge._approval_command_locked
        observed = []

        def tick():
            bridge._approval_revisions[PANE] = bridge._approval_revisions.get(PANE, 0) + 1

        def first_byte():
            if not observed:
                tick()  # Require a fresh wrapped capture before any input.

        async def race(args, **kwargs):
            if args[0] != 'capture-pane' or not bridge._approval_revisions.get(PANE):
                return await command(args, **kwargs)
            observed.append(kwargs.get('observe_pane'))
            if case == 'unavailable':
                raise RuntimeError('capture unavailable')
            if case == 'before-end':
                tick()
            result = await command(args, **kwargs)
            if case == 'layout':
                bridge._approval_layout_revision += 1
            elif case == 'metadata':
                state.width = '100'
            elif case == 'foreground':
                state.birth = 'different'
            elif case == 'exhaust' or (case == 'recover' and len(observed) <= 3):
                tick()  # After %end: never substitute the current generation.
            return result

        bridge._read_ready = first_byte
        bridge._approval_command_locked = race
        outcome = await client.submit(view)
        assert observed == [PANE] * captures
        if case in ('before-end', 'recover'):
            assert outcome == ('sent' if surface is Desktop else 'accepted')
            assert len(state.sent) == 1 and state.sent[0].endswith(b' Down Enter\n')
        else:
            assert not state.sent and PANE not in coordinator.answered
            receipt = next(iter(coordinator.receipts.values()))
            if case in ('unavailable', 'exhaust'):
                assert outcome == receipt['state'] == 'refused'
                log = bridge.config.history_dir / 'approval-actions.jsonl'
                reason = 'target_unavailable' if case == 'unavailable' else 'screen_revision_changed'
                assert json.loads(log.read_text().splitlines()[-1])['refusal_reason'] == reason
            else:
                assert receipt['state'] == 'changed' and view['token'] not in coordinator.tokens
    finally:
        if surface is Phone:
            client.coordinator.close()


@pytest.mark.asyncio
@pytest.mark.parametrize('surface', [Desktop, Phone])
@pytest.mark.parametrize('case', [
    'timer', 'body', 'reason', 'selection', 'layout', 'foreground', 'entry', 'ancestor', 'output',
])
async def test_dsh_timer_during_send_admission(dsh_editor, surface, case, monkeypatch):
    bridge, state = dsh_editor
    client = surface(bridge)
    try:
        view = await client.review()
        coordinator = bridge._approval_coordinator
        command = bridge._approval_command_locked
        admissions, final = [], []

        def tick():
            bridge._approval_revisions[PANE] = bridge._approval_revisions.get(PANE, 0) + 1

        def admit(_, args, **kwargs):
            if args[0] == 'send-keys':
                admissions.append(tuple(args))
                tick()
                state.dialog = DSH.replace('Reading… (2s', f'Reading… ({2 + len(admissions)}s')

        async def capture(args, **kwargs):
            if args[0] != 'capture-pane' or len(admissions) < 2 or len(final) == len(admissions) - 1:
                return await command(args, **kwargs)
            final.append((args, kwargs.get('observe_pane')))
            if case == 'body':
                state.dialog = state.dialog.replace('touch', 'rm')
            elif case == 'reason':
                state.dialog = state.dialog.replace('unsandboxed', 'different')
            elif case == 'selection':
                state.dialog = state.dialog.replace('❯1.', ' 1.').replace(' 2. No', '❯2. No')
            elif case == 'layout':
                bridge._approval_layout_revision += 1
            result = await command(args, **kwargs)
            if case == 'foreground':
                state.birth = 'replaced'
            elif case == 'entry':
                state.argv[1] = '/other' + state.argv[1]
            elif case == 'ancestor':
                state.npm = True
            return result

        monkeypatch.setattr(control_server, 'admit_command', admit)
        bridge._approval_command_locked = capture
        if case == 'output':
            bridge._read_ready = tick
        outcome = await client.submit(view, 2 if surface is Desktop else 1)
        count = 2 if case == 'output' else 1
        assert final == [(['capture-pane', '-p', '-J', '-t', PANE], PANE)] * count
        assert len(admissions) == count + 1
        if case == 'timer':
            assert outcome == ('sent' if surface is Desktop else 'accepted')
            assert len(state.sent) == 1 and state.sent[0].endswith(b' Enter\n')
        else:
            assert not state.sent and PANE not in coordinator.answered
            if case in ('body', 'reason', 'selection'):
                assert next(iter(coordinator.receipts.values()))['state'] == 'changed'
                assert view['token'] not in coordinator.tokens
            else:
                assert outcome in ('changed', 'refused')
        if surface is Phone:
            assert sum(map(len, client.coordinator.rates.values())) == 1
    finally:
        if surface is Phone:
            client.coordinator.close()
