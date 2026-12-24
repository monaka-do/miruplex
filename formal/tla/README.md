# Preview と Harness の有限モデル検査

Java 21とPython 3.10以降の環境でルートから `python3 tools/check_tla.py` を実行する。初回はTLA+ Tools v1.8.0を取得し、SHA-256で照合する。ログと反例の経路は target/tla/ に残る。GitHub ActionsのTLA+ジョブも同じ検査を行う。

## Preview の範囲

v0.8 run13の web/main.ts、web/view.ts、web/budget.ts の処理を手で抽象化した。既存のWASM予約を差し引いた仮の予算10に対して、旧表示6、次の候補4、その次の候補5を使う。初回成功なら4＋5で収まり、失敗または取消なら6＋5で拒否する。実機の上限値は変更しない。

1つの候補に同じ画像を参照する2配置があり、各decodeは任意の順で成功または失敗する。取消は最後の応答後から表示確定までの間にも起きる。開始後の取消は撤回せず、開始済みの両方の終了を待ってから精算する。表示切替と旧参照の返却は一つの遷移とする。

- LeaseSafe、WithinBudget、NoLeak は処理中の共有参照と予約、予算上限、終了後の精算を検査する。
- NoStale、OldProtected は取消・失敗後の公開を禁止し、成功確定または破棄まで旧表示を保護する。
- Drains は処理が継続するという弱い公平性の下で、最後には破棄と解放に到達することを検査する。応答が永久に返らない場合は扱わない。

## 比較用に規則を外した場合

| 関連項目 | TLCが検出した経路 | 違反 |
|---|---|---|
| CT-43 | 起動後に片方が失敗し、他方が処理中に共有参照を失う | LeaseSafe |
| CT-25 | 最初の候補が失敗し、旧表示6のまま次の5を予約する | WithinBudget |
| CT-06の一部 | 取消後に2件とも成功し、表示を上書きする | NoStale |

各比較は個別の設定で行い、想定した不変条件違反とTLCの終了コード12を要求する。通常設定はエラーなしの完走が条件。[結果](../../evidence/tla/run13.txt) は重複を除く41状態、探索深さ11。台帳の全43件のうち関連3件に有限検査の記録を付加した。状態別件数は identified 10、specified 2、proved 22、tested 9。既存の判定は維持する。

コードとモデルの対応証明、同一スライドの再要求、Worker異常、複数文書、物理メモリ量、未完了のLean検査は対象外。CT-43のLean、CT-25の性能検証、CT-06の再要求を含む競合試験は引き続き必要。

