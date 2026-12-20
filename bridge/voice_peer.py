"""Voice WebSockets over the existing dashboard → Peer Mail relay."""
import asyncio

from aiohttp import (ClientError, ClientSession, ClientTimeout, TraceConfig,
                     WSServerHandshakeError, WSMsgType, web)

PROTOCOL = "orrery-voice-v1"
UNAVAILABLE = "Voice unavailable · Peer unreachable"
UNSUPPORTED = "Voice unavailable · Peer voice unsupported"
UNPAIRED = "Voice unavailable · Machine not paired"


def installed():
    # Check markers only. The worker still verifies the full cache on launch.
    import voice_profiles as profiles
    import voice_setup
    import voice_tts
    root = profiles.ROOT
    profile = profiles.detect()

    def packages(name):
        return (voice_setup.environment(root, name) / ".packages").is_file()

    def model(name):
        return (root / name / ".revision").is_file()

    return dict(profile=profile, recognition=model(profile) and packages(profile),
                speech=packages("Phonon") and (root / voice_tts.BIN).is_dir()
                and all(map(model, voice_tts.MODELS)))


async def relay(ws, url, *, status=False):
    async def reject_redirect(*args):
        raise ValueError

    trace = TraceConfig()
    trace.on_request_redirect.append(reject_redirect)
    error = UNAVAILABLE
    try:
        async with ClientSession(timeout=ClientTimeout(total=9), trace_configs=[trace]) as client:
            async with client.ws_connect(url, protocols=[PROTOCOL], headers={"X-Orrery-Voice": "1"},
                                         heartbeat=12, max_msg_size=13_000_000) as upstream:
                if upstream.protocol != PROTOCOL:
                    error = UNSUPPORTED
                elif status:
                    await ws.send_json(await upstream.receive_json(timeout=5))
                    return
                else:
                    error = "Voice unavailable · Peer disconnected"
                    await duplex(ws, upstream)
    except WSServerHandshakeError as exc:
        if exc.status in (404, 405, 426):
            error = UNSUPPORTED
        elif exc.status == 403:
            error = UNPAIRED
    except (OSError, ValueError, TypeError, ClientError, asyncio.TimeoutError):
        pass
    if not ws.closed:
        await ws.send_json({"error": error})


async def duplex(ws, upstream):
    async def pump(source, dest):
        async for message in source:
            if message.type == WSMsgType.BINARY:
                await dest.send_bytes(message.data)
            elif message.type == WSMsgType.TEXT:
                if source is ws and message.data.startswith("metrics:"):
                    from voice_gateway import log_playback
                    log_playback(message.data)
                    continue
                await dest.send_str(message.data)
            else:
                return

    tasks = [asyncio.create_task(pump(ws, upstream)), asyncio.create_task(pump(upstream, ws))]
    try:
        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
