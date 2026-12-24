# A25　Excel の第2軸

基点 ed0778f に A25 の差分を適用。Chromium 156.0.8078.79、1200×800、DPR 1、フォント一覧 SHA-256 e68c3f37fb914ea298c842aea11946c56b8bb1a53605b1239eb0ef0e99e13049。
`sh tools/rebuild/build.sh && python tests/rebuild/a24_browser.py` で Reader に A24 の固定入力を渡し両シートを撮影。
[変更前](../a24/sheet1.png)・[変更後](sheet1.png)・[生成条件と全出力のハッシュ](record.json)・[PDF の座標基準](../../docs/rebuild/a25.md)。
折れ線6点の最大縦誤差はプロット領域を合わせて60.0465ptから0.0572pt未満になった。右図の重なり順は維持。
