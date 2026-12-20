"""Voice-only mTLS listener and desktop relay. Never expose the cockpit app."""
import asyncio
from contextlib import asynccontextmanager
import hashlib
import ipaddress
import json
import logging
import os
from pathlib import Path
import re
import ssl

from aiohttp import ClientError, ClientSession, ClientTimeout, TraceConfig, WSMsgType, web
from yarl import URL

OFFSET = 1000
UNAVAILABLE = "Voice unavailable · Peer unreachable or voice sharing off"
UNPAIRED = "Voice unavailable · Machine not paired"
FAILURES = (OSError, ValueError, TypeError, KeyError, ClientError, asyncio.TimeoutError, OverflowError)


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


class Peers:
    def __init__(self, mail_db, gateway):
        override = os.environ.get("AGENTSTACK_MAIL_PEER_CONFIG", "").strip()
        self.path = Path(override).expanduser() if override else mail_db.with_name("peer-mail.json")
        self.explicit = bool(override)
        self.gateway = gateway

    def file(self, path):
        return self.path.parent / Path(path).expanduser()

    def config(self):
        data = json.loads(self.path.read_text(encoding="utf8"))
        if not isinstance(data, dict) or data.get("enabled", self.explicit) is not True:
            raise ValueError
        peers = {}
        if not isinstance(data["peers"], dict) or not isinstance(data["self_label"], str):
            raise ValueError
        for name, entry in data["peers"].items():
            if (not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", name) or ".." in name
                    or name.lower() == data["self_label"].lower() or not isinstance(entry, dict)):
                continue
            try:
                url = URL(entry["base_url"])
                if (url.scheme != "https" or not url.host or url.user or url.path != "/"
                        or url.query or url.fragment or not 0 < url.port <= 65535 - OFFSET):
                    continue
                ipaddress.ip_address(url.host)
                cert = ssl.PEM_cert_to_DER_cert(self.file(entry["ca_cert_path"]).read_text())
                pin = hashlib.sha256(cert).hexdigest()
                expected = entry.get("cert_sha256")
                if expected is not None and (not isinstance(expected, str) or
                                             expected.strip().lower() not in ("", pin)):
                    continue
                peers[name] = (url.with_port(url.port + OFFSET), cert)
            except FAILURES:
                continue
        return data, peers

    def context(self, data, protocol):
        ctx = ssl.SSLContext(protocol)
        ctx.load_cert_chain(self.file(data["tls_cert_path"]), self.file(data["tls_key_path"]))
        ctx.verify_mode = ssl.CERT_REQUIRED
        return ctx

    async def machines(self, request):
        try:
            _, peers = self.config()
        except FAILURES:
            peers = {}
        return web.json_response(sorted(peers))

    @asynccontextmanager
    async def client(self, name):
        data, peers = self.config()
        if name not in peers:
            raise LookupError
        url, cert = peers[name]
        ctx = self.context(data, ssl.PROTOCOL_TLS_CLIENT)
        ctx.load_verify_locations(cadata=cert)
        trace = TraceConfig()

        async def reject_redirect(*args):
            raise ValueError

        trace.on_request_redirect.append(reject_redirect)
        async with ClientSession(timeout=ClientTimeout(total=6), trace_configs=[trace]) as client:
            yield client, url, ctx, cert

    async def status(self, request):
        try:
            async with self.client(request.query.get("machine")) as (client, url, ctx, _):
                async with client.get(url / "voice/status", ssl=ctx) as response:
                    response.raise_for_status()
                    return web.json_response(await response.json())
        except LookupError:
            return web.json_response({"error": UNPAIRED}, status=404)
        except FAILURES:
            return web.json_response({"error": UNAVAILABLE}, status=503)

    async def relay(self, ws, name):
        error = UNAVAILABLE
        try:
            async with self.client(name) as (client, url, ctx, cert):
                async with client.ws_connect(url / "voice/ws", ssl=ctx, heartbeat=12,
                                             max_msg_size=13_000_000) as upstream:
                    if upstream.get_extra_info("ssl_object").getpeercert(True) != cert:
                        raise ValueError
                    error = "Voice unavailable · Peer disconnected"
                    await duplex(ws, upstream)
        except LookupError:
            error = UNPAIRED
        except FAILURES:
            pass
        if not ws.closed:
            await ws.send_json({"error": error})

    def authorize(self, request):
        cert = request.transport.get_extra_info("ssl_object").getpeercert(True)
        try:
            _, peers = self.config()
            if any(cert == pem for _, pem in peers.values()):
                return
        except FAILURES:
            pass
        raise web.HTTPForbidden()

    async def probe(self, request):
        self.authorize(request)
        return web.json_response(await asyncio.to_thread(installed))

    async def accept(self, request):
        self.authorize(request)
        return await self.gateway.serve(request)

    async def listen(self, app):
        runner = web.AppRunner(self.application(), access_log=None)
        try:
            data, peers = self.config()
            host = ipaddress.ip_address(data["bind_ip"])
            if host.is_unspecified or not peers:
                raise ValueError
            ctx = self.context(data, ssl.PROTOCOL_TLS_SERVER)
            for _, cert in peers.values():
                ctx.load_verify_locations(cadata=cert)
            await runner.setup()
            await web.TCPSite(runner, str(host), data["https_port"] + OFFSET, ssl_context=ctx).start()
        except FAILURES:
            logging.warning("Peer voice unavailable. Check peer configuration and voice port.")
        try:
            yield
        finally:
            await runner.cleanup()

    def application(self):
        app = web.Application()
        app.router.add_get("/voice/status", self.probe)
        app.router.add_get("/voice/ws", self.accept)
        return app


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
