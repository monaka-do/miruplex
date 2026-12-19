# Office 形式間で共有できる制御モデル

- [Navigation.lean](Navigation.lean) の `nearbyBy` は、候補列と任意の位置間コストを受け取る。`nearbyByMembership` は原点を除いた半径内の候補との一致、`nearbyByUnique` は入力に重複がなければ出力にも重複がないことを証明する。位置の有効性と候補の列挙は呼び出し側が担う。Word の直線的なページ順と Excel の二次元座標を想定した有限例を置いた。
- PPTX の `nearby` は有効なスライド番号に限り、循環距離 `distance` を用いる。前後移動の逆関係と候補数の上限 `min(2r,N−1)` はこの構造に依存する。格子上では半径 1 でも上下左右の 4 候補があり得る。
- [Cache.lean](Cache.lean) の `Context.retention` は文書、位置数、現在位置、候補から保持優先度を返す。`lowerRetentionFirst` は同一文書では値の小さい項目を履歴や挿入順より先に退避対象とすることを証明する。`inactiveFirst`、[Admission.lean](Admission.lean) の退避順、受入時の最短接頭辞、予算とキー一意性の証明も任意の方針で成立する。PPTX は `slideRetention` を明示して従来の順序を保つ。100 枚の先頭で末尾を残すか入れ替えるかが、循環順と直線順で変わる例を検査する。
- 現行の制御モデルでは `Key.slide` は 0 始まりの連番で、1 文書に表示位置は 1 つ。再改ページ時の世代更新、シートとセル範囲からキーへの対応、複数領域の同時表示は別途モデル化が必要となる。[TLA+](tla/README.md) の予約・取消・参照返却・表示切替の有限検査は同じ状態遷移の範囲で共有できる。Word や Excel の組版・描画や実装との一致を保証するものではない。

Lean の全モジュールと公理監査はルートで `python3 tools/check_formal.py` を実行する。

現行の検査は [Phase 2.1〜2.3](Phase23.md)、基礎定理は [Phase 2](Phase2.md) を参照。以下は Phase 1 時点の記録。

# Miruplex v0.8 制御モデル ｜ Phase 1

Lean 4.19.0 と同梱 Std を使用。ルートで `python tools/check_formal.py` を実行する。Python 3.9 以降と PATH 上の lean が必要。各回空の一時ディレクトリにコンパイルし、警告・検査失敗・想定外公理で停止する。[実行ログ](../evidence/phase1.txt) は初回検査分。モデルは製品ビルドから独立している。

## 検証対象と証拠

| 仕様 | 定義と状態遷移 | 今回の保証と境界 |
|---|---|---|
| NAV-001、DIST-001 | Navigation の forward、back、distance、nearby | inverse、empty、symmetric、membership、unique、count を一般証明。0枚では位置なし。正の枚数の有効位置で候補数は min(2r,N−1) 以下。列挙は仕様の参照用 |
| CACHE-EVICT-001、DOC-01、ADMIT-02 | Cache の earlier、tentative | inactiveFirst は別活動度の比較、newest は既存全項目より新しい仮順を証明。同活動度の文書順位は外部の単射。表示順0は未表示 |
| CACHE-ADMIT-001、CACHE-INV-007 | victims、plan、commit | rejected は計画が none なら開始時の索引を保持することを証明。CT-11/12/14/15/27 は有限例。拒否の必要十分条件、最短性、順序の推移性は未証明 |
| HIST-01、CACHE-USE-001、PLAN-01 | Engine.lastUse、publish、enqueue | CT-13/26。確定だけが履歴を追加。試行集合の寿命は外部指定。履歴リストは観測用で製品の保存形式ではない |
| JOB-01〜03、EVENT-01、CANCEL-01 | request、dispatch、cancel、terminal、step | cancelHolds は取消通知前後の予約同一性。CT-01/02/05/06/08/31 の順序例。実行枠は Option。P0は文書巡回。活動度と方向は入力。公平性の一般証明、割込み遅延、Workerの物理停止は未検査 |
| ACCOUNT-01、MEM-INV-001〜006/010、GROW-01 | Heap、reserveGrowth、grow、Engine.total | internal は内部解放による課金不変、growthCharge は予約振替で総量が増えないこと。CT-02/08/10/25/28。使用量と確保量を区別。単一線形メモリ以外の既存容量は base へ一度だけ算入。ページ丸めとアドレス再検査は外部 |
| LEASE-01、METRIC-01 | acquire、giveBack、measure | staleLease は無効トークンの無効果。CT-04/24 の共有・二重返却・旧世代・計測LRU。1画像実体を抽象化。計測枠は他用途控除後の上限 |
| SWAP-01、VIEW-01 | hit、publish、dropPending、dispose | CT-10/17/25/29/30。SVG生成・画像準備・表示を分離。必須判定は入力。失敗で旧表示を維持。DOM自体の検査は対象外 |
| TRACE-01 | Engine.Safe、trace、Traces.bounded | 予算、使用量と容量、文書別の表示一意性、準備・表示と参照の多重集合一致、破棄後に表示・準備・要求が空であることを検査。初期予算100、alphabetの12イベント、長さ0〜4の全22,621列。全イベント種や任意長の証明には及ばない |

13本の公開定理で公理を確認した。使用は propext、Quot.sound、Classical.choice の部分集合。65個の #guard は実行例であり、制御系全体の証明ではない。

## 実行前提と未統合部分

- 各 step は受付済みの単一イベント。入力は生存する文書インスタンスと有効な描画世代に正規化したもの。doc は初版の単一表示位置を識別する。文書の読込過程、個別世代変更と再取得は未統合。lost は影響範囲をエンジン全体とした検査例。旧世代の done は停止・後始末を確認した精算イベントであり、旧Worker単独の通知に解放権限はない。
- 実行中はピーク全量を保守的に留保し、終端で準備分へ振替。表示後も同じ上界を使う。旧表示と準備の重複は加算する。共有画像の共通部分は base、個別の増分は peak に含め、二重加算しない前提。unavailable は回収・縮退を尽くしたという入力。固定幅整数、実RSS、実装の解放時刻は未検査。
- templates は利用可能性の抽象集合。1件の処理完了で登録できる例を扱う。Cache.plan の最短接頭辞探索、実解放可能量の fits、計測LRU、Heap拡張は個別モデル。これらを Engine と同じ台帳上で結合する作業が残る。バイト・枚数で最短の接頭辞が全体予算で却下される例ではその案を不採用とする。追加回収の可否は決定していない。
- 進行には各実行の停止と後始末、継続的なスケジュール、実行可能な予算が必要。先読みの進行は保証しない。予約値、活動度判定、計画更新、失敗分類の具体値は採用していない。

## 再現結果

CT-11 は tests/vectors.yaml の49・51・47番（各8・8・4）を位置50で評価。52番の10に対して退避可能なのは47番だけ。索引を先に変更すれば47番が失われる。仮計画は拒否され、実際の索引は [49,51,47] のまま。CT-12 の5件退避は許容例で性能判定は保留。

CT-31 は初期モデルで先読み60→開始→同一キーの明示要求40→正常終端→表示を実行。要求の peak を60に上書きして比較すると履歴が空、要求40が残り、実行枠は空になった。Traces.oldMatch に失敗条件を保存した。実行予約 Running.held と要求 Demand を分離後、ログの (false,60,[1],40) は旧照合失敗、保持予約、表示履歴、表示後課金を表す。仕様の変更はない。製品の回帰確認は別途必要。
