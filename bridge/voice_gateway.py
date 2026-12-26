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

import voice_names

IDLE_SECONDS = 1800
DRAIN_SECONDS = 1
UNLOAD_SECONDS = 2
WARM_TIMEOUT_SECONDS = 120


def _needs_kanaria_prompt(language, standby_profile):
    if language != "ja":
        return False
    if standby_profile is None:
        return True
    import voice_profiles as profiles
    import voice_setup
    root = profiles.ROOT
    if os.path.lexists(root / ".kanaria-declined"):
        return False
    kanaria_model = (root / profiles.KANARIA / ".revision").is_file()
    kanaria_env = (voice_setup.environment(root, profiles.KANARIA) / ".packages").is_file()
    return not (kanaria_model and kanaria_env)


async def _kill_process(process):
    if process.returncode is None:
        with suppress(ProcessLookupError):
            os.killpg(process.pid, signal.SIGKILL)
    with suppress(ProcessLookupError):
        await process.wait()


# Count incoming 20 ms frames, never wake a timer to commit a partial.
END = 50
GRACE = 75
MAX_BYTES = 300 * 16_000 * 2  # Five minutes of mono PCM16.
MIN_VOICED = 3
# A new recipient takes over after a pause of 0.3 s, once 0.12 s of sound shows
# that somebody is speaking. Sounds are apart after 0.1 s of quiet.
SWITCH_PAUSE = 15
SWITCH_VOICED = 6
SOUND_GAP = 5
# Seconds before the agent roster is refreshed, and before an old one is ignored.
NAMES_FRESH = 60
NAMES_EXPIRE = 300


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
    # What a person should learn about this speech: "sounds" names the language
    # it was in when that is not the chosen one, "unheard" that it was dropped.
    note: dict = field(default_factory=dict)
    # Used only while the client names a recipient for its speech.
    mark: int | None = None
    heard: bool = False  # Real speech so far, not only a click.
    burst: int = 0  # Voiced frames in the current sound.
    burst_at: int = 0  # Its first byte.
    pause: int = 0  # Frames since real speech, before and during a new sound.

    overflow: bool = False
    warned: bool = False


class Turns:
    """One inference in flight. Retain later audio until its predecessor is resolved."""

    def __init__(self):
        self.language = "auto"
        # The client's current recipient. A turn keeps the one its speech began with.
        self.mark = None
        self.generation = 0
        self.lead = deque(maxlen=10)
        self.queue = deque()
        # The last turn that a client wants settled before it sends its draft.
        self.finishing = None
        # Reset invalidates the result, but the worker cannot read again until it replies.
        self.worker_busy = False

    def reset(self):
        self.generation += 1
        self.lead.clear()
        self.queue.clear()
        self.finishing = None

    def finish(self):
        """End the current speech now, without the pause that normally ends it."""
        for turn in self.queue:
            turn.quiet = GRACE
        self.finishing = self.queue[-1] if self.queue else object()

    def add(self, voiced, frame):
        tail = self.queue[-1] if self.queue else None
        if not tail or tail.quiet >= GRACE or (voiced and tail.quiet >= END):
            if not voiced:
                self.lead.append(frame)
                return
            if len(self.queue) >= 8:
                raise BufferError("Voice recognizer stalled")
            tail = Turn(self.language, bytearray(b"".join(self.lead)), mark=self.mark)
            self.lead.clear()
            self.queue.append(tail)
        if self.mark is not None:
            tail = self._follow(tail, voiced, len(frame))
        if not tail.overflow:
            tail.audio.extend(frame)
            if len(tail.audio) >= MAX_BYTES:
                tail.overflow = True
                tail.audio.clear()
        tail.voiced += int(voiced)
        tail.quiet = 0 if voiced else tail.quiet + 1

    def _follow(self, tail, voiced, size):
        """Settle whose speech this frame is. May split off a turn for a new recipient."""
        if voiced:
            if not tail.burst:
                tail.burst_at = len(tail.audio)
            tail.burst += 1
        elif tail.quiet + 1 >= SOUND_GAP:
            tail.burst = 0
        if voiced and not tail.heard:
            tail.mark = self.mark  # Only a click so far, such as the pane switch itself.
        if tail.burst < SWITCH_VOICED:
            tail.pause += 1
            return tail
        if tail.heard and tail.pause >= SWITCH_PAUSE and tail.mark != self.mark and not tail.overflow:
            if len(self.queue) >= 8:
                raise BufferError("Voice recognizer stalled")
            # Keep the usual lead before the first sound, taken from the pause.
            cut = tail.burst_at - self.lead.maxlen * size
            new = Turn(self.language, tail.audio[cut:], tail.burst - 1, mark=self.mark,
                       burst=tail.burst, burst_at=tail.burst_at - cut)
            del tail.audio[cut:]
            tail.voiced -= new.voiced
            tail.quiet = GRACE
            self.queue.append(new)
            tail = new
        tail.heard, tail.pause = True, 0
        return tail

    def resolve(self, event):
        self.worker_busy = False
        if event["generation"] == self.generation and self.queue:
            self.queue[0].result = event["text"]
            keys = ("sounds", "unheard", "heard_text", "address_names")
            self.queue[0].note = {key: event[key] for key in keys if key in event}

    def advance(self):
        while self.queue or self.finishing is not None:
            if self.finishing is not None and not any(turn is self.finishing for turn in self.queue):
                self.finishing = None
                return {"generation": self.generation, "finished": True}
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
                if following.mark is not None and not following.heard and following.quiet < END:
                    return  # Its recipient is not settled yet.
                if following.voiced >= MIN_VOICED and following.mark == turn.mark:
                    self.queue.popleft()
                    if following.overflow or len(turn.audio) + len(following.audio) >= MAX_BYTES:
                        following.overflow = True
                        following.audio.clear()
                        continue
                    following.burst_at += len(turn.audio)
                    following.heard = following.heard or turn.heard
                    following.audio = turn.audio + following.audio
                    following.language = turn.language
                    following.voiced += turn.voiced
                    continue
            self.queue.popleft()
            if turn.result or turn.note:
                event = {"generation": self.generation, "text": turn.result, **turn.note}
                return event if turn.mark is None else dict(event, mark=turn.mark)

    @property
    def hearing(self):
        """The mark of the latest speech that is being heard or recognized."""
        return next((turn.mark for turn in reversed(self.queue) if turn.voiced >= MIN_VOICED), None)


