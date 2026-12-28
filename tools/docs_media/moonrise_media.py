"""Moonrise presentation, running order and original silent time-lapse."""
import base64
import io
import struct
from functools import lru_cache
from math import sin, pi
from random import Random

import moonrise as m
from moonrise import cream, aqua, gold, ink, dot, line, text, poly, box


def timeline(final, language):
    if language == "ja":
        rows = ["19:00　北口集合", "19:30　月の観察", "21:00　解散"]
        heading, columns = "# 月の観望会", "| 時刻 | 予定 |"
    else:
        rows = ["19:00　North gate", "19:30　Moon viewing", "21:00　Finish"]
        heading, columns = "# Moon watch", "| Time | Plan |"
    body = " / ".join(rows)
    if final:
        body = columns + "\n|---|---|\n" + "\n".join("| " + row.replace("　"," | ") + " |" for row in rows)
    return heading + "\n\n" + body


def slide(final, language):
    m.start('#112949')
    text(50,48,"MOONRISE     /     02",24,aqua)
    text(850,48,"09.18",26,cream,anchor="rm")
    line([50,86,850,86],2,'#42748e')
    ja = language == "ja"
    text(450,145,"月の満ち欠け" if ja else "Phases of the Moon",48,cream,'meiryob','mm')
    labels = ('新月','上弦','満月','下弦') if ja else ('New','First quarter','Full','Last quarter')
    for i, label in enumerate(labels):
        x = 150 + i * 200
        if final and i == 2:
            box(x-91,207,182,252,gold,28)
        dot(x,305,70,'#526681')
        dot(x,305,67,cream if i else '#102035')
        if i in (1,3):
            angle = 90 if i == 1 else -90
            m.pen.pieslice(m.pts((x-67,238,x+67,372)),angle,angle+180,fill='#102035')
        text(x,412,label,28 if ja else 21,ink if final and i==2 else cream,'meiryob','mm')
    return m.im.copy()


@lru_cache(maxsize=1)
def sky():
    m.start(ink)
    rng = Random(221)
    for y in range(360):
        t=(y/360)**2
        line([0,y,900,y],1,tuple(int(a+(b-a)*t) for a,b in zip((10,18,57),(223,103,109))))
    for _ in range(155):
        dot(rng.randrange(900),rng.randrange(310),rng.choice([.8,1.3,2.2]),cream)
    for x,y in [(45,88),(406,53),(795,185),(571,236)]:
        m.star(x,y,12,aqua)
    return m.im.copy()


def moon_x(t):
    return 135+575*t


def rise(final, t):
    m.start(ink)
    m.im.paste(sky())
    x, y = moon_x(t), 292-185*t-32*sin(pi*t)
    r = 65
    dot(x,y,r+5,'#f6a47d')
    dot(x,y,r,cream)
    for a,b,k in [(-.36,-.5,.24),(.52,.24,.26),(-.6,.1,.11),(-.13,.52,.14),(.4,-.46,.1)]:
        dot(x+a*r,y+b*r,k*r,'#f4d7a9')
    poly([0,304,128,242,267,324,360,239,408,270,520,201,698,301,825,239,900,265,900,390,0,390],'#594473')
    poly([410,270,520,201,495,245,472,243,459,263],'#c1a8ca')
    poly([0,298,86,330,266,288,420,339,643,279,730,326,900,285,900,390,0,390],'#1f2a52')
    box(0,367,900,133,'#17355b')
    rng=Random(82)
    for _ in range(105):
        a,b=rng.randrange(900),rng.randrange(372,500)
        line([a,b,a+rng.randrange(6,68),b],2,'#395376')
    if final:
        for j in range(23):
            a=x+20*sin(j*3+t*50)
            b=371+j*6
            w=108-j*3+19*sin(5*j-t*30)
            line([a-w,b,a+w,b],4,cream if j%3 else gold)
    for x,h in [(15,190),(56,118),(97,75),(860,154),(816,102),(895,227)]:
        m.pine(x,464,h,'#081830')
    poly([0,453,100,439,234,500,0,500],'#081830')
    poly([900,438,818,436,705,500,900,500],'#081830')
    return m.im.resize((720,400))


def deck(final, language):
    stream = io.BytesIO()
    slide(final, language).save(stream, "PNG")
    picture = base64.b64encode(stream.getvalue()).decode()
    title = "月の満ち欠け" if language == "ja" else "Phases of the Moon"
    return (f'<!doctype html><title>{title}</title><style>body{{margin:0;background:#112949}}'
            'section{display:grid;height:100vh;align-items:center}img{width:100%}</style>'
            f'<section class="slide"><img alt="{title}" src="data:image/png;base64,{picture}"></section>')


def element(tag, body):
    """EBML element with a four-byte variable-length size."""
    return bytes.fromhex(tag) + struct.pack(">I", len(body) | 0x10000000) + body


def webm(pictures, hold, title):
    """One seekable WebM cluster. Lossy WebP contains VP8 keyframes."""
    pictures = list(pictures)
    width, height = pictures[0].size
    header = element("4282", b"webm") + element("4287", b"\x02") + element("4285", b"\x02")
    info = (element("2AD7B1", (1000000).to_bytes(3,"big")) + element("4489", struct.pack(">d",float(hold*len(pictures))))
            + element("4D80", title) + element("5741", title))
    video = element("B0", width.to_bytes(2,"big")) + element("BA", height.to_bytes(2,"big"))
    track = (element("D7", b"\x01") + element("73C5", b"\x01") + element("83", b"\x01")
             + element("86", b"V_VP8") + element("E0", video))
    blocks = [element("E7", b"\x00")]
    for i, picture in enumerate(pictures):
        stream = io.BytesIO()
        picture.save(stream, "WEBP", quality=91)
        data = stream.getvalue()
        if data[12:16] != b"VP8 ":
            raise ValueError("Expected a lossy VP8 frame from Pillow")
        frame = data[20:20+int.from_bytes(data[16:20],"little")]
        blocks.append(element("A3", struct.pack(">BhB",129,i*hold,128) + frame))
    segment = element("1549A966",info) + element("1654AE6B",element("AE",track)) + element("1F43B675",b"".join(blocks))
    return element("1A45DFA3",header) + element("18538067",segment)


@lru_cache(maxsize=2)
def movie(final):
    return webm((rise(final, i/39) for i in range(40)), 100, b"Moonrise")
