# A23　文字と図形の境界対照

基点 4e0a40f。Chromium 156.0.8078.79、1200×800、DPR 1。フォント一覧 SHA-256 e68c3f37fb914ea298c842aea11946c56b8bb1a53605b1239eb0ef0e99e13049。
`sh tools/rebuild/build.sh && python tests/rebuild/a23.py` で固定原本の初回・再訪、合成の表示・拒否を検査。[撮影条件と出力一覧](record.json)。

- 90度回転の吹き出しの[修正前](before.png)と[修正後](shape.png)。前者は同じ check_clipping を旧ビルドに対して実行した n=51 の画像。尾と輪郭が復元される。
- [縮率80%の文字枠](text.png) は5字と1字。旧版は空の normAutofit の時点で表示に失敗。
- [判定と未確認の範囲](../../docs/rebuild/a23.md)。PowerPoint 実機の参照画像は含まない。
