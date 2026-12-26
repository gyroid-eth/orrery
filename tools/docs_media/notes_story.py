"""The fictional star party invitation, its review and its revised copy."""

from datetime import datetime, timezone

NAME = "Moonrise.md"
STORIES = {
    "ja": ("月の観望会の案内です。", "3 件のコメントを反映しました。", "# 月の観望会", [
        ("集合", "午後 6 時", "19 時に変更", "午後 7 時"),
        ("場所", "正面入口", "北口に集合", "北口"),
        ("持ち物", "望遠鏡", "双眼鏡に変更", "双眼鏡"),
    ]),
    "en": ("Here’s the invitation.", "I applied all three suggestions.", "# Moon watch", [
        ("Time", "6 pm", "Start at 7 pm", "7 pm"),
        ("Meet at", "Main gate", "Use the north gate", "North gate"),
        ("Bring", "Telescope", "Switch to binoculars", "Binoculars"),
    ]),
}


class Review:
    def __init__(self, language):
        self.intro, self.reply, self.title, self.rows = STORIES[language]
        self.sent = False

    def accept(self, text):
        if self.sent or not all(old in text and note in text for _, old, note, _ in self.rows):
            raise ValueError(f"Expected all three notes once: {text}")
        self.message = text
        self.stamp = datetime.now(timezone.utc).isoformat()
        self.sent = True

    def record(self, agent, after, event):
        events = []
        for index, text in enumerate([self.intro, self.reply][:1 + self.sent]):
            if not after or (index and after == "draft"):
                if index:
                    events.append(event("review", "user", self.message))
                row = event(f"moon-{index}", "assistant", text)
                if index:
                    events[-1]["ts"] = row["ts"] = self.stamp
                row["references"] = [dict(id="ab"[index] * 32, label=NAME, kind="file")]
                events.append(row)
        return dict(ok=True, agent=agent, events=events, provider="claude", mode="cursor",
                    after="final" if self.sent else "draft", has_older=False)

    def preview(self):
        lines = [self.title] + [f"### {label}　 **{new if self.sent else old}**"
                               for label, old, _, new in self.rows]
        return dict(ok=True, kind="text", text="\n\n".join(lines), syntax="markdown", document_path=NAME)
