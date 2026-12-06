<div align="center">

<img src="app/icons-src/orrery-1024.png" alt="ORRERY" width="96">

# ORRERY

**AI エージェントのタブを行き来して、伝言を運ぶのはもう終わり。**

Claude Code・Codex・Gemini・DeepSeek・Local LLM ── 異なる AI を 1 つのチームとして自律連携させる、<br>
ローカル完結のマルチエージェント Cockpit。

[English](README.en.md) · [90 秒紹介動画](https://youtu.be/JXoa93TQolU) · [何ができるか](#何ができるか) · [対応環境](#対応エージェント環境) · [1 行で始める](#始める) · [ドキュメント](docs/README.md#目的から選ぶ)

</div>

<br>

![異なるモデルの AI エージェントが自律的に分担・報告し、判断が必要な点だけが 1 画面に集約される ORRERY Cockpit](docs/images/guides/cockpit-hero.png)

<p align="center">
  <em>1 回の依頼から複数のエージェントが分担して動き、やり取りは関係図に可視化され、判断が必要な瞬間だけあなたに届きます。</em>
</p>

---

## なぜ ORRERY なのか

複数の AI エージェントを並行して使うほど、人間が「タブを行き来してコピペする伝言係」になってしまいます。ORRERY は、バラバラのターミナルを **ひとつのチームとコックピット** に変えます。

| これまでの複数タブ運用 | ORRERY でのチーム運用 |
| --- | --- |
| 計画・差分・レビューを人間がタブ間でコピペする | **ORRERY Mail で自律連携** — エージェント同士が直接依頼・報告・レビューを往復する |
| 誰が承認待ちか、誰が詰まっているか分からない | **`need you` と Mini Graph** — 連絡は光として走り、判断待ちは画面上部に一目で集約 |
| 数千行の生ターミナルログから要点を探す | **Reader で構造化表示** — 発言・ツール実行・表・参照ファイルを読みやすく整え、その場でプレビュー |
| 席を離れたら状況確認も指示出しも止まる | **tmux 常駐 ＋ スマホ/タブレット対応** — ブラウザを閉じても動き続け、外出先から安全に介入できる |

---

## 何ができるか

### 1. 異なる Provider・Harness を混ぜて、ひとつのチームにする

設計と統合は **Claude Code**、実装とテストは **Codex**、画面確認は **Gemini**、調査や下書きは **DeepSeek** や **Local LLM**——それぞれの得意分野を、同じ画面・同じ操作で組み合わせて動かせます。

`@` メンションや複数選択から同じ指示をまとめて送れ、**Visible recipients** を選べば各エージェントに互いの名前が共有され、そのまま **ORRERY Mail** で自律的に連携を始めます（宛先名を伏せる **Hidden recipients** も選べます）。

![Agents の選択モードと入力欄の @ から宛先を選び、同じ指示をまとめて送る](docs/images/guides/multi-send.gif)

<details>
<summary>5 体の混在チームが 1 回の依頼から自律分担・Mail 報告・統合まで終える様子を見る（GIF）</summary>

![Claude のオーケストレータが Codex・Gemini・DeepSeek・Local LLM の子に仕事を分け、子からの報告が Mail で届き、オーケストレータがまとめる](docs/images/guides/team-hero.gif)

</details>

詳しくは [複数の agent に同じ指示を送る](docs/manage-agents.md#send-to-several-agents) · [子 agent に仕事を分ける](docs/delegation.md)。

---

### 2. チームの動きと「今あなたを待っている仕事」が一目でわかる

エージェントが別のエージェントへ Mail を送ると、右の **Mini Graph** で送り手から受け手へ光（comet）が走り、件名と本文をその場で追えます。誰が思考中か・出力速度はどうか・誰が承認待ちかも、グラフ上のリングとバッジでひと目で把握できます。全画面の **Planetarium** に広げれば、大きなチームの親子関係ややり取りもまとめて俯瞰できます。

承認や返事を待っているエージェントは上部の **need you** に件数が集約されます。張り付いて監視する必要はなく、必要なときだけ 1 クリックで介入・まとめて終了できます。

<table>
  <tr>
    <td width="42%">
      <img src="docs/images/guides/read-mail.gif" alt="Mini Graph を光が走り、届いた Mail を一覧から開く">
    </td>
    <td width="58%">
      <img src="docs/images/cockpit_planetarium.png" alt="チーム全体の関係と状態を俯瞰する Planetarium 画面">
    </td>
  </tr>
</table>

<details>
<summary>need you の確認と複数エージェントの一括操作を見る（GIF）</summary>

![need you の数を見て、agent をまとめて選ぶ](docs/images/guides/select-agents.gif)

</details>

詳しくは [届いた ORRERY Mail を読む](docs/read-mail.md) · [Mini Graph で agent の詳細を見る](docs/inspect-mini-graph.md) · [agent の状態を見てまとめて選ぶ](docs/manage-agents.md)。

---

### 3. 生ログを追うのではなく、整った Reader で読んで判断する

ターミナルには発言・ツール呼び出し・長いコマンド出力が一気に流れてきます。**Reader** はそこから「発言・操作・結果」を構造化して取り出し、長い出力を折りたたんで人がすぐ判断できる形に整えます。Markdown の表や差分、エージェントが触ったファイルも、チップを押すだけでその場でプレビューできます。

![Reader で agent の返事を読み、参照ファイルを開く](docs/images/guides/read-a-file.gif)

詳しくは [Reader で作業と参照ファイルを見る](docs/read-a-file.md)。

---

### 4. 作業の途中でも、画面操作とブラウザ権限を安全に切り替える

「最初は権限なしで調査させ、必要な場面だけブラウザや画面操作を渡す」ことが、会話の途中で切り替えられます。

- **[画面操作（Computer use）](docs/computer-use.md)**: 「使わない・見るだけ・操作する」の 3 段階
- **ブラウザ操作**: ログイン済みの自分のブラウザか、cookie・ログインを引き継がない一時的なブラウザかを用途で選択

権限を切り替えるとエージェントは自動で起こし直され、会話の引き継ぎに対応したエージェントはそれまでの文脈を保ったまま作業に戻ります。

![agent の詳細で画面操作とブラウザ操作を切り替え、起こし直しの表示を経て作業に戻る](docs/images/guides/permission-switch.gif)

詳しくは [Mini Graph で agent の詳細と起こし直しを見る](docs/inspect-mini-graph.md)。

---

### 5. 席を離れても、スマホやタブレットから指揮を続ける

<table>
  <tr>
    <td valign="top">
      <p>外出先やソファからでも、スマホ・タブレットのブラウザでデスク上と同じエージェントたちを見られます。</p>
      <ul>
        <li>関係図とステータスから、誰が動いていて誰が承認待ちかを即確認</li>
        <li>作業ログを読み、完了を待たずに途中から割り込んで軌道修正（<strong>Steer</strong>）や承認を送信</li>
        <li>接続は <strong>Tailscale</strong> 経由のプライベート通信のみで、自分のアカウントからだけアクセス可能</li>
      </ul>
      <p>詳しくは <a href="docs/mobile.md">スマホから使う</a>。</p>
    </td>
    <td width="300" align="center">
      <img src="docs/images/guides/mobile.gif" alt="スマホで agent を選び、作業を読み、指示を送る" width="280">
    </td>
  </tr>
</table>

**さらに備えている仕組み:**

- **[作業中の割込指示（Steer）](docs/steer.md)** — 返事を待たずに、動いているエージェントへ途中から方針修正（Desktop / Mobile 両対応）
- **[ファイル予約（File Reservations）](docs/file-reservations.md)** — 複数エージェントが同じファイルを同時編集して衝突するのを防止
- **Obsidian・研究セット連携** — Vault 連携や論文ノート化スキル（`digest-paper`）もそのまま試せる（[Obsidian](docs/obsidian.md) · [研究セット](docs/research-set.md)）
- **ローカル完結・`tmux` 基盤** — デスクトップの Cockpit と ORRERY Mail はローカルの loopback のみで稼働し、ブラウザを閉じても作業は止まらない

---

## 90 秒でわかる紹介動画

エージェント同士が直接話すと開発の流れがどう変わるかを、図と実画面で約 90 秒にまとめています（日本語）。

<div align="center">

[![紹介動画「Orrery」（YouTube）](https://i.ytimg.com/vi/JXoa93TQolU/hqdefault.jpg)](https://youtu.be/JXoa93TQolU)

</div>

---

## 対応エージェント・環境

| カテゴリ | 対応内容 |
| --- | --- |
| **CLI / ハーネス** | **Claude Code** · **Codex** · **[Gemini（Antigravity）](docs/antigravity.md)** · **[dsh / Hermes](docs/native-setup.md)**（OpenCode Go・DeepSeek・Local LLM） |
| **モデル / 接続先** | Claude · OpenAI Codex · Gemini · DeepSeek · OpenCode Go · Local LLM（認証付き互換 API ほか — 詳細は [導入ガイド](docs/install.md)） |
| **対応 OS（公式）** | **macOS** · **Ubuntu 24.04 以降** · **Windows（WSL2 上の Ubuntu）** |
| **コミュニティ実装** | Windows ネイティブ版（WSL2 不要）: [KMYsqHRK/orrery-windows](https://github.com/KMYsqHRK/orrery-windows) · agent のチームの掲示板: [sxdxmx/orrery-board](https://github.com/sxdxmx/orrery-board) |

Claude / ChatGPT の契約アカウントがなくても、**OpenCode Go・DeepSeek・Local LLM だけ**ですぐに始められます。

---

## 始める

macOS または Ubuntu 24.04 以降（Windows は WSL2 上の Ubuntu）のターミナルで、次の 1 行を実行します。

```bash
curl -fsSL https://raw.githubusercontent.com/gyroid-eth/orrery/master/scripts/get.sh | bash
```

**設定や常駐サービスを勝手に書き換えません。** まずリポジトリを取得したあと、導入計画を表示し、`yes` と確認してから設定・起動へ進みます。

1. **前提ツール**: Python 3.11 以上・`git`・`tmux`・`curl`（足りない場合は installer が入れ方を案内して安全に止まります）
2. **計画を確認して `yes`**: 何をどこへ入れるかを確かめてから導入が進みます
3. **ブラウザで開く**: 最後に表示される URL（既定 `http://127.0.0.1:8791/cockpit.html`）を開くと、初回ガイド **[Your first flight](docs/first-flight.md)** がエージェント起動から Mail 確認まで順に案内します

> **いま使っている AI エージェントに導入を任せることもできます。**
> Claude Code や Codex にそのまま手順を渡してセットアップを進める方法は [agent と導入を進める手順](docs/install-with-agent.md) にまとめています。

Claude Code と Codex はそれぞれの CLI にログイン済みであればそのまま利用できます。[Gemini](docs/antigravity.md)・[OpenCode Go・DeepSeek・Local LLM](docs/native-setup.md)、[スマホからの閲覧](docs/mobile.md)、[Obsidian 連携](docs/obsidian.md)などの準備は各ガイドまたは [導入ガイド](docs/install.md) を参照してください。

---

## 仕組み

ORRERY は 2 つの repository で構成されています。この repository が操作画面（**cockpit**）を、姉妹 repository の [ORRERY Telemetry](https://github.com/gyroid-eth/orrery-telemetry) がエージェントの状態観測・**ORRERY Mail**・installer を担います。各エージェントは `tmux` の中で稼働するため、ブラウザを閉じても作業は止まりません。

![cockpit と Telemetry は同じ agent を見る 2 つの画面](docs/images/cockpit_telemetry_relation.svg)

---

## もっと知る

画面のどこに何があるかは [画面一覧](docs/cockpit-map.md) に番号つきで整理しています。

- [目的別のガイド](docs/README.md#目的から選ぶ)
- [画面一覧（番号つきマップ）](docs/cockpit-map.md)
- [導入・更新・アンインストール](docs/install.md)
- [設定と保存されるデータ](docs/configuration.md)
- [うまく動かないとき](docs/troubleshooting.md)
- [全体の設計](docs/ARCHITECTURE_OVERVIEW.md)

## コミュニティ実装

- [KMYsqHRK/orrery-windows](https://github.com/KMYsqHRK/orrery-windows) — `@KMYsqHRK` による Windows ネイティブ版（WSL2 不要・独立した別 repository として開発・保守されています。公式の Windows 対応は引き続き WSL2 上の Ubuntu です）。
- [sxdxmx/orrery-board](https://github.com/sxdxmx/orrery-board) — `@sxdxmx` による、agent のチームの掲示板です。ORRERY Mail の topic を使った名簿・計画・周回と、読むだけのビュワーを足します。本体は変えず、Mail と dashboard の公開の口だけを使う外付けのツールで、独立した別 repository として開発・保守されています（作者の確認は macOS のみ）。

## セキュリティとプライバシー

cockpit は `127.0.0.1` だけで待ち受け、ほかの機械からの接続は受けません。同じ機械の中では認証をしないので、信頼できないプログラムが動く機械では使わないでください。

端末の記録は `~/.orrery/history` に、入力の下書きと最近 50 件の送信はブラウザに残ります。機密を扱うときは、[保存されるデータ](docs/configuration.md#保存データとプライバシー)を先に確かめてください。

## ライセンス

この repository は **PolyForm Perimeter License 1.0.1** です（肖像画像を除く。下の「第三者コンポーネント」を参照）。source-available であり、OSI の意味での open source ではありません。全文は [LICENSE](LICENSE) にあります。© 2026 gyroid.

- 目的を問わず、使う・変える・配ることができます
- ただし、**このソフトウェアと競合する製品を他者に提供すること**はできません。無償の配布、別の言語への移植、service・library・plug-in としての提供も競合に含みます
- 無保証です。サポートは約束しません

## 第三者コンポーネント

ORRERY は ORRERY Telemetry、`tmux`、`xterm.js` などと連携します。この repository は ORRERY Mail のコードを含みません。ORRERY Mail のライセンスと第三者 notice は [ORRERY Telemetry](https://github.com/gyroid-eth/orrery-telemetry) を参照してください。

`assets/portraits/`・`assets/portraits_64/` の肖像画像は PolyForm Perimeter License の対象外です。各画像のライセンス（public domain、CC0、CC BY 4.0、CC BY-SA 2.0 / 4.0）、作者、出典、加工内容は [CREDITS.md](CREDITS.md) に従います。CC BY-SA の画像は、加工後の画像も同じ CC BY-SA で提供します。manifest / CREDITS にない portrait は配布承認済み asset とみなしません。ただし `assets/portraits_px/` のドット絵 50枚は、作者 gyroid が ChatGPT（OpenAI の画像生成）で文章の指示だけから生成したものです。写真は入力に使っていません。repository と同じ条件（PolyForm Perimeter License 1.0.1）で配布します。

## 不具合の報告

GitHub の Issues に報告してください。再現の手順、ORRERY と ORRERY Telemetry の起動 log、`/telemetry/health` の結果を添えると、原因を早く絞れます。
