# Use the Android app

[日本語](../android.md) · [README](../../README.en.md) · [Docs index](README.md) · [Read Telemetry on your phone](mobile.md)

The ORRERY app for Android opens the [phone page](mobile.md) as it is. It adds four things to a browser:

- A voice conversation goes on while the screen is off.
- When it cannot connect, it says why and what to do next.
- You get a notification when an agent needs your reply.
- It tells you once when a new version is out. It never installs one by itself.

You need a phone with Android 12 or later, and a computer with [Phone access on](mobile.md#turn-it-on-from-cockpit-settings). Choose one that is always on and never sleeps. Notifications also need Google Play services.

## Install

1. On the phone, open [the newest ORRERY-Android.apk](https://github.com/gyroid-eth/orrery/releases/latest/download/ORRERY-Android.apk) to download it.
2. Open the downloaded file. The first time, Android asks whether your browser may install apps. Allow it; you can take that back in the phone's settings later.
3. Open **ORRERY**.

## Connect

The app guides you:

1. **Connect to your computer**: press **Get Tailscale** if it is missing, or **Open Tailscale** if it is off. Sign in with the same account as the computer.
2. **Scan your computer's code**: in Cockpit on the computer, open **Settings → Phone**. Once the setup is finished, **Android app** shows a QR code. Press **Scan code**. The first scan can take a minute to get ready. You can also press **Type the address** and type the Address shown there.
3. **Connected to …**: check that the address is your computer's. Press **Turn on notifications** to hear when an agent needs your reply. Later, change this from **•••** → **Notifications** above a conversation.

## Switch computers

While connecting or after a failed connection, tap another computer under **Switch computer**. When connected, tap the computer icon at the top right to open the list just below it. On an older page, hold the app's icon and choose **Another computer**.

The app keeps your current computer when you update. Choose **Add a computer** to save another. Check the address if two names match. **Connected** marks your current computer. Wait for **Checking…** to finish. **Ready** means the relay responded. You can still try a computer marked **No reply**. If a connection fails, tap your previous computer to go back. To remove an old entry, tap **···**, **×**, then **Forget**.

If you have a draft or an unconfirmed send, the app asks before switching. A message may already have arrived, so the app won’t resend it automatically. Switching discards unsent text and attachments and stops calls and reading. Once the new computer connects, the old notification registration is removed. To turn notifications on for the new computer, tap **•••** → **Notifications** in one of its conversations.

## When it does not connect

| The screen says | What to do |
| --- | --- |
| Tailscale is off on this phone | Turn Tailscale on. The screen goes on by itself |
| Not in this phone's Tailscale | Sign in to Tailscale with the same account as the computer |
| No answer from the computer | Wake the computer, and check that Tailscale is on there |
| Phone access is off | In Cockpit, turn on **Settings → Phone → Phone access** |
| Another Tailscale account | Use the account shown as Owner in **Settings → Phone** |
| The secure connection failed | Check the phone's date, and **HTTPS Certificates** in Tailscale |

## Notifications

Turning on Phone access also adds the notification part to the computer. If the app says **Notifications aren’t ready on your computer**, update ORRERY there, check its internet connection, then turn **Settings → Phone → Phone access** off and on in Cockpit.

Notifications go from the computer through Google to the phone. They are encrypted, and only this phone can open them. Google sees where and when they go, how large they are, and the contact address (the Owner's email). A notification stays on the phone when you answer on another device.

After you "Force stop" ORRERY in the phone's settings, notifications wait until you open it again.

## Listen with the screen off

Start [Read aloud](voice.md) in Reader. Use the notification or your headset to control playback with the screen off. The notification normally shows the document and voice names. In demo mode or while the app cannot verify that setting, it shows ORRERY and keeps the playback controls available. Seeking in a PDF on the lock screen moves to the start of the selected sentence. If paused, playback stays paused.

You can resume from the notification for 30 minutes after pausing. Tap **Stop** to end the session.

If the display process stops, the app reopens once. It returns to the previous conversation if it can confirm the recipient. If the process stops again, use the retry control on the screen.

## New versions

Once a day the app looks on GitHub for a newer version, and sends nothing about your phone or computer. Press **Download** and open the file to update. Your settings stay.

## Move from the trial app or a browser

1. Install and connect this app as above. It works next to the trial app.
2. If you had notifications on in Chrome, open a conversation in Chrome, tap **•••** → **Notifications** and press **Disable on this phone**. Otherwise each notification comes twice.
3. Try one voice conversation and one notification, then uninstall the trial app. Its second icon goes with it.
4. If you once added ORRERY to the home screen from Chrome, or installed it there, it stays as a second icon and can bring each notification twice. Hold each icon: the one that shows **Another computer** is this app. Remove the other one.

## What stays on the phone

The computer's address, and the keys and address for notifications. They are not part of a backup. The app keeps no conversation text and no agent names. A photo you take as an attachment stays in the phone's Pictures. Notifications already shown stay until you clear them.

## Build it yourself

The source is in [`app/android/`](../../app/android/README.md).
