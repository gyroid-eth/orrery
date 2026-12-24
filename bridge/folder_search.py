"""Bounded folder-name search for the spawn modal's directory picker."""

from __future__ import annotations

import asyncio
import collections
import os
import threading
import time
import unicodedata
from typing import Any

DIR_SEARCH_DEPTH = 4
DIR_SEARCH_ENTRY_CAP = 200_000
DIR_SEARCH_RESULT_CAP = 30
DIR_SEARCH_SECONDS = 2.0
DIR_SEARCH_TTL_SECONDS = 20.0
DIR_SEARCH_CACHED_ROOTS = 8
# Entries the picker lists but a spawn folder search never needs to walk: the
# field stays responsive on a home-scale tree.
DIR_SEARCH_SKIP = frozenset({"library", "node_modules", "__pycache__", "venv", "vendor"})
# Finder packages (photo libraries, app bundles) are shown by name, never opened.
DIR_SEARCH_PACKAGE_SUFFIXES = (
    ".app", ".bundle", ".framework", ".kext", ".mpkg", ".pkg", ".plugin", ".scptd",
    ".rtfd", ".sparsebundle", ".fcpbundle", ".logicx", ".photoslibrary",
    ".photolibrary", ".tvlibrary", ".imovielibrary", ".musiclibrary", ".aplibrary",
    ".lrlibrary",
)
# File-provider trees (iCloud Drive, OneDrive, shared volumes) are not walked:
# they are remote, can stall a scan and ask the user for permission.
DIR_SEARCH_CLOUD_MARKERS = ("/Library/Mobile Documents/", "/Library/CloudStorage/")
_dir_search_cache: dict[str, tuple[float, list[str], bool]] = {}
_dir_search_scans: dict[str, threading.Event] = {}
_dir_search_lock = threading.Lock()


def _dir_search_clock() -> float:
    """The budget clock, kept separate so the deadline itself can be tested."""
    return time.monotonic()


def _dir_search_device(path: str) -> int | None:
    """The volume a folder lives on; None when it cannot be inspected."""
    try:
        return os.stat(path).st_dev
    except OSError:
        return None


def _dir_search_visible(name: str) -> bool:
    return not name.startswith(".") and name.casefold() not in DIR_SEARCH_SKIP


def _dir_search_package(name: str) -> bool:
    return name.casefold().endswith(DIR_SEARCH_PACKAGE_SUFFIXES)


def _dir_search_package_path(path: str) -> bool:
    """Whether the folder or any ancestor is a Finder package."""
    return any(_dir_search_package(part) for part in path.split(os.sep))


def _dir_search_cloud(path: str) -> bool:
    return any(marker in path for marker in DIR_SEARCH_CLOUD_MARKERS)


def spawn_work_roots() -> list[str]:
    """Folders the operator named as work roots: spawn roots and picker presets.

    Recursion is limited to these. A search from a breadcrumb outside them
    (home, usually) reads one directory listing and nothing deeper.
    """
    roots: list[str] = []
    for name in ("AGENTSTACK_SPAWN_ROOTS", "AGENTSTACK_SPAWN_DIRS"):
        for value in os.environ.get(name, "").split(os.pathsep):
            if not value.strip():
                continue
            path = os.path.realpath(os.path.expanduser(value.strip()))
            if os.path.isdir(path) and path not in roots:
                roots.append(path)
    return roots


def _dir_search_root(under: str) -> str | None:
    """The most specific work root that contains `under`, if any."""
    roots = [root for root in spawn_work_roots()
             if under == root or under.startswith(root.rstrip("/") + "/")]
    return max(roots, key=len) if roots else None


def _dir_search_level(root: str) -> tuple[list[str], bool]:
    """The folders the picker shows for `root`: one listing, nothing entered.

    The recursive walk's time and entry budget applies here too: a folder with
    a hundred thousand entries must not hold the answer for everyone.
    """
    found: list[str] = []
    examined = 0
    deadline = _dir_search_clock() + DIR_SEARCH_SECONDS
    try:
        with os.scandir(root) as entries:
            for entry in entries:
                if _dir_search_clock() >= deadline:
                    return found, True
                examined += 1
                if examined > DIR_SEARCH_ENTRY_CAP:
                    return found, True
                if not _dir_search_visible(entry.name):
                    continue
                try:
                    if entry.is_dir(follow_symlinks=True):
                        found.append(entry.path)
                except OSError:
                    continue
    except OSError:
        pass
    return found, False


def _dir_search_recursive(root: str) -> bool:
    """Whether `root` may be walked: a work root on the home volume, nothing else.

    Starting at a mount point, a network share, a cloud provider folder or
    anywhere inside a package is answered one level at a time, like any other
    folder the user just opened.
    """
    if _dir_search_root(root) is None:
        return False
    if _dir_search_package_path(root) or _dir_search_cloud(root):
        return False
    home = _dir_search_device(os.path.realpath(os.path.expanduser("~")))
    return home is not None and _dir_search_device(root) == home


