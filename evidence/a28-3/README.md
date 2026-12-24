# A28-3　PowerPoint グラフの対照

基点 2f93c30 に A28-3 の未コミット差分（新エンジンのグラフ検査・配置、ブラウザ描画、[入力生成](../../tests/rebuild/a28.py)と[画面試験](../../tests/rebuild/a28_browser.py)）を適用。合成原本 6875b104 の3枚目のグラフ2件とその埋め込みブックを試験用の1枚へ移し、棒の余分な第3軸参照を除いた。入力 SHA-256 は fa83c807756221e9227f21a76ea5af71cb64a9281c5d395c9d97d06e23cf0ef7。原本は変更していない。

```bash
cargo build --manifest-path src/rebuild/Cargo.toml --target-dir target/rebuild-vertical --locked --offline --example office
sh tools/rebuild/build.sh
python tests/rebuild/a28_browser.py
```

Chromium 156.0.8078.79、1280×800、DPR 1 で Reader の openDisplay から1ページ目を開いた。変更前は部品41と44の描画領域で停止。変更後は棒8本の高さ・色、4扇区の色と割合、穴径比55%、枠内の文字を確認した。2グラフを同一スライド上で確認できるため charts.png を選定。[撮影条件・出力ハッシュ](record.json)。PowerPoint 実機との外観照合および原本全6枚は未確認。

![正当な2軸の試験用スライド](charts.png)
