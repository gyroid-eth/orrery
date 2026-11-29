"""Folder search for the NEW AGENT picker, served by the backend itself.

The picker browses any local folder through /telemetry/fs/dirs, which has no
root allowlist, so its name search must cover the same folder instead of asking
the dashboard, whose /api/fs/dir-search only accepts its configured spawn roots.
These run against temporary trees; no live dashboard, tmux or port is used.

Run from bridge/: ``python -m pytest tests/test_spawn_dir_search.py``.
"""
import asyncio
import os
import sys
from pathlib import Path

import pytest

BRIDGE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BRIDGE))

FOLDER = {"name", "path"}


def build_tree(tmp_path):
    """A home-shaped tree: two matches, a build folder, a hidden one, a loop."""
    home = tmp_path / "home"
    (home / "OSS" / "orrery-telemetry" / "dashboard").mkdir(parents=True)
    (home / "Work" / "orrery-telemetry").mkdir(parents=True)
    (home / "Work" / "orrery-tools").mkdir(parents=True)
    (home / "Work" / "notes").mkdir()
    (home / "notes" / ".hidden" / "inside-hidden").mkdir(parents=True)
    (home / "node_modules" / "vendor-package").mkdir(parents=True)
    (home / "alpha" / "beta" / "gamma" / "delta").mkdir(parents=True)
    (home / "alpha" / "beta" / "gamma" / "delta" / "epsilon").mkdir()
    (home / "loop").mkdir()
    try:
        (home / "loop" / "again").symlink_to(home, target_is_directory=True)
    except OSError:
        pass  # symlinks need privileges on some platforms
    return home


def names(result):
    return [entry["name"] for entry in result["dirs"]]


def test_search_covers_the_browsed_folder_and_returns_its_matches(tmp_path):
    import orrery_backend as ob

    home = build_tree(tmp_path)
    result = ob.search_fs_dirs("orrery", str(home))

    assert set(names(result)) == {"orrery-telemetry", "orrery-telemetry", "orrery-tools"}
    assert {entry["path"] for entry in result["dirs"]} == {
        str(home / "OSS" / "orrery-telemetry"),
        str(home / "Work" / "orrery-telemetry"),
        str(home / "Work" / "orrery-tools"),
    }
    assert result["truncated"] is False
    for entry in result["dirs"]:
        assert set(entry) == FOLDER


def test_search_matches_case_insensitively_and_ranks_the_prefix_first(tmp_path):
    import orrery_backend as ob

    home = build_tree(tmp_path)
    result = ob.search_fs_dirs("ORRERY", str(home))

    assert names(result)[0].startswith("orrery")
    assert set(names(result)) == {"orrery-telemetry", "orrery-telemetry", "orrery-tools"}


def test_search_stays_inside_the_folder_the_picker_is_browsing(tmp_path):
    import orrery_backend as ob

    home = build_tree(tmp_path)
    result = ob.search_fs_dirs("orrery", str(home / "OSS"))

    assert [entry["path"] for entry in result["dirs"]] == [
        str(home / "OSS" / "orrery-telemetry"),
    ]


def test_search_skips_hidden_build_and_symlinked_folders(tmp_path):
    import orrery_backend as ob

    home = build_tree(tmp_path)
    assert names(ob.search_fs_dirs("hidden", str(home))) == []
    assert names(ob.search_fs_dirs("vendor-package", str(home))) == []
    assert names(ob.search_fs_dirs("again", str(home))) == []


def test_search_skips_unreadable_folders_and_keeps_answering(tmp_path):
    import orrery_backend as ob

    if os.geteuid() == 0:
        pytest.skip("root ignores folder permissions")

    home = build_tree(tmp_path)
    locked = home / "Work" / "locked"
    (locked / "inside").mkdir(parents=True)
    os.chmod(locked, 0o000)
    try:
        assert names(ob.search_fs_dirs("inside", str(home))) == []
        # The unreadable folder is skipped, and its siblings still answer.
        assert "orrery-tools" in names(ob.search_fs_dirs("orrery", str(home)))
    finally:
        os.chmod(locked, 0o755)


def test_search_is_depth_bounded_and_answers_not_found_instead_of_failing(tmp_path):
    import orrery_backend as ob

    home = build_tree(tmp_path)
    assert names(ob.search_fs_dirs("delta", str(home))) == ["delta"]
    assert names(ob.search_fs_dirs("epsilon", str(home))) == []
    assert names(ob.search_fs_dirs("does-not-exist", str(home))) == []
    assert ob.search_fs_dirs("orrery", str(tmp_path / "missing")) == {"dirs": [], "truncated": False}
    assert ob.search_fs_dirs("   ", str(home)) == {"dirs": [], "truncated": False}


def test_backend_serves_folder_search_without_the_dashboard(tmp_path, monkeypatch):
    """The picker's search must not fail when the folder is outside spawn roots."""
    import orrery_backend as ob
    from aiohttp import ClientSession, web

    home = build_tree(tmp_path)
    home_path = str(home)
    # Nothing listens here: a proxied search would answer "dashboard offline".
    monkeypatch.setattr(ob, "DASHBOARD_URL", "http://127.0.0.1:9")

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
                                      params={"q": "orrery", "under": str(home)},
                                      headers={"Origin": base}) as response:
                    assert response.status == 200
                    payload = await response.json()
                answers = []
                for params in ({"under": str(home)},
                               {"q": "orrery", "other": "1"},
                               [("q", "orrery"), ("under", str(home)), ("under", str(home))]):
                    async with client.get(f"{base}/telemetry/fs/dir-search",
                                          params=params, headers={"Origin": base}) as response:
                        answers.append(response.status)
                return payload, answers
        finally:
            await app[ob.HTTP_SESSION_KEY].close()
            await runner.cleanup()

    payload, answers = asyncio.run(scenario())
    assert {entry["path"] for entry in payload["dirs"]} == {
        str(home / "OSS" / "orrery-telemetry"),
        str(home / "Work" / "orrery-telemetry"),
        str(home / "Work" / "orrery-tools"),
    }
    assert answers == [400, 400, 400]
