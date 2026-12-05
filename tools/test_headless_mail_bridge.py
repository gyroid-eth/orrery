"""Run the documented bridge against a private wake socket and fake stdio proxy."""

import json
import os
from pathlib import Path
import socket
import stat
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager

import pytest


EXAMPLE = Path(__file__).resolve().parents[1] / "docs" / "examples" / "headless_mail_bridge.py"
CONTRACT = "orrery-mail-notification-reply-v1"
BODY = "Example **Markdown** — こんにちは"
PROXY = r"""
import json
import os
from pathlib import Path
import sys

log = Path(os.environ["FAKE_MAIL_LOG"])
mode = os.environ["FAKE_MAIL_MODE"]
initialized = False
for line in sys.stdin:
    request = json.loads(line)
    assert request["jsonrpc"] == "2.0"
    method = request["method"]
    if method == "initialize":
        result = {"protocolVersion": request["params"]["protocolVersion"],
                  "capabilities": {"tools": {}}, "serverInfo": {"name": "fake-mail", "version": "1"}}
    elif method == "notifications/initialized":
        assert "id" not in request
        initialized = True
        continue
    else:
        assert initialized and method == "tools/call"
        name = request["params"]["name"]
        arguments = request["params"]["arguments"]
        with log.open("a", encoding="utf-8") as output:
            output.write(json.dumps([name, arguments]) + "\n")
        if name == "fetch_inbox":
            structured = {"result": [
                {"id": 43, "from": "OtherAgent", "subject": "Other", "body_md": "Ignore me"},
                {"id": 42, "from": "SenderAgent", "subject": "A question",
                 "body_md": os.environ["FAKE_MAIL_BODY"],
                 "thread_id": json.loads(os.environ["FAKE_MAIL_THREAD"])},
            ]}
        elif name == "send_message":
            if mode == "lose-send-result":
                break  # The send was recorded, but the client cannot confirm it.
            structured = {"count": 1, "verified_sender": True, "deliveries": [{"payload": {
                "id": 48, "to": arguments["to"], "thread_id": arguments["thread_id"],
            }}]}
        elif name == "acknowledge_message":
            calls = [json.loads(item)[0] for item in log.read_text(encoding="utf-8").splitlines()]
            if mode == "fail-first-ack" and calls.count(name) == 1:
                structured = {"message_id": arguments["message_id"], "acknowledged": False}
            else:
                structured = {"message_id": arguments["message_id"], "acknowledged": True}
        else:
            raise AssertionError(name)
        result = {"content": [{"type": "text", "text": json.dumps(structured)}],
                  "structuredContent": structured, "isError": False}
    frames = [{"jsonrpc": "2.0", "id": request["id"], "result": result}]
    if mode == "notification-before-reply" and method == "tools/call" and name == "fetch_inbox":
        frames.insert(0, {"jsonrpc": "2.0", "method": "notifications/message",
                          "params": {"level": "info", "data": "Reading inbox"}})
    print("\n".join(json.dumps(frame) for frame in frames), flush=True)
"""


@pytest.fixture
def wake_socket():
    # A short path fits the Unix socket address limit on macOS and Linux.
    with tempfile.TemporaryDirectory(prefix="orrery-wake-", dir="/tmp") as directory:
        yield Path(directory) / "wake.sock"


def prepare(tmp_path, wake_socket, *, thread_id="original-thread", mode="normal"):
    fake = tmp_path / "fake_mail.py"
    fake.write_text(PROXY, encoding="utf-8")
    log = tmp_path / "mail-calls.jsonl"
    config = tmp_path / "mcp.json"
    config.write_text(json.dumps({"mcpServers": {"orrery-mail": {
        "command": sys.executable,
        "args": ["-B", str(fake)],
        "env": {"FAKE_MAIL_LOG": str(log), "FAKE_MAIL_MODE": mode,
                "FAKE_MAIL_THREAD": json.dumps(thread_id), "FAKE_MAIL_BODY": BODY},
    }}}), encoding="utf-8")
    config.chmod(0o600)
    state = tmp_path / "state"
    state.mkdir(mode=0o700)
    return log, {
        **os.environ,
        "AGENT_NAME": "ExampleBridge",
        "AGENTSTACK_PERSISTENT_MCP_CONFIG": str(config),
        "AGENTSTACK_PERSISTENT_WAKE_SOCKET": str(wake_socket),
        "AGENTSTACK_PERSISTENT_STATE_DIR": str(state),
    }


