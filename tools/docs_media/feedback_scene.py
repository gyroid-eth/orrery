"""The pen, the 3D measurements and the video range in the real Reader."""
import base64
import json
import math
import time

from art_scene import MESH, PDF, PENCIL, mouse, point
from feedback_story import STORIES, guide, spot
from guide_scenes import GUIDES, open_machines
from notes_scene import AGENT, BOX, FILE, click
from readme_scene import LIMITS, PHONE, Finger, camera, open_phone, output, save_clip
from readme_story import STORIES as PHONE_STORIES
from switch_scene import Film, says
from voice_scene import read_full

ADD = ".conversation-pdf-region-editor:not([hidden]) .conversation-pdf-region-add"
LAYER = ".conversation-ink-layer.drawing"
VIEW = (1240, 960)
PANE = ".conversation-preview:not([hidden])"
IPHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1"
# Demo hides the small pictures of a note. Every file here is a sample, so the capture shows them.
SHOW = ("""(()=>{const s=document.createElement('style');s.textContent=
    'html[data-demo] :is(.pin-card,.sent-notes,.pin-preview,.pin-mini,.conversation-thumbnail) img{opacity:1!important;visibility:visible!important}';
    document.head.append(s)})()""")
SCREEN = {"pen": "leaflet", "mesh": "stand", "clip": "film"}


def print_guide(page, language, path):
    """Print the guide with Chrome's own fonts, so its text can be selected in the preview."""
    page.page.call("Page.setDocumentContent", html=guide(language),
                   frameId=page.page.call("Page.getFrameTree")["frameTree"]["frame"]["id"])
    page.js("document.fonts.ready.then(()=>true)")
    data = page.page.call("Page.printToPDF", preferCSSPageSize=True, printBackground=True)["data"]
    path.write_bytes(base64.b64decode(data))


def still(page, destination, name, language, crop=None):
    path = destination / GUIDES / (name + (".png" if language == "ja" else ".en.png"))
    path.parent.mkdir(parents=True, exist_ok=True)
    page.js("new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(()=>done(true))))")
    image = page.shot()
    if crop:
        image = image.crop([round(v * page.scale) for v in page.rect(crop)])
    image.quantize(256, dither=0).save(path, optimize=True)
    print(f"{path.name} {path.stat().st_size / 1e3:.0f} KB, {image.size}", flush=True)


def settled(page):
    page.wait("""(()=>{const w=document.querySelector('.conversation-ink:not([hidden]) .ink-wheel');
        return w&&!w.classList.contains('pw-glide')&&!w.getAnimations({subtree:true}).length})()""")


def press(page, selector):
    page.wait(f"document.querySelector({json.dumps(selector)})?.offsetWidth")
    where = point(page, selector)
    mouse(page, where)
    mouse(page, where, "mousePressed", True)
    mouse(page, where, "mouseReleased")


def take(page, tool):
    """Open the wheel, choose a tool, then press it again to fold the wheel."""
    settled(page)
    if page.js("document.querySelector('.ink-wheel').classList.contains('pw-shut')"):
        press(page, "[data-ink=bead]")
        settled(page)
    if page.js("document.querySelector('.ink-wheel .pw-tool[aria-pressed=true]').dataset.ink") != tool:
        press(page, f"[data-ink={tool}]")
        settled(page)
    press(page, f"[data-ink={tool}]")
    settled(page)


def draw(page, points):
    """Points are fractions of the page."""
    where = [point(page, LAYER, *p) for p in points]
    mouse(page, where[0], "mousePressed", True)
    for p in where[1:]:
        mouse(page, p, down=True)
    mouse(page, where[-1], "mouseReleased")


def angle(count=12):
    """An arc between the outer legs of the tripod."""
    return [spot(300 + 95 * math.sin(a), 100 + 95 * math.cos(a)) for a in (.46 - .92 * i / count for i in range(count + 1))]


def around(count=32):
    """Once around the tripod."""
    return [spot(300 + 118 * math.sin(a), 191 - 63 * math.cos(a)) for a in (2 * math.pi * i / count for i in range(count + 1))]


def sharp(page, view=VIEW):
    page.scale = 2
    page.resize(*view)


def open_file(page, url):
    open_machines(page, url, 320)
    click(page, AGENT)
    page.wait(f"document.querySelector('{FILE}')")
    read_full(page.js)
    click(page, FILE)


def fit(page, width, height):
    """Narrow the window until the file takes this width, so that its controls look large in the picture."""
    for window in range(1960, 900, -20):
        page.resize(window, height)
        page.js("new Promise(done=>setTimeout(()=>done(true),120))")
        left, _, right, _ = page.rect(PANE)
        if right - left <= width:
            return
    raise RuntimeError(f"The file stays wider than {width}")


