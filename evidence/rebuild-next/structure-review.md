# L2 構造検査の独立審査

[試作版 1.2 L2](../../docs/rebuild/layers.md)（CT-161・164）のうち、両語彙で下記の**合成部品の照合範囲を承認**する。MCE の分岐選択、L3 以降、ZIP 経由、製品の安全・資源条件は本審査の対象外。ISO/IEC 29500-1:2026 との全面一致を認定するものではない。

## 観測

[検査コード](../../tests/fixtures/rebuild-next/structure_checks.py) は [contracts.py](../../docs/rebuild/contracts.py) のメモリ内補正付き ECMA-376 第5版 XSD を参照した。原本47件と既存フィクスチャの SHA-256 を照合。XML が整形式の28組40部品だけを既存入力から使用。CLI には語彙版、部品種別、生の XML だけを渡し、終了と単一の判定語を検査した。役割から独立に導いた根の展開名と照合し、スライドとレイアウトの入れ替えは単体 XSD で受理されることも確認した。

|観測単位|結果|
|---|---|
|既存28組|22組受理、6組構造不正。40部品の判定一致|
|追加358部品のうち参照と一致|155受理、187不正。順序・回数・選択肢・必須・列挙・数値境界・文字・異 URI・語彙混在・役割・省略と明示を対照|
|明示未対応 10 部品|両語彙で各5件。Word の xml:space の2値と pPr、Excel の f を v の前後に置く2例。参照側6受理、4不正。未対応で停止しており合格件数から除外|
|参照器の誤受理 6 部品|両語彙で各3件。下記の指数数字の欠落で、合格件数から除外|
|その他の相違|0件|

初回は追加346部品中、両語彙の Word の `<w:gridCol w:w=" 1pt "/>` が参照で不正、実装で受理された。数値の枝で使う空白除去を単位付きの文字列の枝にも適用していた。修正後は単位付きの枝で元の属性値を照合し、この例と DrawingML の `<a:off x=" -1pt " y="0"/>` を両語彙で拒否した。XML の空白を含む整数は引き続き受理する。

同じ初回に両語彙の Excel の `<row ht="1e"/>` が参照で受理、実装で不正だった。最終対照では `1e+` と `1e-` も追加した。lxml 5.4.0 の libxml2 2.13.8 は3値とも受理するが、[XML Schema Part 2 §3.2.5.1](https://www.w3.org/TR/xmlschema-2/#double-lexical-representation) の double の指数は整数を要する。実装による拒否を維持し、照合側でこの3値を個別に記録した。判定を受理に緩めると検査が失敗する。

## 実装と受け渡し

[生成器](../../tools/rebuild/schema.py) の ROOTS・ELEMENTS から到達する型と属性が対象。対象外要素の遷移を削り、必須要素の省略には変換しない。生成表と再生成結果はバイト一致。[実行時](../../src/rebuild/src/structure.rs) は親ごとに展開名で遷移し、受理状態と宣言を照合する。未生成の子や Word の外部宣言 xml:space は未対応として停止する。Strict の補正対象3既定値を実行時には流用しない。

[独立試験](../../tests/fixtures/rebuild-next/structure_types.rs) は両語彙と4役割で公開 API を呼び出し、表の負の gridSpan、Excel の空セル・順序・A0・文字参照・CDATA・同名の異なる属性型、明示値と宣言、スライド固有の show、ph の省略、マルチバイト後の位置、役割違反の部品 ID と位置を検査した。意味上の有効性や既定値適用は検査していない。[実測ログ](../../tests/fixtures/rebuild-next/structure-final.log) に結果を保存。

## 再現

プロジェクト直下で実行する。補助 XSD は外部に配置する。

```sh
. /workspace/.miruplex-tools/activate
set -eo pipefail
dir=evidence/rebuild-next
xsd=/workspace/scratch/ecma/ECMA-376
out=target/rebuild-vertical
deps=$out/debug/deps
cargo build --offline --locked --manifest-path src/rebuild/Cargo.toml --target-dir "$out" --example inspect
python3 -B tools/rebuild/schema.py "$xsd" | cmp - src/rebuild/src/schema.rs
rustc --edition 2021 "$dir"/structure_types.rs -L dependency="$deps" --extern rebuild_xml="$deps"/librebuild_xml.rlib -o /tmp/structure-types
/tmp/structure-types
python3 -B "$dir"/structure_checks.py "$out"/debug/examples/inspect "$xsd"
```
