"""Antigravity MCP approvals and questions as Reader and phone cards.

The fixtures are screens of a real Antigravity pane at 80, 50 and 36 columns,
with personal paths and agent names replaced.
"""
import asyncio
import os
import subprocess
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

import mobile_input as mobile
import reader_approval
from question_screen import AGY_MULTIPLE, AGY_SINGLE, command_matches, parse_cancel_only, question_candidate
from reader_approval import ApprovalCoordinator, parse_screen
from test_mobile_input import bridge_fixture, phone_approval_http


FIXTURES = Path(__file__).parent / 'fixtures'
MCP = {size: (FIXTURES / f'agy_mcp_{size}.txt').read_text() for size in ('80x24', '50x30', '36x40')}
QUESTIONS = {size: (FIXTURES / f'agy_question_{size}.txt').read_text() for size in ('80x24', '36x40')}
LIMIT = (FIXTURES / 'agy_limit_80x24.txt').read_text()
TOOL = 'orrery-mail/summarize_thread'
# What Antigravity draws below its conversation while no menu is open.
EDITOR = '\n' + '─' * 40 + '\n>\n' + '─' * 40 + '\n? for shortcuts\n'


def focus(screen, number):
    return screen.replace('> 1. ', '  1. ').replace(f'  {number}. ', f'> {number}. ')


# Anonymized Antigravity 1.6.5 menu. The older captures omit the heading.
SHELL = 'Command\n' + '─' * 80 + """
Requesting permission for:
   echo agy-capture-probe
Run this command?
> 1. Yes, run command
  2. Yes, and always allow in this conversation for commands that start with 'echo'
  3. Yes, and always allow for commands that start with 'echo' (Persist to settings.json)
  4. No, cancel
  ↑/↓ Navigate · tab Amend · ctrl+g edit/expand command
esc to cancel                         accept-edits · Gemini Helium · low
"""


@pytest.mark.parametrize('screen', [SHELL, SHELL.replace(' · ctrl+g', ' ·\nctrl+g'),
                                    MCP['80x24'], QUESTIONS['80x24'], QUESTIONS['36x40'], LIMIT])
def test_agy_167_lowercase_key_hints_preserve_card(screen):
    old = parse_screen(screen, 'agy', 'agy')
    assert old
    lower = '\n'.join(row.lower() if '↑/↓' in row or 'ctrl+g' in row else row
                      for row in screen.splitlines())
    assert lower != screen.rstrip('\n')
    assert parse_screen(lower, 'agy', 'agy') == old
    assert parse_screen(lower.replace('↑/↓', '↑↓'), 'agy', 'agy') is None


def test_reader_observes_both_agy_hint_styles():
    source = (FIXTURES.parent.parent / 'reader_approval.js').read_text()
    candidate = source.split('row.candidate=', 1)[1].split(';', 1)[0]
    subprocess.run(['node', '-e', """
        const LOCALIZED_QUESTION_HINTS = [];
        const matches = text => """ + candidate + """;
        for (const hint of ['↑/↓ Navigate · enter Select · esc Skip',
                            '↑/↓ Navigate · space Toggle · enter Submit · esc Skip',
                            'enter Submit · esc Back']) {
          if (!matches(hint) || !matches(hint.toLowerCase()) || matches(hint.replaceAll(' · ', ' ')))
            throw Error(hint);
        }
    """], check=True)