2026-12-17に [v1.8.0 の配布物](https://github.com/tlaplus/tlaplus/releases/tag/v1.8.0) を再確認。GitHub Releases API の asset 888255022 の SHA-256 と配布ファイルが一致し、リリースノートの SHA-1 とも一致。固定値の変更後も既存キャッシュを含めて SHA-256 を照合する。

### CT-329　TLC の再配布

[CI 51482130389](https://github.com/monaka-do/miruplex/actions/runs/51482130389) では旧 SHA-256 との不一致で停止。2026-12-24 に v1.8.0 の asset 931496851 について GitHub API と取得した JAR の SHA-256 がともに `146093074e502bcb04763af8c32bb70d29f7ce7bc1a0f1107b139725385dcf89` と確認。[上流差分](https://github.com/tlaplus/tlaplus/compare/7c00e6c4f31e587b17fdd8a9a619ddd150d2bd6e...865079098ff49444e6e0b814adf9f88699db9d61) は活性違反の経路表示の修正と試験。JAR 内の2,232項目中、変更はマニフェストと LiveWorker 関連3クラス。キャッシュ名に固定 SHA-256 を含め、取得時も使用前も照合する。今後同じタグが更新された場合も自動追従しない。

`python tools/check_tla.py` は7設定合格。Harness 71,228状態、ZipBudget 81状態で違反なし。残り5設定は所定の違反と終了コードを検出。不一致のダウンロードとキャッシュを別々に模擬し、いずれも Java 起動前に停止。a23review が固定値と検査維持を確認。

## T1 ハーネスの状態遷移

[Harness.tla](Harness.tla) は `ab2e357` の自動作業を、独立した作業ID 2件、開発者とレビュー担当の固定ペア2組で抽象化する。未割当から始め、担当中は develop、review、revise のいずれかになる。done と blocked は終端とする。cancelled は取り消した記録が archive にあり、元のIDが空いた状態を表す。

| アクション | Python との対応 | モデルでの効果 |
|---|---|---|
| Dispatch / Assign | `work.cycle` → `work.assign` → `core.assign` | 空きペアに未割当または取消済みのIDを渡す。総試行回数を引き継ぎ、今回の履歴を初期化する。 |
| Cancel | `core.cancel` | 記録を archive に移して担当を解放する。UUIDや本文を捨て、取消済みIDの集合を残す。 |
| Verify / Check | `work.advance` → `core.advance` | develop・revise なら submit、review なら recheck。成功・失敗・inputs_changed を非決定的に選ぶ。成功時だけ現行版を検査済みにして review へ進む。 |
| Edit | `work.cycle` の inputs 比較、`core.advance` の fingerprint・manifest 照合で観測する外部変更 | 検査に通った後で入力が変わり、検査済みの版と一致しなくなる。 |
| Review / Approve・Changes | `work.advance` → `core.advance` | 現行版の検査成功時だけ承認できる。差し戻しも選べる。承認で担当を解放し、差し戻しでは担当を保つ。 |
| Process / NeedsAttention | `core.handoff`、`work.cycle`、`harness.memory.needs_attention` | 検査を続けるか、要対応時に取り消す。H4では要対応中の検査に理由付き override を要する。 |
| Block | H1 の `core.cancel`・`core.advance`・`work.cycle` から `core.block` へ | 上限に達し承認可能な提出がなければ blocked に移して再割当を止める。現行版で成功した最後の提出はレビューできる。 |

H3（CT-234・CT-235）では inputs_changed は check_interrupted に対応する。検査後に入力を読み直せない場合も同じ遷移にまとめ、読取例外の処理は Python で検査する。試行数を1増やし、連続失敗数を保ち、current を偽にする。再検査の失敗・中断後は過去の提出を承認できない。HarnessBefore だけは LegacyInterruptions を真にし、T1 時点の入力変更を失敗に数える。履歴は差し戻し累計2回、連続失敗3回でそれぞれ飽和させる。revise で差し戻し累計2回以上、または作業中に検査が3回以上連続失敗すると要対応になる。検査成功・差し戻しで連続失敗数をリセットする。

モデルとH1の既定設定では、検査実行と取消を各1回、計5回までとした。提出前の取消も数え、再発行しても総数を戻さない。上限なしの設定では5以上を同じ値に集約し、操作を引き続き許す。H1の上限に達したときは検査失敗・中断・取消・最後の提出の差し戻しに伴う停止を同じ操作で処理する。取消で上限に達した記録は作業IDの下に blocked として残し、再開時に archive へ移す。明示的な再開、判定条件の変更、既定値以外の上限はモデル外。H4では Check の RequireOverride と core.advance の submit・recheck を照合した。NeedsAttention のときだけ理由付き override を要求し、毎回判定する。モデルでは理由を真偽値に抽象化し、空白の拒否と履歴への保存は Python 試験で確認する。

- PairExclusive・TaskExclusive・Ownership でペアと作業の重複、および担当中の作業と割当記録の一致を検査する。ApprovedCurrent は承認時の検査結果、AttentionSafe は検査**直前**の要対応状態と明示の許可を検査する。
- Finishes は各作業がいずれ done または blocked に到達することを要求する。各作業の割当、検査処理、レビューが連続して可能ならいずれ実行されると仮定する（弱い公平性）。検査処理には上限到達時の停止、要対応時の取消も含む。成功・承認・override がいつか選ばれるとは仮定しない。
- コードとモデルの対応の証明、提案台帳、ファイル内容の差分の判定、検査コマンド自体の信頼性、実際の理由文の保存、明示的な再開や台帳変更後の別の作業期間は対象外。単体・統合試験は別に必要となる。

### 再現と比較

ルートで `python3 tools/check_tla.py` を実行する。Preview の4設定に続けて次の4設定を検査し、`target/tla/<設定名>.log` に経路を保存する。負の検査では違反名と終了コードの両方を照合する。活性違反の13は固定JARで修正前の設定を先に実行して実測した。

| 設定 | 試行上限 | 要対応時の拒否 | TLC v1.8.0 での判定 |
|---|---|---|---|
| HarnessBefore | 無 | 無 | CT-219、Finishes 違反、終了13（今回の経路21状態）。修正前には AttentionSafe を要求しない。 |
| Harness | 有 | 有 | harness-H3 で448,813状態生成、重複を除き71,228状態、残り0。違反なし、終了0。 |
| HarnessNoLimit | 無 | 有 | CT-219、Finishes 違反、終了13。 |
| HarnessNoAttention | 有 | 無 | CT-220、AttentionSafe 違反、終了12（経路6状態）。 |

H3 での HarnessBefore の実行では作業2を承認した後、作業1で入力変更 → 取消 → 同じペア1への再発行 → 検査成功 → 差し戻しと循環した（CT-219）。CT-220 では検査が3回失敗した後、許可のない4回目の提出で review に進んだ。TLC が提示する経路は探索順により異なる。

Python 側の再現には `tools/test_work.py` の `WorkTest.setUp` の合成作業 first を使った。ファイルを変更して `work.subprocess.run` を終了1に固定し、`step("submit", "a")` を3回失敗させる。handoff が escalate を返しても4回目も検査され check_failed が残る。理由を指定して cancel し、同じペア a・b で assign を呼ぶ。これを3回反復すると archive が1、2、3件と増え、毎回 first が戻った。有限回の観測と、上記のモデル上の循環は区別する。

### CT-219 の実装試験（harness-H1）

`ffb959e` の Python に新しい試験を加え、`python3 tools/test_work.py ProposalTest.test_cancel_cycle_stops_at_limit` で5回目の取消が `'cancelled' != 'blocked'` となる失敗を確認した。同じ合成作業をさらに cycle すると同じペアへ6回目も割り当てた。

H1 では次の2組を同じコマンドで実行し、計8件すべて合格した。実際の作業キューは使わず、一時ディレクトリで合成作業を割り当てた。

- `python3 tools/test_work.py WorkTest.test_cancel_and_reassign_below_limit WorkTest.test_legacy_cancel_history WorkTest.test_checks_and_cancellations_share_limit WorkTest.test_last_success_allows_review_only` で上限未満の再発行、旧形式の archive からの通算、失敗と取消の合算、最後の提出の承認・差し戻しを確認。
- `python3 tools/test_work.py ProposalTest.test_cancel_cycle_stops_at_limit ProposalTest.test_reopen_with_reason ProposalTest.test_manual_reopen_only_selected_task ProposalTest.test_last_review_becomes_stale` で CLI と保存状態を通して検査。反例IDを維持した版変更では再開せず、判定条件変更または理由付き指定で再開した。最後の検査後に入力が変われば承認可能な提出がないため停止した。

実装後に `python tools/verify.py work spec` を実行し、work 11件と spec 6件が合格した。`python3 tools/check_tla.py` では8設定が期待どおりに終了した。Harness.cfg は重複を除き61,582状態、残り0、違反なし。HarnessBefore と HarnessNoLimit は Finishes 違反（終了13）、HarnessNoAttention は AttentionSafe 違反（終了12）を検出した。

この結果は CT-219 の試験記録。H4 の要対応時の拒否、Python 実装とモデルの対応証明は含まない。
