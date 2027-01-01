"""Bounded views of live question panels and their answer editors."""

import re

# Keep these names available through question_screen for existing callers.
if __package__:
    from .question_choice import same_question, valid_choice
else:
    from question_choice import same_question, valid_choice


SGR = re.compile(r'\x1b\[[0-9;:]*m')
ITALIC = re.compile(r'\x1b\[(?:[012];)*3m')
TITLE = re.compile(r'^╭─ (.{1,80}(?: needs your input| が入力を求めています)) ─+╮$')
RULE = re.compile(r'^─{8,}$')
COUNT = re.compile(r'^([1-9][0-9]?) (?:questions?|件の質問)$')
OPTION = re.compile(r'^ *(❯ )?(?:\[([ x])\] )?([1-9])\. (\S.*)$')
CODEX_HEADER = re.compile(r'^  Question ([1-9][0-9]?)/([1-9][0-9]?) \([1-9][0-9]? unanswered\)$')
CODEX_OPTION = re.compile(r'^  (› |  )([1-9])\. (.+)$')
CODEX_CHOICE = re.compile(
    r'^tab to add notes \| enter to submit (?:answer|all)(?: \| ←/→ to navigate questions)?(?: \|)? esc to interrupt$')
CODEX_OTHER = re.compile(r'^tab or esc to clear notes \| enter to submit (?:answer|all)$')
CODEX_NONE = 'None of the above'
DSH_HEADER = re.compile(r'^─{8,}▾ +📋 (?:Question ([1-9][0-9]?)/([1-9][0-9]?)|提问 · 第 ([1-9][0-9]?)/([1-9][0-9]?) 题)(?: +· +[^─]+)? +─{8,}$')
DSH_OPTION = re.compile(r'^    (❯| )([○◉●]) (\S.*)$')
DSH_EDITOR = re.compile(r'^    (❯| )✎ (Custom answer|自定义回答)[:：](.*)$')
DSH_SCROLL = re.compile(r'^    [↑↓][○◉●] ')
DSH_CHOICE = ('↑/↓ select', '↑/↓ 选择')
DSH_OTHER = ('Type answer', '输入回答')
DSH_APPROVAL_HEADER = re.compile(r'^─{3,} (?:Awaiting approval|⏳ 等待审批) · .+')
DSH_APPROVAL_HINT = re.compile(
    r'^↑/↓(?:/Tab)? (?:select · Enter confirm · (?:on No, type a reason · )?Esc reject'
    r'|选择 · Enter 确认 · (?:选中拒绝后可输入理由 · )?Esc 拒绝)$')
DSH_APPROVAL_OPTIONS = {
    'Allow this operation?': {'Yes, allow once', 'No'},
    '要允许这次操作吗？': {'允许（仅本次）', '拒绝'},
}
DSH_COMPOSER_TOP = re.compile(r'^╭─{3,}(?: .+ ──)?╮$')
DSH_COMPOSER_BOTTOM = re.compile(r'^╰─{3,}╯$')
DSH_COMPOSER_ROW = re.compile(r'^⌸ +❯(?: +.*)?$')
DSH_COMPOSER_EXPAND_ROW = re.compile(r'^⌸\s+❯.*\s+⛶$')
AGY_HEADER = re.compile(r'^Question ([1-9][0-9]?)/([1-9][0-9]?): (.+)$')
AGY_OPTION = re.compile(r'^(> |  )([1-9])\. (?:\[([ x])\] )?(.+)$')
AGY_STATUS = re.compile(r'^esc to cancel(?: +(?:plan|auto|accept-edits) · [^·]+ · [a-z]+)?$')
# The model status under a menu may omit "esc to cancel", and a narrow pane
# cuts its tail ("accept-edits · Gemini 4 Neon (Medium").
AGY_MENU_STATUS = re.compile(
    r'^(?:esc to cancel(?: +(?:plan|auto|accept-edits) · [^·]+ · [a-z]+)?'
    r'|(?:plan|auto|accept-edits) · [^·]+(?:·(?: [a-z]+)?)?)$')
AGY_SINGLE = '↑/↓ Navigate · enter Select · esc Skip'
AGY_MULTIPLE = '↑/↓ Navigate · space Toggle · enter Submit · esc Skip'
AGY_EDITOR = 'enter Submit · esc Back'
# The hint names what the keys do on this question and row: Back and Next between several
# questions, Submit All on the last of them, Write-in on the answer row.
AGY_CHOICES = tuple(
    ' · '.join(('↑/↓ Navigate', *moves, *toggle, enter, leave))
    for toggle, submit in (((), 'enter Select'), (('space Toggle',), 'enter Submit'))
    for moves in ((), ('→ Next',), ('← Back', '→ Next'), ('← Back',))
    for enter in (submit, 'enter Submit All', 'enter Write-in')
    for leave in ('esc Skip', 'esc Later'))
AGY_EDITORS = (AGY_EDITOR, 'enter Submit All · esc Back')
# A narrow pane wraps the heading and the hint. The choices above "Not now"
# depend on the plan, and some appear only after the menu has opened.
AGY_LIMIT_MENU = re.compile(
    r'Antigravity\s+CLI\s+quota\s+limit\s+reached\n(Quota\s+limit\s+reached(?:\s+\([^()]{1,64}\))?)\n'
    r'(?:(?!> ).+\n)*(?:> .+\n(?:(?!> ).+\n)*|> )Not now\n'
    r'(?i:Keyboard:\s+↑/↓\s+Navigate\s+enter\s+Select\s+esc\s+Close)')
AGY_APPROVAL_PROMPT = 'Run this command?'
AGY_APPROVAL_CONTROLS = '↑/↓ Navigate · tab Amend · ctrl+g edit/expand command'
AGY_APPROVAL_STATUS = re.compile(r'^(?:plan|auto|accept-edits) · [^·]+ · [a-z]+$')
STATUS = re.compile(r'^(?:[^│]+ │ )?☤ \S')
HERMES_APPROVAL_HINT = re.compile(
    r'(?:(?P<en>↑/↓ to select, Enter to confirm)|(?P<ja>↑/↓ で選択、Enter で確定))'
    r'(?: +\(\d{1,6}s\))?')
HERMES_APPROVAL_PROMPT = re.compile(r'⚠\ufe0f? +❯')
SINGLE = ('↑/↓ to select, Enter to lock, Tab next question',
          '↑/↓ で選択、Enter で確定、Tab で次の質問')
FREE = ('type your answer and press Enter', '回答を入力して Enter を押してください')
OTHER = ('Other (type your answer)', 'その他 (回答を入力)')
OTHER_FREE = ('Other (type below)', 'その他 (下に入力)')
PLACEHOLDER = ('type your answer here and press Enter', 'ここに回答を入力して Enter を押してください')
COUNTDOWN = re.compile(r'^(?:\s+\(\d{0,6}(?:s\)?)?)?$')
# A harness that stops on a plain numbered menu: one focused row and a prompt
# that ends in a question. The existing panels above are more specific, so this
# shape is only used when none of them matched.
NUMBERED_ROW = re.compile(r'^ {0,6}([›❯>])? ?([1-9])\. (\S.*)$')
NUMBERED_HINT = re.compile(
    r'^ {0,6}(?:.{0,140}?)(?:Esc to cancel|esc to cancel|esc to interrupt'
    r'|↑/↓[^│]*|[Ee]nter[^│]*(?:select|confirm)|[Tt]ab[^│]*)$')