@contextmanager
def running_bridge(environment):
    with subprocess.Popen([sys.executable, "-B", str(EXAMPLE)], env=environment,
                          stderr=subprocess.PIPE, text=True) as process:
        try:
            yield process
        finally:
            if process.poll() is None:
                process.terminate()
            try:
                process.communicate(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.communicate(timeout=5)


def wake(process, path, message_id=42):
    request = {"version": 1, "contract": CONTRACT, "type": "mail-notification",
               "agent_name": "ExampleBridge", "message": {"id": message_id}}
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
            client.settimeout(5)
            try:
                client.connect(str(path))
            except (FileNotFoundError, ConnectionRefusedError):
                assert process.poll() is None, process.stderr.read()
                time.sleep(0.01)
                continue
            client.sendall((json.dumps(request) + "\n").encode("utf-8"))
            with client.makefile("rb") as reply:
                line = reply.readline()
            return json.loads(line) if line else None
    pytest.fail("bridge did not start listening")


def read_calls(log):
    return [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]


def replied(message_id=42):
    return {"version": 1, "contract": CONTRACT, "status": "replied", "message_id": message_id}


@pytest.mark.parametrize("thread_id", ["original-thread", None])
def test_replies_in_thread_and_keeps_receipt_across_restarts(tmp_path, wake_socket, thread_id):
    log, environment = prepare(tmp_path, wake_socket, thread_id=thread_id)
    with running_bridge(environment) as process:
        assert wake(process, wake_socket) == replied()
        assert stat.S_IMODE(wake_socket.stat().st_mode) == 0o600
        assert wake(process, wake_socket) == replied()

    with running_bridge(environment) as process:
        assert wake(process, wake_socket, "42") == replied("42")

    assert read_calls(log) == [
        ["fetch_inbox", {"include_bodies": True, "limit": 100, "since_id": 41}],
        ["send_message", {"to": ["SenderAgent"], "thread_id": thread_id or "42",
                          "subject": "Re: A question", "body_md": BODY}],
        ["acknowledge_message", {"message_id": 42}],
    ]


def test_proxy_notification_before_reply_does_not_interrupt_delivery(tmp_path, wake_socket):
    log, environment = prepare(tmp_path, wake_socket, mode="notification-before-reply")
    with running_bridge(environment) as process:
        assert wake(process, wake_socket) == replied()
    assert [name for name, _ in read_calls(log)] == [
        "fetch_inbox", "send_message", "acknowledge_message",
    ]


def test_redelivery_after_ack_failure_only_retries_acknowledgement(tmp_path, wake_socket):
    log, environment = prepare(tmp_path, wake_socket, mode="fail-first-ack")
    with running_bridge(environment) as process:
        assert wake(process, wake_socket) is None
    with running_bridge(environment) as process:
        assert wake(process, wake_socket) == replied()
    assert [name for name, _ in read_calls(log)] == [
        "fetch_inbox", "send_message", "acknowledge_message", "acknowledge_message",
    ]


def test_redelivery_after_a_lost_send_result_does_not_resend(tmp_path, wake_socket):
    log, environment = prepare(tmp_path, wake_socket, mode="lose-send-result")
    with running_bridge(environment) as process:
        assert wake(process, wake_socket) is None
    with running_bridge(environment) as process:
        assert wake(process, wake_socket) is None
    assert [name for name, _ in read_calls(log)] == ["fetch_inbox", "send_message"]
