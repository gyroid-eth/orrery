"""Sample files and responses for the Moonrise review."""
import base64
import io
from math import cos, sin, tau
from aiohttp import web

import moonrise
import moonrise_media as media
from notes_story import Review

NAMES = dict(mesh="Lens-hood.obj", poster="Moonrise.pdf", kit="Field-kit.pdf", trail="Trail.png")
NAMES.update(deck="Phases.html",timeline="Schedule.md",movie="Moonrise.webm",bridge="Trail.png")
NAMES.update(word="Journal.docx",slides="Eclipse.pptx",sheet="Kit.xlsx")
AREAS = {
    "word": [((74,347,795,415), "チェック欄を追加")],
    "slides": [((342,203,561,410), "皆既食は赤銅色に")],
    "poster": [((609,104,760,254), "月を２倍に"), ((43,281,240,359), "札を赤に"), ((42,408,314,474), "ドームの下へ")],
    "trail": [((195,283,351,354), "太い赤線に"), ((367,216,492,299), "橋を描いて"), ((551,201,638,279), "休憩所の印を")],
    "kit": [((269,110,403,173), "照準器を追加"), ((535,83,671,234), "フードを赤に"), ((314,349,563,463), "三脚を広げて")],
}
ENGLISH = {
    "word": ("Add checkboxes",),
    "slides": ("Use copper red",),
    "poster": ("Double its size", "Red tag", "Below the dome"),
    "trail": ("Thick red line", "Add a bridge", "Mark a rest stop"),
    "kit": ("Add a finder", "Red hood", "Widen the legs"),
}
INTRO = {
    "ja": dict(poster="観望会のポスターです。", trail="北口からの道案内です。",
               kit="望遠鏡の組立図です。", mesh="フードの試作です。"),
    "en": dict(poster="Here’s the poster.", trail="Here’s the route from the north gate.",
               kit="Here’s the assembly drawing.", mesh="Here’s the lens hood."),
}
MESH_NOTE = {"ja": "フードを長く", "en": "Extend the hood"}
INTRO["ja"].update(deck="月の満ち欠けのスライドです。",timeline="当日の予定です。",
                   movie="観望会の予告です。",bridge="北口からの地図です。")
INTRO["en"].update(deck="Here’s the Moon phases slide.",timeline="Here’s the schedule.",
                   movie="Here’s the trailer.",bridge="Here’s the trail map.")
INTRO["ja"].update(word="観察カードです。",slides="皆既月食のスライドです。",sheet="機材の割り当てです。")
INTRO["en"].update(word="Here’s the journal.",slides="Here’s the eclipse slide.",sheet="Here’s the kit list.")
REQUESTS = {
    "sheet": ('!B2:B4"', "各班に双眼鏡を２台ずつ", "Two pairs per team"),
    "deck": ("Point ", "満月を黄色で強調", "Highlight the full Moon in gold"),
    "timeline": ("19:00", "時刻と予定を表に", "Make this a table"),
    "movie": ("Video frame at ", "水面に月の光を", "Reflect the Moon on the lake"),
    "bridge": ("Image area: pixels", "川に橋を", "Add a bridge"),
}


def request(scene, language):
    return REQUESTS[scene][1 if language=="ja" else 2]


def notes(scene, language):
    return [(area, label if language == "ja" else ENGLISH[scene][i])
            for i, (area, label) in enumerate(AREAS[scene])]


def kit_list(final, language):
    ja = language == "ja"
    labels = ("班","双眼鏡","三脚","星図") if ja else ("Team","Binoculars","Tripods","Charts")
    rows = [[[title,"","236661"] for title in labels]]
    for name,c in zip(("Orion","Luna","Vega"),("F59777","9EDDD8","BEBAEC")):
        rows.append([[name,"",c],["2" if final else "1"],["1"],["8"]])
    rows.append([["合計" if ja else "Total","","29495D"],["6" if final else "3","SUM(B2:B4)","29495D"],
                 ["3","SUM(C2:C4)","29495D"],["24","SUM(D2:D4)","29495D"]])
    # The English binoculars heading takes up the space of two columns.
    return dict(name="機材" if ja else "Kits",rows=rows if ja else [row[:2] for row in rows])


def hood(extended):
    """Hollow stepped telescope lens hood, with ribs around the collar."""
    obj = []
    profile = [(1.2,1.3), (1.2,1.2), (.91,-.25), (.79,-.37), (.79,-1.25), (.97,-1.25)]
    for i in range(5):
        y = -1.21 + i*.15
        profile.extend([(.97,y),(1.04,y+.03),(1.04,y+.09),(.97,y+.12)])
    profile.extend([(.97,-.4),(1.08,-.28),(1.3,1.17),(1.35,1.2),(1.35,1.3)])
    n = 72
    for r,z in profile:
        if extended and z > 0:
            z += 1.8
        for j in range(n):
            a = j*tau/n
            obj.append(f"v {r*cos(a)} {z} {r*sin(a)}")
    for i in range(len(profile)):
        for j in range(n):
            a,b = i*n, (i+1)%len(profile)*n
            k = (j+1)%n
            obj.append(f"f {a+j+1} {a+k+1} {b+k+1} {b+j+1}")
    return "\n".join(obj).encode()


def encoded(image, fmt):
    stream = io.BytesIO()
    image.save(stream, fmt, quality=96)
    return stream.getvalue()