@pytest.mark.parametrize('screen', [
    SHELL.replace('probe', '…'), SHELL.replace('probe', '...'),
    SHELL.replace('probe', '\x1b[0m'), SHELL.replace('probe', '\tmore'),
    SHELL.replace('probe', 'probe\n  + 2 more lines'),
    SHELL.replace('probe', 'probe\n(hidden, ctrl+g to expand)'),
    SHELL.replace('probe', 'probe (ctrl+g to expand)'), SHELL.replace('probe', 'x' * 60),
    SHELL.replace('  4. No, cancel', '  4. Yes, always'), SHELL.replace('Yes, run command', 'Yes, always'),
    SHELL.replace('probe', '\nprobe'), SHELL.split('Requesting', 1)[1],
    SHELL.replace('ctrl+g edit/expand command', 'ctrl+g edit/exp'),
    SHELL.replace('Command\n', 'File access\n'), SHELL.replace('Command\n', 'Browser\n'),
    SHELL.replace('this conversation', 'all conversations'),
    SHELL.replace('Persist to settings.json', 'Persist'),
    SHELL.replace("'echo'", "'ls'"), SHELL.replace('> 1.', '  1.'), focus(SHELL, 2).replace('  4.', '> 4.'),
    *('\n'.join(row for row in SHELL.splitlines() if not row.startswith(f'  {i}.')) for i in (2, 3)),
    SHELL + EDITOR, SHELL + 'next prompt', SHELL.split('esc to cancel')[0],
])
def test_unverified_shell_menu_has_no_answers(screen):
    assert parse_screen(screen, 'agy', 'agy') is None


@pytest.mark.parametrize('argument,fits', [('界' * 35 + 'x', True), ('界' * 36, False), ('Ａ' * 36 + 'x', False)],
                         ids=['79-cells', '80-cells', '81-cells'])
def test_shell_requires_space_before_the_right_edge(argument, fits):
    card = parse_screen(SHELL.replace('agy-capture-probe', argument), 'agy', 'agy')
    if fits:
        assert card['body'] == 'echo ' + argument
    else:
        assert card is None


def test_shell_requires_foreground_and_supports_wrapped_labels():
    assert parse_screen(SHELL, 'bash', 'agy') is None
    screen = SHELL.replace('esc to cancel                         ', '').replace(
        "with 'echo'", "with\n'echo'").replace(' · ctrl+g', ' ·\nctrl+g')
    assert parse_screen(screen, 'agy', 'agy')['body'] == 'echo agy-capture-probe'


@pytest.mark.parametrize('size', MCP)
def test_mcp_menu_offers_only_the_answers_for_this_call(size):
    card = parse_screen(MCP[size], 'agy', 'agy')
    assert question_candidate(MCP[size])
    assert (card['kind'], card['harness'], card['body'], card['title']) == (
        'mcp', 'agy', TOOL, 'Allow calling this tool?')
    assert card['choices'] == [dict(id=1, label='Yes, allow tool call'),
                               dict(id=4, label='No, deny tool call')]
    assert card['selected'] == card['default'] == 1


def test_mcp_menu_without_wraps_is_not_mistaken_for_a_command_approval():
    wide = MCP['80x24']
    for end in ('conversation', 'settings.json)'):
        wide = wide.replace('\n' + end, ' ' + end)
    assert parse_screen(wide, 'agy', 'agy')['body'] == TOOL


@pytest.mark.parametrize('screen', [
    MCP['80x24'] + EDITOR,
    MCP['36x40'] + EDITOR,
    MCP['80x24'] + '\n  That was the menu I saw.\n',
    MCP['80x24'].rsplit('\naccept-edits', 1)[0],
    MCP['80x24'].replace('> 1. ', '  1. '),
    MCP['80x24'].replace('  4. No', '> 4. No'),
    MCP['80x24'].replace('  4. No, deny tool call', '  4. Yes, allow every tool'),
    MCP['80x24'].replace("deny tool 'orrery-mail/summarize_thread' (", "deny tool 'orrery-mail/send_message' ("),
    MCP['80x24'].replace('\n  ↑/↓ Navigate', '\n  7. Something new\n\n  ↑/↓ Navigate'),
    MCP['80x24'].replace('MCP\n─', 'Notes\n─'),
], ids=['quoted', 'quoted-narrow', 'text-below', 'no-status', 'no-focus', 'two-focus',
        'other-label', 'other-tool', 'extra-row', 'other-heading'])
