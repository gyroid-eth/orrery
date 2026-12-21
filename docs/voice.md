# 声で下書きを作る・エージェントと会話する

[English](en/voice.md)

| やりたいこと | 選ぶモード | 送信するタイミング |
| --- | --- | --- |
| 文章を確認してから送る | ペンの **Dictation**（初期設定） | 下書きを直して Enter を押したとき。複数の宛先や別の機械の相手にも使えます。 |
| 声で質問して返事を聞く | 吹き出しの **Converse** | 話し終えるたびに確認なしで送信します。宛先は手元または別の機械の 1 人です。 |

## まずは下書きで試す

1. デスクトップアプリかブラウザで cockpit を開き、入力欄の **マイク** を押します。ブラウザや OS がマイクの使用許可を求めたら許可します。
2. 初回に容量が表示されたら **Install & Start** を押します。音声認識のダウンロードの目安は CPU-Light で 800 MB（JA 用 Kanaria 導入時は +350 MB）、MLX で 2.5 GB、CUDA で 4 GB です。導入済みならこの手順はありません。
3. 入力欄に **Listening** と出たら「今日の変更を三つにまとめて」と話し、1 秒ほど黙ります。文字が下書きの末尾に入ります。続けて話すと、同じ下書きに追記されます。
4. 右端の **■** で聞き取りを終了します。下書きと宛先は残ります。文字と宛先を確認し、送るなら **Enter** を押します。試すだけなら下書きを消してください。

言語を間違えて認識するときは、入力欄の **Auto**（自動判定）を **JA**（日本語）か **EN**（英語）に変えます。話している途中の変更は次の発話から有効です。選択はブラウザに保存されます。

## 返事を声で聞く

**自動送信では、聞き間違いや周囲の会話もそのまま送られます。** Demo で隠れるのは画面上の表示だけです。返信の原文が周りの人にも聞こえるので、必要に応じてイヤホンを使ってください。

### 会話を続ける（Converse）

1. 稼働中のエージェントを 1 人選び、音声を閉じていればマイクを押します。入力欄の **吹き出し** を押します。
2. 読み上げを初めて使うときは **Install & Start** で日英の音声をまとめて導入します（Node.js 込みで約 300〜400 MB）。**Idle** や **Loading models** の間は待ちます。
3. **Listening** で質問し、ひと呼吸置きます。送信後は **Thinking** で返事を待ち、**Speaking** で読み上げを聞きます。全文は Reader で確認できます。
4. **Listening** に戻ったら続けて話せます。下書きに戻すには **ペン** を押します。読み上げと返事の待機が終わり、Auto-send とスピーカーは両方オフになります。

Converse では空の入力欄が折りたたまれます。文字を打つには **キーボード**（Type a message）を押します。下書きや添付がある間は欄が開いたままになります。

### 自動送信だけ使う（Dictation）

手元の稼働中のエージェントを 1 人選び、**Listening** で **稲妻と矢印**（Auto-send）を押します。次の発話から直接送信されます。返事は Reader に届きます。もう一度押すと下書きに戻ります。宛先の変更や音声の終了でも自動送信は解除されます。

**スピーカー** をオンにすると Auto-send の返事も読み上げます。スピーカーだけをオンにしても下書きは自動送信されません。どちらも最初はオフです。Converse では両方が組み込まれているため、この 2 つのボタンは表示されません。

## 返事を遮る・音声を閉じる

デスクトップでは入力欄の **右端の四角（■）** を使います。

| 表示 | ■ を押すと |
| --- | --- |
| Listening | 聞き取りを止めて音声を閉じます。 |
| Thinking | 返事を待つのをやめて音声を閉じます。送信済みの依頼は取り消せません。 |
| Speaking | 返事だけを止めて Listening に戻ります。**閉じるにはもう一度押します。** |

読み上げ中は波形を押すか **Esc** でも遮れます。ブラウザのエコー除去が有効と確認できた場合は、声でも割り込めます。確実に次の質問を伝えるには、手動で遮り、Listening に戻ってから話してください。

声で割り込むときの感度は **Settings → Voice → Interruption sensitivity** で選びます。初期値は **Standard** です。小さな声で遮りたいときは **High**、話していないのに再生が止まるときは **Low** を選びます。設定はブラウザごとに保存され、再生中に変更すると次の音声クリップから反映されます。

導入前に見送るには **Cancel**、導入の進捗が出てから中断するには **■** を押します。再開するにはマイクからやり直します。

## 別の機械で音声を処理する

たとえば、手元の PC で話し、GPU のある PC に認識と読み上げを任せられます。**Voice machine** が変えるのは音声の処理先です。依頼を送るエージェントは入力欄で選びます。

