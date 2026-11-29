"""Folder search for the NEW AGENT picker, served by the backend itself.

The picker browses any local folder through /telemetry/fs/dirs, which has no
root allowlist, so its name search must cover the same folder instead of asking
the dashboard, whose /api/fs/dir-search only accepts its configured spawn roots.
Outside the operator's work roots only the displayed level is matched; only
inside them, and only on the home volume, does the search recurse, and it never
crosses a volume boundary or opens a package. These run against temporary trees;
no live dashboard, tmux or port is used.

Run from bridge/: ``python -m pytest tests/test_spawn_dir_search.py``.
"""
import asyncio
import os
import sys
import threading
import time
from pathlib import Path

import pytest

BRIDGE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BRIDGE))

FOLDER = {"name", "path"}


def build_tree(tmp_path):
    """A home-shaped tree with one work root, a package, a loop and a deep arm."""
    home = tmp_path / "home"
    (home / "OSS" / "orrery-telemetry" / "dashboard").mkdir(parents=True)
    work = home / "Work"
    (work / "orrery-telemetry").mkdir(parents=True)
    (work / "orrery-tools").mkdir()
    (work / "notes").mkdir()
    (work / "media.photoslibrary" / "album").mkdir(parents=True)
    (work / ".hidden" / "inside-hidden").mkdir(parents=True)
    (work / "node_modules" / "vendor-package").mkdir(parents=True)
    (work / "alpha" / "beta" / "gamma" / "delta").mkdir(parents=True)
    (work / "alpha" / "beta" / "gamma" / "delta" / "epsilon").mkdir()
    (work / "loop").mkdir()
    try:
        (work / "loop" / "again").symlink_to(home, target_is_directory=True)
    except OSError:
        pass  # symlinks need privileges on some platforms
    return home


def use_roots(monkeypatch, *roots):
    import orrery_backend as ob

    monkeypatch.setenv("AGENTSTACK_SPAWN_ROOTS", os.pathsep.join(map(str, roots)))
    monkeypatch.delenv("AGENTSTACK_SPAWN_DIRS", raising=False)
    # A CI temporary folder may live on another filesystem than the real home
    # (tmpfs); the tree under test is one volume as far as the search is
    # concerned, so the per-test device checks stay about the tree itself.
    base = os.path.commonpath([str(root) for root in roots])
    home = os.path.realpath(os.path.expanduser("~"))
    real = ob._dir_search_device

    def devices(path):
        text = str(path)
        return 1 if text.startswith(base) or text == home else real(path)

    monkeypatch.setattr(ob, "_dir_search_device", devices)
    ob._dir_search_cache.clear()


def names(result):
    return [entry["name"] for entry in result["dirs"]]


def test_outside_the_work_roots_only_the_displayed_level_is_matched(tmp_path, monkeypatch):
    import orrery_backend as ob

    home = build_tree(tmp_path)
    use_roots(monkeypatch, home / "Work")

    # Home is outside the work roots: its own children are matched, nothing below.
    assert names(ob.search_fs_dirs("orrery", str(home))) == []
    assert names(ob.search_fs_dirs("OSS", str(home))) == ["OSS"]
    # One level in, the grandchildren are still out of reach.
    assert names(ob.search_fs_dirs("orrery", str(home / "OSS"))) == ["orrery-telemetry"]
    assert names(ob.search_fs_dirs("dashboard", str(home / "OSS"))) == []


def test_a_search_outside_the_work_roots_opens_only_the_displayed_folder(tmp_path, monkeypatch):
    """The review's case: searching home must not scandir Documents, Downloads or Pictures."""
    import orrery_backend as ob

    home = build_tree(tmp_path)
    for name in ("Documents", "Downloads", "Pictures"):
        (home / name / "Project").mkdir(parents=True)
    use_roots(monkeypatch, home / "Work")
    scanned = []
    real = os.scandir

    def recording(path):
        scanned.append(str(path))
        return real(path)

    monkeypatch.setattr(ob.os, "scandir", recording)
    assert names(ob.search_fs_dirs("Project", str(home))) == []

    assert scanned == [str(home)]


