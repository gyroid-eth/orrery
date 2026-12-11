"""Real control clients must leave when their backend dies, on macOS too."""
import asyncio
import errno
import json
import os
from pathlib import Path
import pty
import select
import shlex
import shutil
import signal
import subprocess
import sys
import threading
import time
import uuid

import pytest

BRIDGE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BRIDGE))
from control_server import ControlConfig, TmuxControlBridge

BACKEND = """
import asyncio, signal, subprocess, sys
from pathlib import Path
from control_server import ControlConfig, TmuxControlBridge
async def main():
    # A backend launched under nohup passes ignored SIGHUP to its children.
    signal.signal(signal.SIGHUP, signal.SIG_IGN)
    bridge = TmuxControlBridge(ControlConfig('127.0.0.1', 0, 'probe', sys.argv[1],
                                            history_dir=Path(sys.argv[2])))
    if sys.argv[3] == 'during-start':
        async def pending(**kwargs):
            print('ready 0', flush=True)
            await asyncio.Event().wait()
        bridge._resolve_session_created = pending
    await bridge.start()
    holder = None
    if sys.argv[3] == 'inherited-master':
        holder = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)'],
                                  pass_fds=(bridge.master_fd,), start_new_session=True,
                                  stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                  stderr=subprocess.DEVNULL)
    print('ready ' + str(holder.pid if holder else 0), flush=True)
    await asyncio.to_thread(sys.stdin.readline)
    await bridge.stop()
asyncio.run(main())
"""


def eventually(predicate, timeout=5):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.05)
    return False


def test_guard_exits_when_its_child_exits_while_lifetime_pipe_is_open():
    reader, writer = os.pipe()
    guard = None
    try:
        guard = subprocess.Popen(
            [sys.executable, str(BRIDGE / "control_client_guard.py"), str(reader),
             sys.executable, "-c", "import sys; print('ready', flush=True); sys.stdin.readline(); sys.exit(7)"],
            pass_fds=(reader,), stdin=subprocess.PIPE, stdout=subprocess.PIPE, start_new_session=True,
        )
        assert select.select([guard.stdout], [], [], 5)[0]
        assert guard.stdout.readline() == b"ready\n"
        guard.stdin.write(b"\n")
        guard.stdin.flush()
        assert guard.wait(timeout=1) == 7
    finally:
        os.close(reader)
        os.close(writer)
        if guard is not None:
            try:
                guard.communicate(timeout=5)
            except subprocess.TimeoutExpired:
                os.killpg(guard.pid, signal.SIGKILL)
                guard.communicate(timeout=5)


@pytest.fixture
def isolated_tmux(tmp_path):
    tmux = shutil.which('tmux')
    if not tmux:
        pytest.skip('tmux is required')
    command = [tmux, '-L', 'occ-' + uuid.uuid4().hex[:8]]
    wrapper = tmp_path / 'tmux'
    wrapper.write_text('#!/bin/sh\nexec ' + shlex.join(command) + ' "$@"\n')
    wrapper.chmod(0o700)
    subprocess.run(command + ['-f', '/dev/null', 'new-session', '-d', '-s', 'probe',
                              '-e', 'CLAUDECODE=1'], check=True)
    try:
        yield command, wrapper, tmp_path
    finally:
        subprocess.run(command + ['kill-server'], check=False, capture_output=True)


def client_pids(command):
    result = subprocess.run(command + ['list-clients', '-F', '#{client_pid}'],
                            check=True, capture_output=True, text=True)
    return {int(pid) for pid in result.stdout.split()}


@pytest.mark.parametrize('shutdown', ['kill', 'kill-group', 'stalled-server',
                                    'inherited-master', 'during-start', 'terminate', 'stop'])