1. 両方の cockpit、手元の Telemetry dashboard、処理先の Peer Mail を音声中継に対応した版に更新します。既存の Peer Mail 接続を使うので追加ポートやスマホアクセスの設定は不要です。
2. 処理先で **Settings → Voice → Voice machine → This machine** を選び、上の手順でマイクと、必要ならスピーカーの初回導入を済ませます。音声を閉じ、cockpit は起動したままにします。
3. 手元の **Settings → Voice → Voice machine** でペアリング済みの処理先を選びます。認識用のプロファイルと **Speech**（読み上げ）の導入表示を確認し、マイクを押します。

切り替えると現在の音声は終了します。選択はブラウザごとに保存されます。別の機械への自動導入や手元への自動切り替えはありません。手元で処理するには既定の **This machine** を選び直します。

## スマホの Reader で話す

1. 先に cockpit で認識と読み上げを導入し、デスクトップの音声を閉じます。[スマホから HTTPS で接続](mobile.md)し、Reader で相手の会話を開きます。
2. **マイク** をタップして使用を許可します。**Starting** が **Ready** に変わったら話せます。最初は Dictation で、文字が下書きに入ります。
3. 会話するには **吹き出し** をタップします。**確認画面はありません。** Converse と Ready を確認して話すと、そのまま送信されます。**Voice details** の − / ＋ で読み上げ速度を 0.5〜2.0 倍に調整できます。エコー除去を確認できる端末では、**Voice details → Interruption sensitivity** で割り込みの感度も選べます。
4. 再生中は **マイク** で返事を遮り、**■** で音声を終了します。ページを非表示にしても終了します。

## 困ったとき

| 表示・症状 | 対処 |
| --- | --- |
| Microphone access denied / No microphone found | マイクの接続と OS・ブラウザ・アプリの許可を確認します。WSL2 では Windows 側のブラウザに許可します。AudioWorklet 対応のブラウザが必要です。 |
| Voice in use in another window | 同じ backend で使えるのは一度に 1 ウィンドウです。ほかの画面で音声を閉じます。 |
| Select one active agent / Recipient changed · Dictation | 宛先を 1 人に絞り、吹き出しを押し直します。Auto-send は手元の 1 人だけが対象です。 |
| Still waiting · Repeat after reply / Too long | 返事が終わってから、または短く区切って話し直します。約 5 分に達した発話は破棄されます。 |
| Check terminal · Not confirmed / Check terminal draft | 重複送信を避けるため、話し直す前に端末で送信済みか確認します。残った下書きは送るか消します。 |
| Check Reader · Dictation / Use text for this turn | Reader の履歴を確認し、未送信なら文字で送ります。承認操作は画面で行います。 |
| Restart on CPU | MLX や CUDA が失敗した場合に押します。必要なら CPU-Light を導入し、Listening に戻ってから話し直します。 |
| Peer voice unsupported / Peer unreachable | 前者は中継に対応した版に更新します。後者は処理先の cockpit と接続を確認します。 |
| Set up voice in cockpit first. / Set up playback in cockpit. Dictation only. | スマホでは導入できません。cockpit で前者はマイク、後者はスピーカーから導入します。 |

## 仕組みと管理

<details>
<summary>音声の送信先・返信の照合・割り込み判定</summary>

This machine では cockpit の機械で処理します。手入力と同様に下書きは原文でブラウザの `localStorage` に保存されます。別の機械を選んだ場合、設定画面は導入の目印だけを確認し、起動時にファイルを検証します。

選んだ相手と Peer Mail の証明書で相互認証し、マイク音声（16 kHz、モノラル PCM16、発話フラグ付き）、認識言語、読み上げる返信の原文と話者、再生・割り込み・応答待ちなどの制御信号を送ります。相手から文字起こし、音声（WAV）、処理状態が戻ります。Demo 中も原文を使います。宛先選択、送信同意、返信照合、割り込み判定は手元で行い、エージェントへの送信先は変わりません。

通常は約 0.8 秒の無音で発話を区切ります。「あとね、この」など日本語が途中で切れた場合は計 1.5 秒まで待ち、続きがあればまとめます。

デスクトップの Converse の送信文には短い口語での返信を求める合図とターン識別子が付き、初回ターンには口語プレーンテキスト・ツール前の短い一言を促す案内、読み上げ割り込み後の次ターンには未再生分を既読扱いしない案内を含みます（Reader では既定のマイク印に折り畳まれます）。ツール前の短い一言に続いて同じターンで本回答が届いた場合も連続して読み上げます。