def test_inside_a_work_root_the_search_recurses(tmp_path, monkeypatch):
    import orrery_backend as ob

    home = build_tree(tmp_path)
    use_roots(monkeypatch, home / "Work")

    result = ob.search_fs_dirs("orrery", str(home / "Work"))
    assert set(names(result)) == {"orrery-telemetry", "orrery-tools"}
    assert result["truncated"] is False
    for entry in result["dirs"]:
        assert set(entry) == FOLDER
    assert names(ob.search_fs_dirs("orrery", str(home / "Work" / "orrery-telemetry"))) == []


def test_spawn_dirs_presets_are_work_roots_too(tmp_path, monkeypatch):
    import orrery_backend as ob

    home = build_tree(tmp_path)
    monkeypatch.delenv("AGENTSTACK_SPAWN_ROOTS", raising=False)
    monkeypatch.setenv("AGENTSTACK_SPAWN_DIRS", str(home / "Work"))
    ob._dir_search_cache.clear()

    assert set(names(ob.search_fs_dirs("orrery", str(home / "Work")))) == {
        "orrery-telemetry", "orrery-tools",
    }


def test_search_matches_case_insensitively_and_ranks_the_prefix_first(tmp_path, monkeypatch):
    import orrery_backend as ob

    home = build_tree(tmp_path)
    use_roots(monkeypatch, home / "Work")

    result = ob.search_fs_dirs("ORRERY", str(home / "Work"))

    assert names(result)[0].startswith("orrery")
    assert set(names(result)) == {"orrery-telemetry", "orrery-tools"}


def test_search_skips_hidden_build_package_and_symlinked_folders(tmp_path, monkeypatch):
    import orrery_backend as ob

    home = build_tree(tmp_path)
    use_roots(monkeypatch, home / "Work")
    work = home / "Work"

    assert names(ob.search_fs_dirs("hidden", str(work))) == []
    assert names(ob.search_fs_dirs("vendor-package", str(work))) == []
    assert names(ob.search_fs_dirs("again", str(work))) == []
    # The package is listed by name but never opened.
    assert names(ob.search_fs_dirs("photoslibrary", str(work))) == ["media.photoslibrary"]
    assert names(ob.search_fs_dirs("album", str(work))) == []


def test_search_skips_unreadable_folders_and_keeps_answering(tmp_path, monkeypatch):
    import orrery_backend as ob

    if os.geteuid() == 0:
        pytest.skip("root ignores folder permissions")

    home = build_tree(tmp_path)
    use_roots(monkeypatch, home / "Work")
    locked = home / "Work" / "locked"
    (locked / "inside").mkdir(parents=True)
    os.chmod(locked, 0o000)
    try:
        assert names(ob.search_fs_dirs("inside", str(home / "Work"))) == []
        # The unreadable folder is skipped, and its siblings still answer.
        assert "orrery-tools" in names(ob.search_fs_dirs("orrery", str(home / "Work")))
    finally:
        os.chmod(locked, 0o755)


def test_search_is_depth_bounded_and_answers_not_found_instead_of_failing(tmp_path, monkeypatch):
    import orrery_backend as ob

    home = build_tree(tmp_path)
    use_roots(monkeypatch, home / "Work")

    assert names(ob.search_fs_dirs("delta", str(home / "Work"))) == ["delta"]
    assert names(ob.search_fs_dirs("epsilon", str(home / "Work"))) == []
    assert names(ob.search_fs_dirs("does-not-exist", str(home / "Work"))) == []
    assert ob.search_fs_dirs("orrery", str(tmp_path / "missing")) == {"dirs": [], "truncated": False}
    assert ob.search_fs_dirs("   ", str(home / "Work")) == {"dirs": [], "truncated": False}


def test_the_single_level_search_also_stops_at_the_time_limit(tmp_path, monkeypatch):
    import orrery_backend as ob

    home = build_tree(tmp_path)
    outside = home / "Shared"
    for index in range(8):
        (outside / f"shared-{index:02d}").mkdir(parents=True)
    use_roots(monkeypatch, home / "Work")

    ticks = iter(range(0, 100_000))

    def clock():
        return next(ticks) * 0.6

    monkeypatch.setattr(ob, "_dir_search_clock", clock, raising=False)
    monkeypatch.setattr(ob, "DIR_SEARCH_SECONDS", 2.0)

    paths, truncated = ob._dir_search_level(str(outside))

    assert truncated is True
    assert 0 < len(paths) < 8


