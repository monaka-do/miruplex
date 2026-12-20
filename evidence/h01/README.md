# H01 検証記録

基点は docs/ooxml-handoff の e599fc9 と設計レビュー v0.2 の作業ツリー。Word の比較用修正 19489eb は含まない。ローカル試験は合成資料を使用。実装・独立レビューは tools/work.py で記録した。既存の tracking/categories.yaml には excel があるため再登録は不要だった。

## Excel の試験

tests/excel/contract.py はテスト専用の小さな読取器と、別途指定した期待値を照合する。Transitional の合成ブックで遠隔セル、範囲をまたぐ結合、セル型、式と保存結果、書式、日付基準を確認。誤った関係 ID、重複セル、共有文字列の上限外と負の索引を拒否する。Rust は別の合成データで実際の OPC 参照解決を確認し、該当試験が0件の場合も不合格にする。担当 chart_coverage、独立確認 drawing_coverage。

## 選定の検査

- 事前の Word ブラウザ検証でサンドボックス内のループバック接続が禁止された。ローカル HTTP を利用できる環境で再試行し、16コマンドと PPTX ブラウザ1件が合格。
- tools/work.py の select_checks に共通変更パス src/ooxml/xml.rs を渡し、その返り値を一切補わず run_checks に渡した。17コマンドと PPTX ブラウザ1件が合格。Word の契約8件を2画面幅、Excel Python 4件（Rust OPC 1件を含む）、Rust 本体114件を確認。試験は一部重複している。
- python3 evidence/h01/probe.py は選定結果から各形式を一つずつ除外し、同じ H01 回帰試験で欠落を検出する。失敗数はパス等の条件数であり、不具合数ではない。元のファイルは変更しない。

## 再現方法

ZIP の Miruplex-H01.patch は e599fc9 基準。未コミットだった設計 v0.2 とその検査も含む。基点のクリーンな作業ツリーで git apply --check の後に適用する。既に変更を含む作業ツリーへ重ねない。依存関係の準備は既存の CI 手順を参照。

```sh
python3 tools/verify.py excel
python3 tools/verify.py design spec work
python3 evidence/h01/probe.py
python3 tools/verify.py build excel pptx_browser rust word
```

実行記録は history.json、共通パスからの自動選択結果は selected.json、欠落試験は probe.log。target 以下は作業環境固有で、履歴ファイルは新環境での実行済み状態を復元しない。

## 再判定　H01 合格、共通解析の限定試作へ進行可

試験選定は root が実装し word_coverage が独立確認した。追加で、実差分では対象になる Cargo.toml と spec/ooxml の規則を手動で割り当てられない問題を再現。ルートの7ファイルと spec/ooxml/ 配下を許可し、対象外・類似名・親経由は拒否した。担当 root、独立確認 pptx_coverage。作業定義は tasks.yaml。最終確認は spec、work、design、excel の18コマンド。

次の作業は C01～C04 の最小試作。既存 Word 試作に新しい共通処理を接続する際は別ビルドの依存を更新し、Excel の実装ができた時点で同一の合成 XLSX を新しい読み手にも通す。今回の判定に Strict の製品実行、実資料、性能保証、公開切替は含まれない。
