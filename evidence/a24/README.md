# A24　合成 Excel 原本の表示

基点 c9d5d14、A20 と A24 の統合差分。Chromium 156.0.8078.79、1200×800、DPR 1。フォント一覧 SHA-256 e68c3f37fb914ea298c842aea11946c56b8bb1a53605b1239eb0ef0e99e13049。WASM SHA-256 4c9b6123ac79c072f34ba0aecbf9c7017e8286b3d172420d14c6ca7bf0801729。

`sh tools/rebuild/build.sh && python tests/rebuild/a24_browser.py` で Reader に固定原本を渡し両シートを表示。修正前は構造解析で停止。変更後は合計116セル・保存式35・図表2・効果69。代表画像 [sheet1.png](sheet1.png) は全種類の書式と図表が重なる位置を含む。2枚目は4セル。原本の配置に従い右図が左図の一部を覆う。実機一致は未確認。[生出力一覧](record.json)・[検証範囲](../../docs/rebuild/a24.md)。
