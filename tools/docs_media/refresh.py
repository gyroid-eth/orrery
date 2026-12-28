#!/usr/bin/env python3
"""Regenerate the Cockpit and Telemetry documentation image set."""

from __future__ import annotations

import argparse
import contextlib
import os
import select
import shutil
import subprocess
import sys
import tempfile
import urllib.parse
from pathlib import Path

from browser import camera
from feedback_scene import SCENES as FEEDBACK, SCREEN, VIEW, print_guide, save_phone_pen
from guide_scenes import (
    Gallery, GuideFrames, save_guide_parts, save_guides, save_machine_flow,
    save_machine_mail, save_mini_graph_views, save_multi_send,
    save_permission_any_harness_guide, save_permission_guide,
)
from hero_scene import save_machine_hero, save_readme_tablet, save_team_hero
from notes_scene import SCENES, capture, output
from PIL import Image, ImageDraw
from readme_scene import save_call, save_phone_story, save_queue, save_stickers
from reader_scene import save_reader
from scenes import (
    save_cockpit, save_dashboard, save_machine_planetarium, save_phone,
)
from switch_scene import save_switch, save_switch_phone
from voice_scene import save_similarity, save_voice_stills


def snapshot(source, destination, commit=None):
    destination.mkdir()
    resolved = commit or subprocess.check_output(
        ["git", "-C", source, "rev-parse", "HEAD"], text=True
    ).strip()
    with subprocess.Popen(
        ["git", "-C", source, "archive", resolved], stdout=subprocess.PIPE
    ) as archive:
        subprocess.run(
            ["tar", "-x", "-C", destination], stdin=archive.stdout, check=True
        )
        if archive.wait():
            raise RuntimeError(f"git archive failed for {resolved}")
    print(f"{source.name} {resolved}", flush=True)
    return resolved


def chart(destination):
    image = Image.new("RGB", (440, 220), "#f4f0e8")
    draw = ImageDraw.Draw(image)
    draw.line([(32, 30), (32, 190), (412, 190)], fill="#4f5f65", width=2)
    draw.line(
        [(38, 165), (124, 138), (206, 150), (284, 98), (398, 55)],
        fill="#326991",
        width=5,
    )
    image.save(destination)


def build_dashboard_bundle(root):
    subprocess.run(
        ["bash", str(root / "tel/dashboard/demo/build.sh"), str(root / "demo"), "--enable-dsh"],
        check=True,
    )