def test_backend_death_removes_only_its_control_client(isolated_tmux, shutdown):
    command, wrapper, tmp_path = isolated_tmux
    master, slave = pty.openpty()
    # Another user's control client on the very same session must survive.
    foreign = subprocess.Popen(command + ['-CC', 'attach', '-t', 'probe'],
                               stdin=slave, stdout=slave, stderr=slave,
                               start_new_session=True)
    os.close(slave)
    backend = None
    holder_pid = 0
    server_pid = int(subprocess.check_output(
        command + ['display-message', '-p', '#{pid}'], text=True).strip())
    try:
        assert eventually(lambda: foreign.pid in client_pids(command))
        for restart in range(3):
            backend = subprocess.Popen(
                [sys.executable, '-u', '-c', BACKEND, str(wrapper), str(tmp_path / 'history'), shutdown],
                cwd=BRIDGE, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.PIPE, text=True, start_new_session=True,
            )
            # communicate with a timeout rather than hanging on a failed startup.
            assert select.select([backend.stdout], [], [], 10)[0], 'backend did not start'
            ready, holder = backend.stdout.readline().split()
            assert ready == 'ready'
            holder_pid = int(holder)
            assert eventually(lambda: len(client_pids(command) - {foreign.pid}) == 1)
            if shutdown == 'stop':
                backend.stdin.write('\n')
                backend.stdin.flush()
            elif shutdown == 'kill-group':
                os.killpg(backend.pid, signal.SIGKILL)
            elif shutdown == 'stalled-server':
                os.kill(server_pid, signal.SIGSTOP)
                try:
                    backend.kill()
                    backend.wait(timeout=5)
                finally:
                    os.kill(server_pid, signal.SIGCONT)
            else:
                backend.send_signal(signal.SIGTERM if shutdown in ('terminate', 'during-start')
                                    else signal.SIGKILL)
            backend.wait(timeout=5)
            backend.communicate(timeout=5)
            assert eventually(lambda: client_pids(command) == {foreign.pid}), (
                f'{shutdown}, restart {restart}: orphan control clients {client_pids(command) - {foreign.pid}}'
            )
            if holder_pid:
                # The independent lifetime channel works even with a live
                # holder of the PTY master; it did not merely time out.
                os.kill(holder_pid, 0)
                os.kill(holder_pid, signal.SIGKILL)
                holder_pid = 0
    finally:
        if backend is not None:
            if backend.poll() is None:
                backend.kill()
            backend.communicate(timeout=5)
        foreign.kill()
        foreign.wait(timeout=5)
        os.close(master)
        if holder_pid:
            os.kill(holder_pid, signal.SIGKILL)


@pytest.mark.parametrize('failure', ['pipe', 'popen'])
def test_startup_failure_closes_pty_and_lifetime_descriptors(monkeypatch, tmp_path, failure):
    descriptors = []
    openpty, pipe = pty.openpty, os.pipe

    def allocate_pty():
        pair = openpty()
        descriptors.extend(pair)
        return pair

    def allocate_pipe():
        if failure == 'pipe':
            raise OSError(errno.EMFILE, 'descriptor limit')
        pair = pipe()
        descriptors.extend(pair)
        return pair

    def fail_spawn(*args, **kwargs):
        raise OSError(errno.EMFILE, 'descriptor limit')

    monkeypatch.setattr(pty, 'openpty', allocate_pty)
    monkeypatch.setattr(os, 'pipe', allocate_pipe)
    monkeypatch.setattr(subprocess, 'Popen', fail_spawn)
    bridge = TmuxControlBridge(ControlConfig('127.0.0.1', 0, 'probe', 'tmux',
                                            history_dir=tmp_path))
    with pytest.raises(OSError, match='descriptor limit'):
        asyncio.run(bridge.start())
    assert bridge.master_fd is None and bridge._lifetime_fd is None
    for fd in descriptors:
        with pytest.raises(OSError) as error:
            os.fstat(fd)
        assert error.value.errno == errno.EBADF


