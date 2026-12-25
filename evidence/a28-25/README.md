# A28-25　CT-363　JPEG 型の警告

基準 e33baeb に [A28-25](../../docs/rebuild/a2825.md) を適用。Chromium 156.0.8078.79、1280×800、DPR 1。[版・フォント・出力の SHA-256](record.json)。

```sh
export CARGO_INCREMENTAL=0 CARGO_PROFILE_DEV_DEBUG=0 CARGO_PROFILE_TEST_DEBUG=0 CARGO_BUILD_JOBS=2
cargo build --offline --locked --manifest-path src/rebuild/Cargo.toml --target-dir target/rebuild-vertical --example office
sh tools/rebuild/build.sh
python -B tests/rebuild/a2825.py
python -B tests/rebuild/a2825_browser.py
python tools/evidence_record.py target/a2825/screens --command 'python -B tests/rebuild/a2825_browser.py' --viewport 1280x800@1
```

旧版では小型の合成 image/jpg も明示互換で invalid。修正後はネイティブ5件合格。
[画面試験](../../tests/rebuild/a2825_browser.py)では同じ資料の厳密拒否後に明示互換で再読込し、警告、原本ハッシュ、[表示画像](alias.png)のスライド内 (120,90) の RGB が (15,45,90) の各成分±3以内であることを確認した。偽の画像・複数配置では警告も画像も残らず、余計な通信もない。原本や Office 実機の外観の証明には含めない。