def test_the_single_level_search_also_stops_at_the_entry_cap(tmp_path, monkeypatch):
    import orrery_backend as ob

    home = build_tree(tmp_path)
    outside = home / "Shared"
    for index in range(5):
        (outside / f"shared-{index:02d}").mkdir(parents=True)
    use_roots(monkeypatch, home / "Work")
    monkeypatch.setattr(ob, "DIR_SEARCH_ENTRY_CAP", 2)

    result = ob.search_fs_dirs("shared-", str(outside))

    assert result["truncated"] is True
    assert len(result["dirs"]) <= 2


def test_a_folder_inside_a_package_is_matched_one_level_only(tmp_path, monkeypatch):
    import orrery_backend as ob

    home = build_tree(tmp_path)
    work = home / "Work"
    use_roots(monkeypatch, work)
    album = work / "media.photoslibrary" / "album"
    (album / "nested" / "deeper").mkdir(parents=True)

    # The package is still listed by name, but a search started inside it does
    # not recurse: the ancestors mark it as a package.
    assert "media.photoslibrary" in names(ob.search_fs_dirs("photoslibrary", str(work)))
    assert names(ob.search_fs_dirs("nested", str(album))) == ["nested"]
    assert names(ob.search_fs_dirs("deeper", str(album))) == []


def test_search_does_not_cross_a_volume_boundary(tmp_path, monkeypatch):
    import orrery_backend as ob

    home = build_tree(tmp_path)
    work = home / "Work"
    use_roots(monkeypatch, work)
    (work / "other-volume" / "target-inside").mkdir(parents=True)

    def devices(path):
        if path == str(work / "other-volume"):
            return os.stat(str(work / "orrery-tools")).st_dev + 1
        return os.stat(path).st_dev

    monkeypatch.setattr(ob, "_dir_search_device", devices, raising=False)

    # The mount point keeps its name, but the scan never enters it.
    assert names(ob.search_fs_dirs("target-inside", str(work))) == []
    assert names(ob.search_fs_dirs("other-volume", str(work))) == ["other-volume"]


def test_a_work_root_on_another_volume_is_matched_one_level_only(tmp_path, monkeypatch):
    import orrery_backend as ob

    home = build_tree(tmp_path)
    work = home / "Work"
    use_roots(monkeypatch, work)
    assert names(ob.search_fs_dirs("delta", str(work))) == ["delta"]

    real = ob._dir_search_device
    boot = real(os.path.realpath(os.path.expanduser("~"))) or 0

    def devices(path):
        return boot + 1 if path == str(work) else real(path)

    monkeypatch.setattr(ob, "_dir_search_device", devices)

    assert names(ob.search_fs_dirs("delta", str(work))) == []


def test_cloud_provider_folders_are_never_walked():
    import orrery_backend as ob

    assert ob._dir_search_cloud("/Users/example/Library/Mobile Documents/com~apple~CloudDocs/Notes")
    assert ob._dir_search_cloud("/Users/example/Library/CloudStorage/OneDrive/Notes")
    assert not ob._dir_search_cloud("/Users/example/Work")


def test_the_time_limit_applies_to_every_entry(tmp_path, monkeypatch):
    import orrery_backend as ob

    home = build_tree(tmp_path)
    work = home / "Work"
    use_roots(monkeypatch, work)
    slow = work / "slow"
    for index in range(8):
        (slow / f"slow-{index:02d}").mkdir(parents=True, exist_ok=True)

    ticks = iter(range(0, 100_000))

    def clock():
        return next(ticks) * 0.6

    monkeypatch.setattr(ob, "_dir_search_clock", clock, raising=False)
    monkeypatch.setattr(ob, "DIR_SEARCH_SECONDS", 2.0)

    paths, truncated = ob._index_dir_search(str(slow))

    # A single large directory cannot spend the whole budget: four ticks of
    # 0.6 s reach the limit while its entries are still being visited.
    assert truncated is True
    assert 0 < len(paths) < 8