def test_session_death_closes_guard_and_emits_one_incarnation_status(isolated_tmux):
    command, wrapper, tmp_path = isolated_tmux
    # Keep a queryable current session after probe dies; list-clients otherwise
    # reports "no current session" even when an empty server remains alive.
    subprocess.run(command + ['new-session', '-d', '-s', 'keeper',
                              '-e', 'CLAUDECODE=1', 'sleep 60'], check=True)

    async def scenario():
        bridge = TmuxControlBridge(ControlConfig('127.0.0.1', 0, 'probe', str(wrapper),
                                                history_dir=tmp_path / 'history'))
        events = []
        closed = asyncio.Event()

        async def broadcast(payload):
            if payload.get('state') == 'closed':
                events.append(payload)
                closed.set()

        bridge.broadcast = broadcast
        try:
            await bridge.start()
            assert len(client_pids(command)) == 1
            subprocess.run(command + ['kill-session', '-t', '=probe'], check=True)
            await asyncio.wait_for(closed.wait(), 5)
            assert events == [{
                'type': 'status', 'state': 'closed', 'session': 'probe',
                'incarnation': bridge._incarnation, 'sessionGone': True,
            }]
            assert asyncio.get_running_loop().remove_reader(bridge.master_fd) is False
            bridge._schedule_closed()
            await asyncio.sleep(0)
            assert len(events) == 1
            assert await asyncio.to_thread(eventually, lambda: bridge.process.poll() is not None)
            assert client_pids(command) == set()
        finally:
            await bridge.stop()
        assert bridge._lifetime_fd is None

    asyncio.run(scenario())


def test_stop_cleans_client_after_guard_sigkill_with_retained_master(isolated_tmux):
    from orrery_backend import SessionBridgeManager

    command, wrapper, tmp_path = isolated_tmux
    master, slave = pty.openpty()
    foreign = subprocess.Popen(command + ['-CC', 'attach', '-t', 'probe'],
                               stdin=slave, stdout=slave, stderr=slave,
                               start_new_session=True)
    os.close(slave)

    async def scenario():
        manager = SessionBridgeManager(str(wrapper), history_dir=tmp_path / 'history')
        holder = None
        try:
            old = await manager._ensure_bridge('probe')
            bridge = old.bridge
            assert await asyncio.to_thread(eventually, lambda: len(client_pids(command)) == 2)
            children = client_pids(command) - {foreign.pid}
            holder = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'],
                                      pass_fds=(bridge.master_fd,), start_new_session=True,
                                      stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                      stderr=subprocess.DEVNULL)
            bridge.process.kill()
            assert await asyncio.to_thread(eventually, lambda: not bridge.guard_is_running())
            assert client_pids(command) == children | {foreign.pid}
            replacement = await manager._ensure_bridge('probe')
            assert replacement is not old and old.bridge.process is None
            current = client_pids(command)
            assert foreign.pid in current and not (current & children) and len(current) == 2
            assert holder.poll() is None, 'PTY holder must outlive client cleanup'
        finally:
            if holder is not None:
                if holder.poll() is None:
                    holder.kill()
                holder.wait(timeout=5)
            await manager.close()

    try:
        asyncio.run(scenario())
    finally:
        foreign.kill()
        foreign.wait(timeout=5)
        os.close(master)


@pytest.mark.parametrize('guard_already_dead', [False, True])
def test_repeated_stop_never_signals_a_reused_process_group(monkeypatch, tmp_path, guard_already_dead):
    bridge = TmuxControlBridge(ControlConfig('127.0.0.1', 0, 'probe', 'unused',
                                            history_dir=tmp_path, session_created=1))
    owner = 'owned'
    signals = []

    class Guard:
        pid = 424242
        # A real Popen keeps returncode None while the child is running or dead
        # but not yet reaped; it takes a value only once poll()/wait() reaps it.
        returncode = None

        def wait(self, timeout=None):
            self.returncode = 0
            return 0

    bridge.process = Guard()

    def killpg(pid, sig):
        if sig == 0:
            raise ProcessLookupError
        signals.append((owner, pid, sig))

    monkeypatch.setattr(os, 'killpg', killpg)
    monkeypatch.setattr(TmuxControlBridge, '_guard_exited',
                        staticmethod(lambda guard: guard_already_dead or bool(signals)))

    async def scenario():
        nonlocal owner
        await bridge.stop()
        assert signals == [('owned', 424242, signal.SIGTERM), ('owned', 424242, signal.SIGKILL)]
        owner = 'foreign-reused-group'
        await bridge.stop()
        await bridge.stop()
        assert not [entry for entry in signals if entry[0] == owner]

    asyncio.run(scenario())