class ArtReview(Review):
    def __init__(self, scene, language):
        self.name, self.scene, self.sent = NAMES[scene], scene, False
        self.language = language
        self.intro = INTRO[language][scene]
        self.reply = "3 件のコメントを反映しました。" if language == "ja" else "I applied all three suggestions."
        if scene == "mesh":
            self.reply = "フードを長くしました。" if language == "ja" else "I extended the hood."
        if scene in REQUESTS or scene in ("word","slides"):
            self.reply = "コメントを反映しました。" if language=="ja" else "I applied your suggestion."
        self.pending = None
        self.images = []
        self.uploads = []
        if scene in AREAS or scene == "bridge":
            for final in (False, True):
                if scene == "bridge":
                    moonrise.trail(final, language, bridge_only=True)
                else:
                    getattr(moonrise, scene)(final, language)
                self.images.append(moonrise.im.resize((1440,800)))

    def record(self, agent, after, event):
        result = super().record(agent, after, event)
        for row in result["events"]:
            for ref in row.get("references", []):
                ref["label"] = self.name
                if self.scene == "timeline":
                    ref["file"] = self.name
                if self.scene=="deck":
                    ref["format"]="html"
                    if row["id"]=="moon-1":
                        ref["label"]="Phases-v2.html"
                if self.name.endswith((".pdf",".pptx",".docx")):
                    ref["pdf_location"] = "1"*64
        return result

    def accept(self, text):
        body = text + "".join(self.uploads)
        if self.scene in REQUESTS:
            expected, marker = [request(self.scene,self.language)], REQUESTS[self.scene][0]
        elif self.scene == "mesh":
            expected, marker = [MESH_NOTE[self.language]], "Model XYZ ("
        else:
            expected = [label for _, label in notes(self.scene, self.language)]
            marker = "Image area: pixels" if self.scene == "trail" else "PDF area: physical page"
        if self.pending is not None or self.sent or body.count(marker) != len(expected) or not all(
            note in body for note in expected
        ):
            raise ValueError(body[:1200])
        self.pending = text

    def finish(self):
        if self.pending is None:
            raise ValueError(f"Missing submission for {self.name}")
        self.rows = []
        super().accept(self.pending)
        self.pending = None

    def preview(self):
        meta = dict(ok=True, label=self.name, document_path=self.name)
        if self.scene == "sheet":
            return dict(meta,kind="workbook",version=("b" if self.sent else "a")*64,
                        sheets=[kit_list(self.sent,self.language)])
        if self.scene == "mesh":
            return dict(meta, kind="mesh", format="obj", mesh_version=("b" if self.sent else "a")*64)
        if self.scene=="timeline":
            return dict(meta,kind="text",syntax="markdown",text=media.timeline(self.sent,self.language))
        if self.scene=="movie":
            return dict(meta,kind="video",mime="video/webm",media=("b" if self.sent else "a")*32,
                        video_version=("b" if self.sent else "a")*64)
        if self.scene in ("trail","bridge"):
            return dict(meta, kind="image", image_version=("b" if self.sent else "a")*64, **self.png())
        return dict(meta, kind="pdf", mime="application/pdf", media=("b" if self.sent else "a")*32, location="1"*64)

    def png(self):
        image = self.images[self.sent]
        return dict(mime="image/png", data=base64.b64encode(encoded(image,"PNG")).decode(),
                    width=image.width, height=image.height)

    async def respond(self, req):
        path = req.path.split("/")[-1]
        if path=="html-document":
            # HTML also checks its open file for changes. Publish a separate copy in the reply.
            final = (await req.json()).get("ref")=="b"*32 and self.sent
            return web.json_response(dict(ok=True,document_path="Phases-v2.html" if final else self.name,
                                          version=("b" if final else "a")*64,text=media.deck(final,self.language)))
        if path=="markdown-media" and self.scene=="movie":
            data=media.movie(req.query["media"]=="b"*32)
            headers={"Accept-Ranges":"bytes"}
            if "Range" in req.headers:
                start,end=req.http_range.start or 0,min(req.http_range.stop or len(data),len(data))
                headers["Content-Range"]=f"bytes {start}-{end-1}/{len(data)}"
                return web.Response(body=data[start:end],content_type="video/webm",status=206,headers=headers)
            return web.Response(body=data,content_type="video/webm",headers=headers)
        if path == "preview" and "mesh" in req.query:
            return web.Response(body=hood(self.sent))
        if path == "image-region":
            body = await req.json()
            if "box" not in body:
                return web.json_response(dict(ok=True))
            image = self.images[self.sent]
            pixels = [round(value * image.size[i%2] / 10000) for i,value in enumerate(body["box"])]
            crop = image.crop(pixels)
            return web.json_response(dict(ok=True, kind="image-crop", mime="image/png", pixels=pixels,
                                          data=base64.b64encode(encoded(crop,"PNG")).decode()))
        if path == "markdown-media":
            if self.sent and req.query.get("media") == "a"*32:
                return web.Response(status=409)
            return web.Response(body=encoded(self.images[self.sent],"PDF"),content_type="application/pdf")
        if path == "markdown-note":
            body = await req.json()
            version = ("b" if self.sent else "a")*64
            if "pdf_version" in body:
                return web.json_response(dict(ok=body["pdf_version"]==version))
            return web.json_response(dict(ok=True,kind="pdf-page",page=1,pages=1,
                                          pdf_version=version,lines=[],**self.png()))
        if path == "prompt-attachment":
            body = await req.json()
            raw = base64.b64decode(body["data"])
            if raw.startswith(b"\x89PNG"):
                self.uploads.append("")
                return web.json_response(dict(ok=True,path=f"./.orrery-input-images/{len(self.uploads):032x}.png"))
            self.uploads.append(raw.decode())
            return web.json_response(dict(ok=True,path="./.orrery-input-files/"+"c"*32+".txt"))
