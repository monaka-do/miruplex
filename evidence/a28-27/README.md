# A28-27　CT-361　写真と表の同居

基準 e33baeb に今回の [A28-27](../../docs/rebuild/a2827.md) の所有者検査、表の投影、罫線の転送・描画を適用した。Chromium 156.0.8078.79、1024×1280、DPR 1。[版・フォントと生出力のSHA-256](record.json)。

```sh
export CARGO_INCREMENTAL=0 CARGO_PROFILE_DEV_DEBUG=0 CARGO_PROFILE_TEST_DEBUG=0 CARGO_BUILD_JOBS=2
cargo build --offline --locked --manifest-path src/rebuild/Cargo.toml --target-dir target/rebuild-vertical --example office
sh tools/rebuild/build.sh
PYTHONPATH=tests/rebuild python -B -m unittest a2827 a2812 a28.Charts
python -B tests/rebuild/a2827_browser.py
python tools/evidence_record.py target/a2827/screens-q_suzc37 --command "python -B tests/rebuild/a2827_browser.py" --viewport 1024x1280@1
```

撮影先は再実行時に表示された新しいディレクトリを使う。ネイティブ16件合格。画面は合成PNG単独、固定原本から抽出した表単独、併置、逆順を同じReaderで読み込み、スライドの論理座標、DOM順、罫線幅を検査した。写真と表の表示領域は各単独画像と画素一致し、非交差の両順で画面全体も一致した。既存版では同居を拒否していたため、成功を示す併置画像 [both.png](both.png) だけを保存。拒否対照の重複IDを入力後に旧画像の残存なし。原寸JPEG、未編集原本、Office実機の外観は対象外。
