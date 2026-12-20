# Miruplex 共通エンジンの設計再評価

[最終判断](../../docs/architecture-review/07-decision.md) ／ [比較](../../docs/architecture-review/04-options.md) ／ [隔離試作](../../docs/architecture-review/06-experiment.md)

段階的な再構築のうち、値と決定元を照合できる境界と、各形式に必要な情報量を選べる方針だけを採用する。製品への切替や機能開発の再開は保留。

## 各段階の記録

|段階|担当 → 審査|差し戻し|最終検査|
|---|---|---:|---|
|[第1段階　Miruplex の利用目的と要求](../../docs/architecture-review/01-requirements.md)|[semword → revexcel](1-record.json)|1|[PASS checks=19 browser=0 png=0](1-checks.log)|
|[2　現行共通版の監査](../../docs/architecture-review/02-audit.md)|[root → revword](2-record.json)|1|[PASS checks=13 browser=0 png=0](2-checks.log)|
|[第3段階　閲覧要求から導く設計候補](../../docs/architecture-review/03-blueprint.md)|[architect → revpptx](3-record.json)|1|[PASS checks=13 browser=0 png=0](3-checks.log)|
|[4　同じ完成条件で三案を比較する](../../docs/architecture-review/04-options.md)|[root → revexcel](4-record.json)|0|[PASS checks=13 browser=0 png=0](4-checks.log)|
|[5　比較評価と試作前の判定条件](../../docs/architecture-review/05-evaluation.md)|[root → revword](5-record.json)|1|[PASS checks=13 browser=0 png=0](5-checks.log)|
|[6　小規模試作で残す情報量を比較](../../docs/architecture-review/06-experiment.md)|[root → revexcel](6-record.json)|0|[PASS checks=19 browser=0 png=0](6-checks.log)|
|[7　採用判断と中止条件](../../docs/architecture-review/07-decision.md)|[root → arbiter](7-record.json)|0|[PASS checks=19 browser=0 png=0](7-checks.log)|

[進行方法](method.md)・[割当定義](tasks.yaml)・[入力差分の確認](scope.json)。番号付きの記録にはハーネスの割当、試験、独立審査の要旨、差し戻し、承認時のファイル指紋を収録。共通の運用検査は段階ごとに重複するので合計していない。ブラウザ0は製品の描画を変更していないため。検査の自動選択に加え、設計と実験を別途審査した。

テストの[提案](3-propose.json)を実装前に[80点](3-expected.json)、隔離試作と[独立再現](6-reproduction.json)後に[88点](6-actual.json)と評価した。追加対照は[Excelの操作件数](6-sensitivity.json)。[数値と提出物の照合](verify.py)は python3 -B evidence/architecture-review/verify.py で実行。既存の製品試験や実装率への加点は行っていない。

ZIPでは index.html に七段階の閲覧版を収録。リンクとファイル参照はリポジトリの配置を基準とし、過去資料の全参照先、製品コード、規格原本、利用者文書は同梱していない。再実験には第6段階に記載のツールと依存関係が必要。
