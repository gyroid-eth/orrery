# Cua Driver と ego lite を入れる

[English](en/screen-and-browser-setup.md) · [目的別索引](README.md)

ORRERY を入れたあとに、**Cua Driver** と **ego lite** を用意しておくことをおすすめします。

- **Cua Driver**: agent があなたの画面を見て確認したり（View）、クリックや入力で操作したり（Control）できるようになります。権限は ORRERY の画面からいつでも切り替えられます。
- **ego lite**: agent 専用のブラウザーで作業できるようになります。ログインしない公開用 profile と、ログイン済みの作業用 profile を分けて使えます。

---

## Mac の手順

### 1. Cua Driver を入れて許可する

1. [配布元の Cua Driver 0.55.0](https://github.com/trycua/cua/releases/tag/cua-driver-rs-v0.55.0) から macOS 版を入手し、配布元の SHA256・Developer ID・公証を確認して `CuaDriver.app` を配置します（PATH に無くても標準の Applications 配置を探します。別の場所へ置いた場合は `AGENTSTACK_CUA_DRIVER` に実行ファイルのパスを指定します）。
2. macOS の **システム設定 → プライバシーとセキュリティ** で、`CuaDriver.app` に次の 2 つを許可します。
   - **画面収録**
   - **アクセシビリティ**

詳しい導入・署名確認や通信設定は [Computer use（準備）](computer-use.md#driver-setup) を参照してください。

### 2. ego lite を入れて profile を登録する

1. [ego lite 公式サイト（lite.ego.app）](https://lite.ego.app/) から macOS 用の DMG を入手して入れ、`ego lite.app` を開きます。
2. アプリの初回の案内（onboarding）を最後まで進めます。これで `ego-browser` コマンドが PATH（ふつう `~/.local/bin`）に入ります。
3. ターミナルで `command -v ego-browser` を実行し、パスが表示されれば準備完了です（`ego lite.app` は起動したままにしておきます）。
4. ORRERY の **Settings → Browser**（または NEW AGENT の **Browser Settings ↗**）を開き、**ego lite profiles** で公開用（ログインなし）またはログイン用の profile を登録します。

### 3. ORRERY で確かめる

1. Cockpit の **[+ NEW AGENT](usage.md#new-agent)** を開き、**Computer use** で **View**・**Control**、**Browser** で **ego lite**（**No sign-in** または **Sign in**）が選べることを確かめます。
2. **画面操作が通ることの確認**: **View** を選んで起動した agent に「今開いている窓の数を数えて」と頼み、答えが返れば画面操作は通っています。
3. **ブラウザーが通ることの確認**: **ego lite** を選んで起動した agent に「example.com を開いてタイトルを教えて」と頼み、ページが開いてタイトルが返ればブラウザー操作は通っています。

---

## Windows（WSL2）の手順

| 入れるもの | 入れる場所 |
|---|---|
| Cua Driver | Windows（WSL の中には入れない） |
| ego lite | Windows（WSL の中には入れない） |
| My Browser に使うブラウザー | Windows のふだんのブラウザー（Chrome・Brave・Edge） |
| Temporary に使うブラウザー | WSL の中（Linux 版のChrome・Chromium・Brave・Edge・Vivaldiのどれか） |

ORRERY と agent は WSL の中で動き、Windows の Cua Driver・ego lite・My Browser で使うブラウザーを WSL から呼び出します。Temporary を使う場合は、NEW AGENT の Browser に出る案内または [WSL の Temporary に使うブラウザーの入れ方](delegation.md#dshhermes-の既定ブラウザー) に従って WSL の中に入れます。

### 1. Cua Driver を Windows 側に入れて daemon を動かす

1. [配布元の Cua Driver 0.55.0](https://github.com/trycua/cua/releases/tag/cua-driver-rs-v0.55.0) から Windows 版（`cua-driver.exe`）を入手し、Windows 側で SHA256 と Authenticode 署名を確認します。PATH にない場合は、WSL 側から見えるパスを `AGENTSTACK_CUA_DRIVER` に指定します。
2. Windows 側で次の 3 つを確かめます。
   - **daemon が動いているか確かめる**: 対話ログオンした Windows の PowerShell で `cua-driver.exe autostart status` を実行し、稼働中であることを確認します。
   - **WSL interop が有効**: WSL から Windows の実行ファイル（`cua-driver.exe`）を呼べる状態にします。
   - **同じアカウント・昇格なしで動かす**: daemon と WSL 側を同じ Windows アカウント・昇格なし（Limited）に揃えます。

手動での daemon 起動や、利用状況送信・自動更新確認を止める手順の詳細は、[Computer use（準備）](computer-use.md#driver-setup) と [利用状況送信と自動更新確認](computer-use.md#driver-privacy) を参照してください。

### 2. ego lite を Windows 側に入れて profile を登録する

1. WSL2 で **WSL interop** を有効にします。
2. Windows 側で [ego lite 公式サイト（lite.ego.app）](https://lite.ego.app/) から installer を入手して入れ、**ego lite** を開いて初回の案内（onboarding）を最後まで進めます。
3. **新しく開いた** PowerShell で `Get-Command ego-browser` を実行し、`ego-browser` が見つかれば準備完了です（ego lite は起動したままにしておきます）。
4. ORRERY の **Settings → Browser**（または NEW AGENT の **Browser Settings ↗**）を開き、**ego lite profiles** で公開用（ログインなし）またはログイン用の profile を登録します。

WSL2 の各 harness で ego lite を使うときの条件は [WSL2 の子で ego lite を使う](launchers.md#wsl2-の子で-ego-lite-を使う) を参照してください。

### 3. ORRERY で確かめる

1. Cockpit の **[+ NEW AGENT](usage.md#new-agent)** を開き、**Computer use** で **View**・**Control**、**Browser** で **ego lite**（**No sign-in** または **Sign in**）が選べることを確かめます。
2. **画面操作が通ることの確認**: **View** を選んで起動した agent に「今開いている窓の数を数えて」と頼み、答えが返れば画面操作は通っています。
3. **ブラウザーが通ることの確認**: **ego lite** を選んで起動した agent に「example.com を開いてタイトルを教えて」と頼み、ページが開いてタイトルが返ればブラウザー操作は通っています。

---

## うまくいかないとき

- **NEW AGENT の Computer use が薄くて選べない・Off しか出ない**: 画面下部やボタンにポインターを乗せると理由が出ます。Mac は `CuaDriver.app` の **画面収録**・**アクセシビリティ** 許可を、Windows（WSL2）は対話ログオン中の daemon・アカウントと昇格状態の一致・WSL interop を確認します（[NEW AGENT の Computer use が薄くて選べない](troubleshooting.md#computer-use-unavailable)）。
- **ego lite が選べない・起動前に止まる**: ego lite が起動しているか、**Settings → Browser** の **ego lite profiles** に profile が登録されているかを確認します。使えない理由は NEW AGENT の Browser の下に 1 行で出ます（[Dashboard の Browser](dashboard.md#browser)・[WSL2 の子で ego lite を使う](launchers.md#wsl2-の子で-ego-lite-を使う)）。
- **Antigravity で Browser が表示されない・起動が止まる**: Antigravity のグローバル MCP 設定で Chrome MCP が有効だと Browser の選択肢が表示されず、Cua Driver を直接有効にしていると起動が止まります（[Computer use](computer-use.md#new-agent)）。
- **普段の Chrome・Brave・Edge を使いたい（My Browser）**: ego lite の代わりに **My Browser** を使う場合は、そのブラウザーでリモートデバッグを有効にし、接続許可が出たらブラウザー上で **Allow** を押します（[My Browser を選んだ agent がブラウザーにつながらない](troubleshooting.md#my-chrome-unavailable)）。

---

## 関連ガイド

- [Computer use](computer-use.md) — 権限の切り替え、署名確認、通信設定の詳細
- [ブラウザーと computer use: 何が届くか、人がやること](delegation.md#ブラウザーと-computer-use-何が届くか人がやること) — 5 harness × Mac / Windows の一覧
- [WSL2 の子で ego lite を使う](launchers.md#wsl2-の子で-ego-lite-を使う) — WSL2 の sandbox 条件とパス変換
- [OpenCode Go・DeepSeek・Local LLM を設定する](native-setup.md) — 中継接続時の既定値と `dsh` / `Hermes` の準備
