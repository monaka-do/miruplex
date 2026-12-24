# A28-8　角丸長方形の半径

基点 4186161 に A28-8 の差分を適用。[round_rects](../../tests/rebuild/a28.py) で合成原本 6875b104 の2枚目から角丸長方形3個だけを合成スライドに配置。文字や他の要素は含めず、完全表示に数えない。

```bash
cargo build --manifest-path src/rebuild/Cargo.toml --target-dir target/rebuild-vertical --locked --offline --example office
sh tools/rebuild/build.sh
python tests/rebuild/a28.py RoundRect
python tests/rebuild/a28_browser.py
```

修正前は部品36 +605 で停止。修正後は Reader から開き、縦横と線の有無4通りで全3個の四隅が半径14.401536px、指定なしでは51.201024pxとなること、塗りと線、代表画面の内外の画素を照合。既存6枚は A28-7 と同一。Chromium 156.0.8078.79、1280×800、DPR 1。[撮影条件・出力](record.json)。原本の重なった文字、実機との外観差は未確認。

![横長で線ありの角丸長方形](cards.png)