def test_quoted_or_unfamiliar_mcp_menus_get_no_card(screen):
    assert parse_screen(screen, 'agy', 'agy') is None


# While it waits for an answer, Antigravity 1.6.5 adds this count behind the model, or in a
# narrow pane in its place. Copied from one real question at these widths.
WAITING = {
    '100': 'esc to cancel                        accept-edits · Gemini Neon · low · ⚑ 1 needs you · alt+[ agents',
    '72': 'esc to cancel                               ⚑ 1 needs you · alt+[ agents',
    '60': 'esc to cancel\t\t\t⚑ 1 needs you · alt+[ agents',
    '40': 'esc to can  ⚑ 1 needs you · alt+[ agents',
    '36': 'esc to  ⚑ 1 needs you · alt+[ agents',
    'several': 'accept-edits · Gemini 4 Neon (Low) · low · ⚑ 2 need you · alt+[ agents',
}


@pytest.mark.parametrize('status', WAITING.values(), ids=WAITING)
def test_the_count_of_waiting_conversations_does_not_hide_the_menu(status):
    for screen in [*MCP.values(), *QUESTIONS.values()]:
        waiting = screen.rstrip('\n').rsplit('\n', 1)[0] + '\n' + status
        card = parse_screen(waiting, 'agy', 'agy')
        assert question_candidate(waiting) and card and card == parse_screen(screen, 'agy', 'agy')
        assert parse_screen(waiting + EDITOR, 'agy', 'agy') is None


@pytest.mark.parametrize('row', [
    '⚑ archived', 'e ⚑ done', 'esc ⚑ 1 needs you · alt+[ agents', '⚑ 1 needs you · alt+[ agents',
    'esc to cancel   ⚑ 0 need you · alt+[ agents', 'esc to cancel   ⚑ 1 needs you · alt+[ agents soon',
    'esc to cancel   done · ⚑ 1 needs you · alt+[ agents'])
def test_other_text_with_a_flag_is_not_the_line_under_a_menu(row):
    for screen in [*MCP.values(), *QUESTIONS.values()]:
        assert parse_screen(screen.rstrip('\n').rsplit('\n', 1)[0] + '\n' + row, 'agy', 'agy') is None


@pytest.mark.parametrize('command,harness', [('bash', 'agy'), ('agy', 'codex'), ('agy', None)])
def test_mcp_card_needs_the_antigravity_foreground(command, harness):
    card = parse_screen(MCP['80x24'], command, harness)
    assert card is None or card.get('harness') != 'agy'


@pytest.mark.parametrize('command', ['python', 'python3', 'python3.12', 'Python'])
def test_python_wrapper_allows_only_hermes_and_agy(command):
    menu = 'Allow this tool to run?\n❯ 1. Yes\n  2. No\nEsc to cancel'
    for harness in ('agy', 'hermes'):
        assert command_matches(command, harness)
        assert parse_cancel_only(menu, harness, command)
    for harness in ('claude', 'codex', 'dsh'):
        assert not command_matches(command, harness)
        assert parse_cancel_only(menu, harness, command) is None
    screen = MCP['80x24']
    assert reader_approval.parse_agy_mcp_approval(screen, 'agy', command)['body'] == TOOL
    assert parse_screen(screen, command, 'agy') == parse_screen(screen, 'agy', 'agy')


@pytest.mark.parametrize('command', ['bash', 'zsh', 'python-evil', 'python3.12x', 'hermes', 'codex'])
def test_unrelated_commands_cannot_approve_agy_mcp(command):
    assert not command_matches(command, 'agy')
    assert reader_approval.parse_agy_mcp_approval(MCP['80x24'], 'agy', command) is None


