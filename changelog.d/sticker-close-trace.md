### デスクトップの付箋を閉じる各段を log に残す

閉鎖の通知が途中で失われても、どの段で止まったか分かりませんでした。backend の受信と送信、cockpit の受信、native の呼び出し結果、状態の確認を、backend の log に `[orrery sticker]` の 1 行ずつで残します。本文と secret は出さず、対象は key の短いハッシュで示します。
