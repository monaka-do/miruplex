# A28-16　合成原本の表示

基準 e109829 と今回の変更。Chromium 156.0.8078.79、1280×800、DPR 1。[撮影記録](record.json)の版・フォント・画面条件は A28-12 と同じ。共通14画像の差分なし。

```sh
cargo build --offline --locked --manifest-path src/rebuild/Cargo.toml --target-dir target/rebuild-vertical --example office
sh tools/rebuild/build.sh
python tests/rebuild/a2816.py
python tests/rebuild/a28_browser.py
python tools/rebuild/diagnose.py --fixtures --compatible --json
```

6875b104 を未編集でReaderの明示互換に渡し全6枚を選択。[5枚目の表示](deck-5.png)で3ラベルと4段落を確認。各ページで原本ハッシュ、6警告、本文、番号、XML座標と表示枠を照合。2枚目は影を除いた図形パス、4枚目は行高・列幅に従って20セルを照合した。画像の色、グラフの系列・見出し、全ページの横圧縮なしを確認。各画面の要素数は3、13、6、24、17、2。画面の取得はローカルに限定し、外部通信を拒否。Office実機や他のフォントでの外観一致は未判定。