@pytest.mark.parametrize('denied_signal', [signal.SIGTERM, signal.SIGKILL])
def test_stop_still_flushes_history_when_group_signal_is_denied(monkeypatch, tmp_path, denied_signal):
    bridge = TmuxControlBridge(ControlConfig('127.0.0.1', 0, 'probe', 'unused',
                                            history_dir=tmp_path, session_created=1))
    flushed = []

    class DeadGuard:
        pid = 424242
        returncode = None

        def wait(self, timeout=None):
            return -signal.SIGKILL

    def killpg(pid, sig):
        if sig == 0:
            raise ProcessLookupError
        if sig == denied_signal:
            raise PermissionError(errno.EPERM, 'process group signal denied')

    async def flush_history():
        flushed.append(True)

    bridge.process = DeadGuard()
    bridge.flush_history = flush_history
    monkeypatch.setattr(os, 'killpg', killpg)
    monkeypatch.setattr(TmuxControlBridge, '_guard_exited', staticmethod(lambda guard: True))
    asyncio.run(bridge.stop())
    assert flushed == [True]


def test_denied_signals_cannot_make_guard_wait_block_history_flush(monkeypatch, tmp_path, capsys):
    bridge = TmuxControlBridge(ControlConfig('127.0.0.1', 0, 'probe', 'unused',
                                            history_dir=tmp_path, session_created=1))
    external_exit = threading.Event()
    waits = []
    flushed = []

    class StoppedGuard:
        pid = 424242
        returncode = None

        def wait(self, timeout=None):
            waits.append(timeout)
            if timeout is not None:
                raise subprocess.TimeoutExpired('stopped guard', timeout)
            external_exit.wait()
            return 0

    def denied(*args):
        raise PermissionError(errno.EPERM, 'process group signal denied')

    async def flush_history():
        flushed.append(True)

    bridge.process = StoppedGuard()
    bridge.flush_history = flush_history
    monkeypatch.setattr(os, 'killpg', denied)
    monkeypatch.setattr(TmuxControlBridge, '_guard_exited', staticmethod(lambda guard: False))

    async def scenario():
        stopped = asyncio.create_task(bridge.stop())
        try:
            try:
                await asyncio.wait_for(asyncio.shield(stopped), 4)
            except asyncio.TimeoutError:
                pass
            finished_without_exit = stopped.done()
            flushed_without_exit = list(flushed)
        finally:
            # Release a broken implementation's blocking worker so the probe
            # fails cleanly rather than hanging pytest's executor shutdown.
            external_exit.set()
            await asyncio.wait_for(stopped, 2)
        assert finished_without_exit, 'stop required an external guard exit'
        assert flushed_without_exit == [True]

    asyncio.run(scenario())
    assert waits and all(timeout is not None and timeout > 0 for timeout in waits)
    assert '424242' in capsys.readouterr().err



