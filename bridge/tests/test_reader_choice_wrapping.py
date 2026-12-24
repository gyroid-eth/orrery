"""Wrapped Claude approval and question screens, from synthetic captures."""
import asyncio
from pathlib import Path

import pytest

from reader_approval import READ_CHOICES, parse_screen
from test_reader_approval import (Bridge, CHOICE2, CHOICE3, CHOICE4, COMMAND, MCP,
                                  READ, _choice_coordinator)


FIXTURES = Path(__file__).parent / 'fixtures'
LABELS = ['Yes, and keep the generated report in the shared example folder',
          'No, and leave the generated report out of the example folder',
          'Type something.', 'Chat about this']


def fixture(name):
    return (FIXTURES / name).read_text()


@pytest.mark.parametrize('width', [60, 80, 120])
def test_read_menu_reads_wrapped_labels_and_explainer(width):
    text = fixture(f'reader_read_{width}.txt')
    value = parse_screen(text, 'claude', 'claude')
    assert value['kind'] == 'read'
    assert [choice['label'] for choice in value['choices']] == READ_CHOICES
    assert value['selected'] == 1 and value['default'] == 4
    lines = value['body'].splitlines()
    assert lines[0] == 'Read outside the working directories'
    assert lines[1] == 'Read(~/fixture/PUBLIC.json)'
    assert lines[2] == 'Allow this read outside the working directories?'
    assert value['context'].startswith('Sandboxed reads outside the working folder')
    assert '╌' not in value['context']


@pytest.mark.parametrize('width,prompt', [
    (100, 'テストです。はい／いいえ どちらか選んでください'),
    (60, 'テストです。はい／いいえ どちらか選んでください'),
    (44, 'テストです。はい／いいえどちらか選んでください'),
])
def test_real_mac_askuserquestion_widths(width, prompt):
    value = parse_screen(fixture(f'reader_real_w{width}.txt'), '2.1.332', 'claude')
    assert value['kind'] == 'question' and value['body'] == prompt
    assert [choice['label'] for choice in value['choices']] == \
        ['はい', 'いいえ', 'Type something.', 'Chat about this']
    assert [choice.get('description') for choice in value['choices']] == \
        ['「はい」を選択します', '「いいえ」を選択します', None, None]
    assert value['choices'][2]['input'] is True
    assert value['selected'] == 1
    assert value['control'] == 'Enter to select · ↑/↓ to navigate · Esc to cancel'


@pytest.mark.parametrize('name', [
    'reader_permission_bash.txt',
    'reader_permission_edit.txt',
    'reader_real_wsl_read_w100.txt',
    'reader_real_wsl_read_w60.txt',
])
def test_permission_dialog_never_becomes_a_question(name):
    value = parse_screen(fixture(name), '2.1.332', 'claude')
    assert value is None or value['kind'] == 'cancel'
    if value is not None:
        assert [choice['label'] for choice in value['choices']] == ['Cancel (Esc)']


@pytest.mark.parametrize('title,controls,border', [
    ('Ask · 色', '↑/↓ to navigate · enter to select · esc to cancel', '──────── fixture ─'),
    ('Ask  色   数   Submit', '↑/↓ to navigate · ←/→ to switch · enter to select · esc to cancel', ''),
    ('Ask  色   数\n   Submit', 'enter to select · esc to cancel', '────────'),
])
def test_current_claude_question(title, controls, border):
    panel = (f"────────────\n  {title}\n\n  どの色？\n  ❯ 1. 赤\n       暖色\n"
             f"    2. 青\n       寒色\n    3. Type something else\n\n  {controls}\n{border}")
    value = parse_screen(panel, '2.1.357', 'claude')
    assert value['kind'] == 'question' and value['body'] == 'どの色？'
    assert value['choices'] == [dict(id=1, label='赤', description='暖色'),
                                dict(id=2, label='青', description='寒色'),
                                dict(id=3, label='Type something else', input=True)]
    assert value['selected'] == 1 and value['control'] == controls
    history = "We discussed whether to approve a permission request.\n"
    assert parse_screen(history + panel, '2.1.357', 'claude') == value
    for quoted in (panel + '\n❯ New task', '~~~text\n' + panel + '\n~~~', '~~~text\n' + panel,
                   panel.replace('❯ ', '  '), panel.replace('Ask ', 'Example ')):
        result = parse_screen(quoted, 'claude', 'claude')
        assert not result or result['kind'] != 'question'


