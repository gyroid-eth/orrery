import asyncio

import pytest

from test_mobile_session import LAUNCH, NAME, SCOPE, roster_row
from mobile_session import MobileSessions
from session_actions import SessionActions


@pytest.mark.parametrize("first", ["desktop", "phone"])
def test_desktop_and_phone_share_exclusion_and_progress(first):
    async def run():
        entered_exit = asyncio.Event()
        allow_exit = asyncio.Event()
        writes = []

        async def dashboard(path, payload=None, *, timeout):
            if path == "/api/agents":
                return {"agents":[roster_row(running=not allow_exit.is_set())]}
            writes.append((path, payload))
            assert path == "/api/exit"
            entered_exit.set()
            await allow_exit.wait()
            return {"ok":True}

        actions = SessionActions(dashboard)
        mobile = MobileSessions(actions, lambda: True)
        view = await mobile.request(dict(action="view", name=NAME), SCOPE)

        async def phone():
            return await mobile.request(dict(action="exit", ticket=view["ticket"]), SCOPE)

        async def desktop():
            return await actions.run(NAME, "exit", desktop_expected={"session_action_revision":LAUNCH})

        one, two = (desktop, phone) if first == "desktop" else (phone, desktop)
        task = asyncio.create_task(one())
        await asyncio.wait_for(entered_exit.wait(), 2)
        assert actions.progress()["active"] == {NAME:"exiting"}
        assert await mobile.request(dict(action="view", name=NAME), SCOPE) == {"ok":False,"error":"Exiting…"}
        competing = await two()
        assert competing["ok"] is False
        assert "already running" in competing["error"]
        assert writes == [("/api/exit", {"session":NAME, "expected_start":LAUNCH})]
        allow_exit.set()
        assert (await task)["ok"]
        assert actions.progress() == {"active":{}, "outcomes":{NAME:{"phase":"exiting","result":"exited"}}}
    asyncio.run(run())
