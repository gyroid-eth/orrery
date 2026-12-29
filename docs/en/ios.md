# Use ORRERY on iPhone or iPad

[日本語](../ios.md) · [README](../../README.en.md) · [Phone setup](mobile.md)

**This prototype has never been tested on a physical iPhone or iPad.** There is no downloadable app.
You can keep both versions on your Home Screen. Use the web app for notifications and the Xcode build to try background calls.

## Start in Safari

1. [Turn on Phone access](mobile.md#turn-it-on-from-cockpit-settings) on a computer that stays awake. Connect your phone or tablet to Tailscale too.
2. Open your own HTTPS address from **Settings → Phone** in Safari, including the port. Check that the agent list loads. Keep this address for the Xcode build.
3. Choose **Share → Add to Home Screen**. Enable **Open as Web App** if offered. Launch from the new icon, tap the bell to enable notifications and grant permission. A Safari tab cannot receive these alerts.

## Features and limits

These are platform requirements and design choices. All device behavior in ORRERY remains unverified.

| Task | Home Screen web app | Xcode build |
|---|---|---|
| Read, send, use stickers and comment | Phone access page | Same page |
| Web Push | Requires iOS or iPadOS 16.4 or later and permission | Unsupported. No native push implementation either |
| Calls with the display off | Microphone interruptions reported | Tries to continue Call only when it can show a Live Activity with a stop button. Excludes Dictation |
| Document narration and Lock Screen playback controls | Unverified | Uses the same web audio and Media Session handlers. Background playback and controls are both unverified |
| Reinstall | No | Every 7 days with a free Personal Team |

## Install from Xcode

You need a Mac, Xcode 16 or later with support for your device OS, an Apple Account and a device running iOS or iPadOS 17 or later.

1. **Prepare the device.** Sign in under Xcode → Settings → Accounts. Connect the device by cable and trust the computer. After pairing, enable Settings → Privacy & Security → Developer Mode on the device. Restart and confirm.
2. **Open the project.** Clone the repository or extract its ZIP on the Mac. Open `ORRERY.xcodeproj` in [app/ios](../../app/ios/).
3. **Set the identifier and signing team.** Click the blue project icon. Under PROJECT → ORRERY → Build Settings → All, search for `ORRERY_BUNDLE_ID`. Replace the last part of `local.orrery.mobile` with your own unique letters and digits. The card adds `.card` automatically. Under TARGETS, select **ORRERY** and **OrreryCard** in turn. In Signing & Capabilities, enable Automatically manage signing and pick the same Team for both. Use Personal Team for a free account.
4. **Run on the device.** Choose **ORRERY** and the connected device in the toolbar. Click ▶ Run. If asked to trust the developer, verify your own identity under Settings → General → VPN & Device Management on the device, trust it and run again.
5. **Connect.** Paste the address you checked in Safari into ORRERY address and tap Connect. Allow microphone access when you try a call. Keep signing changes local.

### Ask an AI agent

Prepare the device (step 1) and keep it connected. Then give this request to Codex or Claude Code running on that Mac. This route has not been tried on a physical device yet.

```text
Read docs/en/ios.md in https://github.com/gyroid-eth/orrery and follow steps 2-4 of
"Install from Xcode" to install ORRERY on the connected iPhone.
- Choose an identifier nobody else uses. Tell me what it is at the end, because I will need the same one next time
- I will handle the Apple Account sign-in, passwords and prompts on the iPhone. Stop and tell me where to tap when you need me
- If there is more than one Team, ask me which one to use
- Keep the signing changes on this Mac only
```

Connect the app yourself (step 5). To reinstall after 7 days, ask on the same Mac to use the same identifier and Team again.

The iPhone preview in Codex Cloud does not install the app on your phone. [Installing it takes a Mac with Xcode](https://help.openai.com/en/articles/20001545-using-codex-cloud).

**If the app stops opening after 7 days**, select the same device and click Run again on the same Mac with the same project, team and identifier. Free provisioning profiles expire 7 days after issue. A Personal Team can register up to 3 devices per platform.

## Troubleshooting

- **Cannot connect** — If Safari also fails, check that the computer is awake, Phone access is on, both devices are on Tailscale, and the access policy and port are correct. After a connection failure, correct the HTTPS address in the app. Resolve any certificate warning before continuing.
- **Signing failed** — Change the shared identifier if already taken. Check that both targets have the same team.
- **No notifications** — Check the bell in the Home Screen web app and the device notification settings. Microphone permission in the Xcode build does not enable alerts.
- **Audio stopped** — Return to the app to resume playback or restart the call. If the stop button does not respond, unlock and tap End call. During a connection loss the app can hold the microphone for up to about two minutes while reconnecting.

## References

[Apple · Xcode](https://developer.apple.com/documentation/xcode/running-your-app-in-simulator-or-on-a-device) · [Apple · Personal Team](https://developer.apple.com/support/compare-memberships/) · [WebKit · Web Push](https://webkit.org/blog/13878/web-push-for-web-apps-on-ios-and-ipados/) · [Apple · WKWebView](https://developer.apple.com/forums/thread/760767) · [WebKit #236509](https://bugs.webkit.org/show_bug.cgi?id=236509) · [WebKit · Media Session](https://webkit.org/blog/11648/new-webkit-features-in-safari-15/)
