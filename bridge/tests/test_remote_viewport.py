"""A viewer on another machine sizes and scrolls a pane without taking it over."""
import asyncio
import shlex
import shutil
import subprocess
import sys
import uuid
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

TMUX = shutil.which("tmux")
pytestmark = pytest.mark.skipif(not TMUX, reason="tmux is not installed")


class Peer:
    """The websocket of a cockpit viewer on the pane's own machine."""

    async def send(self, data):
        pass

    async def send_json(self, payload):
        pass


def private_tmux(tmp_path, command="cat"):
    wrapper = tmp_path / "tmux"
    label = "orv-" + uuid.uuid4().hex[:8]
    wrapper.write_text(f'#!/bin/sh\nexec {shlex.quote(TMUX)} -L {label} -f /dev/null "$@"\n')
    wrapper.chmod(0o755)
    subprocess.run([wrapper, "new-session", "-d", "-s", "Fix", "-x", "80", "-y", "24", command], check=True)
    return wrapper


def size(wrapper):
    return subprocess.run(
        [wrapper, "display-message", "-p", "-t", "Fix", "#{window_width}x#{window_height}"],
        capture_output=True, text=True, check=True,
    ).stdout.strip()


def run(tmp_path, scenario, command="cat"):
    import orrery_backend as ob

    wrapper = private_tmux(tmp_path, command)

    async def main():
        manager = ob.SessionBridgeManager(str(wrapper), tmp_path / "history")
        state = await manager._ensure_bridge("Fix")
        pane_id = next(iter(state.bridge.panes))
        try:
            await scenario(ob, manager, state, pane_id, wrapper)
        finally:
            await manager.close()

    try:
        asyncio.run(main())
    finally:
        subprocess.run([wrapper, "kill-server"], capture_output=True)


def test_remote_size_applies_and_returns_when_the_viewer_stops_asking(tmp_path, monkeypatch):
    async def scenario(ob, manager, state, pane_id, wrapper):
        monkeypatch.setattr(ob, "REMOTE_VIEW_LEASE_SECONDS", 1.0)
        await manager.remote_viewport(state.bridge, pane_id, 120, 40, "first")
        assert size(wrapper) == "120x40"
        # A second remote viewer of another size does not make the window jump.
        await manager.remote_viewport(state.bridge, pane_id, 90, 30, "second")
        assert size(wrapper) == "120x40"
        await manager.remote_viewport(state.bridge, pane_id, 130, 42, "first")
        assert size(wrapper) == "130x42"
        await asyncio.sleep(1.8)
        assert size(wrapper) == "80x24" and not state.claimed_windows and not state.remote_claims

    run(tmp_path, scenario)


def test_this_machines_cockpit_wins_and_releases_as_before(tmp_path):
    async def scenario(ob, manager, state, pane_id, wrapper):
        await manager.remote_viewport(state.bridge, pane_id, 120, 40, "remote")
        peer, attached = Peer(), set()
        await manager.attach(peer, attached, "Fix")
        await manager.handle_message(peer, attached, {"type": "resize", "paneId": pane_id, "cols": 100, "rows": 30})
        assert size(wrapper) == "100x30" and not state.remote_claims
        await manager.remote_viewport(state.bridge, pane_id, 120, 40, "remote")
        assert size(wrapper) == "100x30"
        await manager.handle_message(peer, attached, {"type": "release", "paneId": pane_id})
        assert size(wrapper) == "80x24"
        await manager.detach(peer, attached, "Fix")

    run(tmp_path, scenario)


def test_a_split_window_is_left_alone(tmp_path):
    async def scenario(ob, manager, state, pane_id, wrapper):
        subprocess.run([wrapper, "split-window", "-d", "-t", "Fix", "cat"], check=True)
        await state.bridge.refresh_panes(send_captures=False)
        await manager.remote_viewport(state.bridge, pane_id, 120, 40, "remote")
        assert size(wrapper) == "80x24"

    run(tmp_path, scenario)


@pytest.mark.parametrize("modes, expected", [
    (r"\033[?1049h\033[?1000h\033[?1006h", "1b 5b 3c 36 34 3b"),  # mouse reports
    (r"\033[?1049h", "Up Up Up"),                                 # alternate screen only
    ("", None),                                                   # a shell scrolls in the viewer
])
def test_wheel_becomes_what_the_pane_would_get_from_a_terminal(tmp_path, modes, expected):
    async def scenario(ob, manager, state, pane_id, wrapper):
        import mobile_input

        await asyncio.sleep(0.5)
        command = await mobile_input.wheel_command(state.bridge, pane_id, "wheelup")
        if expected is None:
            assert command is None
        else:
            assert expected in " ".join(command)

    run(tmp_path, scenario, f"printf '{modes}'; exec sleep 30")


def test_size_is_offered_only_to_a_relay_that_asks_and_a_resize_keeps_the_choice(tmp_path):
    async def scenario(ob, manager, state, pane_id, wrapper):
        import contextlib
        import mobile_input as mobile

        class Resolver:
            def read(self, bridge, pane, deadline):
                info = bridge.panes[pane]
                return {"session": "Fix", "pane_id": pane, "incarnation": bridge._incarnation,
                        "height": info.height, "width": info.width}

            @contextlib.contextmanager
            def admission(self, row, deadline):
                yield row["proof"]

        async def get_bridge(name):
            return state.bridge

        coordinator = mobile.InputCoordinator(Resolver(), get_bridge, enabled=True,
                                              viewport=manager.remote_viewport)
        scope = {"contract": mobile.CONTRACT, "owner": "fixture@example.invalid", "reader_epoch": "b" * 32}
        assert "viewport" not in await coordinator.request("capability", scope)
        capability = await coordinator.request("capability", scope, viewport_capability=True)
        assert capability["viewport"] is True
        scope["epoch"] = capability["epoch"]
        choice = (await coordinator.request("targets", dict(scope, name="Fix")))["targets"][0]["choice"]
        plain = await coordinator.request("preview", dict(scope, choice=choice))
        assert "alternate" not in plain and size(wrapper) == "80x24"
        sized = await coordinator.request("preview", dict(scope, choice=choice, cols=120, rows=40))
        assert size(wrapper) == "120x40" and sized["alternate"] is False and sized["max_lines"] <= 80
        assert sized["target"]["revision"] != plain["target"]["revision"]
        result = await coordinator.request("keys", dict(scope, choice=choice,
                                                        revision=sized["target"]["revision"], key="pageup"))
        assert result["state"] == "accepted"
        coordinator.close()

    run(tmp_path, scenario)
