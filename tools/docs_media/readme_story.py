"""Made-up words for the README clips, and the phone's record of them. No agent runs."""

import time
from datetime import datetime, timezone

ORIGIN = "f" * 32

STORIES = {
    "ja": dict(
        phone=dict(
            history=[("user", "リリース候補を確認して。"),
                     ("assistant", "ショートカットは 24 件とも動きます。画面は、明るい色と暗い色の両方を確かめました。"),
                     ("assistant", "文字が切れる所を 1 つ見つけて、直しました。")],
            stickers=[("AmberCurie", "この修正も、今の版に入れますか？", "3 つのアプリで試験が通りました。 Pick one: 今の版に入れる | 次の版にする", "gold")],
            choice="今の版に入れる",
            after="入れました。いま、スマホの画面を確かめています。",
            steer="タブレットの幅も見て",
            steered="わかりました。続けて、タブレットの幅も確かめます。"),
        pen=dict(
            history=[("user", "望遠鏡の手引きを作って。"), ("assistant", "1 頁目ができました。")],
            file="望遠鏡の手引き.pdf", note="角度は 30 度と書いて", stickers=[],
            steered="三脚の角度を書き足しました。"),
        queue=dict(
            history=[("user", "スマホの画面を確かめて。"), ("assistant", "5 つの画面を、順に見ています。")],
            stickers=[], queued="先に設定の画面を見て", steered="わかりました。先に設定の画面を見ます。"),
        call=dict(
            history=[("user", "リリース候補の確認を進めて。"),
                     ("assistant", "ショートカット、画面、ビルドの 3 つに分けて頼みました。"),
                     ("assistant", "3 つとも終わりました。\n\n- ショートカット: 24 件とも動く\n- 画面: 明暗とも問題なし\n- ビルド: checksum 一致"),
                     ("user", "説明書も新しい画面に合わせて。"),
                     ("assistant", "絵を 4 枚撮り直して、文を合わせました。"),
                     ("user", "リリースの準備は、あと何が残ってる？"),
                     ("assistant", "残りは 2 つです。リンクの確認と、スマホの画面です。")],
            turns=[("時間がかかるのはどっち？", "リンクの確認です。外のサイトの返事を 1 つずつ待つので、あと 10 分ほどかかります。", 9),
                   ("リンクは後でいいよ", "わかりました。スマホの画面から進めます。", 1.7)],
            pc=("スマホの画面はどうだった？", "問題ありませんでした。リンクの確認に戻ります。"),
            labels=("スマホで通話", "話しかけて割り込む", "PC の Converse")),
        desktop=dict(
            lang="ja", app="旅のメモ", title="週末のハイキング", line="湖で日の出を見てから、森の道へ。", night="夜", morning="翌朝",
            captions=[("別のアプリで作業中", "ORRERY の画面を見ていなくても"),
                      ("判断が要る時に、届く", "入力を止めずに、前面に出ます"),
                      ("1 回押すだけで返せる", "選択肢か OK を押すだけ。文でも返せます"),
                      ("席を外しても、消えずに待つ", "返すまで残ります"),
                      ("朝、まとめて片づける", "返した付箋だけが消えます")],
            first=dict(agent="AmberCurie", provider="anthropic", text="会場の地図も載せますか？", color="gold",
                       detail="案内のページは、ほぼできました。 Pick one: 載せる | 載せない"),
            later=[dict(agent="PatientFaraday", provider="openai", text="表紙は青でよいですか？", color="blue", detail="見本を 2 つ作って比べました。"),
                   dict(agent="AmberCurie", provider="anthropic", text="金曜の朝に公開しますか？", color="gold", detail="お知らせの文もできています。")]),
    ),
    "en": dict(
        phone=dict(
            history=[("user", "Check the release candidate."),
                     ("assistant", "All 24 shortcuts work. I checked the screens in light and dark."),
                     ("assistant", "One label was cut off. I fixed it.")],
            stickers=[("AmberCurie", "Put this fix in the release too?", "Tests passed on all three apps. Pick one: This release | Next release", "gold")],
            choice="This release",
            after="It is in. I am checking the phone layout now.",
            steer="Check the tablet width too",
            steered="Got it. I will check the tablet width as well."),
        pen=dict(
            history=[("user", "Write a guide to the telescope."), ("assistant", "The first page is ready.")],
            file="Telescope-guide.pdf", note="Write the angle: 30 degrees", stickers=[],
            steered="I added the tripod angle."),
        queue=dict(
            history=[("user", "Check the phone screens."), ("assistant", "I am going through the five screens in order.")],
            stickers=[], queued="Do the settings screen first", steered="OK. I will do the settings screen first."),
        call=dict(
            history=[("user", "Go on with the release candidate."),
                     ("assistant", "I split the checks in three: shortcuts, screens and the build."),
                     ("assistant", "All three are done.\n\n- Shortcuts: all 24 work\n- Screens: fine in light and dark\n- Build: checksums match"),
                     ("user", "Match the guide to the new screens."),
                     ("assistant", "I retook four pictures and updated the text."),
                     ("user", "What is left before the release?"),
                     ("assistant", "Two things: the link check and the phone layout.")],
            turns=[("Which one is slow?", "The link check. It waits for each site to answer, so it needs about ten more minutes.", 9),
                   ("Leave the links for later", "OK. I will do the phone layout first.", 1.7)],
            pc=("How did the phone layout go?", "No problems there. I am back on the links."),
            labels=("A call on the phone", "Speak to interrupt", "Converse on a computer")),
        desktop=dict(
            lang="en", app="Travel notes", title="Weekend hike", line="Sunrise by the lake, then the forest trail.", night="Night", morning="Next morning",
            captions=[("Working in another app", "ORRERY can be out of sight"),
                      ("A question comes to you", "In front, without taking your typing"),
                      ("Answer with one click", "Press a choice or OK, or write a reply"),
                      ("Away? Questions wait", "They stay until you reply"),
                      ("Clear them in the morning", "Only the answered one goes")],
            first=dict(agent="AmberCurie", provider="anthropic", text="Include a map of the venue?", color="gold",
                       detail="The event page is almost ready. Pick one: Include it | Leave it out"),
            later=[dict(agent="PatientFaraday", provider="openai", text="Use blue for the cover?", color="blue", detail="I compared two samples."),
                   dict(agent="AmberCurie", provider="anthropic", text="Publish on Friday morning?", color="gold", detail="The announcement is ready.")]),
    ),
}


