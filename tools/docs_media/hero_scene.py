"""Capture the README team story using the real cockpit and a demo vault fixture."""

from __future__ import annotations

import json
import shutil
import subprocess
import time

from PIL import Image, ImageOps

from guide_scenes import (
    GUIDES, VIEWPORT, GuideFrames, capture_sequence, crop_rect,
    open_machines, select_remote_reader,
)
from scenes import Gallery

CANVAS = (1040, 595)


def save_machine_hero(camera, destination, url, language):
    """Frame the roster, local Terminal, remote Reader and three nebulae."""
    open_machines(camera, url)
    camera.js("""document.querySelector('.grid').style.setProperty('--mail-width','535px');
      document.querySelector('#miniGraphViewport').style.width='calc(100% - 70px)'""")
    select_remote_reader(camera)
    camera.js("window.heroPeer=activeSession();requestAttach('PatientFaraday',true)")
    camera.wait("paneIdForSession('PatientFaraday')")
    camera.js("""replaceSplitSessions(['PatientFaraday',heroPeer]);splitVisible=true;
      focusSplitSession(heroPeer);selectSplitPreset('wide');renderStage();conversationView.open()""")
    camera.wait("document.querySelectorAll('.split-cell').length===2 && document.querySelector('.conversation-event')")
    camera.js("document.querySelector('.conversation-expand:not([hidden])')?.click()")
    camera.wait("document.querySelector('.split-cell.conversation-full')")
    time.sleep(.8)
    gallery = Gallery(destination, GuideFrames(camera))
    file = GUIDES / ("cockpit-hero.png" if language == "ja" else "cockpit-hero.en.png")
    gallery.still(file, (1440, 900))
    print(f"Machine hero ({language}): {destination / file}", flush=True)


def open_hero(camera, url):
    open_machines(camera, url, graph_height=318, reader=False)
    camera.js("document.querySelector('.grid').style.setProperty('--mail-width','440px')")
    camera.click("#roster [data-agent=AmberCurie]")
    camera.wait("activeSession()==='AmberCurie' && document.querySelector('#orrery .mini-agent[data-agent=AmberCurie]')")


def send_and_show_team(camera, request):
    frames = capture_sequence(camera, (0, 0, *VIEWPORT), 4.25, """
      (() => {
        const input = document.querySelector('#promptInput');
        const letters = Array.from(REQUEST_TEXT);
        const interval = 1050 / letters.length;
        window.heroStarted = 0;
        letters.forEach((letter, index) => setTimeout(() => {
          input.focus({preventScroll:true});
          document.execCommand('insertText', false, letter);
        }, 330 + index * interval));
        setTimeout(() => document.querySelector('#promptSend').click(), 1610);
        [1950, 2390, 2810, 3230].forEach(delay => setTimeout(async () => {
          const team = await fetch('/fixture-team', {method:'POST'});
          if(!team.ok) return;
          window.heroStarted++;
          await Promise.all([pollAgents(), pollGraph(), pollPeerSnapshot()]);
        }, delay));
        return true;
      })()
    """.replace("REQUEST_TEXT", json.dumps(request)))
    camera.wait("""
      window.heroStarted===4 && document.querySelector('#promptInput').value==='' &&
      ['PatientFaraday','NimbleTuring','CalmGauss','SageNoether'].every(
        name=>document.querySelector('#roster [data-agent="'+name+'"]')
      )
    """)
    return frames


def record_team_mail(camera):
    # One fixed framing for the entire moving shot.
    area = crop_rect(camera, "#mailRail", padding=0, height=525)
    frames = capture_sequence(camera, area, 4.45, """
          (() => {
            const seen=new Set();
            const rail=document.querySelector('#mailRail');
            new MutationObserver(()=>{
              for(const subject of rail.querySelectorAll('.orrery-arrival-subject')){
                seen.add(subject.textContent.trim());
              }
              window.heroArrivalSubjects=[...seen];
            }).observe(rail,{childList:true,subtree:true});
            [370,960,1500,2110].forEach(delay=>setTimeout(async ()=>{
              const report=await fetch('/fixture-team-report',{method:'POST'});
              if(report.ok)await pollMail();
            },delay));
            return true;
          })()
    """)
    subjects = camera.js("window.heroArrivalSubjects||[]")
    if len(subjects) < 2:
        raise RuntimeError(f"The team clip needs two visible Mail arrivals: {subjects}")
    print("Mail arrival subjects:", subjects, flush=True)
    return frames


