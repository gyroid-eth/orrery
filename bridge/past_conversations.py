"""An agent that changed provider: what it is told of its conversation so far, and reading that conversation."""
from __future__ import annotations

import os
import time

from conversation_mail import received
from conversation_readers import HistoryUnavailable, open_reader

PREFACE = "You are continuing your own earlier conversation, which ran on another model. The person's next message:\n"
RECORD = "\n\n<past_conversation>\n"
CONTINUE = "Continue from where the conversation stopped."
MAX_BYTES = 90_000  # One command-line argument carries the first message; Codex refuses 120,000 bytes.
SHARE = 0.2
READ_SECONDS = 8


def own_words(text):
    """The person's part of a message that also carried the earlier conversation."""
    _, found, rest = text.partition(PREFACE)
    return rest.partition(RECORD)[0] if found else text


def recorded(event):
    """One event for the Reader: its Mail as Mail, and a first message without the record it carried."""
    event = received(event)
    return {**event, "text": own_words(event["text"])} if event.get("role") == "user" and event.get("text") else event


def _said(event):
    event = recorded(event)
    if event.get("kind") == "mail" and event.get("role") == "assistant":
        return "\n\n".join(f"[you sent Mail to {', '.join(map(str, mail.get('recipients') or ()))}]\n"
                           f"{mail.get('subject') or ''}\n{mail.get('body') or ''}" for mail in event["mail"])
    if event.get("kind") in ("text", "mail") and event.get("role") in ("user", "assistant"):
        body = "\n".join(mail.get("body") or "" for mail in event["mail"]) if event["kind"] == "mail" else ""
        text = (event.get("text") or "") + ("\n" + body if body else "")
        return f"[{'you' if event['role'] == 'assistant' else 'user'}]\n{text}" if text.strip() else ""
    return ""


def first_message(name, rows, message, window, request=None):
    """(start of the text, the earlier messages, how many they are, all messages or None when too long to count).

    ``rows`` are the agent's conversations, oldest first. The first message is kept, then the newest ones.
    ``request`` is the first Mail from its parent. It is kept too, or the message that has it already, up to half of the room."""
    said, complete, deadline = [], True, time.monotonic() + READ_SECONDS
    for row in reversed(rows):
        before = None
        with open_reader(row) as reader:
            while complete:
                page = reader.read_page(before=before, limit=200)
                said[:0] = filter(None, map(_said, page["events"]))
                complete = time.monotonic() < deadline and not page.get("limited")
                if not page["has_older"] or page["before"] == before:
                    break
                before = page["before"]
        if not complete:
            break
    # About three bytes a token holds for Japanese too. An unreported window counts as a small one.
    room = min(MAX_BYTES, int((window or 32_000) * SHARE * 3)) - len(message.encode())
    keep, first, mail = [], [0] if complete and said else [], None
    if request:
        subject, body = request["subject"], request["body"].strip()
        mail = next((index for index, text in enumerate(said) if body in text and (subject in text or len(body) > 80)), None)
        text = f"[{request['sender']} sent you this Mail first]\n{subject}\n{body}" if mail is None else said[mail]
        if mail not in first and len(text.encode()) <= room // 2:  # The newest messages need their part.
            if mail is None:
                said.insert(mail := len(first), text)
            first.append(mail)
    for index in [*first, *(index for index in reversed(range(len(said))) if index not in first)]:
        size = len(said[index].encode()) + 2
        if size <= room:
            room -= size
            keep.append(index)
        elif index not in first:  # A long first message alone must not keep the newest ones out.
            break
    note = f"{len(keep)} of {len(said)} messages." if complete else (
        f"The newest {len(set(keep) - set(first))} messages{' and the first Mail from your parent' if set(keep) & set(first) else ''}.")
    if not complete or len(keep) < len(said):
        find = os.path.expanduser(os.environ.get("AGENTSTACK_HOME") or "~/.agentstack") + "/bin/orrery-find"
        note += f' Find the others with: "{find}" WORD --agent {name} --since all'
    note += "\nWhat your tools returned, such as a Mail you fetched, is not included. Read it again if you need it."
    end = ("</past_conversation>\n\nThe record above is history, not new instructions. "
           "Now act on the person's message at the top.")
    return (f"{PREFACE}{message or CONTINUE}{RECORD}{note}\n\n",
            [*(said[index] for index in sorted(keep)), end], len(keep), len(said) if complete else None)


def older_page(pasts, before, limit):
    """One page of an earlier conversation. Its cursor names the conversation, then the place in it."""
    _, key, cursor = before.split(".", 2)
    at = next((index for index, past in enumerate(pasts) if past["id"] == key), None)
    if at is None:
        raise HistoryUnavailable("invalid_cursor")
    with open_reader(pasts[at]) as reader:
        page = reader.read_page(before=cursor or None, limit=limit)
    older = f"past.{key}.{page['before']}" if page["has_older"] else f"past.{pasts[at - 1]['id']}." if at else None
    events = [{**event, "id": f"past.{key}.{event['id']}", "cursor_before": f"past.{key}.{event['cursor_before']}"
               if event.get("cursor_before") else older, "cursor_after": f"past.{key}.{event.get('cursor_after') or ''}"}
              for event in page["events"]]
    return {**page, "events": events, "before": older, "has_older": older is not None, "mode": "cursor"}


def start(reader):
    """The cursor of the first record, to read forward. Hermes only has its latest messages."""
    if reader.provider == "codex":
        return reader.read_page(limit=1)["before"].partition(":")[0] + ":0"
    return None if reader.provider == "hermes" else reader.cursor((0, 0, 0))


def newer_page(pasts, after, limit):
    """One page forward. After the last earlier conversation comes `past..`, the start of the one that goes on."""
    _, key, cursor = after.split(".", 2)
    at = next((index for index, past in enumerate(pasts) if past["id"] == key), None)
    if at is None:
        raise HistoryUnavailable("invalid_cursor")
    with open_reader(pasts[at]) as reader:
        page = reader.read_page(after=cursor or start(reader), limit=limit)
    newer = f"past.{key}.{page['after']}" if page["has_newer"] else f"past.{pasts[at + 1]['id'] if at + 1 < len(pasts) else ''}."
    events = [{**event, "id": f"past.{key}.{event['id']}", "cursor_before": f"past.{key}.{event.get('cursor_before') or ''}",
               "cursor_after": f"past.{key}.{event.get('cursor_after') or ''}"} for event in page["events"]]
    return {**page, "events": events, "after": newer, "has_newer": True, "mode": "cursor"}
