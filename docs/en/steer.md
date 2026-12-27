# Mid-turn Steer

Send a single-line plain-text course correction or follow-up to one **working** agent without waiting for its current turn to finish.

Because the host resolves the active harness and its confirmation key, you can redirect work in progress instead of fully stopping the turn with **Esc** or the stop button (■).

## On Desktop (Cockpit)

1. Open one working agent on a supported harness and write a single-line plain-text message (up to 4,096 bytes UTF-8) in the composer.
2. Open **Send options** (the downward chevron left of the send button) and choose **Current turn**.
3. When the terminal consumes the draft, Cockpit shows `Terminal accepted for <name>`.

![Choose Current turn from Send options, and Terminal accepted appears when the terminal takes it](../images/guides/steer-current-turn.gif)

By default, **Settings → Terminal → Composer send options** is set to **One-shot**: choosing **Current turn** sends that one message to the active turn and leaves the send button and **Enter** on normal send (**Queue**).

![The Send options menu with Queue and Current turn](../images/guides/steer-current-turn.png)

To keep steering during the same turn, switch **Composer send options** to **Mode toggle**. Choosing **Current turn** keeps the send button and **Enter** on **Send to current turn** until the agent returns to waiting, you switch agents, or you choose **Queue** again.

### Steer a waiting bubble

When you send one line of plain text with normal send (**Queue**) to a single working **Codex CLI**, **dsh** or **Antigravity CLI** agent, the prompt goes into the harness's own queue. In the Reader, the newest waiting bubble that matches the end of the terminal's queue gets a lightning button (**Send queued message to the current turn**). Press it to move that prompt from the queue into the current turn. Older bubbles, and bubbles that no longer match the queue, have no button.

The lightning button also stays hidden when the last word contains `@` in Codex or dsh, or `The lightning button also stays hidden when the last word contains `@` in Codex or dsh,  in Codex. This avoids opening a completion menu. The message stays queued until the current reply finishes.

![Press the lightning button on a waiting bubble, and Sent to the current turn appears](../images/guides/queued-current-turn.gif)

The result is one of `Sent to the current turn` (it entered the current turn), `Queued message changed` (the queue had changed, so nothing was sent) or `Delivery unconfirmed. Check the terminal.` (it could not be confirmed; check the terminal). It also works for an agent on another computer through the relay (that computer needs the same update).

## On Mobile (phone or tablet)

Mobile Steer requires **Phone access** and **Send from phone** (Terminal input) in Cockpit **Settings → Phone**, plus a bridge and Telemetry relay that both support Steer (older versions keep Steer hidden).

1. Open the working agent's Reader (**Conversation** or **Terminal**) and write a single-line plain-text message (up to 4,096 bytes UTF-8) in the bottom input.
2. Choose current-turn sending (Steer) to open the confirmation screen, verify the send mode, recipient, and exact text, and confirm once (confirmation expires after 30 seconds; use **Edit** to return to the draft).
3. If the outcome could not be confirmed, **Outcome unknown** stays visible without resending automatically. Use **Check receipt** to query the status.

The phone Reader puts the same lightning button on a waiting bubble sent to a working Codex CLI, dsh or Antigravity CLI agent. Press it to move that prompt into the current turn. Sends with attachments or a reference have no button. With an older backend, the phone sends normally instead.

![Press the lightning button on a waiting bubble in the phone Reader, and the terminal receives it](../images/guides/queued-current-turn-mobile.gif)

## How Steer differs from normal send and ORRERY Mail

| Method | When to use it |
| --- | --- |
| **Steer (Current turn)** | Dedicated path for one plain-text line to one busy agent. Does not handle attachments, references, commands, multiple recipients, approvals, questions, or interrupts, and never falls back to normal send on timeout. |
| **Normal send (Queue)** | Ordinary prompts to waiting agents, plus multiline drafts, attachments, **Reference Reply**, `/` or `$` commands and skills, and multi-recipient sends. Sending while busy follows each harness's normal input behavior (for example, busy Hermes interrupts by default). |
| **ORRERY Mail** | Autonomous agent-to-agent requests, reports, and recorded threads. Automatic notifications wait for an eligible harness state. |

## When Steer is unavailable or refused

If **Send options** is hidden or **Current turn** cannot be chosen, check these requirements. Hover over **Send options** to see why the current draft cannot use it.

- **Supported harnesses**: Only working panes running **Claude Code**, **Codex CLI**, **dsh**, **Hermes**, or **Antigravity CLI** (hidden when waiting, on standalone `gemini`, or on agents without a terminal).
  - **Antigravity CLI**: Ordinary panes without a live host integration observing the active mode, default submit bindings, and empty queue safely refuse Steer.
  - **Codex CLI**: Unavailable while Plan, compacting, queue, or selection screens are visible.
  - **Claude Code**: Delivered at a tool boundary when available; Claude may defer the input depending on state.
  - **Hermes**: The host sends `/steer <text>` automatically, so do not type `/steer` yourself.
- **Draft limits**: Single-line plain text only. Use **Queue** for multiline drafts, messages over 4,096 bytes, text starting with `/`, `!`, `$`, or `>`, control or invisible formatting characters, file attachments, **Reference Reply**, or multiple recipients.
- **Terminal state**: Unavailable while a terminal question or approval prompt is open, or while an agent action (such as start, restart, or exit) is in progress.
- **If the current turn is unavailable**, the composer switches to **Queue** when the terminal refuses before pasting and the destination still matches. Claude may read queued messages during the current turn. For a busy Hermes agent, the composer keeps your draft because normal input can interrupt work depending on the agent's settings. If the turn has ended, the composer sends normally. `Queued · check in Terminal` means the Reader could not verify the queued text for the lightning button.
- **If delivery is uncertain**, the composer does not retry. For `Not confirmed` or **Outcome unknown**, check the terminal for a draft or a delivered message before sending again. If **Send as queue** appears, check the terminal before pressing it.

[日本語](../steer.md) · [Cockpit map](cockpit-map.md) · [Prompt composer reference](usage.md#prompt-composer) · [Use ORRERY on a phone](mobile.md) · [Host protocol (developers)](composer-steer.md)
