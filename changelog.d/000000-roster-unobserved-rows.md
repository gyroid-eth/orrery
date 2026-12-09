### roster に残した未観測の行を、一括操作と再起動の完了判定に使わないようにしました

- 未観測 (`running: null`)・`observation_truncated`・起動中の欠落で残した直前の行は表示だけに使い、Select では選べない行として灰色で示します。
- 一括 Exit / Reboot と再起動の完了判定は、その agent をもう一度観測した一覧が届いてから行います。