class Gateway:
    def __init__(self, own_page, prepare_websocket, *, read_prefs=None, live_names=None):
        self.own_page = own_page
        self.prepare_websocket = prepare_websocket
        self.read_prefs = read_prefs
        self.live_names = live_names
        self._names = frozenset()
        self._names_at = float("-inf")
        self._names_tried = float("-inf")
        self._names_task = None
        self._annotations = set()
        self.tickets = {}
        self.busy = False
        self._standby = None
        self._warm_task = None
        self._warm_details = None
        self._warm_progress = None
        self._warm_listeners = set()
        self._active = set()
        self._closing = False

    def refresh_names(self):
        """Refresh the roster behind the conversation. A transcript never waits for it."""
        now = time.monotonic()
        if (self.live_names is None or self._closing or now - self._names_tried < NAMES_FRESH
                or self._names_task and not self._names_task.done()):
            return

        async def fetch():
            try:
                names = frozenset(await asyncio.wait_for(self.live_names(), 10))
            except Exception:
                return  # Keep the last roster until it expires.
            self._names, self._names_at = names, time.monotonic()

        self._names_tried = now
        self._names_task = asyncio.create_task(fetch())

    def correct_names(self, event):
        """Fix misheard agent names in a worker's text event, or leave it as it is."""
        capture = event.pop("capture", None)
        if not event["text"] or time.monotonic() - self._names_at > NAMES_EXPIRE:
            return
        try:
            text, changes = voice_names.correct(event["text"], self._names)
        except Exception:
            return
        if changes:
            event["text"] = text
            if capture:
                from voice_profiles import annotate_capture
                task = asyncio.create_task(asyncio.to_thread(
                    annotate_capture, capture, corrected_text=text, corrected_names=changes))
                self._annotations.add(task)
                task.add_done_callback(self._annotations.discard)

    def _broadcast_warm(self, event):
        for queue in list(self._warm_listeners):
            queue.put_nowait(event)

    async def start_warm(self, _app=None):
        self.schedule_warm()

    def schedule_warm(self):
        if self._closing or self._standby is not None or (self._warm_task and not self._warm_task.done()):
            return
        self._warm_task = asyncio.create_task(self.warm())

    async def warm(self):
        import voice_peer
        process = None
        self._warm_details = None
        self._warm_progress = None
        try:
            try:
                status = await asyncio.to_thread(voice_peer.installed)
            except Exception:
                return
            if not status.get("recognition") or self._closing or self._standby is not None:
                return
            process = await asyncio.create_subprocess_exec(
                sys.executable, str(Path(__file__).with_name("voice_profiles.py")), "launch", "--remote",
                start_new_session=True, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE)
            details = None
            deadline = asyncio.get_running_loop().time() + WARM_TIMEOUT_SECONDS
            while (remaining := deadline - asyncio.get_running_loop().time()) > 0:
                line = await asyncio.wait_for(process.stdout.readline(), remaining)
                if not line:
                    break
                event = json.loads(line)
                if "details" in event:
                    details = event
                    self._warm_details = event
                    self._broadcast_warm(event)
                elif "progress" in event or "loading" in event:
                    self._warm_progress = event
                    self._broadcast_warm(event)
                elif "ready" in event:
                    if event.get("standby") and not self._closing and self._standby is None:
                        self._standby = (process, event["ready"], details)
                        process = None
                    break
                elif "install" in event or "error" in event or "restart_cpu" in event:
                    break
        except (OSError, ValueError, asyncio.TimeoutError):
            pass
        finally:
            if process is not None:
                await _kill_process(process)
            self._warm_details = None
            self._warm_progress = None
            self._broadcast_warm(None)

    def _pop_standby(self):
        if self._standby is None:
            return None
        item, self._standby = self._standby, None
        if item[0].returncode is not None:
            return None
        return item

    async def acquire_standby(self, ws, *, remote=False):
        if self._closing:
            return None, [], True
        item = self._pop_standby()
        if item is not None:
            self._active.add(item[0])
            return item, [], False
        task = self._warm_task
        prefetched = []
        if task is not None and not task.done():
            queue = asyncio.Queue()
            self._warm_listeners.add(queue)
            ev_task = ws_task = None
            try:
                if self._warm_details is not None and not remote:
                    await ws.send_json(self._warm_details)
                await ws.send_json(self._warm_progress or {"progress": "Checking voice setup"})
                # The single deadline lives inside warm(); stop waiting only when warm ends or client disconnects.
                ev_task = asyncio.create_task(queue.get())
                ws_task = asyncio.create_task(ws.receive())
                while True:
                    done, _ = await asyncio.wait((ev_task, ws_task), return_when=asyncio.FIRST_COMPLETED)
                    if ev_task in done:
                        event = ev_task.result()
                        if event is None:
                            break
                        if not (remote and "details" in event):
                            await ws.send_json(event)
                        ev_task = asyncio.create_task(queue.get())
                    if ws_task in done:
                        message = ws_task.result()
                        if message.type in (WSMsgType.CLOSE, WSMsgType.CLOSING, WSMsgType.CLOSED, WSMsgType.ERROR):
                            return None, prefetched, True
                        prefetched.append(message)
                        ws_task = asyncio.create_task(ws.receive())
            finally:
                self._warm_listeners.discard(queue)
                pending = [t for t in (ev_task, ws_task) if t is not None and not t.done()]
                for t in pending:
                    t.cancel()
                if pending:
                    await asyncio.gather(*pending, return_exceptions=True)
            if self._closing:
                return None, prefetched, True
            item = self._pop_standby()
            if item is not None:
                self._active.add(item[0])
                return item, prefetched, False
        return None, prefetched, False

    async def park_standby(self, process, profile, details):
        parked = False
        try:
            if self._closing or self._standby is not None or process.returncode is not None:
                return False
            process.stdin.write(b"unload\n")
            await asyncio.wait_for(process.stdin.drain(), DRAIN_SECONDS)
            deadline = asyncio.get_running_loop().time() + UNLOAD_SECONDS
            while (remaining := deadline - asyncio.get_running_loop().time()) > 0:
                line = await asyncio.wait_for(process.stdout.readline(), remaining)
                if not line:
                    break
                event = json.loads(line)
                if "unloaded" in event:
                    if not self._closing and self._standby is None and process.returncode is None:
                        self._standby = (process, profile, details)
                        parked = True
                    break
                if "stale" in event or "error" in event:
                    break
        except (OSError, ValueError, asyncio.TimeoutError):
            parked = False
        finally:
            self._active.discard(process)
            if not parked:
                await _kill_process(process)
        return parked

    def register_active(self, process):
        self._active.add(process)

    def discard_active(self, process):
        self._active.discard(process)

    async def close(self, _app=None):
        self._closing = True
        if self._names_task:
            self._names_task.cancel()
        if self._warm_task:
            task, self._warm_task = self._warm_task, None
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        to_kill = list(self._active)
        self._active.clear()
        if self._standby is not None:
            to_kill.append(self._standby[0])
            self._standby = None
        if to_kill:
            await asyncio.gather(*(_kill_process(proc) for proc in to_kill), return_exceptions=True)

    def _saved_language(self):
        if self.read_prefs is None:
            return "auto"
        try:
            value = self.read_prefs().get("oc-voice-language")
        except Exception:
            return "auto"
        return value if value in ("ja", "en", "auto") else "auto"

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
        return web.json_response({"ticket": key, "finish": True}, headers={"Cache-Control": "no-store"})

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
                await session(ws, remote=True, gateway=self)
            elif relay_url:
                await voice_peer.relay(ws, relay_url)
            else:
                model_choice = request.query.get("model", "auto")
                explicit_lang = request.query.get("language")
                lang_choice = explicit_lang if explicit_lang is not None else "auto"
                kwargs = {}
                if model_choice in ("whisper", "kanaria"):
                    kwargs["model"] = model_choice
                if lang_choice in ("ja", "en"):
                    kwargs["language"] = lang_choice
                elif explicit_lang is None:
                    saved_lang = await asyncio.to_thread(self._saved_language)
                    if saved_lang in ("ja", "en"):
                        kwargs["default_language"] = saved_lang
                # Whisper needs nothing beyond the standby's profile. An explicit
                # Kanaria choice may still have to offer its own installation.
                allow_standby = model_choice in ("auto", "whisper")
                if model_choice == "auto" and lang_choice == "ja":
                    standby_profile = self._standby[1] if self._standby is not None else None
                    if standby_profile is None:
                        allow_standby = False
                    else:
                        allow_standby = not await asyncio.to_thread(
                            _needs_kanaria_prompt, lang_choice, standby_profile)
                await session(ws, cpu=request.query.get("profile") == "CPU-Light",
                              gateway=self, allow_standby=allow_standby, **kwargs)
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