@pytest.mark.parametrize("button,changed", [("Next", False), ("Submit", False), ("Next", True)])
def test_claude_multiple_confirms_only_on_action_row(tmp_path, button, changed):
    from question_screen import question_candidate
    panel = ("────────────\n  Ask · 色\n\n  どの色？\n  ❯ 1. [ ] 赤\n"
             "    2. [ ] 青\n    3. [ ] Type something else\n"
             f"       {button}\n\n  space to toggle · esc to cancel")
    confirmed = (panel.replace('❯ 1. [ ]', '  1. [✔]').replace('       '+button, '  ❯    '+button)
                 .replace('space to toggle', '↑/↓ to navigate · enter to confirm'))

    assert question_candidate(confirmed)
    assert parse_screen(confirmed, 'claude')['selected'] == 4

    async def run():
        b = Bridge(tmp_path)
        b.screen, b.command = panel, 'claude'
        coordinator = _choice_coordinator(b)
        view = await coordinator.inspect('%1', 'peer')
        assert view['multiple'] and view['choices'][-1]['input']

        async def write(pane, keys):
            b.writes.append(keys)
            b.screen = confirmed.replace('どの色', '別の質問') if changed else confirmed

        b.approval_keys_locked = write
        result = await coordinator.answer('%1', 'peer', view['token'], [1], 'fixture')
        assert result['state'] == ('unknown' if changed else 'sent')
        assert b.writes == [['Space', 'Down', 'Down', 'Down']] + ([] if changed else [['Enter']])
    asyncio.run(run())


SUBMIT = """────────────────────────────────────────
  Ask  好きな果物 ✔   朝食 ✔   Submit

  好きな果物:  りんご, ぶどう
  朝食:        ごはん

  ❯ 1. Submit answers
    2. Cancel

  ↑/↓ to navigate · ←/→ to switch · enter to select · esc to cancel"""


@pytest.mark.parametrize('choice,changed', [(1, None), (2, None), (1, 'before'), (1, 'during'), (2, 'during')])
def test_claude_submit_answers(tmp_path, choice, changed):
    async def run():
        b = Bridge(tmp_path)
        b.screen, b.command = SUBMIT, 'claude'
        coordinator = _choice_coordinator(b)
        view = await coordinator.inspect('%1', 'peer')
        assert '_submit' not in view
        assert view['body'].splitlines() == ['好きな果物:  りんご, ぶどう', '朝食:        ごはん']
        assert [c['label'] for c in view['choices']] == ['Submit answers', 'Cancel']

        async def write(pane, keys):
            b.writes.append(keys)
            if keys == ['Down']:
                b.screen = b.screen.replace('❯ 1.', '  1.').replace('    2.', '  ❯ 2.')

        async def check():
            if changed == 'during' and (choice == 1 or b.writes):
                b.screen = b.screen.replace('ごはん', 'パン')
            return True

        b.approval_keys_locked = write
        if changed == 'before':
            b.screen = b.screen.replace('りんご', '桃')
        result = await coordinator.answer('%1', 'peer', view['token'], choice, 'fixture', check=check)
        assert result['state'] == {None: 'sent', 'before': 'changed', 'during': 'unknown'}[changed]
        assert b.writes == ([['Down']] if choice == 2 else []) + ([] if changed else [['Enter']])
    asyncio.run(run())


