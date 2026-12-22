# 図形・背景のグラデーション検証

対象は gradients-1。比較元は dad9c58c24e1ba51b6086a0249e696430c362120。
同じ [合成資料](../../tests/fixtures/compat/gradients.pptx) を各版の「PPTXを開く」で選び、先頭ページの SVG を撮影した。
SHA-256 は `a3ae9e37ccd771862eb68796ce2c7343dad6cf68d3f3a6fd765216d8471bdc96`。
Linux、Chromium 133.0.6943.0、1440 × 1100、DPR 1、撮影領域 1060 × 597。
Rust 1.85.1 の release WASM と TypeScript を使用。PowerPoint 本体との一致率は未測定。

|比較元|gradients-1|
|---|---|
|![変更前](gradient-before.png)|![変更後](gradient-after.png)|

## 判定

- CT-70。以前は6図形が単色。変更後は3分岐点、放射状、矩形、透明度、テーマの明度・彩度、7度回転時の固定方向を画素で確認。矩形を四分割した初回実装で境界に白い線が出たため、パターン内だけ crispEdges を指定。左上の対角線を横切る赤成分の差を8未満に制限した。2ページ目は fillRef からテーマのグラデーションを取得。
- CT-71。以前は背景が白。変更後は1ページ目の斜めの背景色に差があり、2ページ目の bgRef も背景の矩形から塗りを参照。テーマの phClr は参照元の色を基に変換。
- CT-72。従来は defs と内部参照を拒否。変更後は表示ごとにIDを書き換え、2つの文書で参照が一致しないことを確認。検証関数を単独で呼び出し、未定義、外部、重複、自己参照、href、孤立した stop の6例を拒否。実画面では検査後の塗りを確認。

## 再実行

`python tools/verify.py rust build node gradient_browser`。Rust 36件、Node 8件、取消試験、Chromium の上記検査に合格。
合成資料と画像は target/verify 配下の各実行ディレクトリの evidence/screenshots に生成。
基準版の画像は同じ資料を基準版で開き、フォント読み込み後に Playwright の locator("#slide svg").screenshot() で取得。
1定義あたり256分岐点、定義全体4 MiBを試行上限とし、既存の要素数・SVGサイズ制限も適用。257分岐点の拒否を単体検査した。

## 残る制約

放射状・矩形は fillToRect の中心を基準とする近似。任意輪郭に沿う塗り、タイルの反復、グループの変形と組み合わせた固定角、文字・線・グラフ内部の塗りは今回の検査対象外。定量的な性能比較、PowerPoint 実機との比較、他ブラウザ確認は未実施。
