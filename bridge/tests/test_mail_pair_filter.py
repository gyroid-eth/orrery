"""Direct Mail records keep only names (remote names are qualified); an edge has parties.

The Mini graph counts Mail through party metadata, while a direct delivery is
stored as a remote `Name@machine` sender and a bare local recipient (or the
reverse). Selecting such an edge must show both directions, and two same-named
agents on different machines must never be blended.
"""
from __future__ import annotations

import json
import shutil
import socket
import sqlite3
import subprocess
import sys
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

BRIDGE = Path(__file__).resolve().parents[1]
MAIL = BRIDGE / "mail_view.js"
NODE = shutil.which("node")

START = "/* ── mail pair matching helpers"
END = "/* ── end mail pair matching helpers"

SCHEMA = """
CREATE TABLE projects (id INTEGER PRIMARY KEY, human_key TEXT NOT NULL);
CREATE TABLE agents (id INTEGER PRIMARY KEY, name TEXT NOT NULL);
CREATE TABLE messages (
    id INTEGER PRIMARY KEY, project_id INTEGER NOT NULL, sender_id INTEGER NOT NULL,
    created_ts TEXT NOT NULL, subject TEXT, body_md TEXT, importance TEXT, thread_id TEXT
);
CREATE TABLE message_recipients (message_id INTEGER, agent_id INTEGER, kind TEXT);
"""

AGENTS = [
    (1, "RelayAlpha"),
    (2, "RelayBeta@wsl"),
    (3, "RelayAlpha@wsl"),
    (4, "RelayGamma@cluster"),
    (5, "RelayDelta"),
]

MESSAGES = [
    (101, 1, 2, "Build is green"),
    (102, 2, 1, "Checks finished"),
    (103, 3, 2, "Other alpha note"),
    (104, 2, 3, "Other alpha reply"),
    (105, 4, 2, "Cluster ready"),
    (106, 5, 1, "Local handoff"),
    (107, 1, 5, "Local handoff reply"),
    (108, 2, 4, "Remote remote"),
    (109, 4, 2, "Remote remote reply"),
]


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def make_db(path: Path) -> None:
    connection = sqlite3.connect(path)
    connection.executescript(SCHEMA)
    connection.execute("INSERT INTO projects VALUES (1, 'fixture-mail-pair')")
    connection.executemany("INSERT INTO agents VALUES (?,?)", AGENTS)
    for index, (message_id, sender_id, recipient_id, subject) in enumerate(MESSAGES):
        connection.execute(
            "INSERT INTO messages VALUES (?,?,?,?,?,?,?,?)",
            (message_id, 1, sender_id,
             time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(1_790_000_000 + index)),
             subject, subject + " body.", "normal", None),
        )
        connection.execute("INSERT INTO message_recipients VALUES (?,?,?)",
                           (message_id, recipient_id, "to"))
    connection.commit()
    connection.close()


class DashboardHandler(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802 - BaseHTTPRequestHandler API
        if self.path.startswith("/api/version"):
            payload = {"api": 59, "scope_mode": "project"}
        else:
            payload = {"ok": True, "agents": [], "edges": [], "messages": []}
        body = json.dumps(payload).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_args):
        pass


@pytest.fixture()
def mail_backend(tmp_path):
    """A real orrery_backend.py on free loopback ports and a throwaway Mail db."""
    dashboard = ThreadingHTTPServer(("127.0.0.1", 0), DashboardHandler)
    dashboard_thread = threading.Thread(target=dashboard.serve_forever, daemon=True)
    dashboard_thread.start()
    db = tmp_path / "mail.sqlite3"
    make_db(db)
    port = free_port()
    state = tmp_path / "agentstack"
    env = dict(__import__("os").environ)
    env.update({
        "AGENTSTACK_HOME": str(state),
        "ORRERY_MAIL_DB": str(db),
        "ORRERY_PROJECT_KEY": "fixture-mail-pair",
        "ORRERY_DASHBOARD_URL": f"http://127.0.0.1:{dashboard.server_port}",
        "PYTHONUNBUFFERED": "1",
    })
    proc = subprocess.Popen(
        [sys.executable, str(BRIDGE / "orrery_backend.py"), "--port", str(port),
         "--tmux-bin", shutil.which("true") or "/usr/bin/true"],
        cwd=str(BRIDGE.parent), env=env,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
    )
    base = f"http://127.0.0.1:{port}"
    try:
        deadline = time.time() + 20
        while time.time() < deadline:
            if proc.poll() is not None:
                raise AssertionError(proc.stdout.read())
            try:
                with urllib.request.urlopen(base + "/telemetry/health", timeout=1) as response:
                    if response.status == 200:
                        break
            except OSError:
                time.sleep(0.1)
        else:
            raise AssertionError("backend did not answer /telemetry/health")
        yield base
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)
        if proc.stdout:
            proc.stdout.close()
        dashboard.shutdown()
        dashboard_thread.join(timeout=5)


def test_backend_serves_direct_mail_with_bare_local_and_qualified_remote_names(mail_backend):
    with urllib.request.urlopen(mail_backend + "/telemetry/mail/recent?limit=40", timeout=5) as response:
        payload = json.loads(response.read())
    messages = payload["messages"]
    assert len(messages) == len(MESSAGES)
    assert {message["sender"] for message in messages} == {
        "RelayAlpha", "RelayBeta@wsl", "RelayAlpha@wsl",
        "RelayGamma@cluster", "RelayDelta",
    }
    for message in messages:
        assert "sender_party" not in message
        assert "party_key" not in message
        assert message["recipients"]
        for recipient in message["recipients"]:
            assert set(recipient) == {"name", "kind"}
            assert recipient["name"] in {
                "RelayAlpha", "RelayDelta", "RelayBeta@wsl",
                "RelayAlpha@wsl", "RelayGamma@cluster",
            }
    # The real inbound shape: qualified remote sender, bare local recipient.
    inbound = next(message for message in messages if message["subject"] == "Checks finished")
    assert inbound["sender"] == "RelayBeta@wsl"
    assert inbound["recipients"] == [{"name": "RelayAlpha", "kind": "to"}]
    subjects = {message["subject"] for message in messages}
    assert {"Build is green", "Checks finished", "Other alpha note", "Other alpha reply"} <= subjects