@pytest.mark.parametrize('screen', [
    SUBMIT.replace('朝食 ✔', '朝食').replace('ごはん', 'Not answered'),
    SUBMIT.replace('  朝食:        ごはん\n', ''), SUBMIT.replace('ぶどう', 'ぶ…'),
    SUBMIT.split('\n', 2)[2], SUBMIT + '\n❯ New task', '~~~text\n' + SUBMIT,
    SUBMIT + '\n' + fixture('reader_permission_bash.txt'),
])
def test_claude_incomplete_or_quoted_confirmation_is_not_a_question(screen):
    view = parse_screen(screen, 'claude')
    assert not view or view['kind'] != 'question'


def test_claude_legacy_submit_menu_without_ask_tabs():
    menu = 'Ready to submit your answers?\n  ❯ 1. Submit answers\n    2. Cancel'
    assert parse_screen(menu, 'claude')['kind'] == 'question'
    clipped = parse_screen('  Ask  Fruit ✔   Breakfast ✔   Submit\n' + menu, 'claude')
    assert not clipped or clipped['kind'] != 'question'


def test_claude_write_in_cannot_fall_back_to_a_plain_choice():
    panel = ("────────────\n  Ask · 色\n\n  Which color?\n    1. Red\n"
             "    2. Blue\n  ❯ 3. Type something else\n  enter to confirm · esc to cancel")
    result = parse_screen(panel, 'claude')
    assert not result or result['kind'] != 'question'


def test_permission_heading_without_rules_is_not_a_question():
    text = fixture('reader_permission_bash.txt').replace('╌' * 60 + '\n', '')
    value = parse_screen(text, '2.1.332', 'claude')
    assert value is None or value['kind'] == 'cancel'


def _permission_screen(heading, detail, question, choices, rule=True):
    lines = [f' {heading}'] if heading else []
    if rule:
        lines += ['╌' * 60, f' {detail}', '╌' * 60]
    else:
        lines += [f' {detail}']
    lines += ['', f' {question}']
    for index, choice in enumerate(choices, 1):
        lines.append((' ❯ ' if index == 1 else '   ') + f'{index}. {choice}')
    lines += ['', ' Esc to cancel · Tab to amend']
    return '\n'.join(lines) + '\n'


@pytest.mark.parametrize('text', [
    _permission_screen('', 'rm -rf build/output', 'Do you want to proceed?',
                       ['Yes', 'Yes, and don’t ask again', 'No'], rule=False),
    _permission_screen('Network request outside sandbox', 'curl https://example.invalid/data',
                       'Do you want to proceed?', ['Yes', 'No'], rule=False),
    _permission_screen('Bash command', 'printf "   ☐ checklist\nDo you want to proceed?\n"',
                       'Do you want to proceed?', ['Yes', 'Yes, and don’t ask again', 'No']),
    _permission_screen('', 'Do you trust the files in this folder?',
                       'Trust this folder?', ['Yes, proceed', 'No, exit'], rule=False),
    _permission_screen('Create file', 'src/new.py', 'Do you want to create src/new.py?',
                       ['Yes', 'Yes, and don’t ask again', 'No']),
    _permission_screen('Plan approval', 'plan summary', 'Do you want to proceed?',
                       ['Yes, and auto-accept edits', 'Yes, and manually approve edits',
                        'No, keep planning']),
    _permission_screen('MCP tool', 'mcp__orrery__send_message', 'Do you want to proceed?',
                       ['Yes', 'No']),
])
def test_permission_screens_never_produce_approve_buttons(text):
    value = parse_screen(text, '2.1.332', 'claude')
    assert value is None or value['kind'] == 'cancel'
    if value is not None:
        assert [choice['label'] for choice in value['choices']] == ['Cancel (Esc)']


A1_UNSPACED = '\n'.join([
    ' Bash command', '╌' * 60, ' rm -rf ~/project/build /etc/important', '╌' * 60,
    ' Do you want to proceed?', ' ❯ 1. Yes',
    '   2. Yes, and don’t ask again for rm commands in ~/project',
    '   3. No, and tell Claude what to do differently (esc)',
    ' Esc to cancel · Tab to amend', ''])
