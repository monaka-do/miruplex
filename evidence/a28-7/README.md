# A28-7　直接指定の表題と本文

基点 3b34acd に A28-7 の差分を適用。[single_title](../../tests/rebuild/a28.py) は合成原本 6875b104 の1枚目をもとに12部品を残し、本文を試験文字列に置換。レイアウト、マスター、テーマと画像を保持し、他スライド等の参照・宣言を削除した対照。原本の成功には含めない。

```bash
cargo build --manifest-path src/rebuild/Cargo.toml --target-dir target/rebuild-vertical --locked --offline --example office
sh tools/rebuild/build.sh
python tests/rebuild/a28.py SlideTitle
python tests/rebuild/a28_browser.py
```

Chromium 156.0.8078.79、1280×800、DPR 1。[撮影条件・出力](record.json)。修正前は部品8 +588 で停止。修正後は Reader で1枚目を通常と明示互換で開き、表題・本文・画像の枠内の色と背景色、2回の画素一致を確認。通常の画面を代表として保存。表題を隠した対照は本文だけが残り DOM に表題がない。PowerPoint 実機との外観差、6枚通しの表示は未確認。

![スライドの表題と本文](title.png)
