"""One disposable recognizer per active cockpit backend. No audio on disk."""
import asyncio
from collections import deque
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
import os
import signal
from pathlib import Path
import secrets
import shutil
import sys
import time
import tempfile

from aiohttp import web, WSMsgType

IDLE_SECONDS = 300
DRAIN_SECONDS = 1


# Count incoming 20 ms frames, never wake a timer to commit a partial.
END = 40
GRACE = 75
MAX_BYTES = 300 * 16_000 * 2  # Five minutes of mono PCM16.
MIN_VOICED = 3


def log_playback(message):
    """Only the two fixed playback records may reach stderr."""
    def unique(pairs):
        obj = dict(pairs)
        if len(obj) != len(pairs):
            raise ValueError
        return obj

    if len(message.encode("utf-8")) > 1024:
        return False
    try:
        data = json.loads(message.removeprefix("metrics:"), object_pairs_hook=unique)
    except (ValueError, RecursionError):
        return False
    if not isinstance(data, dict):
        return False
    event, aec, peak = data.get("event"), data.get("aec"), data.get("peak_rms")
    if event not in ("barge_in_stop", "playback_end") or type(aec) is not bool:
        return False
    if type(peak) not in (int, float) or not 0 <= peak <= 1:
        return False
    record = dict(event=event, aec=aec, peak_rms=round(float(peak), 4))
    if event == "barge_in_stop":
        if not aec:
            return False
        latency = data.get("latency_ms")
        if type(latency) is not int or not 0 <= latency <= 60000:
            return False
        record["latency_ms"] = latency
    if record.keys() != data.keys():
        return False
    record["timestamp"] = datetime.now(timezone.utc).isoformat(timespec="milliseconds")
    print("[orrery voice]", json.dumps(record, allow_nan=False), file=sys.stderr, flush=True)
    return True


def unfinished(text):
    body = text.rstrip(" 、,，…。．.")
    return body not in ("こんにちは", "こんばんは") and len(body) > 1 and body.endswith(("この", "その", "あの", "の", "が", "は", "て"))


@dataclass
class Turn:
    language: str
    audio: bytearray = field(default_factory=bytearray)
    voiced: int = 0
    quiet: int = 0
    submitted: bool = False
    result: str | None = None

    overflow: bool = False
    warned: bool = False


class Turns:
    """One inference in flight. Retain later audio until its predecessor is resolved."""

    def __init__(self):
        self.language = "auto"
        self.generation = 0
        self.lead = deque(maxlen=10)
        self.queue = deque()
        # Reset invalidates the result, but the worker cannot read again until it replies.
        self.worker_busy = False

    def reset(self):
        self.generation += 1
        self.lead.clear()
        self.queue.clear()

    def add(self, voiced, frame):
        tail = self.queue[-1] if self.queue else None
        if not tail or tail.quiet >= GRACE or (voiced and tail.quiet >= END):
            if not voiced:
                self.lead.append(frame)
                return
            if len(self.queue) >= 8:
                raise BufferError("Voice recognizer stalled")
            tail = Turn(self.language, bytearray(b"".join(self.lead)))
            self.lead.clear()
            self.queue.append(tail)
        if not tail.overflow:
            tail.audio.extend(frame)
            if len(tail.audio) >= MAX_BYTES:
                tail.overflow = True
                tail.audio.clear()
        tail.voiced += int(voiced)
        tail.quiet = 0 if voiced else tail.quiet + 1

    def resolve(self, event):
        self.worker_busy = False
        if event["generation"] == self.generation and self.queue:
            self.queue[0].result = event["text"]

    def advance(self):
        while self.queue:
            turn = self.queue[0]
            if turn.overflow:
                if not turn.warned:
                    turn.warned = True
                    return {"generation": self.generation, "too_long": True}
                # Keep the discarded head until its outstanding result is consumed.
                if turn.quiet < END or (turn.submitted and turn.result is None):
                    return
                self.queue.popleft()
                continue
            if turn.quiet < END:
                return
            if turn.voiced < MIN_VOICED:
                self.queue.popleft()
                continue
            if not turn.submitted:
                if self.worker_busy:
                    return
                self.worker_busy = True
                turn.submitted = True
                header = f"{self.generation} {len(turn.audio)} {turn.language} {turn.voiced}\n"
                return header.encode() + turn.audio
            if turn.result is None:
                return
            if turn.quiet < GRACE and unfinished(turn.result):
                if len(self.queue) == 1:
                    return
                following = self.queue[1]
                if following.voiced < MIN_VOICED and following.quiet < END:
                    return
                if following.voiced >= MIN_VOICED:
                    self.queue.popleft()
                    if following.overflow or len(turn.audio) + len(following.audio) >= MAX_BYTES:
                        following.overflow = True
                        following.audio.clear()
                        continue
                    following.audio = turn.audio + following.audio
                    following.language = turn.language
                    following.voiced += turn.voiced
                    continue
            self.queue.popleft()
            if turn.result:
                return {"generation": self.generation, "text": turn.result}


