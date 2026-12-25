# A28　背景と前景の分離試験

ae72cbb 基点。本コミットの src/rebuild・web/rebuild と試験を適用。
`sh tools/rebuild/build.sh` 後、Chromium 156.0.8078.79、1440×900 CSS px、DPR 1で操作した。各record.jsonにフォント一覧と全撮影のSHA-256を記録。

- [背景単独](background/record.json)　`python -B tests/rebuild/a28_stream_browser.py`。合成原本の部品33を空の2枚目に配置。厳密拒否、互換2→1→2、別文書で破損時消去。2枚目の初回0.pngを保存。2回とも独立復号器の960×540画素と全点一致。1枚目は白。縮小警告を確認。
- [前景のみ](foreground/record.json)　`python -B tests/rebuild/a28_fg_browser.py`。原本の背景画像と関係を除いた派生入力の1・4枚目に暗色背景を置いた。厳密拒否、互換1→2→3→4→1、6警告を確認。全スライドで文字列・図形順を照合。混在22ラン、箇条書き、文字影、折れ線10点を検査。新規に破線を重ねられた3枚目2.pngを保存。
- 未確認は原本の重なりを含む表示とOffice実機での忠実度。[被覆の診断](../../docs/rebuild/a28-stream.md)が既存の上限を超えるため、完全表示に加えない。

![背景単独](background/reduced.png)

![前景3枚目](foreground/chart.png)