Claude、Codex、dsh、Hermes、Antigravity で共通の送信経路を使います。別マシンへの Converse は最新の名簿と fresh 対応端末で本人を一意に確認し、送信準備が成功した場合だけ送信します。旧版や履歴欠落時は口述に戻ります。Auto-send と Converse は Reader の履歴が必要です。送信後のユーザー文と一致したターンの返信から各 1,800 文字まで読み上げ、Converse ではツール実行を挟む同一ターンの後続返信も連続して読み上げます（割り込み・Esc・新しい人間入力・独立タイムアウトで待機を終了します）。履歴がない場合は送信しません。Converse は Mail 通知と発話識別子より前の別入力を読み飛ばします。照合後に別の入力が入ると、その回だけ読み上げを取りやめて Listening に戻ります。Auto-send は複数宛先、リモート宛先、承認には対応しません。

Converse では、対象変更など安全上の理由がある場合を除き、一時的な送信拒否や送信結果の未確定時も Listening に戻ります。送信結果が未確定（`unknown`）の発話は自動再送しません。ローカル端末が `pane-not-attached` または `terminal-unavailable` で明示的に拒否した場合のみ、同じ送信先を再取得できれば1回だけ再試行します。

エコー除去が確認できた場合、合成・デコード待ちや文間は監視せず、実際の再生中だけ端末内でマイク音量を監視します。20 ms単位で直近240 msの両端を含む12区間中10区間以上がしきい値を超えると再生を止めます。100 msの残響収束後、120 msのうち80 ms以上で発話を検出した場合に限り、停止判定前の最大360 msと後続音声を音声認識に渡します。継続がなければ保持音声を破棄します。長い残響や大きな環境音でも誤検出する場合があります。

同時利用はバックエンドごとに 1 窓です。導入後は切断または無発話・無応答 5 分で認識プロセスを終了します。OFF 時は音声プロセスとポーリングがありません。取得済みのモデルはディスクに残ります。

</details>

<details>
<summary>読み上げのモデル・容量・削除方法</summary>

Dictation のスピーカー、Converse、スマホの Reader で同じ音声を使います。初回の **Install & Start** で日英をまとめて導入します。Apple Silicon と Linux / WSL2（x86_64、arm64）に対応します。音声専用の Node.js 22.23.4 を自動で取得し、配布物と実行ファイルの SHA-256 を確認します。システムの Node.js や npm は使いません。固定版と保存先は ⓘ で確認できます。

- **日本語**は chibi-yomi が読みとアクセントを決め、chibi-tts が音声を作ります。chibi-runtime 0.2.0（WASM）、int4 モデル、辞書で約 11 MB です。いずれも Apache-2.0 です。
- **英語**は引き続き専用環境の Phonon（ptts 0.9.0）を使います。英語モデルと話者は Apache-2.0 です。

| 環境 | Node.js のダウンロード | 導入後の Node.js とライセンス | 日本語合計 |
|---|---:|---:|---:|
| Apple Silicon | 50 MB | 113 MB | 124 MB |
| Linux / WSL2 x64 | 57 MB | 125 MB | 136 MB |
| Linux / WSL2 arm64 | 57 MB | 122 MB | 133 MB |

Node.js は MIT と同梱の各ライセンスに従います。日英合計は英語の専用環境を含めて約 300〜400 MB（WSL2 x64 での目安、音声認識を除く）で、Python の配布版と環境の作成方法によって変わります。

宛先の @ 以降を除き、末尾に一致する最長の科学者の姓で話者を選びます。英語が Edwin、Preston、Easton の場合は日本語が **yamato**、Hadley、Harper の場合は **mio** です。未登録名と Demo は yamato／Preston です。コードブロックを除き、本文を標準入力で 1 文ずつ渡します。日本語を含む文は 24 kHz モノラルで合成し、再生中に次の 1 文を準備します。

削除する前に音声を終了してください。`~/.cache/orrery/voice/` 内で、目的に合わせて次のフォルダだけを削除します。

- **旧版のみ**の削除は ⓘ の Installed に残っている `irodori`、`irodori-speaker-v1`、`irodori-speaker-v2-*`、`speech-<platform>-0.2.0` が対象です。更新時には自動削除しません。旧版だけがある場合も、初回に新しい日本語音声の導入を案内します。
- **現在の読み上げ**を削除するには `chibi-tts`、`chibi-yomi`、`chibi-runtime-0.2.0`、`node-v22.23.4-<platform>`、`Phonon`、上記の英語話者 5 フォルダ、表示された `venv-Phonon-*` を削除します。音声認識のモデルと環境は残せます。

</details>

<details>
<summary>音声認識のモデル・事前導入・削除方法</summary>

This machine では導入前や利用中に ⓘ で保存先と固定版を確認できます。モデルは Hugging Face から取得します。表の容量はモデルのみで、パッケージと展開用の空き容量も必要です。

