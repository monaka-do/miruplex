# A28-10 混在書式の統合検査（CT-352）

基準 1a8d086 と作業中の変更。Chromium 156.0.8078.79、1280×800、DPR 1。A28-9 とフォント・撮影条件が同じことを[記録](record.json)で確認。

```sh
cargo build --offline --locked --manifest-path src/rebuild/Cargo.toml --target-dir target/rebuild-vertical --example office
sh tools/rebuild/build.sh
python tests/rebuild/a2810.py
python tests/rebuild/a28_browser.py
```

A28 の Reader と Worker で[混在書式の検査](../../tests/rebuild/a2810_browser.py)を実行。A28-9 と共通の8画面に差なし。重複設定のある対照を通常経路で拒否し、明示互換で警告付き表示。設定を正規化した対照のスライドと同一画素。日本語の折返しと幅超過時の消去も確認。原本全体の表示と実機一致は未確認。

![異なる書式と補正警告](mixed-runs.png)
