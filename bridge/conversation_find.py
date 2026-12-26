"""Find remembered words in one agent's recorded conversation, newest first.

It walks the Reader's own pages, so a hit has the id and the cursors of the row the Reader shows, for every
provider and through a change of provider. Nothing is indexed, kept or logged. Tool output is not searched.
"""
from __future__ import annotations

import re
import time
import unicodedata

import past_conversations
from conversation_history import HistoryUnavailable, open_reader

SECONDS = 2.0  # One request; the caller continues from `before`.
MAX_HITS = 200
MAX_WORDS = 200
LEAD, LENGTH = 26, 240

# Values that look like keys, as bin/orrery-find of ORRERY Telemetry hides them.
NAMED = (r"(?:pass(?:word|wd|phrase)?|pwd|secret|token|credentials?|(?:api|access|secret|private|auth)[ _-]?key"
         r"|パスワード|暗証番号|トークン|シークレット)(?:_[a-z_]{1,20})?")
SECRET = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY(?: BLOCK)?-----.*?(?:-----END [A-Z ]*PRIVATE KEY(?: BLOCK)?-----|\Z)"
    # Shapes that are keys wherever they stand. Not \b: Japanese may touch the key.
    r"|(?<![A-Za-z0-9])(?:(?:sk|rk|pk)[-_][\w-]{16,}|gh[pousr]_\w{20,}|github_pat_\w{20,}|glpat-[\w-]{16,}"
    r"|hf_\w{20,}|npm_\w{20,}|xox[abeprs]-[\w-]{10,}|xapp-[\w-]{10,}|(?:AKIA|ASIA)[0-9A-Z]{16}|AIza[\w-]{30,}"
    r"|ya29\.[\w-]{10,}|tskey-[\w-]{8,}|AGE-SECRET-KEY-\w+|\d{8,10}:AA[\w-]{16,}|SG\.[\w-]{16,}\.[\w-]+"
    r"|eyJ[\w-]{8,}\.[\w-]{8,}\.[\w-]*)"
    r"|hooks\.slack\.com/services/[!-~]+|(?<=://)[^\s/:@]*:[^\s/@]+(?=@)"
    r"|(?i:authorization[\"']?\s*[:=]\s*[\"']?(?:[a-z]+ )?[!-~]{6,}|(?<![a-z])(?:bearer|basic) (?=[!-~]*[\d=])[\w.~+/=-]{12,})"
    r"|(?<!\S)(?:-u|--user)[ =]?[\"']?[^\s:\"']+:[!-~]+"
    # A named value: quoted, after a sign or an option, or (with a digit) after a space, "is" or は.
    r"|(?i:" + NAMED + r"(?:\\*[\"'`])?\s*(?:[:=：]|は|\bis\b)?\s*\\*([\"'`])[^\"'`\\\n]{6,200}(?=\\*\1))"
    r"|(?i:" + NAMED + r"(?:\\*[\"'`])?\s*[:=：]\s*(?:\\*[\"'`])?[^\s\"'`,\\\u0080-\uffff]{6,})"
    r"|(?i:(?<=--)(?:[a-z]+-)*" + NAMED + r"\s+[^\s\"'`,\\\u0080-\uffff]{6,})"
    r"|(?i:" + NAMED + r"(?:\s*は\s*|\s+(?:is\s+)?)(?=[!-~]*\d)[^\s\"'`,\\\u0080-\uffff]{8,})", re.S)
CONTROL = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]|\x1b[\]P^_][^\x07\x1b]*(?:\x07|\x1b\\)?|\x1b[ -/]*[0-~]"
                     r"|[\x00-\x08\x0b-\x1f\x7f-\x9f\u200b\u200e\u200f\u202a-\u202e\u2060\u2066-\u2069\ufeff]")


def fold(text):
    """One line with case and full-width and half-width forms made equal. The Reader marks words the same way."""
    return " ".join(unicodedata.normalize("NFKC", text).split()).lower()


def excerpt(text, words):
    line = SECRET.sub("[hidden]", CONTROL.sub("", " ".join(unicodedata.normalize("NFKC", text).split())))
    # Give Demo enough context to mask a name before the client cuts the visible excerpt.
    start = max(0, line.lower().find(words) - LEAD)
    left, right = max(0, start - 256), start + LENGTH + 256
    return ("…" if left else "") + line[left:right] + ("…" if right < len(line) else "")


def said(event):
    """What a person, the agent or a Mail said; "" for tools and notices."""
    if event.get("kind") == "mail":
        return "\n".join(f"{mail.get('subject') or ''}\n{mail.get('body') or ''}" for mail in event.get("mail") or ())
    return event.get("text") or "" if event.get("kind") == "text" else ""


def find(row, words, before=None, stopped=lambda: False, seconds=SECONDS):
    """`before` is None when every page was read. Otherwise it continues the search, or `blocked` says it cannot."""
    words, deadline = fold(words), time.monotonic() + seconds
    result = dict(hits=[], read=0, before=before, since=None, limited=False, blocked=False)
    delivered, first = set(), True
    with open_reader(row) as reader:
        while first or not (stopped() or time.monotonic() >= deadline or len(result["hits"]) >= MAX_HITS):
            cursor = result["before"]
            try:
                page = (past_conversations.older_page(row.get("past_conversations", []), cursor, 200)
                        if cursor and cursor.startswith("past.") else reader.read_page(before=cursor, limit=200))
            except HistoryUnavailable:
                if first:
                    raise
                result["blocked"] = True
                break
            first = False
            events = [event for event in page.get("queue_events", ()) if event.get("queue_fallback")] + page["events"]
            for event in reversed(events):
                event = past_conversations.recorded(event)
                delivery = event.get("queue_delivery")
                if delivery and delivery in delivered or not (text := said(event)):
                    continue  # A queued message is recorded again when it is delivered; the Reader shows that one.
                if delivery:
                    delivered.add(delivery)
                result["read"] += 1
                result["since"] = event.get("ts") or result["since"]
                if words in fold(text):
                    mail = (event.get("mail") or [{}])[0]
                    result["hits"].append({"id": event["id"], "role": event["role"], "ts": event.get("ts"),
                        "excerpt": excerpt(text, words), "cursor_after": event.get("cursor_after"),
                        **({"sender": mail["sender"]} if mail.get("sender") else {}),
                        **({"to": mail["recipients"]} if mail.get("recipients") else {})})
            result["limited"] |= bool(page.get("limited"))
            older = page["before"] if page["has_older"] else None
            if older is None and not page.get("limited") and not (cursor or "").startswith("past."):
                pasts = row.get("past_conversations")
                older = f"past.{pasts[-1]['id']}." if pasts else None
            if older is not None and older == cursor:
                result["blocked"] = True
                break
            result["before"] = older
            if older is None:
                break
    return result
