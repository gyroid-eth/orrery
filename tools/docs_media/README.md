# Capture documentation images

Run this command with Python 3.11 or later, `aiohttp`, `Pillow`, `websockets` 14 or later, Git, Bash, and Node. Use a running Chrome CDP endpoint on loopback. The ORRERY cockpit bridge's development virtual environment may already have the Python dependencies.

```sh
python3 tools/docs_media/refresh.py \
  --cockpit-source /path/to/orrery-checkout \
  --telemetry-source /path/to/orrery-telemetry-checkout \
  --output /path/to/captures
```

The command prints the two HEAD commits and exports their tracked files into a temporary directory. Pass `--cockpit-commit` and/or `--telemetry-commit` to capture a specific integrated branch head instead of the checkout HEAD; the exact pair is also written to `capture-sources.txt` beside the output for visual comparison. It uses two OS-assigned loopback ports and an isolated CDP browser context per surface. Cockpit and phone run with Demo mode and fictional data. Dashboard uses its demo build and the public reel fixture. The fixtures acknowledge actions locally so the capture can show the existing UI through completion. They do not run a CLI, a terminal process, or a Mail service.

From Telemetry, run `python3 scripts/refresh-docs-media.py` with the same flags. If the cockpit capture tool lives in a different checkout from the cockpit version you want to capture, add `--cockpit-tools /path/to/tool-checkout`.

The output contains `cockpit/docs/` and `telemetry/docs/`. Open the images and review the GIF frames before copying them to a documentation checkout. The two Codex `/hooks` illustrations require manual capture in an isolated Codex environment with a human reviewing approval.

Pass `--group cockpit`, `--group dashboard`, or `--group phone` to iterate on a single surface. The default CDP endpoint is `http://127.0.0.1:9250`. Set `ORRERY_CDP_URL` or pass `--cdp` for a different loopback endpoint.

When the host has no Japanese fonts, Chrome can load the Windows font directory
through Fontconfig. Start Chrome with a file such as:

```xml
<fontconfig>
  <include ignore_missing="yes">/etc/fonts/fonts.conf</include>
  <dir>/mnt/c/Windows/Fonts</dir>
</fontconfig>
```

and `FONTCONFIG_FILE=/path/to/fonts.conf`. Without it, tables and file chips
can show tofu boxes even though the surrounding prose renders. Use
`--group guides --guide-scene start|usage|resources|settings|select|map|read-mail|need-you|mini-details|steer` to
capture one guide clip in isolation.

## Cockpit task guides

Use the public demo vault's task note to capture the guides and the numbered
cockpit map. Both languages use the same control demonstrations. The Reader
and team clips have separate recordings for each language.

```sh
git -C /path/to/orrery-demo-vault show '1e10555:01_Planning/タスク.md' > /tmp/タスク.md
python3 tools/docs_media/refresh.py \
  --cockpit-source /path/to/orrery-checkout \
  --telemetry-source /path/to/orrery-telemetry-checkout \
  --guide-board /tmp/タスク.md \
  --output /path/to/captures \
  --group guides
```

Use Pillow 10.1 or later and have Poppler's `pdftoppm` available for environments
where Chrome cannot capture an individual still. The Mail clip records the
real cockpit's motion while an isolated fixture provides fictional messages.

Review each frame before copying the output from `cockpit/docs/images/guides/`.
These clips prioritize the relevant controls, so their crop changes as the
task moves from the New agent dialog to the composer or Reader. The cockpit map
is the full-screen exception. Keep its marker order and both map legends in sync.

The numbered map and task clips use the cockpit checkout. The Telemetry clip
also builds the Telemetry demo into the same private fixture. Copy
`cockpit/docs/images/cockpit_roster_detail.png` when refreshing the Roster
permissions illustration in the usage guide.

## Multi-machine README images

`--group machines` captures Studio, Workstation and Cluster through an isolated
Chrome context. Each machine has fictional agents from several providers. The
fixture shares Mail and parent relationships across machines. The Mini Graph
uses Planetarium by default so each machine appears in its own nebula. Demo mode
stays on, and the fixture answers the peer snapshot, relay conversation and
terminal routes locally. No real Mail service, agent process, port or tmux
server is involved.

```sh
python3 tools/docs_media/refresh.py \
  --cockpit-source /path/to/orrery-checkout \
  --telemetry-source /path/to/orrery-telemetry-checkout \
  --guide-board /tmp/タスク.md \
  --cdp http://127.0.0.1:9250 \
  --output /path/to/captures \
  --group machines --scene hero
```

`--scene hero` writes `cockpit-hero.png` and `cockpit-hero.en.png` (1440×900). The README shows `readme-hero.png` and `readme-hero.en.png`: that desktop shot in a plain laptop frame with a phone screenshot (the installed mobile app on an Android emulator, Demo mode) overlapping its lower right. Those two composites are kept in `docs/images/guides/`; the desktop shots are intermediates and are not committed.
`--scene open-send` writes `multi-machine-open-send.gif` (1280×800) and
`--scene mail` writes `multi-machine-mail.gif` (1120×680). `--scene planetarium`
waits for the embedded network layout to settle before writing
`planetarium-network.png` (1280×720). `--scene views` writes
`mini-graph-views.png` and `mini-graph-views.gif` using the View menu. Use
`--scene all` to capture the set. Review all three machine groups, the
cross-machine Mail lines and the remote Reader before copying the files.

