# Voice conversations with Live dock

[日本語](../voice.md)

## Choose where voice runs

In the desktop app or browser, open **Settings → Orrery → Voice machine**. The default, **This machine**, keeps processing local. Each browser remembers its choice. Switching machines ends the current voice session.

1. On the GPU computer, use **This machine** and complete first-time setup below. Turn on the speaker there to install speech synthesis if needed.
2. Add `"enable_peer_voice": true` to `~/.orrery/config.json` on the GPU computer and restart its cockpit backend. This lets paired Peer Mail computers use its voice models. Remove the setting and restart to stop sharing.
3. Allow the sending computer to reach the Peer Mail bind IP on the Peer Mail TCP port plus 1000. For example, a GPU computer using 18767 listens for voice on 19767. For an SSH tunnel, add `-L 127.0.0.1:19767:127.0.0.1:19767` to the connection from the sending computer. Keep the main cockpit port private.
4. Choose the paired computer under **Voice machine**. Settings checks the recognition and speech cache markers. The worker verifies the files at startup. If the peer is unreachable or models are missing, the dock explains why. There is no automatic installation or fallback to local processing.

Only the chosen peer receives microphone audio (16 kHz mono PCM16 with a speech flag), language, original reply text for playback, speaker selection and control signals for playback, interruptions and waiting for replies. The connection uses mutual TLS with Peer Mail certificates. Transcripts, WAV audio and status come back. Demo still uses original text. The speaking computer keeps recipient selection, consent, reply matching and interruption decisions. Delivery to agents is unchanged.

## Start speaking

Click the microphone in the composer, grant access and speak when Listening appears. Pause for about 0.8 seconds to append the transcript to your draft. This works with multiple or remote recipients. Edit the text and press Enter to send.

The pen selects **Dictation**, the default. **Auto-send** (paper plane) is off by default. Select one local agent and click the paper plane to enable it immediately. Subsequent transcripts go directly to the selected provider, including recognition errors or background conversations. Changing recipients or closing voice turns it off. Replies appear in Reader. The speaker is off by default. Turn it on to hear Auto-send replies locally. Drafts still require manual sending. Reply text stays in Reader even during playback.

You can select a mode during loading. If the recipient changes before startup completes, the dock returns to Dictation. Choose one local or remote agent and click the speech bubble for **Converse**. The first time, check the download size and choose **Install & Start**. Once installed, selecting Converse enables direct sending and local playback of Japanese and English replies. Each transcript includes a short spoken-reply request and a turn identifier; the first turn adds guidance for plain spoken replies and pre-tool filler phrases, and the turn after an interrupted reply notes that unplayed parts were not heard (Reader folds these tags under the microphone marker). If a pre-tool remark is followed by later assistant replies in the same turn, Converse continues reading them in order. People nearby can hear the original reply even in Demo.

- Idle means setup is in progress. Speak when Listening appears. Thinking covers the reply and synthesis. During Speaking, tap the wave or press Esc to interrupt. If the browser cannot confirm that acoustic echo cancellation (AEC) is active, only manual interruption is available. With confirmed AEC, the browser monitors microphone levels locally only while audio plays. Monitoring pauses during synthesis, decoding and gaps between sentences. Playback stops when at least 10 of the last 12 samples of 20 ms each exceed the threshold, including the first and last. After allowing 100 ms for echo to decay, the browser requires at least 80 ms of speech in the next 120 ms before forwarding up to 360 ms of audio preceding detection and the subsequent audio for recognition. Otherwise it discards the buffer. Prolonged echoes or loud background noise can still trigger false positives.
- Converse stays in Listening after a temporary refusal or an unconfirmed submission unless a safety issue such as a target change requires leaving Converse. It never retries an unconfirmed delivery (`unknown`) automatically. Only an explicit local refusal of `pane-not-attached` or `terminal-unavailable` allows one retry after reacquiring the same target. For `Check terminal · Not confirmed`, check whether the message was sent or left in the terminal editor. For `Check terminal draft`, review the draft and send or clear it before speaking again.
- Returning to the pen cancels playback and pending reads and turns both Dictation toggles off. It cannot undo a sent message. If a reply cannot be matched, voice returns to Dictation. Check Reader before repeating the message.

Choose JA, EN or Auto in the dock. The default is Auto. Your browser remembers your selection. Changes during speech apply to the next utterance. After an unfinished Japanese phrase such as “あとね、この”, the dock waits for up to 1.5 seconds of total silence and joins any continuation into one message. Speech that reaches the roughly five-minute limit is discarded. Pause and repeat in shorter phrases.

- In Dictation, microphone transmission pauses during playback. Click the bar or press Esc to stop playback. Agent work continues. Wait for Listening before speaking again.
- Close with ×, the microphone, or Esc outside playback. Your draft and recipient stay in place. Close before switching panes.
- Demo masks the screen only. The microphone and original prompts remain live. Optional playback speaks the original reply aloud. Spoken names and paths can be heard by anyone sharing your audio.

## Shared speech synthesis

The first time you enable the Dictation speaker or Converse, choose **Install & Start** to download both voices (about 1.75 GB). Playback supports Apple Silicon and Linux / WSL2 (x86_64 or arm64). See ⓘ for pinned revisions and locations.

