# Miruplex v0.8 ｜ Phase 2 形式検証

基点 ef6e873139313b9cf5c900ed75ffd620676a970e。Lean 4.19.0 同梱 Std で、ルートから `python tools/check_formal.py` を実行する。公開定理55本、実行検査79個。[ログ](../evidence/phase2.txt)に各定理の公理を記録した。依存は propext、Classical.choice、Quot.sound の部分集合。各定理の型が保証範囲の正本。任意の有限列についての帰納証明と、特定の入力での実行結果を区別する。

## 統合モデル

[Safety.lean](Safety.lean) の initial → stepValid → traceValid → traceSafe が単体の Engine.Safe を証明する。強化した Valid は実行中の仕事に必要な量が同じ実行の保有量以下であることも要求する。失敗や破棄の操作を含む全 Event を扱う。遷移後に安全判定をして違反した操作を捨てる形にはしていない。

[Integrated.lean](Integrated.lean) の bootOK → preserve → integratedTrace が任意の設定と Action 列で Sound を保存する。対象は空の起動状態から始まる有限列。キャッシュと計測表に属する外部量を Heap.base に振り替え、Engine.total に線形メモリ容量、拡張予約、実行枠、準備、表示を合算する。使用中のWASM内部量は容量に含む。拒否時は当該トランザクション開始時の状態を維持する。論理索引とテンプレートの生成可否を分離し、統合経路の hit は索引も照合する。

### 反例 CT-32

1. 文書Aの表示要求10、開始、成功で準備枠をAが所有する。
2. 別文書Bの先読み20、開始、同じキーの明示要求、成功の順に受理する。
3. 旧モデルでは上書きによりAの参照だけが残り、合計30から20へ変化した。失われた10は解放済みではない。Phase 1 の深さ4ではこの7操作を検出できなかった。
4. 修正後はAの参照と準備10を維持し、終了したBの実行予約を精算して需要を待機へ戻す。Aの表示後にBのヒットを処理する例で合計30。実行結果は [Regression.lean](Regression.lean) の overwrite32、after32、resumed32。deferred は保有中の準備枠に対する終端処理を一般化した。待機への戻し方はモデル上の実現例。製品の新しいスケジュール規則として確定していない。

## 検証計画との対応

| 仕様ID | 主な定理 | 検査した範囲と条件 |
|---|---|---|
| NAV-001、DIST-001 | inverse、empty、symmetric、membership、unique、count | 循環前後、0枚、距離、候補の有効性・重複排除・個数上限 |
| HIST-01、CACHE-USE-001 | historyOnly、confirmed、failedDisplay、superseded、retainDisplay | 履歴追加は最新かつ完全な表示確定時。先読み・退避では不変。履歴は観測用リスト |
| DOC-01 | inactiveFirst、traceSafe | 退避順位の非アクティブ優先、表示の文書別一意性。文書内の独立Viewer作成APIは対象外 |
| ADMIT-02、CACHE-ADMIT-001 | newest、rejectAtomic、admission、cacheSafe、noRollback | 仮順、容量・枚数・キー一意性、低優先だけを除去、条件を満たす最短接頭辞、独立回収後の拒否。全体量は別途 replaceStore で照合 |
| CACHE-EVICT-001 | evictionOrder、admission | 活動度、文書順位、逆距離、履歴、格納順の辞書順。文書順位は同活動度内で単射を与える。履歴0が未表示。判定は純粋な全域関数 |
| PLAN-01 | noRetry | 同じ試行集合内の再投入抑止と明示要求の通過。計画境界は外部のパラメータ |
| CANCEL-01、JOB-01、JOB-02 | cancelHolds、slotBusy、staleTerminal、cancelledFinish、noDuplicate、closedTrace | 単一枠、取消・旧通知・重複終端・破棄。終端は停止と後始末を確認した精算イベント |
| JOB-03 | priorityFirst、rrProgress、appendFair、requeueCancelled、mergeReservation、deferred | 実行可能候補の優先度、昇格、取消確定待ち、別準備枠の保護。巡回列にある実行可能な明示要求は、別文書が選ばれるたび順位が下がる。末尾追加で順位不変。停止・継続実行の仮定が必要 |
| EVENT-01 | traceValid、permanentSuppressed、cancelledFinish、staleTerminal | 受付済み順の直列処理、旧世代の権限失効、同一キーの自動再投入拒否。失敗分類は入力 |
| ACCOUNT-01、MEM-INV-001 | integratedTrace、internal、growthCharge | 容量内の使用量と管理予算。共有領域を一つの所有者に割り振った入力が前提 |
| MEM-INV-002、MEM-INV-003、MEM-INV-004 | noRoom、internal、growthCharge、preserve | 不足時の非開始、内部解放、拡張振替。共有画像の本体は共通分に一度だけ算入。任意の物理ポインタの同一性判定は未証明 |
| MEM-INV-005、MEM-INV-006、MEM-INV-010 | cancelHolds、noDuplicate、cacheDoesNotRelease | 取消中の予約、精算後の枠、索引退避時の参照保護 |
| LEASE-01 | emptyPool、acquired、returned、protectedLease、staleLease、doubleReturn、finalRelease | 1画像のURL世代と固有トークン。Fresh を満たす取得・返却で一意性を保存し、最後の返却で失効。Engine.Safe は所有者とトークンの多重集合一致を別途保証 |
| METRIC-01 | integratedTrace | 計測の件数・バイト・合算上限と格納世代。計測キーは全条件を識別するID |
| SWAP-01、VIEW-01 | traceSafe、confirmed、secondDisplay、failedDisplay、retainDisplay、deferred | 準備・表示・参照移転、確定前の失敗、二重通知。画像・図表の完全性は外部判定 |
| GROW-01 | noGrowth、invalidate、integratedTrace | 予約なしでの拡張不可、成功後の世代更新、最大量。ページ切り上げ済み増分を使用。実アドレスの再取得は実装課題 |
| TRACE-01 | traceSafe、closedTrace、integratedTrace | 全 Event 列での Engine.Safe、破棄後の履歴不変、全 Action 列での統合予算・索引・計測・所有状態 |

## 残る境界

- 仕様上の共有実体を任意の所有グラフから抽出する処理は対象外。索引に課金するバイトは独立した外部実体、表示側に残る共有実体は生存側の課金とする。複数世代の線形メモリの同時稼働、成長予約の所有者交替、ページ単位変換、コピー中の予約取得を物理実装と照合する必要がある。数値は自然数であり固定幅整数の安全性を含まない。
- 文書ID・描画世代・可用性・再読込判定・有効な表示入力は外部から与える。新しいフォント世代での依存SVGの失効は描画世代の更新が必要。単一要求の一連の完了性、任意の需要合流の網羅的な保存、非同期ランタイムと受付列の対応、物理停止時刻は未証明。
- 旧版の部分検査結果と今回の証跡は別に保存。反例の proved は台帳の proof_scope に限定する。製品のテスト、端末性能、物理RSS、PPTXの表示品質は未検証。未決の数値・優先順位の具体化を承認済みに変更していない。