def _index_dir_search(root: str) -> tuple[list[str], bool]:
    """Directories below root, breadth first, inside the depth/entry/time budget."""
    found: list[str] = []
    seen: set[str] = set()
    pending = collections.deque([(root, 0)])
    examined = 0
    deadline = _dir_search_clock() + DIR_SEARCH_SECONDS
    device = _dir_search_device(root)
    while pending:
        path, depth = pending.popleft()
        if _dir_search_clock() >= deadline:
            return found, True
        if _dir_search_cloud(path):
            continue
        current = _dir_search_device(path)
        if device is not None and current is not None and current != device:
            continue  # another volume, cloud share or network mount
        try:
            with os.scandir(path) as entries:
                for entry in entries:
                    if _dir_search_clock() >= deadline:
                        return found, True
                    examined += 1
                    if examined > DIR_SEARCH_ENTRY_CAP:
                        return found, True
                    if not _dir_search_visible(entry.name) or entry.path in seen:
                        continue
                    try:
                        # Symlinks are neither listed nor walked: they loop and
                        # lead out of the folder the picker is browsing.
                        if not entry.is_dir(follow_symlinks=False):
                            continue
                    except OSError:
                        continue
                    seen.add(entry.path)
                    found.append(entry.path)
                    if depth + 1 < DIR_SEARCH_DEPTH and not _dir_search_package(entry.name):
                        pending.append((entry.path, depth + 1))
        except OSError:
            # An unreadable or vanished folder is skipped, never fatal.
            continue
    return found, False


def _dir_search_paths(root: str) -> tuple[list[str], bool]:
    """The cached index for one root, sharing a scan between concurrent asks."""
    while True:
        with _dir_search_lock:
            cached = _dir_search_cache.get(root)
            if cached is not None and _dir_search_clock() < cached[0]:
                return cached[1], cached[2]
            running = _dir_search_scans.get(root)
            if running is None:
                running = threading.Event()
                _dir_search_scans[root] = running
                break
        # Another request is indexing this folder: take that answer instead of
        # walking the same tree twice. The lock is not held while it scans.
        running.wait(DIR_SEARCH_SECONDS * 2)
    done = running
    try:
        paths, truncated = _index_dir_search(root)
    except BaseException:
        with _dir_search_lock:
            _dir_search_scans.pop(root, None)
        done.set()
        raise
    with _dir_search_lock:
        now = _dir_search_clock()
        _dir_search_cache[root] = (now + DIR_SEARCH_TTL_SECONDS, paths, truncated)
        for key in [key for key, value in _dir_search_cache.items() if now >= value[0]]:
            _dir_search_cache.pop(key, None)
        while len(_dir_search_cache) > DIR_SEARCH_CACHED_ROOTS:
            _dir_search_cache.pop(next(iter(_dir_search_cache)))
        _dir_search_scans.pop(root, None)
    done.set()
    return paths, truncated


_dir_search_requests: dict[str, asyncio.Task] = {}


def _dir_search_needle(query: str) -> str:
    return unicodedata.normalize("NFC", query.strip()).casefold()


def _dir_search_folder(under: str | None) -> tuple[str, bool] | None:
    """The folder to search and whether it may be walked, or None if missing."""
    root = os.path.realpath(os.path.expanduser((under or "").strip() or "~"))
    if not os.path.isdir(root):
        return None
    return root, _dir_search_recursive(root)


def _dir_search_answer(needle: str, paths: list[str], truncated: bool) -> dict[str, Any]:
    matches = []
    for path in paths:
        name = os.path.basename(path) or path
        folded = unicodedata.normalize("NFC", name).casefold()
        if needle in folded:
            matches.append((not folded.startswith(needle), folded, path, name))
    matches.sort()
    return {
        "dirs": [{"name": name, "path": path} for _, _, path, name in matches[:DIR_SEARCH_RESULT_CAP]],
        "truncated": truncated or len(matches) > DIR_SEARCH_RESULT_CAP,
    }


def search_fs_dirs(query: str, under: str | None) -> dict[str, Any]:
    """Match folder names below `under`, the folder the picker is browsing."""
    needle = _dir_search_needle(query)
    if not needle:
        return {"dirs": [], "truncated": False}
    folder = _dir_search_folder(under)
    if folder is None:
        return {"dirs": [], "truncated": False}
    root, recursive = folder
    paths, truncated = _dir_search_paths(root) if recursive else _dir_search_level(root)
    return _dir_search_answer(needle, paths, truncated)


async def _dir_search_paths_shared(root: str) -> tuple[list[str], bool]:
    """One walk per folder: concurrent requests await the same worker thread.

    Joining the task here keeps the waiters on the event loop instead of each
    spending a thread in the executor while a slow folder is being read.
    """
    task = _dir_search_requests.get(root)
    if task is None or task.done():
        task = asyncio.create_task(asyncio.to_thread(_dir_search_paths, root))
        _dir_search_requests[root] = task

        def forget(finished: asyncio.Task, key: str = root) -> None:
            if _dir_search_requests.get(key) is finished:
                _dir_search_requests.pop(key, None)

        task.add_done_callback(forget)
    return await asyncio.shield(task)


async def search_fs_dirs_async(query: str, under: str | None) -> dict[str, Any]:
    """`search_fs_dirs` for a request: one shared scan per folder."""
    needle = _dir_search_needle(query)
    if not needle:
        return {"dirs": [], "truncated": False}
    folder = _dir_search_folder(under)
    if folder is None:
        return {"dirs": [], "truncated": False}
    root, recursive = folder
    if recursive:
        paths, truncated = await _dir_search_paths_shared(root)
    else:
        paths, truncated = await asyncio.to_thread(_dir_search_level, root)
    return _dir_search_answer(needle, paths, truncated)
