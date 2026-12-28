"""Go on with another model in the middle of a conversation, in the cockpit and on the phone."""

import json
import math
import time
from collections import Counter

from PIL import Image, ImageDraw

from guide_scenes import GUIDES, open_machines
from switch_story import NEW, STORIES
from voice_scene import Recorder, composer_view, read_full

LIMIT = 3_000_000
SAY = "(document.querySelector('.switch-line:not([hidden])')?.innerText||'')"


def shared_palette(pictures, colors):
    """One palette for the clip. A color counts by the root of its pixels: the dark page is large,
    and the few pixels of the amber controls and the white faces would turn gray."""
    counts = Counter()
    for image in pictures:
        counts.update({color: count for count, color in image.getcolors(image.width * image.height)})
    pixels = [color for color, count in counts.items() for _ in range(math.isqrt(count))]
    strip = Image.new("RGB", (len(pixels), 1))
    strip.putdata(pixels)
    return strip.quantize(colors=colors, method=Image.Quantize.MEDIANCUT, kmeans=1)


def save_clip(film, output, size, limit=LIMIT, pixels=None):
    """Write with Pillow alone. While the file is over a limit: fewer frames, then fewer colors, then a smaller picture."""
    output.parent.mkdir(parents=True, exist_ok=True)
    for step, colors, share in ((.1, 224, 1), (.14, 224, 1), (.2, 224, 1), (.2, 128, 1), (.2, 128, .85), (.2, 96, .85), (.2, 128, .75)):
        pictures = film.pictures(tuple(round(side * share) for side in size), step=step)
        if pixels and len(pictures) * math.prod(pictures[0][0].size) > pixels:
            continue
        palette = shared_palette([image for image, _ in pictures[:: max(1, len(pictures) // 24)]], colors)
        images = [image.quantize(palette=palette, dither=Image.Dither.NONE) for image, _ in pictures]
        images[0].save(output, save_all=True, append_images=images[1:], duration=[hold for _, hold in pictures],
                       disposal=1, loop=0, optimize=True)
        if output.stat().st_size <= limit:
            break
    else:
        raise RuntimeError(f"{output.name} stays over its limit. Make the clip shorter.")
    seconds = sum(hold for _, hold in pictures) / 1000
    print(f"{output.name} {output.stat().st_size / 1e6:.2f} MB, {seconds:.1f} s, {len(pictures)} frames, "
          f"step {step}, {colors} colors, {images[0].size}", flush=True)


class Film(Recorder):
    """A recording that can leave out a wait. The page is not touched; the guides say that the wait is shortened."""

    def __init__(self, camera):
        super().__init__(camera)
        self.cuts = []

    def begin(self, area):
        """Start, and frame this area once the page has been painted again. The first picture can be an old one."""
        self.start("png")
        self.drain(.2)
        for opacity in ("'.999'", "''"):
            count = len(self.frames)
            self.js(f"document.documentElement.style.opacity={opacity};0")
            for _ in range(30):
                self.drain(.1)
                if len(self.frames) > count:
                    break
        self.drain(.8)  # Pictures arrive late on a busy computer.
        self.look(area)

    def leave_out(self, wait):
        begin = time.monotonic()
        wait()
        self.cuts.append((begin, time.monotonic()))

    def stop(self):
        super().stop()
        for begin, end in reversed(self.cuts):
            move = lambda at: at if at <= begin else max(begin, at - (end - begin))
            self.frames = [(move(at), data) for at, data in self.frames]
            self.pointer = [(move(at), *rest) for at, *rest in self.pointer]
            self.shots = [(move(at), *rest) for at, *rest in self.shots]
            self.ended = move(self.ended)


class Touch(Film):
    """A finger's mark in place of the pointer."""

    def tap(self, selector):
        self.pointer.append((time.monotonic(), tuple(self.point(selector)), True))
        self.drain(.45)
        self.js(f"document.querySelector({json.dumps(selector)}).click()")
        self.pointer.append((time.monotonic(), self.pointer[-1][1], False))

    def mark(self, image, x, y, pressed, zoom):
        if pressed:
            ImageDraw.Draw(image, "RGBA").ellipse((x - 19, y - 19, x + 19, y + 19), fill=(242, 182, 90, 90),
                                                  outline=(242, 182, 90, 240), width=3)


def write(film, selector, text, size):
    film.js(f"document.querySelector({json.dumps(selector)}).focus()")
    for start in range(0, len(text), size):
        film.call("Input.insertText", text=text[start:start + size])
        film.drain(.11)


def says(film, selector, text, seconds=10):
    film.until(f"[...document.querySelectorAll({json.dumps(selector)})].some(row=>row.textContent.includes({json.dumps(text)}))", seconds)


def save_switch(camera, destination, url, language):
    story = STORIES[language]
    camera.scale = 2
    camera.resize(1280, 800)
    open_machines(camera, url, 330)
    camera.click("#roster [data-name=AmberCurie]")
    camera.wait("document.querySelectorAll('.conversation-text').length>1")
    read_full(camera.js)
    time.sleep(1.5)
    model = ".pane-model[data-switch]"
    _, _, edge, _ = camera.rect(".screen")
    # The Agents list, the heading and the whole model list. The clip ends on this view too, so that only the model differs.
    heading = (0, camera.rect(".pane-model")[1] - 32, 800)
    near, talk = composer_view(camera, 690), (0, composer_view(camera, edge)[1], edge)
    whole, film = (0, 0, 1280), Film(camera)
    film.start("png")
    film.drain(.4)
    film.look(whole)
    film.js("void fetch('/fixture-peer-mail',{method:'POST'}).then(()=>pollPeerSnapshot())")
    film.drain(.3)
    film.js("void fetch('/fixture-switch-answer',{method:'POST'})")
    says(film, ".conversation-text", "PatientFaraday")
    film.until("document.querySelector('.conversation-text table')")
    film.js("pollAgents()", wait=True)
    film.drain(.9)
    film.look(heading, .6)
    film.move(film.point(model), .7)
    film.drain(.5)
    film.click(model, .05)
    film.until("!document.querySelector('#spawnModelSheet').hidden&&document.querySelector('#providerTabs [data-family=codex]')")
    film.drain(.4)
    film.click("#providerTabs [data-family=codex]")
    film.until(f"document.querySelector('#modelChoices input[value=\"{NEW}\"]')")
    film.drain(.5)
    film.click(f"#modelChoices .model-choice:has(input[value=\"{NEW}\"])")
    film.until("!document.querySelector('#spawnSwitchUse').disabled")
    film.drain(.5)
    film.click("#spawnSwitchUse")
    film.until(f"{SAY}.includes('32 of 41')")
    film.look(near, .6)
    film.drain(1.9)
    write(film, "#promptInput", story["next"], 2 if language == "ja" else 3)
    film.drain(.4)
    film.click("#promptSend")
    film.until(f"{SAY}.includes('Switching to')")
    film.drain(.9)
    film.js("void pollAgents()")
    film.look(talk, .7)
    film.until(f"!{SAY}")
    film.drain(1.1)
    film.leave_out(lambda: says(film, ".conversation-text", story["reply"].split("\n")[0], 20))
    film.until(f"document.querySelector('.pane-model').textContent.includes('{NEW}')")
    film.drain(2)
    film.look(heading, .6)
    film.drain(2)
    film.stop()
    save_clip(film, destination / GUIDES / ("switch-model.gif" if language == "ja" else "switch-model.en.gif"), (1280, 800))


def save_switch_phone(camera, destination, url, language):
    story = STORIES[language]
    camera.open(url + "/", "document.documentElement?.dataset.demoSync==='ready'&&document.querySelector('.terminal-entry:not([disabled])')")
    camera.js("document.fonts.ready")
    camera.js("OrreryMobileTerminal.open('AmberCurie');0")
    camera.wait("document.querySelector('#conversation table')")
    camera.wait("document.querySelector('#terminal-text')")
    time.sleep(1.5)
    film = Touch(camera)
    film.start("png")
    film.drain(.4)
    film.look((0, 0, 390))
    film.drain(1.7)
    film.tap(".reader-summary")
    film.until("document.querySelector('.reader-detail-row[aria-label=Model] button')")
    film.drain(.6)
    film.tap(".reader-detail-row[aria-label=Model] button")
    film.until("document.querySelector('.spawn-provider-tab[aria-label=Codex]')")
    film.drain(.6)
    film.tap(".spawn-provider-tab[aria-label=Codex]")
    film.until(f"document.querySelector('.spawn-model-choice[title=\"{NEW}\"]')")
    film.drain(.4)
    film.tap(f".spawn-model-choice[title=\"{NEW}\"]")
    film.until("!document.querySelector('#spawn-switch-use').disabled")
    film.drain(.4)
    film.tap("#spawn-switch-use")
    film.until(f"{SAY}.includes('32 of 41')")
    film.drain(1.9)
    write(film, "#terminal-text", story["next"], 2 if language == "ja" else 3)
    film.drain(.3)
    film.tap("#terminal-review")
    film.until(f"{SAY}.includes('Switching to')")
    film.drain(1.6)
    # The line between the models comes first, then the reply below it.
    film.leave_out(lambda: (film.until(f"!{SAY}", 15), film.js("void OrreryMobileAgents.refresh()"),
                            film.until("document.querySelector('.conversation-switched')", 20)))
    film.drain(1.2)
    film.leave_out(lambda: says(film, "#conversation *", story["reply"].split("\n")[0], 20))
    film.js("void OrreryMobileAgents.refresh()")
    film.until(f"document.querySelector('.reader-summary').textContent.includes('{NEW}')")
    film.drain(3.4)
    film.stop()
    save_clip(film, destination / GUIDES / ("switch-model-phone.gif" if language == "ja" else "switch-model-phone.en.gif"), (390, 844))
