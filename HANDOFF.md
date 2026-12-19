# 新しい Cloud ランタイムで作業を再開する

**再開ブランチは `perf/viewport-p0`。** main は公開デモ用。今回の引き継ぎにはマージ・公開を含めない。
次の作業は、本人限定の HTTP プレビューで PowerPoint と Word を試せるようにすること。
旧環境では SSH のみ有効。環境の設定画面では HTTP プレビュー 3000 と「自分のみ」が保存済み。実際の接続先は新しい環境で取り直す。

1. `monaka-do/miruplex` のルートで `git status -sb` を確認。新規のクリーンな main からは次の手順でブランチを復元する。既存の変更は上書きしない。

   ```sh
   git fetch origin refs/heads/perf/viewport-p0:refs/remotes/origin/perf/viewport-p0
   git switch perf/viewport-p0
   git rev-parse HEAD origin/perf/viewport-p0
   ```

   2つの SHA が一致することを確認する。既に別の作業が進んでいる場合は差分を調べる。

2. Cloud のセットアップが用意したツールを有効にし、配布ファイルを再生成する。旧ランタイムの target、dist、依存パッケージ、実行プロセスは不要。セットアップがない場合は `.github/workflows/ci.yml` の preview ジョブに従って Rust、WASM ターゲット、Node、Python、Chromium とフォントを準備する。

   ```sh
   if test -f /workspace/.miruplex-tools/activate; then . /workspace/.miruplex-tools/activate; fi
   npm ci
   cargo fetch --locked
   python tools/verify.py build demo word spec work
   python tools/private_demo.py
   python -m zipfile -t target/private-demo.pyz
   ```

3. Cloud ランタイムスキルのプレビュー手順で、現在の環境の `environment_status` に HTTP 3000 と本人用 URL があることを確認する。空きポートを確認し、URL のホスト名だけを `preview_host` に設定する。アプリに独自認証はないため認証済みの Cloud プレビューに限って次を実行する。

   ```sh
   : "${preview_host:?Set the verified portal hostname first}"
   if test -f /run/codex/preview.py; then
     /usr/bin/python3 -IS /run/codex/preview.py start 3000 /usr/bin/python3 target/private-demo.pyz --cloud-host "$preview_host"
   else
     /usr/bin/python3 target/private-demo.pyz --cloud-host "$preview_host"
   fi
   ```

   ランチャーがないときは環境復帰時に起動し直す。HTTP ポート未設定時は `python target/private-demo.pyz` でループバックのみに限定する。
   別シェルで `python tests/private_demo_browser.py` を実行し、Cloud 接続時は非ループバック IP の 3000 番にも正しい Host ヘッダーを付けて `/` と `/word/` の応答を確認する。利用者には実際に発行された URL を案内する。

## 引き継ぐ結果と制約

- [非公開デモ](evidence/private-demo/README.md) は合成資料で両形式の切り替えを確認済み。公開用 target/pages と分離。実資料、個別の環境設定、認証情報は持ち込まない。
- [Word の判定票](evidence/word-candidate/README.md) と [PPTX 性能](evidence/word-candidate/pptx-performance.md) を参照。Word は実資料12件、実機・読み上げ、メモリ予算、配信・復旧と承認が未完了。`python tools/cases.py --check-release word` は公開阻害8件で終了コード1が想定される。
- [ハーネスの運用](docs/agent-workflow.md) と [8件の履歴](evidence/word-candidate/history.json) を参照。手動キューは空。新しい環境の target/work に過去の実行状態は残らない。未解決の反例は tracking/cases.yaml に保持している。

# Word 公開準備 P0・P1

[検証と課題](evidence/word-candidate/README.md)。CT-156〜163はローカル合成試験に合格。実資料、対象端末と実配信の検証・承認が残るため公開は保留。

# 新規プロダクト用の共通ハーネス

[移植の検証結果](evidence/foundation/README.md) と [導入手順](tools/starter/README.md)。コアは tools/harness に分離。新規プロダクト用 ZIP は tools/export_harness.py で生成する。Miruplex の運用は tools/work.py を継続使用。複数反例の指摘は --case で対象を指定し、確認済みの旧指摘は tracking/review-hints.yaml に保存。旧履歴と承認状態を維持した。