def coordinator(tmp_path, screen, command='agy'):
    bridge = bridge_fixture(tmp_path, 'SampleAgent')
    state = dict(screen=screen, keys=[], guarded=[])

    async def capture(pane, **kwargs):
        return dict(text=state['screen'], command=command, identity=['$2', pane, 11])

    async def keys(pane, batch, **kwargs):
        # Approvals recheck their authority just before the first key byte.
        state['guarded'].append('authorize' in kwargs and kwargs['authorize']())
        state['keys'].append(batch)

    async def harness(pane):
        return 'agy'

    bridge.approval_capture_locked = capture
    bridge.approval_keys_locked = keys
    return ApprovalCoordinator(bridge, harness_resolver=harness), state


@pytest.mark.parametrize('command', ['agy', 'python3', 'python3.12'])
@pytest.mark.parametrize('start', [1, 2, 3, 4])
@pytest.mark.parametrize('target', [1, 4])
@pytest.mark.parametrize('phone', [False, True])
def test_shell_answers_once_or_cancels(tmp_path, command, start, target, phone, monkeypatch):
    async def run():
        approvals, state = coordinator(tmp_path, focus(SHELL, start), command)
        if phone:
            bridge = approvals.bridge
            proof = dict(session='SampleAgent', pane_id='%3', incarnation=bridge._incarnation, height=24)
            bridge.capture_mobile_preview = lambda *a, **kw: asyncio.sleep(
                0, SimpleNamespace(lines=state['screen'].splitlines()))
            service = mobile.InputCoordinator(SimpleNamespace(read=lambda *args: proof),
                lambda name: asyncio.sleep(0, bridge), enabled=True, approval_for=lambda _: approvals)
            async with phone_approval_http(service) as request:
                scope = dict(contract=mobile.CONTRACT, owner='fixture@example.invalid', reader_epoch='b'*32)
                scope['epoch'] = (await request('capability', scope))['epoch']
                pane = (await request('targets', dict(scope, name='SampleAgent')))['targets'][0]
                query = dict(scope, choice=pane['choice'])
                preview = await request('preview', query)
                card = preview['approval']
                assert [item['id'] for item in card['choices']] == [1, 2]
                if root := os.getenv('ORRERY_TEST_TELEMETRY_ROOT'):
                    monkeypatch.syspath_prepend(root)
                    from dashboard.mobile_input import _checked_approval
                    _checked_approval(card)
                answer = dict(token=card['token'], choice=1 if target == 1 else 2)
                review = dict(query, revision=preview['target']['revision'], question=answer,
                              text=card['choices'][answer['choice']-1]['label'])
                await request('prepare', dict(review, question=dict(answer, choice=4)), status=403)
                prepared = await request('prepare', review)
                assert not state['keys']
                commit = dict(scope, intent=prepared['intent'], confirmation=prepared['confirmation'])
                assert (await request('commit', commit))['state'] == 'accepted'
        else:
            owner = object()
            card = await approvals.inspect('%3', owner)
            assert card['selected'] == start
            assert [item['id'] for item in card['choices']] == [1, 4]
            result = await approvals.answer('%3', owner, card['token'], target, 'operation-1')
            assert result['state'] == 'sent'
        assert card['title'] == 'Run this command?' and card['body'] == 'echo agy-capture-probe'
        assert card['default'] == 1
        assert [item['label'] for item in card['choices']] == ['Yes, run command', 'No, cancel']
        assert state['guarded'] == [True]
        assert state['keys'] == [['Down' if target > start else 'Up'] * abs(target-start) + ['Enter']]

    asyncio.run(run())


@pytest.mark.parametrize('choice', [2, 3, 1, 4])
def test_shell_refuses_persistent_or_stale_answers(tmp_path, choice):
    async def run():
        approvals, state = coordinator(tmp_path, SHELL)
        owner = object()
        card = await approvals.inspect('%3', owner)
        if choice == 1:
            state['screen'] = SHELL.replace('probe', 'changed')
        if choice == 4:
            state['screen'] = focus(SHELL, 3)
        result = await approvals.answer('%3', owner, card['token'], choice, 'operation-1')
        assert result['state'] == ('refused' if choice in (2, 3) else 'changed')
        assert not state['keys']

    asyncio.run(run())