def test_desktop_reattaches_a_large_history_pane_after_a_capture_timeout(isolated_tmux, monkeypatch):
    from orrery_backend import SessionBridgeManager, WindowSizeSnapshot

    command, wrapper, tmp_path = isolated_tmux
    subprocess.run(command + ['set-option', '-g', 'history-limit', '50000'], check=True)
    program = ('import sys, time\n'
               'sys.stdout.write("".join(f"history-{i:05d}\\n" for i in range(48070)))\n'
               'print("latest-fixture-screen", flush=True)\n'
               'time.sleep(60)\n')
    subprocess.run(command + ['new-session', '-d', '-s', 'large', '-x', '99', '-y', '32',
                              shlex.join([sys.executable, '-c', program])], check=True)

    def history_size():
        result = subprocess.check_output(command + [
            'list-panes', '-t', 'large:0', '-F', '#{history_size}',
        ], text=True)
        return int(result.strip())

    assert eventually(lambda: history_size() >= 48000)
    wrapper.write_text('#!/bin/sh\n'
                       'if [ "$1" = "-CC" ]; then sleep .35; fi\n'
                       'exec ' + shlex.join(command) + ' "$@"\n')

    class Peer:
        def __init__(self):
            self.messages = []

        async def send(self, data):
            self.messages.append(json.loads(data))

        async def send_json(self, payload):
            self.messages.append(payload)

    async def scenario():
        manager = SessionBridgeManager(str(wrapper), history_dir=tmp_path / 'history')
        peer, attached = Peer(), set()
        try:
            await manager.attach(peer, attached, 'large')
            original = manager.states['large'].bridge
            pane, = original.panes
            assert 'latest-fixture-screen' in peer.messages[-1]['data']
            assert 'history-00000' not in peer.messages[-1]['data']
            assert original._session_created is not None
            process = original.process
            window = original.panes[pane].window_id
            before_claim = WindowSizeSnapshot("latest", 99, 32)
            manager.states['large'].claimed_windows[window] = before_claim
            subprocess.run(command + ['set-option', '-w', '-t', window, 'window-size', 'manual'], check=True)

            send = original.send_command

            async def short_timeout(args, **options):
                return await send(args, **{**options, 'timeout': .05})

            async def consume_without_reply(data):
                assert b'capture-pane' in data

            monkeypatch.setattr(original, 'send_command', short_timeout)
            monkeypatch.setattr(original, '_write_master', consume_without_reply)
            await original._resync_pane(pane)
            assert original._closed and original.master_fd is None

            request = dict(type='submit-prompt', session='large', paneId=pane,
                           incarnation=original._incarnation, inputAck='1:1', data='fixture input')
            await manager.handle_message(peer, attached, request)
            assert peer.messages[-1]['status'] == 'refused'
            assert peer.messages[-1]['reason'] == 'pane-not-attached'

            await manager.attach(peer, attached, 'large')
            replacement = manager.states['large'].bridge
            assert replacement is not original and process.poll() is not None
            assert set(replacement.panes) == {pane} and attached == {'large'}
            assert peer.messages[-2]['type'] == 'reset'
            assert peer.messages[-2]['incarnation'] == replacement._incarnation
            assert peer.messages[-2]['sessionCreated'] == original._session_created == replacement._session_created
            assert peer.messages[-1]['snapshot'] is True
            assert 'latest-fixture-screen' in peer.messages[-1]['data']
            assert len(peer.messages[-1]['data'].splitlines()) <= 32

            received = []

            async def submit(pane_id, data, **options):
                received.append((pane_id, data))
                return 'accepted'

            monkeypatch.setattr(replacement, 'submit_prompt', submit)
            await manager.handle_message(peer, attached, {
                **request, 'incarnation': replacement._incarnation, 'inputAck': '1:2',
            })
            assert peer.messages[-1]['status'] == 'accepted'
            assert received == [(pane, 'fixture input')]
            assert manager.states['large'].claimed_windows == {window: before_claim}
            await manager.detach(peer, attached, 'large')
            assert not manager.states['large'].claimed_windows
            option = subprocess.check_output(
                command + ['show-window-options', '-v', '-t', window, 'window-size'],
                text=True,
            )
            assert option.strip() == 'latest'
        finally:
            await manager.close()

    asyncio.run(scenario())



def test_control_capture_preserves_marker_like_pane_text(isolated_tmux):
    command, wrapper, tmp_path = isolated_tmux
    rows = ['first row', '%end fixture text', '%begin 1 2 0', '%error fixture text', 'last row']
    script = "printf '%s\\n' " + shlex.join(rows) + "; sleep 30"
    subprocess.run(command + ['respawn-pane', '-k', '-t', 'probe:0.0', '/bin/sh', '-c', script], check=True)

    def direct_capture():
        return subprocess.check_output(command + ['capture-pane', '-p', '-t', 'probe:0.0'],
                                       text=True).splitlines()

    assert eventually(lambda: all(row in direct_capture() for row in rows))

    async def scenario():
        bridge = TmuxControlBridge(ControlConfig('127.0.0.1', 0, 'probe', str(wrapper),
                                                history_dir=tmp_path / 'history'))
        try:
            await bridge.start()
            pane, = bridge.panes
            captured = await bridge.send_command(['capture-pane', '-p', '-t', pane], timeout=1)
            following = await bridge.send_command(['display-message', '-p', 'following'], timeout=1)
            assert captured.ok and all(row in captured.lines for row in rows)
            assert following.ok and following.lines == ['following']
        finally:
            await bridge.stop()

    asyncio.run(scenario())


