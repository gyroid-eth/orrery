# Android アプリで使う

[English](en/android.md) · [README](../README.md) · [ドキュメント索引](README.md) · [スマホで状況を見る](mobile.md)

ORRERY の Android アプリは、[スマホの画面](mobile.md)をそのまま開きます。ブラウザーと違うのは次の 4 つです。

- 画面を消しても、声の会話が続きます。
- つながらない時に、原因と次にやる事を出します。
- 返事が要る時に、通知が届きます。
- 新しい版が出ると、1 度だけ知らせます。自動では入れません。

必要な物は、Android 12 以上のスマホと、[Phone access をオン](mobile.md#cockpitのsettingsからオンにする)にしたパソコンです。いつも電源が入っていて眠らないパソコンを選びます。通知には Google Play 開発者サービスも要ります。

## 入れる

1. スマホで [最新の版の ORRERY-Android.apk](https://github.com/gyroid-eth/orrery/releases/latest/download/ORRERY-Android.apk) を開き、download します。
2. download した file を開きます。初めての時は、ブラウザーからアプリを入れてよいかを Android が聞くので、許可します。後で設定から戻せます。
3. **ORRERY** を開きます。

## つなぐ

画面の案内のとおりに進めます。

1. **Connect to your computer**: Tailscale が無い時は **Get Tailscale**、切れている時は **Open Tailscale** を押します。パソコンと同じ account で sign in します。
2. **Scan your computer's code**: パソコンの Cockpit で **Settings → Phone** を開くと、設定が済んでいれば **Android app** に QR コードが出ます。**Scan code** で読みます。初めての時は、読み取りの準備に 1 分ほどかかる事があります。**Type the address** で、同じ画面の Address を打つ事もできます。
3. **Connected to …**: 出た住所が自分のパソコンの物かを見ます。**Turn on notifications** を押すと、返事が要る時に通知が届きます。後からは、会話の上の **•••** → **Notifications** で変えられます。

## パソコンを替える

接続を待っている時やつながらない時は、**Switch computer** の一覧から別のパソコンを押します。普段は画面右上のパソコンの印を押すと、すぐ下に一覧が開きます。古い画面を使っている時は、アプリの icon を長く押して **Another computer** を選びます。

今まで使っていたパソコンは、更新後も入力し直さずに使えます。**Add a computer** から新しいパソコンを追加します。名前が同じ時はアドレスを見て選んでください。**Connected** が今の接続先です。**Checking…** の間は少しお待ちください。**Ready** は中継から応答があった印です。**No reply** でも押して試せます。つながらなければ、一覧で元のパソコンを押してください。使わなくなった接続先は一覧の **···**、**×**、**Forget** の順で消せます。

送信中や結果が分からない時、書きかけがある時は、確認してから切り替えられます。すでに届いている可能性があるため自動では送り直しません。切り替えると下書きや添付は失われ、通話と読み上げは止まります。新しいパソコンにつながると以前の通知は解除されます。通知が必要なら、新しいパソコンの会話で **•••** → **Notifications** を押してください。

## つながらない時

| 画面の文 | やる事 |
| --- | --- |
| Tailscale is off on this phone | Tailscale をオンにします。画面は自動で先へ進みます |
| Not in this phone's Tailscale | パソコンと同じ account で Tailscale に sign in し直します |
| No answer from the computer | パソコンを起こし、そちらの Tailscale がオンかを見ます |
| Phone access is off | Cockpit の **Settings → Phone** で **Phone access** をオンにします |
| Another Tailscale account | **Settings → Phone** の Owner と同じ account を使います |
| The secure connection failed | スマホの日付と、Tailscale の **HTTPS Certificates** を見ます |

## 通知

パソコンで Phone access をオンにすると、通知の部品も一緒に入ります。**Notifications aren’t ready on your computer** と出た時は、パソコンの ORRERY を新しくし、ネットにつながっているかを見て、Cockpit の **Settings → Phone** で **Phone access** を切って入れ直してください。

通知は、パソコンから Google を通ってスマホに届きます。中身は暗号化されていて、開けるのはこのスマホだけです。Google に分かるのは、届け先と時刻、大きさ、連絡先（Owner の mail address）です。別の端末で答えても、出ている通知は残ります。

スマホの設定で ORRERY を「強制停止」すると、次に開くまで通知は届きません。

## 画面を消して資料を聞く

Reader で[読み上げ](voice.md)を始めると、画面を消しても通知やイヤホンで操作できます。通常は通知に資料名と声の名前が出ます。Demo 中や設定を確認できない間は、名前を伏せて ORRERY と表示します。再生操作はそのまま使えます。PDF でロック画面の再生位置を動かすと、その文の先頭に移ります。一時停止中は位置だけが変わります。

一時停止から 30 分間は通知で再開できます。終了するときは通知の **Stop** を押します。

表示処理が停止したときは、アプリが一度だけ開き直します。宛先を確認できた場合は元の会話に戻ります。再び停止したら画面から再試行できます。

## 新しい版

1 日に 1 度、GitHub に新しい版があるかだけを見ます。スマホやパソコンの事は送りません。**Download** を押し、file を開くと上書きで入ります。設定は残ります。

## 試作の「ORRERY 試作」や、ブラウザーから移る

1. 上の手順でこのアプリを入れて、つなぎます。試作のアプリと並べて使えます。
2. Chrome で通知をオンにしていた時は、Chrome で会話の **•••** → **Notifications** を開き、**Disable on this phone** を押します。そのままだと同じ通知が 2 つ届きます。
3. 声の会話と通知を 1 度ずつ確かめてから、「ORRERY 試作」を消します。icon「ORRERY 記録」も一緒に消えます。
4. 前に Chrome で「ホーム画面に追加」や「アプリをインストール」をした ORRERY は、残っていると icon が 2 つ並び、通知も 2 つ届く事があります。長く押して **Another computer** が出る方が、このアプリです。出ない方を消します。

## スマホに残る物

残るのは、パソコンの住所と、通知の鍵と宛先です。backup には入りません。会話の文と agent の名前は残しません。添付のためにカメラで撮った写真は、スマホの Pictures に残ります。通知の欄に出ている物は、消すまで残ります。

## 自分で作る

source は [`app/android/`](../app/android/README.md) にあります。
