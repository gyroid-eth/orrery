### dsh と Hermes の入力欄にも skill 候補と頭の直しを出す

dsh は製品の `~/.agentstack/skills` と、利用者の `CLAUDE_CONFIG_DIR/skills`（未設定なら `~/.claude/skills`）を読み、同名は個人 skill を優先します。Hermes は製品の `~/.agentstack/skills` を読みます。どちらも `/` を正しい頭として候補に出し、`$log` などは `/log` に直します。作業フォルダには依存しません。Antigravity は `~/.gemini/config/skills` に加えて `~/.gemini/skills` と `~/.gemini/antigravity-cli/skills` を読み、同名は CLI 側の 2 つを優先します。
