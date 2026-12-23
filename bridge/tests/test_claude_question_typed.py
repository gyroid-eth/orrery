"""Write-in answers to Claude's current question panel, on a copy of its screen."""
import asyncio
import textwrap
from unicodedata import east_asian_width

import pytest

from question_screen import parse_ask_user_question
from reader_approval import parse_screen
from test_reader_approval import Bridge, _choice_coordinator

DIM = '\x1b[2mType something else\x1b[0m'
LONG = ''.join(f'{n:03d}番目の文です。' for n in range(1, 131))


def wrap(text, cells):
    rows = ['']
    for char in text:
        if char == '\n':
            rows.append('')
            continue
        used = sum(2 if east_asian_width(c) in 'FW' else 1 for c in rows[-1])
        if used + (2 if east_asian_width(char) in 'FW' else 1) > cells:
            rows.append('')
        rows[-1] += char
    return rows


class Claude(Bridge):
    """Claude Code 2.1.357's question panel: the rows, footers and keys it was seen to use."""
    def __init__(self, tmp_path, *, multiple=False, height=24, cursor=0, draft='', marks=()):
        super().__init__(tmp_path)
        self.command, self.multiple, self.height = 'claude', multiple, height
        self.cursor, self.draft, self.marks, self.sent = cursor, draft, set(marks), []
        self.body, self.after_paste, self.editor = 'どの果物？', None, ' · ctrl+g to edit in Vim'

    @property
    def screen(self):
        if self.sent:
            return "● Answered Claude's questions:\n────────────\n❯ \n────────────"
        rows = ['─' * 60, '  Ask · 果物', '', '  ' + self.body]
        indent = ' ' * (11 if self.multiple else 7)
        for index, label in enumerate(['りんご', 'ぶどう', None]):
            on = index in self.marks or label is None and self.draft
            box = f"[{'✔' if on else ' '}] " if self.multiple else ''
            lines = [label, 'くだもの'] if label else wrap(self.draft, 60) if self.draft else [
                DIM if self.cursor == 2 else 'Type something else']
            rows.append(f"  {'❯' if self.cursor == index else ' '} {index + 1}. {box}{lines[0]}")
            rows += [(indent + line).rstrip() for line in lines[1:]]
        if self.multiple:
            rows.append(f"  {'❯' if self.cursor == 3 else ' '}    Submit")
        key = ('enter to confirm' if self.multiple else 'enter to submit') + self.editor
        if self.cursor != 2:
            key = ('enter to confirm' if self.cursor == 3 else
                   'space to toggle' if self.multiple else 'enter to select')
        foot = f'  ↑/↓ to navigate · {key} · esc to cancel'
        if len(rows) + 2 > self.height:
            hidden = len(rows) + 2 - self.height
            return '\n'.join(rows[hidden:] + [f' ↑ {hidden} more lines · +2 more options', foot])
        return '\n'.join(rows + ['', foot])

    @screen.setter
    def screen(self, value):
        pass

    async def approval_keys_locked(self, pane, keys, proof=None, *, authorize=None):
        self.writes.append(keys)
        if keys[0] == '-H':
            data = bytes(int(key, 16) for key in keys[1:])
            assert data.startswith(b'\x1b[200~') and data.endswith(b'\x1b[201~') and self.cursor == 2
            self.draft += data[6:-6].decode()
            if self.after_paste:
                self.after_paste(self)
            return
        for key in keys:
            if key in ('Up', 'Down'):
                self.cursor += 1 if key == 'Down' else -1
            elif key == 'Space' and self.cursor < 2:
                self.marks ^= {self.cursor}
            elif key == 'Enter':
                self.sent.append((self.draft, sorted(self.marks)))


def answer(claude, choice, text, **options):
    async def run():
        coordinator = _choice_coordinator(claude)
        view = await coordinator.inspect('%1', 'peer')
        assert view['state'] == 'ready' and view['kind'] == 'question', view
        return view, await coordinator.answer('%1', 'peer', view['token'], choice, 'fixture', text=text, **options)
    return asyncio.run(run())


TEXTS = ['もも', '/compact の話', '!ls は打たないで', '2', 'first line\n\nthird line',
         'a fairly long English sentence that has to wrap at the right edge of the pane',
         '1. one\n  ❯ 2. two\nSubmit\n────────────\nesc to cancel', 'Type something else', LONG, '同じ文。' * 300]


@pytest.mark.parametrize('text', TEXTS)
@pytest.mark.parametrize('multiple,cursor', [(False, 0), (False, 2), (True, 0), (True, 2)])
def test_written_answer_arrives_once_and_unchanged(tmp_path, text, multiple, cursor):
    claude = Claude(tmp_path, multiple=multiple, cursor=cursor, marks={0} if multiple else ())
    choice = 0 if cursor == 2 else [2, 3] if multiple else 3
    view, result = answer(claude, choice, text)
    assert view['mode'] == ('other' if cursor == 2 else 'choice') and view['draft_empty']
    assert view['choices'][-1]['other'] and 'input' not in view['choices'][-1]
    assert result['state'] == 'sent', result
    # Marks shown in the Reader replace the terminal's; an open editor keeps them.
    assert claude.sent == [(text, [] if not multiple else [0] if cursor == 2 else [1])]


