# Switch models and providers mid-conversation

[日本語](../switch-model.md) · [README](../../README.en.md) · [Documentation index](README.md) · [Usage](usage.md) · [Use ORRERY on a phone](mobile.md)

Move a running agent to another model or provider (Claude Code, Codex, Antigravity, dsh, or Hermes) while keeping the same name, parent, ORRERY Mail identity, and working folder. Update both cockpit and Telemetry to use this feature.

![Pick another provider from the model name in the conversation header, check the Next preview above the composer, and send to see the new model reply directly beneath the earlier conversation](../images/guides/switch-model.en.gif)

*The wait is shortened.*

## Switch on Desktop (Cockpit)

1. Open a running agent and click one of the following:
   - The model name in the conversation header (`Switch model`)
   - The model name in an **Agents** list or **Mini Graph** detail card
   - **`Switch model`** next to `Usage limit reached` above the composer when quota runs out
2. The New agent model picker opens on the current provider, model, and effort. On this computer, when the same conversation route can be reopened (Telemetry API 86+ with `reconfigure_v1`), a collapsible permissions panel below the list also lets you adjust **Access** (`Standard` / `Auto review` / `Full access`, or `Workspace` on dsh), **Browser** (`Off` / `Temporary` / `Personal` / `Ego`), and **Screen** (`Off` / `View` / `Control`).
3. Choose the destination and press the action button:
   - **Model switch only (legacy route)**: Click **`Use`** to display the **`Next`** preview row above the composer showing how many messages will carry over (`All N messages go to …` or `Last N of M messages go to …`) and any changes to approvals, sandbox, or tools. Click the undo button (`Keep <current model>`) to cancel.
   - **Reconfigure or resume on the same conversation**: When no permission expands, click **`Restart once`** (or **`Resume`** when stopped). When a permission expands, click **`Review changes`** to inspect the before/after summary, then choose **`Restart once`** / **`Resume`** (or **`Cancel`**).
4. When the `Next` preview row is shown, send your next message to switch (send empty to continue from where the agent stopped). While switching, the row shows `Switching to <model>, 0:00`. When the agent is idle, expect the reply about 10 to 30 seconds after you send, depending on the computer and the model.

## Switch on your phone

Requires **Phone access** and **Send from phone** in Cockpit **Settings → Phone**.

1. Open a running agent in the phone Reader and tap the model line under the heading to open the detail sheet.
2. Tap the model button (`›`, `Switch model`)—or tap **`Switch model`** next to `Usage limit reached` above the composer when quota runs out.
3. Choose the target model and effort, then tap **`Use`** to display the **`Next`** preview row above the composer (tap `↩` [`Keep <current model>`] to cancel). When changing permissions on mobile, the screen row is labeled **`Computer use`**, `dsh` also shows **`Standard`**, and the confirmation button reads **`Apply changes`**.
4. Send your next message to switch (send empty to continue from where it stopped).

<img src="../images/guides/switch-model-phone.en.gif" width="300" alt="In the phone Reader, pick another provider from the model line under the heading, check the Next preview, and send to see the new model continue beneath the earlier conversation">

*The wait is shortened.*

## Common situations

- **When usage limits are reached or approaching**: `Usage limit reached` and **`Switch model`** appear above the composer. You can switch to another model or provider with your next send even while the usage-limit menu remains open (if a confirmation prompt is active, send again after confirming to start the switch). You can dismiss Antigravity's usage-limit menu and Codex's `Approaching rate limits` reminder with **`Close`** without changing models or future reminder settings (use the terminal for purchases or other menu options).
- **When the parent computer is offline**: For a remote agent whose parent lineage is already recorded and matched to existing Mail, you can still switch models while its parent computer is unreachable (switches are still refused if the parent computer responds and reports the parent missing, retired, or different).
- **Sending while the agent is replying**: If you send while the `Next` preview is active and the agent is busy, the row changes to `After this reply, …`. ORRERY lets the current reply finish without interrupting it and switches automatically afterward. Clicking `Keep <current model>` before the switch starts puts your message back in the draft.
- **If the switch fails**: If launching the new model fails, or the agent closes right after opening, ORRERY leaves the earlier record untouched, reopens the original conversation, and keeps your text. If it cannot reopen, it asks you to Resume. If it says your message may not have arrived, check the conversation before sending again. If the page reloads mid-switch, your draft returns too. Check the terminal or Reader before sending again to avoid duplicates.
- **Demo mode**: Demo hides configured words on screen only. Switching works the same way while Demo is on.

