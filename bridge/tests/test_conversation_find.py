"""Search in one recorded conversation: made-up records of the five harnesses."""
import json
import sqlite3
import sys
from pathlib import Path

import pytest
from aiohttp import ClientSession, ClientTimeout, web

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import conversation_find
import conversation_history as history
import past_conversations
import orrery_backend as backend

SID = "11111111-2222-4333-8444-555555555555"
STAMP = "2026-12-01T10:00:00Z"
PROVIDERS = ("claude", "codex", "dsh", "hermes", "antigravity")
TALK = [("user", "表紙の余白を広く"), ("assistant", "The left Margin is 42 mm."), ("user", "次は目次です"),
        ("assistant", "綴じる側の余白を 22mm にしました")]


def jsonl(path, items):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(item) + "\n" for item in items))


def talk(tmp_path, provider, lines=TALK, name="record"):
    """One conversation; after every message a tool whose output has the words too."""
    path, program = tmp_path / f"{name}.jsonl", provider
    if provider == "claude":
        items = []
        for role, text in lines:
            items += [dict(type=role, sessionId=SID, timestamp=STAMP, message=dict(role=role, content=text)),
                      dict(type="user", sessionId=SID, timestamp=STAMP, message=dict(role="user", content=[
                          dict(type="tool_result", tool_use_id="t", content="余白 in tool output")]))]
        jsonl(path, items)
    elif provider == "codex":
        items = []
        for role, text in lines:
            items += [dict(type="response_item", timestamp=STAMP, payload=dict(type="message", role=role, content=[
                          dict(type="input_text", text=text)])),
                      dict(type="response_item", timestamp=STAMP, payload=dict(type="function_call_output", output="余白 in tool output"))]
        jsonl(path, items)
    elif provider == "dsh":
        items = [dict(type="session", version=4, id=SID)]
        for role, text in lines:
            data = dict(content=text, source=dict(kind="user")) if role == "user" else dict(message=dict(content=text))
            items += [dict(type=f"{role}/message", time=1796119200000, data=data, surfaceOp="append"),
                      dict(type="tool/result", time=1796119200000, surfaceOp="append",
                           data=dict(message=dict(toolCallId="t", content="余白 in tool output")))]
        jsonl(path, items)
    elif provider == "antigravity":
        path = tmp_path / name / "antigravity-cli/brain" / SID / ".system_generated/logs/transcript_full.jsonl"
        items = []
        for step, (role, text) in enumerate(lines):
            base = dict(step_index=step * 2, status="DONE", created_at=STAMP)
            items += [dict(base, type="USER_INPUT", source="USER_EXPLICIT", content=f"<USER_REQUEST>\n{text}\n</USER_REQUEST>")
                      if role == "user" else dict(base, type="PLANNER_RESPONSE", source="MODEL", content=text),
                      dict(base, step_index=step * 2 + 1, type="GENERIC", source="MODEL", content="余白 in tool output")]
        jsonl(path, items)
    else:
        path = tmp_path / name / "state.db"
        path.parent.mkdir()
        db = sqlite3.connect(path)
        db.executescript("""CREATE TABLE sessions(id TEXT PRIMARY KEY,source TEXT,cwd TEXT);
            CREATE TABLE messages(id INTEGER PRIMARY KEY,session_id TEXT,role TEXT,content TEXT,tool_calls TEXT,tool_call_id TEXT,
            tool_name TEXT,timestamp REAL,active INTEGER DEFAULT 1,display_kind TEXT,display_metadata TEXT,_compressed_summary INTEGER DEFAULT 0);""")
        db.execute("INSERT INTO sessions VALUES(?,'cli',NULL)", (SID,))
        for role, text in lines:
            db.execute("INSERT INTO messages(session_id,role,content,timestamp) VALUES(?,?,?,1796119200)", (SID, role, text))
            db.execute("INSERT INTO messages(session_id,role,content,timestamp) VALUES(?,'tool','余白 in tool output',1796119200)", (SID,))
        db.commit()
        db.close()
    return dict(name="Demo", program=program, history_binding="bound", transcript_path=str(path), history_session_id=SID,
                history_receipt_ts=STAMP)


