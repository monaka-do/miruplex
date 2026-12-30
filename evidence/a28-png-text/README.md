# A28-28　PNG背景に直接重なる文字の試験専用検証

[承認記録](../../docs/rebuild/a28-png-text-approval.md)のコミット 692e15ecc888fad5ba1bae060da5f9bb43799921 に対する未コミット差分。[ファイルとローカル出力の指紋](hashes.txt)・[ブラウザ記録](report.json)・[代表画像 N06](N06.png)。

## 適用範囲

通常版の TEXT_TRIAL と LAYER_TRIAL はともに false。新試験だけが隔離コピーで前者を有効にする。既存の原寸PNG特例で、直接の無塗りテキストボックス限定。親の元位置から子範囲を再構成し、配置前と添付後に再照合。配置前後の Projection も維持。単一段落の同一書式は既存どおり統合される。連結内容・書式・先頭出典は照合し、統合後に個別ランの出典や境界は保証しない。下地色不明時の白文字拒否を専用版の検証済み最背面だけで分離。白文字を含む背面なしの対照は Layout.unsupported で pages は空配列、黒文字は strict。

## 開発者検証

- 変更前の矩形限定コピーで背景単独は成功、合成N01〜10は Structure.invalid。既存の固定合成資料群を読む a28_layers.layered で容器を組み、表示するPNGと文字は試験生成。PNGは2個の連続IDATで独立再読込一致を確認。H22の較正・原本採点は行わない。
- 最終版ホストはN01〜12すべて互換受理。各入力とも通常版互換、文字試験版厳密は limit。XML上の要素・記号属性・本文・異色ランのバイト出典、段落順、位置、色を照合。非表示の親とスライド、回転、線、効果、矩形の前後、文字交差、他画像要素、空白、txBox解除、PNG末尾破損等15対照で Structure の理由とページなしを確認。その後正常表示候補に復帰。単独の p:pic 要素は入口拒否の対照に限る。
- Rust 147件、A28関連97件成功。R01〜07は親範囲、同文の出典入れ替え、ラン境界、記号の変異等で検査。矩形専用コピーで14拒否対照と既存の矩形、背景、前景ブラウザ試験成功（最終の文字専用記号検査修正前）。全体統合試験は未実施。
- Chromium 156.0.8078.79、1440×900、DPR 1、表示960×540。fc-list を LC_ALL=C sort した SHA-256 は 88a92fd20872e304bc4ccfdd1549563c9a5e995ebbbd2e35bbe7aa352adcde1a。個別フォントは記録参照。N01〜08は明暗、2段落、異色ラン、•、▸、見出し、複数親。N11〜12は単一段落10ランの交互色と同一書式。SVG順序・文字・色・矩形と、項目ごとの背景差、領域外の差なしを確認。N06の記号は各83画素、本文は332・537画素の変化。
- N01の白文字855画素に対し、N09部分同色は464、N10全面同色は0。いずれもDOMには文字がある。N10撮影後に試験側で背景パスのみ黒くした対照はN01とRGB全一致。未操作の同色画面だけでは文字描画の有無を区別できない。可読性の閾値、任意文書の情報開示可否、字形の完全一致、Office一致を認定しない。区間超過と4097色は各 drawing:limit、SVG残留なし、直後正常復帰。
- 試験準備時に単一IDATの対照を2個へ修正。ブラウザの最初のローカル起動はソケット制限で停止し、ループバックで再実行。配置拒否の期待は通常版も空配列を返すことを確認し、新規試験を合わせた。製品採用保留、2/4件・10/17枚、H22停止を維持。

## 独立レビュー

text_review が静的に2回確認。初回のRust差分 SHA-256 は 6ca6f435c93d6946dd46752727da3d9aac8d741cd77a988cd2b1de03d412a3bb。単一段落への9ラン制限の誤適用、記号への余分なラン、出典・同色対照の不足を指摘。単一10ラン2例の拒否と記号変異の見逃しを再現後に修正。最終 git diff -- src/rebuild は 7a7bc0f97e7a1206b546605afc9673f7b0e130756bc41cc63abaf0b414a4c828、試験は f2c91a2dcabca8e8fd030a7c9177d87c05292d0b80ab26796894f497b6a4b738。再確認で必須3点解消。担当は再実行せず差分と親の記録を照合。

## 再現手順

既存オフライン環境、検証用 index.html、Chromium、ループバックを使用。今回の新規試験は build、native、browser_test を個別に呼び、target/png-text/final に記録。下記のスクリプト実行では新規の一時ディレクトリを使用する。

```sh
export PYTHONPATH=tests/rebuild:tools/rebuild CARGO_NET_OFFLINE=true CHROME_BIN=/usr/bin/chromium
export A2822_TARGET="$PWD/target/rebuild-vertical" CARGO_TARGET_DIR="$PWD/target/rebuild-vertical"
cargo test --locked --offline --manifest-path src/rebuild/Cargo.toml --lib
cargo build --locked --offline --manifest-path src/rebuild/Cargo.toml --example office
python -B -m unittest a28_foreground_text a28_stream a28_background a28 a289 a2810 a2811 a2812 a2813 a2814 a2815 a2816 a2824 a2825 a2826 a2827
python -B tests/rebuild/a28_layers.py
python -B tests/rebuild/a28_png_text.py
```