@contextlib.contextmanager
def fixtures(root, *, guide_board=None, team_hero=None, reader_demo=None, readme_phone=False, machines=None,
             notes=None, art=None, permission_any_harness=False, switch=None, story=None, story_scene="phone"):
    command = [sys.executable, str(Path(__file__).with_name("fixture.py")), root]
    if guide_board is not None:
        command.extend(["--guide-board", guide_board])
    if team_hero:
        command.extend(["--team-hero", team_hero])
    if reader_demo:
        command.extend(["--reader-demo", reader_demo])
    if readme_phone:
        command.append("--readme-phone")
    if machines:
        command.extend(["--machines", machines])
    if notes:
        command.extend(["--notes", notes])
    if art:
        command.extend(["--art", art])
    if switch:
        command.extend(["--switch", switch])
    if story:
        command.extend(["--story", story, "--story-scene", story_scene])
    if permission_any_harness:
        command.append("--permission-any-harness")
    with subprocess.Popen(
        command, stdout=subprocess.PIPE, text=True, bufsize=1
    ) as process:
        try:
            # The private server announces the two OS-assigned loopback ports.
            ports = []
            while len(ports) < 2:
                if not ports and not select.select([process.stdout], [], [], 20)[0]:
                    raise RuntimeError("The documentation fixture did not start")
                line = process.stdout.readline().strip()
                if not line.isdecimal():
                    raise RuntimeError(
                        "The documentation fixture exited during startup"
                    )
                ports.append(int(line))
            if len(set(ports)) != 2 or set(ports) & {8765, 8770, 8781, 8791, 9443, 18765}:
                raise RuntimeError("Fixture port overlaps with the live installation")
            yield tuple(f"http://127.0.0.1:{port}" for port in ports)
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=4)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--cockpit-source",
        type=Path,
        required=True,
        help="Checkout of the cockpit version to capture",
    )
    parser.add_argument(
        "--telemetry-source",
        type=Path,
        required=True,
        help="Checkout of the Telemetry version to capture",
    )
    parser.add_argument(
        "--cockpit-commit", help="Commit to capture instead of the checkout HEAD"
    )
    parser.add_argument(
        "--telemetry-commit", help="Telemetry commit to capture instead of the checkout HEAD"
    )
    parser.add_argument(
        "--output",
        type=Path,
        required=True,
        help="Write assets below cockpit/ and telemetry/ here",
    )
    parser.add_argument(
        "--cdp", default=os.environ.get("ORRERY_CDP_URL", "http://127.0.0.1:9250")
    )
    parser.add_argument(
        "--group", choices=("all", "cockpit", "dashboard", "phone", "guides", "hero", "reader", "permissions", "permissions-any-harness", "readme-phone", "readme", "machines", "voice", "switch", "notes", "feedback"), default="all"
    )
    parser.add_argument(
        "--contact-sheet", type=Path, help="Optional contact sheet PNG path for --group permissions-any-harness"
    )
    parser.add_argument(
        "--guide-board", type=Path, help="Tracked task note from the public demo vault (required for guides, hero, reader, permissions, machines and voice)"
    )
    parser.add_argument(
        "--scene",
        choices=("all", "hero", "open-send", "mail", "planetarium", "views"),
        default="all",
        help="Capture one multi-machine scene (--group machines)",
    )
    parser.add_argument(
        "--voice-scene",
        choices=("all", "stills", "similarity"),
        default="all",
        help="Capture one voice or work-similarity scene (--group voice)",
    )
    parser.add_argument(
        "--readme-scene",
        choices=("all", "phone", "stickers", "queue", "call"),
        default="all",
        help="Capture one README clip (--group readme)",
    )
    parser.add_argument("--language", choices=("ja", "en"), help="Capture one language (--group readme)")
    parser.add_argument(
        "--switch-scene",
        choices=("all", "cockpit", "phone"),
        default="all",
        help="Capture the model switch on one surface (--group switch)",
    )
    parser.add_argument(
        "--guide-scene",
        choices=("all", "map", "start", "usage", "resources", "settings", "select", "multi-send", "read-mail", "need-you", "mini-details", "steer"),
        default="all",
        help="Capture one guide clip in isolation (--group guides)",
    )
    parser.add_argument("--feedback-scene", choices=("all", *FEEDBACK, "phone"), default="all",
                        help="Capture one pen or 3D picture (--group feedback)")
    parser.add_argument("--notes-scene", choices=("all", *SCENES), default="all")
    parser.add_argument("--art", choices=("all", "file-feedback", "file-feedback-details", "poster", "trail", "kit", "mesh",
                                          "deck", "timeline", "bridge", "movie", "word", "slides", "sheet"))
    args = parser.parse_args()
    if args.art and (args.group != "notes" or args.notes_scene != "all"):
        parser.error("--art requires --group notes. Omit --notes-scene.")
    if args.group in {"guides", "hero", "reader", "permissions", "machines", "voice"} and args.guide_board is None:
        parser.error(f"--group {args.group} requires --guide-board")
    if urllib.parse.urlsplit(args.cdp).hostname not in {
        "127.0.0.1",
        "localhost",
        "::1",
    }:
        parser.error("--cdp must be a loopback Chrome debugging endpoint")
    languages = [args.language] if args.language else ["ja", "en"]
    if args.group == "readme" and args.readme_scene in ("all","phone"):
        for language in languages:
            output(args.output / "cockpit", "mobile", language).unlink(missing_ok=True)
    if args.art:
        from art_scene import plan, render, shoot
        clips = plan(args.art)
        for language in languages:
            for name in clips:
                output(args.output / "cockpit", name, language).unlink(missing_ok=True)
    elif args.group == "notes":
        for language in languages:
            output(args.output / "cockpit", "file-notes", language).unlink(missing_ok=True)
    with tempfile.TemporaryDirectory(prefix="orrery-docs-media-") as directory:
        root = Path(directory)
        cockpit_commit = snapshot(
            args.cockpit_source.resolve(), root / "app", args.cockpit_commit
        )
        telemetry_commit = snapshot(
            args.telemetry_source.resolve(), root / "tel", args.telemetry_commit
        )
        args.output.mkdir(parents=True, exist_ok=True)
        (args.output / "capture-sources.txt").write_text(
            f"orrery {cockpit_commit}\ntelemetry {telemetry_commit}\n"
            f"group {args.group}\nscene {args.art or (args.notes_scene if args.group == 'notes' else args.scene)}\n",
            encoding="utf-8",
        )
        if args.art:
            for language in languages:
                parts = {}
                for scene in dict.fromkeys(scene for seq in clips.values() for scene in seq):
                    with fixtures(root, machines=language, notes=language, art=scene) as (url, _):
                        with camera(args.cdp, (1180, 850)) as page:
                            print(f"Capturing {language}/{scene}", flush=True)
                            try:
                                parts[scene] = shoot(page, url, scene, language)
                            except Exception:
                                page.shot().save(args.output / "check.jpg")
                                raise
                render(parts, args.output / "cockpit", language, clips)
            return
        if args.group == "feedback":
            for language in languages:
                for scene in (*FEEDBACK, "phone") if args.feedback_scene == "all" else [args.feedback_scene]:
                    with camera(args.cdp, VIEW) as page:
                        print_guide(page, language, root / "guide.pdf")
                    if scene == "phone":
                        with fixtures(root, machines=language, story=language, story_scene="pen") as urls:
                            save_phone_pen(args.cdp, args.output / "cockpit", urls, language)
                        continue
                    with fixtures(root, machines=language, notes=language, art=SCREEN[scene]) as (url, _):
                        with camera(args.cdp, VIEW) as page:
                            print(f"Capturing {language}/{scene}", flush=True)
                            try:
                                FEEDBACK[scene](page, args.output / "cockpit", url, language)
                            except Exception:
                                page.shot().save(args.output / "check.jpg")
                                raise
            return
        if args.group == "notes":
            for language in languages:
                with fixtures(root, machines=language, notes=language) as (url, _):
                    with camera(args.cdp, (1200, 840)) as page:
                        capture(page, args.output / "cockpit", url, language, args.notes_scene)
            return
        if args.group == "readme-phone":
            with fixtures(root, readme_phone=True) as (_, phone):
                with camera(args.cdp, (390, 844), phone=True) as browser:
                    save_readme_tablet(browser, args.output / "cockpit", phone)
            return
        if args.group == "machines":
            scene = args.scene
            if scene in {"all", "hero"}:
                for language in ("ja", "en"):
                    with fixtures(root, guide_board=args.guide_board.resolve(), machines=language) as (cockpit, _):
                        with camera(args.cdp, (1440, 900)) as browser:
                            save_machine_hero(browser, args.output / "cockpit", cockpit, language)
            if scene in {"all", "open-send"}:
                with fixtures(root, guide_board=args.guide_board.resolve(), machines="en") as (cockpit, _):
                    with camera(args.cdp, (1280, 800)) as browser:
                        save_machine_flow(browser, Gallery(args.output / "cockpit", GuideFrames(browser)), cockpit)
            if scene in {"all", "mail"}:
                with fixtures(root, guide_board=args.guide_board.resolve(), machines="en") as (cockpit, _):
                    with camera(args.cdp, (1120, 680)) as browser:
                        save_machine_mail(browser, Gallery(args.output / "cockpit", GuideFrames(browser)), cockpit, "en")
            if scene in {"all", "views"}:
                with fixtures(root, guide_board=args.guide_board.resolve(), machines="en") as (cockpit, _):
                    with camera(args.cdp, (1440, 900)) as browser:
                        save_mini_graph_views(browser, Gallery(args.output / "cockpit", GuideFrames(browser)), cockpit)
            if scene in {"all", "planetarium"}:
                build_dashboard_bundle(root)
                with fixtures(root, guide_board=args.guide_board.resolve(), machines="en") as (cockpit, _):
                    with camera(args.cdp, (1280, 720)) as browser:
                        save_machine_planetarium(browser, args.output / "cockpit", cockpit)
            return
        if args.group == "voice":
            for scene, save_scene in (("stills", save_voice_stills), ("similarity", save_similarity)):
                if args.voice_scene in {"all", scene}:
                    with fixtures(root, guide_board=args.guide_board.resolve(), machines="en") as (cockpit, _):
                        with camera(args.cdp, (1280, 760)) as browser:
                            save_scene(browser, Gallery(args.output / "cockpit", GuideFrames(browser)), cockpit)
            return
        if args.group == "readme":
            for language in (args.language,) if args.language else ("ja", "en"):
                for scene, save_scene in (("phone", save_phone_story), ("stickers", save_stickers), ("queue", save_queue), ("call", save_call)):
                    if args.readme_scene in {"all", scene}:
                        with fixtures(root, machines=language, story=language,
                                      story_scene=scene if scene in {"call", "queue"} else "phone") as urls:
                            save_scene(args.cdp, args.output / "cockpit", urls, language)
            return
        if args.group == "switch":
            for language in ("ja", "en"):
                with fixtures(root, machines=language, switch=language) as (cockpit, phone):
                    if args.switch_scene != "phone":
                        with camera(args.cdp, (1280, 800)) as browser:
                            save_switch(browser, args.output / "cockpit", cockpit, language)
                    if args.switch_scene != "cockpit":
                        with camera(args.cdp, (390, 844), phone=True) as browser:
                            save_switch_phone(browser, args.output / "cockpit", phone, language)
            return
        if args.group == "permissions":
            with fixtures(root, guide_board=args.guide_board.resolve(), machines="en") as (cockpit, _):
                with camera(args.cdp, (1320, 760)) as browser:
                    save_permission_guide(browser, args.output / "cockpit", cockpit)
            return
        if args.group == "permissions-any-harness":
            with fixtures(root, machines="en", permission_any_harness=True) as (cockpit, _):
                with camera(args.cdp, (1280, 760)) as browser:
                    save_permission_any_harness_guide(
                        browser, args.output / "cockpit", cockpit, contact_sheet=args.contact_sheet
                    )
            return
        if args.group in {"hero", "reader"}:
            save_scene = save_team_hero if args.group == "hero" else save_reader
            key = "team_hero" if args.group == "hero" else "reader_demo"
            viewport = (1320, 760) if args.group == "hero" else (1320, 850)
            for language in ("ja", "en"):
                with fixtures(root, guide_board=args.guide_board.resolve(),
                              machines=language if key == "team_hero" else None, **{key: language}) as (cockpit, _):
                    with camera(args.cdp, viewport) as browser:
                        save_scene(browser, args.output / "cockpit", cockpit, language)
            return
        if args.group == "guides":
            if args.guide_scene == "all":
                build_dashboard_bundle(root)
            machines = args.guide_scene in {"map", "read-mail", "need-you", "mini-details"}
            with fixtures(root, guide_board=args.guide_board.resolve(),
                          machines="en" if machines else None) as (cockpit, _):
                with camera(args.cdp, (1320, 760)) as browser:
                    if args.guide_scene == "all":
                        save_guides(browser, args.output / "cockpit", cockpit)
                    else:
                        save_guide_parts(
                            browser, args.output / "cockpit", cockpit,
                            (args.guide_scene,), machines=machines,
                        )
            return
        build_dashboard_bundle(root)
        chart(root / "sample-chart.png")
        staged = root / "staged"
        with fixtures(root) as (cockpit, phone):
            if args.group in {"all", "cockpit"}:
                with camera(args.cdp, (1488, 900)) as browser:
                    save_cockpit(browser, staged / "cockpit", cockpit)
            if args.group in {"all", "dashboard"}:
                with camera(args.cdp, (1920, 1080)) as browser:
                    save_dashboard(browser, staged / "telemetry", cockpit)
            if args.group in {"all", "phone"}:
                with camera(args.cdp, (412, 915), phone=True) as browser:
                    save_phone(browser, staged / "telemetry", phone)
        shutil.copytree(staged, args.output, dirs_exist_ok=True)


if __name__ == "__main__":
    main()
