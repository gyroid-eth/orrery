"""A viewer on another machine sizes and scrolls a pane without taking it over."""
import asyncio
import os
import pty
import shlex
import shutil
import subprocess
import sys
import termios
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


def test_a_split_window_is_left_alone_even_before_the_bridge_sees_the_split(tmp_path, monkeypatch):
    async def scenario(ob, manager, state, pane_id, wrapper):
        async def defer_refresh(*, send_captures):
            pass

        monkeypatch.setattr(state.bridge, "refresh_panes", defer_refresh)
        subprocess.run([wrapper, "split-window", "-d", "-t", "Fix", "cat"], check=True)
        assert list(state.bridge.panes) == [pane_id]
        await manager.remote_viewport(state.bridge, pane_id, 120, 40, "remote")
        assert size(wrapper) == "80x24"
        assert not state.claimed_windows

    run(tmp_path, scenario)


def test_a_later_poll_retries_a_failed_expiry_restore(tmp_path, monkeypatch):
    async def scenario(ob, manager, state, pane_id, wrapper):
        bridge = state.bridge
        window_id = bridge.panes[pane_id].window_id
        restore = bridge.restore_window_size
        await manager.remote_viewport(bridge, pane_id, 120, 40, "remote")

        async def unavailable(*args):
            return False

        monkeypatch.setattr(bridge, "restore_window_size", unavailable)
        manager._expire_remote_claim(window_id, state.remote_claims[window_id])
        await asyncio.gather(*manager._remote_restores)
        assert size(wrapper) == "120x40" and window_id in state.claimed_windows

        monkeypatch.setattr(bridge, "restore_window_size", restore)
        await manager.remote_viewport(bridge, pane_id, 120, 40, "remote")
        assert size(wrapper) == "80x24" and not state.claimed_windows and not state.remote_claims

    run(tmp_path, scenario)


def test_expiry_hands_the_window_to_an_attached_terminal(tmp_path):
    async def scenario(ob, manager, state, pane_id, wrapper):
        bridge = state.bridge
        window_id = bridge.panes[pane_id].window_id
        await manager.remote_viewport(bridge, pane_id, 120, 40, "remote")
        master, slave = pty.openpty()
        termios.tcsetwinsize(slave, (36, 111))
        client = subprocess.Popen(
            [wrapper, "attach-session", "-t", "Fix"], stdin=slave, stdout=slave, stderr=slave,
            env=dict(os.environ, TERM="xterm"),
        )
        os.close(slave)
        try:
            async with asyncio.timeout(3):
                while await bridge._latest_interactive_window_size() != (111, 35):
                    assert client.poll() is None
                    await asyncio.sleep(0.02)
            assert size(wrapper) == "120x40"
            manager._expire_remote_claim(window_id, state.remote_claims[window_id])
            await asyncio.gather(*manager._remote_restores)
            assert size(wrapper) == "111x35" and not state.claimed_windows and not state.remote_claims
        finally:
            client.kill()
            client.wait(timeout=3)
            os.close(master)

    run(tmp_path, scenario)


def test_keys_wait_until_the_live_preview_replaces_scrollback():
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed")
    cockpit = Path(__file__).resolve().parents[1] / "cockpit.html"
    script = r"""
        const assert = require('node:assert/strict');
        const html = require('node:fs').readFileSync(process.argv[1], 'utf8');
        const source = html.slice(html.indexOf('function requestRemoteHistory('),
                                  html.indexOf('function focusRemoteTab('));
        const document = {hidden: false};
        const remoteTerminalVisible = () => true;
        const setRemoteTabStatus = () => {};
        const setTimeout = () => 0;
        let refreshes = 0;
        const refreshRemoteTerminal = () => { refreshes++; };
        const fetch = async () => ({
          ok: true, headers: {get: () => 'application/json'},
          json: async () => ({text: 'live screen'}),
        });
        const tab = {
          key: 'Fix@peer', machine: 'peer', viewport: true, alternate: false,
          terminalPre: {textContent: 'old screen', scrollTop: 20, scrollHeight: 200, clientHeight: 100},
          history: {snapshot: 'history'}, terminalKeys: [], sendingTerminalKeys: true,
        };
        const remoteTabs = new Map([[tab.key, tab]]);
        const {handleRemoteTerminalKey, pollRemoteTerminal} = eval(
          '"use strict";\n' + source + '\n({handleRemoteTerminalKey, pollRemoteTerminal})');
        let consumed = 0;
        const enter = () => handleRemoteTerminalKey(tab, {
          key: 'Enter', preventDefault() { consumed++; }, stopPropagation() {},
        });
        (async () => {
          enter();
          assert.equal(consumed, 1);
          assert.equal(refreshes, 1);
          assert.deepEqual(tab.terminalKeys, []);
          enter();
          assert.deepEqual(tab.terminalKeys, []);
          await pollRemoteTerminal(tab);
          assert.equal(tab.terminalPre.textContent, 'live screen');
          const held = key => handleRemoteTerminalKey(
            tab, {key, repeat: true, preventDefault() {}, stopPropagation() {}});
          held('Enter');
          held('y');
          assert.deepEqual(tab.terminalKeys, []);
          enter();
          assert.deepEqual(tab.terminalKeys, ['enter']);
          held('y');
          assert.deepEqual(tab.terminalKeys, ['enter', 'y']);
          // The wheel or scrollbar returns to the live view without any key.
          tab.history = {snapshot: 'history', returning: true};
          await pollRemoteTerminal(tab);
          held('Enter');
          assert.deepEqual(tab.terminalKeys, ['enter', 'y']);
        })().catch(error => { console.error(error); process.exitCode = 1; });
    """
    result = subprocess.run([node, "-e", script, cockpit], capture_output=True, text=True, timeout=5)
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("modes, expected", [
    (r"\033[?1049h\033[?1000h\033[?1006h", "1b 5b 3c 36 34 3b"),  # mouse reports
    (r"\033[?1049h", None),                                       # alternate screen without mouse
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


@pytest.mark.parametrize("resize_refused", [False, True])
def test_size_is_offered_only_to_a_relay_that_asks_and_a_resize_keeps_the_choice(
    tmp_path, monkeypatch, resize_refused,
):
    async def scenario(ob, manager, state, pane_id, wrapper):
        import contextlib
        import mobile_input as mobile
        from runtime_target import TargetRefused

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
        if resize_refused:
            send = state.bridge.send_command

            async def refuse_resize(args, **kwargs):
                if args[0] == "resize-window":
                    raise TargetRefused("FRESH_WINDOW_TARGET_UNAVAILABLE")
                return await send(args, **kwargs)

            monkeypatch.setattr(state.bridge, "send_command", refuse_resize)
        sized = await coordinator.request("preview", dict(scope, choice=choice, cols=120, rows=40))
        assert sized["alternate"] is False and sized["max_lines"] <= 80
        if resize_refused:
            assert size(wrapper) == "80x24" and sized["text"] == plain["text"]
            assert sized["target"]["revision"] == plain["target"]["revision"]
            monkeypatch.setattr(state.bridge, "send_command", send)
            await coordinator.request("preview", dict(scope, choice=choice, cols=120, rows=40))
            assert size(wrapper) == "80x24" and not state.claimed_windows and not state.remote_claims
        else:
            assert size(wrapper) == "120x40"
            assert sized["target"]["revision"] != plain["target"]["revision"]
        result = await coordinator.request("keys", dict(scope, choice=choice,
                                                        revision=sized["target"]["revision"], key="pageup"))
        assert result["state"] == "accepted"
        coordinator.close()

    run(tmp_path, scenario)
