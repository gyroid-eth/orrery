# Provider assets

These marks identify model providers; they do not imply endorsement.

## Qwen (`qwen.svg`)

- Official source: [Qwen GitHub organization](https://github.com/QwenLM), [organization avatar PNG](https://avatars.githubusercontent.com/u/141221163?v=4).
- Changes: the original PNG is embedded without tracing or geometry changes. An SVG alpha filter sets the visible colour to bone `#ece2cc`, matching the other provider assets. The light theme uses the existing black-logo filter.
- 利用は運営者の判断（2026-10-19）。
- Terms checked: no dedicated grant for logo redistribution or recolouring was found in the official material inspected. The [Qwen code license](https://github.com/QwenLM/Qwen/blob/main/LICENSE) is Apache 2.0; section 6 does not grant a general trademark license. The logo is not claimed to be Apache-licensed or CC0. The operator chose to use the bone-recoloured official avatar on 2026-10-19; this does not claim a dedicated grant from the owner.

## DeepSeek (`deepseek.svg`)

- Official source: [integration logo assets](https://github.com/deepseek-ai/awesome-deepseek-integration/tree/main/docs/_logo%20svg), [ICON.svg](https://raw.githubusercontent.com/deepseek-ai/awesome-deepseek-integration/main/docs/_logo%20svg/ICON.svg).
- The existing asset uses bone `#ece2cc` with unchanged geometry.
- [Official guidelines](https://github.com/deepseek-ai/awesome-deepseek-integration/blob/main/docs/_logo%20svg/guidelines.md) require accurate identification, no false endorsement, and respect for intellectual property; they restrict arbitrary modification and reserve revocation. They are not a blanket trademark license.

For the pre-existing Claude and OpenAI marks, see the Provider logos section of the root `CREDITS.md`.

## OpenCode Go (`opencode-go-dark.svg`, `opencode-go-light.svg`)

- Official source: [OpenCode brand assets](https://opencode.ai/brand).
- The two files are the official dark and light marks, reused unchanged for the light/dark theme switch.
- The mark identifies the OpenCode Go provider connection. Brand and trademark rights remain with the owner; no trademark license is claimed.
- 利用は運営者の判断（2026-11-29）。

## GLM (`glm.svg`)

- Official source: the [Z.ai site](https://chat.z.ai/) and its [logo SVG](https://z-cdn.chatglm.cn/z-ai/static/logo.svg). The [official organization avatar](https://avatars.githubusercontent.com/u/223098841?v=4) has an opaque dark background, so the site's SVG is used instead.
- Changes: the source SVG is embedded without tracing or redrawing. Only its separate background path (class `st194`, including its border) has opacity set to zero. The three foreground shapes retain their original geometry. As for Qwen, an SVG alpha filter sets the visible colour to bone `#ece2cc`; the light theme uses the existing black-logo filter. The outer viewBox trims transparent margins so the artwork shares the other provider marks' visual scale.
- 利用は運営者の判断（2026-11-08）。
- Terms checked: [Z.ai Terms of Use](https://chat.z.ai/legal-agreement/terms-of-service), last updated 2026-04-14, section V.2 restricts logo and other trademark use without prior written consent. No dedicated redistribution or recolouring permission was found in the official material inspected. The operator chose to use the bone-coloured official logo on 2026-11-08 with that restriction understood. This records the operator's decision and does not claim permission from the owner.

## Thinking Machines Lab (`thinking-machines.svg`)

- The official model card identifies Thinking Machines Lab as the maker of Inkling 2 Mini. [Model card](https://thinkingmachines.ai/model-card/inkling-2-mini/) · [Published weights and model card](https://huggingface.co/thinkingmachines/Inkling-2-Mini)
- The SVG embeds the official site favicon and applies a bone-coloured luminance filter so the two tones remain distinct under the light-theme filter. The source pixels and geometry are preserved. [Official favicon](https://thinkingmachines.ai/images/favicon-32x32.png)
- The mark identifies the model maker. The model weights' Apache 2.0 license concerns the weights. [Thinking Machines Lab service terms](https://thinkingmachines.ai/legal/terms/)

## Meta (`meta.svg`)

Meta の利用は運営者の判断（2026-12-19）。決定は 2 点に分かれる。(1) 公式ロゴを使う。(2) 他の作者の印と同じモノクロ（暗い面は bone `#ece2cc`、light は既存の黒 filter）にそろえる。
Glimmer 1.5（Meta の Muse 系）の作者を示すため、公式 [Meta brand resources and guidelines](https://www.meta.com/brand/resources/meta/company-brand/)（`about.meta.com` からの転送先）が `<link rel="icon" type="image/svg+xml">` として配信する [公式 SVG](https://static.xx.fbcdn.net/rsrc.php/yf/r/-7pQO6hUGK_.svg) を無改変のまま data URI で SVG へ埋め込んだ。
Qwen・GLM と同じ `SourceAlpha` filter で bone `#ece2cc` にし、元の形状と正方形の `viewBox="0 0 32 32"` は変えていない。トレース・再描画はしていない。light では既存の黒 logo filter（`brightness(0)`）を使う。
なお、既存の `muse.svg`（`orrery-muse` provider 用に ORRERY が描いた印）とは別ファイルで、変更していない。
[モデル配布元（Muse-Glimmer-1.5-30B）](https://huggingface.co/meta-models/Muse-Glimmer-1.5-30B) のライセンスは重みのもので、logo や商標の許諾とみなさない。
確認した公式ブランド資料（Updated June 2026）は、Meta logo の利用に事前の承認（Brand Review）を求め、最小サイズ 12px/5mm・周囲 2× symbol height の clear space を定め、ガイドラインや利用規約は商標ライセンスを構成しないとしている。
専用の再配布・再着色の許可は確認した公式資料では見つからなかった。これらの制限を承知の上で、運営者が 2026-12-19 に (1) 公式ロゴを使い、(2) 他の作者の印と同じモノクロにそろえると決めた記録であり、権利者からの許諾を主張しない。

## Mistral (`mistral.svg`)

Mistral の利用は運営者の判断（2026-12-19）。決定は 2 点に分かれる。(1) 公式ロゴを使う。(2) 他の作者の印と同じモノクロ（暗い面は bone `#ece2cc`、light は既存の黒 filter）にそろえる。
Mistral 5 Nano（`nemochonk-nano-95b-heretic` / `mistralai/NemoChonk-Nano-95B-A7B-Preview`）の作者を示すため、公式 [Mistral brand assets and guidelines](https://mistral.ai/brand/) に inline で掲載されている単一 path の M シンボル SVG（元の `viewBox="0 0 66 47"`）を取り込んだ。
path の座標・形状は変えていない。トレース・再描画はしていない。塗りを `currentColor` から bone `#ece2cc` に変え、六角の座金に角がはみ出さないよう `viewBox` だけを対称に正方形 `"-0.275 -9.625 66 66"` へ広げた。light では既存の黒 logo filter（`brightness(0)`）を使う。
ブランド資料ページ上の ZIP 配布元（`cms.mistral.ai`）は challenge 応答を返したため取得していない。
確認した公式ブランド資料は、logo・アイコン等の権利を Mistral に帰属するとし、Misusage 欄で再着色（Do not recolor）・背景色の上での利用（Do not use on a colored background）・枠で囲うこと（Do not use a frame）を禁じている。
専用の再配布・再着色の許可は確認した公式資料では見つからなかった。再着色の禁止を含むこれらの制限を承知の上で、運営者が 2026-12-19 に (1) 公式ロゴを使い、(2) 他の作者の印と同じモノクロにそろえると決めた記録であり、権利者からの許諾を主張しない。
