### Send keyboard input to remote terminals from the desktop cockpit

- Focus a remote terminal snapshot to type, navigate approval prompts, or interrupt with Ctrl-C. The snapshot refreshes after input, and failed delivery shows its reason beside the composer.
- The composer submits multiline drafts as a single prompt through the remote terminal relay. It reports the terminal's refusal reason and identifies drafts that remain in the pane awaiting submission.
- A send to local and remote agents proceeds independently for each recipient. The composer keeps the draft for recipients that still need attention and guards against sending it twice.
