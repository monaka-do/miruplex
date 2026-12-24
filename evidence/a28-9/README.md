# A28-9　段落設定の重複通知

基点 9402ea6 に A28-9 の差分を適用した隔離コピーで撮影。[合成対照](../../tests/rebuild/a289.py)は原本6875b104 の2枚目のテキストボックス1個を使い、文字を A と B に置換し、両ランに同じ書式を指定した。元の異書式の対照は引き続き拒否する。原本全体の表示や PowerPoint 実機との一致には数えない。

```bash
cargo build --offline --locked --manifest-path src/rebuild/Cargo.toml --target-dir target/rebuild-vertical --example office
sh tools/rebuild/build.sh
python tests/rebuild/a289.py
python tests/rebuild/a28_browser.py
```

Chromium 156.0.8078.79、1280×800、DPR 1。[撮影記録](record.json)。通常は拒否、明示互換で警告と原本ハッシュを確認。設定を1個だけにした対照とスライドの画素が一致。異なる書式の対照で前の画面と警告が消えることも確認。A28-8 と共通の7画面は同一環境で差なし。

![明示互換での補正通知](paragraph-notice.png)