## Shared with Telemetry

| Cockpit asset | Telemetry reference |
| --- | --- |
| `docs/images/cockpit_telemetry_relation.svg` | Telemetry's `README.md`, `README.en.md`, `docs/README.md`, and `docs/README.en.md` embed the ORRERY raw URL. |
| `docs/images/deck_start.png`, `net_growing.png`, `net_humanloop.png`, `net_start.png` | Telemetry has byte-identical files in `docs/images/`. They are currently unlinked in both repositories. |
| `docs/images/deck_growing.png` and `docs/images/deck_humanloop.png` | Telemetry's Japanese and English dashboard guides use files with the same names and different contents. |

Review and replace the Telemetry-side assets in a separate Telemetry change.

## README feature clips

Run the cockpit task-guide command above with `--group hero` to capture
`team-hero.gif` and `team-hero.en.gif`. Install `gifsicle` for lossless frame
optimization within the 3 MB limit. Studio starts with its orchestrator.
Submitting the typed request adds four fictional child agents to the roster
and graph alongside the agents on Workstation and Cluster.
The script records their staggered Mail arrivals and scrolls Reader to the
parent's summary of the public demo vault task board. It uses fixed crops
during the moving shots. Review the five-agent roster, the comet subjects,
and all four rows of the final table before copying the file.

Use `--group reader` to record `read-a-file.gif` and `read-a-file.en.gif` from
the same task board. The full center pane stays in view as the terminal
streams output, Reader displays the grouped tools and table, and a reference
chip opens a Markdown preview before returning to the conversation.

Use `--group permissions` to capture `permission-switch.gif` on its own. Start
with the Mini Graph card open and both permissions Off. The clip frames the
card and native confirmations at readable size, with a strip from the Agents
list during the restart. It records Control and then Temporary Chrome. Install
`gifsicle` for lossless optimization of the GIF.

The regular `--group guides` run also captures this clip and
`select-agents.gif` through the exit animation.

Use `--group guides --guide-scene steer` for `steer-current-turn.png` and
`steer-current-turn.gif`. The fixture acknowledges **Current turn** and
echoes the instruction in the fictional terminal so the clip can show delivery.

Run the same command with `--group readme-phone` for `mobile-ipad.png`, the
side-by-side tablet layout at 820 px. This group can omit `--guide-board`.

## The README's phone, sticker and call clips

`--group readme` writes four clips. It needs no `ffmpeg` or `gifsicle`.
`--language ja` or `en` picks the words, and the English files end in `.en.gif`.
`--readme-scene` captures one of them.

| `--readme-scene` | Files |
| --- | --- |
| `phone` | `mobile.gif`, `mobile.en.gif` |
| `stickers` | `desktop-stickers.gif`, `desktop-stickers.en.gif` |
| `queue` | `queued-current-turn-mobile.gif`, `queued-current-turn-mobile.en.gif` |
| `call` | `voice-converse.gif`, `voice-converse.en.gif` |

The phone page, the Windows sticker page and the cockpit are the real ones. The
fixture has no Tailscale service, agent process or Mail; `readme_story.py` holds
all the words. In `desktop.html` the notes app, the captions and the clock are
drawn around the sticker page. The call uses a made-up microphone, speaker and
speech service in the browser. The page's own code still decides when speaking
over a reply stops it. The phone page starts a call only over HTTPS, so the
fixture takes that one check out of the script it serves. The waits for the
record are cut, and the text beside the clips says so.

`save_clip` keeps each phone, sticker, call and file feedback GIF below
1.9 MB. Keep each GIF under 64 million
pixels across all frames so the file preview retains every frame. Look at
every frame before copying a file.

## Voice and similar work

Use `--group voice` with `--guide-board` for three files in
`cockpit/docs/images/guides/`. Install `ffmpeg` and `gifsicle` first.
`--voice-scene` captures one part.

| `--voice-scene` | Files |
| --- | --- |
| `stills` | `voice-options.png`, `scientist-voices.png` |
| `similarity` | `mini-similarity.gif` |

The page is the real cockpit. The microphone, the sound, the speech service, the
conversations and the similarity scores are made up in the browser, so no
voice model runs and nothing is recorded. `mini-similarity.gif` turns on
**Show similarity while dragging**, which is off by default. The headless
browser has no pointer, so the script draws one into the clips. Mini settles a
little differently each time: check that no face leaves the frame, and keep each
GIF within 2 MB.

## Switching the model in a conversation

Use `--group switch` for four files in `cockpit/docs/images/guides/`: `switch-model.gif` and
`switch-model-phone.gif`, each also as `.en.gif`. `--switch-scene cockpit` or `phone` captures one
surface. Pillow is enough. `--guide-board` is not needed.

```sh
python3 tools/docs_media/refresh.py \
  --cockpit-source /path/to/orrery-checkout \
  --telemetry-source /path/to/orrery-telemetry-checkout \
  --output /path/to/captures \
  --group switch
```

