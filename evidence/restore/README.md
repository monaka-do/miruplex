# Alpha 描画回帰 alpha-restore-1

Linux Chromium、1440×1050、DPR 1。python tools/verify.py build rust node demo typography_browser を実行。Rust 21件、Node 8件、画像取消、公開用の合成資料と文字・数式のブラウザ試験に合格。別途 image_batches で復号中の取消とURL解放を確認した。

restore.png は tests/typography_browser.py の自作資料を選択し、最初のスライドを描画した実画面。WWWの末尾とiiiの先頭の差は同環境で1.29pxから0pxになった。続いて記号を含むテキスト、未知の数式を順に開き、スクリプトが生成されず旧ページが維持されることを検査。輪郭は指定幅をEMUから換算し、塗りを上に描画する。

非公開の34枚をローカルで順送りし、25枚を表示。16、17、24、25、27、29、30、33、34は表示失敗。失敗前の表示を維持。31、32枚目にそれぞれ6、4個のMathML。10、12、13、31、32枚目は比較PDFと目視で確認。描画成功は一致を意味しない。文字の折返し・縦書き・アクセント、SVG代替、簡易図形、画像トリミングは差異あり。照合元やその画像は配信物・Gitに含めない。