| プロファイル | 日英文字起こしモデル・固定リビジョン | 容量 | ライセンス | 直接導入するパッケージ |
| --- | --- | --- | --- | --- |
| MLX | `mlx-community/whisper-large-v3-turbo` · `a4aaeec0636e6fef84abdcbe3544cb2bf7e9f6fb` | 1.614 GB | Whisper MIT · conversion unspecified | `mlx-whisper==0.4.3`, `numpy==2.2.6` |
| CUDA | `mobiuslabsgmbh/faster-whisper-large-v3-turbo` · `0a363e9161cbc7ed1431c9597a8ceaf0c4f78fcf` | 1.622 GB | MIT | `faster-whisper==1.2.1`, `numpy==2.2.6`, `nvidia-cublas-cu12==12.9.3.13`, `nvidia-cudnn-cu12==9.29.0.40` |
| CPU-Light | `Systran/faster-whisper-small` · `536b0662742c02347bc0e980a01041f333bce120` | 0.486 GB | MIT | `faster-whisper==1.2.1`, `numpy==2.2.6` |
| Kanaria (JA) | `Parakeet-Inc/kanaria` · `3aa46a13011f357e7acb029e1ab0b4fa0986036a` | 0.287 GB | Apache-2.0 (ModernBERT-Ja-70M: MIT) | `sherpa-onnx==2.0.4`, `numpy==2.2.6` |

CPU-Light で言語を **JA** にしたときだけ Kanaria（q8・`sherpa-onnx`）を専用環境 `venv-Kanaria-*`（約 350 MB）で動かします。英語の略語はカタカナ、数字は漢数字になります。**EN** と **Auto** は `faster-whisper-small` のままで、切替は次の独立発話から反映されます（未完文の 1.5 秒結合中は元の言語を維持）。Kanaria が欠損・不正・失敗した場合は取得を試みず各プロファイルの Whisper に自動で戻ります。

**Settings → Orrery → Voice recognition model** で `Auto`（既定）／`Whisper`／`Kanaria (JA)` を選べます（ブラウザに保存、This machine のみ有効。別機械では無効化され Auto）。Apple Silicon（MLX）や GPU あり環境（CUDA）でも `Kanaria (JA)` を選べ、専用環境 `venv-Kanaria-*`（約 350 MB）を **Install & Start** で導入し、CPU で **JA** のみ認識します（**EN**・**Auto** は各プロファイルの Whisper に戻ります）。

Python 3.14 以降は `numpy==2.3.5` を使用します。Apple Silicon は MLX、Linux・WSL2 の NVIDIA GPU（4 GB 以上）は CUDA、それ以外は CPU-Light です。WSL2 の場合は Windows ブラウザにマイクを許可します。CUDA ライブラリのパスは音声プロセスだけに設定します。

### 事前導入と削除

リポジトリ直下で同じインストーラを呼び出せます。1 行目は自動選択、2 行目は CPU 版のみの事前取得です。

```sh
python3 bridge/voice_profiles.py install
python3 bridge/voice_profiles.py install --profile CPU-Light
```

専用環境にはバックエンドと同じベース Python を使います。パッチ更新などでベースが変わった場合は音声を閉じ、ⓘ に表示された専用環境だけを削除し、更新後の Python で再導入してください。モデルは残せます。

音声の導入時は PATH、`~/.local/bin/uv` の順に uv を探します。uv の共有キャッシュから書き込み権限を引き継がないよう、専用環境を作るときだけパッケージを新たに取得します。導入済みの環境はそのまま再利用します。uv が見つからない場合は標準の venv と pip を使うため、ベース Python に ensurepip が必要です。環境の作成に失敗した場合は、cockpit のバックエンドログで `[orrery voice setup]` を確認してください。

環境は `~/.cache/orrery/voice/venv-<profile>-<Python版>-<依存指定のハッシュ>`、モデルは `~/.cache/orrery/voice/<profile>`（CPU-Light の日本語モデルは `~/.cache/orrery/voice/Kanaria`）です。実行前に所有者と権限、Python 本体と設定、ライブラリの内容、直接依存の版、モデルのリビジョンとハッシュを確認します。検証に失敗した環境は実行も自動削除もしません。パッケージ指定が変わると別の環境を作り、旧版は残します。削除するには音声を閉じて、ⓘ のモデル（CPU-Light では `Kanaria` も）と専用環境のフォルダをファイル管理アプリから削除します。

導入中は入力欄に進捗が表示されるたびに次の進捗まで最大 30 分待ちます。CLI は導入全体で最大 30 分です。中断するとキャッシュに `.partial` フォルダが残る場合があります。再試行は新しいフォルダで始まります。不要な旧版や中断分を削除する場合は、すべての音声セッションと導入処理を終了し、対象を確認してください。

</details>