def test_a_slow_scan_of_one_root_does_not_delay_another(tmp_path, monkeypatch):
    import orrery_backend as ob

    home = build_tree(tmp_path)
    first, second = home / "Work", home / "OSS" / "orrery-telemetry"
    use_roots(monkeypatch, first, second)
    assert ob.search_fs_dirs("orrery", str(first))["dirs"]

    started, release = threading.Event(), threading.Event()
    real = ob._index_dir_search

    def slow(root):
        if root == str(second):
            started.set()
            release.wait(5)
        return real(root)

    monkeypatch.setattr(ob, "_index_dir_search", slow)
    worker = threading.Thread(target=ob.search_fs_dirs, args=("orrery", str(second)))
    worker.start()
    try:
        assert started.wait(5)
        took = time.monotonic()
        ob.search_fs_dirs("orrery", str(first))
        took = time.monotonic() - took
    finally:
        release.set()
        worker.join(5)
    assert took < 0.5, "a cache hit waited for another root's scan"


def test_searches_of_the_same_folder_share_one_scan(tmp_path, monkeypatch):
    import orrery_backend as ob

    home = build_tree(tmp_path)
    work = home / "Work"
    use_roots(monkeypatch, work)

    calls = []
    real = ob._index_dir_search

    def counting(root):
        calls.append(root)
        time.sleep(0.5)
        return real(root)

    monkeypatch.setattr(ob, "_index_dir_search", counting)
    answers = []
    ready = threading.Barrier(4)

    def search():
        ready.wait(5)
        answers.append(ob.search_fs_dirs("orrery", str(work)))

    threads = [threading.Thread(target=search) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(10)

    assert calls == [str(work)]
    assert len(answers) == 4
    assert all(set(names(answer)) == {"orrery-telemetry", "orrery-tools"} for answer in answers)


def test_concurrent_requests_join_one_scan_before_a_thread_is_spent(tmp_path, monkeypatch):
    import orrery_backend as ob

    home = build_tree(tmp_path)
    work = home / "Work"
    use_roots(monkeypatch, work)

    calls = []
    real = ob._dir_search_paths
    started, release = threading.Event(), threading.Event()

    def slow(root):
        calls.append(root)
        started.set()
        release.wait(5)
        return real(root)

    monkeypatch.setattr(ob, "_dir_search_paths", slow)

    async def run():
        tasks = [asyncio.create_task(ob.search_fs_dirs_async("orrery", str(work)))
                 for _ in range(4)]
        while not started.is_set():
            await asyncio.sleep(0.01)
        await asyncio.sleep(0.1)
        release.set()
        return await asyncio.gather(*tasks)

    answers = asyncio.run(run())

    assert calls == [str(work)]
    assert all(set(names(answer)) == {"orrery-telemetry", "orrery-tools"} for answer in answers)


def test_backend_serves_folder_search_without_the_dashboard(tmp_path, monkeypatch):
    """The picker's search must not fail when the folder is outside spawn roots."""
    import orrery_backend as ob
    from aiohttp import ClientSession, web

    home = build_tree(tmp_path)
    use_roots(monkeypatch, home / "Work")
    # Nothing listens here: a proxied search would answer "dashboard offline".
    monkeypatch.setattr(ob, "DASHBOARD_URL", "http://127.0.0.1:9")

    home_path = str(home)

    class Boundary:
        shared = None
        transport = None
        home = home_path

    async def scenario():
        app = ob.create_app(Boundary())
        app.cleanup_ctx.clear()
        app[ob.HTTP_SESSION_KEY] = ClientSession()
        app[ob.TMUX_BIN_KEY] = "unused"
        runner = web.AppRunner(app, access_log=None)
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", 0)
        await site.start()
        port = site._server.sockets[0].getsockname()[1]
        base = f"http://127.0.0.1:{port}"
        try:
            async with ClientSession() as client:
                async with client.get(f"{base}/telemetry/fs/dir-search",
                                      params={"q": "OSS", "under": str(home)},
                                      headers={"Origin": base}) as response:
                    assert response.status == 200
                    payload = await response.json()
                answers = []
                for params in ({"under": str(home)},
                               {"q": "OSS", "other": "1"},
                               [("q", "OSS"), ("under", str(home)), ("under", str(home))]):
                    async with client.get(f"{base}/telemetry/fs/dir-search",
                                          params=params, headers={"Origin": base}) as response:
                        answers.append(response.status)
                return payload, answers
        finally:
            await app[ob.HTTP_SESSION_KEY].close()
            await runner.cleanup()

    payload, answers = asyncio.run(scenario())
    assert [entry["path"] for entry in payload["dirs"]] == [str(home / "OSS")]
    assert answers == [400, 400, 400]