class Gateway:
    def __init__(self, own_page, prepare_websocket):
        self.own_page = own_page
        self.prepare_websocket = prepare_websocket
        self.tickets = {}
        self.busy = False

    def origin(self, request):
        if not request.headers.get("Origin") or not self.own_page(request, strict_same_origin=True):
            raise web.HTTPForbidden()
        return request.headers["Origin"]

    async def issue(self, request):
        origin = self.origin(request)
        now = time.monotonic()
        self.tickets = {k: v for k, v in self.tickets.items() if v[1] > now}
        if len(self.tickets) >= 32:
            raise web.HTTPTooManyRequests()
        key = secrets.token_urlsafe(32)
        self.tickets[key] = (origin, now + 15)
        return web.json_response({"ticket": key}, headers={"Cache-Control": "no-store"})

    async def connect(self, request, *, relay_url=None):
        import voice_peer
        origin = self.origin(request)
        status = request.path.endswith("/voice/status")
        remote = request.headers.get("X-Orrery-Voice") == "1"
        if remote:
            # Only the loopback Peer Mail bridge can set this non-browser
            # header. Never accept another relay destination on this hop.
            if (relay_url or request.raw_path not in ("/voice/status", "/voice/ws")
                    or request.headers.get("Sec-WebSocket-Protocol") != voice_peer.PROTOCOL):
                raise web.HTTPForbidden()
            ws = web.WebSocketResponse(max_msg_size=8192, protocols=[voice_peer.PROTOCOL], heartbeat=12)
        else:
            if status and not relay_url:
                raise web.HTTPForbidden()
            ws = web.WebSocketResponse(max_msg_size=8192)
        if not await self.prepare_websocket(request, ws):
            return ws
        if status:
            if remote:
                await ws.send_json(await asyncio.to_thread(voice_peer.installed))
            else:
                await voice_peer.relay(ws, relay_url, status=True)
            return ws
        if not remote and not await self.authorized(ws, origin):
            await ws.close(code=1008)
            return ws
        if self.busy:
            await ws.send_json({"error": "Voice in use in another window."})
            await ws.close()
            return ws
        self.busy = True
        try:
            if remote:
                await session(ws, remote=True)
            elif relay_url:
                await voice_peer.relay(ws, relay_url)
            else:
                model_choice = request.query.get("model", "auto")
                lang_choice = request.query.get("language", "auto")
                kwargs = {}
                if model_choice in ("whisper", "kanaria"):
                    kwargs["model"] = model_choice
                if lang_choice in ("ja", "en"):
                    kwargs["language"] = lang_choice
                await session(ws, cpu=request.query.get("profile") == "CPU-Light", **kwargs)
        finally:
            self.busy = False
        return ws

    async def authorized(self, ws, origin):
        try:
            key = await ws.receive_str(timeout=5)
        except (asyncio.TimeoutError, TypeError):
            key = ""
        site, expiry = self.tickets.pop(key, (None, 0)) if len(key) == 43 else (None, 0)
        return site == origin and expiry > time.monotonic()