def test_control_overflow_keeps_a_split_ack_and_the_next_command_reply(monkeypatch, tmp_path):
    async def scenario():
        bridge = TmuxControlBridge(ControlConfig('127.0.0.1', 0, 'probe', 'unused',
                                                history_dir=tmp_path))
        bridge.master_fd = 99
        loop = asyncio.get_running_loop()
        capture, resize = (loop.create_future() for _ in range(2))
        bridge._pending_blocks.extend((capture, resize))
        bridge._bounded_blocks[capture] = 32
        chunks = iter((b'%begin 1 2 0\n' + b'x' * 64 + b'\n', b'%e',
                       b'nd 1 2 0\n%begin 1 3 0\n%end 1 3 0\n'))

        def read(fd, size):
            assert fd == 99
            chunk = next(chunks, None)
            if chunk is None:
                raise BlockingIOError
            return chunk

        monkeypatch.setattr(os, 'read', read)
        bridge._read_ready()
        captured, resized = await asyncio.wait_for(asyncio.gather(capture, resize), .1)
        assert captured.ok and captured.overflow
        assert resized.ok and not resized.overflow and resized.lines == []

    asyncio.run(scenario())


def test_last_disconnecting_viewer_releases_claim_inherited_by_replacement(isolated_tmux):
    from orrery_backend import SessionBridgeManager, WindowSizeSnapshot

    command, wrapper, tmp_path = isolated_tmux

    class Peer:
        async def send(self, data):
            pass

        async def send_json(self, data):
            pass

    async def scenario():
        manager = SessionBridgeManager(str(wrapper), history_dir=tmp_path / 'history')
        viewers = [(Peer(), set()), (Peer(), set())]
        try:
            for peer, attached in viewers:
                await manager.attach(peer, attached, 'probe')
            old = manager.states['probe']
            pane, = old.bridge.panes.values()
            old.claimed_windows[pane.window_id] = WindowSizeSnapshot("latest", pane.width, pane.height)
            option_args = ['-t', pane.window_id, 'window-size']
            subprocess.run(command + ['set-option', '-w', *option_args, 'manual'], check=True)
            old.bridge._abort_mobile_stream()
            replacement = await manager._ensure_bridge('probe')
            assert replacement is not old and not replacement.bridge.clients

            await manager.disconnect(*viewers[0])
            assert subprocess.check_output(
                command + ['show-window-options', '-v', *option_args], text=True,
            ).strip() == 'manual'
            await manager.disconnect(*viewers[1])
            assert subprocess.check_output(
                command + ['show-window-options', '-v', *option_args], text=True,
            ).strip() == 'latest'
            assert not replacement.claimed_windows
        finally:
            await manager.close()

    asyncio.run(scenario())


def test_recorder_replacement_waits_for_the_guard_to_exit(tmp_path, monkeypatch):
    from orrery_backend import SessionBridgeManager, SessionState, SessionTmuxBridge

    class Guard:
        pid = 424242
        returncode = None
        exited = False

        def wait(self, timeout):
            if not self.exited:
                raise subprocess.TimeoutExpired("fixture guard", timeout)
            return 0

    def deny(_pid, signum):
        if signum == 0 and guard.exited:
            raise ProcessLookupError
        raise PermissionError(errno.EPERM, "fixture signal denied")

    guard = Guard()
    started = []

    async def start(bridge):
        started.append(bridge)

    monkeypatch.setattr(os, "killpg", deny)
    monkeypatch.setattr(TmuxControlBridge, "_guard_exited", staticmethod(lambda guard: guard.exited))
    monkeypatch.setattr(SessionTmuxBridge, "start", start)

    async def scenario():
        manager = SessionBridgeManager("unused", history_dir=tmp_path)
        old = SessionTmuxBridge(ControlConfig("127.0.0.1", 0, "probe", "unused",
                                            history_dir=tmp_path))
        old._closed = True
        old.process = guard
        manager.states["probe"] = SessionState(old)
        try:
            with pytest.raises(RuntimeError, match="guard"):
                await manager._ensure_bridge("probe")
            assert manager.states["probe"].bridge is old and old.process is guard
            assert started == []
            guard.exited = True
            replacement = await manager._ensure_bridge("probe")
            assert started == [replacement.bridge] and old.process is None
        finally:
            guard.exited = True
            await manager.close()

    asyncio.run(scenario())


