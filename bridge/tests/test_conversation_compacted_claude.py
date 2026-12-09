"""A compacted Claude transcript starts with metadata and large snapshots."""
import json
import os

import pytest

from conversation_history import HistoryUnavailable
from conversation_readers import MAX_SCAN, open_reader

SID = 'a6ebe00c-1111-4222-8333-123456789abc'
OLD = '4d13fadf-1111-4222-8333-123456789abc'


def compacted(tmp_path, owner=SID):
    path = tmp_path / (SID + '.jsonl')
    records = [
        {'type': 'ai-title', 'sessionId': owner},
        {'type': 'derived-from', 'v': 1, 'sessionId': owner,
         'sessions': [{'type': 'claude_code_session', 'id': OLD, 'via': 'compact'}]},
        *[{'type': 'file-history-snapshot', 'snapshot': 'x' * 15360}] * 20,
        {'type': 'user', 'sessionId': owner, 'cwd': str(tmp_path), 'uuid': 'u1',
         'timestamp': '2026-12-08T15:14:00Z', 'message': {'role': 'user', 'content': 'after the move'}},
    ]
    path.write_text(''.join(json.dumps(record) + '\n' for record in records))
    assert path.stat().st_size > 300_000
    return {'name': 'Agent', 'program': 'claude-code', 'history_binding': 'bound',
            'history_session_id': SID, 'transcript_path': str(path)}


def test_reads_a_compacted_file(tmp_path):
    with open_reader(compacted(tmp_path.resolve())) as reader:
        page = reader.read_page()
        reader.assert_identity()
        assert [event['text'] for event in page['events'] if event['kind'] == 'text'] == ['after the move']
        assert reader.cwd == str(tmp_path.resolve())


def test_rejects_a_file_of_another_session(tmp_path):
    with pytest.raises(HistoryUnavailable, match='history_changed'):
        with open_reader(compacted(tmp_path.resolve(), owner=OLD)):
            pass


def test_the_long_scan_happens_once_per_file(tmp_path, monkeypatch):
    row = compacted(tmp_path.resolve())
    scans = []
    real = os.pread

    def pread(fd, size, offset):
        if size == MAX_SCAN and offset == 0:
            scans.append(size)
        return real(fd, size, offset)

    monkeypatch.setattr(os, 'pread', pread)
    for _ in range(2):
        with open_reader(row) as reader:
            reader.read_page()
            reader.assert_identity()
            assert reader.cwd == str(tmp_path.resolve())
    assert len(scans) == 1