The longest matching scientist surname at the end of the recipient name selects the voice. Any @ suffix is ignored. For sentences containing Japanese, irodori-cpu 0.2.0 generates each of three voices from a fixed sample sentence only when first needed and caches it locally. English uses Phonon (ptts 0.9.0) in its own environment with Edwin, Preston, Easton, Hadley or Harper. Unknown names and Demo always use m_middle and Preston. The gateway skips code blocks and passes each sentence through standard input in order.

To uninstall, close voice and remove the listed model and English voice folders and the directories starting with irodori-speaker-, speech- and venv-Phonon-.

## Setup on This machine

After you grant microphone access, the dock checks the selected profile. If everything is installed, the dock goes straight to Listening. If anything is missing, review the estimated download and choose **Install & Start**. Setup creates a private Python environment, installs the packages and model, then enters Listening. Cancel declines setup. Use × to interrupt installation and the microphone to retry. Leaving voice off creates no environment and downloads nothing.

Open **Details** before installation or during a session to review the profile, storage and data flow. Audio and transcription processing stay on the device. Like typed drafts, dictated drafts are saved in `localStorage` as entered. Demo masks only the display. Packages come from the Python package index and models from Hugging Face. Allow extra space for packages and extraction beyond the model sizes below.

| Profile | Japanese and English transcription model and revision | Size | License | Direct dependencies |
| --- | --- | --- | --- | --- |
| MLX | `mlx-community/whisper-large-v3-turbo` · `a4aaeec0636e6fef84abdcbe3544cb2bf7e9f6fb` | 1.614 GB | Whisper MIT · conversion unspecified | `mlx-whisper==0.4.3`, `numpy==2.2.6` |
| CUDA | `mobiuslabsgmbh/faster-whisper-large-v3-turbo` · `0a363e9161cbc7ed1431c9597a8ceaf0c4f78fcf` | 1.622 GB | MIT | `faster-whisper==1.2.1`, `numpy==2.2.6`, `nvidia-cublas-cu12==12.9.3.13`, `nvidia-cudnn-cu12==9.29.0.40` |
| CPU-Light | `Systran/faster-whisper-small` · `536b0662742c02347bc0e980a01041f333bce120` | 0.486 GB | MIT | `faster-whisper==1.2.1`, `numpy==2.2.6` |

Python 3.14 and later use `numpy==2.3.5`. Apple Silicon selects MLX. Linux or WSL2 with an NVIDIA GPU of at least 4 GB selects CUDA. Other systems use CPU-Light. On WSL2 grant microphone access to the Windows browser. CUDA library paths apply only to the voice process.

### Preinstall and remove

Run the shared installer from the repository root. The first command selects the hardware profile. The second prefetches CPU-Light only.

```sh
python3 bridge/voice_profiles.py install
python3 bridge/voice_profiles.py install --profile CPU-Light
```

Use the same base Python interpreter as the backend. If a patch upgrade or another change replaces it, close voice, remove only the private environment shown in Details and reinstall with the updated Python. Keep the cached model.

Setup uses uv when available and falls back to standard venv and pip. Environments live under `~/.cache/orrery/voice/venv-<profile>-<Python version>-<spec hash>` and models under `~/.cache/orrery/voice/<profile>`. Before running the interpreter, setup checks ownership and permissions, the Python binary and configuration, library contents, direct package versions, model revision and hashes. Invalid environments remain untouched. A changed package specification creates a separate environment and leaves earlier versions in place. To uninstall, close voice and remove the two directories shown in Details using your file manager.

During setup, each progress update allows up to 30 minutes for the next step. The CLI allows 30 minutes for the entire installation. Cancelling can leave a `.partial` directory. Retrying creates a fresh directory. Stop all sessions and installers before removing unwanted older versions or interrupted downloads.

If MLX or CUDA fails to load or transcribe, choose **Restart on CPU** to start CPU-Light. Confirm installation if needed. Repeat the failed turn once Listening appears. Voice never replays failed audio, and verification errors do not trigger this fallback.

## Scope

Use a browser with microphone access and AudioWorklet. Check both OS and WebView permissions on Safari and in the app. The macOS app still needs device testing. If no local voice is available, read replies in Reader. If recognition fails, use the text composer.

Claude, Codex, dsh, Hermes and Antigravity share the composer route. Remote Converse sends only after the live roster and a fresh-capable terminal uniquely identify the same recipient and preparation succeeds. Older peers and incomplete history return you to Dictation. Auto-send and Converse require access to Reader history. The dock matches the user record against the transcript and reads assistant text from the matching turn, up to 1,800 characters per part; Converse continues across intermediate tool calls in the same turn until the turn finishes, is interrupted, receives new human input, or times out. Converse skips Mail notices and unrelated prompts before the turn identifier. A new prompt after the match cancels only that reply and returns Converse to Listening. Auto-send excludes multiple recipients, remote agents and approvals.

One window per backend can use voice. After setup, disconnecting or spending five minutes without speech or replies ends the worker. With voice off there is no voice process or polling. Downloaded models remain on disk.
