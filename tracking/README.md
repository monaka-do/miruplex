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

共通規則は counterexample-rules.md を参照。この案件では各行の target_version と、検証ごとの version を照合する。passed は evidence ファイルと command を必須とする。成果物の識別には可能な限りコミットやビルドIDを用いる。解決には resolution.decision に承認根拠、review に証跡確認の記録も必要。modeled は model と assumptions、proved は proof_scope と axiom_review、accepted_risk は approval、residual_risk、scope、revisit を記録する。履歴には切替前後・版・理由を残す。チェックは形式的な不足のみを検出する。
