### Mini Graph の hover card からも effort を変える

右側の Mini Graph の dock にも、左のカードと同じ effort の操作を出します。dsh は既存の slider をそのまま使い、キーボード・ポインタ・reset・pending の送信経路を共通化しました。dsh 以外は左のカードと同じ effort の表示だけにします。再描画時は slider のフォーカスを保ちます。ドラッグ中にカードが再描画されても、送信は release か reset の一度だけで、押下中の中間値は送りません。
