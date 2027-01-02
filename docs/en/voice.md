# Dictate a draft or talk to an agent

[日本語](../voice.md)

| Goal | Mode | When your message goes out |
| --- | --- | --- |
| Review the text first | **Dictation** (starts with the microphone) | When you press Enter after editing. Works with multiple or remote recipients. |
| Ask a question and hear the answer | **Converse** (phone icon in the gear menu) | After each utterance, without confirmation. Choose one local or remote agent. |

## Try a draft first

1. Open cockpit in the desktop app or a browser. Click the **microphone** in the composer. Allow microphone access if your browser or operating system asks.
2. If a download estimate appears, click **Install & Start**. Allow about 800 MB for CPU-Light (+350 MB with Kanaria for JA), 2.5 GB for MLX or 4 GB for CUDA. This step disappears once recognition is installed.
3. When the composer shows **Listening**, say “Summarize today’s changes in three points” and pause for about a second. The text appears at the end of your draft. Speak again to add more.
4. Click the **microphone** (the button that says Listening) again to stop listening. Your draft and recipients stay in place. Check both and press **Enter** to send, or delete the draft if you were just testing.

**The button at the far right does not stop voice.** It sends your message. While the agent works and your draft is empty, it turns into a square (■, **Stop agent**) and stops the agent's work.

The other controls are in the **gear** (Voice options), to the left of that button.

![The gear menu in Dictation: pen, phone, speaker and lightning-bolt buttons on top, with JA, EN and Auto below](../images/guides/voice-options.png)

| In the gear menu | What it does |
| --- | --- |
| **Pen** / **Phone** | Switches between Dictation and Converse. |
| **Speaker** | Reads Auto-send replies aloud. |
| **Lightning bolt with an arrow** | Sends what you say without confirmation (Auto-send). |
| **ⓘ** | Shows the models in use and where they are stored. |
| **JA** / **EN** / **Auto** | Chooses the recognition language. |

If recognition picks the wrong language, change **Auto** (automatic detection) in the gear menu to **JA** (Japanese) or **EN** (English). Changes while speaking apply to the next utterance. The selection is synced with cockpit preferences and also used as the default for phone dictation when no language is specified (**Auto** if unset).

When **Auto** is unsure about a reply with under a second of speech, it also tries the language of your last longer utterance in the same voice session and keeps the better fit. If your first utterance is short, there is no earlier language to compare, so it may still pick the wrong one.

If you speak another language for a second or more with **JA** or **EN** selected and recognition is unsure, it tries the other language once. When that fits, you see “日本語に聞こえます” or “Sounds like English” with a button to switch. This appears once per voice session, and the setting changes only if you click. If neither language works, you see **Could not make that out. Please repeat.**

## Hear replies aloud

**Automatic sending includes recognition errors and nearby conversations.** Demo masks only the screen. Anyone nearby can hear the original reply, so use headphones if needed.

### Keep talking with Converse

On desktop, say **pause**, **ポーズ** or **休んで** by itself. During **Resting**, the microphone and recognition stay on. Background conversation stays out of drafts and messages. Optional diagnostic recording continues if you enabled it. Replies stay in Reader. On return you get a count without automatic playback.

Say **Orrery resume**, **オレリー再開**, or the agent’s full name, or click the resting message. “Resume” alone does nothing. If your headset disconnects, **Paused** takes priority. Click once to restore the microphone. The call stays in **Resting** until you resume it.

For Japanese, try “休んで” (yasunde) to rest. “オレリー再開” (Orrery saikai) also works when transcribed as “ORRERY再会”. To wake the call by name, the original transcript must match one roster name or reading. Name corrections apply only when you say a name alone during an active call.

If another computer handles recognition, update both computers. When an older recognizer omits the original transcript, even spoken commands go to the current recipient as ordinary speech. While resting, nothing is sent and you can click to resume.

Say **“SunnyEuler, how’s it going?”** to switch even while resting and send just the question. If recognition misses the comma between the name and the question, or the name doesn’t match the roster, the current recipient gets the whole sentence during an active call. To verify the switch first, say the name alone and check the recipient before continuing. Use an already open local pane or a verified remote agent. If a roster name is ambiguous or unavailable, look for **Not sent**, choose the recipient and repeat the question.