def save_team_hero(camera, destination, url, language):
    open_hero(camera, url)
    gallery = Gallery(destination, GuideFrames(camera))
    request = "今日のタスクを整理して" if language == "ja" else "Plan today's tasks"
    frames = send_and_show_team(camera, request)
    frames.extend(record_team_mail(camera))
    camera.js("conversationView.open()")
    camera.wait("document.querySelector('.conversation-events table tbody')?.children.length===4")
    if not camera.js("document.querySelector('.screen').classList.contains('conversation-full')"):
        camera.click(".conversation-expand")
    camera.wait("document.querySelector('.screen').classList.contains('conversation-full')")
    time.sleep(.3)
    area = crop_rect(camera, ".screen", height=510)
    frames.append((gallery.frame(crop=area), 2650))
    file = GUIDES / ("team-hero.gif" if language == "ja" else "team-hero.en.gif")
    if len(frames) > 81:
        # Retain each visible scene and its duration with fewer near-identical motion frames.
        motion, final = frames[:-1], frames[-1]
        frames = [
            (motion[i][0], sum(hold for _, hold in motion[i:i+2]))
            for i in range(0, len(motion), 2)
        ] + [final]
    for canvas in (CANVAS, (940, 535), (860, 492)):
        fitted = [
            (ImageOps.pad(image, canvas, method=Image.Resampling.LANCZOS, color="#101114"), hold)
            for image, hold in frames
        ]
        gallery.gif(file, fitted, colors=128, optimize=True)
        output = destination / file
        if output.stat().st_size > 3_000_000 and shutil.which("gifsicle"):
            packed = output.with_suffix(".optimized.gif")
            subprocess.run(
                ["gifsicle", "-O3", str(output), "-o", str(packed)], check=True,
            )
            if packed.stat().st_size < output.stat().st_size:
                packed.replace(output)
            else:
                packed.unlink()
        if (destination / file).stat().st_size <= 3_000_000:
            break
    with Image.open(destination / file) as result:
        count = result.n_frames
        duration = 0
        for index in range(count):
            result.seek(index)
            duration += result.info["duration"]
    size = (destination / file).stat().st_size
    if not 10_000 <= duration <= 12_000 or size > 3_000_000 or count <= 40:
        raise RuntimeError(f"Unexpected README GIF: {count} frames, {duration} ms, {size} bytes")
    print(f"README team GIF ({language}): {count} frames, {duration} ms, {size} bytes", flush=True)


def save_readme_phone(camera, destination, url):
    """Show a list entry, the conversation, and a confirmed phone send."""
    roster_entry = '#attention [data-terminal-name="Turing"]'
    camera.open(url + "/", """
      document.documentElement.dataset.demoSync==='ready' &&
      document.querySelector('#attention [data-terminal-name="Turing"]:not([disabled])')
    """)
    camera.js("document.fonts.ready")
    gallery = Gallery(destination, GuideFrames(camera))
    size = (390, 844)
    frames = [(gallery.frame(size), 1500)]
    camera.click(roster_entry)
    camera.wait("document.querySelector('#terminal-sheet .conversation-mode')?.innerText.includes('release notes')")
    field = "#terminal-sheet textarea"
    camera.wait(f"!!document.querySelector('{field}')")
    frames.append((gallery.frame(size), 2100))
    for char in "次を教えて":
        camera.input(field, char)
        frames.append((gallery.frame(size), 120))
    frames[-1] = frames[-1][0], 650
    camera.click('#terminal-sheet button[aria-label="Review input"]')
    camera.wait("document.getElementById('terminal-sheet').innerText.includes('Send once')")
    frames.append((gallery.frame(size), 1450))
    camera.js("""
      [...document.querySelectorAll('#terminal-sheet button')]
        .find(button=>button.textContent.trim()==='Send once').click()
    """)
    camera.wait("document.getElementById('terminal-sheet').innerText.includes('Received by terminal')")
    frames.append((gallery.frame(size), 2150))
    gallery.gif(GUIDES / "mobile.gif", frames)

    camera.js("OrreryMobileTerminal.close()")
    camera.wait("!document.getElementById('terminal-sheet').open")
    camera.resize(820, 1180)
    camera.wait("""
      innerWidth===820 && document.documentElement.scrollWidth===innerWidth &&
      !document.getElementById('activity').hidden && !document.getElementById('graph-panel').hidden
    """)
    gallery.still(GUIDES / "mobile-ipad.png", (820, 1180))