async def session(ws, *, cpu=False, remote=False, gateway=None, allow_standby=True,
                  model="auto", language="auto", default_language=None):
    use_standby = gateway is not None and allow_standby and not cpu
    standby = None
    prefetched = []
    if use_standby:
        standby, prefetched, closed = await gateway.acquire_standby(ws, remote=remote)
        if closed:
            await ws.close()
            return
    details = profile = None
    supports_standby = warm_sent = failed = drain_failed = stale = False
    process = None
    if standby is not None:
        process, profile, details = standby
        supports_standby = True
    try:
        if process is None:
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
            if gateway is not None:
                gateway.register_active(process)
        loop = asyncio.get_running_loop()
        deadline = loop.time() + IDLE_SECONDS
        ready = awaiting_install = False

        if gateway is not None:
            gateway.refresh_names()
        turns = Turns()
        initial_language = default_language if default_language is not None else language
        if initial_language in ("ja", "en", "auto"):
            turns.language = initial_language
        sending = asyncio.Lock()
        heard = None

        async def send_warm():
            nonlocal warm_sent, drain_failed
            async with sending:
                if warm_sent or not supports_standby:
                    return
                warm_sent = True
                try:
                    process.stdin.write(b"warm\n" if model == "auto" else f"warm {model}\n".encode())
                    await asyncio.wait_for(process.stdin.drain(), DRAIN_SECONDS)
                except BaseException:
                    drain_failed = True
                    raise

        if standby is not None:
            ready = True
            if details is not None and not remote:
                await ws.send_json(details)
            await ws.send_json({"ready": profile})
            await send_warm()

        async def flush():
            nonlocal drain_failed, heard
            async with sending:
                while item := turns.advance():
                    if isinstance(item, dict):
                        await ws.send_json(item)
                    else:
                        try:
                            process.stdin.write(item)
                            await asyncio.wait_for(process.stdin.drain(), DRAIN_SECONDS)
                        except BaseException:
                            drain_failed = True
                            raise
                if turns.hearing != heard:
                    heard = turns.hearing
                    await ws.send_json({"generation": turns.generation, "hearing": heard})

        async def results():
            nonlocal ready, deadline, awaiting_install, details, profile, supports_standby, failed, stale
            while line := await process.stdout.readline():
                event = json.loads(line)
                if "warmed" in event or "unloaded" in event:
                    continue
                if "stale" in event:
                    failed = stale = True
                    await ws.send_json({"error": "Voice cache changed · Restart voice to re-verify"})
                    return
                if "details" in event:
                    details = event
                if remote:
                    if "details" in event:
                        continue
                    if "install" in event or "restart_cpu" in event:
                        failed = True
                        reason = "Recognition not installed" if "install" in event else "Accelerator failed"
                        await ws.send_json({"error": "Voice unavailable · " + reason + " on peer"})
                        return
                if "error" in event or "restart_cpu" in event:
                    failed = True
                if "ready" in event:
                    profile = event["ready"]
                    supports_standby = bool(event.pop("standby", False))
                awaiting_install = "install" in event
                ready = ("ready" in event or "text" in event or ready) and not failed and not awaiting_install
                if event.get("progress"):
                    deadline = loop.time() + 1800
                elif event.get("ready") or event.get("text") or awaiting_install:
                    deadline = loop.time() + IDLE_SECONDS
                if "text" in event:
                    heard_text = event["text"]
                    if gateway is not None:
                        gateway.correct_names(event)
                    if speech_task and heard_text:
                        # Never use a fuzzy spelling correction as delivery authority.
                        event["heard_text"] = heard_text
                        if names := voice_names.address_names(heard_text):
                            event["address_names"] = names
                    turns.resolve(event)
                    await flush()
                else:
                    await ws.send_json(event)
                    if "ready" in event and supports_standby and not warm_sent:
                        await send_warm()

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
                import voice_scientists
                scientists = await asyncio.to_thread(voice_scientists.speakers)
                # "marks": a client may send "mark:" and then gets "hearing".
                await ws.send_json({"tts": "ready", "epoch": epoch, "scientists": scientists, "marks": True})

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

            async def handle(message):
                nonlocal deadline, awaiting_install, speech_task, summaries_due, paused, heard
                if message.type == WSMsgType.TEXT:
                    if remote and message.data in ("install", "tts:install"):
                        return False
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
                        if not voice_tts.valid_key(key):
                            return False
                        if not text or len(text.encode("utf-16-le")) > 3600:
                            return False
                        speech_input.put_nowait((turns.generation, text, key))
                    elif speech_task and paused and message.data == "tts:next":
                        speech_input.put_nowait((turns.generation, None, None))
                    elif message.data in ("playback", "barge_in", "playback_end"):
                        paused = message.data == "playback"
                        turns.reset()
                        heard = None
                        await cancel_synthesis()
                        if not speech_input.empty():
                            speech_input.get_nowait()
                    elif message.data in ("language:ja", "language:en", "language:auto"):
                        turns.language = message.data.split(":")[1]
                    elif message.data.startswith("mark:") and message.data[5:].isdecimal() and len(message.data) < 15:
                        turns.mark = int(message.data[5:])
                    elif message.data == "finish":
                        turns.finish()
                        await flush()
                    elif message.data.startswith("metrics:"):
                        if not summaries_due or not log_playback(message.data):
                            return False
                        summaries_due -= 1
                    elif message.data == "reply":
                        deadline = loop.time() + IDLE_SECONDS
                    else:
                        return False
                    return True
                if message.type != WSMsgType.BINARY or len(message.data) != 641:
                    return False
                if not ready or paused:
                    return True
                voiced, frame = message.data[0], message.data[1:]
                if voiced:
                    deadline = loop.time() + IDLE_SECONDS
                    # Speech starts at least a second before its transcript.
                    if gateway is not None:
                        gateway.refresh_names()
                turns.add(bool(voiced), frame)
                if turns.queue:
                    await flush()
                return True

            for message in prefetched:
                if not await handle(message):
                    return
            async for message in ws:
                if not await handle(message):
                    return

        async def idle():
            while (remaining := deadline - loop.time()) > 0:
                # Setup may finish early and shorten a long download deadline.
                await asyncio.sleep(min(remaining, IDLE_SECONDS))
            await ws.send_json({"error": "Voice closed after thirty minutes of inactivity."})

        tasks = [asyncio.create_task(fn()) for fn in (capture, results, idle)]
        try:
            await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            await stop_speech()
    finally:
        if process is not None:
            parked = False
            # A worker launched for one model has details for that model only. Replace it
            # with a general standby instead of parking it.
            can_park = (use_standby and (standby is not None or model == "auto")
                        and supports_standby and not failed and not drain_failed
                        and not stale and not turns.worker_busy and process.returncode is None)
            if can_park:
                parked = await gateway.park_standby(process, profile, details)
            else:
                if gateway is not None:
                    gateway.discard_active(process)
                await _kill_process(process)
            if use_standby and not parked and not stale and not failed and not gateway._closing:
                gateway.schedule_warm()
        await ws.close()