NUMBERED_RULE = re.compile(r'^ {0,6}[─╌]{8,}$')
CHECKBOX = re.compile(r'^ ?[☐☑■□] \S')
CANCEL_HINT = re.compile(
    r'(?i)(?:esc|escape)\s*(?:to|で|:)?\s*(?:cancel|close|skip|取消|キャンセル|閉じる|スキップ)')
VERSION_COMMAND = re.compile(r'^\d+\.\d+\.\d+$')
PYTHON_COMMAND = re.compile(r'[Pp]ython(?:[0-9]+(?:\.[0-9]+)*)?')


def command_matches(command, harness):
    """Match a harness executable or a known launcher reported by tmux."""
    return (command == harness or command == 'node'
            or (harness in ('hermes', 'agy') and isinstance(command, str)
                and PYTHON_COMMAND.fullmatch(command) is not None)
            or (harness == 'claude' and isinstance(command, str)
                and VERSION_COMMAND.fullmatch(command) is not None))


def join_wrapped_hint(rows):
    """Join a keyboard hint that wrapped below the dialog's choices."""
    while (len(rows) > 1 and rows[-1].strip() and len(rows[-1].strip()) <= 30
           and rows[-2].strip()
           and re.search(r'(?:Esc|esc|Enter|enter|Tab|tab|↑/↓)\s+to$|ctrl\+g to edit in .+ ·$', rows[-2].rstrip())):
        combined = rows[-2].rstrip() + ' ' + rows[-1].strip()
        if not NUMBERED_HINT.fullmatch(combined):
            break
        rows[-2] = combined
        rows.pop()
    return rows


def _join_prompt(parts):
    """Join wrapped prompt rows without inserting a space inside Japanese."""
    text = ''
    for part in parts:
        if not text:
            text = part
        elif re.search(r'[A-Za-z0-9]$', text) and re.match(r'[A-Za-z0-9]', part):
            text += ' ' + part
        else:
            text += part
    return text


def _checkbox_before(rows, before):
    for index in range(before - 1, max(-1, before - 9), -1):
        if CHECKBOX.match(rows[index].strip()):
            return index
    return None


def _checkbox_prompt(rows, before):
    """The statement prompt between a checkbox title and the first option."""
    index = _checkbox_before(rows, before)
    if index is None:
        return None
    parts = [row.strip() for row in rows[index + 1:before] if row.strip()]
    return _join_prompt(parts) or None
PANEL_CUES = (' needs your input', ' が入力を求めています',
              'to submit answer', 'tab to add notes | enter to',
              'tab or esc to clear notes | enter to',
              '📋 Question ', '📋 提问 · 第 ')
AGY_CUES = tuple(hint.casefold() for hint in (*AGY_CHOICES, *AGY_EDITORS))


def _has_panel_cue(text):
    if any(cue in text for cue in PANEL_CUES):
        return True
    folded = text.casefold()
    return any(cue in folded for cue in AGY_CUES)


KNOWN_MENU = re.compile(r'Would you like to run the following command\?'
                        r'|Allow this read outside the working directories\?'
                        r'|Allow the [\w.-]+ MCP server to run tool "')


def _panel_body(rows):
    """Coalesce terminal wraps that split off the right edge of a panel row."""
    body = []
    for row in rows:
        if row.startswith('│'):
            if body and not body[-1].endswith('│'):
                return None
            body.append(row[1:])
        elif body and not body[-1].endswith('│'):
            body[-1] += ' ' + row.lstrip()
        else:
            return None
    if not body or not body[-1].endswith('│'):
        return None
    return [row[:-1].rstrip() for row in body]


def parse_hermes_question(text):
    """Trust the complete current box, operation hint and input mode together."""
    if not isinstance(text, str) or len(text) > 65536:
        return None
    raw = text.splitlines()[-96:]
    rows = [SGR.sub('', row).rstrip() for row in raw]
    while rows and not rows[-1]:
        rows.pop()
    for index in range(len(rows) - 1, max(-1, len(rows) - 16), -1):
        if match := re.fullmatch(r'(\?|✎)(?: +❯)?(?: +(.*))?', rows[index].strip()):
            if index and RULE.fullmatch(rows[index - 1]):
                break
    else:
        return None
    compact = not any(RULE.fullmatch(row) for row in rows[index + 1:])
    if compact and (index < 2 or not STATUS.match(rows[index - 2].strip())):
        return None
    end = len(rows) if compact else len(rows) - 1
    if not compact and rows[-1] != rows[index - 1]:
        return None
    mode = 'other' if match[1] == '✎' else 'choice'
    suffix = rows[index + 1:end]
    if mode == 'choice' and (match[2] or any(suffix)):
        return None
    draft = '\n'.join([(match[2] or ''), *suffix]).strip()
    if (mode == 'other' and not any(suffix) and draft in PLACEHOLDER and ITALIC.search(raw[index])):
        draft = ''

    heading = next((i for i in range(index - 2, -1, -1) if TITLE.fullmatch(rows[i])), None)
    if heading is None:
        return None
    border = '╰' + '─' * (len(rows[heading]) - 2) + '╯'
    try:
        bottom = rows.index(border, heading + 1, index - 1)
    except ValueError:
        return None
    controls = [hint for hint in (FREE if mode == 'other' else SINGLE)
                if any(row.strip().startswith(hint) and COUNTDOWN.fullmatch(row.strip()[len(hint):])
                       for row in rows[bottom + 1:index - 1])]
    if len(controls) != 1:
        return None
    body = _panel_body(rows[heading + 1:bottom])
    count = COUNT.fullmatch(body[0].strip()) if body else None
    if not count:
        return None
    questions = []
    for row in body[1:]:
        line = row.strip()
        if line.startswith(('▸ ', '· ', '✓ ')):
            questions.append((line[0], [line[2:]]))
        elif questions:
            questions[-1][1].append(row)
        else:
            return None
    if len(questions) != int(count[1]):
        return None
    active = [(position, lines) for position, (marker, lines) in enumerate(questions)
              if marker == '▸' or any(OPTION.fullmatch(row) for row in lines[1:])]
    if len(active) != 1:
        return None
    position, lines = active[0]
    body_lines = [lines[0]]
    options = []
    selected = None
    for line in lines[1:]:
        if option := OPTION.fullmatch(line):
            option_id = int(option[3])
            if option_id != len(options) + 1 or option[1] and selected is not None:
                return None
            if option[1]:
                selected = option_id
            item = dict(id=option_id, label=option[4])
            if option[2] is not None:
                item['checked'] = option[2] == 'x'
            options.append(item)
        elif options and line.startswith('      ') and line.strip():
            options[-1]['label'] += ' ' + line.strip()
        elif not options:
            body_lines.append(line.strip())
        elif line.strip():
            return None
    prompt = ' '.join(filter(None, body_lines))
    if (not prompt or len(prompt) > 1000 or any(len(option['label']) > 400 for option in options)):
        return None
    if options:
        if options[-1]['label'] not in (OTHER_FREE if mode == 'other' else OTHER) or selected is None:
            return None
        options[-1]['other'] = True
        if mode == 'other' and selected != options[-1]['id']:
            return None
    elif mode == 'choice':
        return None
    multiple = bool(options and all('checked' in option for option in options))
    if options and any('checked' in option for option in options) != multiple:
        return None
    return dict(kind='question', harness='hermes', mode=mode, body=prompt, choices=options,
                multiple=multiple,
                selected=selected, position=position, count=int(count[1]), draft=draft, control=controls[0])