@pytest.mark.parametrize("trigger", ["capture-pane", "display-message"])
def test_snapshot_matches_tmux_cursor_when_output_arrives_between_commands(isolated_tmux, monkeypatch, trigger):
    node = shutil.which("node")
    if node is None:
        pytest.skip("node unavailable")
    command, wrapper, tmp_path = isolated_tmux
    program = (
        "import os, time, tty; tty.setraw(0); os.write(1, b'\\x1b[2J\\x1b[HX'); "
        "os.read(0, 1); os.write(1, b'Y'); time.sleep(30)"
    )
    subprocess.run(command + ["new-session", "-d", "-s", "cursor",
                              shlex.join([sys.executable, "-c", program])], check=True)

    def tmux(*args):
        return subprocess.check_output(command + list(args), text=True).strip()

    assert eventually(lambda: tmux("capture-pane", "-p", "-t", "cursor:0.0") == "X")

    class Peer:
        def __init__(self):
            self.events = []

        async def send(self, data):
            self.events.append(json.loads(data))

    async def scenario():
        bridge = TmuxControlBridge(ControlConfig("127.0.0.1", 0, "cursor", str(wrapper),
                                               history_dir=tmp_path / "history"))
        try:
            await bridge.start()
            pane, = bridge.panes.values()
            original = bridge.send_command
            fired = False

            async def command_with_output(args, **options):
                nonlocal fired
                result = await original(args, **options)
                if args[0] == trigger and not fired:
                    fired = True
                    revision = bridge._approval_generation(pane.pane_id)
                    await asyncio.to_thread(tmux, "send-keys", "-t", pane.pane_id, "-l", "y")
                    async with asyncio.timeout(3):
                        while bridge._approval_generation(pane.pane_id) == revision:
                            await asyncio.sleep(.01)
                return result

            monkeypatch.setattr(bridge, "send_command", command_with_output)
            peer = Peer()
            bridge.clients.add(peer)
            await bridge.send_snapshot(peer)
            await asyncio.sleep(0)
            assert fired
            return pane, [event["data"] for event in peer.events if event["type"] == "output"]
        finally:
            await bridge.stop()

    pane, output = asyncio.run(scenario())
    assert tmux("capture-pane", "-p", "-t", pane.pane_id) == "XY"
    x, y = map(int, tmux("display-message", "-p", "-t", pane.pane_id,
                         "#{cursor_x}\t#{cursor_y}").split())
    script = """
global.self=global;
const {Terminal}=require(process.argv[1]);
const cfg=JSON.parse(process.argv[2]);
const term=new Terminal({cols:cfg.cols,rows:cfg.rows});
for(const data of cfg.output)term.write(data);
term.write('',()=>{
 const b=term.buffer.active;
 console.log(JSON.stringify([b.getLine(b.baseY).translateToString(true),b.cursorX,b.cursorY]));
});
"""
    actual = subprocess.check_output(
        [node, "-e", script, str(BRIDGE / "vendor/xterm-5.5.0/xterm.js"),
         json.dumps(dict(cols=pane.width, rows=pane.height, output=output))], text=True,
    )
    assert json.loads(actual) == ["XY", x, y]


