"""Wrapped Claude approval and question screens, from synthetic captures."""
import asyncio
from pathlib import Path

import pytest

from reader_approval import READ_CHOICES, parse_screen
from test_reader_approval import Bridge, _choice_coordinator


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
