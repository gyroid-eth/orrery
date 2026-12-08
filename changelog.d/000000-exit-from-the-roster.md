### roster からの Exit が実機の Mail ID を受け付けるようにしました

- 名簿の `mail_instance_id`（ハイフン付き UUID）を、左の一覧・埋め込み dashboard・スマホの Reader の Exit が受け付けます。
- Exit を断ったときも `[orrery action] exit` の audit 行に理由が残ります。
- 1 回目の Exit で確認ラベルに変わっても、ボタンの位置と大きさは変わりません。