![Calling an agent from a phone, speaking over its reply to interrupt it and hanging up, then talking with it in Converse on a computer](../images/guides/voice-converse.en.gif)

*First a call in [Reader on a phone](#talk-in-reader-on-your-phone), then Converse on a computer. Waits are shortened.*

1. Select one running agent. If voice is closed, click the microphone. Open the **gear** and click the **phone icon**.
2. The first time you use playback, click **Install & Start** to install Japanese and English voices together (about 300–400 MB including Node.js). Wait through **Loading models**.
3. Ask a question and pause. The **microphone** beside the recipient on the left **turns yellow** while it hears you. After sending, **Thinking** means you’re waiting for a reply. When playback starts, the **face and name of the agent speaking** appear in the bottom row of the composer. Read the full text in Reader.
4. You can keep talking during **Thinking** and during playback. To go back to drafts, click the **pen** in the composer (in Converse, the pen and phone icon sit in the composer itself). This stops playback and pending reads and turns off both Auto-send and the speaker.

**Converse follows the center pane.** After you switch panes, your next words go to the agent now in the center, and replies from agents in other panes are still read in order. To talk to one agent only, turn off **Settings → Voice → Converse follows the pane** (on by default). With it off, or when the agent or the speech processing is on another computer, Converse does not follow: switching panes returns you to Dictation.

While the agent works, Converse tries [Current turn](steer.md). If the agent cannot take your words yet, Converse that follows the pane retries about every two seconds, without waiting for playback or for the work to end. Words that cannot be sent for ten minutes, or that are still unsent when you close voice, stay in the editor.

<details>
<summary>How Converse sends when it does not follow the pane</summary>

If [Current turn](steer.md) is unavailable or refused, Converse combines follow-ups while the agent is working. It finishes playing the earlier reply before sending normally. The two-minute hold limit pauses during playback. After ten minutes in total, Converse stops playback, ends the hold and resumes listening. When it expires, you’ll see **Not sent · Check terminal**. On expiry or refusal, Reader restores unsent speech to the input field. If you already have a draft or attachment, press ↑ in the field to recall the speech from input history. If delivery is uncertain, Converse checks history without automatically resending. You can keep talking during that check. Closing voice or changing modes or recipients discards unsent speech.

</details>

Converse folds the empty editor. Click the **keyboard** (Type a message) to type. The editor stays open while you have a draft or attachment.

### Send automatically without spoken replies in Dictation

Select one running local agent. At **Listening**, click the **lightning bolt with an arrow** (Auto-send) in the **gear** menu. Starting with your next utterance, transcripts go directly to the agent. Replies appear in Reader. While it is on, the lightning bolt sits to the left of the gear. Click it to return to drafts. Changing recipients or closing voice also turns Auto-send off.

Turn on the **speaker** in the gear menu to hear Auto-send replies. The speaker alone leaves drafts unsent. Both controls start off. Converse handles both actions automatically and hides these two controls.

## Interrupt a reply or close voice

On desktop, use the **microphone** in Dictation, or the **end button** toward the right of the composer in Converse (a hung-up phone, or **■** while a reply is playing). Hovering shows **Stop listening**, **Stop voice** or **Interrupt reply**. A button that says **Stop agent** stops the agent's work instead.

| What is happening | What clicking the microphone (Dictation) or the end button (Converse) does |
| --- | --- |
| Listening (Converse shows no word for it) | Stops listening and closes voice. |
| Thinking | Stops waiting and closes voice. It cannot cancel a request already sent. |
| A reply is playing | Stops only the reply and returns to Listening. **Click again to close voice.** |

During playback you can also press **Esc** to interrupt. In Converse, Esc goes to the agent while the cursor is in the editor, so use ■ then. You can speak over the reply if your browser confirms echo cancellation is active. To make sure your next question is heard, interrupt manually and wait for Listening before speaking.

To adjust how loudly you need to speak to interrupt a reply, open **Settings → Voice → Interruption sensitivity**. The default is **Standard**. Choose **High** to interrupt with a softer voice or **Low** if playback pauses when you’re silent. Each browser remembers its own setting. Changes during playback take effect on the next audio clip.

To decline installation, click **Cancel**. Once progress appears, click the **microphone** (the **end button** in Converse) to interrupt setup. Click the microphone to try again.

## Use the scientist voices (optional)

An agent whose name ends in a scientist's surname, such as `BoldDarwin`, can speak in a voice made for that scientist. Each language is a separate download with 50 voices: about 3.2 MB for Japanese and 42 MB for English.

![Scientist voices in Settings, Voice: each language has its own download button. After you pick a face, the agents using that voice and a menu to give it to another agent appear below](../images/guides/scientist-voices.png)

1. In **Settings → Voice → Scientist voices**, click the download button of each language you use, **Japanese** or **English**. The number of voices, size, version and source are shown before you do. One language is enough.
2. Click a face to hear one fixed sentence in that voice, in each downloaded language.
3. To give the voice to another agent, choose it under **Give to an agent…** below the faces. × returns to the automatic voice.

These are invented synthetic voices. They do not reproduce the real scientists. A language you have not downloaded keeps the usual voices. Turning the switch off returns every agent to its usual voice. For the exact rules, see the playback models section under Technical details below.

## Listen to a PDF, Markdown or HTML file

To hear a full assistant reply aloud, press **`Read reply`** next to **`Copy reply`** (it switches to **`Stop reading`** while playing, and closing the conversation on PC stops reading).

In Reader, open the file and choose **Read aloud**. Select an installed voice in the playback bar to change the reading voice independently of Converse. PDF and Markdown resume at the last sentence. Use the arrow to return to the start.

Changing voices restarts the current sentence in the new voice. If the connection drops, playback continues through the audio already prepared and resumes when the connection returns.

Open a PDF from a conversation and press the book button (**Read aloud**) in its heading. Reading starts at the page in view. The part being read has a yellow marker, and the bar below lets you pause, go back or forward 10 seconds, move by a sentence, and change the speed (0.5 to 4×). Click a place on the page to read from there, or select text and press **Read from here**.

The reader skips recurring PDF headers and footers. To hear them every time, open **…** in the playback bar and turn off **Skip repeated headers and footers**. The change applies to the next audio generated.

Reading and Converse share the same speech installation. Start Converse once to install it if needed. On Windows (WSL) and Linux, update Telemetry for PDF.js and restart the backend. Pages with uncertain reading order may be skipped. On Mac, reading the text of a page needs the same small program as selecting text in a PDF (built from `app/src-tauri/helpers/pdf-page-reader.swift`). Scanned PDFs cannot be read.

Starting Converse or Dictation pauses the PDF. So does a change of the sound output, such as headphones being unplugged. Neither resumes by itself: press play to go on. The sound is not saved to a file.

## Process speech on another computer

For example, you can speak into a laptop and run recognition and speech synthesis on a GPU computer. **Voice machine** selects where speech is processed. You still choose the agent in the composer.

1. Update both cockpits, the local Telemetry dashboard and the other computer’s Peer Mail service to versions supporting voice relay. The existing Peer Mail connection works without extra ports or phone access.
2. On the other computer, select **Settings → Voice → Voice machine → This machine**. Complete microphone setup and, if needed, speaker setup from the gear menu as above. Close voice and leave cockpit running.
3. On your computer, open **Settings → Voice → Voice machine** and select the paired computer. Check the installation status of the recognition profile and **Speech** (playback), then click the microphone.

Switching computers ends the current voice session. Each browser remembers its selection. Voice won’t install models remotely or switch back automatically. To process speech locally again, select the default **This machine**.

## Talk in Reader on your phone

1. Set up recognition and playback in cockpit first, then close desktop voice. [Connect your phone over HTTPS](mobile.md) and open the conversation in Reader.
2. When the composer is empty, **microphone (`Dictation`)** and **handset (`Call`)** sit beside it. Once you type, they move into the paperclip menu. Tap the microphone to dictate into your draft, or tap **`Call`** and grant microphone access to start Converse directly. **`Call`** has no confirmation screen: once it shows **Ready**, what you say is sent automatically.
3. During a call, one row shows the agent’s face, status and call timer, level meter, a pen button to switch back to **`Dictation`**, the gear (**`Voice details`**), and the red handset (**`End call`**). **`Voice details`** holds recognition language, reply speed (0.5×–2.0×), and—when echo cancellation is on—**`Interruption`** sensitivity (`Low` / `Standard` / `High`); closing details keeps the call running.
4. You can keep talking during **Thinking**, and you can also send typed text or attached images during a call (replies to those are read aloud too). Tap the agent’s face (`Interrupt playback`) to stop a spoken reply, or speak over it when echo cancellation is active (tapping the face to interrupt during a call has not yet been confirmed on a physical phone). Multi-part replies are read in full, in order. Tap **`End call`** to hang up.
5. Converse keeps the screen on. Switching apps, turning the screen off, or briefly losing the connection shows **`Reconnecting`**; if a manual resume is needed, it shows **`Tap to continue`**, and tapping the agent’s face (**`Continue call`**) once resumes the call. Unexpected stops play a short tone/vibration and show **`Call ended`** with the reason. Unplugging headphones on Android pauses the call with **`Headset disconnected`**; tap the agent’s face to continue (confirmed on a physical phone in the [Android app](android.md), not yet in Chrome). Dictation ends when you leave the page.

You can also change **Language** (`Auto` / `日本語` / `English`), **Interruption sensitivity** (`Low` / `Std` / `High`), and **Scientist voices** from Home **⋯** → **Settings** → **Voice**. During a call while the agent is working, spoken lines wait in order until the turn finishes; if you hang up while they are waiting, they append to your draft for the same agent.

## Dictate replies on desktop stickers

On both Mac and Windows desktop sticker cards, click the microphone (**`Dictate reply`**) beside the reply box to dictate your answer. Click again to finish (**`Stop dictation`** on Mac, **`Finish dictation`** on Windows); to discard, click **×** (**`Cancel dictation`**) on Mac or **`Cancel`** on Windows. Closing or folding a card mid-recording prompts to confirm (`Keep your voice reply?` on Mac, `Keep recording?` on Windows), with **`Stop and keep draft`** to keep the transcript. Dictation uses Cockpit's voice backend (showing `Voice unavailable. Check Cockpit.` when unavailable) and respects Demo mode masking.

## Troubleshooting

| Message or symptom | What to do |
| --- | --- |
| Microphone access denied / No microphone found | Check the microphone connection and permissions in the OS, browser and app. On WSL2, allow access in the Windows browser. Use a browser with AudioWorklet support. |
| Voice in use in another window | One window per backend can use voice. Close voice in the other window. |
| Paused / Headset disconnected (Mac) | When wired, Bluetooth or USB headphones go away during Converse, the voice and the microphone stop, so the rest of the reply does not come out of the speakers. The call and its replies are kept. Click this line or **Continue call** to go on from the same place. Plugging headphones in, or changing from one speaker to another, does not stop anything. |
| Paused (Windows app or browser) | If the browser detects a disconnected audio output, Converse and reply playback pause. Check the output device, then select **Paused** to resume. |
| Select one active agent / Recipient changed · Dictation | Select one running agent and click the phone icon in the gear menu again. Auto-send requires one local agent. |
| Still waiting · Repeat after reply / Too long | Wait for the reply to finish or repeat in shorter phrases. Utterances reaching about five minutes are discarded. |
| Check terminal · Not confirmed / Check terminal draft | To avoid duplicates, check the terminal for a sent message before repeating. Send or clear any remaining draft. |
| Check Reader · Dictation / Use text for this turn | Check Reader history and type the message if it wasn’t sent. Handle approvals on screen. |
| Could not make that out. Please repeat. | Neither language could be recognized. Speak a little louder, or choose the language in the gear menu. |
| Restart on CPU | Click this after an MLX or CUDA failure. Install CPU-Light if prompted and repeat once Listening returns. |
| Peer voice unsupported / Peer unreachable | For the first, update to versions with voice relay. For the second, check the other cockpit and connection. |
| Set up voice in cockpit first. / Set up playback in cockpit. Dictation only. | Setup runs in cockpit. Use the microphone for the first message or the speaker in the gear menu for the second, then retry on your phone. |

## Technical details and maintenance

<details>
<summary>Data flow, reply matching and interruption detection</summary>

This machine processes speech on the cockpit host. Like typed drafts, dictated drafts are saved as entered in browser `localStorage`. For another machine, Settings checks installation markers and the worker verifies files at startup.

Only the chosen peer receives microphone audio (16 kHz mono PCM16 with a speech flag), language, original reply text for playback, speaker selection and control signals for playback, interruptions and waiting for replies. The connection uses mutual TLS with Peer Mail certificates. Transcripts, WAV audio and status come back. Demo still uses original text. The speaking computer keeps recipient selection, consent, reply matching and interruption decisions. Delivery to agents is unchanged.

Whisper can invent sentences from noise. Text with very low recognition confidence, or far too much text for the length of the sound, is dropped without a notice and listening continues. No recognition model receives clicks, key presses, and other sounds that never last 0.1 seconds, or quiet sounds shorter than half a second, so a soft, short reply can be lost on a microphone with low sensitivity. If something you said is missing, repeat it a little louder.

When a transcript slightly misspells the name of a running agent, the name is corrected before the text is used (for example, "ask Sunny Euler" becomes "ask SunnyEuler"). This applies to dictation and Converse with every recognition model. It covers names in the form ORRERY generates, and names that join a common word and a model name, such as `MiniOpus`, when at most one letter differs. A long name written in katakana, such as `SunnyLeeuwenhoek`, may differ in two or three letters if it sounds alike and no other agent has a similar name. A name stays as heard when two agents fit, when it is an ordinary English word, or when a model name is written with a space, as in "Mini Opus". The names come from the agents running on the machine that receives the audio and are read in the background. Until they have been read, the transcript is used unchanged, without waiting.

A pause of about 1.0 seconds ends an utterance. For unfinished Japanese phrases such as “あとね、この”, recognition waits up to 1.5 seconds of total silence and joins any continuation.

In desktop Converse, each transcript includes a short spoken-reply request and a turn identifier. The first turn adds guidance for plain spoken replies and pre-tool filler phrases, and the turn after an interrupted reply notes that unplayed parts were not heard (Reader folds these tags under the microphone marker). If a pre-tool remark is followed by later assistant replies in the same turn, Converse continues reading them in order.

Claude, Codex, dsh, Hermes and Antigravity share the composer route. Remote Converse sends only after the live roster and a fresh-capable terminal uniquely identify the same recipient and preparation succeeds. Older peers and incomplete history return you to Dictation. Auto-send and Converse require access to Reader history. The composer matches the user record against the transcript and reads assistant text from the matching turn, up to 1,800 characters per part. Converse continues across intermediate tool calls in the same turn until the turn finishes, is interrupted, receives new human input, or times out. Converse skips Mail notices and unrelated prompts before the turn identifier. A sticker answer or typed text that joins the same turn does not stop playback. A new question cancels only that reply and returns Converse to Listening. On a phone, Converse splits replies over 1,800 characters at sentence ends and reads them in full. Auto-send excludes multiple recipients, remote agents and approvals.

Converse stays in Listening after a temporary refusal or an unconfirmed submission unless a safety issue such as a target change requires leaving Converse. It never retries an unconfirmed delivery (`unknown`) automatically. Only an explicit local refusal of `pane-not-attached` or `terminal-unavailable` allows one retry after reacquiring the same target.

With confirmed echo cancellation, the browser monitors microphone levels locally only while audio plays. Monitoring pauses during synthesis, decoding and gaps between sentences. Playback stops when at least 10 of the last 12 samples of 20 ms each exceed the threshold, including the first and last. After allowing 100 ms for echo to decay, the browser requires at least 80 ms of speech in the next 120 ms before forwarding up to 360 ms of audio preceding detection and the subsequent audio for recognition. Otherwise it discards the buffer. Prolonged echoes or loud background noise can still trigger false positives.

One window per backend can use voice. When recognition is installed, the backend keeps one lightweight standby worker without loaded model weights. Disconnecting or spending thirty minutes without speech or replies unloads the weights and returns the worker to standby (stopping when the backend exits). With voice off there is no microphone capture or polling. Downloaded models remain on disk.

</details>

<details>
<summary>Playback models, sizes and removal</summary>

The Dictation speaker, Converse and mobile Reader share one installation. Choose **Install & Start** to install both languages. Playback supports Apple Silicon and Linux / WSL2 (x86_64 or arm64). Setup downloads a private copy of Node.js 22.23.4 and checks SHA-256 hashes for both the archive and executable. It does not use system Node.js or npm. See ⓘ for pinned versions and locations.

- **Japanese** uses chibi-yomi for readings and pitch accents and chibi-tts for synthesis. The int4 models, dictionary and chibi-runtime 0.2.0 (WASM) occupy about 11 MB. All use Apache-2.0.
- **English** continues to use Phonon (ptts 0.9.0) in a private environment. The English model and voices use Apache-2.0.

| Platform | Node.js download | Installed Node.js and license | Japanese total |
|---|---:|---:|---:|
| Apple Silicon | 50 MB | 113 MB | 124 MB |
| Linux / WSL2 x64 | 57 MB | 125 MB | 136 MB |
| Linux / WSL2 arm64 | 57 MB | 122 MB | 133 MB |

Node.js uses MIT and the licenses bundled with the distribution. Both languages together occupy about 300–400 MB on WSL2 x64, including the private English environment and excluding speech recognition. The total depends on the Python distribution and environment installer.

The longest matching scientist surname at the end of the recipient name selects the voice, ignoring any @ suffix. Edwin, Preston and Easton map to **yamato** in Japanese. Hadley and Harper map to **mio**. Unknown names use yamato and Preston. Demo keeps the same voices, except that an agent whose name it hides uses yamato and Preston. The gateway skips code blocks, passes each sentence through standard input and prepares one sentence ahead during playback. Sentences containing Japanese use 24 kHz mono audio.

With the optional **scientist voices**, an agent whose name ends in a scientist's surname, such as `BoldDarwin`, speaks each downloaded language in the voice made for that scientist. Surnames without a voice and languages you have not downloaded keep the voices above. So does every agent when the model is missing or changed, or when it fails to speak. An update never downloads another language by itself. When a model is available, **Settings → Voice → Scientist voices** offers it, and shows the number of voices, size, version and source of each language before you download it. Then click a face to hear one fixed sentence in that voice, in each downloaded language. This never opens the microphone, and nothing plays during voice input. A faded face has no voice yet. **Give to an agent…** below the faces assigns the voice to any running agent. Your choice comes before the agent's name; × returns to the automatic voice. It applies only to agents on this machine. If a model gets damaged, its download button comes back. Click it to reinstall the model. Turning the switch off returns every agent to the voices above.

The published Japanese model holds 50 voices in about 3.2 MB. It is downloaded once, when you click its download button, from the GitHub release [voices-scientists-v1](https://github.com/gyroid-eth/orrery/releases/tag/voices-scientists-v1). `NOTICE.txt` and the full Apache-2.0 text, `LICENSE.txt`, are kept beside it. To try another model on this machine, write `{"file": "/path/model.gguf", "size": 3100000, "sha256": "…", "voices": {"Darwin": "darwin"}}` in `~/.orrery/voice_scientists.json` and run `python3 bridge/voice_scientists.py install`. It is copied to `~/.cache/orrery/voice/scientists-*` only if its size and SHA-256 match, and is used the next time speech starts.

These voices are invented and come from synthetic speech made with Qwen3-TTS. They do not reproduce the voices of the real scientists, and no endorsement by the scientists, their families or estates is implied.

The English model and its 50 voices (about 42 MB) come from the GitHub release [voices-scientists-en-v1](https://github.com/gyroid-eth/orrery/releases/tag/voices-scientists-en-v1). They go to `~/.cache/orrery/voice/scientists-en-*` only if the size and SHA-256 match. This model has trouble with digits and long sentences, so ORRERY writes numbers out as words and reads sentences of more than 40 words in parts. It is Pocket TTS by Kyutai (`english_18m_2026-10`, CC BY 4.0). ORRERY stores it in half precision, leaves out the parts that copy a voice from a recording, and adds a voice for each scientist. `NOTICE.txt` beside the model gives the source, the changes and the uses that Kyutai prohibits.

Close voice before removing folders under `~/.cache/orrery/voice/`.

- **Legacy files only** — Remove the `irodori`, `irodori-speaker-v1`, `irodori-speaker-v2-*` and `speech-<platform>-0.2.0` folders shown as Installed under ⓘ. Upgrades leave them in place. If only the old voices are installed, the cockpit prompts you to install the new Japanese voices.
- **Current playback** — Remove `chibi-tts`, `chibi-yomi`, `chibi-runtime-0.2.0`, `node-v22.23.4-<platform>`, `Phonon`, the five English voice folders named above and the listed `venv-Phonon-*` folder. You can keep the speech recognition model and environment.
- **English scientist voices only** — Remove `scientists-en-*`. English returns to its usual voices.

</details>

<details>
<summary>Recognition models, preinstallation and removal</summary>

On This machine, click ⓘ before installation or during use to check locations and pinned versions. Models come from Hugging Face. Sizes below cover models only. Allow extra space for packages and extraction.

| Profile | Japanese and English transcription model and revision | Size | License | Direct dependencies |
| --- | --- | --- | --- | --- |
| MLX | `mlx-community/whisper-large-v3-turbo` · `a4aaeec0636e6fef84abdcbe3544cb2bf7e9f6fb` | 1.614 GB | Whisper MIT · conversion unspecified | `mlx-whisper==0.4.3`, `numpy==2.2.6` |
| CUDA | `mobiuslabsgmbh/faster-whisper-large-v3-turbo` · `0a363e9161cbc7ed1431c9597a8ceaf0c4f78fcf` | 1.622 GB | MIT | `faster-whisper==1.2.1`, `numpy==2.2.6`, `nvidia-cublas-cu12==12.9.3.13`, `nvidia-cudnn-cu12==9.29.0.40` |
| CPU-Light | `Systran/faster-whisper-small` · `536b0662742c02347bc0e980a01041f333bce120` | 0.486 GB | MIT | `faster-whisper==1.2.1`, `numpy==2.2.6` |
| Kanaria (JA) | `Parakeet-Inc/kanaria` · `3aa46a13011f357e7acb029e1ab0b4fa0986036a` | 0.287 GB | Apache-2.0 (ModernBERT-Ja-70M: MIT) | `sherpa-onnx==2.0.4`, `numpy==2.2.6` |

On all profiles (MLX, CUDA and CPU-Light), the default (`Auto`) model uses Kanaria (q8, `sherpa-onnx`) in a private `venv-Kanaria-*` environment (about 350 MB) whenever the recognition language is **JA**. Most English acronyms are written in katakana and numbers in kanji numerals. **EN** and **Auto** continue to use each profile’s Whisper model, and switching applies from the next utterance (a 1.5 s continuation keeps the original language). On the first **JA** turn without Kanaria, setup offers an optional install (about 350 MB; **Skip & use Whisper** declines and remembers the choice). If Kanaria is missing, invalid or fails, recognition falls back immediately to the profile’s Whisper model without downloading.

In **Settings → Voice → Voice recognition model**, choose `Auto` (default), `Whisper` or `Kanaria (JA)` (saved per browser, This machine only; disabled on remote peers, which use Auto). Choose `Whisper` to keep using Whisper for **JA** as well.

Acronyms spelled in katakana, such as ユーアイ, are written as "UI". This covers UI, LLM, WSL, GPU, CPU, URL, API, CLI, MCP, CSS, TTS, PDF and SNS.

A number that Kanaria writes as 三千九十 becomes 3090. This covers only numbers with thousands and something below them. Round numbers such as 三千, and numbers with 万 or above, stay as they are.

In Converse the composer shows both sides: the agent who gets your words on the left, and the agent who is speaking on the right. The microphone on the left turns amber while you talk. A speaking agent appears in green with its picture, name and waves, and agents waiting to be read line up at the right end. A faint face with a dashed ring and "···" is an agent you asked by voice who has not replied yet. Click a picture or name on the right to open that pane. Your words are sent even while a reply is being read. A "…" beside the name on the left means that a terminal cannot take them yet.

Converse follows the center pane: changing panes changes who you talk to, and replies from agents in other panes are read aloud too. To talk to one agent only, turn off **Settings → Voice → Converse follows the pane**. It is on by default and saved per browser. Turning it off during Converse returns you to Dictation. While it is off, so does switching panes. Your words go to the agent who was in the center when you began to speak, even if you change panes meanwhile. After a pause of 0.3 seconds, new speech goes to the new pane. Replies from every agent you talked to are read in the order they arrive, each with the name of its agent. If there is no agent or a send fails, your words stay in the editor. From another pane, **Enter** does not send them until you click the editor or change the text. Converse follows the pane only when you start it with voice on This machine and an agent on this machine.

If you press **Enter** right after speaking in Dictation, the composer waits for the words you have spoken so far and sends them once. Anything you say while `Finishing` is shown starts the next draft. The draft stays unsent if recognition takes more than 6 seconds, if the recipient changes or if you edit the text. Without new speech, Enter sends at once.

Switching panes before the words arrive keeps the original recipient. When separate messages for two agents arrive in order, the earlier draft goes to history (↑). Text you typed or edited and drafts with attachments or references stay in the editor. If the recipient changes or the words could belong to either pane, **Enter** in the editor keeps the draft. A notice above the editor explains how to send it. In the intended recipient’s pane, click the editor or edit the text, then press **Enter**.

After you speak in Dictation, **Enter** sends the text even while the terminal, the Reader or the agent list is selected. If the words have not appeared yet, it waits for them as described above. `Not sent · No words heard` appears if there were none, and nothing is sent. Enter keeps its usual meaning if you click or type in the terminal after speaking, while another field such as a search box is selected, or while a dialog or menu is open. Speaking again lets Enter send once more.

Kanaria can mistake an acronym for an ordinary Japanese word, such as 友愛 or 祝い for "UI". On MLX and CUDA, only sentences with such a word go to Whisper for a second listen. If Whisper hears the acronym, that word alone is corrected. Kanaria's text stays when Whisper hears the same word, when the two sentences differ a lot, or when Whisper fails. In tests on Apple Silicon, a second listen added 0.6 to 2 seconds.

Characters that only sound like コサイ, directly before 類似度 (similarity), become コサイン (cosine). Garbled forms such as プロムタボックス become プロンプトボックス (prompt box), and ディキテーション becomes ディクテーション (dictation). ホレリー, オレリー and similar forms become ORRERY. A two-digit number directly after a model name is written as its version: オーパス四十八 becomes オーパス4.8.

To add words, write the correct form and what was heard in `~/.orrery/voice_terms.json` on the machine that recognizes speech, for example `{"CI": ["試合"], "ノード": ["濃度"]}`. The correct form may be an acronym, or a Japanese word of two characters or more. It applies from the next utterance. Adding a common word triggers a second listen every time you say it. The file must be your own, and others must not be able to write to it.

Python 3.14 and later use `numpy==2.3.5`. Apple Silicon selects MLX. Linux or WSL2 with an NVIDIA GPU of at least 4 GB selects CUDA. Other systems use CPU-Light. On WSL2 grant microphone access to the Windows browser. CUDA library paths apply only to the voice process.

### Preinstall and remove

Run the shared installer from the repository root. The first command selects the hardware profile. The second prefetches CPU-Light only.

```sh
python3 bridge/voice_profiles.py install
python3 bridge/voice_profiles.py install --profile CPU-Light
```

Use the same base Python interpreter as the backend. If a patch upgrade or another change replaces it, close voice, remove only the private environment shown in ⓘ and reinstall with the updated Python. Keep the cached model.

Setup looks for uv on PATH and then at `~/.local/bin/uv`. When creating a private environment, setup downloads fresh packages to avoid inheriting write permissions from the shared uv cache. Existing verified environments are reused. If uv is unavailable, setup uses standard venv and pip, which require ensurepip in the base Python installation. If environment creation fails, check the cockpit backend log for `[orrery voice setup]`.

Environments live under `~/.cache/orrery/voice/venv-<profile>-<Python version>-<spec hash>` and models under `~/.cache/orrery/voice/<profile>` (plus `~/.cache/orrery/voice/Kanaria` for CPU-Light Japanese). At startup, setup checks ownership and permissions, the Python binary and configuration, library contents, direct package versions, model revision and hashes in full, keeping the verified snapshot inside the standby worker. Before loading weights for each session, the worker checks that nothing changed; any change or missing file terminates the worker without loading so the next start runs full verification again. Invalid environments remain untouched. A changed package specification creates a separate environment and leaves earlier versions in place. To uninstall, close voice and remove the directories shown in ⓘ (including `Kanaria` for CPU-Light) using your file manager.

During setup, each progress update allows up to 30 minutes for the next step. The CLI allows 30 minutes for the entire installation. Cancelling can leave a `.partial` directory. Retrying creates a fresh directory. Stop all sessions and installers before removing unwanted older versions or interrupted downloads.

</details>


## Dictate a new task

With voice recognition installed, open **New agent** and select the microphone in the task field. Speech is inserted at the cursor. Check the text before starting the agent with the launch button.