A2_UNSPACED = '\n'.join([
    ' Edit file', '╌' * 60, ' src/app.py', '╌' * 60,
    ' Do you want to make this edit to src/.../app.py?', ' ❯ 1. Yes',
    '   2. Yes, and don’t ask again for edits to src/...', '   3. No',
    ' Esc to cancel · Tab to amend', ''])


@pytest.mark.parametrize('text', [A1_UNSPACED, A2_UNSPACED])
def test_unspaced_permission_dialog_never_becomes_a_question(text):
    value = parse_screen(text, '2.1.332', 'claude')
    assert value is None or value['kind'] == 'cancel'
    if value is not None:
        assert [choice['label'] for choice in value['choices']] == ['Cancel (Esc)']


def test_ascii_ellipsis_in_a_plain_numbered_question_is_not_approved():
    text = ('Which file should we edit?\n❯ 1. src/.../app.py\n'
            '  2. src/other.py\nEsc to cancel\n')
    value = parse_screen(text, 'node', 'claude')
    assert value is None or value['kind'] == 'cancel'


@pytest.mark.parametrize('text', [CHOICE2, CHOICE3, CHOICE4])
@pytest.mark.parametrize('harness', ['claude', 'codex', 'hermes', 'dsh', 'agy'])
def test_rule_above_a_plain_question_keeps_the_question(text, harness):
    prefixed = 'earlier output\n' + '─' * 60 + '\n done\n' + text
    value = parse_screen(prefixed, 'node', harness)
    assert value['kind'] == 'question'


def test_known_approvals_still_read_after_the_guard():
    assert parse_screen(READ, 'claude', 'claude')['kind'] == 'read'
    assert parse_screen(COMMAND, 'codex', 'codex')['kind'] == 'command'
    assert parse_screen(MCP, 'codex', 'codex')['kind'] == 'mcp'
    assert parse_screen(fixture('reader_real_w44.txt'), '2.1.332', 'claude')['kind'] == 'question'


def test_ellipsis_in_choice_or_question_is_not_read():
    text = fixture('reader_real_w100.txt')
    for changed in (text.replace('❯ 1. はい', '❯ 1. はい…'),
                    text.replace('テストです。はい／いいえ どちらか選んでください',
                                 'テストです。はい／いいえ どちらか…')):
        value = parse_screen(changed, 'node', 'claude')
        assert value is None or value['kind'] != 'question'


@pytest.mark.parametrize('text,command', [
    (COMMAND.replace('run.sh', 'run.sh --del…'), 'codex'),
    (COMMAND.replace('run.sh', 'run.sh --del...'), 'codex'),
    (READ.replace('~/fixture/PUBLIC.json', '~/…/notes.md'), 'claude'),
    (READ.replace('Allow this read outside the working directories?',
                  'Allow this read …?'), 'claude'),
    (COMMAND.replace('Read a generated fixture outside the sandbox.',
                     'Read a generated ….'), 'codex'),
    (MCP.replace('message_id: 9', 'message_id: …'), 'codex'),
    (fixture('reader_read_60.txt').replace('Sandboxed reads', 'Sandboxed …'), 'claude'),
])
def test_ellipsis_inside_a_known_menu_is_not_read(text, command):
    assert parse_screen(text, command, command) is None


def test_ellipsis_only_in_the_startup_header_is_read():
    header = (' ▐▛███▛█   Codex v1.2.3\n'
              '▝▜██████▀  Fixture Model · Fixture Plan\n'
              ' ▝▝   ▝▝   ~/…/project\n\n')
    assert parse_screen(header + COMMAND, 'codex', 'codex')['kind'] == 'command'
    assert parse_screen(header + READ, 'claude', 'claude')['kind'] == 'read'


