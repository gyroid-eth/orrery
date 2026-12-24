"""A made-up conversation that goes on with another model, and the answers the two pages ask for. No agent runs."""

import asyncio
import time
from datetime import datetime, timezone

OLD, NEW = "claude-opus-5-5", "gpt-6.2-sol"
STORIES = {
    "ja": dict(
        ask="リリース候補の確認を、3 人で分けて進めて。",
        plan="ショートカット、画面、ビルドの 3 つに分けて頼みました。返事が届いたら表にまとめます。",
        table=("3 人の結果です。残りは 2 つです。\n\n| 確認 | 担当 | 結果 |\n| --- | --- | --- |\n"
               "| ショートカット | PatientFaraday | 24 件とも動く |\n| 画面 | NimbleTuring | 明暗とも問題なし |\n"
               "| ビルド | Vega | checksum 一致 |\n| スマホの画面 | まだ | |\n| リンク | まだ | |"),
        next="この表の続きを進めて。",
        reply=("残りの 2 つを頼みました。続きの表です。\n\n| 確認 | 担当 | 結果 |\n| --- | --- | --- |\n"
               "| スマホの画面 | PatientFaraday | 確認中 |\n| リンク | Vega | 確認中 |"),
    ),
    "en": dict(
        ask="Split the release checks between the three of you.",
        plan="I asked for the shortcuts, the screens and the build. I will put the answers in a table.",
        table=("Here are the results. Two checks are left.\n\n| Check | Agent | Result |\n| --- | --- | --- |\n"
               "| Shortcuts | PatientFaraday | All 24 work |\n| Screens | NimbleTuring | Fine in both themes |\n"
               "| Build | Vega | Checksums match |\n| Phone layout | Not yet | |\n| Links | Not yet | |"),
        next="Go on with this table.",
        reply=("I asked for the last two. The table goes on.\n\n| Check | Agent | Result |\n| --- | --- | --- |\n"
               "| Phone layout | PatientFaraday | Checking |\n| Links | Vega | Checking |"),
    ),
}


class Switch:
    """One agent's conversation: `answer` finishes the table, a switch ends the old part and the new model replies."""

    def __init__(self, language, rows, *, answered=False, opening=1.3, thinking=.9):
        self.story, self.rows, self.reply_at = STORIES[language], rows, None
        self.opening, self.thinking = opening, thinking
        begin = time.time() - 240
        self.old = [self.line("ask", "user", self.story["ask"], begin),
                    self.line("plan", "assistant", self.story["plan"], begin + 20, OLD)]
        self.new, self.starting = [], False
        for row in rows:
            row.update(act_state="work", model=OLD, model_id=OLD)
        if answered:
            self.answer()

    @staticmethod
    def line(id, role, text, at=None, model=None):
        stamp = datetime.fromtimestamp(at or time.time(), timezone.utc).isoformat().replace("+00:00", "Z")
        return dict(id=id, kind="text", role=role, text=text, ts=stamp, **({"model": model} if model else {}))

    def answer(self):
        self.old.append(self.line("table", "assistant", self.story["table"], model=OLD))
        for row in self.rows:
            row["act_state"] = "wait"

    def launch(self):
        return "new" if self.new else "old"

    def latest(self):
        """The conversation of the current launch. Like Telemetry's, it starts anew after a switch."""
        if self.reply_at and time.time() >= self.reply_at:
            self.reply_at = None
            self.new.append(self.line("reply", "assistant", self.story["reply"], model=NEW))
            for row in self.rows:
                row["act_state"] = "wait"
        return self.new or self.old

    def past(self):
        """What was said on the earlier model, a page of its own."""
        return [dict(event, id="past.1." + event["id"]) for event in self.old]

    async def read(self, agent, before, after):
        """The desktop's page: the newest events, those after a cursor, or the earlier conversation."""
        page = dict(ok=True, agent=agent, provider="codex" if self.new else "claude", mode="cursor")
        if before:
            return dict(page, events=self.past(), before=None, has_older=False)
        launch, _, seen = (after or ":0").partition(":")
        if self.starting:
            return dict(ok=False, error="history_unconfirmed", reason_code="launch_transition")
        for _ in range(6):
            if after and launch != self.launch():
                return dict(ok=False, error="history_changed")
            events = self.latest()
            if len(events) > int(seen):
                break
            await asyncio.sleep(.1)
        return dict(page, events=events[int(seen):], after=f"{self.launch()}:{len(events)}", has_older=bool(self.new) and not after,
                    before="past.1." if self.new and not after else None)

    def phone_page(self, agent, token):
        if self.starting:
            return dict(ok=False, error="history_unconfirmed")
        events = self.past() if token else self.latest()
        return dict(ok=True, agent=agent, provider="codex" if self.new else "claude", limited=False, tail_only=False,
                    events=events, older="a" * 32 if self.new and not token else None)

    async def change(self, value):
        if value.get("check_only"):
            await asyncio.sleep(.3)
            return dict(ok=True, result="checked", seen="demo", kept=32, total=41, changes=[])
        # The order of a real switch: the agent closes, the list shows the new model, then the new record begins.
        await asyncio.sleep(.5)
        self.starting = True
        for row in self.rows:
            row.update(model=NEW, model_id=NEW, model_raw=NEW, provider="openai", act_state="work")
            if "program" in row:
                row.update(program="codex-cli", harness_kind="codex", created=int(time.time()),
                           history_session_id="fixture-after-switch")
            if "harness" in row:
                row["harness"] = "codex"
        await asyncio.sleep(self.opening)
        self.starting = False
        self.new.append(self.line("next", "user", value.get("message") or self.story["next"]))
        self.reply_at = time.time() + self.thinking
        return dict(ok=True, changes=[])