def parse_codex_question(text):
    """Read a Codex option list only when its live keyboard guide is visible."""
    if not isinstance(text, str) or len(text) > 65536 or 'Question ' not in text:
        return None
    raw = text.splitlines()[-96:]
    rows = [(line, SGR.sub('', line).rstrip()) for line in raw]
    rows = [(line, plain) for line, plain in rows if plain]
    if not rows:
        return None
    control = rows[-1][1].strip()
    footer_size = 1
    if (control == 'esc to interrupt' and len(rows) >= 2
            and rows[-2][1].strip().startswith('tab to add notes | enter to submit ')):
        control = rows[-2][1].strip() + ' ' + control
        footer_size = 2
    mode = 'other' if CODEX_OTHER.fullmatch(control) else 'choice'
    if mode == 'choice' and not CODEX_CHOICE.fullmatch(control):
        return None
    start = next((i for i in range(len(rows)-1-footer_size, -1, -1) if CODEX_HEADER.fullmatch(rows[i][1])), None)
    if start is None:
        return None
    position, count = map(int, CODEX_HEADER.fullmatch(rows[start][1]).groups())
    if position > count:
        return None
    content = rows[start + 1:-footer_size]
    draft = ''
    if mode == 'other':
        editor = next((i for i, (_, line) in enumerate(content) if re.match(r'^  ›(?: |$)(?![1-9]\.)', line)), None)
        if editor is None:
            return None
        style, field = content[editor]
        field = field[3:].lstrip(' ')
        tail = [line for _, line in content[editor + 1:]]
        if field != 'Add notes' or not re.search(r'\x1b\[(?:[01];)*2m', style) or tail:
            draft = '\n'.join([field, *tail]).strip()
        content = content[:editor]
    body = []
    options = []
    selected = None
    for _, line in content:
        if option := CODEX_OPTION.fullmatch(line):
            option_id = int(option[2])
            if option_id != len(options) + 1:
                return None
            if option[1] == '› ':
                if selected is not None:
                    return None
                selected = option_id
            label, *description = re.split(r' {2,}', option[3], maxsplit=1)
            item = dict(id=option_id, label=label)
            if description:
                item['description'] = description[0]
            options.append(item)
        elif options and line.startswith('       ') and options[-1].get('description'):
            options[-1]['description'] += ' ' + line.strip()
        elif not options and line.startswith('  '):
            body.append(line.strip())
        else:
            return None
    prompt = ' '.join(body)
    if not prompt or len(prompt) > 1000 or any(c in prompt for c in ('…', '\ufffd')):
        return None
    if options:
        if (not selected or options[-1]['label'] != CODEX_NONE
                or options[-1].get('description') != 'Optionally, add details in notes (tab)'
                or any(not x['label'] or len(x['label']) > 400 or '…' in x['label'] for x in options)):
            return None
        options[-1]['other'] = True
    elif mode != 'other':
        return None
    return dict(kind='question', harness='codex', mode=mode, body=prompt, choices=options,
                selected=selected, position=position - 1, count=count, multiple=False,
                draft=draft, control=control)


def parse_dsh_question(text):
    """Read the complete expanded dsh question, including the native checkmarks."""
    if not isinstance(text, str) or len(text) > 65536:
        return None
    rows = [SGR.sub('', line).rstrip() for line in text.splitlines()[-96:]]
    rows = [line for line in rows if line]
    if not rows or rows[-1].strip() not in ('esc to interrupt', 'esc 中断'):
        return None
    start = next((i for i in range(len(rows) - 1, -1, -1)
                  if DSH_HEADER.fullmatch(rows[i].strip())), None)
    if start is None:
        return None
    position, count = map(int, filter(None, DSH_HEADER.fullmatch(rows[start].strip()).groups()))
    if position > count:
        return None
    content = rows[start + 1:]
    controls = next((i for i, line in enumerate(content)
                     if line.strip().startswith(tuple(hint + ' · ' for hint in DSH_CHOICE + DSH_OTHER))), None)
    if controls is None:
        return None
    hint = ' '.join(line.strip() for line in content[controls:controls + 3])
    if not (re.search(r' · Enter (?:submit|提交) · ', hint)
            and re.search(r' · Esc (?:cancel|previous question|中断|上一题)', hint)
            and ('fold / click the header' in hint or '折叠' in hint)):
        return None
    mode = 'other' if hint.startswith(DSH_OTHER) else 'choice'
    multiple = any(mark in hint for mark in ('Space multi-select', 'Space 多选', ' · Selected '))
    options = []
    body = []
    editor = None
    selected = None
    for line in content[:controls]:
        if DSH_SCROLL.match(line) or '…' in line and not line.rstrip().endswith('Type directly…'):
            return None
        if option := DSH_OPTION.fullmatch(line):
            if editor:
                return None
            focus, marker, label = option.groups()
            item = dict(id=len(options) + 1, label=label)
            if multiple:
                item['checked'] = marker == '◉'
            if marker == '◉' and not multiple or marker == '●' and multiple:
                return None
            if focus == '❯':
                if selected:
                    return None
                selected = item['id']
            options.append(item)
        elif match := DSH_EDITOR.fullmatch(line):
            if editor:
                return None
            editor = match
            if match[1] == '❯':
                if selected:
                    return None
                selected = len(options) + 1
        elif line.strip() in ('✓ Submit selection (Enter)', '✓ 提交选择 (Enter)') and editor:
            continue
        elif line.startswith('       ') and options and not editor:
            options[-1]['description'] = (options[-1].get('description', '') + ' ' + line.strip()).strip()
        elif not options and not editor and line.startswith('    '):
            if not line.strip().startswith('◈ '):
                body.append(line.strip())
        else:
            return None
    if not editor or not body or not selected or (mode == 'other') != (editor[1] == '❯'):
        return None
    raw = editor[3].strip()
    if not options and mode != 'other' or not multiple and any(x.get('checked') for x in options):
        return None
    if mode == 'choice' and raw == 'Type directly…':
        raw = ''
    item = dict(id=len(options) + 1, label=editor[2], other=True)
    if multiple:
        item['checked'] = bool(raw)
    options.append(item)
    prompt = ' '.join(body)
    if len(options) > 9 or len(prompt) > 1000 or any(len(opt['label']) > 400 for opt in options):
        return None
    # Space is only named when the choices have focus. A visible checkmark or
    # the fixed Selected counter keeps the same shape after focusing the editor.
    return dict(kind='question', harness='dsh', mode=mode, body=prompt, choices=options,
                selected=selected, position=position - 1, count=count, multiple=multiple,
                draft=raw, control=DSH_OTHER[0] if mode == 'other' else DSH_CHOICE[0])

AGY_WAITING = re.compile(r'(\S.*?)[ \t·]*⚑ [1-9][0-9]* needs? you · alt\+\[ agents')


