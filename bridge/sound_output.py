"""Where this Mac plays sound, and word of it when that changes.

Other systems have no answer here: name() is None and changes() never tells anything.
"""
import asyncio
from contextlib import contextmanager, suppress
import ctypes
import functools
import sys

from aiohttp import web

LOOKS, PAUSE = 200, 0.1  # One wait lasts 20 seconds.

_waiting = set()


class _Address(ctypes.Structure):
    _fields_ = [(name, ctypes.c_uint32) for name in ("selector", "scope", "element")]


def _address(selector, scope):
    return _Address(int.from_bytes(selector, "big"), int.from_bytes(scope, "big"), 0)


@ctypes.CFUNCTYPE(ctypes.c_int32, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_void_p)
def _changed(*_):
    """CoreAudio calls this from a thread of its own."""
    for loop, event in tuple(_waiting):
        with suppress(RuntimeError):  # That loop has ended.
            loop.call_soon_threadsafe(event.set)
    return 0


@functools.cache
def _core_audio():
    core = ctypes.CDLL("/System/Library/Frameworks/CoreAudio.framework/CoreAudio")
    # This process has no run loop of its own: let CoreAudio follow changes by itself.
    core.AudioObjectSetPropertyData(ctypes.c_uint32(1), ctypes.byref(_address(b"rnlp", b"glob")), ctypes.c_uint32(0),
                                    None, ctypes.c_uint32(ctypes.sizeof(ctypes.c_void_p)), ctypes.byref(ctypes.c_void_p()))
    return core


@functools.lru_cache(maxsize=64)
def _listen(thing, selector, scope):
    _core_audio().AudioObjectAddPropertyListener(ctypes.c_uint32(thing), ctypes.byref(_address(selector, scope)), _changed, None)


def _property(thing, selector, scope):
    _listen(thing, selector, scope)
    value, size = ctypes.c_uint32(), ctypes.c_uint32(4)
    failed = _core_audio().AudioObjectGetPropertyData(ctypes.c_uint32(thing), ctypes.byref(_address(selector, scope)),
                                                      ctypes.c_uint32(0), None, ctypes.byref(size), ctypes.byref(value))
    return 0 if failed else value.value


def name():
    """The output in use, as a name to compare: the device, its jack or speakers, and how it is connected."""
    if sys.platform != "darwin":
        return None
    device = _property(1, b"dOut", b"glob")
    kinds = (_property(device, *which).to_bytes(4, "big").decode("latin-1").strip("\0 ")
             for which in ((b"ssrc", b"outp"), (b"tran", b"glob")))
    return ".".join((str(device), *kinds))


def earphones(name):
    """Whether only the person hears it: the jack, Bluetooth or USB. A speaker connected that way counts too."""
    _, source, transport = name.split(".")
    return source == "hdpn" or transport in ("blue", "blea", "usb")


@contextmanager
def changes():
    """An event that is set as soon as the output may have changed. Look at name() then."""
    event = asyncio.Event()
    entry = (asyncio.get_running_loop(), event)
    _waiting.add(entry)
    try:
        yield event
    finally:
        _waiting.discard(entry)


async def follow(before, ends=lambda: False):
    """The output once it is another one than `before`, or as it is after a while."""
    with changes() as changed:
        for turn in range(LOOKS):
            if turn:
                with suppress(asyncio.TimeoutError):  # Also looks by itself, should no word come.
                    await asyncio.wait_for(changed.wait(), PAUSE)
            changed.clear()
            now = await asyncio.to_thread(name)
            if now != before or ends():
                break
    return now


def add_to(app, allowed):
    """Lets the cockpit's own page on this machine wait for a change."""
    ending = False

    async def end(_):
        nonlocal ending
        ending = True

    async def wait(request):
        if not allowed(request):
            raise web.HTTPForbidden()
        before = request.query.get("now")
        now = await (follow(before, lambda: ending or request.transport is None or request.transport.is_closing())
                     if before else asyncio.to_thread(name))
        return web.json_response({"output": now, "earphones": now is not None and earphones(now)},
                                 headers={"Cache-Control": "no-store"})

    app.router.add_get("/voice/output", wait, allow_head=False)  # A write would hold up a restart of the backend.
    app.on_shutdown.append(end)