@pytest.mark.parametrize('size', MCP)
@pytest.mark.parametrize('focused', range(1, 7))
@pytest.mark.parametrize('choice', [1, 4])
@pytest.mark.parametrize('command', ['agy', 'python3.12', 'python3', 'Python'])
def test_mcp_answer_lands_on_the_chosen_row_from_any_focus(tmp_path, size, focused, choice, command):
    async def run():
        approvals, state = coordinator(tmp_path, focus(MCP[size], focused), command)
        owner = object()
        card = await approvals.inspect('%3', owner)
        assert card['state'] == 'ready' and card['selected'] == focused
        result = await approvals.answer('%3', owner, card['token'], choice, 'operation-1')
        assert result['state'] == 'sent' and state['guarded'] == [True]
        [batch] = state['keys']
        assert batch[-1] == 'Enter' and set(batch[:-1]) <= {'Up', 'Down'}
        assert focused + batch.count('Down') - batch.count('Up') == choice

    asyncio.run(run())


@pytest.mark.parametrize('choice', [0, 2, 3, 5, 6, 7, [1]])
def test_mcp_remembering_choices_cannot_be_sent(tmp_path, choice):
    async def run():
        approvals, state = coordinator(tmp_path, MCP['80x24'])
        owner = object()
        card = await approvals.inspect('%3', owner)
        result = await approvals.answer('%3', owner, card['token'], choice, 'operation-1')
        assert result['state'] == 'refused' and not state['keys']

    asyncio.run(run())


@pytest.mark.parametrize('command', ['agy', 'python3.12', 'python3'])
def test_mcp_answer_is_refused_after_the_focus_moves(tmp_path, command):
    async def run():
        approvals, state = coordinator(tmp_path, MCP['80x24'], command)
        owner = object()
        card = await approvals.inspect('%3', owner)
        state['screen'] = focus(MCP['80x24'], 3)
        result = await approvals.answer('%3', owner, card['token'], 1, 'operation-1')
        assert result['state'] == 'changed' and not state['keys']

    asyncio.run(run())


def test_the_same_mcp_menu_is_offered_again_only_after_a_while(tmp_path, monkeypatch):
    async def run():
        clock = [100.0]
        monkeypatch.setattr(reader_approval.time, 'monotonic', lambda: clock[0])
        approvals, state = coordinator(tmp_path, MCP['80x24'])
        owner = object()
        first = await approvals.inspect('%3', owner)
        await approvals.answer('%3', owner, first['token'], 1, 'operation-1')
        clock[0] += reader_approval.AGY_MCP_REPEAT_SECONDS - 1
        assert (await approvals.inspect('%3', owner))['state'] == 'sent'
        clock[0] += 1
        second = await approvals.inspect('%3', owner)
        assert second['state'] == 'ready' and second['token'] != first['token']
        stale = await approvals.answer('%3', owner, first['token'], 1, 'operation-2')
        assert stale['state'] == 'refused' and len(state['keys']) == 1
        result = await approvals.answer('%3', owner, second['token'], 4, 'operation-3')
        assert result['state'] == 'sent' and len(state['keys']) == 2

    # asyncio's own clock must keep moving.
    loop_clock = time.monotonic
    monkeypatch.setattr(asyncio.BaseEventLoop, 'time', lambda self: loop_clock())
    asyncio.run(run())


def test_limit_menu_offers_only_close():
    card = parse_screen(LIMIT, 'Python', 'agy')
    assert (card['kind'], card['title'], card['body']) == (
        'cancel', 'Usage limit reached', 'Quota limit reached (Google AI Pro)')
    assert card['choices'] == [dict(id=1, label='Close', description='Close this menu without choosing.')]
    narrow = LIMIT.replace('quota limit reached', 'quota\nlimit reached').replace('  esc Close', '\nesc Close')
    moved = LIMIT.replace('> Upgrade', '  Upgrade').replace('  Not now', '> Not now')
    assert parse_screen(narrow, 'agy', 'agy') == parse_screen(moved, 'agy', 'agy') == card