def save_pen(page, destination, url, language):
    """The open wheel beside a drawn angle and a numbered comment."""
    sharp(page)
    open_file(page, url)
    click(page, PENCIL[PDF])
    page.wait(f"document.querySelector('{PDF} img')?.naturalWidth")
    page.wait("document.querySelector('.conversation-ink:not([hidden])')")
    # The drawing has to be in view, and the text above the wheel.
    page.page.call("Input.dispatchMouseEvent", type="mouseWheel", x=500, y=500, deltaX=0, deltaY=170)
    page.js("new Promise(done=>setTimeout(()=>done(true),400))")
    take(page, "Pen")
    draw(page, angle())
    take(page, "Loop")
    draw(page, around())
    page.wait(f"document.activeElement===document.querySelector('{BOX}')")
    page.input(BOX, STORIES[language]["note"])
    click(page, ADD)
    page.wait(f"!document.querySelector('{BOX}')")
    settled(page)
    press(page, "[data-ink=bead]")
    settled(page)
    page.js(SHOW)
    page.wait("!document.querySelector('#toast.on')&&[...document.querySelectorAll('.pin-preview img')].some(i=>i.naturalWidth)")
    mouse(page, point(page, ".conversation-thread", .5, .9))
    page.js("new Promise(done=>setTimeout(()=>done(true),500))")
    still(page, destination, "pen-wheel", language)


def save_mesh(page, destination, url, language):
    """The sizes and the hole, then the cut beside the whole part."""
    sharp(page, (1960, 760))
    open_file(page, url)
    page.wait(f"document.querySelector('{PANE}')?.offsetWidth")
    fit(page, 620, 760)
    page.wait(f"document.querySelector('{MESH}')?.width")
    page.wait("document.querySelector('.mesh-hole')")
    # Turn the wall to the back, so that it does not hide the hole.
    x, y = point(page, MESH, .3, .8)
    mouse(page, (x, y), "mousePressed", True)
    for step in range(1, 11):
        mouse(page, (x + 15 * step, y), down=True)
    mouse(page, (x + 150, y), "mouseReleased")
    press(page, ".mesh-hole")
    page.wait("document.querySelector('.conversation-preview polygon')")
    still(page, destination, "mesh-size", language, PANE)
    press(page, ".mesh-slice")
    cut = "document.querySelector('.mesh-section-view')?.getAttribute('aria-busy')==='false'"
    page.wait(cut)
    # Z, X, then Y: the cut runs through the hole.
    for axis in "XY":
        press(page, "[aria-label='Change section axis']")
        page.wait(f"document.querySelector('.mesh-level input').title.startsWith('{axis} =')&&{cut}")
    page.wait("!document.querySelector('.mesh-level').getAnimations().length")
    still(page, destination, "mesh-slice", language, PANE)


def save_clip_range(page, destination, url, language):
    """Drag over one caption, move its end by 0.1 second, repeat it, and comment on that part."""
    sharp(page, (1960, 860))
    open_file(page, url)
    page.wait(f"document.querySelector('{PANE}')?.offsetWidth")
    fit(page, 600, 860)
    video = ".conversation-preview video"
    page.wait(f"document.querySelector('{video}')?.readyState>=2&&document.querySelector('.conversation-video-range')?.offsetWidth")
    left, top, right, bottom = page.rect(PANE)
    size = 800, 2 * round(400 * (bottom - top) / (right - left))
    film = Film(page)
    film.drain(1)
    film.js("document.activeElement.blur()")
    film.begin((left, top, right - left))
    film.drain(.7)
    left, top, right, bottom = film.js("(()=>{const r=document.querySelector('.conversation-video-range').getBoundingClientRect();"
                                       "return [r.left,r.top,r.right,r.bottom]})()")
    spot = lambda t: (left + (right - left) * t / 8, (top + bottom) / 2)
    film.move(spot(1), .5)
    film.call("Input.dispatchMouseEvent", type="mousePressed", x=spot(1)[0], y=spot(1)[1], button="left", buttons=1, clickCount=1)
    film.move(spot(1.8), .9, drag=True)
    film.call("Input.dispatchMouseEvent", type="mouseReleased", x=spot(1.8)[0], y=spot(1.8)[1], button="left", clickCount=1)
    film.drain(.5)
    film.click(".conversation-video-end", .4)
    film.drain(.25)
    for _ in range(2):
        film.click(".conversation-video-next", .3)
        film.drain(.3)
    film.click(".conversation-video-loop", .4)
    film.drain(1.2)
    film.click(".conversation-video-comment", .4)
    film.until(f"document.activeElement===document.querySelector('{BOX}')")
    note, step = STORIES[language]["clip"], 2 if language == "ja" else 4
    for part in range(0, len(note), step):
        film.call("Input.insertText", text=note[part:part + step])
        film.drain(.1)
    film.drain(.4)
    film.click(ADD, .4)
    film.until(f"!document.querySelector('{BOX}')")
    film.drain(1.2)
    film.stop()
    save_clip(film, output(destination, "video-range", language), size, **LIMITS)