@pytest.mark.parametrize("provider", PROVIDERS)
def test_words_said_are_found_newest_first_with_the_id_the_reader_shows(tmp_path, provider):
    row = talk(tmp_path, provider)
    with history.open_reader(row) as reader:
        shown = {event["id"]: event for event in reader.read_page()["events"]}
    found = conversation_find.find(row, "余白")
    assert [hit["excerpt"] for hit in found["hits"]] == [TALK[3][1], TALK[0][1]]
    assert [shown[hit["id"]]["text"] for hit in found["hits"]] == [TALK[3][1], TALK[0][1]]
    assert (found["read"], found["before"], found["blocked"], found["limited"]) == (4, None, False, False)
    assert len(conversation_find.find(row, "ｍａｒｇｉｎ")["hits"]) == 1  # Case and width do not matter.
    assert conversation_find.find(row, "kraken")["hits"] == []


@pytest.mark.parametrize("provider", ["claude", "codex", "dsh", "antigravity"])
def test_a_stopped_search_says_so_and_continues_without_a_gap_or_a_repeat(tmp_path, provider):
    lines = [("user", f"message {n} " + ("余白" if n % 100 == 7 else "")) for n in range(900)]
    row = talk(tmp_path, provider, lines)
    seen, read, before, requests = [], 0, None, 0
    while requests == 0 or before:
        page = conversation_find.find(row, "余白", before, seconds=0)
        seen += [hit["excerpt"].split()[1] for hit in page["hits"]]
        read, before, requests = read + page["read"], page["before"], requests + 1
    assert requests > 1
    assert (seen, read) == ([str(n) for n in range(807, 0, -100)], 900)
    assert conversation_find.find(row, "余白", stopped=lambda: True)["before"]


def pages(row, cursor):
    """What the Reader reads to open a hit: the page that ends with it, and the page after it."""
    if cursor.startswith("past."):
        pasts = row["past_conversations"]
        return past_conversations.older_page(pasts, cursor, 60), past_conversations.newer_page(pasts, cursor, 60)
    with history.open_reader(row) as reader:
        return reader.read_page(before=cursor, limit=60), reader.read_page(after=cursor, limit=60)


@pytest.mark.parametrize("provider", ["claude", "codex", "dsh", "antigravity"])
def test_a_hit_opens_with_the_messages_around_it(tmp_path, provider):
    row = talk(tmp_path, provider, [("user", f"message {n} " + ("余白" if n == 400 else "")) for n in range(900)])
    hit, = conversation_find.find(row, "余白")["hits"]
    until, after = pages(row, hit["cursor_after"])
    said = [event for event in until["events"] if event["kind"] == "text"]
    assert said[-1]["id"] == hit["id"]
    assert said[-2]["text"].split() == ["message", "399"]
    assert next(event for event in after["events"] if event["kind"] == "text")["text"].split() == ["message", "401"]
    assert after["has_newer"] and until["has_older"]


@pytest.mark.parametrize("provider", PROVIDERS)
def test_reading_on_goes_through_a_change_of_provider(tmp_path, provider):
    talks = [[("user", f"{name}{n}") for n in range(90)] for name in ("one", "two")]
    row = dict(talk(tmp_path, "codex", [("user", "now")]), past_conversations=[
        dict(talk(tmp_path, provider, talks[0], "one"), id="a1"), dict(talk(tmp_path, provider, talks[1], "two"), id="b2")])
    hit, = conversation_find.find(row, "one7")["hits"][-1:]
    seen, cursor = [], hit["cursor_after"]
    while cursor != "past..":
        page = past_conversations.newer_page(row["past_conversations"], cursor, 60)
        seen += [event["text"] for event in page["events"] if event["kind"] == "text"]
        cursor = page["after"]
    with history.open_reader(row) as reader:
        now = reader.read_page(after=past_conversations.start(reader), limit=60)
    assert [event["text"] for event in now["events"] if event["kind"] == "text"] == ["now"]
    # Hermes gives its latest messages as one page. The Reader leaves out what it already has.
    assert seen[-172:] == [text for _, text in talks[0][8:] + talks[1]]


