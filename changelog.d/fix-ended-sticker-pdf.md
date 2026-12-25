### Fixed
- `/telemetry/conversation/path-image?mobile=1` で `name` なしを許可し、送信元 agent が終了した後の未回答付箋でも PDF・動画の `media` 参照を発行できるようにしました（PDF の 16 MiB 上限は `mobile=True` で維持し、画像・文・`name` ありの会話束縛は変更なし）。
