"""Capture the task guides from the real cockpit and number its screen map."""

from __future__ import annotations

import base64
import io
import json
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

from scenes import Gallery

GUIDES = Path("docs/images/guides")
VIEWPORT = (1320, 760)
PREFERENCES = """
localStorage.setItem('oc-first-flight-v1','{"seen":true,"open":false}');
localStorage.setItem('oc-full-tour-v1','{"seen":true,"open":false}');
localStorage.setItem('orrery.color-theme.v1','dark');
localStorage.setItem('oc-mini-mail-graph','1');
localStorage.setItem('oc-mini-graph-height','248');
localStorage.setItem('oc-term-default-view','terminal');
localStorage.setItem('oc-mini-view','telemetry');
localStorage.setItem('oc-mini-appearance-v1','{"nodeSize":100,"nameSize":11,"showRoles":true}');
"""

MACHINE_PREFS = PREFERENCES + """
localStorage.setItem('oc-term-default-view','reader');
localStorage.setItem('oc-peer-rail-open','{"inst-workstation-02":true,"inst-cluster-03":true}');
localStorage.setItem('oc-mini-graph-height','430');
localStorage.setItem('oc-mini-network-depth','3');
localStorage.setItem('oc-telemetry-netparams','{"MGAP":108,"MREPEL":0.017,"MCOHESION":0.22,"XLEN":1.75}');
localStorage.setItem('oc-mini-appearance-v1','{"nodeSize":100,"nameSize":11,"showRoles":true}');
"""


def open_machines(camera, url, graph_height=430, *, reader=True, machine_count=3, remote_count=6):
    """Load Planetarium with the Studio, Workstation and Cluster demo agents."""
    prefs = MACHINE_PREFS.replace("'430'", str(graph_height))
    if not reader:
        prefs = prefs.replace("'reader'", "'terminal'")
    camera.open(
        url + "/cockpit.html?demo=1&peer_preview=1",
        "typeof availableSessions !== 'undefined' && availableSessions.has('AmberCurie')",
        prefs,
    )
    camera.page.call("Emulation.setEmulatedMedia", features=[
        {"name": "prefers-reduced-motion", "value": "no-preference"},
    ])
    camera.js("""
      const printStyle=document.createElement('style');
      printStyle.textContent='@media print{.app{height:759px}}';
      document.head.append(printStyle);
      Promise.all([pollAgents(),pollGraph(),pollMail(),document.fonts.ready])
        .then(()=>pollPeerSnapshot())
    """)
    camera.js("""
      (async () => {
        if (window.OrreryRail?.ensureTelemetryCore) {
          await OrreryRail.ensureTelemetryCore();
        } else {
          for (const src of [
            '/telemetry/static/local_model_makers.js',
            '/telemetry/static/network_node.js',
            '/telemetry/static/network_core.js',
          ]) {
            if (document.querySelector('script[src="'+src+'"]')) continue;
            await new Promise(resolve => {
              const script = document.createElement('script');
              script.src = src;
              script.onload = resolve;
              script.onerror = resolve;
              document.head.append(script);
            });
          }
        }
        if (typeof renderCrewCounts === 'function') renderCrewCounts();
        return true;
      })()
    """)
    camera.wait("typeof OrreryNetworkCore?.summarizeAgentCounts==='function'", timeout=15)
    camera.js("renderCrewCounts()")
    camera.wait(f"window.OrreryPeerFixture?.visibleSnapshot?.()?.machines?.length==={machine_count}")
    camera.wait("document.querySelector('#roster [data-peer-remote=\"1\"]')")
    camera.wait("OC.miniView().mode==='telemetry' && "
                f"document.querySelectorAll('#orrery .peer-cloud-label').length==={machine_count}")
    # The machine group may start folded; open it for the shared still.
    camera.js("""
      (() => {
        for(const group of document.querySelectorAll('#roster [data-peer-machine-id]')){
          if(group.querySelector('[data-peer-machine-body]')?.hidden)
            group.querySelector('[data-peer-machine-toggle]').click();
        }
        return true;
      })()
    """)
    camera.wait(f"""
      [...document.querySelectorAll('#roster [data-peer-remote="1"]')]
        .filter(row=>row.offsetParent).length==={remote_count}
    """)
    # A peer Mail thread can be open in the right rail; close it so the Mini
    # Graph is visible in the still and in the clips.
    camera.js("""
      (() => {
        const drawer=document.querySelector('.maildrawer:not([hidden])');
        drawer?.querySelector('.drawer-head button')?.click();
        return true;
      })()
    """)
    try:
        camera.wait("document.querySelector('.maildrawer')?.hidden", timeout=3)
    except RuntimeError:
        pass
    camera.wait("!document.getElementById('orrery').hidden")
    camera.wait("document.getElementById('orrery').getBoundingClientRect().width>0")
    time.sleep(1.5)
    camera.js("""
      (() => {
        const style=document.createElement('style');
        style.textContent='.mail-hover-card,#mailSelectedRoute{visibility:hidden}#orreryTip{display:none!important}';
        document.head.append(style);
        return true;
      })()
    """)


def save_mini_graph_views(camera, gallery, url):
    open_machines(camera, url)
    camera.js("document.querySelector('.grid').style.setProperty('--mail-width','600px')")
    crop = union_crop(camera, ("#miniGraphViewport", "#gooAnchor"))
    view_names = {"telemetry": "Planetarium", "orrery": "Lineage", "network": "Focus"}
    choices = {"telemetry": "view-planetarium", "orrery": "view-lineage", "network": "view-focus"}

    def panel(mode, control):
        image = gallery.frame(crop=crop)
        margin = 42
        canvas = Image.new("RGB", (image.width, image.height + margin), "#101114")
        canvas.paste(image, (0, margin))
        draw = ImageDraw.Draw(canvas)
        draw.text((canvas.width / 2, margin / 2), view_names[mode], anchor="mm",
                  font=ImageFont.load_default(size=23), fill="#f0e4cf")
        x0, y0, x1, y1 = camera.rect(control)
        draw.rounded_rectangle((x0-crop[0]-2, y0-crop[1]+margin-2, x1-crop[0]+2, y1-crop[1]+margin+2),
                               radius=12, outline="#ffc571", width=2)
        return canvas

    mode = "telemetry"
    snapshots = {mode: panel(mode, "#gooAnchor")}
    frames = [(snapshots[mode], 1000)]
    for target in ("orrery", "network", "telemetry"):
        camera.click("#gooAnchor")
        camera.wait("document.querySelector('[data-goo=view]')?.tabIndex>=0")
        camera.click("[data-goo=view]")
        choice = f"[data-goo={choices[target]}]"
        camera.wait(f"document.querySelector('{choice}')?.tabIndex>=0")
        move_pointer(camera, choice)
        time.sleep(.45)
        frames.append((panel(mode, choice), 1000))
        camera.click(choice)
        camera.wait(f"OC.miniView().mode==='{target}'")
        camera.wait({
            "orrery": "document.querySelector('#orrery[data-lineage]')",
            "network": "document.querySelector('#orrery[data-peer-graph-mode=network]')",
            "telemetry": "document.querySelectorAll('#orrery .peer-cloud-label').length===3",
        }[target])
        time.sleep(1.5 if target == "telemetry" else .55)
        mode = target
        snapshots[mode] = panel(mode, "#gooAnchor")
        frames.append((snapshots[mode], 1000))
    gallery.gif(GUIDES / "mini-graph-views.gif", frames, colors=224, optimize=True)
    width, height = snapshots["telemetry"].size
    board = Image.new("RGB", (width * 3 + 24, height), "#101114")
    for index, mode in enumerate(("orrery", "network", "telemetry")):
        board.paste(snapshots[mode], (index * (width + 12), 0))
    board.save(gallery.root / GUIDES / "mini-graph-views.png")


