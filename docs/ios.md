# iPhone・iPad で使う

[English](en/ios.md) · [README](../README.md) · [スマホの設定](mobile.md)

**試作です。iPhone・iPad の実機では一度も動作を確認していません。** アプリの配布はありません。
通知にはホーム画面の Web 版を使い、バックグラウンドでの通話を試したいときは自分でビルドしたアプリも置けます。

## まず Safari で開く

1. 起きているパソコンで [Phone access をオン](mobile.md#cockpitのsettingsからオンにする)にし、端末でも Tailscale を接続します。
2. **Settings → Phone** に表示された自分の HTTPS アドレスをポート番号ごと Safari で開きます。エージェントの一覧が見えれば接続できています。このアドレスをアプリでも使います。
3. **共有 → ホーム画面に追加** を選びます。「Web アプリとして開く」があればオンにします。追加したアイコンから開き、ベルで通知を有効にして許可します。Safari のタブでは通知を受け取れません。

## できることと制約

以下は OS の条件と実装上の違いです。ORRERY での実機動作はすべて未確認です。

| 用途 | ホーム画面の Web 版 | 自分でビルドしたアプリ |
|---|---|---|
| 読む・送る・付箋・コメント | Phone access の画面 | 同じ画面 |
| Web 通知 | iOS・iPadOS 16.4 以降で許可が必要 | 非対応。独自の通知機能もありません |
| 画面を消して通話 | マイクが止まる報告あり | Call 中に停止ボタン付きのライブアクティビティを出せた場合に継続を試みます。Dictation は対象外 |
| 文書の読み上げ・ロック画面での再生操作 | 未確認 | Web 版と同じ音声と Media Session を使用。バックグラウンドでの継続も操作も未確認 |
| 入れ直し | 不要 | 無料の Personal Team では 7 日ごと |

## Xcode から入れる

Mac、端末の OS に対応した Xcode 16 以降、Apple Account、iOS・iPadOS 17 以降の実機が必要です。

1. **端末を準備する。** Xcode の Settings → Accounts でサインインします。端末をケーブルでつなぎ、信頼を許可します。ペアリング後、端末の「設定 → プライバシーとセキュリティ → デベロッパモード」をオンにし、再起動後に確認します。
2. **プロジェクトを開く。** リポジトリを Mac にクローンするか ZIP を展開し、[app/ios](../app/ios/) の `ORRERY.xcodeproj` を開きます。
3. **識別子と署名を設定する。** 左の青いプロジェクト → PROJECT → ORRERY → Build Settings → All で `ORRERY_BUNDLE_ID` を検索します。値を自分だけの識別子（例の `local.orrery.mobile` の末尾を自分で決めた英数字に変更）にします。カードには自動で `.card` が付きます。TARGETS の **ORRERY** と **OrreryCard** の両方で Signing & Capabilities → Automatically manage signing をオンにし、同じ Team を選びます。無料なら Personal Team です。
4. **実機で実行する。** 上部で **ORRERY** と接続した端末を選び、▶ Run を押します。開発元の信頼を求められたら、端末の「設定 → 一般 → VPNとデバイス管理」で自分の開発元を確認して信頼し、再実行します。
5. **接続する。** ORRERY address に Safari で確認したアドレスを貼り、Connect を押します。マイクは通話を試すときに許可します。署名設定の変更は手元だけに残してください。

### AI に頼む

端末の準備（手順 1）を済ませ、端末を Mac につないだまま、その Mac で動く Codex や Claude Code に次の文を渡します。この頼み方は、まだ実機で試していません。

```text
https://github.com/gyroid-eth/orrery の docs/ios.md を読み、
「Xcode から入れる」の手順 2〜4 のとおりに、つないである iPhone へ ORRERY を入れてください。
- 識別子は、ほかの人と重ならない物を決めてください。次も同じ物を使うので、最後に教えてください
- Apple Account のサインイン、パスワード、iPhone 側の許可は私がします。必要になったら止まって、押す場所を教えてください
- Team が複数ある時は、どれを使うか私に聞いてください
- 署名のための変更は、この Mac の中だけに残してください
```

最後の接続（手順 5）は自分でします。7 日後に入れ直す時は、同じ Mac で「前と同じ識別子と Team で入れ直して」と頼みます。

Codex Cloud の iPhone の試し画面は、アプリを iPhone に入れません。[入れるには Mac と Xcode が要ります](https://help.openai.com/en/articles/20001545-using-codex-cloud)。

**7 日後に開かなくなったら**、同じ Mac で同じプロジェクト・Team・識別子を使い、同じ端末を選んでもう一度 Run します。無料枠ではプロビジョニングプロファイルが発行から 7 日で失効し、登録できる端末はプラットフォームごとに 3 台までです。

## 困ったとき

- **つながらない** — Safari でも開けなければパソコンのスリープ、Phone access、両端の Tailscale、接続ポリシーとポート番号を確認します。アプリで接続に失敗したら入力欄で HTTPS アドレスを直します。証明書の警告が出たら先に接続設定を直してください。
- **署名エラー** — ID が使用済みなら共通の値を変更します。カードの Team とアプリの Team が一致するか確認します。
- **通知が来ない** — ホーム画面の Web 版からベルと端末の通知設定を確認します。アプリのマイク許可では通知は届きません。
- **音声が止まる** — アプリに戻り、再生または通話を再開します。通話の停止ボタンが反応しないときはロックを解除して End call を押します。通話中に接続が切れると、再接続のため最長約 2 分マイクを保持します。

## 参考

[Apple · Xcode](https://developer.apple.com/documentation/xcode/running-your-app-in-simulator-or-on-a-device) · [Apple · Personal Team](https://developer.apple.com/support/compare-memberships/) · [WebKit · Web Push](https://webkit.org/blog/13878/web-push-for-web-apps-on-ios-and-ipados/) · [Apple · WKWebView](https://developer.apple.com/forums/thread/760767) · [WebKit #236509](https://bugs.webkit.org/show_bug.cgi?id=236509) · [WebKit · Media Session](https://webkit.org/blog/11648/new-webkit-features-in-safari-15/)
