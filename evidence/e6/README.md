# E6　中核の数値表示と層境界

基点 `34a2921`。すべて合成入力。Strict と Transitional は名前空間の違いで、互換解析の切り替えではない。

| 反例 | 修正前 | 修正後の確認 |
|---|---|---|
| CT-269 | 中核の Word 表で gridSpan=-1 が meaning:unsupported、0 が meaning:invalid | 両方 meaning:invalid、画面は空。負のゼロと負の大きな値も Invalid、正の u32 超過は Unsupported |
| CT-270 | Excel の C7 が空、D7 が -0、A8 が9のとき、表示文字は -0 と9 | D7 は 0、A8 は9。正のゼロと同じ表示。L4 で文字列にするときだけ符号を除く |
| CT-271 | xml.rs に Word の名前空間と専用処理が残る | L1 から除去。呼び出し側が許可した未使用の名前空間だけを MCE 層で処理。未束縛、空、対象外、使用中の要素・属性は拒否を維持 |
| CT-272 | 公開関数の記載が3個 | wasm.rs の固定名関数10個と全名称が一致 |
| CT-273 | ZIP 展開の上限が unpack の1組だけ | unpack、load、office の3組をコードと照合。文書試験で3行の値を固定 |

## 操作と実行条件

`sh tools/rebuild/build.sh` の後、[合成対照](../../tests/rebuild/e6.py)を `python -B tests/rebuild/e6.py` で実行。Chromium 156.0.8078.79、960×720、倍率1。ループバックだけを許可し、Reader.open で w/implicit の結合幅2条件と s/implicit の符号2条件を開く。両語彙で計8入力と、文書・層の検査3件。Strict の D7 を含む描画領域を比較した。修正前は各対照を個別に実行した。

| [修正前](before.png) | [修正後](after.png) |
|---|---|
| ![負のゼロ](before.png) | ![符号なしのゼロ](after.png) |

`cd src/rebuild && cargo test --locked` の grid_span_sign_and_range、signed_zero_display、unused_namespace_policy で値の境界と MCE の制約を確認。仕様と上限の詳細は[縦断試作](../../docs/rebuild/vertical.md)を参照。Office 実機、実資料、一般の数値書式、ZIP 全境界の再計測、OPC Target の大文字小文字照合は対象外。

CT-271 の統合試験には [E5 の対照](../../tests/rebuild/e5.py)を使った。`cargo build --locked --offline --manifest-path src/rebuild/Cargo.toml --target-dir target/rebuild-vertical --example office` の後に `python -B tests/rebuild/e5.py` を実行。合成 quarter/sample.docx の rich W0 は styles と fontTable で w14、numbering と stylesWithEffects で w14・wp14 を Ignorable に指定する。office 経路でこれらの補助部品を通過し、結果は strict。基準込みの63件は受理30件、未対応33件で E5 の表と一致した。e6.py の L1 検査はソース上の依存だけを調べる。
