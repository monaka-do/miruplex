# A28-12〜14　合成スライドの表示

基準 bd4e7db。Chromium 156.0.8078.79、1280×800、DPR 1。[撮影記録](record.json)のフォント、版、画面条件は A28-11 と同じ。修正前と共通の10画像にバイト差なし。

```sh
cargo build --offline --locked --manifest-path src/rebuild/Cargo.toml --target-dir target/rebuild-vertical --example office
sh tools/rebuild/build.sh
python tests/rebuild/a2812.py
python tests/rebuild/a2813.py
python tests/rebuild/a2814.py
python tests/rebuild/a28_browser.py
```

各合成ファイルを選択し、SVGと画素を検査した。

- [5行4列表](grid.png)の20個の数値、背景、境界と位置を確認。長すぎる文字は横圧縮せず停止。
- [山形](chevrons.png)の切込み・先端と塗りを確認。原本相当の別ラベルとの重なりは配置で停止する。
- [段落](paragraph-spacing.png)は4個の記号と4個の本文の位置と間隔を確認。負の間隔では表示を残さない。

Office実機との外観一致、原本全体の表示は未確認。表の行高優先と最終段落後の空きを除く中央配置は検証仮説。

追加確認では `python tests/rebuild/a2815.py` と同じ条件の[角丸カード](rounded.png)で、角の白地、同色実線、影、文字の白画素を確認。箇条書きは互換時だけ5番目の規則を単独で有効にし、警告と原本ハッシュ、標準表記との画素一致を確認。追加前の13画面にも差なし。
