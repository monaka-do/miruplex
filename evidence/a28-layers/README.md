# A28-28　PNG背景と半透明前景の限定検証

基点 `54f97a620134f1bedc66ad41858c0671e9a98e53`、未コミット。
`git diff src | sha256sum` は `c3318313593bf713edba15d14ee2e4766f175436848e159b385e55f6a362d574`、
[追加試験](../../tests/rebuild/a28_layers.py) の SHA-256 は `22a040072872fe2b84745f3abc8ce2fd3f76037e83ad61c28c63e61c96e1fdff`。

## 対象と再現

[背景単独の既存条件](../../docs/rebuild/a28-stream.md)を通常ビルドで維持する。
検証時だけ作業コピーの background.rs の LAYER_TRIAL を true にする。原寸画像の予約後、
互換補正前のスライド部品と図形開始位置を記録し、所有者・ツリー・投影前後の並びと対応させる。
前景は明示色・中間不透明度・線なしの画面内の塗りを対象とし、背景との交差だけを分ける。
個数や rect 名を許可条件にしない。全標本を背景面に使い、その後に前景を描く。
全標本の最終可視性は証明していない。通常版の全可視契約の置換や、CT-368〜370 の状態変更はない。

既存の検証用 index.html、オフライン依存、Rust wasm32 ターゲット、Chromium がある環境でリポジトリ直下から実行する。

```sh
export CARGO_NET_OFFLINE=true PYTHONPATH=tests/rebuild:tools/rebuild
export A2822_TARGET="$PWD/target/rebuild-vertical" CHROME_BIN=/usr/bin/chromium
cargo build --offline --locked --manifest-path src/rebuild/Cargo.toml --target-dir "$A2822_TARGET" --example office
python -B tests/rebuild/a28_layers.py
```

今回は同じ試験の build と verify を分割して実行し、target/a28-plane/verified の作業コピーと site を使用。通常の呼出しでは一時ディレクトリに作成する。各 record.json の command は再現用。実際に応答した WASM の SHA-256 は `993a8dcd4f09bf7f13449c425faebe8cae60d9581964893d7401ab865246b79d`。
Chromium 156.0.8078.79、1440×900 CSS px、DPR 1。フォント一覧と各生出力の指紋は各記録を参照。

## 結果と限界

- 既存合成資料の2枚目に 8042790f 部品33由来の背景を配置。矩形を加えると変更前は明示互換で部品41 limit。通常版で limit、限定版でも厳密は limit。限定版の明示互換で背景→矩形、黒の不透明度0.5を確認。離れた前景2個の投影も確認。範囲外・非表示・継承・不正画像等14対照はページ出力なし。拒否の個別原因まではこの14対照で判定しない。
- [合成](layers/record.json) は黒→白→黒。矩形 [120,760)×[80,400) の外313,600画素は固定参照RGBAに全一致。内204,800画素は各色成分が背景と塗色の間にあり、成分差が2超なら両端を除外。黒・白それぞれ101種類の出力で背景の濃淡が残り、黒の再表示は全点一致。代表は白の3.png。星が残る領域と境界の両方を確認できる。
- 画像パスは288色・32,344区間。画面側 imagePaths 直接対照は区間32,768と色4,096で通過、各累計+1で RangeError。Worker単体への異常注入は未実施。即時取消、破損文書への切替時の消去と再表示、禁止要素なしを確認。
- 同じ限定版で[背景単独](background/record.json)と[前景単独](foreground/record.json)の既存ブラウザ試験も通過。既存の期待値は維持。
- 厳密な合成色・境界被覆・他環境・Office実機一致、一般の前景、原本完全表示、製品安全性の包括的な保証は対象外。H22は停止、製品統合保留、原本成績2/4件・10/17枚のまま。

![白の半透明矩形を重ねた合成対照](layers/white.png)

## 独立レビュー（1回）

実装者以外の layers_review が上記基点・ソース差分と試験の指紋、合成出力の記録を照合。静的レビューで限定試験は通過、重大・高の指摘なし。再実行や製品採用判断は含まない。以下は親側でも該当箇所を確認し、未解決として残す。

- 低　deck/preset.rs の layer_fill は frame と配置後 rect の完全一致を要求する。visible_box の幅・高さ再計算で小数の丸めが生じると、画面内でも余分に拒否し得る。整数座標の今回の対象外。
- 低　a28_layers.py の前景2個は件数の対照。前景同士の重なり順は未検証。単一矩形の画素判定は混合の方向を検査し、半透明度の微差を弁別しない。別の検証候補は異色2前景の順だけを反転し、内外の差分を分けること。今回は追加しない。