# Word 自動起票 CT-157〜161

[実地評価](evidence/word-cycle/README.md)。Word 試作の追加回帰調査は5件承認、ローカルの次候補は0件。合成変異5件を全件検出。試作の出力コードは変更していない。製品単体試験と公開判断を保留し CT-156〜161 の公開阻害を維持した。旧履歴の代替書式の指摘は CT-161 に自動で渡らず、担当へ個別に伝えた。別環境で自動起票する際は tests/word/boundaries.py と台帳履歴を照合する。

# ハーネス P0〜P2 と自動起票の実地検証

[検証記録](evidence/harness/README.md) と [運用手順](docs/agent-workflow.md#自律運用の手順)。Word の追加回帰試験 CT-156 を自動起票から独立レビューまで完了。ローカルの次候補は CT-157。新しい環境では target/work の状態を引き継がないため、既存の試験・記録と照合して重複を避ける。製品の公開阻害6件は維持。Word は verify.py all にも加えた。手動キューは空、進行中の割り当てなし。

# Word 反例のハーネス実地検証

[試作の検証・差し戻し履歴](evidence/word-harness/README.md)。CT-156〜160 は合成資料の両幅で改善。レビューで追加した CT-161 は代替書式を含む対象入力の拒否を確認。6件とも製品への採否・単体試験・公開判断は保留。Word の提出には checks に word を指定。次は Word 保存資料で誤拒否と非表示の網羅性を確認する。以下は過去の記録。

# 反例台帳の分類と作業キュー

[移行時点の集計](evidence/ledger/dashboard.md)・[使い方](tracking/README.md)。最新の集計は `python tools/case_dashboard.py` で生成する。既存160件の全フィールドを保持し、12カテゴリに分類。初期優先度は公開阻害のWord CT-156〜160をP0、残るidentified・specifiedをP1、proved・testedをP2とした。必要な検証が残る58件には公開阻害5件を含む。公開判断は別途必要。

P0の分類検証、P1の検索と公開阻害抽出、P2のキュー連携と集計をレビュー済み。ローカルで関連テスト22件、既存データとの照合、隔離キューでの競合検証を通過。CIのサマリー出力は設定済みでリモート未確認。

# Word 試作の公開前点検

[公開判定とロードマップ](tests/word/roadmap.md)、[事前検証](evidence/word-review/README.md)、[反例台帳](tracking/cases.yaml)。限定・一般とも保留。CT-156〜160 は identified でいずれも未解決、仕様採否・単体試験・製品検証は未完了。合成DOCXの両幅で非表示文字と意味の変化を再現した。次はP0で非表示の直接指定と継承を優先。Word保存資料、実機、候補版のCI・配信・復旧は未確認。試作への修正や公開は行っていない。

# 画像と文字幅の診断、Word の隔離試作

uhd-tail、dense-layout、word-html-spike の3件をレビュー。計測と試作は [再現手順と結果](evidence/next/README.md) を参照。PowerPoint の配布物は同一。Word の通常配布への統合は保留。

# 文書形式・表示領域と描画処理の分離

office-target、resize-demand、pptx-renderer、line-rules、image-stages をレビュー済み。[性能比較、79枚の回帰チェックとP2判断](evidence/office-boundary/README.md)。入力対応はPPTXのみ。新しい表示対象は形式判定と対象検証を追加し、画像需要とは独立して表示領域を監視する。スライドの計測挿入先は新ビルドでは presentation.js。P2のWASM移植は対象3関数が高密度試験で呼ばれず見送り。4K p95 の揺れと高密度での実際の配置処理が残課題。

# 周回別の性能診断と SVG 取り込み　phase-p1

cycle-timing、stage-timing、wasm-overlap、svg-cost をレビュー済み。[比較結果と再現手順](evidence/phase-p1/README.md)。CT-154 は tested、CT-155 は specified。既存判定は維持。SVG の取り込みは検証後にノードを移動する。待機実験は初回と文字ページが遅くなり製品への導入を見送った。共有資料79枚一致。高密度の p95 は比較ごとに増減し、XML 解析は短縮していない。次は2周目の遅延を追跡する。

# 画像なしページの寸法取得と性能測定　viewport-p0

skip-viewport、time-viewport はレビュー済み。CT-152、CT-153 は tested。[検証条件と測定結果](evidence/viewport-p0/README.md)。画像なしでは画像計画用の寸法を読まない。Word の改ページや Excel の可視セル範囲の計算には別途、必要な表示枠情報を渡す。T15 の計測は一時配信コピーで行い、同期取得だけを記録する。配布コードの関数名や呼出形を変えるときは tests/perf.py の挿入位置も確認する。

共有資料79枚の表示結果は e1de377 と一致。性能判定は2回通過し、高密度ページの DOM 反映中央値は短縮した。p95 は2回とも増加した。[追加調査](evidence/viewport-p0/tail.md) では新旧両版で2周目の SVG 解析と V8 の WASM 最適化コンパイルが重なった。今回の変更による増加とは確定していない。既存判定を維持して周回別の内訳を追加することを推奨する。

# Office形式の追加に向けた責務分離　office-p1

[共有資料79枚の回帰、合成資料と検証記録](evidence/office-p1/README.md)。比較元は下記 office-p0。CT-150、CT-151 は tested。変更はローカルで検証し、Word と Excel の表示は未実装。

- office-drawing では DrawingML の線指定と参照を src/drawing.rs に分けた。テーマ全体の読み出し、色の処理や SVG 生成の共通化は残る。グラデーションの比率も共通関数を参照する。
- office-text では web/measurement.ts が文字の計測と一時 DOM を管理する。呼び出し側が SVG の安全性を検証し、書式と段落規則を渡す。新しい配信モジュールをデモのファイル一覧と公開確認にも追加した。
- office-viewport では UI が幅、高さ制約、DPR を提供する。画像の必要解像度の段階が変わった場合に現在のページを再要求する。連続ページやセル範囲の部分描画には別の表示単位が必要。
- office-formal では近傍候補と保持優先度を一般化した。連番を前提とするキャッシュキーと単一の表示位置は引き続き制約となる。次の設計課題は再改ページによる世代更新とワークシートの分割読み込み。

# Office形式の追加に向けた責務分離　office-p0

[検証記録と非表示図形の比較](evidence/office-p0/README.md)。比較元は c2795ec。CT-148 はグループへ降りる前に表示可否を判定する。CT-149 は通常の性能比較と同一版対照の両方で T15 の測定項目を検証する。閾値は維持した。試験は有限例で、制御モデルの証明を新形式へ適用していない。

- パッケージの読み込みとXML検証は src/package.rs に置く。src/opc.rs が主パーツ・コンテンツ型・パーツごとの参照を解決する。リレーションIDは所有パーツ単位で扱い、外部の参照先は取得しない。
- src/session.rs で主パーツの型から読み手を選ぶ。入力と累積展開量を引き継ぐ Package を一度だけ開き、各読み手でルート要素と名前空間を確認する。スライド番号やマスターの可視性はPPTX側に閉じる。
- web/protocol.ts が起動・文書情報・表示・停止の応答を区別する。移行中の公開WASM関数と画面はPPTX専用。新形式にはRustとWorkerの双方に表示対象と結果の組を追加し、返信の照合方法も定義する。Wordの本文位置やExcelのセル範囲をスライド番号に変換しない。
- 次の検討項目はDrawingMLの線・テーマ解決、組版と文字計測、表示範囲の分離。巨大なワークシートは現状のXML全体読み込みに適さない。安全上限を保持した部分読み込みと索引の予算を設計する。DOCX・XLSX本文の閲覧には未対応。

# キュー3件の統合検証　queue-1

japanese-wrap、reflected-links、chart-layout は独立レビューを経て完了。CT-145〜147 は tested。[再現条件と合成試験](evidence/queue/README.md)。単段の日本語ラベルでフォントの実測幅を確認し、段末処理は等幅の句点を従来どおり改行するように再修正。左右の長い凡例の幅を見直した。反射リンクは従来の保護処理を回帰試験で確認し、製品側の変更は不要だった。

今回の19枚では2・3・5・6枚目で原本との画素差が減少。長い URL の途中の改行、最小文字サイズでも収まらない凡例、複数子要素を持つ WordArt の反射は完全な一致を未確認。キューは空の YAML 配列で管理する。以下は過去の作業記録。

# エージェント作業管理と撮影環境の記録

[管理手順](docs/agent-workflow.md) と [未着手一覧](tracking/work.yaml) を参照。capture-env は開発・独立レビュー・差し戻し・再提出・承認まで実行した。撮影後だけのフォント確認を修正し、撮影の前後で一覧を照合する。共有資料9・18枚目の画像誤差は変更前と一致。次は日本語の折り返し。既存の基準画像28件の差は未解決。

# Miruplex ｜ 表示品質と診断　quality-1

CT-137〜144 は tested。[合成資料と検証条件](evidence/quality/README.md)。共有資料19枚は通常8枚、近似11枚、部分表示・失敗なし。10枚目の自由曲線は線幅を保持。14枚目の反転タイルと18枚目の字幅などに差が残る。基準画像との完全一致試験は未通過。以下は前回時点の記録。

# Miruplex ｜ 図形とグラフの再現、部分表示　challenge-1

CT-129〜136 は tested。[合成資料と検証条件](evidence/challenge/README.md)。共有資料は19枚すべて表示でき、10・12枚目の要素省略は0件。残り17枚は同一条件でスライド画像が変更前と一致。3D円の投影と凡例位置などには差が残る。図形が増えても、調整点を含む全パターンでの一致は未確認。

部分表示は未知のプリセット、データ検査済みの ofPieChart を対象とし、必須ファイル欠落や破損、処理上限のエラーを引き続き伝播する。失敗時に前のスライドを残す場合、前の省略情報を保持する。

---

# Miruplex ｜ 縦書きの配置と折り返し vertical-1

CT-127・128 は tested。共有4枚目の積み重ね文字と6枚目の1〜3段の列ごとの文字列がPDFと一致。字形・字間の差と5枚目の横書きの1行差は残る。[比較方法と制限](evidence/vertical/README.md)。承認・解決判定は未実施。

---

# Miruplex ｜ 段組みと図形の輪郭 details-1

CT-122〜126 は tested。7枚の比較資料の2〜7枚目で画素差が減少。横書きの1行差、縦書きの段の境界、フォントの差が残る。[検証と残る差](evidence/details/README.md)。承認・解決判定は未実施。

---

# Miruplex ｜ テンプレートの背景・配色・タイトル template-1

CT-119〜121 は tested。添付資料7枚の背景と文字の視認性を復旧。次はCT-122の高さ不足時の段組みを確認する。[比較条件と残る差](evidence/template/README.md)。承認・解決判定は未実施。

---

# Miruplex ｜ 和欧混在文と画像の継承 text-flow-2

CT-117・118 は tested。共有11枚目の上段5枠の改行を照合し、別部品の同名画像IDを合成資料で検査した。CT-115・116 の実機照合には tools/office_bullets.py で生成した2枚の PowerPoint PDF が必要。[レビュー、試験条件と残る差](evidence/flow2/README.md)。承認・解決判定は未実施。

---

# Miruplex ｜ 英数字の折り返し・縦書き・画像行頭記号 text-flow-1

CT-114〜116 は tested。レビュー時に空白だけの行が生じる条件を追加し修正。次は縦書きと画像行頭記号の PowerPoint 出力との比較、表セルや別部品からの画像の継承を確認する。[検証条件と制限](evidence/flow/README.md)。承認・解決判定は未実施。

---

# Miruplex ｜ 段落・透過・リンク layout-1

CT-111〜113 は tested。CT-74 は透明端の再検証で再開し、同じ判定条件で tested に戻した。内部移動は今回のリンク再現依頼に伴う試験対応。外部通信は禁止を維持。[再現条件・レビュー結果・残る制限](evidence/layout/README.md)。次は英数字の折り返しと縦書きの行頭記号を確認する。承認・解決判定は未実施。

---

# Miruplex ｜ 図形の3D投影 shape-depth-1

CT-108〜110 の3件は tested。既存のグラフ処理は変更せず、図形のカメラと材質を分離し、側面の色・輪郭・正面直交カメラの回転を試験実装した。[比較画像、再現コマンド、対象外](evidence/depth/README.md)。次は同じ合成資料を PowerPoint で描画し、透視投影、光源とベベルの差を確認する。承認・解決判定は未実施。

---

# Miruplex ｜ リポジトリ整理

起動・検証手順は [README](README.md)、初期配布の手順・Phase 3〜5.1 の報告・旧モデルは [過去資料](docs/history/README.md)、反例の証跡は [検証記録](evidence/README.md) を参照。CT-25・28 の検証資料と CT-33・34 の旧提案の参照先を更新した。反例の判定、製品コード、VRT の基準画像は変更していない。

`python tools/verify.py spec`、`python tests/tracking_negative.py`、`python tests/tracking_positive.py` に合格。Markdown 内の相対リンクも点検した。Phase 5 の予算拒否画面は当時の PNG を確認できなかったため、現行の基準画像を参考として案内している。

---

# Miruplex ｜ 画像差分テスト CT-102・103

[CIでの確認方法と基準画像の更新手順](visual/README.md)。描画を変えないリファクタリングでは基準画像を維持し、変更前後の差分ゼロを確認する。実際のPowerPoint資料との精度比較は別途行う。

---

# Miruplex ｜ CT-94〜101 実装試験

[再現手順と結果](evidence/compat/point-styles.md)。8件を実装し試験済み。原本は10枚表示。タイトル位置やページ番号などの差が残る。

## 旧版9de7994の調査記録

CT-99〜101 同じ本番WASMで inspect_slide(2) の warning=true。添付3枚目SVGと比較し、棒12本の数値は一致。先頭と末尾の個別配色、4桁の桁区切り、数値軸目盛りと凡例の表示に差。

### CT-94〜98 原因調査

2026-12-17 本番 9de7994。配信WASM SHA256 17d1960c5eaecb77030c888805c75be89bcbc078f3e4a63481deacc456eaa7e6。poc.zip 内のPPTX（同梱しない）を Node 24 の input_buffer に転送し open_deck 後、inspect_slide(0..9) で1・4・5・6枚目が UnsupportedDrawing。他6枚は成功。spTree の先頭2要素と各オブジェクト1個ずつを残して分離。4枚目は項目軸逆順の解除と数値軸minの削除を両方行うと通過。さらに角丸吹き出しと下矢印を矩形に置換し、折れ線の個別ラベルを外すと全10枚が通過。診断用の変更は修正に採用しない。

---

# Miruplex ｜ 3Dグラフ projection-1

CT-91〜93 の [投影・色境界・分割円の比較記録](evidence/compat/projection.md)。次はサーフェスの陰影、複数の面が交差する場合の前後関係、軸ラベルの衝突を検証する。

---

# Miruplex ｜ グラフと段組み charts-1

CT-87〜90 の [実装試験と比較記録](evidence/compat/chart-columns.md)。グラフの明示設定を維持しつつ自動目盛り、凡例、階層区画、横書きの段送りを変更。次はラベルの重なり、散布図のマーカー、フォント差を確認する。

---

# Miruplex ｜ プリセット図形 presets-1

CT-83〜86 の再現条件と実測値は [比較記録](evidence/compat/presets.md) に記載。次は面取りの色、文字の影、ラベルの改行を確認する。

---

# Miruplex ｜ 描画改善 fidelity-1

基点 6345975。近似線と誤差棒・接続線、色の継承と画像処理、塗り、表、装飾を変更。CT-73〜82 は tested。
[確認方法・数値・残る制約](evidence/compat/fidelity.md)。次は27枚目のSmartArtと35枚目の文字変形、40枚目の階層グラフを確認する。

---

# Miruplex ｜ 図形と背景のグラデーション

基点 dad9c58。CT-70〜72 は tested。[試験手順・画像・制約](evidence/compat/gradients.md)。
Rust の塗り解析と SVG 出力、ブラウザの内部参照検査、合成資料による回帰試験、台帳を更新。
次は PowerPoint の参照画像で放射状・矩形の中心と色の変化を比較する。

---

# Miruplex ｜ Phase 4 合成資料検証完了 ｜ run09

基点 955a3e692cdacbd9c73932fbeea1986aa67f18ef。グラフのタイトル・凡例・値、SmartArtの参照検証・展開図と矢印、画像復号の待機処理を更新。CT-40・41はtested。T04の個別要素版とT12を実行。[範囲と残課題](docs/history/PHASE4.md)と[検査ログ](evidence/phase4-final.txt)。合意により合成資料を使用。PowerPointとの画像比較は未実施。次の開発段階はPhase 4.5の3D棒と円。今回は未着手。

---

# Miruplex ｜ Phase 4 途中 ｜ run08

基点 fc7af787cba9a8235f323d5e9e8b9306fa18a33d。OPEN-008に段階順を記録。charts/axes.rs に数値軸を分離。共通カテゴリの第2軸を試験実装。[範囲・再現・制限](docs/history/PHASE4.md)。[Rust 11件、Node.js 2件、Chromium 4本](evidence/phase4-axes.txt)。CT-39はtested、Lean未実施。次はPowerPoint参照画像の入手と比較、軸とラベルの再現性を検証。Phase 4.5の3D棒と円は未着手。

---

# Miruplex ｜ Phase 4 描画回帰 ｜ run07

基点 fbe14c7544cd4b7518ec29cdbc9997468455579e。src/pptx/render.rs と render/charts.rs に文字継承、複合グラフ配置、散布図の系列別検査、系列色と目盛りを実装。[再現手順・画面・残課題](docs/history/PHASE4.md)と[検査ログ](evidence/phase4-charts.txt)。CT-36〜38はtested。Lean検査の追加は未実施。T11は試験資料の追加のみ。未決の仕様に変更なし。次はPowerPointの参照出力と照合し、軸範囲、凡例とラベル、展開図の欠落を検証する。

---

# Miruplex ｜ Phase 4 途中 ｜ run06

基点 19ec052c2c3e626b29aa972c54f981f64c91f1fe。Rust描画・画像転送・SVG検査・画面切替・撮影試験を追加。[差分の範囲、未完了項目と次の作業](docs/history/PHASE4.md)。[検査ログ](evidence/phase4.txt)。Rust 5件、Node 2件、ブラウザ3スクリプト通過。CT-29の実装試験を追記。仕様変更なし。以降は履歴。

---

# Miruplex ｜ Phase 3

基点 1c4d228039da8cd3bb38fe3431c26c5452799011。[解析範囲・制限・試験手順](docs/history/PHASE3.md)。RustでZIPとXMLの制限、スライド索引と遅延解析を実装。TypeScript Workerと解析画面を接続した。検査ログは evidence/phase3.txt。CT-06 の解析画面の回帰確認を追記。製品の統合取消試験とは区別し状態は変更しない。

次はPhase 4の描画IR、スタイル継承、SVG生成、内容検証。解析結果の確認だけでは表示成功にしない。後続記録は各時点の内容。

---

# v0.8 ｜ Phase 2.1〜2.3

基点 18722c43956c9b509ace8a2b32ccd35f438a8f63。[検証範囲と次の作業](formal/Phase23.md)。Allocations、Protocol、ProtocolTests、統合台帳、比較器と台帳を更新。CT-33〜35を登録。実装コードは未変更。

python tools/check_formal.py で75定理・99実行検査、python tests/compare_protocol.py で比較器の正負例を確認。python tools/check_tracking.py の集計は35件中 identified 10、specified 2、proved 23、resolved 0。旧版の証跡は各時点の記録。

次はPhase 3のZIPとOOXML解析。実装側の差分テスト、任意の需要列の進行性、実体ID付与と実メモリの対応は未完了。過去の検証と混同しない。

---

# Miruplex v0.8 ｜ Phase 2 部分完了

基点 ef6e873139313b9cf5c900ed75ffd620676a970e。formal/ に Safety、Admission、Integrated、Contracts、Ownership、Scheduling、Regression を追加。既存のモデルの順位比較と遷移を整理し、CT-32 の準備枠上書きを修正。製品コードと合意仕様は変更していない。

- python tools/check_formal.py は Lean 4.19.0 の公開定理55本と実行検査79個に成功。全操作列の帰納証明、各IDとの対応と仮定は [formal/Phase2.md](formal/Phase2.md)、公理監査は [evidence/phase2.txt](evidence/phase2.txt)。
- python tools/check.py と python tools/check_tracking.py で台帳を確認。32件中 identified 10件、specified 2件、proved 20件、resolved 0件。proved は台帳の Lean 証明範囲のみ。製品の検証結果は追加していない。
- 残件は共有実体と複数Worker世代の所有関係、全需要合流と世代無効化の網羅性、実装との対応。現状は正規化した入力と所有者別の課金を前提としている。Phase 3 は未着手。後続の記録は作成当時のもの。

---

# Miruplex v0.8 ｜ Phase 1

基点 ae08ef176596699a03440fc9fa58c488d337b1d3。formal/ に現行の抽象モデルと実行例を追加した。製品のコードと合意仕様は変更なし。旧モデルの証明は流用していない。

- ルートで python tools/check_formal.py を実行。Lean 4.19.0 で公開定理13本の公理確認と65個の実行検査に成功。対応表、仮定、未証明範囲は formal/README.md、ログは evidence/phase1.txt。
- python tools/check.py と python tools/check_tracking.py が成功。counterexamples.md と tracking/cases.yaml に CT-31 を追加。31件中 identified 10、specified 2、modeled 19、resolved 0。既存の試験結果を製品合格に変更していない。
- 次は Phase 2。まず単一台帳への統合、要求・予約・世代の権限、初期状態と各遷移の保存を検証。任意の有限列に対する帰納証明と証跡表を用意する。性能と実装試験は別工程。

---

# Miruplex 最小ビルド

基点は kikd/miruplex の 85aa0b309563b00c5d308e30837514c62a250fdc。Phase 0 のビルド経路を追加。仕様と反例の状態は変更していない。

- Rust と Cargo の設定、src/lib.rs で検査専用の関数を提供。
- npm と TypeScript の設定、web/、tools/package.mjs で静的ファイルを生成。ロックファイルは追跡し、生成物と依存ディレクトリは除外。
- README の手順と tests/build.test.mjs で起動確認。tests/build_browser.py は別途 Playwright Python と Chromium がある環境で npm run preview の起動中に実行する。必要に応じて CHROME_BIN で実行ファイルを指定する。
- docs/history/build.txt に実測結果を記録。Lean は docs/history/reference/lean に移動して Lean 4.19.0 で以下を実行した。

```sh
lean -DwarningAsError=true -o Preview.olean Preview.lean
```

旧モデルの再検査のみ。現行 v0.8 の証明、メモリ上限の保証、実文書処理は未着手。次は docs/history/START_HERE.md に沿って formal/ で循環距離・採用不変性と CT-11 を扱う。検査専用関数は公開 API に含めない。

## Alpha 復元版
CT-46〜49 は PR #3 の採番・検証履歴を継承。通常版への移植はPNG変換と取消のみ。比較実験一式は同PRを参照。CT-50〜53 は tracking/cases.yaml と evidence/restore/README.md を参照。ブラウザのフォント実装、色・字形・位置の同一性、RSSは未証明。

CT-54 公開先は demo/README.md を参照。独自ドメインの配信確認は外部サービスを含むため形式証明の対象外。

CT-55 GitHub runnerがHTTP 403の場合はActionsの検証対象ホストを確認し、独自ドメインは別環境でも照合する。

## resave-1
主基準は PowerPoint 再保存版 53 枚と PowerPoint 2019 PDF 52 ページ。非表示の48枚目はPDF比較対象外。元の34枚は回帰用、LibreOffice PDF は参考。私有資料はコミット・公開しない。手順と残存差は evidence/restore/resave.md を参照。CT-56〜59 は実装試験のみ、正式採用・証明・実機性能は未確認。

## compat-1
PowerPoint再保存版48/53、元資料27/34。CT-60〜63は実装試験、CT-64は未対応。静止画像の簡易表示は操作や外部データの再現を含まない。残り33、34、42、43、44は内容を欠いた成功にしない。検証記録は evidence/compat/README.md を参照。

## metafile-1
43・44枚目を簡易表示。EMFとPlaceable WMFの静止画サブセットのみ。OLEは埋め込みプレビューだけを処理する。CT-64〜66は実装試験まで。上限はtrial。未対応は33・34・42。evidence/compat/metafile.md 参照。

## charts-2
PowerPoint再保存版は53/53（非表示48を含む）、旧資料は29/34。旧版の24、25、27、29、30は描画キャッシュが空または欠落。CT-67〜69を実装試験で確認。投影・配色・自動ビン・キャッシュ制限は試行。既存の形式検証は新しい描画アルゴリズムを証明しない。evidence/compat/charts-2.md を参照。

## perf-1
CT-104、PERF-01、T15。比較元と候補の通常ビルドで性能回帰を検査し、処理別計測は別のWASMで実行する。判定は試行値。仕様上の性能保証や実機全体の検証を意味しない。方式・再現条件・検証記録は [PERFORMANCE.md](PERFORMANCE.md) を参照。

CT-103 は [初回CI](https://github.com/monaka-do/miruplex/actions/runs/50057471144) でグラフ画面の操作欄にも再発。出力比較は厳密なまま維持。性能計測を独立したジョブに分け、VRT失敗時にも測定結果を残す。公開には両方の成功が必要。

## perf-2
CT-105。Worker 往復は画面側の単一時計で計測する。別時計間の符号付き推定値は参考用。CIの WASM and Chromium performance で全区間の集計を確認する。端末固有の時間精度についての保証はない。

perf-2 の性能ジョブは264件のブラウザ計測を確認（CT-105 tested）。CT-103の再発に対してラスタライズ条件の固定を試したが差分が増えたため撤回した。再現性の継続確認が必要。

## xml-1

PERF-01。レイアウト・マスター・テーマは文書ごとに各1件、レイアウトとマスターの関連情報も各1件まで保持。解決済みパスで照合し、参照が消えたときは破棄する。self_cell 1.3.0 でXML文字列と借用する解析木の寿命をまとめた。32 KiBまたは区切り文字（`<` と `=`）合計2048個を超えるXML、16 KiBまたは128件を超える関連情報はスライドをまたいで保持しない。外部入力の検証とZIPの累積展開制限は維持。組み込みプリセットはスライド内で4種類まで保持し、サイズ・調整値は毎回評価する。

測定範囲と結果は [PERFORMANCE.md](PERFORMANCE.md) の xml-1 に記録。Rustで参照切替・大きな部品・不正XML・図形調整値を、T15で解析回数を検証する。ブラウザの描画時間とWASM単体の処理時間は区別する。

## demo-memory-1

デモに管理メモリの内訳と手動のアプリ全体計測を追加。[計測範囲と再現手順](demo/README.md)。CT-106 は tested（CI 50208724496）。計測中のページ移動・資料交替で旧応答の反映を防ぐ。製品側のメモリ予算・VRT 基準画像には変更なし。公開後は独自ドメインの分離用ヘッダーと実機の対応状況を確認する。

## demo-cache-1

CT-107。分離を要求する HTML に旧キャッシュの Worker を組み合わせると起動できない。[デモの検証記録](demo/README.md) に HTTP 応答と再現手順を記載。配信時に JS・CSS・WASM へ共通の版を付ける。公開後の CI では Pages ホスト上の実際のリクエスト先と COOP・COEP を照合する。独自ドメインは従来どおり別途実機能を確認する。
