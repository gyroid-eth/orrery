### PC の NEW AGENT で起動する機械を選べるようにする

2 台以上つないでいるときだけ、PC の NEW AGENT に機械の名前と色（選んだ絵文字があればその絵文字）の選択を出し、既定は手元のままにしました。別の機械を選ぶと model・effort・folder の候補をその機械の `/view/spawn` 系から取り、Computer use・Browser・接続の切り替えを隠して、その機械で起動してできた agent を開きます。中継で通すのは `/view/spawn` 系の 4 GET と 1 POST だけで、待ち時間を延ばすのもこの起動 POST に限ります。