The pages are the real cockpit and phone page. The conversation and the switch in `switch_story.py`
are made up and follow the order of a real one: the agent closes, the list shows the new model, then
a new record begins and the earlier conversation is a page of its own. No agent starts. The switch
takes about two seconds here, or seven on the phone, which reads the record every five seconds and has
to see it closed once. The longer waits are left out, so say in the text beside the
clip that the wait is shortened.

Review the moment of the change: the earlier table must stay in view, the line between the models
must name both, Japanese table text must not turn into boxes (Chrome needs a Japanese font), and the first and last close views must differ only in the model. A clip over 3 MB
gets fewer frames, then fewer colors, then a smaller picture.

## Pen, 3D measurements and video range

`--group feedback` writes these to `cockpit/docs/images/guides/`, each also with
`.en` before the extension. `--feedback-scene` captures one, and `--language ja`
or `en` picks the words.

| `--feedback-scene` | Files |
| --- | --- |
| `pen` | `pen-wheel.png`, the open wheel, a circled part and its comment |
| `phone` | `pen-phone.gif`, from the pencil to the sent notes |
| `mesh` | `mesh-size.png` and `mesh-slice.png`, sizes with a hole and a section |
| `clip` | `video-range.gif`, choose a part of a video and comment on it |

`feedback_story.py` holds the words and draws every file: a one-page telescope
guide that Chrome prints to PDF, a stand as STL and a short WebM. Chrome needs
WebGL 2 (see the next section) and a Japanese font. The pages are the real ones.
Demo hides the small pictures inside notes. The files here are samples, so the
capture shows those pictures. Look at every frame before copying a file.

## File feedback in Reader

Use the existing loopback Chrome endpoint with WebGL 2 enabled. For an isolated
headless browser without hardware acceleration, the mesh scene was tested with
`--disable-gpu --use-angle=swiftshader --enable-unsafe-swiftshader`. Use that
software renderer only for trusted local fixtures in a disposable profile.
Pillow needs WebP support to make the silent VP8 video. Chrome needs WebM
playback and fullscreen support.
Chrome needs a Japanese font. The artwork also uses Pillow with
`meiryob.ttc` and `bahnschrift.ttf` from `/mnt/c/Windows/Fonts` by default.
Set `MOONRISE_FONTS` to the directory containing those files on other hosts.

Run from the cockpit checkout to capture both clips in both languages.

```sh
python3 tools/docs_media/refresh.py \
  --cockpit-source . --cockpit-commit 92ba29e9 \
  --telemetry-source ../orrery-telemetry --telemetry-commit edadff43 \
  --output /path/to/captures --group notes --art all
```

Pass `--cdp` for a different local endpoint. Omit the commit flags to use both
checkout heads. To split a long run, run the same command once with
`--language ja` and once with `--language en` in the same output directory.
Replace `all` with one of the choices below to record a single clip or scene.

| `--art` | Content |
| --- | --- |
| `file-feedback` | Gallery row 11, PDF, XLSX, PNG, PPTX, OBJ, DOCX, HTML, Markdown and WebM |
| `word`, `slides`, `sheet` | Observation card, lunar eclipse slide or binocular allocation |
| `file-feedback-details` | Detail 11, map PNG, hood OBJ, poster PDF |
| `poster`, `bridge`, `deck` | Poster, one bridge on the map, or Moon phases slide |
| `timeline`, `mesh`, `movie` | Schedule, lens hood or moonrise trailer |
| `trail`, `kit` | Map with three notes or assembly drawing |

The files go under `cockpit/docs/images/guides/` in the output directory.
English names end in `.en.gif`. A single scene writes its own file, leaving
the assembled clips alone. A full capture records each scene once per language
and reuses it in both edits. Change the order or remove a scene in `CLIPS`
in `art_scene.py`. That module holds the actions and framing. Shared Reader
controls live in `notes_scene.py`. Change the lines and targets in
`art_story.py` and the artwork in `moonrise.py`. The schedule, slide and
silent movie live in `moonrise_media.py`. Areas refer to the drawing's
900 × 500 layout and scale with the displayed page.

The fixture checks the notes in each submission and serves the next version.
Reader refreshes the open PDF, Word, PowerPoint, Excel and Markdown files.
For Word and PowerPoint, the fixture supplies the PDF page images that
Reader normally obtains after LibreOffice conversion. For Excel it supplies
the sheet name, saved values, formulas and fills. No Office application or
real document is used in the capture. The product handles the selection,
notes and yellow highlights. The spreadsheet scene checks the B2:B4 range
in the submission and waits for the three values and the total to change.
For the other four formats the camera clicks the file in the reply.
The HTML reply uses a separate file
so rechecking the first slide cannot reveal the new one. The movie plays
fullscreen before and after the note on the lake. The pointer is drawn into the capture, and the
waits are shortened. Before copying the four GIFs into the repository, check
every frame, including the three numbered notes, the Working indicator, the
yellow highlights and the newly opened model. Each GIF must stay below
1.9 MB and within 64 million pixels across all frames.