def test_hermes_says_that_only_its_latest_messages_were_searched(tmp_path):
    row = talk(tmp_path, "hermes", [("user", "余白 at the start")] + [("user", "later")] * 300)
    found = conversation_find.find(row, "余白")
    assert (found["hits"], found["limited"], found["before"]) == ([], True, None)


def test_a_conversation_from_before_a_change_of_provider_is_searched_too(tmp_path):
    row = dict(talk(tmp_path, "codex", [("user", "now 余白")]),
               past_conversations=[dict(talk(tmp_path, "hermes", [("user", "first 余白")], "one"), id="a1"),
                                   dict(talk(tmp_path, "claude", [("user", "second 余白")], "two"), id="b2")])
    found = conversation_find.find(row, "余白")
    assert [hit["excerpt"] for hit in found["hits"]] == ["now 余白", "second 余白", "first 余白"]
    assert [hit["id"].split(".")[:2] for hit in found["hits"][1:]] == [["past", "b2"], ["past", "a1"]]
    assert found["before"] is None


def test_mail_is_found_by_its_body_and_a_key_beside_the_words_is_hidden(tmp_path):
    key = "sk-" + "a1B2" * 8
    notice = f"ORRERY Mail notification: message #7 from SilkMint [normal]: Paper. Body (complete; no inbox fetch needed): 余白 {key}"
    hit, = conversation_find.find(talk(tmp_path, "claude", [("user", notice)]), "余白")["hits"]
    assert hit["sender"] == "SilkMint"
    assert "余白 [hidden]" in hit["excerpt"] and "a1B2" not in hit["excerpt"]


async def ask(monkeypatch, row, payload, **binding):
    rows = iter([row, {**row, **binding}])

    async def bound(request, name, not_before=None):
        return next(rows)
    monkeypatch.setattr(backend, "conversation_bound_row", bound)
    app = web.Application()
    app.router.add_post("/find", backend.find_in_conversation)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    try:
        async with ClientSession() as session, session.post(
                f"http://127.0.0.1:{site._server.sockets[0].getsockname()[1]}/find", json=payload) as response:
            return response.status, await response.json()
    finally:
        await runner.cleanup()


@pytest.mark.parametrize("payload", [{}, {"agent": "Demo", "words": " "}, {"agent": "Demo", "words": 3},
                                     {"agent": "Demo", "words": "x" * 201}, {"agent": "Demo", "words": "x", "path": "/etc"}])
def test_the_route_refuses_anything_but_an_agent_and_words(tmp_path, monkeypatch, payload):
    import asyncio
    assert asyncio.run(ask(monkeypatch, talk(tmp_path, "claude"), payload)) == (400, {"ok": False, "error": "invalid_query"})


def test_the_route_answers_and_drops_what_it_read_when_the_conversation_changed(tmp_path, monkeypatch):
    import asyncio
    row = talk(tmp_path, "codex")
    status, body = asyncio.run(ask(monkeypatch, row, {"agent": "Demo", "words": "余白"}))
    assert (status, body["ok"], len(body["hits"])) == (200, True, 2)
    status, body = asyncio.run(ask(monkeypatch, row, {"agent": "Demo", "words": "余白"}, history_session_id="other"))
    assert (status, body) == (400, {"ok": False, "error": "history_changed"})


