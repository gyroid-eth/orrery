"""Capture a review in the real Reader, with one frame per action."""

import json

from PIL import Image

from guide_scenes import open_machines
from notes_story import STORIES
from readme_scene import LIMITS, output, save_clip
from voice_scene import draw_pointer, read_full

AGENT = "#roster [data-name=AmberCurie]"
FILE = ".conversation-file"
EDIT = ".conversation-preview-edit-markdown"
TITLE = ".conversation-preview:not([hidden]) .conversation-preview-head"
CARD = ".pin-card"
REPLY = "[data-event-id=moon-1] .conversation-file"
DOC = ".conversation-preview-markdown"
BOX = ".conversation-pdf-region-editor:not([hidden]) textarea"
SEND = "#promptSend"


def click(page, selector):
    page.wait(f"document.querySelector('{selector}')?.offsetWidth")
    page.click(selector)


class Shots(list):
    def pictures(self, size, *, step):
        return [(image.resize(size), hold) for image, hold in self]


def frame(page, *, card=False, pressed=False, revised=False):
    """Two close-ups of one screenshot. Keep the file still while the review grows."""
    if not card:
        chip = REPLY if revised else FILE
        page.wait(f"""(()=>{{
            const el=document.querySelector('{chip}');
            el.scrollIntoView({{block:'center',behavior:'instant'}});
            const r=el.getBoundingClientRect();
            return el.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2))
                && !el.closest('article').getAnimations({{subtree:true}}).some(a=>a.playState==='running');
        }})()""")
    image = page.shot()
    left, top, _, _ = page.rect(TITLE)
    result = Image.new("RGB", (840, 320), "#0b0d10")
    result.paste(image.crop((left, top, left + 516, top + 320)))
    if card:
        x, y, right, bottom = page.rect(CARD)
        x = (x + right) / 2 - 160
        result.paste(image.crop((x, y - 12, x + 320, y + 208)), (520, 0))
        x, y, right, bottom = page.rect(SEND)
        if pressed:
            draw_pointer(image, (x + right) / 2, (y + bottom) / 2, True, 1)
        result.paste(image.crop((right - 290, bottom - 78, right + 30, bottom + 20)), (520, 222))
    else:
        x, y, _, bottom = page.rect(REPLY if revised else FILE)
        if not revised:
            draw_pointer(image, x + 12, (y + bottom) / 2, False, 1)
        result.paste(image.crop((x - 18, bottom - 108, x + 262, bottom + 52)), (540, 80))
    return result


def markdown(page, url, language):
    shots = Shots()
    open_machines(page, url, 320)
    click(page, AGENT)
    page.wait(f"document.querySelector('{FILE}')")
    read_full(page.js)
    click(page, FILE)
    click(page, EDIT)
    page.wait(f"document.querySelector('{DOC} strong')")
    shots.append((frame(page), 1200))
    rows = STORIES[language][-1]
    for count, (_, old, comment, _) in enumerate(rows, 1):
        page.js(f"""(()=>{{
            const word=[...document.querySelectorAll('{DOC} strong')]
                .find(el=>el.textContent==={json.dumps(old)});
            if(!word)throw Error('Missing passage: '+{json.dumps(old)});
            document.body.dispatchEvent(new PointerEvent('pointerdown',{{bubbles:true}}));
            const range=document.createRange();
            range.selectNodeContents(word);
            getSelection().removeAllRanges();
            getSelection().addRange(range);
            document.body.dispatchEvent(new PointerEvent('pointerup',{{bubbles:true}}));
        }})()""")
        page.wait(f"document.activeElement===document.querySelector('{BOX}')")
        page.input(BOX, comment)
        page.wait(f"document.querySelector('{SEND}')?.dataset.pins==='{count}'")
        if count == 1:
            shots.append((frame(page, card=True), 1400))
        page.key("Enter")
        page.wait(f"!document.querySelector('{BOX}')")
        shots.append((frame(page, card=True), 1600))
    page.wait(f"document.querySelector('{SEND}:enabled')")
    shots.append((frame(page, card=True, pressed=True), 600))
    click(page, SEND)
    page.wait(f"!document.querySelector('{SEND}').dataset.pins")
    for *_, new in rows:
        page.wait(f"document.querySelector('{DOC}')?.innerText.includes({json.dumps(new)})")
    page.wait(f"document.querySelector('{REPLY}')")
    shots.append((frame(page, revised=True), 2400))
    return shots


SCENES = {"md": markdown}


def capture(page, destination, url, language, scene):
    shots = Shots()
    for name in SCENES if scene == "all" else [scene]:
        try:
            shots.extend(SCENES[name](page, url, language))
        except Exception as error:
            raise RuntimeError(f"notes/{language}/{name}: {error}") from error
    save_clip(shots, output(destination, "file-notes", language), shots[0][0].size, **LIMITS)
