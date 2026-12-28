"""The telescope guide, its stand and the moonrise film: sample files for the pen, 3D and video pictures."""

import base64
import os
import struct
from functools import lru_cache
from math import atan2, cos, pi, sin

from aiohttp import web
from PIL import Image, ImageDraw, ImageFont

from moonrise_media import webm
from notes_story import Review

STORIES = {
    "ja": dict(
        leaflet=("望遠鏡の手引き.pdf", "手引きの 1 頁目ができました。"),
        stand=("望遠鏡の台.stl", "望遠鏡を載せる台です。"),
        film=("月の出.webm", "観望会の予告の動画です。"),
        captions=((1, 2, "月がのぼります"), (4, 7.5, "ふちの山の影に注目")),
        clip="この字幕を 1 秒長く",
        note="角度は 30 度と書いて",
    ),
    "en": dict(
        leaflet=("Telescope-guide.pdf", "The first page of the guide is ready."),
        stand=("Telescope-stand.stl", "Here’s the telescope stand."),
        film=("Moonrise.webm", "Here’s the trailer for the star party."),
        captions=((1, 2, "The Moon is rising"), (4, 7.5, "Look for the shadows of the mountains")),
        clip="Keep this caption 1 second longer",
        note="Write the angle: 30 degrees",
    ),
}

GUIDE = {
    "ja": ("小さな望遠鏡の使い方", "はじめての人が、10 分で月を見つけるための手引きです。",
           "1. 組み立てる", "三脚を平らな所に開き、筒を台に載せて、ねじを軽く締めます。ねじは、筒が動かなくなる所で止めます。",
           "レンズ", "接眼部", "固定ねじ",
           "2. 月に向ける", "低い倍率の接眼レンズを付け、筒の先を月に向けます。視野に明るい光が入ったら、ゆっくり動かして中央に寄せます。"),
    "en": ("Using a small telescope", "Find the Moon in ten minutes, even on your first night.",
           "1. Set it up", "Open the tripod on level ground, rest the tube on the stand and turn the screw gently. "
           "Stop when the tube no longer moves.",
           "Lens", "Eyepiece", "Screw",
           "2. Point it at the Moon", "Start with the low-power eyepiece and aim the tube at the Moon. "
           "When bright light enters the view, move slowly until it sits in the center."),
}


LEFT, TOP, UNIT = 38, 70, .18  # Millimeters: the place of the drawing on the page, and one of its units.


def spot(x, y):
    """A point of the drawing, as fractions of the page."""
    return (LEFT + x * UNIT) / 148, (TOP + y * UNIT) / 210


def guide(language):
    """One A5 page. Chrome prints it, so the preview gets real text. The drawing stays put in both languages."""
    title, lead, first, setup, lens, eyepiece, screw, second, aim = GUIDE[language]
    return f"""<!doctype html><html lang="{language}"><meta charset="utf-8"><title>{title}</title><style>
@page{{size:148mm 210mm;margin:0}}
body{{font:10.5pt/1.7 "Noto Sans JP","Yu Gothic","Hiragino Sans",sans-serif;color:#222;margin:0;position:relative;height:209mm}}
section{{position:absolute;left:14mm;right:14mm}}h1{{font-size:20pt;line-height:1.3;margin:0 0 2mm}}p{{margin:0}}
h2{{font-size:13pt;margin:0 0 2mm;border-bottom:1px solid #bbb}}section h2:not(:first-child){{margin-top:5mm}}
svg{{position:absolute;left:{LEFT}mm;top:{TOP}mm;width:{600 * UNIT}mm}}</style>
<section style="top:12mm"><h1>{title}</h1><p>{lead}</p><h2>{first}</h2><p>{setup}</p></section>
<svg viewBox="0 0 600 260" font-size="19"><rect x="170" y="60" width="250" height="44" rx="8" fill="#dfe6ee"
 stroke="#345" stroke-width="3" transform="rotate(-14 300 82)"/>
<path d="M300 100L230 240M300 100L300 245M300 100L370 240" stroke="#345" stroke-width="6" fill="none"/>
<circle cx="300" cy="100" r="12" fill="#c8842c"/>
<text x="440" y="60">{lens}</text><text x="100" y="150">{eyepiece}</text><text x="345" y="125">{screw}</text></svg>
<section style="top:126mm"><h2>{second}</h2><p>{aim}</p></section></html>"""


