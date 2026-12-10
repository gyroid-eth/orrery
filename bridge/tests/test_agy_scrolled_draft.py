"""Regression for #622: a native clipped Antigravity draft is not a failed paste."""

import os
from pathlib import Path
import shlex

import pytest

import control_server as control
import pane_submission as submission


RULE = '\x1b[90m' + '─' * 80 + '\x1b[39m'
PROMPT = '\x1b[94m>\x1b[39m '
FOOTER = 'plan · Gemini 4 Neon · high'


def screen(rows, cursor, *, generation=1, process=200, width=80, height=24,
           start=None, changed=None, busy=False, bracketed=1):
    """Model the measured 1.5.28 viewport: 12 visual rows plus scroll markers."""
    total = len(rows)
    start = max(0, min(cursor, total-12)) if start is None else start
    end = min(total, start+12)
    shown = list(rows[start:end])
    if changed is not None:
        index, value = changed
        if start <= index < end:
            shown[index-start] = value
    if not shown:
        shown = ['']
    if start:
        content = [PROMPT + f'\x1b[90m↑ {start} more lines\x1b[39m',
                   *['  ' + row for row in shown]]
    else:
        content = [PROMPT + shown[0], *['  ' + row for row in shown[1:]]]
    if end < total:
        content.append(f'  \x1b[90m↓ {total-end} more lines\x1b[39m')
    lines = [*(['⠁ Working…'] if busy else []), RULE, *content, RULE, FOOTER]
    lines += [''] * (height-len(lines))
    y = int(busy)+1+bool(start)+cursor-start
    x = 2 + submission._row_width(shown[cursor-start])
    state = f'{generation}:100:%1:$1:@1:{process}:{y}:{x}:{width}:{height}:0:0:0'
    meta = f'/tmp/fixture.sock\t100\t%1\t{process}\t{y}\t0\t{x}\t{bracketed}\tagy\t0\t{state}'
    return meta, lines


def parse(meta, rows):
    return submission.agy_draft_page(submission.frame(meta, rows, '%1'), rows)


def rows_for(n):
    return [f'検証用の日本語文章 {i:02d}' for i in range(n)]


@pytest.mark.parametrize('n', [19, 33, 100])
def test_all_pages_match_with_overlapping_rows(n):
    rows = rows_for(n)
    bottom = parse(*screen(rows, n-1))
    assert bottom.at_end and bottom.above
    proof = submission.AgyDraftProof(bottom, '\n'.join(rows))
    assert proof.add(bottom)
    while action := proof.next_move():
        key, count, target = action
        assert key in ('Up', 'C-Home') and (count is None or count > 0)
        page = parse(*screen(rows, target))
        assert proof.add(page)
    assert proof.complete()
    assert proof.add(bottom)


def test_only_suffix_is_not_a_proof():
    rows = rows_for(19)
    bottom = parse(*screen(rows, 18))
    proof = submission.AgyDraftProof(bottom, '\n'.join(rows))
    assert proof.add(bottom)
    assert not proof.complete()
    changed = parse(*screen(rows, 0, changed=(0, '変更済みの先頭行')))
    assert proof.add(changed)
    assert not proof.complete()


def test_visible_interior_whitespace_edit_is_not_a_proof():
    rows = rows_for(19)
    bottom = parse(*screen(rows, 18))
    proof = submission.AgyDraftProof(bottom, '\n'.join(rows))
    assert proof.add(bottom)
    changed = rows[0].replace(' ', '  ')
    assert proof.add(parse(*screen(rows, 0, changed=(0, changed))))
    assert not proof.complete()


def test_changed_overlap_is_not_a_proof():
    rows = rows_for(19)
    bottom = parse(*screen(rows, 18))
    proof = submission.AgyDraftProof(bottom, '\n'.join(rows))
    assert proof.add(bottom)
    assert not proof.add(parse(*screen(rows, 0, changed=(8, '変更された重複行'))))


@pytest.mark.parametrize('fault', ['no-generation', 'busy', 'paste-off', 'unframed', 'fake-marker', 'oversize'])
def test_page_requires_native_idle_frame(fault):
    rows = rows_for(200 if fault == 'oversize' else 19)
    meta, lines = screen(rows, len(rows)-1, busy=fault == 'busy', bracketed=0 if fault == 'paste-off' else 1)
    if fault == 'no-generation':
        meta = meta.replace('\t1:100:', '\t:100:')
    if fault == 'unframed':
        lines[0] = 'not a rule'
    if fault == 'fake-marker':
        lines[1] = PROMPT + f'↑ {len(rows)-12} more lines'
        assert not parse(meta, lines) or not parse(meta, lines).above
    else:
        assert parse(meta, lines) is None


