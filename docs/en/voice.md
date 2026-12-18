# Voice conversations with Live dock

[日本語](../voice.md)

Select one active local agent in Cockpit and click the microphone. Confirm that transcripts go automatically to the selected agent's provider, click Allow in the dock, then grant microphone access. This browser remembers consent to send transcripts until you clear site data. Captions are the default. Click the speaker and consent separately to enable local Web Speech for this session. Declining keeps captions on. Speak when Listening appears and pause for about 0.8 seconds. Recognition errors and background conversations can reach the agent without review.

- Microphone transmission pauses during playback. Click the bar or press Esc to stop playback. Agent work continues. Wait for Listening before speaking again.
- Close with ×, the microphone, or Esc outside playback. Your draft and recipient stay in place. Close before switching panes.
- Demo masks the screen only. The microphone and original prompts remain live. Optional playback speaks the original reply aloud. Spoken names and paths can be heard by anyone sharing your audio.

## Setup

Install the optional `faster-whisper` package for CPU or CUDA, or `mlx-whisper` for Apple Silicon, in the backend Python environment. Install both on Apple Silicon for CPU fallback. On Windows, install in WSL2 and grant microphone access to the Windows browser.

First use downloads missing models from Hugging Face. Allow about 0.49 GB for CPU-Light or 1.62 GB for MLX or CUDA, up to 2.2 GB including CPU fallback. To prefetch from the repository root, run either command.

```sh
python3 bridge/voice_profiles.py install
python3 bridge/voice_profiles.py install --profile CPU-Light
```

The first command detects hardware. The second selects CPU. Both verify files against a pinned revision before publishing the model directory in the user cache. Close the dock or press Ctrl+C in the CLI to cancel. Repeat to retry. The next attempt replaces partial downloads. Use the CLI for slow downloads. Each startup checks cache ownership, file types, revision and hashes. Unverified entries, including older models without revision metadata, stop startup. Check ownership and location before moving the affected directory aside and retrying.

## Scope

Use a browser with microphone access, AudioWorklet and a local English or Japanese system voice. Check both OS and WebView permissions on Safari and in the app. The macOS app still needs device testing. Missing voices leave captions available. If recognition fails, use the text composer.

Claude, Codex, dsh, Hermes and Antigravity share the composer route. Voice requires accessible Reader history before sending. It matches the next user record against the transcript and reads the last assistant text on the first matching reply page, up to 1,800 characters. An intervening prompt or Mail record suppresses playback. Multiple recipients, remote agents and approvals are unsupported.

One window per backend can use voice. Disconnecting or spending five minutes without speech or replies ends the worker. With voice off there is no voice process or polling. Downloaded models remain on disk.