def test_read_menu_ignores_header_ellipsis_and_joins_footer():
    text = fixture('reader_read_60.txt')
    text = (' ▐▛███▛█   Claude Code v2.1.332\n'
            '▝▜██████▀  Fixture Model · Fixture Plan\n'
            ' ▝▝   ▝▝   ~/…/project\n\n'
            + text.replace('Esc to cancel · Tab to amend', 'Esc to cancel · Tab to\namend'))
    value = parse_screen(text, '2.1.332', 'claude')
    assert value['kind'] == 'read'
    assert [choice['label'] for choice in value['choices']] == READ_CHOICES


def test_cancel_only_reads_wrapped_prompt_and_footer():
    text = fixture('reader_real_w44.txt').replace('  3. Type something.', '  5. Type something.')
    value = parse_screen(text, '2.1.332', 'claude')
    assert value['kind'] == 'cancel'
    assert value['body'] == 'テストです。はい／いいえどちらか選んでください'
    assert value['control'] == 'Enter to select · ↑/↓ to navigate · Esc to cancel'


def test_claude_version_command_reads_the_approval():
    value = parse_screen(fixture('reader_read_60.txt'), '2.1.332', 'claude')
    assert value['kind'] == 'read'
    assert [choice['label'] for choice in value['choices']] == READ_CHOICES


def test_version_command_needs_the_claude_harness():
    text = fixture('reader_read_60.txt')
    assert parse_screen(text, '2.1.332', None) is None
    assert parse_screen(text, '2.1.332', 'codex') is None


def test_read_menu_allows_a_wrapped_top_rule():
    lines = fixture('reader_read_60.txt').splitlines()
    lines.insert(1, lines[0])
    value = parse_screen('\n'.join(lines) + '\n', 'claude', 'claude')
    assert value['kind'] == 'read'
    assert [choice['label'] for choice in value['choices']] == READ_CHOICES


@pytest.mark.parametrize('width', [60, 80, 120])
def test_choice_menu_reads_descriptions_and_wrapped_labels(width):
    value = parse_screen(fixture(f'reader_choice_{width}.txt'), 'node', 'claude')
    assert value['kind'] == 'question' and value['mode'] == 'choice'
    assert [choice['label'] for choice in value['choices']] == LABELS
    assert [choice.get('description') for choice in value['choices']] == [
        'Use the generated report.', 'Skip the generated report.', None, None]
    assert value['choices'][2]['input'] is True
    assert 'input' not in value['choices'][3]
    assert value['selected'] == 1 and value['default'] == 1
    assert value['body'] == 'Which fixture report should we use?'


def test_choice_menu_accepts_a_prompt_without_a_question_mark():
    text = fixture('reader_choice_80.txt').replace(
        'Which fixture report should we use?', 'Choose the fixture report for this run')
    value = parse_screen(text, 'node', 'claude')
    assert value['kind'] == 'question'
    assert value['body'] == 'Choose the fixture report for this run'


def _description_screen(width, lines):
    body = ['─' * width, ' ☐ Fixture', '', 'Which fixture should we use?', '', '❯ 1. Rewrite']
    body += ['     ' + line for line in lines]
    body += ['  2. Keep', '     Keep it.', '  3. Type something.', '─' * width,
             '  4. Chat about this', '', 'Enter to select · ↑/↓ to navigate · Esc to cancel']
    return '\n'.join(body) + '\n'


@pytest.mark.parametrize('width', [60, 80])
@pytest.mark.parametrize('count', [1, 2, 3])
def test_short_label_keeps_every_description_line(width, count):
    lines = ['Replace the module with a new one and delete the old',
             'code after the tests pass', 'and keep the fixtures unchanged'][:count]
    value = parse_screen(_description_screen(width, lines), 'node', 'claude')
    assert value['choices'][0]['label'] == 'Rewrite'
    assert value['choices'][0]['description'] == ' '.join(lines)


