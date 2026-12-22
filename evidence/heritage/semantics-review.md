# H2・H3　合成 PPTX の意味解決の独立審査

基準は [5層契約 1.2](../../docs/rebuild/layers.md) と [H2〜H4](../../docs/rebuild/inheritance.md)（SHA-256 `f98456090962bf84bcf3e72120c7d31b85f7dbbb66dd43d4b7937be4ab8dada0`）。[独立対照](../../tests/fixtures/heritage/semantics.py) の期待値は実装に先立ち、判定契約と合成 XML の位置から組み立てた。既存の表示や生成済みの Rust 検査表を正解には使わない。

## 根拠と判定条件

- ISO/IEC 29500-1:2026 §§19.3.1.36・19.7.10 と ECMA-376 第5版の Strict・Transitional の `pml.xsd` を照合。type の既定は obj、idx の既定は 0。Master で obj・ctrTitle は意味上不正、Slide・Layout の obj は試作対象外。type 省略は各部品の明示 obj と同じ停止理由を求める。対応は試作仮説に従い、数値が等しい idx の表題を一意に選ぶ。対応不能な場合、子の値だけで描画できても止める。
- §§20.1.7.3・4・6、20.1.8.44・54、20.1.9.18 と両 `dml-main.xsd` の CT_Transform2D、CT_SolidColorFillProperties を照合。空の変換は位置・寸法をともに省略している。空の solidFill は明示色が未解決なので停止。位置・寸法・矩形・塗りごとに直近の明示指定を採る規則は試作仮説。親の案内文は採らない。
- §§19.3.1.6–7、20.1.6.6・8 は masterClrMapping と overrideClrMapping の区別を示す。S が省略されたときのみ L の表を参照し、親の塗りにも適用する条件は H3 の仮説。選択表は S・L とも省略、明示 Master、上書きの順で、S の各行を M/M/L、M/M/M、S/S/S に固定。各表で accent1 を 2 回写すと 1 回の結果と異なる。塗り指定を S・L・M に移しても同じ選択を要求する。
- §§20.1.2.3.29・32、20.1.10.14・54 と両 XSD の ST_SchemeColorVal、CT_ColorMapping、CT_ColorScheme を照合。12 キー全てを既定と異なるスロットに写し、dk1/2・lt1/2 は直接参照、phClr は未対応。Theme 省略時は必要な schemeClr のみ停止し、採用した直接 RGB と noFill では親の未採用の schemeClr に依存しない。
- 位置対照（提案 `ea9f3f464893460e80cc12d9fc1d699c`）は S・L・M・T に BOM、長さの異なる日本語コメント、CRLF を入れる。出所・規則と対応 idx、選択経路、写像属性、Theme スロット、RGB の位置を UTF-8 原文の先頭から測る。依存は順不同で重複も照合。採用時の配置命令を 1 件の TITLE と正確な EMU・矩形・色に照合し、停止時は意味・配置の両観測で後段の項目が存在しないことを検査する。

## コードと実測

- [意味解決](../../src/rebuild/src/meaning.rs) の `resolve_chain` は役割・語彙・部品 ID の重複・親子の組合せを確認する。関係先の照合は OPC を前提とし、Master の単一の Layout 参照を関係名前空間で調べる。`placeholder` は Master の空の図形木を許容し、本文は S でのみ組み立てる。`slide` は対応付けを済ませてから位置・寸法の組、矩形、塗りを個別に決める。継承は L なら S/L、M なら S/L/M の idx の出所を残す。矩形の対応キーも `geometry_dependencies` に残る。
- `resolve_fill` は選択済みの色に対してのみ Theme の有無を調べる。`mapped_slot` は最大 2 部品の分岐を見て 1 属性だけ引き、返されたスロット名はそのまま色表の子を選ぶ。部品を再帰探索しない。[ホスト専用観測](../../src/rebuild/src/bridge.rs) はパッケージ・各部品の L1/L2・L3 を表示経路と共有し、生の XML や案内文を依存情報に含めない。実装前の写しと比較し、既存の意味試験は同一、配置試験の差分は追加フィールドの初期化のみ。

リポジトリ直下で以下を実行した。ビルドは親担当のものを共用。

```sh
source /workspace/.miruplex-tools/activate
cargo build --manifest-path src/rebuild/Cargo.toml --target-dir target/rebuild-vertical --offline --locked --example inspect
python3 -B tools/rebuild/fixture_layout.py heritage/semantics.py
```

[実行結果](semantics.log) は両語彙各 94 組、計 188 組が期待通り。各組で `lineage` と `layout` を検査。採用 126、意味未対応 52、意味不正 6、表示抑止 2、構造未対応 2。色表 9 通りと塗り元 3 通りの積はこのうち 54 組。未決の Theme 参照は採用元の val 属性で停止。別枠で両語彙の塗り・矩形・x の依存位置を 1 バイトずらした計 6 観測は検査器が全件拒否した。

|審査時の対象|SHA-256|
|---|---|
|src/rebuild/src/meaning.rs|`7679afe46d2984a193213acecacdcdb05fbab999bfab65b1a06aa43150afc4cf`|
|src/rebuild/tests/inheritance.rs（再審査版）|`6476358332868c24edc25902ce7c69789700b6fccf8d056d7503760603c9f1f3`|
|src/rebuild/src/bridge.rs|`13a6ca3da45f46aec9755bbf3561ae43c7e7492115ee43bc5c6fbff51916c9a3`|
|src/rebuild/examples/inspect.rs|`dc329c20e9b95b366a0987c9e4fb0cfc30e3a159f889452fcc1253bf2f337c27`|
|tools/rebuild/inheritance.py|`512fc06554cf7cc2d55500da66fb89173acea168969511e9fc6e5bf408e6f5c7`|
|tests/fixtures/heritage/semantics.py|`8b33f45ee202d005e8225f259f85d79e6928d3d93b5e5fff2438b1c54b964463`|

## 判定

**H2・H3 は合成試作の範囲で統合検証に進める。** [開発側の Rust 試験](../../src/rebuild/tests/inheritance.rs) は担当者報告で 5 件成功。コードを点検し、独立対照で扱った色・依存・停止のほか、部品の役割・語彙・同一性、負の座標、空の参照 ID も検査することを確認した。開発側の多重図形は同一 ID を含むため、独立対照では別 ID で多重だけを変化させた。重大な未解決の指摘はない。

一般のプレースホルダー対応、複数の親・部品、スタイル、色変換、実資料の判断は含まない。配置命令までの対照であり、画面、従来 34 組、3 形式の統合回帰は別審査。

## Clippy 対応後の再審査

初回の試験ファイル（SHA-256 `8e29ab992ca5523a792d85b07e8cf35d29afaa1dd7ee689ea2f5feba47784cf9`）から上表の最終版に更新。合成 Theme の生成は `write!` で文字列に追記する形式になった。スロット 12 個の順序、0 始まりの添字を 6 桁の大文字 16 進数で表す RGB、照合する値・出所・依存順・停止条件を維持している。意味解決本体と観測器の SHA-256 も上表と一致した。[統合ログ](vertical.log) 32〜41 行で最終版の 5 試験すべての成功と失敗・無視・除外各 0 件を確認した。H2・H3 の判定を維持する。
