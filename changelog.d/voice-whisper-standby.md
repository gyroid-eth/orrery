### Whisper を選んでいても音声をすぐに開始

**Settings → Voice → Voice recognition model** で `Whisper` を選ぶと待機中の認識プロセスが使われず、マイクを押すたびにモデルの検証から始まっていました。`Auto` と同じ待機プロセスを使い、すぐに Listening になるようにしました。使うモデルはセッションごとに指定し直すため、前回の選択は残りません。
