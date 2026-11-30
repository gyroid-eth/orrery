"""The Reader's full-body lookup is a receipt-preserving read."""
import sqlite3
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import orrery_backend as backend


def test_query_mail_message_returns_the_body_without_marking_it_read(tmp_path, monkeypatch):
    database = tmp_path / 'mail.sqlite3'
    connection = sqlite3.connect(database)
    connection.executescript('''
        CREATE TABLE projects (id INTEGER PRIMARY KEY, human_key TEXT);
        CREATE TABLE agents (id INTEGER PRIMARY KEY, name TEXT);
        CREATE TABLE messages (id INTEGER PRIMARY KEY, project_id INTEGER,
            created_ts TEXT, subject TEXT, body_md TEXT, importance TEXT,
            thread_id TEXT, sender_id INTEGER);
        CREATE TABLE message_recipients (message_id INTEGER, agent_id INTEGER,
            kind TEXT, read_ts TEXT, ack_ts TEXT);
        INSERT INTO projects VALUES (1, 'fixture');
        INSERT INTO agents VALUES (1, 'Sender'), (2, 'Reader');
        INSERT INTO messages VALUES (1, 1, '2026-01-02T03:04:05Z', 'Subject',
            'Full body\nSecond line.', 'high', 'thread-1', 1);
        INSERT INTO message_recipients VALUES (1, 2, 'to', NULL, NULL);
    ''')
    connection.commit()
    receipt = 'SELECT read_ts, ack_ts FROM message_recipients WHERE message_id=1'
    before = connection.execute(receipt).fetchone()
    monkeypatch.setattr(backend, 'MAIL_DB', str(database))
    monkeypatch.setattr(backend, 'MAIL_PROJECT_KEY', 'fixture')

    message = backend.query_mail_message(1)

    assert message is not None
    assert message['id'] == 1
    assert message['body_md'] == 'Full body\nSecond line.'
    assert message['sender'] == 'Sender'
    assert connection.execute(receipt).fetchone() == before == (None, None)
    assert backend.query_mail_message(999) is None
    connection.close()
