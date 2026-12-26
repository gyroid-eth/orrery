"""Film the Reader as a single continuous view."""
import base64
import io

from PIL import Image

from art_story import MESH_NOTE, notes
from guide_scenes import open_machines
from notes_scene import AGENT, BOX, CARD, FILE, REPLY, SEND, Shots, click
from readme_scene import LIMITS, output, save_clip
from voice_scene import draw_pointer, read_full

PDF = ".conversation-pdf-region-surface"
IMAGE = ".conversation-preview-image"
MESH = ".conversation-preview canvas"
PENCIL = {MESH: ".conversation-preview-add-mesh-note", IMAGE: ".conversation-preview-add-image-note",
          PDF: ".conversation-preview-add-pdf-note"}
ADD = ".conversation-pdf-region-editor:not([hidden]) .conversation-pdf-region-add"
WORKING = ".conversation-activity[data-state=work]:not([hidden])"


def point(page, selector, u=.5, v=.5):
    x,y,r,b = page.rect(selector)
    return x+(r-x)*u, y+(b-y)*v


def mouse(page, pos, event="mouseMoved", down=False):
    page.page.call("Input.dispatchMouseEvent", type=event, x=pos[0], y=pos[1],
                   button="left", buttons=int(down), clickCount=1)


def photo(page):
    page.js("new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(()=>done(true))))")
    data = page.page.call("Page.captureScreenshot",format="png",fromSurface=True)["data"]
    return Image.open(io.BytesIO(base64.b64decode(data))).convert("RGB")


