# A20 条件付き書式の合成画面

基点 2b719b5、A20 の Rust と web/rebuild/view.ts の作業差分。WASM SHA-256 41590a192823c6eceb644637730b713e051396bdeb175f924375c9ab07602809。Chromium 156.0.8078.79、1200×800、DPR 1。フォント一覧 SHA-256 e68c3f37fb914ea298c842aea11946c56b8bb1a53605b1239eb0ef0e99e13049。

`sh tools/rebuild/build.sh && python -B tests/rebuild/a20_browser.py` で Reader に合成ブックを渡す。代表画像は grid.png。4種類を同時に観測できるため採用。変更前は条件付き書式のモデルを拒否。変更後は64×20pxの12セル、バー幅12/36/60px、3色、信号、先頭行だけの塗り、数字の位置と画素を照合し12/12合格。折れ線との共存は要素の存在のみ確認。原本および Office 実機との一致は未確認。[生出力一覧](record.json)。
