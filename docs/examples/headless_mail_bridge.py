#!/usr/bin/env python3
"""Run under agentstack-persistent with a legacy Claude headless profile."""

import json
import os
import select
import signal
import socket
import sqlite3
import subprocess
import sys
import time
from contextlib import closing, contextmanager
from pathlib import Path


CONTRACT = "orrery-mail-notification-reply-v1"
WAKE_LIMIT = 1_048_576
PROTOCOL_VERSION = "2025-06-18"


class BridgeError(Exception):
    pass


def handoff(message):
    """Replace this with a service adapter that uses message["id"] as its key."""
    return message["body_md"]


class MailProxy:
    def __init__(self, process):
        self.process = process
        self.request_id = 0
        self.response_buffer = bytearray()
        result = self.request("initialize", {
            "protocolVersion": PROTOCOL_VERSION,
            "capabilities": {},
            "clientInfo": {"name": "headless-mail-example", "version": "1"},
        })
        if result.get("protocolVersion") != PROTOCOL_VERSION:
            raise BridgeError("unsupported MCP protocol version")
        self.write({"method": "notifications/initialized"})

    def write(self, frame):
        self.process.stdin.write((json.dumps({"jsonrpc": "2.0", **frame}) + "\n").encode("utf-8"))
        self.process.stdin.flush()

    def request(self, method, params):
        self.request_id += 1
        self.write({"id": self.request_id, "method": method, "params": params})
        deadline = time.monotonic() + 30
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise BridgeError("Mail proxy timed out")

            end = self.response_buffer.find(b"\n")
            if end != -1:
                frame = json.loads(self.response_buffer[:end])
                del self.response_buffer[:end + 1]
                if not isinstance(frame, dict):
                    raise BridgeError("unexpected Mail proxy response")
                if "method" in frame or frame.get("id") != self.request_id:
                    continue
                if "error" in frame or "result" not in frame:
                    raise BridgeError("unexpected Mail proxy response")
                return frame["result"]

            ready, _, _ = select.select([self.process.stdout], [], [], remaining)
            if not ready:
                raise BridgeError("Mail proxy timed out")
            data = os.read(self.process.stdout.fileno(), 65536)
            if not data:
                raise BridgeError("Mail proxy closed its output")
            self.response_buffer.extend(data)

    def call(self, name, arguments):
        result = self.request("tools/call", {"name": name, "arguments": arguments})
        if result.get("isError") or not isinstance(result.get("structuredContent"), dict):
            raise BridgeError(f"{name} failed")
        return result["structuredContent"]


@contextmanager
def bound_mail(server):
    command = [server["command"], *server.get("args", [])]
    environment = {**os.environ, **server.get("env", {})}
    with subprocess.Popen(command, env=environment, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as process:
        try:
            yield MailProxy(process)
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    process.kill()


def deliver(server, journal, message_id):
    entry = journal.execute("SELECT status FROM replies WHERE message_id = ?", (message_id,)).fetchone()
    status = entry[0] if entry else None
    if status == "replied":
        return
    if status == "pending":
        raise BridgeError("previous handoff or send may have completed; check it before retrying")

    with bound_mail(server) as mail:
        if status is None:
            inbox = mail.call("fetch_inbox", {
                "include_bodies": True, "limit": 100, "since_id": message_id - 1,
            })["result"]
            message = next((item for item in inbox if item["id"] == message_id), None)
            if message is None:
                raise BridgeError("the wake message is outside this inbox fetch")
            recipient = message["from"]
            thread_id = message.get("thread_id") or str(message_id)
            subject = message["subject"]
            if not subject.lower().startswith("re:"):
                subject = f"Re: {subject}"

            # Commit before calling anything that could have an external effect.
            # The legacy send tool has no idempotency key for an uncertain send.
            with journal:
                journal.execute("INSERT INTO replies VALUES (?, 'pending')", (message_id,))
            try:
                body = handoff(message)
            except Exception as exc:
                raise BridgeError("external handoff failed") from exc
            sent = mail.call("send_message", {
                "to": [recipient], "thread_id": thread_id,
                "subject": subject[:500], "body_md": body,
            })
            deliveries = sent.get("deliveries", [])
            if len(deliveries) != 1:
                raise BridgeError("Mail did not confirm the reply")
            reply = deliveries[0]["payload"]
            if (type(reply.get("id")) is not int or reply["id"] <= 0
                    or reply.get("to") != [recipient] or reply.get("thread_id") != thread_id):
                raise BridgeError("Mail did not confirm the reply")
            with journal:
                journal.execute("UPDATE replies SET status = 'sent' WHERE message_id = ?", (message_id,))

        ack = mail.call("acknowledge_message", {"message_id": message_id})
        if ack.get("message_id") != message_id or ack.get("acknowledged") is not True:
            raise BridgeError("Mail did not confirm the acknowledgement")
        with journal:
            journal.execute("UPDATE replies SET status = 'replied' WHERE message_id = ?", (message_id,))


def handle(connection, server, journal, agent_name):
    connection.settimeout(10)
    with connection.makefile("rb") as incoming:
        line = incoming.readline(WAKE_LIMIT + 1)
    if len(line) > WAKE_LIMIT or not line.endswith(b"\n"):
        raise BridgeError("invalid wake frame")
    request = json.loads(line)
    if not isinstance(request, dict) or (
        request.get("version"), request.get("contract"), request.get("type"), request.get("agent_name")
    ) != (1, CONTRACT, "mail-notification", agent_name):
        raise BridgeError("invalid wake request")
    wire_id = request["message"]["id"]
    if type(wire_id) is int:
        message_id = wire_id
    elif isinstance(wire_id, str) and wire_id.isascii() and wire_id.isdecimal():
        message_id = int(wire_id)
    else:
        raise BridgeError("invalid Mail message ID")
    if not 1 <= message_id <= 2**63 - 1:
        raise BridgeError("invalid Mail message ID")
    deliver(server, journal, message_id)
    result = {"version": 1, "contract": CONTRACT, "status": "replied", "message_id": wire_id}
    connection.sendall((json.dumps(result) + "\n").encode("utf-8"))


def stop(_signum, _frame):
    raise SystemExit(0)


def main():
    os.umask(0o077)
    signal.signal(signal.SIGTERM, stop)
    config = Path(os.environ["AGENTSTACK_PERSISTENT_MCP_CONFIG"])
    server = json.loads(config.read_text(encoding="utf-8"))["mcpServers"]["orrery-mail"]
    path = Path(os.environ["AGENTSTACK_PERSISTENT_WAKE_SOCKET"])
    state = Path(os.environ["AGENTSTACK_PERSISTENT_STATE_DIR"])
    agent_name = os.environ["AGENT_NAME"]
    with closing(sqlite3.connect(state / "headless-mail-replies.sqlite3")) as journal:
        with journal:
            journal.execute("CREATE TABLE IF NOT EXISTS replies (message_id INTEGER PRIMARY KEY, status TEXT)")
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as listener:
            listener.bind(str(path))
            try:
                path.chmod(0o600)
                listener.listen()
                while True:
                    connection, _ = listener.accept()
                    with connection:
                        try:
                            handle(connection, server, journal, agent_name)
                        except BridgeError as exc:
                            print(f"Wake incomplete: {exc}", file=sys.stderr)
                        except (OSError, ValueError, TypeError, KeyError, sqlite3.Error):
                            print("Wake incomplete: invalid data or transport failure", file=sys.stderr)
            finally:
                path.unlink(missing_ok=True)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