def agy_status(row):
    """The bottom line without the count Antigravity 1.6 adds while it waits for an answer.

    "esc to cancel   accept-edits · Gemini Neon · low · ⚑ 1 needs you · alt+[ agents". A narrow
    pane drops the mode and model before the count, then cuts the first words.
    """
    waiting = AGY_WAITING.fullmatch(row)
    if not waiting:
        return row
    left = waiting[1]
    return 'esc to cancel' if left.startswith('esc to') and 'esc to cancel'.startswith(left) else left


def parse_agy_question(text):
    """Antigravity's question selector and write-in field have distinct footers."""
    if not isinstance(text, str) or len(text) > 65536 or 'Question ' not in text:
        return None
    rows = [SGR.sub('', line).rstrip() for line in text.splitlines()[-96:]]
    rows = [line for line in rows if line]
    if len(rows) < 5 or not AGY_MENU_STATUS.fullmatch(agy_status(rows[-1])):
        return None
    control = rows[-2].strip().casefold()
    editor_hint = next((hint for hint in AGY_EDITORS if hint.casefold() == control), None)
    mode = 'other' if editor_hint else 'choice'
    # A narrow pane cuts the end of a selector hint. An artifact adds the key to review it, which can be cut as well.
    hints = [editor_hint] if editor_hint else [
        full for full in AGY_CHOICES
        if (len(control) >= 20 and (full.casefold() + ' · ctrl+r ').startswith(control))
        or control.startswith(full.casefold() + ' · ctrl+r ')]
    if not hints:
        return None
    heading = next((i for i in range(len(rows) - 3, 1, -1)
                    if AGY_HEADER.fullmatch(rows[i]) and RULE.fullmatch(rows[i - 1]) and rows[i - 2] == 'Question'), None)
    if heading is None:
        return None
    position, count, title = AGY_HEADER.fullmatch(rows[heading]).groups()
    position, count = int(position), int(count)
    if position > count:
        return None
    content = rows[heading + 1:-2]
    draft = ''
    if mode == 'other':
        if '  Your answer:' not in content:
            return None
        editor = content.index('  Your answer:')
        if any(not row.startswith('  ') for row in content[editor + 1:]):
            return None
        draft = '\n'.join(row[2:] for row in content[editor + 1:]).strip()
        content = content[:editor]
    options = []
    selected = None
    body = [title]
    for line in content:
        if option := AGY_OPTION.fullmatch(line):
            focus, number, checkbox, label = option.groups()
            option_id = int(number)
            if option_id != len(options) + 1 or selected is not None and focus == '> ':
                return None
            if focus == '> ':
                selected = option_id
            item = dict(id=option_id, label=label)
            if checkbox is not None:
                item['checked'] = checkbox == 'x'
            options.append(item)
        elif line.startswith(('> ', '  Your answer:')):
            return None
        elif options:
            # A narrow pane wraps a long label onto the following rows.
            options[-1]['label'] += ' ' + line.strip()
        else:
            body.append(line.strip())
    if not options or not selected or options[-1]['label'].casefold() != 'write-in...' or 'checked' in options[-1]:
        return None
    multiple = bool(options[:-1]) and all('checked' in item for item in options[:-1])
    if any(('checked' in item) != multiple for item in options[:-1]):
        return None
    writing = selected == options[-1]['id']
    if mode == 'other' and not writing:
        return None
    # The place of the question, its boxes and the focused row decide the hint.
    last = 1 < count == position
    shown = {'Submit All': last} if mode == 'other' else {
        '← Back': position > 1, '→ Next': position < count, 'space Toggle': multiple,
        'enter Write-in': writing, 'Submit All': last and not writing}
    if not any(all((words in full) == wanted for words, wanted in shown.items()) for full in hints):
        return None
    options[-1]['other'] = True
    if multiple:
        options[-1]['checked'] = bool(draft)
    prompt = ' '.join(body)
    if len(prompt) > 1000 or any(len(option['label']) > 400 or '…' in option['label'] for option in options):
        return None
    return dict(kind='question', harness='agy', mode=mode, body=prompt, choices=options,
                selected=selected, position=position - 1, count=count, multiple=multiple,
                draft=draft, control=AGY_EDITOR if mode == 'other' else AGY_MULTIPLE if multiple else AGY_SINGLE)

CLAUDE_ANSWER = 'Type something else'
CLAUDE_ROW = re.compile(r'^  (❯| ) [1-9]\. (\[[ ✔]\] )?(.+)$')
CLAUDE_FOOTER = re.compile(r'(?:↑/↓ to navigate · )?(?:←/→ to switch · )?enter to (?:submit|confirm)'
                           r'(?: · ctrl\+g to edit in .+)? · esc to cancel')


def claude_written_answer(text):
    """The answer in a current Claude panel, while its editor or Next/Submit has the cursor.

    `cut` means the panel is taller than the screen. Only the end of the answer shows then,
    unless it is `whole`.
    """
    raw = text.splitlines()[-96:]
    rows = [SGR.sub('', row).rstrip() for row in raw]

    def trim():
        while rows and not rows[-1]:
            rows.pop()
    trim()
    if rows and re.fullmatch(r'─{8,}(?: .+ ─+)?', rows[-1]):
        rows.pop()
    join_wrapped_hint(rows)
    footer = CLAUDE_FOOTER.fullmatch(rows.pop().strip()) if rows else None
    trim()
    cut = bool(rows and re.match(r' ↑ \d+ more lines?(?: ·|$)', rows[-1]))
    if cut:
        rows.pop()
        trim()
    if not footer or not rows:
        return None
    action = 'enter to confirm' in footer[0] and re.fullmatch(r'  (❯| )    (?:Next|Submit)', rows[-1])
    if action:
        rows.pop()
    # The footer names an external editor only where one is installed.
    editing = not (action and action[1] == '❯')
    # Written rows are indented further than any option number.
    start = next((i for i in range(len(rows) - 1, -1, -1) if CLAUDE_ROW.match(rows[i])), None)
    if start is None and not cut or ('enter to confirm' in footer[0]) != bool(action):
        return None
    draft, indent = rows, ' ' * (11 if action else 7)
    if start is not None:
        row = CLAUDE_ROW.match(rows[start])
        if (row[1] == '❯') != editing or bool(row[2]) != bool(action):
            return None
        draft = [indent + row[3]] + rows[start + 1:]
        if row[3] == CLAUDE_ANSWER and len(draft) == 1 and (
                not editing and row[2] != '[✔] ' or re.search(r'\x1b\[(?:0;)?2m', raw[start])):
            draft = []
    if any(row and not row.startswith(indent) for row in draft):
        return None
    return dict(draft='\n'.join(row[len(indent):] for row in draft), whole=start is not None, cut=cut,
                editing=editing, start=start, end=start is not None and start + len(draft or [0]))