## What carries over and what does not

| Item | Same harness and provider, another model | Anything else |
| --- | --- | --- |
| **Name, parent, Mail, working folder** | Preserved | Preserved |
| **Conversation text** | Full conversation kept if it fits within 80% of the new model's context window | Excerpt of the first message and newest turns, up to 20% of the new window (90 KB at most; key-like strings masked as `[hidden]`; inspect older turns with `orrery-find --agent <name>`) |
| **Reader history** | Continuous | Reader still scrolls back into turns from before the switch |
| **Reasoning effort** | Chosen effort carried over | Opens with the selected effort (or the new model's default) |
| **Tool outputs** | Part of the resumed session | Not included in excerpts (the new model re-reads files or other Mail it needs), except the first Mail (task) from the agent's parent, which is carried over unless it is too long |
| **Launch tools (screen / browser)** | Kept | If the target cannot use one of them, all the tools chosen at launch are dropped (`Fewer tools` shown in preview) |
| **File reservations** | Active reservations are released (`Releases N file reservation(s)` shown in preview) | Same |
| **Mail arriving during the switch** | Delivered by normal notification | Unread Mail count is noted to the new model so it can call `fetch_inbox` |

The left column applies when the conversation fits within 80%. If it does not, or its length or the window is unknown, a model-only change follows the right column too.

## Approval/sandbox warnings and ineligible agents

### What changes appear in the preview row

When protections change on the target model, the preview row after **`Use`** flags them explicitly:

| Preview badge | Meaning |
| --- | --- |
| **`No approval prompts`** | The target acts without asking you first (for Claude Code, whether it prompts depends on that computer's Claude Code settings) |
| **`No sandbox`** | The target can reach files outside its working folder |
| `Releases N file reservation(s)` | N held file reservations will be released |
| `Fewer tools` | The tools chosen at launch are not carried over |

Switching an agent that had approvals, a sandbox, or both onto `dsh` automatically launches `dsh` in Workspace mode (`workspace-write`). If the agent's state or the list of changes differs by the time you send, ORRERY stops without closing the agent and asks you to check again.

### Agents that cannot be switched

| Agent | Behavior |
| --- | --- |
| **Stopped agents** | On this computer, stopped (`gone` / `retired`) agents with `reconfigure_v1` support and a verified conversation can be resumed from the model sheet with **`Resume`** (changing model, effort, or permissions). Otherwise use `agentstack-resume <name> --model <model>` for another model on the same harness, and add `--provider <provider>` for another provider (plus `--harness` for dsh and Hermes) |
| **Persistent agents (`persistent`) & terminal-less agents** | Cannot switch (including external Hermes gateways outside `tmux`) |
| **Agents without a verified record or Mail registration** | Cannot switch (refused with `No verified conversation` or similar) |
| **Agents with a half-written message in the terminal** | Refused without closing. Send or clear that text first |
| **Agents with another action in progress** | Wait until start, restart, exit, or another switch finishes |
| **Agents on an offline paired computer** | Wait until the computer reconnects |

For CLI usage (`agentstack-resume <name> --provider <provider> --model <model>`, `--check-only`) and full API details, see [Continue on another provider (Telemetry API)](https://github.com/gyroid-eth/orrery-telemetry/blob/master/docs/api.en.md#continue-on-another-provider).