async def session(ws, *, cpu=False, remote=False, model="auto", language="auto"):
    args = ["--profile", "CPU-Light"] if cpu else []
    if remote:
        args.append("--remote")
    else:
        if model in ("whisper", "kanaria"):
            args.extend(["--model", model])
        if language in ("ja", "en"):
            args.extend(["--language", language])
    process = await asyncio.create_subprocess_exec(
        sys.executable, str(Path(__file__).with_name("voice_profiles.py")), "launch", *args, start_new_session=True,
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE)
    loop = asyncio.get_running_loop()
    deadline = loop.time() + IDLE_SECONDS
    ready = awaiting_install = False

    turns = Turns()
    sending = asyncio.Lock()

    async def flush():
        async with sending:
            while item := turns.advance():
                if isinstance(item, dict):
                    await ws.send_json(item)
                else:
                    process.stdin.write(item)
                    await asyncio.wait_for(process.stdin.drain(), DRAIN_SECONDS)

    async def results():
        nonlocal ready, deadline, awaiting_install
        while line := await process.stdout.readline():
            event = json.loads(line)
            if remote:
                if "details" in event:
                    continue
                if "install" in event or "restart_cpu" in event:
                    reason = "Recognition not installed" if "install" in event else "Accelerator failed"
                    await ws.send_json({"error": "Voice unavailable · " + reason + " on peer"})
                    return
            ready = "ready" in event or "text" in event
            awaiting_install = "install" in event
            if event.get("progress"):
                deadline = loop.time() + 1800
            elif event.get("ready") or event.get("text") or awaiting_install:
                deadline = loop.time() + IDLE_SECONDS
            if "text" in event:
                turns.resolve(event)
                await flush()
            else:
                await ws.send_json(event)

    import voice_tts

    summaries_due = 0
    speech_task = synthesis = None
    speech_input = asyncio.Queue(maxsize=1)

    async def cancel_synthesis():
        nonlocal synthesis
        if synthesis is not None:
            task, synthesis = synthesis, None
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    async def speech(epoch):
        nonlocal deadline, synthesis, summaries_due
        from voice_setup import clean_env
        env = clean_env()
        # The base Python may lack ensurepip. Keep the backend's uv discoverable
        # during installation without passing its PATH to speech workers.
        if uv := shutil.which("uv"):
            env["PATH"] = str(Path(uv).absolute().parent) + os.pathsep + env["PATH"]
        with tempfile.TemporaryDirectory(prefix="voice-") as cwd:
            child = await asyncio.create_subprocess_exec(
                sys.executable, "-B", "-s", str(Path(__file__).with_name("voice_tts.py")),
                cwd=cwd, env=env, start_new_session=True, stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
            try:
                async def receive():
                    return json.loads(await child.stdout.readline())

                event = await receive()
                if event["tts"] == "install":
                    if remote:
                        await ws.send_json({"error": "Voice unavailable · Speech not installed on peer"})
                        return
                    await ws.send_json(dict(event, epoch=epoch))
                    if await speech_input.get() != "tts:install":
                        raise ValueError
                    deadline = loop.time() + 1800
                    child.stdin.write(b"install\n")
                    event = await receive()
                if event["tts"] != "ready":
                    raise ValueError
                snapshot = [tuple(row) for row in event["snapshot"]]
                await child.wait()
                if child.returncode:
                    raise ValueError
            finally:
                if child.returncode is None:
                    with suppress(ProcessLookupError):
                        os.killpg(child.pid, signal.SIGKILL)
                    await child.communicate()

            root = Path.home() / ".cache" / "orrery" / "voice"
            deadline = loop.time() + IDLE_SECONDS
            await ws.send_json({"tts": "ready", "epoch": epoch})

            def next_clip():
                sentence = next(remaining, None)
                if sentence is not None:
                    return asyncio.create_task(voice_tts.synthesize(root, cwd, snapshot, sentence, speaker))

            remaining, owner = iter(()), None
            while True:
                generation, text, key = await speech_input.get()
                if generation != turns.generation:
                    continue
                if text is not None:
                    await cancel_synthesis()
                    if generation != turns.generation:
                        continue
                    remaining = voice_tts.sentences(text)
                    owner, speaker = generation, key
                    synthesis = next_clip()
                elif owner != generation:
                    continue
                if synthesis is None:
                    await ws.send_json({"tts": "end", "generation": generation})
                    continue
                try:
                    audio = await synthesis
                except asyncio.CancelledError:
                    if generation == turns.generation or speech_task is None:
                        raise
                    continue
                except Exception:
                    if generation == turns.generation:
                        raise
                    continue
                finally:
                    synthesis = None
                if generation != turns.generation:
                    continue
                # Prepare just one sentence while the client plays this one.
                # Delivery still waits for tts:next from the same generation.
                synthesis = next_clip()
                # A worklet summary can trail the next clip by one message.
                summaries_due = min(2, summaries_due + 1)
                await ws.send_bytes(generation.to_bytes(4, "big") + audio)

    async def supervise(epoch):
        nonlocal deadline
        try:
            await speech(epoch)
        except Exception:
            deadline = loop.time() + IDLE_SECONDS
            await ws.send_json({"tts": "failed", "epoch": epoch})
        finally:
            await cancel_synthesis()

    async def stop_speech():
        nonlocal speech_task, deadline
        if speech_task:
            task, speech_task = speech_task, None
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            deadline = loop.time() + IDLE_SECONDS
        if not speech_input.empty():
            speech_input.get_nowait()

    async def capture():
        nonlocal deadline, awaiting_install, speech_task, summaries_due
        paused = False
        async for message in ws:
            if message.type == WSMsgType.TEXT:
                if remote and message.data in ("install", "tts:install"):
                    return
                if message.data == "install" and awaiting_install:
                    awaiting_install = False
                    process.stdin.write(b"install\n")
                elif message.data == "skip_install" and awaiting_install:
                    awaiting_install = False
                    process.stdin.write(b"skip\n")
                elif ready and message.data == "tts:on" and not speech_task:
                    speech_task = asyncio.create_task(supervise(turns.generation))
                elif message.data == "tts:off":
                    await stop_speech()
                elif speech_task and message.data == "tts:install":
                    speech_input.put_nowait(message.data)
                elif speech_task and paused and message.data.startswith("tts:say:"):
                    key, _, text = message.data[8:].partition(":")
                    if key not in voice_tts.VOICES:
                        return
                    if not text or len(text.encode("utf-16-le")) > 3600:
                        return
                    speech_input.put_nowait((turns.generation, text, key))
                elif speech_task and paused and message.data == "tts:next":
                    speech_input.put_nowait((turns.generation, None, None))
                elif message.data in ("playback", "barge_in", "playback_end"):
                    paused = message.data == "playback"
                    turns.reset()
                    await cancel_synthesis()
                    if not speech_input.empty():
                        speech_input.get_nowait()
                elif message.data in ("language:ja", "language:en", "language:auto"):
                    turns.language = message.data.split(":")[1]
                elif message.data.startswith("metrics:"):
                    if not summaries_due or not log_playback(message.data):
                        return
                    summaries_due -= 1
                elif message.data == "reply":
                    deadline = loop.time() + IDLE_SECONDS
                else:
                    return
                continue
            if message.type != WSMsgType.BINARY or len(message.data) != 641:
                return
            if not ready or paused:
                continue
            voiced, frame = message.data[0], message.data[1:]
            if voiced:
                deadline = loop.time() + IDLE_SECONDS
            turns.add(bool(voiced), frame)
            if turns.queue:
                await flush()

    async def idle():
        while (remaining := deadline - loop.time()) > 0:
            # Setup may finish early and shorten a long download deadline.
            await asyncio.sleep(min(remaining, IDLE_SECONDS))
        await ws.send_json({"error": "Voice closed after five minutes of inactivity."})

    tasks = [asyncio.create_task(fn()) for fn in (capture, results, idle)]
    try:
        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await stop_speech()
        if process.returncode is None:
            with suppress(ProcessLookupError):
                os.killpg(process.pid, signal.SIGKILL)
        await process.wait()
        await ws.close()