def select_remote_reader(camera, name="Vega"):
    camera.js(f"""
      [...document.querySelectorAll('#roster [data-peer-remote="1"]')]
        .find(row=>row.innerText.includes({json.dumps(name)}))?.click()
    """)
    camera.wait(f"activeSession()?.startsWith({json.dumps(name + '@')})")
    camera.wait("document.querySelector('.conversation-event')")
    # Selecting a remote party opens its Mail thread; close it to keep the
    # Mini Graph in view.
    camera.js("""
      (() => {
        const drawer=document.querySelector('.maildrawer:not([hidden])');
        drawer?.querySelector('.drawer-head button')?.click();
        return true;
      })()
    """)
    try:
        camera.wait("document.querySelector('.maildrawer')?.hidden", timeout=3)
    except RuntimeError:
        pass
    camera.wait("!document.getElementById('orrery').hidden")
    if camera.js("document.querySelector('.screen').classList.contains('conversation-full')"):
        camera.click(".conversation-expand")
        camera.wait("!document.querySelector('.screen').classList.contains('conversation-full')")
    camera.page.call("Input.dispatchMouseEvent", type="mouseMoved", x=6, y=6)
    time.sleep(.45)




class GuideFrames:
    def __init__(self, camera):
        self.camera = camera
        self.use_screenshot = True

    def shot(self):
        page = self.camera.page
        if self.use_screenshot:
            try:
                shot = page.call("Page.captureScreenshot", timeout=3, format="png",
                                 fromSurface=True, captureBeyondViewport=False)
                image = Image.open(io.BytesIO(base64.b64decode(shot["data"]))).convert("RGB")
                if image.size == self.camera.size:
                    return image
            except TimeoutError:
                pass
            self.use_screenshot = False

        width, height = self.camera.size
        dpi = 96 * self.camera.scale
        pdf = page.call("Page.printToPDF", printBackground=True, paperWidth=width / dpi,
                        paperHeight=height / dpi, marginLeft=0, marginRight=0,
                        marginTop=0, marginBottom=0)
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "frame"
            source = output.with_suffix(".pdf")
            source.write_bytes(base64.b64decode(pdf["data"]))
            subprocess.run(
                ["pdftoppm", "-singlefile", "-r", str(dpi), "-png", source, output],
                check=True,
            )
            with Image.open(output.with_suffix(".png")) as image:
                return image.convert("RGB").crop((0, 0, width, height))


def crop_rect(camera, selector, *, padding=3, height=None):
    left, top, right, bottom = camera.rect(selector)
    if height is not None:
        bottom = min(bottom, top + height)
    viewport_width, viewport_height = (pixels // camera.scale for pixels in camera.size)
    return (
        max(0, round(left - padding)), max(0, round(top - padding)),
        min(viewport_width, round(right + padding)), min(viewport_height, round(bottom + padding)),
    )


def framed_crop(camera, selector, width, height, *, dy=0):
    """A fixed-size window around a control, keeping the cockpit context."""
    left, top, right, bottom = camera.rect(selector)
    x = max(0, min(camera.size[0] - width, round((left + right - width) / 2)))
    y = max(0, min(camera.size[1] - height, round((top + bottom - height) / 2 + dy)))
    return (x, y, x + width, y + height)


def save_map(camera, gallery, destination):
    camera.wait("(document.querySelector('.xterm-rows')?.innerText||'').trim().length>0", timeout=15)
    camera.click("#gooAnchor")
    camera.wait("document.querySelector('[data-goo=telemetry]')?.tabIndex>=0")
    time.sleep(.6)
    image = gallery.frame()
    pen = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=17)
    # In the same order as the legend in docs/cockpit-map.md.
    markers = [
        ("#newAgentBtn", .79, 1.22),
        ("#roster", .09, .16),
        ("#conversationToggle", .08, 1.02),
        (".promptbar", .04, .02),
        ("#orrery", .08, .15),
        ("#mail", .957, .025),
        (".topstat.crew", .94, 1.92),
        ("[data-goo=telemetry]", -.30, .40),
        ("#settingsBtn", .12, 1.04),
        ("#usageBtn", .93, 1.04),
        ("#gooAnchor", .50, .50),
        ("#rosterSelectBtn", .12, 1.04),
        ("#machineResourcesBtn", .50, 1.32),
    ]
    radius = 13
    for number, (selector, fx, fy) in enumerate(markers, 1):
        left, top, right, bottom = camera.rect(selector)
        x, y = left + (right - left) * fx, top + (bottom - top) * fy
        pen.ellipse((x-radius, y-radius, x+radius, y+radius), fill="#fff3d8",
                    outline="#d98a32", width=2)
        pen.text((x, y), str(number), font=font, anchor="mm", fill="#22222a")
    image.save(destination / GUIDES / "cockpit-map.png")
    camera.click("#gooAnchor")


def select_reader(camera):
    camera.click("#conversationToggle")
    camera.wait("document.querySelector('.conversation-file')")
    if not camera.js("document.querySelector('.screen').classList.contains('conversation-full')"):
        camera.click(".conversation-expand")
    camera.wait("document.querySelector('.screen').classList.contains('conversation-full')")
    # Let the rail transition settle before taking a discrete shot.
    time.sleep(.26)


def type_in_cuts(camera, gallery, selector, chunks, frames, area):
    for text, hold in chunks:
        camera.input(selector, text)
        frames.append((gallery.frame(crop=area), hold))


def save_start(camera, gallery):
    camera.click("#newAgentBtn")
    camera.wait("spawnOverlay.classList.contains('on') && spawnCatalog?.providers?.length>=5")
    camera.click("#spawnDirButton")
    camera.wait("!document.querySelector('#spawnDirUse').disabled")
    camera.click("#spawnDirUse")
    camera.wait("document.querySelector('#spawnDirSheet').hidden")

    launch = framed_crop(camera, "#spawnLauncher", 760, 420)
    frames = [(gallery.frame(crop=launch), 660)]
    type_in_cuts(camera, gallery, "#spawnTask",
                 [("Review the ", 240), ("task board", 1160)], frames, launch)
    camera.wait("!document.querySelector('#spawnSubmit').disabled")
    camera.click("#spawnSubmit")
    camera.wait("!spawnOverlay.classList.contains('on') || spawnStatus.classList.contains('error')")
    if camera.js("spawnOverlay.classList.contains('on')"):
        raise RuntimeError(camera.js("spawnStatus.textContent"))
    camera.js("pollAgents()")
    camera.wait("document.querySelector('#roster [data-agent=WarmLovelace]') && availableSessions.has('WarmLovelace')")
    new_agent = "#roster [data-agent=WarmLovelace]"
    camera.click(new_agent)
    camera.wait("activeSession()==='WarmLovelace'")
    time.sleep(.32)
    left, top, right, bottom = crop_rect(camera, new_agent, padding=10)
    frames.append((gallery.frame(crop=(left, max(56, top - 65), right, bottom)), 950))
    compose = crop_rect(camera, ".promptbar", padding=8)
    type_in_cuts(camera, gallery, "#promptInput",
                 [("What should we ", 260), ("work on next?", 1160)], frames, compose)
    camera.key("Enter")
    camera.wait("document.querySelector('#promptInput').value===''")
    camera.wait("""
      (() => {
        const pane = panes.get(activeId);
        if (!pane?.term) return false;
        const buffer = pane.term.buffer.active;
        return Array.from({length:buffer.length},(_,i)=>buffer.getLine(i).translateToString(true))
          .join(' ').trim().length > 0;
      })()
    """, timeout=15)
    select_reader(camera)
    frames.append((gallery.frame(crop=crop_rect(camera, ".screen", height=365)), 2600))
    color = "#101114"
    size = (760, 420)
    gallery.gif(GUIDES / "start-an-agent.gif", [
        (ImageOps.pad(image, size, color=color), duration) for image, duration in frames
    ])
    camera.js("conversationView.close();focusSession('AmberCurie');renderStage()")