HARNESS = r"""
const fs = require('fs');
const source = fs.readFileSync(process.argv[1], 'utf8');
const start = source.indexOf(START);
const end = source.indexOf(END, start);
if (start < 0 || end < 0) throw new Error('mail pair helper block is missing');
eval(source.slice(start, end));

const party = (key, name, machine, local) => ({
  key,
  name,
  qualified_name: name + '@' + machine,
  machine_slug: machine,
  machine_name: machine[0].toUpperCase() + machine.slice(1),
  isLocal: local,
  party: {v: 1, mail_instance_id: machine, agent_id: key.split(':').pop()},
});
const message = (sender, recipients) => ({
  sender,
  recipients: recipients.map(name => ({name, kind: 'to'})),
});
const alphaStudio = party('v1:studio:1', 'RelayAlpha', 'studio', true);
const betaWsl = party('v1:wsl:2', 'RelayBeta', 'wsl', false);
const deltaStudio = party('v1:studio:5', 'RelayDelta', 'studio', true);
const gammaCluster = party('v1:cluster:4', 'RelayGamma', 'cluster', false);
const alphaWsl = party('v1:wsl:3', 'RelayAlpha', 'wsl', false);

const result = {};
result.local = [
  messageMatchesPartyPair(message('RelayAlpha@studio', ['RelayDelta@studio']), [alphaStudio, deltaStudio]),
  messageMatchesPartyPair(message('RelayDelta@studio', ['RelayAlpha@studio']), [alphaStudio, deltaStudio]),
];
result.remote = [
  messageMatchesPartyPair(message('RelayBeta@wsl', ['RelayGamma@cluster']), [betaWsl, gammaCluster]),
  messageMatchesPartyPair(message('RelayGamma@cluster', ['RelayBeta@wsl']), [betaWsl, gammaCluster]),
];
result.cross = [
  messageMatchesPartyPair(message('RelayAlpha@studio', ['RelayBeta@wsl']), [alphaStudio, betaWsl]),
  messageMatchesPartyPair(message('RelayBeta@wsl', ['RelayAlpha@studio']), [alphaStudio, betaWsl]),
];
result.sameNameOtherMachine = messageMatchesPartyPair(
  message('RelayAlpha@wsl', ['RelayBeta@wsl']), [alphaStudio, betaWsl]);
result.sameNamePair = messageMatchesPartyPair(
  message('RelayAlpha', ['RelayAlpha']), [alphaStudio, alphaWsl]);
result.qualifiedSameNamePair = messageMatchesPartyPair(
  message('RelayAlpha@wsl', ['RelayAlpha@studio']), [alphaStudio, alphaWsl]);
result.realInbound = messageMatchesPartyPair(
  message('RelayBeta@wsl', ['RelayAlpha']), [alphaStudio, betaWsl]);
result.realOutbound = messageMatchesPartyPair(
  message('RelayAlpha', ['RelayBeta@wsl']), [alphaStudio, betaWsl]);
result.realNameInbound = messageMatchesNamePair(
  message('RelayBeta@wsl', ['RelayAlpha']), ['RelayAlpha', 'RelayBeta']);
result.realNameOutbound = messageMatchesNamePair(
  message('RelayAlpha', ['RelayBeta@wsl']), ['RelayAlpha', 'RelayBeta']);
result.qualifiedNamePair = messageMatchesNamePair(
  message('RelayBeta@wsl', ['RelayAlpha']), ['RelayAlpha', 'RelayBeta@wsl']);
result.typedParty = messageMatchesPartyPair({
  senderParty: alphaStudio, recipients: [{name: 'RelayBeta', kind: 'to', party_key: betaWsl.key}],
}, [alphaStudio, betaWsl]);
result.typedMismatch = messageMatchesPartyPair({
  senderParty: alphaWsl, recipients: [{name: 'RelayBeta', kind: 'to', party_key: betaWsl.key}],
}, [alphaStudio, betaWsl]);
console.log(JSON.stringify(result));
"""


def test_pair_matching_covers_local_remote_and_cross_machine_both_ways():
    if not NODE:
        pytest.skip("node is not installed")
    source = MAIL.read_text(encoding="utf-8")
    assert START in source and END in source
    script = HARNESS.replace("START", json.dumps(START)).replace("END", json.dumps(END))
    result = subprocess.run([NODE, "-e", script, str(MAIL)], text=True, capture_output=True, timeout=30)
    assert result.returncode == 0, result.stderr
    matched = json.loads(result.stdout)
    assert matched["local"] == [True, True]
    assert matched["remote"] == [True, True]
    assert matched["cross"] == [True, True]
    assert matched["sameNameOtherMachine"] is False
    assert matched["sameNamePair"] is False
    assert matched["qualifiedSameNamePair"] is True
    assert matched["realInbound"] is True
    assert matched["realOutbound"] is True
    assert matched["realNameInbound"] is True
    assert matched["realNameOutbound"] is True
    assert matched["qualifiedNamePair"] is True
    assert matched["typedParty"] is True
    assert matched["typedMismatch"] is False
