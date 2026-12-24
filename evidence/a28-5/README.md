# A28-5　レイアウトの案内文と実スライド

基点 c29720b に A28-5 の文法と試験差分を適用。[合成入力の生成](../../tests/rebuild/a28.py)は LayoutPrompt.fixture。編集用属性を追加する前後でスライド本文を固定し、親にだけ案内文を入れる。

```bash
cargo build --manifest-path src/rebuild/Cargo.toml --target-dir target/rebuild-vertical --locked --offline --example office
sh tools/rebuild/build.sh
python tests/rebuild/a28_browser.py
```

Chromium 156.0.8078.79、1280×800、DPR 1。[記録](record.json)。変更前は属性を付けると部品15 +648 で拒否。変更後は Reader の通常で基準と属性あり、明示互換で属性ありを順に開いた。実スライドのタイトルと副題が表示され、案内文が DOM に含まれず、3回の SVG 領域の画像が同一だった。最後の画面を代表として保存。合成1枚の対照であり、原本6枚の表示と Office 実機照合は未達。

![タイトルと副題](prompt.png)