def collect_screencast(page, seconds, crop, *, frame_step=.092):
    frames = []
    last_frame = float("-inf")
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        try:
            packet = json.loads(page.socket.recv(timeout=.25))
        except TimeoutError:
            continue
        if packet.get("method") != "Page.screencastFrame":
            continue
        event = packet["params"]
        page.socket.send(json.dumps({
            "id": next(page.sequence), "method": "Page.screencastFrameAck",
            "params": {"sessionId": event["sessionId"]},
        }))
        metadata = event["metadata"]
        timestamp = metadata["timestamp"]
        if timestamp - last_frame < frame_step:
            continue
        last_frame = timestamp
        image = Image.open(io.BytesIO(base64.b64decode(event["data"]))).convert("RGB")
        scale = image.width / metadata["deviceWidth"]
        frames.append((timestamp, image.crop(tuple(round(edge * scale) for edge in crop))))
    return frames


def capture_sequence(camera, area, seconds, action, *, frame_step=.042, min_frames=5):
    """Schedule actions, then collect each changed frame up to the sampling rate."""
    page = camera.page
    camera.js(action)
    page.call("Page.startScreencast", format="jpeg", quality=89,
              maxWidth=1600, maxHeight=1000, everyNthFrame=1)
    try:
        frames = collect_screencast(page, seconds, area, frame_step=frame_step)
    finally:
        page.call("Page.stopScreencast")
    if len(frames) < min_frames:
        raise RuntimeError("Chrome did not record the sequence")
    timed = [
        (image, round((after - before) * 100) * 10)
        for (before, image), (after, _) in zip(frames, frames[1:])
    ]
    timed.append((frames[-1][1], max(90, round(seconds * 1000) - sum(ms for _, ms in timed))))
    return timed


def save_read_mail(camera, gallery):
    camera.wait("activeSession()==='AmberCurie' && document.querySelector('.mail-request')")
    camera.page.call("Emulation.setEmulatedMedia", features=[
        {"name": "prefers-reduced-motion", "value": "no-preference"},
    ])
    left, top, right, _ = crop_rect(camera, "#mailRail")
    crop = left, top, right, min(top + 526, VIEWPORT[1])
    page = camera.page
    page.call("Page.startScreencast", format="jpeg", quality=86,
              maxWidth=1600, maxHeight=1000, everyNthFrame=1)
    try:
        camera.js("""
        (() => {
          setTimeout(async () => {
            await fetch('/fixture-guide-mail', {method:'POST'});
            await pollMail();
          }, 650);
          setTimeout(() => {
            const row = [...document.querySelectorAll('.mail-request')]
              .find(item => item.textContent.includes('Task board reviewed'));
            row?.click();
          }, 3600);
          return true;
        })()
        """)
        frames = collect_screencast(page, 5, crop)
    finally:
        page.call("Page.stopScreencast")
    if len(frames) < 10:
        raise RuntimeError("Mail screencast did not capture the arrival")
    camera.wait("document.querySelector('.drawer-body')?.innerText.includes('experiment notes')")
    pictures = [
        (image, min(1000, max(90, round((after-before) * 100) * 10)))
        for (before, image), (after, _) in zip(frames, frames[1:])
    ]
    pictures.append((frames[-1][1], 6800 - sum(duration for _, duration in pictures)))
    if pictures[-1][1] < 1300:
        raise RuntimeError("The Mail preview needs time to be read")
    gallery.gif(GUIDES / "read-mail.gif", pictures)


def save_machine_flow(camera, gallery, url):
    """Open the remote Terminal, type a line, then follow the reply in Reader."""
    open_machines(camera, url)
    size = (1280, 800)
    frames = [(gallery.frame(size), 1000)]
    select_remote_reader(camera)
    camera.js("conversationView.close()")
    terminal = ".remote-termhost.on .remote-terminal-output"
    camera.wait(f"document.querySelector('{terminal}')?.textContent.includes('Ready to verify')")
    frames.append((gallery.frame(size), 1000))
    camera.js(f"document.querySelector('{terminal}').focus()")
    message = "Verify checksums"
    for before, after in ((0, 6), (6, 12), (12, len(message))):
        prefix = message[:after]
        for char in message[before:after]:
            camera.page.call("Input.dispatchKeyEvent", type="keyDown", key=char)
        camera.wait(f"document.querySelector('{terminal}')?.textContent.includes({json.dumps(prefix)})")
        frames.append((gallery.frame(size), 700))
    camera.key("Enter")
    camera.wait(f"document.querySelector('{terminal}')?.textContent.includes('Report sent to Studio and Cluster')")
    frames.append((gallery.frame(size), 1600))
    camera.js("conversationView.open()")
    camera.wait("document.querySelector('.conversation-events')?.textContent.includes('The build checksums match')")
    frames.append((gallery.frame(size), 2300))
    gallery.gif(GUIDES / "multi-machine-open-send.gif", frames, colors=160, optimize=True)


def save_machine_mail(camera, gallery, url, language):
    """3: an inter-machine Mail arrival animates, then its body opens."""
    open_machines(camera, url, graph_height=330)
    camera.click("#roster [data-agent=AmberCurie]")
    camera.wait("activeSession()==='AmberCurie'")
    camera.wait("document.querySelector('.conversation-event')", timeout=12)
    time.sleep(.35)
    subject = "検証ログを送りました" if language == "ja" else "Verification log attached"
    body = "ビルド検証のログ" if language == "ja" else "verification log"
    frames = [(gallery.frame((1120, 680)), 1500)]
    area = (0, 0, 1120, 680)
    frames.extend(capture_sequence(camera, area, 5.4, """
      (() => {
        setTimeout(async () => {
          const response = await fetch('/fixture-peer-mail', {method:'POST'});
          if(response.ok) await pollPeerSnapshot();
        }, 160);
        setTimeout(() => {
          const list = document.getElementById('mail');
          list.scrollTop = list.scrollHeight;
        }, 4200);
        setTimeout(() => {
          const row = [...document.querySelectorAll('.mail-request')]
            .find(item => item.textContent.includes(SUBJECT));
          row?.click();
        }, 4900);
        return true;
      })()
    """.replace("SUBJECT", json.dumps(subject))))
    camera.wait(f"document.querySelector('.drawer-body')?.innerText.includes({json.dumps(body)})")
    frames.append((gallery.frame((1120, 680)), 1100))
    sender = ".drawer-body .drawer-route button[data-peer-remote]"
    move_pointer(camera, sender, click=True)
    camera.wait("activeSession()?.startsWith('Vega@')")
    frames.append((gallery.frame((1120, 680)), 1400))
    gallery.gif(GUIDES / "multi-machine-mail.gif", frames, colors=128, optimize=True)