async def everywhere(monkeypatch, payload, status=200, leave=False):
    """The search of all agents, with a stand-in for telemetry that records what it was asked."""
    import asyncio
    asked, ended = [], asyncio.Event()

    async def telemetry(request):
        asked.append((request.path_qs, await request.json()))
        try:
            await asyncio.sleep(5 if leave else 0)
        finally:
            ended.set()
        return web.json_response({"ok": True, "hits": [], "next": None}, status=status)
    ports, runners = [], []
    session = ClientSession()
    for path, handler in (("/api/find", telemetry), ("/find-all", backend.find_in_all_conversations)):
        app = web.Application()
        app[backend.HTTP_SESSION_KEY] = session
        app.router.add_post(path, handler)
        runner = web.AppRunner(app, handler_cancellation=True)
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", 0)
        await site.start()
        runners.append(runner)
        ports.append(site._server.sockets[0].getsockname()[1])
    monkeypatch.setattr(backend, "DASHBOARD_URL", f"http://127.0.0.1:{ports[0]}")
    try:
        async with ClientSession() as browser:
            if leave:
                with pytest.raises(asyncio.TimeoutError):
                    await browser.post(f"http://127.0.0.1:{ports[1]}/find-all", json=payload, timeout=ClientTimeout(total=0.4))
                await asyncio.wait_for(ended.wait(), 2)
                return asked
            async with browser.post(f"http://127.0.0.1:{ports[1]}/find-all", json=payload) as response:
                return response.status, (await response.json()).get("error"), asked
    finally:
        await session.close()
        for runner in runners:
            await runner.cleanup()


@pytest.mark.parametrize("tail", ["view/find", "view/conversation/find"])
def test_peer_search_routes_are_post_only(tail):
    from types import SimpleNamespace
    request = SimpleNamespace(raw_path="/telemetry/peer-relay/host-b/" + tail, method="POST",
                              match_info={"machine": "host-b", "tail": tail})
    assert backend._validate_peer_relay_target(request) == ("host-b", tail)
    request.method = "GET"
    assert backend._validate_peer_relay_target(request) is None


def test_all_agents_are_searched_by_telemetry_with_the_words_in_the_body(monkeypatch):
    import asyncio
    words = {"words": "余白", "next": "1-c00000000-1-read"}
    assert asyncio.run(everywhere(monkeypatch, words)) == (200, None, [("/api/find", words)])
    assert asyncio.run(everywhere(monkeypatch, words, 404))[:2] == (502, "dashboard_upgrade_required")
    assert asyncio.run(everywhere(monkeypatch, {"words": "x", "agent": "Demo"})) == (400, "invalid_query", [])


def test_typing_on_ends_the_search_of_all_agents(monkeypatch):
    import asyncio
    assert asyncio.run(everywhere(monkeypatch, {"words": "余白"}, leave=True)) == [("/api/find", {"words": "余白"})]


def test_demo_excerpt_keeps_names_whole():
    import subprocess
    lines = ["/home/riverstone/" + "a" * 19 + "needle",
             "needle " + "文" * 222 + "/home/riverstone/x",
             "前" * 900 + "森の図書館" + "後" * 900,
             "/home/riverstone/" + "a" * 900 + "needle",
             "前" * 900 + "森の図書館" + "後" * 23 + "needle" + "後" * 900]
    pairs = [(conversation_find.excerpt(line, word), word)
             for line, word in zip(lines, ["needle", "needle", "図書", "needle", "needle"])]
    assert all(word in line and len(line) <= 754 for line, word in pairs)
    script = """global.window=global;require('./conversation_find.js');
      const pairs=JSON.parse(process.argv[1]),cut=()=>pairs.map(p=>OrreryConversationFind.excerpt(...p));
      const plain=cut();
      global.OrreryDemo=require('./demo_mask.js').create({users:['riverstone'],words:['森の図書館']});
      const masked=cut();
      global.OrreryDemo=require('./demo_mask.js').create({users:['riverstone'],hideLocations:true});
      const location=OrreryConversationFind.excerpt('/home/riverstone/'+'a'.repeat(180)+' needle','needle');
      console.log(JSON.stringify([plain,masked,location]))"""
    plain, masked, location = json.loads(subprocess.check_output(
        ["node", "-e", script, json.dumps(pairs)], cwd=Path(conversation_find.__file__).parent))
    assert location == "…[path] needle"
    assert all(word in text and len(text) <= 242 for text, (_, word) in zip(plain, pairs))
    assert all("river" not in text and "stone" not in text and "図書" not in text and "館" not in text for text in masked)
    assert all("needle" in masked[i] for i in (0, 1, 3, 4))
