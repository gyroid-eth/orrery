"""One disposable recognizer per active cockpit backend. No audio on disk."""
import asyncio
from collections import deque
from contextlib import suppress
import json
from pathlib import Path
import secrets
import sys
import time

from aiohttp import web, WSMsgType

IDLE_SECONDS = 300
DRAIN_SECONDS = 1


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

    async def connect(self, request):
        origin = self.origin(request)
        ws = web.WebSocketResponse(max_msg_size=1024)
        if not await self.prepare_websocket(request, ws):
            return ws
        try:
            key = await ws.receive_str(timeout=5)
        except (asyncio.TimeoutError, TypeError):
            key = ""
        site, expiry = self.tickets.pop(key, (None, 0))
        if site != origin or expiry <= time.monotonic():
            await ws.close(code=1008)
        elif self.busy:
            await ws.send_json({"error": "Voice in use in another window."})
            await ws.close()
        else:
            self.busy = True
            try:
                await session(ws)
            finally:
                self.busy = False
        return ws


async def session(ws):
    process = await asyncio.create_subprocess_exec(
        sys.executable, str(Path(__file__).with_name("voice_profiles.py")), "worker",
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL)
    loop = asyncio.get_running_loop()
    deadline = loop.time() + IDLE_SECONDS
    ready = False

    async def results():
        nonlocal ready, deadline
        while line := await process.stdout.readline():
            event = json.loads(line)
            ready = "ready" in event or "text" in event
            if event.get("text"):
                deadline = loop.time() + IDLE_SECONDS
            await ws.send_json(event)

    async def capture():
        nonlocal deadline
        lead = deque(maxlen=10)
        audio = bytearray()
        generation = silence = 0
        paused = False
        async for message in ws:
            if message.type == WSMsgType.TEXT:
                if message.data in ("playback", "barge_in", "playback_end"):
                    paused = message.data == "playback"
                    generation += 1
                    audio.clear()
                    lead.clear()
                    silence = 0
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
                silence = 0
                if not audio:
                    audio.extend(b"".join(lead))
                    lead.clear()
            elif not audio:
                lead.append(frame)
                continue
            else:
                silence += 1
            audio.extend(frame)
            if silence >= 40 or len(audio) >= 960000:
                process.stdin.write(f"{generation} {len(audio)}\n".encode() + audio)
                try:
                    await asyncio.wait_for(process.stdin.drain(), DRAIN_SECONDS)
                except asyncio.TimeoutError:
                    return
                audio.clear()

    async def idle():
        while (remaining := deadline - loop.time()) > 0:
            await asyncio.sleep(remaining)
        await ws.send_json({"error": "Voice closed after five minutes of inactivity."})

    tasks = [asyncio.create_task(fn()) for fn in (capture, results, idle)]
    try:
        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        if process.returncode is None:
            with suppress(ProcessLookupError):
                process.kill()
        await process.wait()
        await ws.close()