def cut(gallery, name, frames, size):
    pictures = []
    for image, hold in frames:
        limit = tuple(min(target, round(source * 1.35)) for source, target in zip(image.size, size))
        fitted = ImageOps.contain(image, limit, method=Image.Resampling.LANCZOS)
        canvas = Image.new("RGB", size, "#101114")
        canvas.paste(fitted, ((size[0] - fitted.width) // 2, (size[1] - fitted.height) // 2))
        pictures.append((canvas, hold))
    gallery.gif(GUIDES / name, pictures)


def header_control_frame(camera, gallery, selector):
    area = union_crop(camera, (selector, ".topstat.crew", ".header-actions", "#usageBtn"))
    image = gallery.frame(crop=area)
    left, top, right, bottom = camera.rect(selector)
    pen = ImageDraw.Draw(image)
    pen.rounded_rectangle((left-area[0], top-area[1], right-area[0], bottom-area[1]),
                          radius=5, outline="#e5a75a", width=2)
    return image


def panel_frame(camera, gallery, selector, *, height=None):
    return gallery.frame(crop=crop_rect(camera, selector, padding=8, height=height))


def union_crop(camera, selectors):
    boxes = [crop_rect(camera, selector, padding=8) for selector in selectors]
    return min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)


def move_pointer(camera, selector, *, click=False):
    left, top, right, bottom = camera.rect(selector)
    point = {"x": (left + right) / 2, "y": (top + bottom) / 2}
    camera.page.call("Input.dispatchMouseEvent", type="mouseMoved", **point)
    if click:
        for event in ("mousePressed", "mouseReleased"):
            camera.page.call("Input.dispatchMouseEvent", type=event, button="left", clickCount=1, **point)


def save_first_flight(camera, gallery):
    camera.click("#settingsBtn")
    camera.wait("document.getElementById('settingsPopover').matches(':popover-open')")
    camera.click('.settings-rail-item[data-block="getting-started"]')
    camera.wait("document.querySelector('.flight-settings:not([hidden])')")
    camera.js("document.getElementById('firstFlightBtn').scrollIntoView({block:'center'})")
    menu = panel_frame(camera, gallery, ".flight-settings")
    camera.click("#firstFlightBtn")
    camera.wait("document.querySelector('.flight-guide[data-tour=first-flight]:not([hidden])')")
    panel = ".flight-guide[data-tour=first-flight] .flight-panel"
    frames = [(menu, 1800), (panel_frame(camera, gallery, panel, height=463), 2450)]
    camera.click(".flight-guide[data-tour=first-flight] [data-step=talk] .flight-line")
    camera.wait("OrreryTour.firstFlight.state.current.id==='talk'")
    frames.append((panel_frame(camera, gallery, panel, height=463), 2100))
    cut(gallery, "first-flight.gif", frames, (475, 479))
    camera.click(".flight-guide[data-tour=first-flight] .flight-close")

    camera.click("#settingsBtn")
    camera.click('.settings-rail-item[data-block="getting-started"]')
    camera.js("document.getElementById('helpMapBtn').scrollIntoView({block:'center'})")
    menu = panel_frame(camera, gallery, ".flight-settings")
    camera.click("#helpMapBtn")
    camera.wait("document.querySelector('.flight-map:not([hidden]) .flight-map-note[data-step=settings]').offsetWidth")
    time.sleep(.2)
    area = union_crop(camera, (
        "#settingsBtn",
        ".flight-map-note[data-step=settings]",
        ".flight-map-note[data-step=usage]",
    ))
    cut(gallery, "help-map.gif", [(menu, 1850), (gallery.frame(crop=area), 4250)], (650, 360))
    camera.click(".flight-map-close")


def save_usage(camera, gallery):
    activity = union_crop(camera, (".topstat.crew", "#needChip"))
    gallery.still(GUIDES / "agent-activity.png", crop=activity)
    header_control_frame(camera, gallery, "#usageBtn")
    controls = [".topstat.crew", "#usageBtn"]
    if camera.js("document.getElementById('machineResourcesBtn')?.hidden===false"):
        camera.wait("document.getElementById('machineResourcesBtn').dataset.reading==='normal'")
        controls.append("#machineResourcesBtn")
    left, _, right, bottom = union_crop(camera, controls)
    width, height = max(540, right - left), 334
    # Keep the usage rings and crew counts, but not the Mini Graph below them.
    strip = gallery.frame(crop=(left, 0, right, bottom))
    button = Image.new("RGB", (width, height), "#101114")
    button.paste(strip, ((width - strip.width) // 2, 10))
    camera.click("#usageBtn")
    camera.wait("document.getElementById('usagePopover').matches(':popover-open')")
    camera.wait("document.getElementById('usagePopover').innerText.includes('Usage left')")
    popup = panel_frame(camera, gallery, "#usagePopover")
    cut(gallery, "check-usage.gif", [(button, 1550), (popup, 4750)], (540, 334))
    camera.js("document.getElementById('usagePopover').hidePopover()")


def save_machine_resources(camera, gallery):
    camera.wait("document.getElementById('machineResourcesBtn')?.dataset.reading==='normal'")
    camera.click("#machineResourcesBtn")
    camera.wait("document.querySelector('#machineResourcesPopover:popover-open .machine-resources-browsers')")
    gallery.still(GUIDES / "machine-resources-popover.png",
                  crop=union_crop(camera, ("#machineResourcesBtn", "#machineResourcesPopover")))
    camera.js("document.getElementById('machineResourcesPopover').hidePopover()")


def save_settings(camera, gallery):
    camera.click("#settingsBtn")
    frames = []
    for selector, block, change, duration in (
        ("#colorThemePreference", "appearance", "this.value='light';this.dispatchEvent(new Event('change',{bubbles:true}));", 2300),
        ("#terminalFontSize", "text-size", "this.value='15';this.dispatchEvent(new Event('input',{bubbles:true}));", 2050),
    ):
        camera.click(f'.settings-rail-item[data-block="{block}"]')
        camera.wait(f'document.querySelector(\'section[data-settings-block="{block}"]:not([hidden])\')')
        camera.js(f"""(() => {{
          const control=document.querySelector({json.dumps(selector)});
          control.scrollIntoView({{block:'center'}});
          (function(){{{change}}}).call(control);
        }})()""")
        time.sleep(.17)
        area = camera.js(f"""(() => {{
          const row = document.querySelector({json.dumps(selector)}).closest('.settings-row')
            || document.querySelector({json.dumps(selector)}).closest('section');
          const b=row.getBoundingClientRect(), panel=document.querySelector('#settingsPopover').getBoundingClientRect();
          const height=206;
          const left=Math.max(0,panel.left);
          const right=Math.min(innerWidth,panel.right);
          const top=Math.max(0,Math.min(Math.min(b.top-70,panel.bottom-height),innerHeight-height));
          return [Math.round(left),Math.round(top),Math.round(right),Math.round(top+height)];
        }})()""")
        frames.append((gallery.frame(crop=area), duration))
    # The Mini view switch moved from Settings to the Mini graph panel.
    camera.js("document.getElementById('settingsPopover').hidePopover()")
    camera.click("#gooAnchor")
    camera.wait("document.querySelector('[data-goo=appearance]')?.tabIndex>=0")
    camera.click("[data-goo=appearance]")
    camera.wait("document.getElementById('miniGraphAppearance').matches(':popover-open')")
    camera.js("document.getElementById('miniViewNetwork').click()")
    time.sleep(.2)
    has_motion_controls = camera.js("document.getElementById('miniGraphAppearance').innerText.includes('Working ring speed')")
    view = camera.js("""(() => {
      const panel=document.getElementById('miniGraphAppearance').getBoundingClientRect();
      const width=535, height=206;
      const left=Math.max(0,Math.min(panel.left-8,innerWidth-width));
      const top=Math.max(0,Math.min(panel.top-8,innerHeight-height));
      return [Math.round(left),Math.round(top),Math.round(left+width),Math.round(top+height)];
    })()""")
    if has_motion_controls:
        view = crop_rect(camera, "#miniGraphAppearance", padding=8)
    frames.append((gallery.frame(crop=view), 2600))
    if has_motion_controls:
        camera.js("""[...document.querySelectorAll('#miniGraphAppearance label')]
          .find(label=>label.textContent.includes('Working ring speed'))
          ?.scrollIntoView({block:'end'})""")
        time.sleep(.25)
        frames.append((gallery.frame(crop=view), 2750))
    cut(gallery, "adjust-cockpit.gif", frames, (620, 520) if has_motion_controls else (535, 206))
    camera.js("OrreryRail.closeMiniAppearance()")
    camera.js("""const theme=document.getElementById('colorThemePreference');
      theme.value='dark';theme.dispatchEvent(new Event('change',{bubbles:true}))""")


def save_lineage_full_screen(camera, gallery):
    camera.js("OC.setMiniView('orrery')")
    camera.wait("document.querySelector('#orrery[data-lineage]')")
    header = gallery.frame(crop=crop_rect(camera, "#orrery", padding=4))
    camera.js("OrreryRail.openPlanetarium()")
    planet_agent = ".planet-agent[data-agent=BrightHopper]"
    camera.wait(f"document.querySelector('#planetariumOverlay.on {planet_agent}')")
    areas = camera.js("""(() => {
      const rects = [...document.querySelectorAll('.planet-agent')].map(n=>n.getBoundingClientRect());
      return [Math.max(0,Math.round(Math.min(...rects.map(r=>r.left))-12)),
        Math.max(0,Math.round(Math.min(...rects.map(r=>r.top))-12)),
        Math.min(innerWidth,Math.round(Math.max(...rects.map(r=>r.right))+12)),
        Math.min(innerHeight,Math.round(Math.max(...rects.map(r=>r.bottom))+12))];
    })()""")
    graph = gallery.frame(crop=areas)
    move_pointer(camera, planet_agent + " .orrery-hit", click=True)
    camera.wait("activeSession()==='BrightHopper' && !document.getElementById('planetariumOverlay').classList.contains('on')")
    target = panel_frame(camera, gallery, ".screen", height=184)
    cut(gallery, "planetarium.gif", [(header, 1100), (graph, 3650), (target, 2050)], (675, 303))
    camera.js("OC.setMiniView('telemetry')")
    camera.wait("document.querySelector('#orrery .telemetry-hit')")
    camera.click("#roster [data-agent=AmberCurie]")
    camera.wait("activeSession()==='AmberCurie'")


def save_mini_details(camera, gallery):
    target = "#orrery .mini-agent[data-agent=PatientFaraday] :is(.telemetry-hit,.orrery-hit)"
    rail = crop_rect(camera, "#mailRail", padding=0, height=530)
    frames = [(gallery.frame(crop=rail), 1250)]
    move_pointer(camera, target)
    camera.wait("!agentDetail.hidden && agentDetail.querySelector('[data-browser=temporary]')")
    frames.append((gallery.frame(crop=rail), 3500))
    move_pointer(camera, "#newAgentBtn")
    camera.wait("agentDetail.hidden")
    frames.append((gallery.frame(crop=rail), 1300))
    gallery.gif(GUIDES / "mini-graph-detail.gif", frames)

    move_pointer(camera, "#roster [data-agent=PatientFaraday]")
    camera.wait("!agentDetail.hidden && agentDetail.querySelector('[data-browser=temporary]')")
    gallery.still("docs/images/cockpit_roster_detail.png", crop=crop_rect(camera, "#agentDetail"))
    move_pointer(camera, "#newAgentBtn")
    camera.wait("agentDetail.hidden")

    # Planetarium draws the graph during a restart; Lineage labels the node's status.
    camera.js("OC.setMiniView('orrery')")
    camera.wait("document.querySelector('#orrery[data-lineage]')")
    graph = crop_rect(camera, "#orrery", padding=5)
    ready = gallery.frame(crop=graph)
    move_pointer(camera, target)
    camera.wait("!agentDetail.hidden && agentDetail.querySelector('[data-computer=off]')")
    camera.click("#agentDetail [data-computer=off]")
    camera.wait("document.querySelector('.agent-permission-confirm[open]')")
    prompt = panel_frame(camera, gallery, ".agent-permission-confirm")
    camera.js("permissionApply.click()")
    camera.wait("document.querySelector('#orrery')?.textContent.includes('Restarting')")
    pending = gallery.frame(crop=graph)
    camera.wait("!pendingAgentAction('PatientFaraday')")
    camera.js("pollAgents()")
    camera.wait("document.querySelector('#orrery .mini-agent[data-agent=PatientFaraday]') && currentAgentNamed('PatientFaraday').computer_use==='off'")
    restored = gallery.frame(crop=graph)
    cut(gallery, "mini-graph-restart.gif", [(ready, 1150), (prompt, 1600), (pending, 2350), (restored, 1750)], (560, 330))
    camera.js("OC.setMiniView('telemetry')")
    camera.wait("document.querySelector('#orrery .telemetry-hit')")


def motion_frames(camera, area, seconds, action, *, frame_step=.09):
    page = camera.page
    page.call("Page.startScreencast", format="jpeg", quality=86,
              maxWidth=1600, maxHeight=1000, everyNthFrame=1)
    try:
        camera.js(action)
        frames = collect_screencast(page, seconds, area)
    finally:
        page.call("Page.stopScreencast")
    if len(frames) < 5:
        raise RuntimeError("Chrome did not record the transition")
    sampled = [frames[0]]
    for frame in frames[1:]:
        if frame[0] - sampled[-1][0] >= frame_step:
            sampled.append(frame)
    if sampled[-1][0] != frames[-1][0]:
        sampled.append(frames[-1])
    frames = sampled
    return [
        (image, min(650, max(90, round((after-before)*100)*10)))
        for (before, image), (after, _) in zip(frames, frames[1:])
    ] + [(frames[-1][1], 260)]


def save_permission_switch(camera, gallery):
    name = "PatientFaraday"
    tile = f"#roster [data-agent={name}]"
    details = f"#orrery .mini-agent[data-agent={name}] :is(.telemetry-hit,.orrery-hit)"
    dialog = ".agent-permission-confirm[open]"
    controls = ("[data-computer=control]", "[data-browser=temporary]")

    def show_card():
        move_pointer(camera, "#newAgentBtn")
        move_pointer(camera, details)
        camera.wait("!agentDetail.hidden && agentDetail.querySelector('[data-browser=temporary]')")

    # Pin the agent so its real name row can be cropped from the same spot
    # before, during, and after each change in the activity order.
    camera.click(f"{tile} .pin-toggle")
    show_card()
    if not camera.js("agentDetail.querySelector('[data-computer=off][aria-pressed=true]')"):
        camera.click("#agentDetail [data-computer=off]")
        camera.click(".agent-permission-confirm [value=apply]")
        camera.wait("!pendingAgentAction('PatientFaraday') && currentAgentNamed('PatientFaraday').computer_use==='off'")
        show_card()
    rail_left, _, rail_right, _ = crop_rect(camera, "#mailRail", padding=0)
    _, graph_top, _, graph_bottom = crop_rect(camera, "#orrery", padding=1)
    _, _, _, card_bottom = crop_rect(camera, "#agentDetail", padding=4)
    rail = (rail_left, graph_top, rail_right, card_bottom)
    graph = (rail_left, graph_top, rail_right, graph_bottom)
    name_selector = f"{tile} .cname"
    roster = crop_rect(camera, name_selector, padding=6)
    viewport = (0, 0, *(pixels // camera.scale for pixels in camera.size))
    width = max(432, rail[2] - rail[0])
    height = rail[3] - rail[1] + roster[3] - roster[1] + 16

    def still():
        # Use the same browser surface and pixel coordinates as the motion.
        return capture_sequence(camera, viewport, .4, "true", min_frames=1)[-1][0]

    def rail_frame(image, name_crop, *, restarting=False):
        canvas = Image.new("RGB", (width, height), "#101114")
        title = image.crop(name_crop)
        panel = image.crop(graph if restarting else rail)
        canvas.paste(title, (12, 4))
        canvas.paste(panel, ((width - panel.width) // 2, roster[3] - roster[1] + 9))
        return canvas

    def confirmation_frame():
        image = still().crop(crop_rect(camera, dialog, padding=4))
        return ImageOps.pad(image, (width, height), color="#101114")

    frames = [(rail_frame(still(), roster), 1250)]
    for selector in controls:
        move_pointer(camera, "#agentDetail " + selector, click=True)
        camera.wait(f"document.querySelector('{dialog}') && permissionApply.textContent==='Restart'")
        frames.append((confirmation_frame(), 1500))
        name_crop = crop_rect(camera, name_selector, padding=6)
        moving = capture_sequence(camera, viewport, 2.15, """
          (() => {
            const name='PatientFaraday';
            const pending=()=>{
              const row=document.querySelector('#roster [data-agent='+name+']');
              return row?.querySelector('.cname.terminal-action-wave') &&
                row.querySelector('.agent-status')?.getAttribute('aria-label')?.includes('Restarting');
            };
            const obs=new MutationObserver(()=>{if(pending())window.docRestartShowsBoth=true;});
            window.docRestartShowsBoth=false;
            window.docRestartObserver=obs;
            obs.observe(document.querySelector('.app'),{subtree:true,childList:true,characterData:true});
            setTimeout(()=>permissionApply.click(),170);
            return true;
          })()
        """, frame_step=.041)
        # The modal is the previous shot. Continue at the first changing rail frame.
        frames.extend((rail_frame(image, name_crop, restarting=True), hold) for image, hold in moving[1:])
        if not camera.js("window.docRestartObserver.disconnect();window.docRestartShowsBoth"):
            raise RuntimeError("Restarting must be visible in Agents")
        camera.wait("!pendingAgentAction('PatientFaraday')")
        camera.js("pollAgents()")
        show_card()
        camera.wait(f"agentDetail.querySelector('{selector}[aria-pressed=true]') && "
                    f"currentAgentNamed('{name}').act_state==='work'")
        frames.append((rail_frame(still(), crop_rect(camera, name_selector, padding=6)), 1050))
    file = GUIDES / "permission-switch.gif"
    gallery.gif(file, frames, colors=128, optimize=True)
    output = gallery.root / file
    if shutil.which("gifsicle"):
        packed = output.with_suffix(".optimized.gif")
        subprocess.run(["gifsicle", "-O3", str(output), "-o", str(packed)], check=True)
        if packed.stat().st_size < output.stat().st_size:
            packed.replace(output)
        else:
            packed.unlink()
    with Image.open(output) as result:
        count = result.n_frames
    if count < 20 or output.stat().st_size > 1_500_000:
        raise RuntimeError(f"Permission GIF: {count} frames, {output.stat().st_size} bytes")
    print(f"Permission GIF: {count} frames, {output.stat().st_size} bytes", flush=True)
    camera.click(f"{tile} .pin-toggle")
    move_pointer(camera, "#newAgentBtn")


def save_select(camera, gallery):
    roster = crop_rect(camera, ".col.roster", padding=0, height=609)
    top = header_control_frame(camera, gallery, "#needChip")
    frames = [(top, 1050), (gallery.frame(crop=roster), 750)]
    camera.click("#rosterSelectBtn")
    camera.click("#roster [data-agent=WarmLovelace]")
    camera.click("#roster [data-agent=PatientFaraday]")
    camera.wait("document.getElementById('rosterBulkCount').textContent.includes('2 selected')")
    frames.append((gallery.frame(crop=roster), 1150))
    camera.click("#rosterBulkExit")
    camera.wait("document.getElementById('rosterBulkExit').textContent.includes('Confirm')")
    frames.append((gallery.frame(crop=roster), 800))
    frames.extend(motion_frames(camera, roster, 4.45, """
      (() => {
        window.docDustCount=0;
        window.docDustObserver=new MutationObserver(records=>{
          for(const record of records)for(const node of record.addedNodes){
            if(node.classList?.contains('exit-dust'))window.docDustCount+=1;
          }
        });
        docDustObserver.observe(document.body,{childList:true,subtree:true});
        window.docDustPoll=setInterval(()=>pollAgents(),240);
        setTimeout(()=>document.getElementById('rosterBulkExit').click(),380);
        return true;
      })()
    """))
    dust = camera.js("clearInterval(docDustPoll);docDustObserver.disconnect();docDustCount")
    camera.wait("!document.querySelector('#roster [data-agent=PatientFaraday],#roster [data-agent=WarmLovelace]')")
    if dust < 2:
        raise RuntimeError(f"Expected the actual exit dust effect, saw {dust} canvases")
    print("Exit dust canvases:", dust, flush=True)
    frames.append((gallery.frame(crop=roster), 1150))
    cut(gallery, "select-agents.gif", frames, (448, 555))


def save_multi_send(camera, destination, url):
    """5: select two local agents, address them with Message, and send one note."""
    (destination / GUIDES).mkdir(parents=True, exist_ok=True)
    camera.resize(900, 650)
    open_guides(camera, url)
    camera.js("""
      const style=document.createElement('style');
      style.textContent='#miniGraphViewport,#mailGraphDivider{display:none}';
      document.head.append(style)
    """)
    camera.js("conversationView.open('AmberCurie')")
    camera.wait("document.querySelector('.conversation-event')")
    camera.js("""
      const list=document.querySelector('.conversation-events');
      if(list)list.scrollTop=list.scrollHeight;
    """)
    gallery = Gallery(destination, GuideFrames(camera))
    frames = [(gallery.frame(), 900)]
    camera.click("#rosterSelectBtn")
    camera.wait("document.getElementById('rosterSelectBtn').getAttribute('aria-pressed')==='true'")
    frames.append((gallery.frame(), 600))
    camera.click("#roster [data-agent=AmberCurie]")
    camera.click("#roster [data-agent=PatientFaraday]")
    camera.wait("document.getElementById('rosterBulkCount').textContent.includes('2 selected')")
    frames.append((gallery.frame(), 600))
    camera.click("#rosterBulkMessage")
    camera.wait("promptRecipients.names.length===2 && activeSession()==='AmberCurie'")
    time.sleep(.3)
    frames.append((gallery.frame(), 600))
    camera.click(".prompt-visibility-trigger")
    camera.wait("!document.getElementById('promptVisibilityMenu').hidden")
    frames.append((gallery.frame(), 700))
    camera.click(".prompt-visibility-trigger")
    camera.input("#promptInput", "Review the release notes.")
    camera.wait("!document.getElementById('promptSend').disabled")
    frames.append((gallery.frame(), 700))
    camera.click("#promptSend")
    camera.wait("""
      document.querySelector('.conversation-broadcast')?.innerText.includes('Sent to 2 agents') ||
      document.getElementById('toast').innerText.includes('Sent to')
    """, timeout=12)
    time.sleep(.4)
    frames.append((gallery.frame(), 1200))
    camera.js("""
      fetch('/fixture-multi-working', {
        method:'POST', headers:{'Content-Type':'application/json'},
        body:JSON.stringify({names:['AmberCurie','PatientFaraday']}),
      }).then(()=>pollAgents())
    """)
    camera.wait("""
      ['AmberCurie','PatientFaraday'].every(
        name=>currentAgentNamed(name)?.act_state==='work')
    """, timeout=12)
    frames.append((gallery.frame(), 1500))
    total = sum(hold for _, hold in frames)
    frames.append((gallery.frame(), max(200, 7000 - total)))
    total = sum(hold for _, hold in frames)
    if not 6800 <= total <= 7200:
        raise RuntimeError(f"Multi-send clip is {total} ms")
    gallery.gif(GUIDES / "multi-send.gif", frames, colors=128, optimize=True)


def save_telemetry(camera, gallery):
    header = header_control_frame(camera, gallery, "#gooAnchor")
    camera.js("openNetwork()")
    camera.wait("networkFrame.contentDocument?.querySelector('#demo-card .go')", timeout=18)
    camera.js("""(async () => {
      const win=networkFrame.contentWindow, doc=networkFrame.contentDocument;
      doc.querySelector('#demo-card .go').click();
      doc.querySelector('#demo-strip')?.remove();
      doc.querySelector('#demo-ring')?.remove();
      const demo=win.AGENTSTACK_DEMO;
      demo.stories['docs-reel']=await (await fetch('/fixture-reel')).json();
      demo.useStory('docs-reel');
      const frozen=win.Date.now()+38000;
      win.Date.now=()=>frozen;
      win.setView('net');
      await win.netTick();
      win.openPanel('Bright-Curie');
    })()""")
    camera.wait("networkFrame.contentDocument?.querySelector('#term .tm-box')?.innerText.includes('OPEN IN COCKPIT')")
    areas = camera.js("""(() => {
      const iframe=networkFrame.getBoundingClientRect(), doc=networkFrame.contentDocument;
      const panel=doc.querySelector('#term .tm-box').getBoundingClientRect();
      const actions=doc.querySelector('#tm-exit-btn').getBoundingClientRect();
      const left=Math.round(iframe.left+panel.left), top=Math.round(iframe.top+panel.top);
      const right=Math.round(iframe.left+panel.right), actionStart=Math.round(iframe.left+actions.left-8);
      return [[left,top,left+570,Math.min(innerHeight,top+268)],
        [Math.max(0,actionStart),top,Math.min(innerWidth,right),top+83]];
    })()""")
    cut(gallery, "view-telemetry.gif", [
        (header, 1250), (gallery.frame(crop=areas[0]), 3200), (gallery.frame(crop=areas[1]), 2400)
    ], (680, 320))
    camera.click("#networkClose")


def open_guides(camera, url, *, machines=False):
    if machines:
        open_machines(camera, url, graph_height=300, reader=False)
    else:
        camera.open(url + "/cockpit.html?demo=1", """
          typeof availableSessions !== 'undefined' && availableSessions.has('AmberCurie')
        """, PREFERENCES)
        camera.js("""(() => {
          const printStyle=document.createElement('style');
          printStyle.textContent='@media print{.app{height:759px}}';
          document.head.append(printStyle);
          return Promise.all([pollAgents(),pollGraph(),pollMail(),document.fonts.ready]);
        })()""")
    camera.js("document.querySelector('.grid').style.setProperty('--mail-width','440px')")
    camera.wait("document.querySelector('#roster [data-agent=AmberCurie]')")
    camera.click("#roster [data-agent=AmberCurie]")
    camera.wait("""
      activeSession()==='AmberCurie' &&
      document.querySelectorAll('#orrery .mini-agent').length>=3 &&
      document.querySelector('.mail-request')
    """)


def save_need_you(camera, gallery):
    camera.wait("document.getElementById('needCount')?.textContent==='2'")
    frames = [(gallery.frame(), 1000)]
    camera.click("#needChip")
    camera.wait("document.getElementById('needChip').getAttribute('aria-pressed')==='true'")
    frames.append((gallery.frame(), 1000))
    camera.click("#roster [data-agent=PatientFaraday]")
    camera.wait("activeSession()==='PatientFaraday' && document.body.innerText.includes('Include the shortcuts?')")
    frames.append((gallery.frame(), 1300))
    camera.input("#promptInput", "1")
    frames.append((gallery.frame(), 900))
    camera.click("#promptSend")
    camera.wait("document.body.innerText.includes('Added the shortcuts')")
    camera.js("Promise.all([pollAgents(),pollPeerSnapshot()])")
    camera.wait("document.getElementById('needCount')?.textContent==='1'")
    frames.append((gallery.frame(), 1500))
    gallery.gif(GUIDES / "need-you.gif", frames, colors=160, optimize=True)


def save_steer(camera, gallery):
    message = "Review the mobile layout first."
    camera.wait("document.querySelector('.xterm-rows')?.textContent.includes('Reading the demo task board')")
    left, top, _, _ = crop_rect(camera, ".screen", padding=5)
    crop = (left, top, *camera.size)
    camera.input("#promptInput", message)
    camera.wait("!promptSendOptions.hidden && promptSendOptions.getAttribute('aria-disabled')==='false'")
    frames = [(gallery.frame(crop=crop), 950)]
    camera.click("#promptSendOptions")
    camera.wait("!promptSendMenu.hidden && !promptSendCurrent.disabled")
    camera.js("promptSendCurrent.focus()")
    gallery.still(GUIDES / "steer-current-turn.png",
                  crop=union_crop(camera, (".prompt-card", "#promptSendMenu")))
    frames.append((gallery.frame(crop=crop), 1850))
    camera.click("#promptSendCurrent")
    camera.wait("document.querySelector('#toast.on')?.textContent.includes('Terminal accepted for ')")
    camera.wait("""
      (() => {
        const buffer = panes.get(activeId)?.term?.buffer.active;
        return buffer && Array.from({length:buffer.length}, (_,i) =>
          buffer.getLine(i)?.translateToString(true)).some(line => line.includes('Review the mobile layout first.'));
      })()
    """)
    camera.js("""
      const term=panes.get(activeId).term;
      term.refresh(0,term.rows-1);
      new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))
    """)
    frames.append((gallery.frame(crop=crop), 2300))
    gallery.gif(GUIDES / "steer-current-turn.gif", frames)


def save_guide_parts(camera, destination, url, parts, *, machines=False):
    """Capture one guide clip in isolation (used to iterate on a single asset)."""
    (destination / GUIDES).mkdir(parents=True, exist_ok=True)
    open_guides(camera, url, machines=machines)
    gallery = Gallery(destination, GuideFrames(camera))
    for part in parts:
        if part == "map":
            save_map(camera, gallery, destination)
        elif part == "start":
            save_start(camera, gallery)
        elif part == "usage":
            save_usage(camera, gallery)
        elif part == "resources":
            save_machine_resources(camera, gallery)
        elif part == "settings":
            save_settings(camera, gallery)
        elif part == "select":
            save_select(camera, gallery)
        elif part == "multi-send":
            save_multi_send(camera, destination, url)
        elif part == "read-mail":
            save_read_mail(camera, gallery)
        elif part == "need-you":
            save_need_you(camera, gallery)
        elif part == "mini-details":
            save_mini_details(camera, gallery)
        elif part == "steer":
            save_steer(camera, gallery)
        else:
            raise RuntimeError(f"Unknown guide part: {part}")


def save_permission_guide(camera, destination, url):
    open_guides(camera, url, machines=True)
    save_permission_switch(camera, Gallery(destination, GuideFrames(camera)))


def _build_contact_sheet(tiles, output_path):
    """Arrange 6 labeled preview frames in a 3x2 grid PNG."""
    from PIL import ImageDraw
    cols, rows = 3, 2
    pad, label_h = 12, 26
    tw, th = tiles[0][1].size
    sheet = Image.new("RGB", (cols * tw + (cols + 1) * pad, rows * (th + label_h) + (rows + 1) * pad), "#181a1f")
    draw = ImageDraw.Draw(sheet)
    for idx, (label, img) in enumerate(tiles[: cols * rows]):
        c, r = idx % cols, idx // cols
        x = pad + c * (tw + pad)
        y = pad + r * (th + label_h + pad)
        draw.text((x + 4, y + 6), f"{idx + 1}. {label}", fill="#e6e8ee")
        sheet.paste(img, (x, y + label_h))
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    sheet.save(output_path)
    print(f"Contact sheet: {output_path} ({sheet.width}x{sheet.height})", flush=True)


def save_permission_any_harness(camera, gallery, contact_sheet=None):
    dialog = ".agent-permission-confirm[open]"
    viewport = (0, 0, *(pixels // camera.scale for pixels in camera.size))

    def snap():
        try:
            return capture_sequence(camera, viewport, .45, "true", min_frames=1)[-1][0]
        except RuntimeError:
            return gallery.frame().resize(viewport[2:], Image.Resampling.LANCZOS)

    # Wait until both Mac and Windows rows and the active terminal content render.
    camera.wait("""
      document.querySelector('#roster [data-agent=NimbleTuring]') &&
      document.querySelector('#roster [data-peer-party-key="v1:inst-windows-02:201"]') &&
      document.querySelector('#roster [data-peer-party-key="v1:inst-windows-02:202"]') &&
      (document.querySelector('.xterm-rows')?.textContent?.trim().length || 0) > 20
    """)

    # Switch to team grouping so every row displays its machine name (Mac / Windows) directly.
    camera.click("#rosterGrouping [data-roster-grouping]")
    camera.wait("""
      document.querySelector('#roster [data-agent=NimbleTuring] [data-peer-local-machine="Mac"]') &&
      document.querySelector('#roster [data-peer-party-key="v1:inst-windows-02:201"]')
    """)
    # Keep the native confirmation dialog centered inside the cropped frame (no clipping/duplication).
    camera.js("""
      (() => {
        const s = document.createElement('style');
        s.textContent = '.agent-permission-confirm{margin:auto auto auto 264px !important}';
        document.head.append(s);
        return true;
      })()
    """)

    roster_box = crop_rect(camera, ".col.roster", padding=0)

    def hover_row(selector, expected_harness):
        move_pointer(camera, "#newAgentBtn")
        move_pointer(camera, selector)
        camera.wait(f"!agentDetail.hidden && agentDetail.textContent.includes({expected_harness!r}) && agentDetail.querySelector('[data-browser=ego]')")

    # Measure crop box that cleanly includes roster (Mac + Windows tags), floating #agentDetail,
    # and the native confirmation dialog.
    hover_row("#roster [data-agent=NimbleTuring]", "Antigravity")
    card_box = crop_rect(camera, "#agentDetail", padding=12)
    crop_w = min(viewport[2], max(card_box[2] + 36, 700))
    crop_h = min(viewport[3], max(roster_box[3], card_box[3] + 72, 540))
    frame_box = (0, roster_box[1], crop_w, crop_h)

    def crop_view(img):
        return img.crop(frame_box)

    frames = []
    sheet_tiles = []

    steps = [
        # (row selector, display name, harness label, is_remote, button selector, expected active text, label prefix)
        ("#roster [data-agent=NimbleTuring]", "NimbleTuring", "Antigravity", False,
         "[data-computer=control]", "Control", "Mac · Antigravity"),
        ("#roster [data-peer-party-key=\"v1:inst-windows-02:201\"]", "Vega", "Hermes", True,
         "[data-browser=ego]", "ego lite", "Windows · Hermes"),
        ("#roster [data-peer-party-key=\"v1:inst-windows-02:202\"]", "Orion", "Codex CLI", True,
         "[data-browser=personal]", "My Browser", "Windows · Codex CLI"),
    ]

    for idx, (row_sel, name, harness, is_remote, btn_sel, target_label, prefix) in enumerate(steps):
        hover_row(row_sel, harness)
        before_img = crop_view(snap())
        frames.append((before_img, 1000 if idx == 0 else 800))

        # Click permission button -> native confirmation dialog opens naturally inside frame_box.
        move_pointer(camera, "#agentDetail " + btn_sel, click=True)
        camera.wait(f"document.querySelector('{dialog}') && permissionApply.textContent==='Restart'")
        dlg_img = crop_view(snap())
        frames.append((dlg_img, 950))
        if idx in (0, 1):
            sheet_tiles.append((f"{prefix} -> {target_label} (Confirm)", dlg_img))

        # Confirm Restart and capture live restarting transition.
        duration = 1.25 if not is_remote else 1.05
        moving = capture_sequence(camera, viewport, duration, "setTimeout(() => permissionApply.click(), 120); true", frame_step=.09)
        for image, hold in moving[1:]:
            frames.append((crop_view(image), hold))

        if not is_remote:
            camera.wait(f"!pendingAgentAction({name!r})")
            camera.js("pollAgents()")
        else:
            camera.wait("!permissionChangeBusy")
            camera.js("pollPeerSnapshot()")

        hover_row(row_sel, harness)
        camera.wait(f"agentDetail.querySelector('{btn_sel}[aria-pressed=true]')")
        after_img = crop_view(snap())
        frames.append((after_img, 1050))
        sheet_tiles.append((f"{prefix} ({target_label} active)", after_img))

    # Step 4: Live reasoning effort change on Windows · Codex CLI (medium -> xhigh, no restart).
    camera.wait("agentDetail.querySelector('.effort-range')")
    for step_val, hold_ms, commit in (("2", 420, False), ("3", 1350, True)):
        camera.js(f"""
          (() => {{
            const range = agentDetail.querySelector('.effort-range');
            range.value = {step_val!r};
            range.dispatchEvent(new Event('input', {{bubbles: true}}));
            if ({str(commit).lower()}) range.dispatchEvent(new Event('change', {{bubbles: true}}));
            return true;
          }})()
        """)
        if commit:
            camera.wait("agentDetail.querySelector('.effort-value')?.textContent?.trim()==='xhigh'")
            camera.wait("!effortBusy.has('Orion')")
        effort_img = crop_view(snap())
        frames.append((effort_img, hold_ms))
    sheet_tiles.append(("Windows · Codex CLI (Live effort: xhigh)", effort_img))

    file = GUIDES / "permission-switch-any-harness.gif"
    gallery.gif(file, frames, colors=128, optimize=True)
    output = gallery.root / file
    if shutil.which("gifsicle"):
        packed = output.with_suffix(".optimized.gif")
        subprocess.run(["gifsicle", "-O3", str(output), "-o", str(packed)], check=True)
        if packed.stat().st_size < output.stat().st_size:
            packed.replace(output)
        else:
            packed.unlink()
    total_ms = sum(h for _, h in frames)
    with Image.open(output) as result:
        count = result.n_frames
    print(f"Any-harness permission GIF: {count} frames, {total_ms / 1000:.2f}s, {output.stat().st_size} bytes", flush=True)
    if output.stat().st_size > 1_500_000:
        raise RuntimeError(f"Any-harness permission GIF too large: {output.stat().st_size} bytes")
    if contact_sheet is not None:
        _build_contact_sheet(sheet_tiles, contact_sheet)


def save_permission_any_harness_guide(camera, destination, url, contact_sheet=None):
    open_machines(camera, url, graph_height=260, reader=False, machine_count=2, remote_count=2)
    camera.js("document.querySelector('.grid').style.setProperty('--mail-width','300px')")
    camera.wait("document.querySelector('#roster [data-agent=AmberCurie]')")
    camera.click("#roster [data-agent=AmberCurie]")
    save_permission_any_harness(camera, Gallery(destination, GuideFrames(camera)), contact_sheet=contact_sheet)


def save_guides(camera, destination, url):
    (destination / GUIDES).mkdir(parents=True, exist_ok=True)
    open_guides(camera, url)
    gallery = Gallery(destination, GuideFrames(camera))
    save_map(camera, gallery, destination)
    save_start(camera, gallery)
    save_read_mail(camera, gallery)
    camera.js("document.querySelector('.maildrawer .drawer-head button').click()")
    save_first_flight(camera, gallery)
    save_usage(camera, gallery)
    if camera.js("document.getElementById('machineResourcesBtn')?.hidden===false"):
        save_machine_resources(camera, gallery)
    save_settings(camera, gallery)
    save_steer(camera, gallery)
    save_lineage_full_screen(camera, gallery)
    save_mini_details(camera, gallery)
    save_permission_switch(camera, gallery)
    save_select(camera, gallery)
    save_telemetry(camera, gallery)