@pytest.mark.parametrize('screen', [
    LIMIT + EDITOR, LIMIT + '\nThat was the menu I saw.\n', LIMIT.rsplit('\nauto', 1)[0],
    LIMIT.replace('> Upgrade', '  Upgrade'), LIMIT.replace('  Not now', '> Not now'),
    LIMIT.replace('  esc Close', ''), LIMIT.replace('Quota limit reached', 'Quota is fine'),
    LIMIT.replace('  Not now\n', ''),
], ids=['quoted', 'text-below', 'no-status', 'no-focus', 'two-focus', 'no-close-key', 'other-menu', 'no-last-choice'])
def test_text_like_a_limit_menu_gets_no_card(screen):
    assert parse_screen(screen, 'agy', 'agy') is None


@pytest.mark.parametrize('command,harness', [('bash', 'agy'), ('agy', 'codex')])
def test_limit_menu_needs_the_antigravity_foreground(command, harness):
    assert parse_screen(LIMIT, command, harness) is None


@pytest.mark.parametrize('screen,later', [
    (LIMIT, 'ready'), ('Which one should be used?\n\n> 1. First\n  2. Second\n\nesc to cancel\n', 'sent'),
], ids=['limit', 'numbered'])
def test_close_sends_only_escape_and_only_a_limit_menu_is_offered_again(tmp_path, monkeypatch, screen, later):
    async def run():
        clock = [100.0]
        monkeypatch.setattr(reader_approval.time, 'monotonic', lambda: clock[0])
        approvals, state = coordinator(tmp_path, screen, 'Python')
        owner = object()
        first = await approvals.inspect('%3', owner)
        assert first['state'] == 'ready'
        assert (await approvals.answer('%3', owner, first['token'], 1, 'operation-1'))['state'] == 'sent'
        assert state['keys'] == [['Escape']]
        # A message sent before the limit resets can bring the same menu back between two looks.
        clock[0] += reader_approval.AGY_MCP_REPEAT_SECONDS - 1
        assert (await approvals.inspect('%3', owner))['state'] == 'sent'
        clock[0] += 1
        second = await approvals.inspect('%3', owner)
        assert second['state'] == later
        if later == 'ready':
            assert second['token'] != first['token']
            state['screen'] = MCP['80x24']
            stale = await approvals.answer('%3', owner, second['token'], 1, 'operation-2')
            assert stale['state'] == 'changed' and state['keys'] == [['Escape']]

    loop_clock = time.monotonic
    monkeypatch.setattr(asyncio.BaseEventLoop, 'time', lambda self: loop_clock())
    asyncio.run(run())


def test_agy_question_needs_no_styled_capture(tmp_path):
    async def run():
        approvals, _ = coordinator(tmp_path, QUESTIONS['80x24'])
        capture, styles = approvals.bridge.approval_capture_locked, []

        async def observed(pane, **kwargs):
            styles.append(kwargs.get('styled', False))
            return await capture(pane, **kwargs)

        approvals.bridge.approval_capture_locked = observed
        assert (await approvals.inspect('%3', object()))['state'] == 'ready'
        assert styles == [False]

    asyncio.run(run())


# No real screen with a wrapped label was recorded; both indents are accepted.
@pytest.mark.parametrize('indent', ['', '     '])
def test_wrapped_question_labels_are_joined(indent):
    screen = QUESTIONS['36x40'].replace(
        '> 1. A\n  2. B\n', f'> 1. Keep the current layout and\n{indent}add a note\n  2. B\n')
    card = parse_screen(screen, 'agy', 'agy')
    assert [choice['label'] for choice in card['choices']] == [
        'Keep the current layout and add a note', 'B', 'Write-in...']
    assert card['selected'] == 1
    assert parse_screen(screen.replace('  2. B', '  3. B'), 'agy', 'agy') is None
    assert parse_screen(screen.replace(f'{indent}add a note', '> add a note'), 'agy', 'agy') is None