SCENES = {"pen": save_pen, "mesh": save_mesh, "clip": save_clip_range}


class Pen(Finger):
    """A finger that taps the wheel and draws on the page."""

    def tap(self, selector):
        self.until(f"document.querySelector({json.dumps(selector)})?.offsetWidth")
        super().tap(selector)

    def wheel(self):
        self.until("""(()=>{const w=document.querySelector('.conversation-ink:not([hidden]) .ink-wheel');
            return w&&!w.classList.contains('pw-glide')&&!w.getAnimations({subtree:true}).length})()""")

    def draw(self, points, pause=.03):
        left, top, width, height = self.js(
            f"(()=>{{const r=document.querySelector('{LAYER}').getBoundingClientRect();return [r.x,r.y,r.width,r.height]}})()")
        for i, (u, v) in enumerate(points):
            where = (left + u * width, top + v * height)
            self.pointer.append((time.monotonic(), where, True))
            self.call("Input.dispatchTouchEvent", type="touchMove" if i else "touchStart",
                      touchPoints=[dict(x=where[0], y=where[1], id=1)])
            self.drain(pause)
        self.call("Input.dispatchTouchEvent", type="touchEnd", touchPoints=[])
        self.pointer.append((time.monotonic(), where, False))


def save_phone_pen(cdp, destination, urls, language):
    """Mark a PDF on the phone, circle a part, and send it all with one tap."""
    story = PHONE_STORIES[language]["pen"]
    with camera(cdp, PHONE, phone=True) as page:
        page.page.call("Emulation.setUserAgentOverride", userAgent=IPHONE)
        open_phone(page, urls[1])
        page.js("OrreryMobileTerminal.open('AmberCurie',OrreryMobileIdentity.forName('AmberCurie'));0")
        page.wait("document.querySelector('.conversation-chip')?.offsetWidth&&document.querySelector('#terminal-text')")
        page.js(SHOW)
        film = Pen(page)
        film.drain(1.2)
        film.begin((0, 0, PHONE[0]))
        film.drain(.5)
        try:
            film.tap(".conversation-chip")
            film.leave_out(lambda: film.until("document.querySelector('.pdf-viewer-frame:not(:disabled)')?.offsetWidth"
                                              "&&document.querySelector('.is-pdf-preview')?.dataset.inkReady"
                                              "&&document.querySelector('.pdf-page.is-rendered canvas')", 15))
            film.leave_out(lambda: film.drain(.4))
            film.drain(.5)
            film.tap(".pdf-viewer-frame")
            film.wheel()
            film.drain(.4)  # The wheel is put at the edge of the page just after it appears.
            film.wheel()
            film.tap("[data-ink=bead]")
            film.wheel()
            film.drain(.6)
            film.tap("[data-ink=Pen]")
            film.wheel()
            film.draw(angle())
            film.drain(.3)
            film.tap("[data-ink=bead]")
            film.wheel()
            film.tap("[data-ink=Loop]")
            film.wheel()
            film.draw(around(22))
            film.until("document.activeElement?.classList.contains('doc-comment-input')")
            film.drain(.3)
            for part in range(0, len(story["note"]), 2 if language == "ja" else 4):
                film.call("Input.insertText", text=story["note"][part:part + (2 if language == "ja" else 4)])
                film.drain(.1)
            film.drain(.4)
            film.tap(".doc-comment-act.is-primary")
            film.drain(.3)
            film.tap(".conversation-preview-close")
            film.until("!document.querySelector('.conversation-preview')&&document.querySelector('#terminal-review:enabled')")
            film.drain(.9)
            film.tap("#terminal-review")
            film.until("document.querySelector('.reader-receipt.accepted')")
            film.drain(.9)
            film.js("void OrreryMobileConversation.refresh()")
            film.leave_out(lambda: says(film, "#conversation *", story["steered"][:8], 15))
            film.drain(1.6)
        except Exception:
            destination.mkdir(parents=True, exist_ok=True)
            page.shot().save(destination / "phone-check.png")
            raise
        film.stop()
        save_clip(film, output(destination, "pen-phone", language), PHONE, **LIMITS)
