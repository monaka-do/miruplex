# 反例の追跡規約（合意済み）

counterexamples.md に再現条件、tracking/cases.yaml に各反例の判断基準・関連不変条件・試験資料・検証別の必要性と証跡を置く。初期の検証割当は作業計画。反例追加時は両方を更新し、採否と未証明の範囲をHANDOFF.mdに記録する。

|status|判定|
|---|---|
|identified|反例を把握。対策の提案・評価中も含む|
|specified|対策の方針または許容範囲を定義した|
|modeled|モデルと関連する実行条件を記録した|
|proved|対象モデルのLeanによる検査が通り、定理・仮定・公理検査の記録がある|
|tested|製品の単体・統合試験の両方に合格した|
|accepted_risk|承認記録 approval と残存リスク residual_risk がある。resolved とは区別|
|resolved|対策が承認済みで、必要とした全検証が同一の対象版について合格した|

全体のstatusは要約。証明と製品テストの順序は固定しない。判定には verification 配下の lean / unit_test / integration_test / benchmark を個別に参照する。必要な検証は pending / blocked / failed / passed。不要なものは not_required。Lean対象は制御系の性質であり、速度や画質の優位性を含まない。

検証通過時は evidence に展開ルートからのファイルパスを記載し、本文に対象版・再現コマンド・合否・仮定・関連IDを残す。検証対象変更時は影響する記録をpendingに戻し、解決状態を再評価する。baseline_or_trial は根拠の確認待ち。対策の合意と適用範囲を確認したうえで resolution.policy を agreed にする。CT-04・24・25・28・30 は v0.8 で agreed。スクリプトはID・参照・ファイル存在と基本条件を点検する。証跡内容の妥当性はレビューで確認する。

今回の有限例・ブラウザの個別実験・旧モデルの証明は製品版の合格として計上しない。Phase 0〜2の完了だけでは後続の実装試験や性能試験は完了しない。

共通規則は counterexample-rules.md を参照。この案件では各行の target_version と、検証ごとの version を照合する。passed は evidence ファイルと command を必須とする。成果物の識別には可能な限りコミットやビルドIDを用いる。解決には resolution.decision に承認根拠、review に証跡確認の記録も必要。modeled は model と assumptions、proved は proof_scope と axiom_review、accepted_risk は approval、residual_risk、risk_scope、revisit を記録する。履歴には切替前後・版・理由を残す。チェックは形式的な不足のみを検出する。

## 反例の分類

正本は [cases.yaml](cases.yaml)、語彙は [categories.yaml](categories.yaml)。反例IDと counterexamples.md の順序は変更しない。反例を追加する際は以下の5項目を明記し、`python tools/verify.py spec` で確認する。

|項目|記入方法|
|---|---|
|scope|主な適用範囲を shared・pptx・word・excel から1つ選ぶ。shared は共通処理・運用。リスク受容の承認範囲は別の risk_scope で表す。|
|category|主な失敗箇所を1つ選ぶ。集計はこの値で1件ずつ数える。|
|tags|関連カテゴリと補助タグを列挙する。主カテゴリの重複を避け、該当なしなら空配列を使う。|
|priority|次に検討する順序を P0、P1、P2 で指定する。状態やテスト合否とは独立に見直す。|
|release_blocker|対象範囲で明示的に公開を止める項目を true とする。false は指定なしであり、公開の承認や解決を意味しない。|

初回移行では Word の公開前点検で発見した CT-156〜160 を P0 かつ公開阻害に指定した。残りの identified・specified は P1、proved・tested は P2 と仮置きした。これらは優先度の初期値。状態変更で自動的に変わらない。CT-49 のように特定の実験で失敗した例は、現行製品の阻害と区別し verification を参照する。解決時に阻害指定と影響範囲をレビューする。

### 検索と公開阻害の確認

リポジトリ直下で実行する。辞書と台帳に不備がある場合は、先に台帳を修正する。通常の検索では指定条件をすべて満たすものだけを返す。主カテゴリと関連タグを分けて検索できる。

```sh
python tools/cases.py --summary
python tools/cases.py --scope pptx --category charts --summary
python tools/cases.py --scope word --priority P0 --blockers
python tools/cases.py --tag hidden-text
python tools/cases.py --verification unit_test=passed --verification integration_test=pending
python tools/cases.py --search 非表示 --json
python tools/cases.py --check-release word
```

`--blockers` は通常の検索用。形式別に公開阻害を点検するときは、`--check-release word` のように指定する。こちらは shared の指定分も含み、検索条件で対象を減らせない。終了コードは0が阻害指定なし、1が阻害指定あり、2が入力・検証エラー。0件でも未対応形式や未検証の候補を公開してよいという意味にはならない。[Word 公開条件](../tests/word/roadmap.md)も別途確認する。通常のPowerPointのCIでは、Word試作の公開阻害が残っていることを理由に失敗させない。

### 反例の登録情報

F2 以降の新しい反例では、次の3項目をまとめて記録する。以前の行は追記・変換せずに保持する。`work.py changes` で新規指摘を登録すると、ハーネスが登録時刻と割り当て時の担当ファイルを記録する。手動登録でも登録時の UTC と関係するファイルを記す。

```yaml
registration_version: 2
registered_at: '2026-12-22T06:00:00+00:00'
files: [tools/harness/metrics.py, tools/work.py]
```

日時は引用符で囲む。ファイルはリポジトリ直下からの相対パスを重複なく列挙し、特定できない場合は空配列とする。登録後に編集した時刻で置き換えない。[作業別集計](../docs/agent-workflow.md#承認後の作業結果f2ct-282) では、承認後に追加された反例の情報が足りなければ関連件数を不明とする。

### 進捗と作業キュー

`python tools/case_dashboard.py` は最新の台帳を検証して進捗を Markdown で標準出力する。GitHub Actions の Miruplex CI では `--ci` で集計をジョブのサマリーに出力し、デモ配布物には含めない。検証別の件数は同じ反例が複数行に現れるため、反例の総数とは区別する。

[作業の割り当て手順](../docs/agent-workflow.md#反例に基づく割り当て) に従い、tracking/work.yaml で関連IDを指定する。反例と作業は多対多。ファイルが違っても同じ反例の作業は同時に割り当てない。

未完了の必須検証と公開阻害から自動で調査候補を生成するには `python tools/work.py plan` を使う。[自律運用の手順](../docs/agent-workflow.md#自律運用の手順) に沿い、対象を絞って cycle で着手・再開する。作業完了と反例の解決は別に記録する。構造化したレビュー指摘から登録した反例は regression_test と regression_digest を保持する。試験や判定基準を改訂する際は独立レビューと再検証が必要。

### 不採用試作の欠番

[棚卸し記録](inventory.md)を参照。cases.yaml の retired は番号・件名・削除理由の記録で、現行の反例や解決件数に含めない。追記用の cases は最後に置く。現役のIDを counterexamples.md と同じ順序で並べ、欠番を含めた全番号を重複なく維持する。再開時は旧IDを戻す。
