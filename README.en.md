<div align="center">

<img src="app/icons-src/orrery-1024.png" alt="ORRERY" width="96">

# ORRERY

**AI agents from different models, working as one team—even across separate machines.**

Use Claude Code, Codex, Gemini, DeepSeek, OpenCode Go, and local LLMs through the CLIs you already run—collaborating directly over ORRERY Mail with no relay server, watched and operated from one screen.<br>
Claude Code, Codex, dsh, Hermes or Antigravity can each run as a top-level orchestrator and [hand work to child agents](docs/en/delegation.md#start-a-top-level-orchestrator-and-its-children).

[日本語](README.md) · [90s Video (JA / visual walkthrough)](https://youtu.be/hqcrfper85Y)
· [Try it in your browser](https://gyroid-eth.github.io/orrery/try/#en)
· [Gallery](#orrery-at-a-glance) · [Feature details](#feature-details) · [Agents & OS](#supported-agents--platforms) · [Get started](#get-started) · [Guides](docs/en/README.md#choose-a-task)

</div>

<br>

<p align="center">
  <img src="docs/images/guides/readme-hero.en.png" width="880" alt="ORRERY desktop cockpit and mobile screen showing AI agents across three machines (Studio, Workstation, Cluster) linked in colored nebulae, with raw Terminal and Reader side by side on desktop and the same three-machine nebulae, usage bar, and need-you alerts on mobile">
</p>

<p align="center">
  <em>Agents from different providers across your paired Mac, Windows, and Linux machines appear side by side on one screen, collaborate over ORRERY Mail, and surface only the decisions that need you—on desktop and on your phone.</em>
</p>

<p align="center">
  <a href="https://youtu.be/hqcrfper85Y"><img src="https://i.ytimg.com/vi/hqcrfper85Y/hqdefault.jpg" width="480" alt="“Orrery” introductory video on YouTube"></a><br>
  <em>90-second overview (Japanese, with visual diagrams): see how workflows change when AI agents talk directly to each other—across PCs, from a phone, and with desktop stickers you can answer on the spot or when you return.</em>
</p>

<p align="center"><a href="https://gyroid-eth.github.io/orrery/try/#en">Try it in your browser</a> before you install (replies are scripted). More introduction videos are in the <a href="https://gyroid-eth.github.io/orrery/?lang=en">video gallery</a>, and there is a <a href="https://gyroid-eth.github.io/orrery/slides/">slide introduction</a> in Japanese.</p>

---

## ORRERY at a glance

Click any image to open it full size.

<table>
  <tr>
    <td width="50%" valign="top">
      <a href="docs/images/guides/multi-send.gif"><img src="docs/images/guides/multi-send.gif" alt="Use the Agents list and @ in the composer to choose recipients, then send the same instruction to everyone"></a><br>
      <strong>1. Mixed-model teams &amp; broadcast</strong> — Combine providers in one team and send across agents with <code>@</code> or Select.
    </td>
    <td width="50%" valign="top">
      <a href="docs/images/guides/multi-machine-open-send.gif"><img src="docs/images/guides/multi-machine-open-send.gif" alt="Agents across three paired machines (Studio, Workstation, Cluster) appear in the list and Mini Graph; opening a remote agent, typing a command directly into its raw terminal, and reading the reply in Reader"></a><br>
      <strong>2. Multi-machine control in one screen</strong> — Operate paired Mac, Windows, and Linux agents in <code>REMOTE</code> tabs and link them over Peer Mail.
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <a href="docs/images/guides/read-mail.gif"><img src="docs/images/guides/read-mail.gif" alt="A light travels across the Mini Graph, and an incoming Mail message opens from the list"></a><br>
      <strong>3. Stop babysitting panes</strong> — Messages streak as comets while <code>need you</code> and Mini Graph surface only what needs input.
    </td>
    <td width="50%" valign="top">
      <a href="docs/images/guides/read-a-file.en.gif"><img src="docs/images/guides/read-a-file.en.gif" alt="Read an agent’s reply in Reader and open a referenced file"></a><br>
      <strong>4. Chat UI (Reader) &amp; Obsidian</strong> — Read formatted turns instead of raw logs and preview referenced files or vault notes in place. Pin files you return to, or keep them open in a tab or beside the conversation.
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <a href="docs/images/guides/permission-switch-any-harness.gif"><img src="docs/images/guides/permission-switch-any-harness.gif" alt="Switching Computer use to Control on Antigravity (Mac), enabling ego lite on Hermes (Windows), and switching to My Browser plus live reasoning effort (medium to xhigh) on Codex CLI (Windows)"></a><br>
      <strong>5. Mid-turn screen, browser &amp; effort</strong> — Adjust Computer use, Browser mode, and reasoning effort mid-conversation on any harness.
    </td>
    <td width="50%" valign="top">
      <div align="center"><a href="docs/images/guides/mobile.en.gif"><img src="docs/images/guides/mobile.en.gif" alt="On a phone, swipe up from Home to view activity and swipe back down. Open an agent’s conversation, answer its sticker with one tap, and add an instruction to the turn in progress (waits are shortened)" width="220"></a></div>
      <strong>6. Phone control &amp; mid-turn Steer</strong> — Monitor, approve, and steer active agents over Tailscale from your phone or tablet. Replies and file comments go out with one tap. Answer stickers and switch models too, in any browser or the <a href="docs/en/android.md">Android app</a>.
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <div align="center"><a href="docs/images/guides/desktop-stickers.en.gif"><img src="docs/images/guides/desktop-stickers.en.gif" alt="Answer a sticker with one click on a choice while writing in another app. Two that arrive at night are still there in the morning, and only the one answered with OK goes away" width="252"></a></div>
      <strong>7. Async stickers that come to you and wait</strong> — Instead of checking in to ask what needs a decision, agents send stickers that stay until you reply. Answer with one tap on a choice or <strong>OK</strong> (Mac, Windows &amp; phone).
    </td>
    <td width="50%" valign="top">
      <div align="center"><a href="docs/images/guides/dot-commander.gif"><img src="docs/images/guides/dot-commander.gif" alt="dot asks Studio to check a release with Workstation and Cluster" width="252"></a></div>
      <strong>8. Command every machine hands-free (OpenAI dot &amp; Meta Muse)</strong> — Even in a lab wearing gloves or on the move, check every paired machine by voice, direct any agent, and receive results.
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <a href="docs/images/guides/voice-converse.en.gif"><img src="docs/images/guides/voice-converse.en.gif" alt="Call an agent from a phone, speak over its reply to interrupt it, and hang up. Then talk with it in Converse on a computer (waits are shortened)"></a><br>
      <strong>9. Voice conversation with any model or local LLM (Dictation &amp; Converse)</strong> — Choose Converse from the microphone settings. Speech recognition and synthesis run on your computer by default. Interrupt mid-reply just by speaking. On a phone it works like a call, and the Android app keeps talking with the screen off. The 50 scientist voices speak Japanese and English.
    </td>
    <td width="50%" valign="top">
      <a href="docs/images/guides/switch-model.en.gif"><img src="docs/images/guides/switch-model.en.gif" alt="Choose another provider from the model name above the conversation, check the Next line above the composer and send; the new model’s reply continues below the earlier conversation"></a><br>
      <strong>10. Switch models &amp; providers mid-conversation</strong> — Keep the context, name, Mail, and folder, and continue with another provider’s model or a local LLM. You see how many messages go along before you send (<a href="docs/en/switch-model.md">guide</a>).
    </td>
  </tr>
  <tr>
    <td colspan="2" valign="top">
      <a href="docs/images/guides/pen-sketch-to-3d.en.gif"><img src="docs/images/guides/pen-sketch-to-3d.en.gif" alt="Color a rough telescope sketch on a slide with gold picked from the spinning color wheel, send “Make it look real, in 3D,” and the agent’s 3D render takes its place"></a><br>
      <strong>11. Draw on a file and ask your agent to change it</strong> — Sketch on a slide, write “Make it look real, in 3D,” and your agent builds the render with its 3D tools and puts it in the same spot. Draw a line on a figure and write “extend it to here,” or circle three spots on a poster and send them together. Point to a time range in a video, or to a measurement or section of a 3D model. (From the intro video. Waits shortened.)<br>
      <a href="#file-comments">Formats and limits</a> · Word, PowerPoint, Excel, PDF, Markdown, HTML, images, video and 3D
    </td>
  </tr>
</table>

---

## Feature details

<details>
<summary><strong>1. Mix models into one team and broadcast</strong></summary>

Let **Claude Code** lead design and synthesis, **Codex** implement and test, **Gemini** optimize and write, and **OpenCode Go**, **DeepSeek**, or a **local LLM** handle research and repetitive work—keeping your existing CLI logins and settings intact inside `tmux`, with one unified interface for launching, selecting, broadcasting, approving, and stopping agents.

- **Parents delegate across providers and wake when children report back**: A parent agent can launch children on other providers; when a child finishes, it sends **ORRERY Mail**, waking the parent automatically to review and assign the next step—so work keeps moving without constant supervision.
- **Broadcast across machines and providers with `@` or Select**: Type `@` in the composer to pick recipients by name or role—or use **Select** → **Message** in the left **Agents** list—to combine local agents and agents on paired machines in a single send. With `@`, agents on the same computer can also receive your comments on files.
  - **Visible recipients (share names to collaborate)**: Prepends `Also sent to <names>. You can contact each other via ORRERY Mail.` before each agent’s message, so recipients immediately know who else is on the thread and can coordinate directly over ORRERY Mail.
  - **Hidden recipients (Bcc-style broadcast)**: Delivers the same message without showing the other recipients’ names—useful when announcing a plan change, new constraint, or sudden event to everyone at once.
- **Route work by live quota and balance ([Usage left](docs/en/check-usage.md))**: See Claude and Codex 5-hour / 7-day allowances and reset timers alongside OpenCode Go and DeepSeek balances right in the top bar—so when one provider runs low, you can hand the next task to another on the spot.
- **[File reservations](docs/en/file-reservations.md)**: Prevent parallel agents from colliding on the same file edits (managed via `protected-roots.json` and Settings → Protected folders in **instance scope**).

**Examples in practice:**
- **Pair a local LLM with cloud models for sensitive data**: Let a **local LLM** read, summarize, or redact private documents locally, then pass only the sanitized requirements over ORRERY Mail to **Claude Code** or **Codex** for design and implementation.
- **Build tooling in the cloud, run bulk work locally**: Have a frontier cloud model design and verify a tool or script, then delegate repetitive processing or drafting to a **local LLM**, **DeepSeek**, or **OpenCode Go** using that tool at lower cost.

![A Claude orchestrator delegates to Codex, Gemini, DeepSeek, and a local LLM, receives their reports by Mail, and summarizes them](docs/images/guides/team-hero.en.gif)

![Type @ in the composer to pick two recipients, switch between Visible recipients (To/Cc) and Hidden recipients (Bcc), and send](docs/images/guides/mention-recipients.gif)

Learn more: [Send one instruction to several agents](docs/en/manage-agents.md#send-to-several-agents) · [Delegate work to agents](docs/en/delegation.md) · [See remaining quota and reset times](docs/en/check-usage.md) · [File reservations](docs/en/file-reservations.md).

</details>

<details>
<summary><strong>2. Control and link multiple machines from one screen</strong></summary>

Once you [pair your machines](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/peer-mail.en.md) across Mac, Windows, or Linux (tested live across two Macs and one Windows PC in all six directions), agents from every provider on each paired machine appear together in the left **Agents** list, the **Mini Graph**, and full-screen **Planetarium**, grouped by machine color and soft **nebulae**. Multi-machine view turns on automatically when paired, and stays out of the way on single-machine setups.

- **Same controls for remote agents**: Watch their status in the roster and graph, open them in a **`REMOTE`** tab with Reader and the terminal (you can type into it directly, send single- or multi-line messages, and place local and remote agents side by side in Split view), include them in Select, open a remote agent's pane from its name in Mail, and Exit them from the roster (the remote machine grants a one-time permission before stopping it)—all from the same screen as your local agents.
- **Autonomous cross-machine collaboration (Peer Mail)**: On paired machines, any agent can address an agent on another machine as `Name@machine` using the normal **ORRERY Mail** tools (`send_message` / `reply_message`). Delivery runs over pinned mutual TLS and wakes the recipient through the normal notification signal; if a peer is unreachable, the call returns an immediate error rather than queuing silently. When you only want Mail without remote control, join or configure that peer as mail-only ([Connect as Mail only](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/peer-mail.en.md#mail-only)).
- **[Live machine load & browser cleanup across machines](docs/en/usage.md#machine-load)**: The ring in the top bar highlights the single most-used resource (CPU, Memory, or Disk/Temp) across all connected machines, turning amber at 50% and red at 80%. Click it to view each machine’s CPU, GPU (when available), and free Memory and Disk—with `Saturated` flagged when a machine is under pressure—plus a list tying each headless or automation browser to the agent that opened it (agent name, kind, age, and memory). Closeable browsers take two clicks on the close button to shut down, including browsers running on other paired machines.

**Examples in practice:**
- **Turn a spare Mac, Windows PC, or Linux box into an always-on agent server**: Because cloud models (Claude, Codex, Gemini, DeepSeek, etc.) do the heavy inference, a spare machine only needs the CLIs and `tmux`—no GPU required (or pair a GPU machine running local LLMs with your daily laptop). [Pair it](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/peer-mail.en.md) over a private network such as Tailscale to run agents 24/7 without bogging down your daily laptop, while monitoring status, using `REMOTE` Reader and terminal tabs, sending instructions, and exchanging Mail from your desk screen.
- **Handoff before you step away**: Before closing your laptop to head out, your local agent sends the task and context by ORRERY Mail (`Name@machine`) to an agent on an always-on machine (with files shared via Git or sync). The remote agent wakes on the notification and keeps the work moving while you are away.

![A comet streaks across the three machine nebulae (Studio, Workstation, Cluster) in Mini Graph, and clicking the sender name in the arrived Mail opens that remote agent's pane](docs/images/guides/multi-machine-mail.gif)

![Machine load popover across multiple machines showing CPU, GPU, Memory, and Disk alongside agent-opened browsers and close buttons](docs/images/guides/machine-resources-machines.png)

Learn more: [Machine pairing & Peer Mail reference (Telemetry)](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/peer-mail.en.md) · [Machine load](docs/en/usage.md#machine-load).

</details>

<details>
<summary><strong>3. Monitor the whole team without babysitting panes</strong></summary>

Run a dozen agents in parallel without cycling through terminal panes one by one.

- **Roll up pending decisions in `need you`**: Only agents waiting on you—approvals (`!`) and questions (`?`)—roll up into the **need you** counter at the top, and `Stalled` detection automatically alerts the parent if a child hits an output cap or API error.
- **Visualize live flow and Worktrees in Mini Graph**: Whenever one agent sends Mail to another, a comet streaks across the **Mini Graph** so you can open the message right away, while live rings reflect actual generation speed. The Mini Graph shows **Planetarium** (drawn like the Telemetry network) by default, and you can switch to **Lineage** (the family tree) or **Focus** (the neighborhood of the agent you have open) ([Mini Graph views](docs/en/usage.md#mini-orrery)). Compact icon-and-label **Mail** and **Worktrees** tabs sit directly below Mini Graph so you can check worktrees without leaving the conversation (unread count appears on **Mail** only).
- **Full-screen overview, bulk actions & `RESUME`**: Open the full-screen **Planetarium** to survey every machine nebula, parent–child link, and live Mail link filtered by time window; use **Select** in the roster to message or exit multiple agents together (including ones on paired machines); and `RESUME` exited agents with their context intact.

![Planetarium showing agent states, parent–child links, and Mail](docs/images/planetarium-network.png)

![The Mini Graph's Lineage, Focus and Planetarium views side by side](docs/images/guides/mini-graph-views.png)

![Click 2 need you in the header to filter the roster to agents waiting for an answer or approval, check the ! and ? badges in Mini Graph, open one to reply, and watch the need you count drop by one](docs/images/guides/need-you.gif)

![Use Select to pick multiple agents and send one instruction with Message, then select finished agents including one on a paired machine and confirm Exit to remove them from the list](docs/images/guides/select-agents.gif)

Learn more: [Read incoming ORRERY Mail](docs/en/read-mail.md) · [See agent details in the Mini Graph](docs/en/inspect-mini-graph.md) · [Check agent status and select multiple agents](docs/en/manage-agents.md).

</details>

<details>
<summary><strong>4. Read in Reader and redirect mid-turn (Steer)</strong></summary>

- **ChatGPT-style chat UI (Reader)**: Distills verbose terminal logs into collapsible tool calls, formatted Markdown tables, and diffs—plus clickable file and image chips that preview artifacts right beside the conversation (both locally and for remote agents in `REMOTE` tabs). In conversations on the same computer, you can also [pin a file, open it in a tab or split the view](docs/en/read-a-file.md#pin-a-file-open-it-in-a-tab-or-split-the-view).
- **[Obsidian viewer](docs/en/obsidian.md) + live terminal side by side**: Renders Obsidian syntax such as `[[wikilink]]` and callouts and lets you click links to jump straight to linked notes. For local agents, you can keep **Reader and the live terminal open side by side** and type directly into the raw terminal whenever you want hands-on control.
- **[Mid-turn Steer](docs/en/steer.md)**: Instead of waiting for a long turn to finish—or interrupting and starting over—send a redirect or follow-up (including multiline text, attachments, and document annotations) from desktop or phone while an agent is still working, handled on a dedicated path separate from approvals, questions, and interrupts.

![Open a vault note with Properties, a callout, a table, and an embedded image from a Reader file chip, jump via a wikilink to a heading in another note, and return with Back](docs/images/guides/obsidian-reader-viewer.gif)

![Steer a working agent mid-turn without waiting for the turn to finish](docs/images/guides/steer-current-turn.gif)

Learn more: [Follow the work and open referenced files in Reader](docs/en/read-a-file.md) · [Obsidian guide](docs/en/obsidian.md) · [Steer a working agent mid-turn](docs/en/steer.md).

</details>

<details>
<summary><strong>5. Switch screen, browser & reasoning effort mid-turn</strong></summary>

Whether an agent runs on Claude Code, Codex, dsh, Hermes, or Antigravity—on macOS or Windows—you can adjust screen access, browser mode, and reasoning effort mid-conversation from the same controls. Start with permissions `Off` while inspecting code and planning, then enable `View` / `Control` or a browser only when needed and turn it back off afterward.

- **Switch Computer use and Browser across all five harnesses (automatic restart keeps your context)**: Change **Computer use** (`Off` / `View` / `Control`) and **Browser** access from the agent details. ORRERY restarts the agent automatically and resumes the same verified conversation (excluding persistent bots, Codex App, and switching Claude Code to ego lite on WSL resume).
- **Switch models and providers mid-conversation**: See “10” below ([guide](docs/en/switch-model.md)).
- **[Adjust reasoning effort on the fly](docs/en/usage.md#change-reasoning-effort-while-running) (live, no restart)**: Dial reasoning effort up for a hard step or down for quick checks **without stopping or restarting** the running agent (supported on Claude Code, Codex, Antigravity, and eligible `dsh` and `Hermes` models on both desktop and phone).
- **Three browser modes, same controls on Mac and Windows**: Pick **Temporary** (an isolated profile in Chrome, Chromium, Brave, Edge, or Vivaldi that does not carry over cookies), **My Browser** (Chrome, Brave, or Edge on both macOS and Windows), or **ego lite** (an agent-dedicated browser). On Windows, ORRERY and agents run inside WSL2 while Cua Driver, ego lite, and the browser used for My Browser live on Windows (Temporary runs inside WSL2).

![After confirming a permission change, the same node shows Restarting until the agent resumes](docs/images/guides/mini-graph-restart.gif)

Learn more: [Screen and browser setup](docs/en/screen-and-browser-setup.md) · [Computer use](docs/en/computer-use.md) · [Browser and computer use details](docs/en/delegation.md#browser-and-computer-use-what-is-reachable-and-what-a-person-does) · [Change reasoning effort while running](docs/en/usage.md#change-reasoning-effort-while-running) · [See agent details and restarts in the Mini Graph](docs/en/inspect-mini-graph.md).

</details>

<details>
<summary><strong>6. Steer your team from your phone or tablet</strong></summary>

Keep your agents moving while you are away from your desk. Open ORRERY in any phone or tablet browser, or use the app on Android.

- Switch between **`Orbit`**, **`Worktrees`**, and **`Activity`** (per-agent status and inline Mail excerpts) from the bottom dock, open usage from the top rings, adjust **`Demo mode`**, text size, usage rings, notifications, and pen wheel sound in Home **⋯** → **`Settings`**, and close individual split panes with **×**
- Open approval and question cards straight from phone notifications so children never stay blocked while you are out
- Read formatted turns, diffs, and referenced files, draw on a file with your finger to ask for a change, or **steer** and interrupt an active agent mid-turn without waiting
- Swipe through stickers and answer with choice buttons, **OK**, or text (images and files can be attached), and open attached Word, PowerPoint, Excel, HTML and 3D files in place
- [Switch to another model or provider](docs/en/switch-model.md#switch-on-your-phone) mid-conversation
- Tap the phone icon (**`Call`**) to [talk with an agent](docs/en/voice.md#talk-in-reader-on-your-phone)
- Runs privately over **Tailscale**—accessible only from your own Tailscale account

The **[Android app](docs/en/android.md)** (Android 12 or later) connects when you scan the QR code in **Settings → Phone** on your computer. Voice conversations continue with the screen off, and you get a notification when an agent needs a reply.

[iPhone and iPad · Web Push and building the prototype in Xcode](docs/en/ios.md)

<img src="docs/images/guides/queued-current-turn-mobile.en.gif" width="260" alt="Press the lightning button on a waiting bubble in the phone Reader, and it joins the current turn (waits shortened)">

Learn more: [Use ORRERY on a phone](docs/en/mobile.md) · [Android app](docs/en/android.md) · [Steer a working agent mid-turn](docs/en/steer.md).

</details>

<details>
<summary><strong>7. Let agents bring decisions to you—and reply on your own schedule</strong></summary>

While agents collaborate on their own, ORRERY isn’t always in front. Until now, you had to check in and ask, “Where are things?” With desktop stickers, agents reach out when a decision is needed and cards stay until you reply or click `×`. Step away, go out, or start your morning, and the pending decisions are lined up at a glance to clear together. Even while you work in another app, stickers float to the front without stealing focus, so they work for quick, in-the-moment replies too, on **Mac**, **Windows**, and your **phone**. [Watch the demo](docs/images/guides/desktop-stickers.en.gif)

- **They wait until you are ready**: Stickers never steal focus from your active app and do not expire on a timer, sleep, or display/Space changes. Drag a portrait to reorder cards, pull sideways to detach and snap them together, or fold the stack into an edge count badge with the header button (drag the badge anywhere on screen, or click it to restore positions and drafts). Folding or clicking `×` never answers or approves anything—handle approvals in Reader.
- **Reply on the spot when you return**: Open a card, type or dictate (**`Dictate reply`**) your answer, and send with Return / Enter (or the send button; pressing Enter to confirm Japanese or other IME input does not send). Stickers also support choice buttons (`Pick one:` / `Pick any:`) and a one-tap **OK** button, and work even with the agent’s tab closed or while **Demo mode** (which masks names and text for screen sharing) is on. You can also attach files on Mac and on your phone (attachments are disabled on Windows stickers). If you still use the older Mail setup, complete the [Mail cutover](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/instance-scope-cutover.en.md) to enable replies (and attachments on Mac).
- **Reply from your phone**: While you are out, swipe through stickers in the phone Reader and answer with the same buttons or text (requires **Send from phone**).
- **Open attached files on the spot**: Click a file name on a sticker to preview it in ORRERY. For types it can’t preview, the folder opens instead. `.md` files in an Obsidian vault also get **Open in Obsidian** (Mac and Windows). On a sticker from another computer, it opens your own copy when a vault of the same name here holds the same note.
- **Ask for an answer on a sticker too**: Pick `/sticker` (`$sticker` in Codex) in ORRERY’s composer and ask your question. The conclusion arrives on a sticker while the full answer stays in chat.

On Windows, stickers appear only when the Windows ORRERY app is running and the sender is verified. When the app isn't running, you get a regular notification. Stickers delivered from another machine over [Peer Mail](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/peer-mail.en.md) also take replies on Mac and Windows, and open attached images and documents ([when attachments open](docs/en/computer-use.md#group-questions-on-the-desktop)).

See [how stickers work on Mac and Windows](docs/en/computer-use.md#group-questions-on-the-desktop).

</details>

<details>
<summary><strong>8. Command every machine hands-free by voice with OpenAI dot &amp; Meta Muse</strong></summary>

Connect OpenAI dot or Meta Muse to ORRERY to **control every agent across all your machines from your phone using only your voice—completely hands-free.** Even when you are away from your desk—or in a lab wearing gloves where you cannot touch a keyboard or screen—your assistant sees which agents are running across your paired computers, sends ORRERY Mail directly to any permitted orchestrator, local LLM, or Obsidian-backed agent, and brings the results back to you. [Watch demo](docs/images/guides/dot-commander.gif)

- **See every machine and direct any agent hands-free**: Inspect running agents across paired machines with `orrery_list_agents` and send ORRERY Mail to any permitted local or `@name@machine` agent across Claude Code, Codex CLI, dsh, Hermes, and Antigravity.
- **Two personal AI commanders over the same opt-in MCP gateway**:
  - **OpenAI dot**: Connects over OpenAI Secure MCP Tunnel with MCP Events (signed webhooks), so replies can notify you automatically—ask agents to put the conclusion in the subject line.
  - **Meta Muse**: Connects as a Custom Connector over Streamable HTTP with `Authorization: Bearer` authentication (e.g., via Tailscale Funnel or a Named Cloudflare Tunnel) and checks replies via `orrery_read_inbox` (on demand or on Muse's schedule).
- **Voice control tied directly into Planetarium**: Both dot and Muse appear as first-class agents in the Agents list and Mini Graph (Planetarium / Lineage), with dedicated badges and optional custom avatars via `AGENTSTACK_PORTRAITS_DIR`, so you can watch comets trace work from your voice request across machines and back.
- **Opt-in with strict boundaries**: Active only when explicitly configured in `legacy` mode. `scope_policy` restricts roster visibility, outgoing Mail, and automatic notifications per agent and machine; push notifications carry only metadata such as the sender and subject (bodies are read on demand via `orrery_read_inbox`), backed by send rate limits, signed webhooks, Host allow-listing, SSRF protection, and instant `pause`.

**Examples in practice:**
- **Hands-free lab and bench workflow**: Without taking off your gloves, ask your experiment-planning agent how many grams of each reagent to weigh, then describe an unexpected observation aloud so a literature agent on another PC searches past papers in Obsidian and reports matching cases and next steps back by voice.
- **Multi-machine synthesis on the go**: While commuting or between meetings, speak a question to dot or Muse so an orchestrator has local LLMs on your home Mac and Windows PC debate and verify it, returning only the distilled conclusion.

See [OpenAI dot Commander](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/dot-commander.en.md) and [Meta Muse Custom Connector](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/muse-connector.en.md) for setup and security details. *(The demo GIF overlays explanatory voice waveforms and comets onto a fictional three-machine Planetarium.)*

</details>

<details>
<summary><strong>9. Talk naturally with any AI model or local LLM—with live barge-in (Dictation &amp; Converse)</strong></summary>

**Talk directly with any agent—Claude Code, Codex, Gemini, DeepSeek, OpenCode Go, or your own local LLM.** Click the microphone in the composer to start **Dictation** (voice-to-draft, with optional Auto-send and read-aloud). The gear to its right switches to **Converse** (continuous hands-free voice conversation). [Watch demo](docs/images/guides/voice-converse.en.gif)

- **Voice conversation with every model and paired machine**: Unlike single-vendor voice assistants, Converse works across all five supported harnesses—including local LLMs and agents running on paired remote machines.
- **Interrupt naturally by speaking (live barge-in)**: Speak over an agent's spoken reply to stop playback immediately and send your interruption from the very first word (when browser echo cancellation is unavailable, press `Esc` to interrupt).
- **Japanese and English speech** runs locally by default. Japanese is recognized with Kanaria (ORRERY asks once before the ~350 MB download the first time you speak Japanese) and English with Whisper. Playback uses chibi-tts for Japanese and Phonon for English. Switch Japanese recognition back to Whisper in Settings → Voice. Selecting another Voice machine sends microphone audio and original reply text to that computer.
- **Talk to the agent in view**: Converse follows the center pane, and reads replies from other panes in order, each after the agent’s name.
- **50 scientist voices (optional, Japanese & English)**: Agents with names such as `BoldDarwin` each speak in their own invented synthetic voice in Japanese and English (downloaded per language; [how to turn them on](docs/en/voice.md#use-the-scientist-voices-optional)).
- **Call an agent from your phone**: With recognition and playback set up in cockpit, Dictation and the phone-call **Converse** (`Call`) work from Reader on a phone or iPad. You can send text and images during a call. In the [Android app](docs/en/android.md), the conversation continues with the screen off.
- **Talk from a CPU-only machine using a GPU PC**: Select a GPU computer as the Voice machine, and even a CPU-only laptop can talk using that computer's GPU for transcription and playback. Voice is relayed over the existing Peer Mail authentication, with no extra ports.
- **A composer that stays out of the way**: While in Converse mode, the composer folds down cleanly and expands the moment you start typing or attach files. Reader hides raw voice tags and marks spoken turns with a subtle microphone badge.

**Examples in practice:**
- **Fast spoken brainstorming and steering**: Think out loud with an orchestrator, interrupt mid-explanation with "let's go with option B instead," and turn the decision straight into delegated work.
- **Private offline voice chat with a local LLM**: Discuss sensitive notes or local datasets hands-free with a local LLM while keeping both inference and speech 100% on-device.

See [Dictate a draft or talk to an agent](docs/en/voice.md) for setup, model downloads, and controls.

</details>

<details>
<summary><strong>10. Switch to another model or provider mid-conversation</strong></summary>

When a usage limit runs out, or another AI suits the next step better, switch without setting up a new agent. Move between any of Claude Code, Codex, Antigravity, dsh, and Hermes while the name, parent, ORRERY Mail, and working folder stay the same. [Watch the demo](docs/images/guides/switch-model.en.gif)

- **Pick from the model name**: Click the model name above the conversation or on the detail card, or **`Switch model`** when a usage limit is reached. Choose the next model and press **`Use`**.
- **Nothing changes until you send**: The **`Next`** line above the composer shows how many messages go along and what changes in approvals and sandboxing. The switch happens with your next message, and you can undo it until then. On this computer, when the same conversation route can be reopened, you can also adjust **Access**, **Browser**, and **Screen** inside the model list, and resume stopped agents with **`Resume`**.
- **How much goes along depends on where you switch**: On the same harness and provider, the full conversation stays if it fits the new model. Otherwise the first instruction and an excerpt of recent messages go along. You can still scroll back through the earlier conversation in Reader.
- **The same on your phone**: Tap the model name in the phone Reader and follow the same steps.

<img src="docs/images/guides/switch-model-phone.en.gif" width="260" alt="In the phone Reader, choose another provider from the model name, check the Next line, and send; the new model’s reply continues below the earlier conversation">

Learn more: [Switch models and providers mid-conversation](docs/en/switch-model.md).

</details>

<a name="file-comments"></a>
<details>
<summary><strong>11. Draw on a file and ask your agent to change it</strong></summary>

Open a file in Reader—or a pasted screenshot in the composer—draw on it or circle a figure, and write “move the legend to the right.” The picture goes along with your words. **Use it on Mac, Windows (WSL2) or Linux, or on a phone or tablet with sending enabled.** Drawings on pasted screenshots and PDFs sync between desktop and phone/tablet within the same local conversation; on touch screens, tap with two fingers to Undo and three fingers to Redo, and your active pen tool is remembered across sessions.

![Send three notes together on a Moon watch PDF, then mark an Excel range, a map, a PowerPoint slide, a 3D model, Word, HTML, Markdown and video to see what changes.](docs/images/guides/file-feedback.en.gif)

![Add a bridge to a map, extend a 3D telescope hood and send three notes on a poster for the same stargazing event](docs/images/guides/file-feedback-details.en.gif)

The demo shortens the waits. For the telescope at the top, the agent received the slide with the sketch and built the render in Blender. To do the same, the agent’s computer needs a 3D tool.

![A PDF with the pencil on and the pen wheel open in the margin. The legs of a telescope are circled in red, and comment 1 is in the draft on the right](docs/images/guides/pen-wheel.en.png)

**Problems it solves**

| Problem | What you can do in ORRERY |
| --- | --- |
| Explaining “which part” takes longer than the request | Select text or draw a box. The location and quote go along with your comment. Use the pen to show a shape or direction |
| Several places need changes | Send several comments together. Supported recipients can take comments on different files in one message. |
| After an update, you have to hunt for what changed | Keep the file open and changed text or cells turn yellow (see the table below) |
| A moment in a video or a 3D shape is hard to put into words | Video notes carry the time or a time range and a crop. 3D notes carry the position and viewing angle, plus any distance, hole diameter or section you measured |
| A file needs your review while you’re out | Open it on your phone, mark it and reply on the spot |

**How to use it**

1. Select a file chip in the conversation. To review a file you already have, ask the agent to show it to you and a chip appears.
2. Select the pencil, mark a spot and write a comment. The small round button opens a pen, highlighter and brush. Excel has no pen, so select the cells first. You can also dictate when a microphone is available.
3. Repeat for each change. You can edit or remove notes until you send them.
4. Add an overall request in the message box if you need one, check the recipient and select **Send**.
5. Look at the updated file. If something still isn’t right, mark it and send again.

**Examples**

- **Reports and papers (Word, PDF, Markdown)**: Mark three paragraphs with “add evidence,” “shorten this” and “connect this to the previous paragraph,” then send once. [Listen](docs/en/voice.md) to long documents as you review.
- **Slides (PowerPoint, HTML)**. Box a figure and ask to move it right. In HTML, use **Select area** to draw the box. On a computer, you can edit HTML text in place.
- **Estimates and equipment lists (Excel)**: Select a range and ask to recalculate it for 20 people.
- **Posters and photos (images)**: Box three spots to send your wishes for the title, colors and spacing together.
- **Video**: Pause at a scene, box the title and ask to make it bigger. Select a time range on the bar below and ask to keep a caption one second longer.
- **3D-printed parts (STL, OBJ)**: Measure a hole and ask on that value to widen it by 2 mm. (The numbers on screen carry no unit.)

**Supported files and limits**

The last two columns show what turns yellow when the agent updates the open file.

| Type | Extensions | File limit for notes | Desktop highlights | Phone highlights |
| --- | --- | --- | --- | --- |
| Word and PowerPoint | `.docx` `.pptx` | 16 MiB | Text and figures | Text |
| Excel | `.xlsx` | 16 MiB | Cells | Cells |
| PDF | `.pdf` | 16 MiB | Text and figures | Text |
| Markdown | `.md` `.markdown` | 131,072 chars | Text | Text |
| HTML | `.html` | 8 MiB | Text | — |
| Still images | `.png` `.jpg` `.jpeg`<br>`.webp` `.gif` | 32 MiB<br>64 megapixels | — | — |
| Video | `.mp4` `.mov` `.webm` | 512 MiB | — | — |
| 3D | `.stl` `.obj` | Desktop 80 MiB<br>Phone 4 MiB | — | — |

“—” means changes aren’t highlighted. Open the updated file in the reply. A relay from another computer limits each response to 16 MiB, so some files within these limits may still fail to open.

- **Office** support covers only the three formats above. Word and PowerPoint need LibreOffice on the computer holding the file. Excel needs it only to recalculate formulas with no saved result.
- On desktop only, you can edit **HTML** text that matches a unique passage in the source. **Animated GIFs** are view-only. Video requires playback support on your device.

[Controls and limits by format](docs/en/read-a-file.md)

</details>

---

## Supported agents & platforms

| Category | Support |
| --- | --- |
| **CLIs & harnesses** | **Claude Code** · **Codex** · **[Gemini (Antigravity)](docs/en/antigravity.md)** · **[dsh / Hermes](docs/en/native-setup.md)** (OpenCode Go, DeepSeek, local LLMs) |
| **Models & providers** | Claude · OpenAI Codex · Gemini · DeepSeek · OpenCode Go · Local LLMs (authenticated compatible APIs — see the [installation guide](docs/en/install.md)) |
| **Supported OS** | **macOS** · **Windows** (uses WSL2 under the hood) · **Linux** (Ubuntu 24.04+) (cross-machine pairing verified live across two Macs and one Windows PC in all six directions) |
| **Phones & tablets** | **Browser**: works on any phone or tablet with nothing to install · **[Android app](docs/en/android.md)**: Android 12 or later (calls with the screen off, notifications). Both need [Phone access](docs/en/mobile.md) on your computer and Tailscale. Notifications are Android only |

No Claude or ChatGPT subscription is required—you can start with **OpenCode Go, DeepSeek, or a local LLM** alone.

| Recommended tools (optional) | What you can do |
| --- | --- |
| [Cua Driver](docs/en/computer-use.md) | With **View**, agents can see your screen. With **Control**, they can also click and type. |
| [ego lite](docs/en/screen-and-browser-setup.md) | Give agents a dedicated browser with separate profiles for signed-in and signed-out browsing. |
| [Tailscale](docs/en/mobile.md) | Check agents' progress and send instructions from a phone [browser](docs/en/mobile.md) or the [Android app](docs/en/android.md) while away from your computer. |

On Windows, install Cua Driver and ego lite on the Windows side.

---

## Get started

Run one command in a terminal on macOS, Windows (Ubuntu in WSL2), or Ubuntu 24.04 or later:

```bash
curl -fsSL https://raw.githubusercontent.com/gyroid-eth/orrery/master/scripts/get.sh | bash
```

**Settings and background services are never changed without your approval.** After fetching the repository, the installer prints its full plan and waits for you to type `yes` before configuring or starting anything. Fresh ORRERY Mail installs initialize directly in **instance scope** (the new single-roster mode that supports pairing across machines).

1. **Prerequisites**: Python 3.11+, `git`, `tmux`, and `curl` (if anything is missing, the installer explains how to install it and stops safely)
2. **Review the plan & type `yes`**: inspect exactly what will be installed before confirming
3. **Open the screen**: visit the URL printed at the end (default `http://127.0.0.1:8791/cockpit.html`) to launch **[Your first flight](docs/en/first-flight.md)**, an interactive walkthrough from starting your first agent to reading Mail
4. **Recommended: screen control and a dedicated browser**: Installing [Cua Driver and ego lite](docs/en/screen-and-browser-setup.md) lets agents see and operate app windows and check web pages in a dedicated browser; the guide covers macOS and Windows (WSL2). ORRERY works without them — those features simply stay Off.

> **Prefer to let an AI agent install it for you?**
> Hand your existing Claude Code or Codex agent the [agent-assisted installation instructions](docs/en/install-with-agent.md).
>
> **Switching an existing `project scope` (legacy) installation to `instance scope`?** Normal updates preserve your existing scope. Follow [Switch from project scope to instance scope](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/instance-scope-cutover.en.md) (includes a self-contained runbook an agent can execute and resume).

If you’re already signed in to the Claude Code or Codex CLI, you can start immediately. See the guides for [Gemini](docs/en/antigravity.md), [OpenCode Go, DeepSeek, and local LLMs](docs/en/native-setup.md), [phone access](docs/en/mobile.md), and [Obsidian](docs/en/obsidian.md), or the [installation guide](docs/en/install.md).

---

## How it works

ORRERY spans two repositories. This repository provides the **cockpit** UI; [ORRERY Telemetry](https://github.com/gyroid-eth/orrery-telemetry) handles agent status observation, **ORRERY Mail** (including opt-in mutual-TLS **Peer Mail** across paired machines), and the installer. Because every agent runs inside `tmux` on its host machine, closing your browser never interrupts their work.

![The cockpit and Telemetry are two views of the same agents](docs/images/cockpit_telemetry_relation.svg)

---

## Learn more

Start with the numbered [cockpit map](docs/en/cockpit-map.md) to orient yourself, or jump straight to a guide:

- [Choose a guide by task](docs/en/README.md#choose-a-task)
- [Search past conversations across harnesses (`orrery-find`)](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/hooks.en.md#find-past-conversations-with-orrery-find)
- [Cockpit map](docs/en/cockpit-map.md)
- [Install, update, or uninstall](docs/en/install.md)
- [Configuration and stored data](docs/en/configuration.md)
- [Troubleshooting](docs/en/troubleshooting.md)
- [System architecture map (`orrery` / Telemetry)](docs/en/SYSTEM_MAP.md)
- [Architecture overview](docs/en/ARCHITECTURE_OVERVIEW.md)

## Community projects

- [KMYsqHRK/orrery-windows](https://github.com/KMYsqHRK/orrery-windows) — A native Windows implementation independently developed and maintained by `@KMYsqHRK` (no WSL2 required; official Windows support remains Ubuntu on WSL2).
- [sxdxmx/orrery-board](https://github.com/sxdxmx/orrery-board) — A bulletin board for teams of agents by `@sxdxmx`: a roster, a plan, rounds and a read-only viewer built on ORRERY Mail topics. It is an add-on that leaves ORRERY unchanged and uses only the public Mail and dashboard interfaces; it is developed and maintained as a separate repository (the author tests on macOS only).

## Security and privacy

The cockpit listens only on `127.0.0.1` and does not accept direct connections from other machines. It does not authenticate requests from the same machine, so use it on a machine where you trust the programs that run. Cross-machine **Peer Mail** is off by default (opt-in) and accepts only explicitly paired peers verified with pinned mutual TLS certificates.

Terminal history is stored in `~/.orrery/history`. The browser keeps drafts and the last 50 messages you sent. Before working with sensitive information, check [what data is stored](docs/en/configuration.md#stored-data-and-privacy).

## License

This repository uses the **Apache License 2.0 with the "Commons Clause" License Condition v1.0**, with the exception of portrait images (see “Third-party components” below). It is source-available and does not meet the OSI definition of open source. See [LICENSE](LICENSE) for the full text. © 2026 gyroid.

- **Without permission**: use it (including for work at a company), modify it, port it, fork it, distribute it at no charge, and build plug-ins or services.
- **Permission required (selling)**: selling the software, or a product or service whose value derives entirely or substantially from it (including paid hosting, paid support, or consulting). To ask for permission to sell, contact the maintainer (gyroid) on GitHub.
- **No warranty**: no support is promised.

Versions distributed so far remain under the PolyForm Perimeter License 1.0.1.

## Third-party components

ORRERY integrates with ORRERY Telemetry, `tmux`, `xterm.js`, and other components. This repository does not contain the ORRERY Mail code. See [ORRERY Telemetry](https://github.com/gyroid-eth/orrery-telemetry) for the ORRERY Mail license and third-party notices.

The portraits in `assets/portraits/` and `assets/portraits_64/` are outside the scope of the Apache License 2.0 with the Commons Clause License Condition v1.0. See [CREDITS.md](CREDITS.md) for each image’s license (public domain, CC0, CC BY 4.0, or CC BY-SA 2.0 / 4.0), author, source, and modifications. Modified CC BY-SA images use the same CC BY-SA license. Portraits missing from the manifest or CREDITS are not considered cleared for distribution. The 50 pixel-art portraits in `assets/portraits_px/` were generated by gyroid using ChatGPT (OpenAI image generation) from text prompts alone. No photographs were used as inputs. These images are distributed under the same terms as the repository (Apache License 2.0 with the Commons Clause License Condition v1.0).

## Report a problem

Report problems in GitHub Issues. Include steps to reproduce, the ORRERY and ORRERY Telemetry startup logs, and the result from `/telemetry/health` to help narrow down the cause.