@pytest.mark.asyncio
@pytest.mark.parametrize('fault', [None, 'hidden-edit', 'overlap-edit', 'target-change',
                                   'resize', 'navigation-refused', 'enter-refused', 'restored-edit',
                                   'existing-draft', 'no-generation'])
async def test_host_verifies_full_scrolled_draft_before_one_enter(monkeypatch, tmp_path, fault):
    rows = rows_for(33)
    text = '\n'.join(rows)
    bridge = control.TmuxControlBridge(control.ControlConfig(
        '127.0.0.1', 0, 'Fixture', 'tmux', history_dir=tmp_path))
    bridge.master_fd = 100
    monkeypatch.setattr(bridge, '_read_ready', lambda: None)
    monkeypatch.setattr(control, 'admit_command', lambda *args, **kwargs: None)
    monkeypatch.setattr(submission, 'try_lock', lambda _: os.open(os.devnull, os.O_RDONLY))
    monkeypatch.setattr(submission, 'POLL', .002)
    monkeypatch.setattr(submission, 'REDRAW_GRACE', .03)
    monkeypatch.setattr(submission, 'TIMEOUT', .12)
    monkeypatch.setattr(submission, 'SUBMISSION_CLEAR_GRACE', .001)
    stage = 'existing' if fault == 'existing-draft' else 'empty'
    cursor = len(rows)-1
    generation = 1
    moved = False
    restored = False
    keys = []
    pastes = 0
    enter_effects = 0

    def current():
        if stage in ('empty', 'accepted'):
            return screen([''], 0, generation=generation)
        if stage == 'existing':
            return screen(rows, cursor, generation=generation)
        change = None
        if moved and not restored:
            if fault == 'hidden-edit':
                change = (0, '異なる先頭行')
            elif fault == 'overlap-edit':
                change = (21, '異なる重複行')
        if restored and fault == 'restored-edit':
            change = (len(rows)-1, '異なる末尾行')
        meta, lines = screen(rows, cursor, generation=generation,
                             process=201 if moved and fault == 'target-change' else 200,
                             width=81 if moved and fault == 'resize' else 80,
                             changed=change)
        if fault == 'no-generation':
            meta = meta.replace(f'\t{generation}:100:', '\t:100:')
        return meta, lines

    async def write(data, *, before_first=None):
        nonlocal stage, cursor, generation, moved, restored, pastes, enter_effects
        if before_first is not None:
            before_first()
        args = shlex.split(data.decode())
        meta, lines = current()
        output = []
        if args[0] == 'display-message':
            output = [meta]
        elif args[0] == 'capture-pane':
            output = lines
        elif args[0] == 'load-buffer':
            assert Path(args[-1]).read_text() == text
        elif args[0] == 'paste-buffer':
            pastes += 1
            generation += 1
            stage = 'pasted'
        elif args[0] == 'if-shell':
            command = shlex.split(args[5])
            key = command[-1]
            keys.append(key)
            if key == 'C-m':
                if fault == 'enter-refused':
                    output = [submission.KEY_REFUSED]
                else:
                    enter_effects += 1
                    generation += 1
                    stage = 'accepted'
            elif fault == 'navigation-refused':
                output = [submission.KEY_REFUSED]
            else:
                generation += 1
                moved = True
                if key == 'Up':
                    cursor -= int(command[command.index('-N')+1])
                elif key == 'C-Home':
                    cursor = 0
                elif key == 'C-End':
                    cursor = len(rows)-1
                    restored = True
                else:
                    pytest.fail(f'unexpected key: {key}')
        elif args[0] != 'delete-buffer':
            pytest.fail(f'unexpected command: {args[0]}')
        for part in ([[], output] if args[0] == 'if-shell' else [output]):
            pending = bridge._pending_blocks.popleft()
            bridge._bounded_blocks.pop(pending, None)
            if pending is not None:
                pending.set_result(control.CommandResult(
                    ok=True, lines=part, revision=bridge._approval_generation('%1')))

    monkeypatch.setattr(bridge, '_write_master', write)
    diagnostics = {}
    result = await bridge.submit_prompt('%1', text, diagnostics=diagnostics)
    if fault is None:
        assert result == 'accepted', diagnostics
        assert keys == ['Up', 'Up', 'C-Home', 'C-End', 'C-m']
        assert pastes == enter_effects == 1
    else:
        assert result in ('unknown', 'refused'), (result, diagnostics)
        assert enter_effects == 0
        assert keys.count('C-m') == int(fault == 'enter-refused')
        assert pastes == (0 if fault == 'existing-draft' else 1)
