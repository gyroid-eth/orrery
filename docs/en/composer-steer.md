# Composer Steer host protocol

[日本語](../composer-steer.md)

Steer sends one single-line plain-text message to one busy pane. The host resolves the active editor and the confirmation key. The existing send, attachment, quote, approval, question, and interrupt routes retain their own behavior.

## Desktop WebSocket

Send `type: "steer-prompt"` with the usual `session`, `paneId`, `incarnation`, `inputAck`, and `data` fields. Include the usual `mail_instance_id` and `mail_agent_id` for a Fresh target. The host rejects additional fields, including client-supplied keys, attachments, and approval selections. An older bridge rejects the distinct message type as unsupported.

A response uses the existing `input-ack` envelope and the original receipt and pane IDs. A connection can consume up to 1024 Steer receipt IDs. Repeating a receipt on that connection returns its recorded result or an `unknown` result while it is in flight. A late acknowledgment belongs to its original draft, target, and connection. Show it against that action and never resend automatically, including after a reconnect.

## Mobile loopback and Telemetry relay

1. Probe `capability` with `X-ORRERY-Mobile-Steer: 1`. Use Steer only when the reply includes both `enabled: true` and `steer: true`. This signals protocol support. The live pane has its own eligibility checks.
2. Use the existing `targets` and `preview` operations. For a Steer review, send `mode: "steer"` with the usual choice, revision, and text to `prepare` and forward the Steer header. The response echoes `mode` on the prepared intent so the review can name the action and show the original text. Send approval and question selections through their dedicated paths.
3. Forward the header for `commit`, `status`, and `cancel` on a Steer intent. The payloads keep their existing fields. Commit uses the stored mode, confirmation, and pane proof, and claims the effect once. A concurrent duplicate returns the current intent state. Poll that intent if an acknowledgment is delayed.

The Telemetry relay keeps its existing validation for requests without Steer, adds `mode` to opted-in `prepare` requests, and allows `mode: "steer"` on opted-in intent responses. It forwards the Steer header on `capability`, `prepare`, `commit`, `status`, and `cancel`, as well as on `/view/terminal/steer` and peer-relay paths. An unmodified mobile client sees its original capability and intent schemas. An older bridge capability reply lacks `steer`, so the relay and reader leave the action unavailable.

## Host dispatch

The bridge holds its write lock and the shared pane input lock through paste and confirmation. It checks the pane, active editor process and kernel birth, target incarnation, visible activity, overlay state, and draft before paste and before the confirmation key. It requires two matching observations of the complete draft, then checks it again under target admission. It rechecks foreground identity and proof expiry before the first byte of both commands. A refusal after paste can leave the draft in the terminal for inspection.

| Editor | Host effect |
| --- | --- |
| Antigravity 1.5.21 / 1.5.22 / 1.5.27 / 1.5.28 in Queue | Paste and send one named `M-m` key. |
| Antigravity 1.5.21 / 1.5.22 / 1.5.27 / 1.5.28 in Send Immediately | Paste and send `C-m`. |
| Codex CLI 0.172.0 / 0.177.4 work display | Verify the work label, elapsed time, and interrupt control directly above the editor, then paste and send `C-m`. Visible Plan, compacting, queue, and selection states are ineligible. |
| dsh 0.2.1-rc.2 | Paste and send `C-m` from the active editor. |
| Hermes 0.22.2 | Paste `/steer <text>` and send `C-m` from the active editor. |
| Claude Code 2.1.334 | Paste plain text and send `C-m` for non-interrupting delivery at a tool boundary when available. Claude can defer the input. |

For Antigravity, the live producer in `hooks/gemini_interactive.py` passes `queuedMessages` (`queue` → `M-m`, `send-immediately` → `C-m`) from `~/.gemini/antigravity-cli/settings.json` into the managed session and updates the pane-local `@orrery-agy-steer-state` option from statusLine observations newer than 5 seconds for the bridge to read. Checking pane-local options on the host requires tmux 3.8 or later. Publishing is withheld when `keybindings.json` exists, Vim editing mode is active, or settings are unreadable or ambiguous; it is revoked if the effective delivery mode or editor changes (relaunch required) and cleared on exit. Panes without a live producer safely refuse Antigravity Steer. For an agy version outside the table, the launcher sets the same option to `v1:unsupported-version:<version>`. The bridge never treats it as grounds to send a key, and names the refusal "this Antigravity version does not support current-turn messages" (`agy-version`). The agy spinner row ends a fixed label, the running tool, or the model's thought title with `…` or `...`, and appends the elapsed time after the first second. The bridge reads every such row as an active turn.

`accepted` means the terminal editor consumed the draft. `refused` means the host declined to send the confirmation key. `unknown` means the bridge could not confirm the outcome (including mobile-path refusals after paste completes, unless an editable draft remains confirmed on the same pane, which returns `drafted`). Terminal captures cannot eliminate a turn finishing between the final observation and native key handling. A positive same-turn delivery receipt would require a native turn-bound API or event. A transport timeout never changes the intent to ordinary send.