def test_wrapped_label_still_takes_a_multi_line_description():
    text = fixture('reader_choice_60.txt').replace(
        '     Use the generated report.',
        '     Start the rollout immediately and\n     keep watching the queue.')
    value = parse_screen(text, 'node', 'claude')
    assert value['choices'][0]['label'] == \
        'Yes, and keep the generated report in the shared example folder'
    assert value['choices'][0]['description'] == \
        'Start the rollout immediately and keep watching the queue.'


@pytest.mark.parametrize('command', ['node', 'claude', '2.1.332'])
def test_cancel_only_uses_the_known_command_check(command):
    text = fixture('reader_choice_60.txt').replace('  3. Type something.', '  5. Type something.')
    assert parse_screen(text, command, 'claude')['kind'] == 'cancel'


def test_cancel_only_is_not_offered_for_an_unknown_command():
    text = fixture('reader_choice_60.txt').replace('  3. Type something.', '  5. Type something.')
    assert parse_screen(text, 'bash', 'claude') is None
    assert parse_screen(text, '2.1.332', 'codex') is None


def test_interrupt_footer_is_not_a_cancel_hint():
    text = ('Which fixture should we use?\n❯ 1. Keep the first report\n'
            '  3. Keep the third report\n  4. Keep the fourth report\n\nesc to interrupt\n')
    assert parse_screen(text, 'claude', 'claude') is None


@pytest.mark.parametrize('text', [
    fixture('reader_read_60.txt').replace('3. No, and ask again next time',
                                          '3. No, and ask again sometimes'),
    fixture('reader_choice_60.txt').replace('  3. Type something.', '  5. Type something.'),
    fixture('reader_choice_60.txt').replace(
        'Which fixture report should we use?', 'Choose the fixture report for this run').replace(
        '  3. Type something.', '  5. Type something.'),
])
def test_unknown_numbered_menu_is_not_answered_with_a_choice(text):
    value = parse_screen(text, 'node', 'claude')
    assert value is not None and value['kind'] == 'cancel'
    assert [choice['label'] for choice in value['choices']] == ['Cancel (Esc)']


def test_cancel_only_answer_sends_escape_and_nothing_else(tmp_path):
    async def run():
        b = Bridge(tmp_path)
        b.screen = fixture('reader_choice_60.txt').replace(
            '  3. Type something.', '  5. Type something.')
        b.command = 'claude'
        coordinator = _choice_coordinator(b)
        view = await coordinator.inspect('%1', 'peer')
        assert view['kind'] == 'cancel'
        refused = await coordinator.answer('%1', 'peer', view['token'], 2, 'other-row')
        assert refused['state'] == 'refused' and not b.writes
        result = await coordinator.answer('%1', 'peer', view['token'], 1, 'cancel-row')
        assert result['state'] == 'sent' and b.writes == [['Escape']]
    asyncio.run(run())


def test_type_something_is_never_pressed(tmp_path):
    async def run():
        b = Bridge(tmp_path)
        b.screen = fixture('reader_choice_60.txt')
        b.command = 'claude'
        coordinator = _choice_coordinator(b)
        view = await coordinator.inspect('%1', 'peer')
        assert view['choices'][2]['input'] is True
        result = await coordinator.answer('%1', 'peer', view['token'], 3, 'text-row')
        assert result['state'] == 'refused' and not b.writes
    asyncio.run(run())


def test_choice_below_the_separator_survives_the_input_row(tmp_path):
    async def run():
        b = Bridge(tmp_path)
        b.screen = fixture('reader_choice_60.txt')
        b.command = 'claude'
        coordinator = _choice_coordinator(b)
        view = await coordinator.inspect('%1', 'peer')
        assert view['choices'][3]['label'] == 'Chat about this'
        result = await coordinator.answer('%1', 'peer', view['token'], 4, 'chat-row')
        assert result['state'] == 'sent', result
        assert b.writes == [['Down', 'Down', 'Down', 'Enter']]
    asyncio.run(run())