def parse_ask_user_question(text, harness):
    """Read only the framed Claude AskUserQuestion panel.

    Older panels have a checkbox title and a chat row. Current panels have
    an Ask title, a final write-in row and sometimes a separate action row.
    """
    if harness not in ('hermes', 'codex', 'dsh', 'agy', 'claude'):
        return None
    if not isinstance(text, str) or len(text.encode('utf-8')) > 65536:
        return None
    plain = SGR.sub('', text)
    if _has_panel_cue(plain) or KNOWN_MENU.search(plain):
        return None
    if any(c in plain for c in ('\ufffd', '\x00')):
        return None
    rows = [line.rstrip() for line in plain.splitlines()[-96:]]
    while rows and not rows[-1].strip():
        rows.pop()
    if not rows:
        return None
    frame = next((i for i in range(len(rows) - 1, 0, -1)
                  if NUMBERED_RULE.fullmatch(rows[i - 1]) and
                  (CHECKBOX.match(rows[i].strip()) or harness == 'claude' and rows[i].startswith('  Ask '))), None)
    if frame is None:
        return None
    modern = rows[frame].startswith('  Ask ')
    multiple = on_action = False
    if modern and re.fullmatch(r'─{8,}(?: .+ ─+)?', rows[-1]):
        rows.pop()
    join_wrapped_hint(rows)
    written = claude_written_answer(text) if modern else None
    if written and written['whole']:
        # The write-in row is read above; keep only its label for the menu below.
        row = rows[written['start']]
        rows[written['start']:written['end']] = [row[:CLAUDE_ROW.match(row).start(3)] + CLAUDE_ANSWER]
    end = len(rows)
    hints = []
    for _ in range(2):
        if end and NUMBERED_HINT.fullmatch(rows[end - 1]):
            hints.insert(0, rows[end - 1].strip())
            end -= 1
    footer = rows[-1].strip().lower()
    if modern:
        while end and not rows[end - 1]:
            end -= 1
        action = end and re.fullmatch(r'  (❯| )    (Next|Submit)', rows[end - 1])
        if action:
            multiple, on_action = True, action[1] == '❯'
            end -= 1
        key = r'enter to (?:submit|confirm)(?: · ctrl\+g to edit in .+)?' if written and written['editing'] else \
            'enter to confirm' if on_action else 'space to toggle' if multiple else 'enter to select'
        if len(hints) != 1 or not re.fullmatch(
                r'(?:↑/↓ to navigate · )?(?:←/→ to switch · )?' + key + r' · esc to cancel', footer):
            return None
    elif ('Chat about this' not in plain or 'Type something.' not in plain
          or 'enter to select' not in footer or 'esc to cancel' not in footer):
        return None
    if modern and sum(row.lstrip().startswith(('```', '~~~')) for row in rows[:frame]) % 2:
        return None
    if not modern and re.search(r'(?i)do you want to|permission|allow the|approve|authorize',
                                ' '.join(rows[:frame])):
        return None
    last = next((i for i in range(end - 1, -1, -1) if NUMBERED_ROW.fullmatch(rows[i])), None)
    if last is None:
        return None
    count = int(NUMBERED_ROW.fullmatch(rows[last])[2])
    if not 2 <= count <= 9:
        return None
    # Walk up over wrapped labels and descriptions to this menu's first row.
    expected, first, index = count, None, last
    while index >= 0:
        if match := NUMBERED_ROW.fullmatch(rows[index]):
            if int(match[2]) != expected:
                return None
            if expected == 1:
                first = index
                break
            expected -= 1
        index -= 1
    if first is None:
        return None
    blocks = []
    separator = 0
    for index in range(first, end):
        row = rows[index]
        if match := NUMBERED_ROW.fullmatch(row):
            if int(match[2]) != len(blocks) + 1:
                return None
            blocks.append(dict(row=row, match=match, extras=[]))
        elif not row.strip():
            continue
        elif NUMBERED_RULE.fullmatch(row):
            if not blocks or separator:
                return None
            separator = 1
        elif not blocks or len(row) - len(row.lstrip(' ')) < blocks[-1]['match'].start(3):
            return None
        else:
            blocks[-1]['extras'].append(row.strip())
    if len(blocks) != count:
        return None
    widths = set()
    for block in blocks:
        row, match = block['row'], block['match']
        widths.add(len(row) - len(row.lstrip(' ')) + (2 if match[1] else 0))
    if len(widths) != 1:
        return None
    selected = [int(block['match'][2]) for block in blocks if block['match'][1]]
    if on_action:
        selected.append(count + 1)
    if len(selected) != 1:
        return None
    rule_width = max((len(row) for row in rows[first:end] if NUMBERED_RULE.fullmatch(row)),
                     default=None)
    choices = []
    for block in blocks:
        extras = block['extras']
        wraps, description = [], None
        if extras:
            # Only an option row that reached the wrap point can have a label
            # continuation. Otherwise every indented row is description text;
            # a short label followed by two or three description lines must not
            # absorb the first one. When the split is still ambiguous, keep the
            # rows as a description rather than mixing them into the label.
            near = rule_width is not None and len(block['row'].rstrip()) >= rule_width - 10
            cut = 0
            if (near and len(extras) > 1 and extras[0][:1].islower()
                    and any(extra[:1].isupper() for extra in extras[1:])):
                for index, extra in enumerate(extras[:-1]):
                    if extra[:1].islower() and not re.search(r'[.!?。！？]$', extra):
                        cut = index + 1
                        continue
                    break
            wraps = extras[:cut]
            description = ' '.join(extras[cut:]) if len(extras) > cut else None
        label = ' '.join([block['match'][3].strip(), *wraps])
        if not label or len(label) > 200 or '│' in label or any(c in label for c in ('…', '...')):
            return None
        item = dict(id=len(choices) + 1, label=label)
        if multiple:
            box = re.fullmatch(r'\[([ ✔])\] (.+)', label)
            if not box:
                return None
            item.update(checked=box[1] == '✔', label=box[2])
        if description:
            if (len(description) > 300 or '│' in description
                    or any(c in description for c in ('…', '...'))):
                return None
            item['description'] = description
        if label in ('Type something.', 'Type something'):
            item['input'] = True
        elif modern and item['label'] == CLAUDE_ANSWER:
            item['other'] = True
        choices.append(item)
    # The prompt sits above the rows, past the dialog's indented detail lines
    # and any blank or rule line. A checkbox title can cover a statement prompt
    # that wraps across several rows.
    first_match = NUMBERED_ROW.fullmatch(rows[first])
    prefix = (len(rows[first]) - len(rows[first].lstrip(' '))
              + (2 if first_match[1] else 0))
    prompt, details = _checkbox_prompt(rows, first), []
    submit = modern and [item['label'] for item in choices] == ['Submit answers', 'Cancel']
    if submit:
        # Match every checked tab to a complete answer, in order. Never
        # infer missing rows from a clipped or wrapped confirmation.
        answers = []
        for row in rows[frame + 2:first - 1]:
            if answers and row.startswith('   '):
                answers[-1] = _join_prompt([answers[-1], row.strip()])
            else:
                answers.append(row)
        if (multiple or rows[frame + 1] or rows[first - 1] or not 2 <= len(answers) <= 4
                or any(block['extras'] for block in blocks)):
            return None
        titles = []
        for row in answers:
            answer = re.fullmatch(r'  (\S.*?): +(\S.*)', row)
            if not answer or answer[2] == 'Not answered':
                return None
            titles.append(answer[1] + ' ✔')
        if rows[frame] != '  Ask  ' + '   '.join(titles) + '   Submit':
            return None
        prompt = '\n'.join(row.strip() for row in answers)
    elif modern:
        if (choices[-1]['label'] != CLAUDE_ANSWER
                or choices[-1].get('checked', False) != bool(multiple and written and written['draft'])
                or (selected[0] == count) != bool(written and written['editing'])):
            return None
        start = next((i for i in range(frame + 1, first) if not rows[i]), first)
        prompt = _join_prompt([row.strip() for row in rows[start:first] if row.strip()])
        if not prompt:
            return None
    if prompt is None:
        prompt_index, blanks = first - 1, 0
        while prompt_index >= 0 and len(details) < 4:
            row = rows[prompt_index]
            line = row.strip()
            if not line or RULE.fullmatch(row):
                blanks += 1
                if blanks > 2:
                    return None
                prompt_index -= 1
                continue
            blanks = 0
            if line.endswith(('?', '？')) and len(line) >= 8 and '│' not in line:
                break
            if (prompt_index >= 2 and CHECKBOX.match(rows[prompt_index - 2].strip())
                    and not rows[prompt_index - 1].strip()):
                break
            if (len(row) - len(row.lstrip(' ')) < prefix or NUMBERED_ROW.fullmatch(row)
                    or '│' in line or len(line) > 300):
                return None
            details.insert(0, line)
            prompt_index -= 1
        if prompt_index < 0:
            return None
        prompt = rows[prompt_index].strip()
    if (len(prompt) > 1000 or any(len(detail) > 300 for detail in details)
            or any(c in prompt for c in ('…', '...'))):
        return None
    result = dict(kind='question', harness=harness,
                  mode='other' if written and written['editing'] else 'choice', body=prompt,
                  context='\n'.join(details) or None, choices=choices,
                  selected=selected[0], position=0, count=1, multiple=multiple,
                  draft=written['draft'] if written else '', control=' '.join(hints))
    if submit:
        result['_submit'] = True
    return result


