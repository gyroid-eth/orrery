"""Film the Reader as a single continuous view."""
import base64
import io

from PIL import Image

from art_story import NOTES
from guide_scenes import open_machines
from notes_scene import AGENT, BOX, CARD, FILE, REPLY, SEND, Shots, click
from readme_scene import LIMITS, save_clip
from voice_scene import draw_pointer, read_full

PDF = ".conversation-pdf-region-surface"
IMAGE = ".conversation-preview-image"
MESH = ".conversation-preview canvas"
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


def review(page, scene, opening):
    shots = Shots()
    shots.append((opening, 800))
    surface = IMAGE if scene=="trail" else PDF
    focus = None
    def snap(hold, pos=None, pressed=False):
        image = photo(page)
        if pos:
            draw_pointer(image, *pos, pressed, 1.4)
        if focus:
            image = image.crop(focus)
        shots.append((image, hold))
    snap(1000)
    before = page.js(f"document.querySelector('{PDF} img')?.src")
    for count, ((x,y,r,b),note) in enumerate(NOTES[scene],1):
        start = point(page,surface,x/900,y/500)
        mouse(page,start,"mousePressed",True)
        snap(140,start,True)
        for i in range(1,6):
            pos = point(page,surface,(x+(r-x)*i/5)/900,(y+(b-y)*i/5)/500)
            mouse(page,pos,down=True)
            snap(100,pos,True)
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
        snap(180)
        for letter in note:
            page.input(BOX,letter)
            snap(110)
        snap(500,point(page,ADD))
        focus = None
        click(page,ADD)
        page.wait(f"!document.querySelector('{BOX}') && document.querySelector('{SEND}').dataset.pins==='{count}'")
        snap(650)
    if scene=="trail":
        return shots
    page.wait(f"document.querySelector('{SEND}:enabled')")
    # Follow the pointer to the common Send button without advancing the app.
    last = shots[-1][0]
    _,cy = point(page,CARD)
    shots.append((last.crop((w-width,cy-height/2,w,cy+height/2)),1200))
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


def shoot(page, dest, url, scene):
    try:
        open_machines(page, url, 320)
        click(page, AGENT)
        page.wait(f"document.querySelector('{FILE}')")
        opening = photo(page)
        read_full(page.js)
        click(page, FILE)
        if scene == "mesh":
            page.wait(f"document.querySelector('{MESH}')?.width")
            click(page, ".conversation-preview-add-mesh-note")
            page.wait("document.querySelector('.conversation-preview[data-image-edit]')")
            pos = point(page, MESH)
            mouse(page,pos,"mousePressed",True)
            mouse(page,pos,"mouseReleased")
            page.wait(f"document.activeElement===document.querySelector('{BOX}')")
            page.input(BOX,"縁を丸く")
            click(page,ADD)
        elif scene == "trail":
            click(page, ".conversation-preview-add-image-note")
            page.wait(f"document.querySelector('{IMAGE}')?.naturalWidth")
        else:
            click(page, ".conversation-preview-add-pdf-note")
            page.wait(f"document.querySelector('{PDF} img')?.naturalWidth")
        page.shot().save(dest / (scene+".jpg"), quality=95)
        if scene!="mesh":
            shots=review(page,scene,opening)
            save_clip(shots, dest / (scene+".gif"), (944,680), **LIMITS)
    except Exception as error:
        page.shot().save(dest / "check.jpg")
        raise RuntimeError(f"{scene}: {error}") from error
