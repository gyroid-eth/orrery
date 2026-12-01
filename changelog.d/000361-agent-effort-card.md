### agent の hover のカードで effort を見て変える

- hover で出る agent のカードに effort を出す。dsh の子は slider で途中から変えられ、Claude・Codex は今の値を語で出す。左 pane の行には出さない。
- 変えた値は、子が実際に使ったと返すまで pending と出し、その間は slider を元に戻さない。reset は起動時の effort に戻す。
- Settings の Connections で、接続ごとの effort の宣言を編集できる。