def parse_numbered_choice(text, harness):
    """Read a numbered menu that ends the screen, including plain harnesses.

    The shape is intentionally narrow: one focused row among consecutive
    numbered rows, a prompt that ends in a question, and at most a short
    keyboard hint below. Nothing is inferred about a screen that does not
    show all of those at its bottom edge.
    """
    if harness not in ('hermes', 'codex', 'dsh', 'agy', 'claude'):
        return None
    if not isinstance(text, str) or len(text.encode('utf-8')) > 65536:
        return None
    plain = SGR.sub('', text)
    if _has_panel_cue(plain) or KNOWN_MENU.search(plain):
        return None
    if any(c in plain for c in ('…', '\ufffd', '\x00')):
        return None
    rows = [line.rstrip() for line in plain.splitlines()[-96:]]
    while rows and not rows[-1].strip():
        rows.pop()
    if not rows:
        return None
    end = len(rows)
    hints = []
    for _ in range(2):
        if end and NUMBERED_HINT.fullmatch(rows[end - 1]):
            hints.insert(0, rows[end - 1].strip())
            end -= 1
    options = []
    index = end - 1
    while index >= 0 and (match := NUMBERED_ROW.fullmatch(rows[index])):
        options.insert(0, match)
        index -= 1
    if not 2 <= len(options) <= 9:
        return None
    if [int(match[2]) for match in options] != list(range(1, len(options) + 1)):
        return None
    widths = set()
    for match in options:
        row = match.string
        widths.add(len(row) - len(row.lstrip(' ')) + (2 if match[1] else 0))
    if len(widths) != 1:
        return None
    prefix = widths.pop()
    selected = [int(match[2]) for match in options if match[1]]
    if len(selected) != 1:
        return None
    labels = [match[3].strip() for match in options]
    # A partial Ask panel must never make its write-in row a plain button.
    if harness == 'claude' and (labels[-1] == 'Type something else' or
                                labels == ['Submit answers', 'Cancel'] and any(row.startswith('  Ask ') for row in rows)):
        return None
    if any(not label or len(label) > 200 or '…' in label or '│' in label for label in labels):
        return None
    # The prompt sits above the rows, past the dialog's indented detail lines
    # and any blank or rule line. Look only a few rows up; a longer gap is not
    # a dialog shape.
    prompt_index = index
    details = []
    blanks = 0
    while prompt_index >= 0 and len(details) < 4:
        row = rows[prompt_index]
        line = row.strip()
        if not line or RULE.fullmatch(row):
            blanks += 1
            if blanks > 2:
                return None
            prompt_index -= 1
            continue
        blanks = 0
        if line.endswith(('?', '？')) and len(line) >= 8 and '│' not in line:
            break
        if (len(row) - len(row.lstrip(' ')) < prefix or NUMBERED_ROW.fullmatch(row)
                or '│' in line or len(line) > 300):
            return None
        details.insert(0, line)
        prompt_index -= 1
    else:
        return None
    if prompt_index < 0:
        return None
    prompt = rows[prompt_index].strip()
    if len(prompt) > 1000 or any(len(detail) > 300 for detail in details):
        return None
    return dict(kind='question', harness=harness, mode='choice', body=prompt,
                context='\n'.join(details) or None,
                choices=[dict(id=i + 1, label=label) for i, label in enumerate(labels)],
                selected=selected[0], position=0, count=1, multiple=False,
                draft='', control=' '.join(hints))


def parse_cancel_only(text, harness, command=None):
    """Offer only Escape for a numbered menu whose choices are unreadable.

    One focused numbered row, a visible prompt and a cancel hint must all be
    present at the bottom edge. Like the known menus, the pane command must
    still belong to this harness. No other key can be derived from this view.
    """
    if harness not in ('hermes', 'codex', 'dsh', 'agy', 'claude'):
        return None
    if not command_matches(command, harness):
        return None
    if not isinstance(text, str) or len(text.encode('utf-8')) > 65536:
        return None
    plain = SGR.sub('', text)
    if any(c in plain for c in ('\ufffd', '\x00', '│')):
        return None
    if _has_panel_cue(plain):
        return None
    if 'Read outside the working directories' in plain:
        first_row = next((row for row in plain.splitlines() if row.strip()), '')
        if harness != 'claude' or not NUMBERED_RULE.fullmatch(first_row):
            return None
    rows = [line.rstrip() for line in plain.splitlines()[-96:]]
    while rows and not rows[-1].strip():
        rows.pop()
    if not rows:
        return None
    join_wrapped_hint(rows)
    end = len(rows)
    hints = []
    for _ in range(2):
        if end and NUMBERED_HINT.fullmatch(rows[end - 1]):
            hints.insert(0, rows[end - 1].strip())
            end -= 1
    if not any(CANCEL_HINT.search(hint) for hint in hints):
        return None
    numbered = [(i, match) for i in range(end)
                if (match := NUMBERED_ROW.fullmatch(rows[i]))]
    if not 2 <= len(numbered) <= 9:
        return None
    if any(c in match[3] for _, match in numbered for c in ('…', '...')):
        return None
    last = numbered[-1][0]
    if any(rows[i].strip() for i in range(last + 1, end)):
        return None
    focused = [match for _, match in numbered if match[1]]
    if len(focused) != 1:
        return None
    numbers = [int(match[2]) for _, match in numbered]
    if numbers[0] != 1 or len(set(numbers)) != len(numbers):
        return None
    widths = {len(rows[i]) - len(rows[i].lstrip(' ')) + (2 if match[1] else 0)
              for i, match in numbered}
    if len(widths) != 1:
        return None
    prompt = _checkbox_prompt(rows, numbered[0][0])
    if prompt is None:
        prompt_index, blanks = numbered[0][0] - 1, 0
        while prompt_index >= 0 and not rows[prompt_index].strip():
            blanks += 1
            if blanks > 2:
                return None
            prompt_index -= 1
        if prompt_index < 0:
            return None
        prompt = rows[prompt_index].strip()
        checked = (prompt_index >= 2 and CHECKBOX.match(rows[prompt_index - 2].strip())
                   and not rows[prompt_index - 1].strip())
        if not (prompt.endswith(('?', '？')) and len(prompt) >= 8) and not checked:
            return None
    if len(prompt) > 1000 or any(c in prompt for c in ('…', '...')):
        return None
    return dict(kind='cancel', harness=harness, mode='choice', body=prompt,
                context=None, choices=[dict(id=1, label='Cancel (Esc)',
                                            description='Close this menu without choosing.')],
                selected=int(focused[0][2]), position=0, count=1, multiple=False,
                draft='', control=' '.join(hints), summary='Menu · cancel only')


