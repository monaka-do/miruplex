# 04　S1 形式検証と独立レビュー

## 第3回の再判定

**S1の限定実装を判断するための設計は完了。実装は未承認。**　旧反例は設計の発行規則で解消した。T01〜T14の実装合格や性能改善は意味しない。S2とR1は各段階で別判断する。

### 反例と改訂内容

v0.2では同一文書・同一位置の再訪で要求番号を再発行すると、旧応答と現行要求を区別できなかった。v0.3では専用ページの発行元を一つに固定。世代と世代内番号の組を発行し、取消・失敗でも巻き戻さない。枯渇したカウンタの次の発行は拒否する。

同一要求の重複通知は一意な鍵だけでは排除できない。処理段階と所有者を照合し、受信・表示確定・精算をそれぞれ一度に制限する。取消後も健全性を確認する。指紋待機を含む構築中の取消は世代停止とし、ページ待機は受けない。

### 独立レビューと親の照合

| 担当 | 指摘・留保 | 処置 |
|---|---|---|
| Lean | 単一発行元と巻戻し禁止が前提。枯渇の効力は対象カウンタごと | 初期値0と初回世代1、該当操作の停止範囲を明記 |
| TLA+ | 構築中の取消、拒否到達性、回収待ちの残額の検査範囲 | 詳細・T06に世代停止を反映。世代と要求番号の上限拒否を個別に確認 |
| Alloy | 世代とBookの一意性、現行予約の帰属はモデルの前提 | 発行証明と対応付け。実際の所有・隔離・精算は後続確認 |

3名はモデルと設計を読み取り専用で査読。実行と最終文言の照合は親が担当。査読時の詳細・承認依頼の指紋先頭は884fe506・0f582ae7。指摘後に上記を明確化し、形式モデルは変更していない。本記録は親の集約であり再査読済みとはしない。

判定条件は必要な定理の成立、指定範囲での不変条件・進行性成立、非空の対照と旧反例の検出、設計への前提反映。前版の結果は session-formal-v0.2.md に保存。

## 証明と探索の結果

**T03〜T10の制御・金額に限定。**　一般証明、有限モデル検査、関係の反例探索を区別する。検証用の履歴集合は実装の保持要件に含めない。

### Lean 4.19.0　10定理成立

SessionIdsのincreasing、exhausted、uniqueは任意の自然数上限と、初期状態から採番または維持を繰り返す任意の有限履歴で、発行時の辞書式増加、枯渇時の発行不能、履歴の非重複と上限を証明。世代0は初期値、番号0は構築用。実際の整数表現や同期性は実装で照合する。

SessionBudgetは1バイト〜16 MiB入力、初回124〜169 MiB、表示後106、再描画155、2文書時261の判定、上限内からの予約、旧面0または34の精算、単一論理スロットの解放と異鍵保護を確認。予約額の十分性や実メモリを証明していない。

全定理の #print axioms を確認。boundaryは公理なし。releaseOnce、stalePreserves、collisionはpropext。exhaustedはpropextとQuot.sound。残る5件はpropext、Classical.choice、Quot.sound。追加公理・未証明の穴なし。

### TLA+／TLC　生成1,259、異なる500状態、探索残り0

1所有者、最大2世代、各3描画、最大入力、待機は有無。Isolation・Accounting・OnceとTerminationが成立。弱公平性はProgressとStartに仮定。待機の失効、回収不能時の隔離も進行に含む。構築用0と未発行の待機は描画終端集合の対象外。回収待ちの全額維持は遷移で定義し、不変条件は正残高まで。実時間と必ずゼロになることは未証明。

Reuse・NoEpoch・IgnoreCancelはIsolation、EarlyはAccounting、ReplayはOnceで意図した違反を検出。別の到達性確認で世代2のClosed、世代1・要求3のReadyからの新規拒否を確認。実上限でのブラウザ挙動は未検証。

### Alloy 6.2.0　SAT4J、各型最大4、整数4ビット

valid・staleはSAT。SameBookは反例なし。再利用を許すSameRequestで旧反例を再現し、一意性を課したFreshSafeは反例なし。位置は同じ、モード・断片は共通とみなす。Workerの真正性や画素対応は対象外。

## 対象版と再現手順

**基点 fb78eceeda334081f7b8b566597ba132d2317714 ＋作業ツリー。**　以下はリポジトリ相対。Java 21。対象のSHA-256を記す。

session-architecture-v0.3.md　60db9a39e1c38da21e787474798b0a20f170b83ec2d5004f991e763871d8df01

session-detail-v0.3.md　85c574e96e8ab0f27e32a18c612a6d35f8a64ca97f2472178c1680a3a5fc3bac

session-approval-v0.3.md　76b8cdef6da40c2ef28847a351bebd8e7323ae853061f2616f8fe53098ca3397

SessionBudget.lean　ecaf37a1a8c968ddc1eb1ec42ab48d2e95e0d49d7571794109a71a20c8192a54

SessionIds.lean　8fb6db5adae8a2d0aead8e28d4846b12c4c78e304a7f9101e57d33bf13c908ae

Session.cfg　7dc86f5302e97ec29b3aaafb108d82c84a89b785d7a4dd391c776f3bd46fe6a6

Session.tla　d81b0d45a55959048fe0506aa9e9deef0f0d54c227c74a9de0f68b70342032c2

SessionIds.cfg　f261159465bddaa47ec16dc2e99e25a01e14323132044636dd65fe1573e9d591

SessionIds.tla　7c7525cd986fbe4080bb8b3141bbb9db17711424aad7422aefa3ab518cd8dc5a

Session.als　3e59233fb860b820a92403d676c27af13d4e17060d11ee0c75f0f02e16e8ac91

tlc.jar　146093074e502bcb04763af8c32bb70d29f7ce7bc1a0f1107b139725385dcf89

alloy-6.2.0.jar　6037cbeee0e8423c1c468447ed10f5fcf2f2743a2ffc39cb1c81f2905c0fdb9d

### 実行方法

リポジトリ直下で各leanファイルをLean 4.19.0で個別実行。Alloyは java -jar JAR exec -o 新規出力先 -t text formal/alloy/Session.als を使う。TLCは formal/tla/Session* の4ファイルを一時領域に複製し、その中で次を実行する。

java -XX:+UseParallelGC -Xmx384m -cp JAR tlc2.TLC -workers 1 -config SessionIds.cfg SessionIds

JARは各配布物の絶対パス。TLCは8650790。負の対照は設定のNoneを前頁の各Fault名に一つずつ置換。拒否到達は標準のINVARIANTにNoRefusalを追加。要求側はSessionIdsをEXTENDSするProbeでNoSeqを「refusedかつgen=1かつReadyかつseq=3の否定」と定義し、代わりにNoSeqを追加してProbeを検査。対照と到達確認は指定の違反で終了値12。

### 後続への引継ぎ

実際の構築回数、送信元と鍵の結合、同期解放・所有者ごとの精算、最新待機、指紋・通知・切替、コピー前拒否、予約内訳と実際の回収は実装後に確認。診断と画面の等価性、通信・画素・性能も別承認。承認依頼書のT01〜T14を参照。