class PhoneRecord:
    """AmberCurie's conversation on the phone. It takes each answer, message and spoken line, and replies after a moment."""

    def __init__(self, language, scene, row):
        self.story, self.row, self.call = STORIES[language][scene], row, scene == "call"
        begin = time.time() - 300
        self.events = [self.line(role, text, begin + 40 * n) for n, (role, text) in enumerate(self.story["history"])]
        if "file" in self.story:
            self.events[-1]["files"] = [dict(label=self.story["file"], kind="file", ref="b" * 32)]
        self.due, self.sent, self.revision = [], 0, 9
        self.stickers = [] if self.call else [
            dict(key=str(n + 1) * 32, revision=9 - n, created=int(time.time()) - 120 * (n + 1), name=name, question=question,
                 detail=detail, color=color, origin_instance=ORIGIN)
            for n, (name, question, detail, color) in enumerate(self.story["stickers"])]
        row.update(act_state="question" if self.stickers else "work" if scene == "queue" else "wait")

    @staticmethod
    def line(role, text, at=None):
        at = at or time.time()
        stamp = datetime.fromtimestamp(at, timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
        return dict(id=f"line-{at:.3f}", kind="text", role=role, text=text, ts=stamp)

    def take(self, text):
        """The terminal took a message. The spoken ones are answered in a call, the others during the same turn."""
        self.events.append(self.line("user", text))
        if self.call:
            reply = self.story["turns"][min(self.sent, len(self.story["turns"]) - 1)][1]
        else:
            reply = self.story["steered"]
        self.sent += 1
        self.due.append((time.time() + (.7 if self.call else 1.3), reply))

    def answer(self, body):
        row = next(row for row in self.stickers if row["key"] == body["key"])
        self.stickers.remove(row)
        self.revision += 1
        self.row["act_state"] = "work"
        self.events.append(self.line("user", f"[Sticker] {row['question']}\n\n{body['text']}"))
        self.due.append((time.time() + .6, self.story["after"]))

    def page(self, agent):
        for at, reply in [entry for entry in self.due if entry[0] <= time.time()]:
            self.due.remove((at, reply))
            self.events.append(self.line("assistant", reply))
        return dict(ok=True, agent=agent, provider=self.row["harness"], limited=False, tail_only=False, events=self.events, older=None)

    def counts(self):
        return dict(revision=self.revision, count=len(self.stickers), origin_instance=ORIGIN)

    def deck(self):
        return dict(self.counts(), items=self.stickers, before=None, writable=True)