def parse_codex_reminder(text, harness, command):
    if (harness != 'codex' or not command_matches(command, harness) or not isinstance(text, str)
            or len(text) > 65536 or 'Approaching rate limits' not in text):
        return None
    rows = SGR.sub('', text).rstrip().splitlines()[-32:]
    top = next((i for i in reversed(range(len(rows))) if rows[i].strip() == 'Approaching rate limits'), None)
    if top is None:
        return None
    menu = re.fullmatch(
        r'Approaching rate limits (Switch to ([\w.-]{1,64}) for lower credit usage\?) '
        r'› 1\. Switch to \2 Fast and affordable model for easier tasks\. '
        r'2\. Keep current model 3\. Keep current model \(never show again\) '
        r'Hide future rate limit reminders about switching models enter select · esc back',
        ' '.join(' '.join(rows[top:]).split()))
    return menu and dict(
        kind='cancel', menu='rate-reminder', harness='codex', mode='choice',
        title='Approaching rate limits', body=menu[1], summary=menu[1], selected=1, default=0,
        choices=[dict(id=1, label='Close', description='Keep the current model and future reminders.')])


def parse_agy_limit(text, harness, command):
    """Offer only Close for Antigravity's usage-limit menu.

    It opens by itself and covers the message box. Its rows lead to a purchase
    or another menu, so no other key is derived from it.
    """
    if (harness != 'agy' or not command_matches(command, harness) or not isinstance(text, str)
            or len(text) > 65536 or 'esc' not in text):
        return None
    rows = [row for line in SGR.sub('', text).splitlines()[-96:] if (row := line.strip())]
    if len(rows) < 6 or not AGY_MENU_STATUS.fullmatch(agy_status(rows.pop())):
        return None
    top = next((i for i in reversed(range(len(rows))) if RULE.fullmatch(rows[i])), None)
    menu = AGY_LIMIT_MENU.fullmatch('\n'.join(rows[top + 1:])) if top is not None else None
    return menu and dict(
        kind='cancel', menu='usage-limit', harness='agy', mode='choice',
        title='Usage limit reached', body=' '.join(menu[1].split()),
        choices=[dict(id=1, label='Close', description='Close this menu without choosing.')],
        selected=1, default=0, summary=' '.join(menu[1].split()))


def panel_candidate(text):
    """A harness question panel, whose rows need style to read completely."""
    text = SGR.sub('', text)
    return _has_panel_cue(text)


def dsh_current_screen(text):
    """Keep rows below the newest native composer, outside its draft."""
    if '⌸' not in text:
        return text
    rows = text.splitlines(keepends=True)
    start = max(0, len(rows) - 96)
    plain = [SGR.sub('', row).strip() for row in rows[start:]]
    in_composer = False
    end = 0
    for i, row in enumerate(plain):
        if DSH_COMPOSER_TOP.fullmatch(row):
            in_composer = i + 1 < len(plain) and DSH_COMPOSER_ROW.fullmatch(plain[i + 1]) is not None
            if in_composer:
                # Without the bottom border, the remaining rows may be draft text.
                end = len(plain)
        elif DSH_COMPOSER_BOTTOM.fullmatch(row):
            if in_composer:
                end = i + 1
            in_composer = False
    return ''.join(rows[start + end:]) if end else text


def dsh_approval_candidate(text):
    """Recognize native approval chrome for a Terminal-only handoff."""
    labels = set()
    for row in reversed(SGR.sub('', dsh_current_screen(text)).splitlines()[-96:]):
        row = row.strip()
        if DSH_HEADER.fullmatch(row) or DSH_COMPOSER_EXPAND_ROW.fullmatch(row):
            return False
        if DSH_APPROVAL_HEADER.fullmatch(row) or DSH_APPROVAL_HINT.fullmatch(row):
            return True
        if row in DSH_APPROVAL_OPTIONS and DSH_APPROVAL_OPTIONS[row] <= labels:
            return True
        if option := NUMBERED_ROW.fullmatch(row):
            labels.add(option[3])
    return False


def agy_approval_candidate(text):
    """Recognize the active run-command menu for terminal review only."""
    tail = [row.strip() for row in SGR.sub('', text).splitlines() if row.strip()][-40:]
    status = agy_status(tail[-1]) if tail else ''
    if AGY_STATUS.fullmatch(status) or AGY_APPROVAL_STATUS.fullmatch(status):
        tail.pop()
    controls = AGY_APPROVAL_CONTROLS.casefold()
    hint = tail[-1].casefold() if tail else ''
    if hint == controls or (len(tail) >= 2 and ' '.join(tail[-2:]).casefold() == controls):
        return True
    if hint.startswith('↑/↓ navigate') and controls.startswith(hint):
        tail.pop()
    # A clipped capture can end on the choices. Accept wrapped lines only
    # between consecutive choices where the preceding label can wrap.
    next_number = None
    wrapped = False
    for row in reversed(tail):
        option = NUMBERED_ROW.fullmatch(row)
        if option is None:
            if row == AGY_APPROVAL_PROMPT:
                return next_number is not None and not wrapped
            if next_number is None or next_number == 1 or row.endswith(('?', '？')):
                return False
            wrapped = True
            continue
        number = int(option[2])
        if next_number is not None and number + 1 != next_number:
            return False
        if option[3].startswith('Yes, and always allow '):
            return True
        if wrapped:
            return False
        if option[3] == 'Yes, run command':
            return True
        next_number = number
    return False


def startup_candidate(text):
    """A partial consent menu must not fall through to generic numbered choices."""
    tail = [row.strip() for row in SGR.sub('', text).splitlines() if row.strip()][-4:]
    return any(re.fullmatch(r'(?:[❯›>] )?(?:[12]\. )?(?:No, exit|Yes, I accept|'
                            r'Yes, I trust this folder|Yes, use my browser|Trust and continue|'
                            r'Back to Agent Command Center|No, quit)', row) for row in tail)


def _startup_target(row):
    return bool(re.fullmatch(r'(?:/|~/|[A-Za-z]:[\\/])\S.*', row)) and '...' not in row


