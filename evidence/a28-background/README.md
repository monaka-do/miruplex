# CT-367　背景の表示とページ切替

3116ca7 を基点に本コミットの src/rebuild と tests/rebuild/a28_background*.py を適用。
`sh tools/rebuild/build.sh` 後に `python -B tests/rebuild/a28_background_browser.py` を実行。
Chromium 156.0.8078.79、1440×900 CSS px、DPR 1。[フォント一覧と全出力のSHA-256](record.json)。

合成2枚を明示互換で2→1→2と移動。2枚目のRGB8の2×1画素を全面に引き伸ばし、左右640×720画素が赤・青と全点一致した。1枚目は文字あり、再訪時は初回と同じ画像。別文書の破損PNGで表示消去。許可外通信とページエラーは0。
新しく表示できた2枚目の初回だけを保存した（元の0.png）。原本の背景、前景との合成、Office実機の一致は未確認。

![合成背景](background.png)