@pytest.mark.parametrize('text', ['もも', LONG])
@pytest.mark.parametrize('multiple,cursor', [(False, 0), (False, 2), (True, 0), (True, 2)])
def test_an_answer_is_sent_when_no_external_editor_is_installed(tmp_path, text, multiple, cursor):
    claude = Claude(tmp_path, multiple=multiple, cursor=cursor)
    claude.editor = ''
    _, result = answer(claude, 0 if cursor == 2 else [2, 3] if multiple else 3, text)
    assert result['state'] == 'sent', result
    assert claude.sent == [(text, [1] if multiple and cursor == 0 else [])]


@pytest.mark.parametrize('editor', ['', ' · ctrl+g to edit in Vim'])
@pytest.mark.parametrize('multiple,cursor', [(False, 2), (True, 2), (True, 3)])
def test_a_draft_written_in_the_terminal_is_never_replaced(tmp_path, multiple, cursor, editor):
    claude = Claude(tmp_path, multiple=multiple, cursor=cursor, draft='書きかけ')
    claude.editor = editor
    view, result = answer(claude, 0 if cursor == 2 else [1, 3], 'もも')
    assert not view['draft_empty'] and result['state'] == 'refused'
    assert claude.writes == [] and claude.draft == '書きかけ'


def test_typing_the_placeholder_words_in_the_terminal_is_a_draft(tmp_path):
    claude = Claude(tmp_path, cursor=2, draft='Type something else')
    assert not answer(claude, 0, 'もも')[0]['draft_empty'] and claude.writes == []


@pytest.mark.parametrize('height', [24, 12])
@pytest.mark.parametrize('change', ['question', 'draft', 'closed'])
def test_a_screen_that_changes_after_the_paste_is_not_confirmed(tmp_path, change, height, monkeypatch):
    import reader_approval
    limit = asyncio.timeout
    monkeypatch.setattr(reader_approval.asyncio, 'timeout', lambda _: limit(.6))

    def after(claude):
        if change == 'question':
            claude.body = '別の質問？'
            claude.height = 24
        elif change == 'draft':
            claude.draft += '横から'
        else:
            claude.cursor = 0

    claude = Claude(tmp_path, height=height)
    claude.after_paste = after
    _, result = answer(claude, 3, 'もも\nかき\nなし\nうめ')
    assert result['state'] == 'unknown' and claude.sent == []


def test_a_tall_draft_whose_end_differs_is_not_confirmed(tmp_path, monkeypatch):
    import reader_approval
    limit = asyncio.timeout
    monkeypatch.setattr(reader_approval.asyncio, 'timeout', lambda _: limit(.6))
    claude = Claude(tmp_path, multiple=True)
    claude.after_paste = lambda claude: setattr(claude, 'draft', claude.draft + '横')
    _, result = answer(claude, [1, 3], LONG)
    assert result['state'] == 'unknown' and claude.sent == []


def test_a_quoted_editor_is_not_a_question(tmp_path):
    screen = Claude(tmp_path, cursor=2).screen
    assert parse_ask_user_question(screen, 'claude')['mode'] == 'other'
    for quoted in (screen + '\n❯ New task', '~~~text\n' + screen, screen.replace('❯', ' '),
                   screen.replace('Ask ·', 'Example')):
        view = parse_screen(quoted, 'claude', 'claude')
        assert not view or view['kind'] != 'question'


@pytest.mark.parametrize('end', [' ·\n  esc to cancel', ' · esc to\n  cancel', ' · esc to cancel'])
def test_a_narrow_footer_still_shows_the_editor(tmp_path, end):
    screen = Claude(tmp_path, multiple=True, cursor=2).screen
    screen = screen.replace('↑/↓ to navigate · ', '').replace(' · esc to cancel', end)
    assert parse_screen(screen, 'claude', 'claude')['mode'] == 'other'


def test_answers_wrapped_on_the_confirmation_page_are_read_whole():
    screen = textwrap.dedent("""\
        ──────────────────────────────────────────────
          Ask  果物 ✔   朝食 ✔   Submit

          果物:  みかんと、とても長い名前の果物をひ
                 とつ, "red apple\\nand
                 blue plum"
          朝食:  パン

          ❯ 1. Submit answers
            2. Cancel

          enter to select · esc to cancel""")
    view = parse_screen(screen, 'claude', 'claude')
    assert view['body'].splitlines() == [
        '果物:  みかんと、とても長い名前の果物をひとつ, "red apple\\nand blue plum"', '朝食:  パン']
    clipped = screen.split('\n', 4)[4]
    assert not (view := parse_screen(clipped, 'claude', 'claude')) or view['kind'] != 'question'