def _complete_startup_body(body, category, harness):
    """Check screen structure without reconstructing or authorizing its prose."""
    heading, *rows = body
    if any('...' in row or re.match(r'[>❯›]\s', row) for row in body):
        return False
    # A help link can move, but never substitutes for a warning or a path.
    rows = [row for row in rows if not re.fullmatch(
        r'(?:(?:Learn more|Help|Security guide):?\s+)?https?://\S+', row, re.I)]
    if category == 'bypass_permissions':
        if heading != 'WARNING: Claude Code running in Bypass Permissions mode':
            return False
    elif category == 'claude_in_chrome':
        if heading != 'Claude in Chrome extension detected':
            return False
    else:
        headings = ('Trust this folder?', 'Accessing workspace:' if harness == 'claude' else 'Folder access')
        if heading not in headings or not rows or not _startup_target(rows.pop(0)):
            return False
        # A standalone path fragment immediately after either target could
        # be a continuation of the path, not part of the explanation.
        if not rows or re.fullmatch(r'\S+', rows[0]):
            return False
        if harness == 'codex':
            text = ' '.join(rows)
            if re.search(r'^Note:|\b(?:subdirectory|repository root)\b', text, re.I):
                roots = [i for i, row in enumerate(rows) if re.search(r'repository root:$', row, re.I)]
                if len(roots) != 1 or roots[0]+1 >= len(rows) or not _startup_target(rows[roots[0]+1]):
                    return False
                rows = rows[roots[0]+2:]
                if not rows or re.fullmatch(r'\S+', rows[0]):
                    return False
    # Links, headings, paths and a question alone do not explain consent.
    detail = ' '.join(row for row in rows if not _startup_target(row))
    prose = re.sub(r'https?://\S+|\b(?:Learn more|Security guide)\b', '', detail).strip()
    # A missing wrapped row can splice two determiners together, even
    # though the heading, final sentence and choices are already present.
    if re.search(r'\b(?:your|the|an?)\n(?:your|the|an?)\b', '\n'.join(rows), re.I):
        return False
    if not re.search(r'[.!?]$', prose):
        return False

    # Require related evidence in the same sentence, independent of soft
    # wraps. Never use the heading, choices or help URL as warning text.
    sentences = re.split(r'(?<=[.!?])\s+', prose.casefold().replace('’', "'"))

    def explains(*patterns):
        return any(all(re.search(r'\b(?:' + pattern + r')\b', sentence)
                       for pattern in patterns) for sentence in sentences)

    execution = r'run(?:s|ning)?|execut(?:e[sd]?|ing|ion)|perform(?:s|ing)?'
    if category == 'bypass_permissions':
        unchecked = explains(
            execution, r'commands?|actions?|tools?|operations?',
            r"(?:not|never|no longer|won't) (?:ask|prompt|request|require|seek)"
            r'|without (?:first )?(?:asking|prompting|(?:your |prior )?(?:approval|permission|confirmation))'
            r'|(?:skip|bypass)(?:es|s|ing)? (?:approval|permission) checks?')
        isolation = explains(r'sandbox(?:ed)?|vm|virtual machine|isolated (?:environment|container)|container',
                             r'only|should|recommend(?:ed|s)?|use[sd]?|run')
        responsibility = explains(r'accept|assume|take|bear', r'responsibility|liability|risks?') or explains(
            r'you', r'responsible|accountable|liable')
        return unchecked and isolation and responsibility
    if category == 'claude_in_chrome':
        return explains(r'chrome|browser', r'use|access|control', r'default|signed-in tabs?')

    files = r'files?|code|scripts?'
    operations = explains(files, execution, r'read|view', r'edit|modify|write|change')
    if harness == 'codex':
        return operations and (heading == 'Trust this folder?' or explains(
            r'trust', r'folder|files|repository|project|directory'))
    return operations or explains(files, execution, r'without asking|automatically')


def startup_question(text, harness):
    """Only expose complete, current native menus. Keep the CLI's words and order."""
    if harness not in ('claude', 'codex') or not isinstance(text, str) or len(text) > 65536:
        return None
    rows = [line.strip() for line in SGR.sub('', text).replace('\xa0', ' ').splitlines() if line.strip()]
    if len(rows) < 4:
        return None
    options = [re.fullmatch(r'([❯›>] )?(?:([12])\. )?(.+)', row) for row in rows[-3:-1]]
    if not all(options) or [m[2] for m in options] not in ([None, None], ['1', '2']):
        return None
    selected = [i for i, m in enumerate(options, 1) if m[1]]
    if len(selected) != 1:
        return None
    labels = [m[3] for m in options]
    footer = rows[-1].lower().replace('•', '·')
    if harness == 'codex':
        footer = re.sub(r' · [⌃^]c quit$', '', footer)
    if harness == 'claude':
        if labels == ['No, keep browser tools off', 'Yes, use my browser']:
            if footer != 'enter to confirm · esc to keep browser tools off':
                return None
            category = 'claude_in_chrome'
        elif not re.fullmatch(r'enter (?:to )?(?:confirm|continue) · esc (?:to )?(?:cancel|exit|close)', footer):
            return None
        elif set(labels) == {'No, exit', 'Yes, I accept'}:
            category = 'bypass_permissions'
        elif set(labels) == {'No, exit', 'Yes, I trust this folder'}:
            category = 'folder_trust'
        else:
            return None
    elif (labels, footer) in [
            (['Trust and continue', 'Quit'], 'enter continue · esc quit'),
            (['Trust and continue', 'Back to Agent Command Center'], 'enter continue · esc back')]:
        category = 'folder_trust'
    else:
        return None
    body = rows[:-3]
    while body and re.fullmatch(r'[─━]+', body[0]):
        body.pop(0)
    if not body or not _complete_startup_body(body, category, harness):
        return None
    prompt = '\n'.join(body)
    if len(prompt) > 1000 or any(c in prompt for c in ('\ufffd', '\x00', '\x1b', '…', '❯', '›')):
        return None
    return dict(kind='question', harness=harness, mode='choice', body=prompt, startup=category,
                choices=[dict(id=i, label=label) for i, label in enumerate(labels, 1)],
                selected=selected[0], position=0, count=1, multiple=False,
                draft='', control=rows[-1], _submit=True)


def question_candidate(text):
    text = SGR.sub('', text)
    return (_has_panel_cue(text)
            or any(cue in text for cue in ('Yes, I accept', 'Yes, I trust this folder', 'Yes, use my browser'))
            or ('Type something else' in text and bool(re.search(r'(?m)^  ❯    (?:Next|Submit) *$', text)))
            or bool(re.search(r'(?m)^ {0,6}[›❯>] ?[1-9]\. \S', text))
            or agy_approval_candidate(text)
            or hermes_approval_locale(text.splitlines()) is not None)


def hermes_approval_locale(rows):
    """Identify the classic approval locale from its footer, even if the box is cut."""
    tail = [row.strip() for row in rows if row.strip()][-5:]
    if len(tail) != 5:
        return None
    hint, status, top, prompt, bottom = tail
    match = HERMES_APPROVAL_HINT.fullmatch(hint)
    if (match and STATUS.match(status) and RULE.fullmatch(top) and top == bottom
            and HERMES_APPROVAL_PROMPT.fullmatch(prompt)):
        return match.lastgroup
    return None


def parse_question(text, harness):
    if startup := startup_question(text, harness):
        return startup
    parser = {'hermes': parse_hermes_question, 'codex': parse_codex_question, 'dsh': parse_dsh_question, 'agy': parse_agy_question}.get(harness)
    return parser(text) if parser else None