@pytest.mark.parametrize('size', QUESTIONS)
def test_question_with_a_status_only_footer_gets_a_card(size):
    card = parse_screen(QUESTIONS[size], 'agy', 'agy')
    assert question_candidate(QUESTIONS[size])
    assert (card['kind'], card['mode'], card['control']) == ('question', 'choice', AGY_SINGLE)
    assert card['body'] == 'どちらを選びますか: A / B'
    assert [choice['label'] for choice in card['choices']] == ['A', 'B', 'Write-in...']
    assert parse_screen(QUESTIONS[size] + EDITOR, 'agy', 'agy') is None


def test_cut_multiple_choice_footer_stays_multiple_choice():
    screen = (QUESTIONS['36x40']
              .replace('. A\n', '. [ ] A\n').replace('. B\n', '. [x] B\n')
              .replace('↑/↓ Navigate · enter Select · esc', '↑/↓ Navigate · space Toggle · ent'))
    card = parse_screen(screen, 'agy', 'agy')
    assert card['multiple'] and card['control'] == AGY_MULTIPLE


@pytest.mark.parametrize('footer', ['↑/↓ Navigate · ', '↑/↓ Navigate · tab Amend'])
def test_a_footer_that_does_not_name_the_selector_gets_no_card(footer):
    screen = QUESTIONS['36x40'].replace('↑/↓ Navigate · enter Select · esc', footer)
    assert parse_screen(screen, 'agy', 'agy') is None


@pytest.mark.parametrize('size', QUESTIONS)
@pytest.mark.parametrize('choice,keys', [(1, ['Enter']), (2, ['Down', 'Enter'])])
def test_question_answer_sends_the_chosen_row(tmp_path, size, choice, keys):
    async def run():
        approvals, state = coordinator(tmp_path, QUESTIONS[size])
        owner = object()
        card = await approvals.inspect('%3', owner)
        result = await approvals.answer('%3', owner, card['token'], choice, 'operation-1')
        assert result['state'] == 'sent' and state['keys'] == [keys]

    asyncio.run(run())


@pytest.mark.parametrize('screen,field', [(MCP['36x40'], 'approval'), (QUESTIONS['36x40'], 'question')],
                         ids=['mcp', 'question'])
def test_phone_preview_shows_the_card(tmp_path, monkeypatch, screen, field):
    async def run():
        name, pane = 'SampleAgent', '%3'
        approvals, _ = coordinator(tmp_path, screen)
        bridge = approvals.bridge

        class Resolver:
            def read(self, current, selected, deadline):
                return {'session': name, 'pane_id': pane, 'incarnation': bridge._incarnation, 'height': 40}

        async def capture(*args, **kwargs):
            return SimpleNamespace(lines=screen.splitlines())

        async def get_bridge(selected):
            return bridge

        bridge.capture_mobile_preview = capture
        phone = mobile.InputCoordinator(Resolver(), get_bridge, enabled=True, approval_for=lambda _: approvals)
        scope = {'contract': mobile.CONTRACT, 'owner': 'fixture@example.invalid', 'reader_epoch': 'b' * 32}
        async with phone_approval_http(phone) as request:
            scope['epoch'] = (await request('capability', scope))['epoch']
            target = (await request('targets', dict(scope, name=name)))['targets'][0]
            preview = await request('preview', dict(scope, choice=target['choice']))
        phone.close()
        card = preview[field]
        assert card['token']
        if field == 'approval':
            assert card['state'] == 'ready' and card['body'] == TOOL
            assert [choice['id'] for choice in card['choices']] == [1, 2]
        else:
            assert [choice['label'] for choice in card['choices']] == ['A', 'B', 'Write-in...']

    asyncio.run(run())