def stand(length=70, width=40, plate=5, wall=32, hole=10, sides=64):
    """An L-shaped stand with one screw hole, in millimeters. One closed surface, so it can be cut anywhere."""
    faces, r, x, y = [], hole / 2, length / 2, width / 2
    u = x - plate  # The plate ends here and the wall begins.

    def quad(a, b, c, d):
        faces.extend([(a, b, c), (a, c, d)])

    def at(a, radius):
        # Rounded, so that the last corner of the ring is exactly the first one.
        return round(radius * cos(a), 5) + 0., round(radius * sin(a), 5) + 0.

    def edge(a):
        c, s = cos(a), sin(a)
        return at(a, min((u if c > 0 else x) / max(abs(c), 1e-9), y / max(abs(s), 1e-9)))

    angles = sorted({2 * pi * i / sides for i in range(sides)}
                    | {atan2(v, w) % (2 * pi) for w in (u, -x) for v in (y, -y)})
    for a, b in zip(angles, angles[1:] + [2 * pi]):
        p, q, i, j = edge(a), edge(b), at(a, r), at(b, r)
        quad((*i, plate), (*p, plate), (*q, plate), (*j, plate))
        quad((*i, 0), (*j, 0), (*q, 0), (*p, 0))
        quad((*i, 0), (*i, plate), (*j, plate), (*j, 0))
        if p[0] == q[0] == u:
            f, g = (x, p[1]), (x, q[1])
            quad((*p, plate), (*p, wall), (*q, wall), (*q, plate))
            quad((*f, 0), (*g, 0), (*g, wall), (*f, wall))
            quad((*p, wall), (*f, wall), (*g, wall), (*q, wall))
            quad((*p, 0), (*q, 0), (*g, 0), (*f, 0))
        else:
            quad((*p, 0), (*q, 0), (*q, plate), (*p, plate))
    for low, high in ((0, plate), (plate, wall)):
        quad((u, -y, low), (x, -y, low), (x, -y, high), (u, -y, high))
        quad((u, y, low), (u, y, high), (x, y, high), (x, y, low))
    return bytes(80) + struct.pack("<I", len(faces)) + b"".join(
        struct.pack("<12fH", 0, 0, 0, *a, *b, *c, 0) for a, b, c in faces)


@lru_cache(maxsize=2)
def film(language):
    """Eight seconds at 10 frames a second. The first caption is on screen for only one second."""
    fonts = os.environ.get("MOONRISE_FONTS", "/mnt/c/Windows/Fonts")
    font = ImageFont.truetype(f"{fonts}/meiryob.ttc", 34)

    def picture(t):
        image = Image.new("RGB", (720, 400), (14, 24, 46))
        pen, u = ImageDraw.Draw(image), min(1, t / 6)
        x, y = 140 + u * 420, 326 - sin(u * pi * .6) * 230
        pen.ellipse((x - 46, y - 46, x + 46, y + 46), fill=(244, 232, 190))
        pen.polygon([(0, 400), (0, 326), (260, 286), (480, 321), (720, 281), (720, 400)], fill=(8, 13, 24))
        for begin, end, words in STORIES[language]["captions"]:
            if begin <= t < end:
                pen.text((360, 362), words, font=font, fill="white", anchor="mm")
        return image

    return webm((picture(i / 10) for i in range(80)), 100, b"Moonrise")


class FeedbackReview(Review):
    def __init__(self, scene, language, folder):
        self.name, self.intro = STORIES[language][scene]
        self.reply = ""
        self.scene, self.sent, self.folder, self.language = scene, False, folder, language

    def record(self, agent, after, event):
        result = super().record(agent, after, event)
        # The preview offers its pin only for a file the record can find again.
        result.update(after="0" * 24 + ":1", file_pin_scope="a" * 64)
        for row in result["events"]:
            row["id"] = "1"
            for ref in row.get("references", []):
                ref.update(label=self.name, file_pin_key="b" * 64)
                if self.scene == "leaflet":
                    ref["pdf_location"] = "1" * 64
        return result

    def preview(self):
        meta = dict(ok=True, label=self.name, document_path=self.name)
        if self.scene == "stand":
            return dict(meta, kind="mesh", format="stl", mesh_version="a" * 64)
        if self.scene == "film":
            return dict(meta, kind="video", mime="video/webm", media="a" * 32, video_version="a" * 64)
        return dict(meta, kind="pdf", mime="application/pdf", media="a" * 32, location="1" * 64)

    async def respond(self, req):
        path = req.path.split("/")[-1]
        if path == "preview" and "mesh" in req.query:
            return web.Response(body=stand())
        if path == "markdown-media" and self.scene == "film":
            data, headers, status = film(self.language), {"Accept-Ranges": "bytes"}, 200
            if "Range" in req.headers:
                start, end, status = req.http_range.start or 0, min(req.http_range.stop or len(data), len(data)), 206
                headers["Content-Range"] = f"bytes {start}-{end - 1}/{len(data)}"
                data = data[start:end]
            return web.Response(body=data, content_type="video/webm", headers=headers, status=status)
        if path == "markdown-media":
            return web.FileResponse(self.folder / "guide.pdf", headers={"Content-Type": "application/pdf"})
        if path == "markdown-note":
            body = await req.json()
            if "pdf_version" in body:
                return web.json_response(dict(ok=body["pdf_version"] == "a" * 64))
            data = base64.b64encode((self.folder / "guide.pdf").read_bytes()).decode()
            return web.json_response(dict(ok=True, kind="pdf-source", data=data, pdf_version="a" * 64, location="1" * 64))
        return None