def review(page, scene, opening, language):
    shots = Shots()
    if scene == "poster":
        shots.append((opening, 600))
    surface = IMAGE if scene=="trail" else PDF
    focus = None
    def snap(hold, pos=None, pressed=False):
        image = photo(page)
        if pos:
            draw_pointer(image, *pos, pressed, 1.4)
        if focus:
            image = image.crop(focus)
        shots.append((image, hold))
    snap(700)
    before = page.js(f"document.querySelector('{PDF} img')?.src")
    for count, ((x,y,r,b),note) in enumerate(notes(scene, language),1):
        start = point(page,surface,x/900,y/500)
        mouse(page,start,"mousePressed",True)
        snap(90,start,True)
        for i in range(1,6):
            pos = point(page,surface,(x+(r-x)*i/5)/900,(y+(b-y)*i/5)/500)
            mouse(page,pos,down=True)
            snap(70,pos,True)
        mouse(page,pos,"mouseReleased")
        page.wait(f"document.activeElement===document.querySelector('{BOX}')")
        # Keep the passage and its popover together in a single close-up.
        ex,ey = point(page,BOX)
        w,h = page.size
        width, height = w*.375, h*.375
        sx,sy,right,bottom = page.rect(surface)
        left = min(max((ex+(start[0]+pos[0])/2)/2-width/2,sx-10),right+10-width)
        top = min(max((ey+(start[1]+pos[1])/2)/2-height/2,sy),bottom-height)
        if scene == "poster":
            # Frame the moon clear of the heading. Keep the two labels in separate shots.
            if count == 1:
                width, height = w/3, h/3
                left, top = right + 10 - width, sy + (bottom-sy)*.085
            elif count == 2:
                top = sy
            else:
                top = bottom - height - (bottom-sy)*.05
        focus = (left,top,left+width,top+height)
        if scene == "trail":
            # Include both edges of the note box, even at the edge of the map.
            left = max(0, point(page, ADD)[0] - w*.47)
            top = max(0, (sy + bottom - h*.5)/2)
            focus = (left, top, left+w*.5, top+h*.5)
        snap(100)
        chunk = max(1, (len(note)+3)//4)
        for i in range(0,len(note),chunk):
            page.input(BOX,note[i:i+chunk])
            snap(90)
        snap(500,point(page,ADD))
        focus = None
        click(page,ADD)
        page.wait(f"!document.querySelector('{BOX}') && document.querySelector('{SEND}').dataset.pins==='{count}'")
        snap(450)
    if scene=="trail":
        return send_file(page, shots, surface)
    page.wait(f"document.querySelector('{SEND}:enabled')")
    # Follow the pointer to the common Send button without advancing the app.
    last = shots[-1][0]
    _,cy = point(page,CARD)
    shots.append((last.crop((w-width,cy-height/2,w,cy+height/2)),900))
    end = point(page,SEND)
    for index in range(1,7):
        t = index/7
        xy = [a+(b-a)*t for a,b in zip(pos,end)]
        image = last.copy()
        draw_pointer(image,*xy,False,1.4)
        shots.append((image,70))
    snap(450,point(page,SEND))
    snap(240,point(page,SEND),True)
    click(page,SEND)
    page.wait(f"!document.querySelector('{SEND}').dataset.pins")
    page.js("Promise.all([pollAgents(),pollPeerSnapshot()]).then(()=>true)")
    page.wait(f"document.querySelector('{WORKING}')?.offsetHeight")
    page.js(f"document.querySelector('{WORKING}').scrollIntoView({{block:'nearest',behavior:'instant'}})")
    page.wait("""![...document.querySelectorAll('.conversation-submission')].some(
        row=>row.getAnimations().some(a=>a.playState==='running'))""")
    # Keep the submitted notes and the Reader's Working indicator readable together.
    _, activity_bottom = point(page,WORKING,.5,1)
    focus = (w*.57, activity_bottom-h*.43+20, w, activity_bottom+20)
    snap(1500)
    focus = None
    page.js("fetch('/fixture-art-finish',{method:'POST'}).then(r=>r.json()).then(()=>pollAgents())")
    page.wait(f"document.querySelector('{PDF} img').src!=='{before}'")
    page.wait(f"document.querySelector('{REPLY}')?.closest('article').getAnimations({{subtree:true}}).length===0")
    page.wait("document.querySelector('.conversation-pdf-region-changed')")
    snap(2000)
    clear = point(page,surface,.45,.45)
    mouse(page,clear,"mousePressed",True)
    mouse(page,clear,"mouseReleased")
    page.wait("!document.querySelector('.conversation-pdf-region-changed,#toast.on') && getComputedStyle(document.querySelector('#toast')).opacity==='0'")
    snap(3500)
    return shots


def send_file(page, shots, surface):
    """Images and meshes stay on the old version until the reply's file is clicked."""
    page.wait(f"document.querySelector('{SEND}:enabled')")
    image = photo(page)
    draw_pointer(image,*point(page,SEND),True,1.4)
    shots.append((image,450))
    click(page,SEND)
    page.wait(f"!document.querySelector('{SEND}').dataset.pins")
    page.js("fetch('/fixture-art-finish',{method:'POST'}).then(r=>r.json()).then(()=>pollAgents())")
    page.wait(f"document.querySelector('{REPLY}')?.closest('article').getAnimations({{subtree:true}}).length===0")
    page.js(f"document.querySelector('{REPLY}').scrollIntoView({{block:'center',behavior:'instant'}})")
    image = photo(page)
    draw_pointer(image,*point(page,REPLY),True,1.4)
    shots.append((image,750))
    click(page,REPLY)
    prop = "naturalWidth" if surface == IMAGE else "width"
    page.wait(f"document.querySelector('{surface}')?.{prop}")
    page.wait("!document.querySelector('#toast.on')")
    # Opening a different file leaves note mode. Use the pencil to compare at the same scale.
    if not page.js("!!document.querySelector('.conversation-preview[data-image-edit]')"):
        click(page, PENCIL[surface])
    page.wait(f"document.querySelector('{surface}')?.closest('.conversation-preview[data-image-edit]') && document.querySelector('{surface}').offsetWidth > innerWidth*.45")
    shots.append((photo(page),1500))
    return shots


def mesh(page, language):
    page.wait(f"document.querySelector('{MESH}')?.width")
    click(page, PENCIL[MESH])
    page.wait("document.querySelector('.conversation-preview[data-image-edit]')")
    shots = Shots([(photo(page), 400)])
    pos = point(page, MESH)
    # Turn the part with a drag, then return to the initial view for comparison.
    mouse(page,pos,"mousePressed",True)
    for offset in (.025, .055, .085, .11, .085, .055, .025, .008):
        cursor = point(page, MESH, .5 + offset)
        mouse(page,cursor,down=True)
        image = photo(page)
        draw_pointer(image,*cursor,True,1.4)
        shots.append((image,90))
    mouse(page,cursor,"mouseReleased")
    mouse(page,pos,"mousePressed",True)
    mouse(page,pos,"mouseReleased")
    page.wait(f"document.activeElement===document.querySelector('{BOX}')")
    note = MESH_NOTE[language]
    for part in (note[:len(note)//2], note[len(note)//2:]):
        page.input(BOX,part)
        x,y = point(page,BOX)
        left = max(0,point(page,ADD)[0]-590)
        top = pos[1]-230
        shots.append((photo(page).crop((left,top,left+640,top+461)),450))
    click(page,ADD)
    page.wait(f"!document.querySelector('{BOX}') && document.querySelector('{SEND}').dataset.pins==='1'")
    shots.append((photo(page),650))
    return send_file(page, shots, MESH)


def shoot(page, url, scene, language):
    try:
        open_machines(page, url, 320)
        click(page, AGENT)
        page.wait(f"document.querySelector('{FILE}')")
        opening = photo(page)
        read_full(page.js)
        click(page, FILE)
        if scene == "mesh":
            return mesh(page,language)
        elif scene == "trail":
            click(page, PENCIL[IMAGE])
            page.wait(f"document.querySelector('{IMAGE}')?.naturalWidth")
        else:
            click(page, PENCIL[PDF])
            page.wait(f"document.querySelector('{PDF} img')?.naturalWidth")
        return review(page,scene,opening,language)
    except Exception as error:
        raise RuntimeError(f"{language}/{scene}: {error}") from error


CLIPS = {"file-feedback": ("poster","mesh"), "file-feedback-details": ("trail","mesh","poster")}


def plan(choice):
    if choice == "all":
        return CLIPS
    return {choice: CLIPS.get(choice, (choice,))}


def render(parts, dest, language, clips):
    for name, scenes in clips.items():
        film = Shots()
        for scene in scenes:
            frames = parts[scene]
            if name == "file-feedback-details" and scene == "poster":
                frames = frames[1:]
            film.extend(frames)
        # The three-file tour has more full-frame changes than the gallery clip.
        size = (704, 507) if name == "file-feedback-details" else (880, 634)
        target = output(dest, name, language)
        try:
            save_clip(film, target, size, **LIMITS)
        except Exception:
            target.unlink(missing_ok=True)
            raise