def test_recorder_waits_for_the_control_child_after_its_guard_is_reaped(isolated_tmux, monkeypatch):
    from orrery_backend import SessionBridgeManager

    command, wrapper, tmp_path = isolated_tmux
    killpg = os.killpg

    async def scenario():
        manager = SessionBridgeManager(str(wrapper), history_dir=tmp_path / "history")
        holder = None
        pgid = None
        cleanup_group = False
        try:
            old = await manager._ensure_bridge("probe")
            pgid = old.bridge.process.pid
            children = await asyncio.to_thread(client_pids, command)
            assert len(children) == 1
            assert {os.getpgid(pid) for pid in children} == {pgid}
            holder = subprocess.Popen(
                [sys.executable, "-c", "import time; time.sleep(20)"],
                pass_fds=(old.bridge.master_fd,), start_new_session=True,
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
            old.bridge.process.kill()
            await asyncio.to_thread(old.bridge.process.wait, 3)
            assert await asyncio.to_thread(client_pids, command) == children
            cleanup_group = True

            def deny_group(pgid_arg, signum):
                if pgid_arg == pgid and signum != 0:
                    raise PermissionError(errno.EPERM, "fixture group signal denied")
                return killpg(pgid_arg, signum)

            with monkeypatch.context() as patch:
                patch.setattr(os, "killpg", deny_group)
                with pytest.raises(RuntimeError, match="guard"):
                    await manager._ensure_bridge("probe")
                assert manager.states["probe"] is old
                assert await asyncio.to_thread(client_pids, command) == children

            killpg(pgid, signal.SIGKILL)
            cleanup_group = False

            assert await asyncio.to_thread(eventually, lambda: not client_pids(command))
            replacement = await manager._ensure_bridge("probe")
            assert replacement is not old and old.bridge.process is None
            assert len(await asyncio.to_thread(client_pids, command)) == 1
        finally:
            if cleanup_group:
                try:
                    killpg(pgid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            if holder is not None:
                holder.kill()
                holder.wait(timeout=5)
            await manager.close()

    asyncio.run(scenario())


@pytest.mark.parametrize('returncode', [0, None])
def test_cleanup_does_not_signal_a_reused_guard_group(monkeypatch, tmp_path, returncode):
    bridge = TmuxControlBridge(ControlConfig('127.0.0.1', 0, 'probe', 'unused',
                                            history_dir=tmp_path, session_created=1))

    class Guard:
        pid = 424242

        def wait(self, timeout=None):
            return self.returncode

    bridge.process = Guard()
    bridge.process.returncode = returncode
    signals = []

    def killpg(pid, sig):
        assert pid == Guard.pid
        signals.append(sig)

    def guard_exited(guard):
        # An external wait may have reaped the child without updating Popen.
        raise ChildProcessError

    monkeypatch.setattr(os, 'killpg', killpg)
    monkeypatch.setattr(TmuxControlBridge, '_guard_exited', staticmethod(guard_exited), raising=False)
    observations = iter((True, None))
    monkeypatch.setattr(TmuxControlBridge, '_group_has_live_members',
                        staticmethod(lambda pgid: next(observations, None)))
    asyncio.run(bridge.stop())
    assert signals == [0, 0]
    assert bridge.process is not None


def test_guard_group_cleanup_signals_before_reaping_the_leader(monkeypatch, tmp_path):
    bridge = TmuxControlBridge(ControlConfig('127.0.0.1', 0, 'probe', 'unused',
                                            history_dir=tmp_path, session_created=1))
    events = []

    class Guard:
        pid = 424242
        returncode = None

        def wait(self, timeout=None):
            events.append('reap')
            self.returncode = 0
            return self.returncode

    def guard_exited(guard):
        assert guard.returncode is None
        return signal.SIGTERM in events

    def killpg(pid, sig):
        assert pid == Guard.pid
        events.append(sig)
        if sig == 0:
            raise ProcessLookupError

    bridge.process = Guard()
    monkeypatch.setattr(TmuxControlBridge, '_guard_exited', staticmethod(guard_exited), raising=False)
    monkeypatch.setattr(os, 'killpg', killpg)
    asyncio.run(bridge.stop())
    assert events == [signal.SIGTERM, signal.SIGKILL, 'reap', 0]
    assert bridge.process is None


@pytest.mark.skipif(sys.platform != 'darwin', reason='libSystem fallback is for macOS')
def test_guard_exit_observation_without_os_waitid(monkeypatch):
    monkeypatch.delattr(os, 'waitid', raising=False)
    with subprocess.Popen(
        [sys.executable, '-c', 'import sys; sys.stdin.read(); sys.exit(7)'],
        stdin=subprocess.PIPE,
    ) as guard:
        assert not TmuxControlBridge._guard_exited(guard)
        guard.stdin.close()
        assert eventually(lambda: TmuxControlBridge._guard_exited(guard))
        assert TmuxControlBridge._guard_exited(guard)
        assert guard.wait(timeout=1) == 7
        with pytest.raises(ChildProcessError):
            TmuxControlBridge._guard_exited(guard)
