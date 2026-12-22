2026-12-21 までの作業記録。現在の状態は HANDOFF.md を参照

# 共通OOXML新エンジンの作業を再開する

作業ブランチは `feature/ooxml-engine`。`docs/ooxml-handoff` の `e599fc9` から分岐し、Word本文の自動改ページまでの実装と検証資料を収録した。
[開発方針 D1](../../docs/rebuild/engine-freeze.md) は決定済み。`src/ooxml/` を凍結し、3形式の共通解析の開発先を `src/rebuild/` に一本化した。[作業指示](../../docs/codex-tasks-2026-12-21.md) の D2・D3 は追加承認なしで進める。D3 は H3 の手順案を試行し、D2 は F1〜F5 の結果を使って評価する。非公開の[16 MiB 版](../../evidence/file-limit/README.md)と既存デモの配信設定は維持している。

[A2](../../docs/rebuild/a2.md) で CT-248～251 を合成試験済み。厳密14/32、明示互換は Word 2件を追加して16/32。CT-201 の通常拒否を維持。アプリの通常入口に互換規則は適用しない。関係部品等の MCE と実資料12件は未検証。

[A4](../../docs/rebuild/a4.md) で CT-224・225 を合成試験済み。32件の成功数は同じ。未使用宣言の後で Word 3件は空の関係ファイル（CT-228）、1件は外部リンクにより停止。WebP 実体の扱いは未変更。

[A6](../../docs/rebuild/a6.md) は同じ画像9変種を3形式で検査。画像単体と配置を分離し、未検証や破損は停止する。CT-252～256 を登録。合成32件は A4 と同じ。

[A5](../../docs/rebuild/a5.md) で Word 行内、Excel 絶対位置、PPTX 明示矩形に限定して代替枠を追加。CT-257・258。合成32件の先頭は完全14・読み込み拒否で未測定18。全ページの忠実度は未確認。実資料12件は保留。

[E1](../../docs/rebuild/vertical.md#e1) で単一表題の表示判定を部品別に分離。CT-260。複数図形用の slides.rs と deck.rs の親 hidden は別途検討。

[E2](../../docs/rebuild/layers.md#e2) で限定文法の不一致と XSD 必須欠落・型違反を分離。CT-261・262。動的フィールドの描画は未対応。

[E3](../../review/e3.md) CT-263。主要6表511行、424種類。生成表に同名があっても適用済みとは限らない。PPTX の a:r 直下の a:t から移行する案。実装は未着手。

[E4](../../evidence/e4/README.md) CT-264・265。見出し後の本文20行を11行と9行に分割。連鎖全体が用紙を超える場合は新ページから開始。Word 実機は未確認。

[E5](../../docs/rebuild/e5.md) CT-266〜268。基準9件受理、変更54件中21受理、33未対応、不正0。経路差あり。未対応の修正は形式別に後続提案。実資料12件は保留。

[E6](../../evidence/e6/README.md) CT-269〜273。中核の結合幅診断・ゼロ表示を修正。Word の補助部品用の名前空間を XML 層から分離。WASM 10関数と ZIP 3経路の上限を照合。OPC の大小文字照合は対象外。

A1 の[合成32件の基準](../../tests/fixtures/a1/summary.json)は d68b199 の通常読み込みで14件通過、18件停止。指定の合成12件は全件停止。実資料12件は別枠で保留。CT-238〜240 は `python -B tests/rebuild/test_load_summary.py` の対照で停止を再現した。印刷タイトル、字下げ、直接背景の受理・描画は未実装で、修正の検証は未着手。[A3](../../docs/rebuild/a3.md) で同じ入力を再測定し、14件通過、18件停止。3件は jpg の型照合で停止理由が変化。Word の行内 JPEG と PNG を拡張し、CT-241〜247 の合成対照を追加した。画像の表示上限と実資料の保留は維持。

公開計画のインラインリンク検査（links-v1、CT-236・CT-237）は [検査器](../../tests/fixtures/load-plan/links.py) と [回帰試験](../../tests/fixtures/load-plan/test_links.py) を参照。62e5fc0 で正しい見出しを拒否し、ツリー外の合成ファイルを許容した。`python -B tests/rebuild/test_fixture_layout.py` で修正後6試験合格。ローカルはリポジトリ内のファイル、末尾に / を付けたディレクトリ、ATX 見出し、行番号・範囲を検査。HTTP(S) は書式を検査し、到達性は未確認。Markdown 全構文への対応は対象外。

H3・CT-234・CT-235 で検査中の入力変更と検査後の読取不能を失敗から分離した。試行上限と承認条件は維持。検査前後だけの比較で途中の変更すべてを検出できる保証はない。[D3 の運用手順](../../docs/agent-workflow.md#d3-ペア別-worktree-の運用)では、独立した並行作業はペアごとに分離し、親が統合順に反例番号を確定する。A3 の完了判定には A1 の基準と再集計が必要。

Word 自動改ページは[設計と範囲](../../docs/rebuild/release/paginate.md)、[検証記録](../../evidence/paginate/README.md)、[独立審査](../../evidence/paginate/review.md)を参照。実資料12件の検証は引き続き保留中。

以下は各作業時点の記録。過去の再開ブランチや未コミットの記述は当時の状態を示す。

---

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

[CT-221 のフォント検査](../../docs/rebuild/release/checks.md#ci-のフォント識別ct-221) は CI #83 で行別検査にも同じ表記差を確認。初期検査、3形式の行別検査、Wordの改ページ検査でフォント名とPostScript名の照合を共通化した。CI #83の実測値による回帰試験と修正後のCI実行結果は区別する。

T1 で [ハーネスの有限モデル](../../formal/tla/README.md) を追加した。H1 で CT-219 は tested。取消と検査を通算して既定5回で停止する。[再開条件と手順](../../docs/agent-workflow.md#試行上限と再開h1ct-219)を参照。Python との対応は未証明。H4 で CT-220 の要対応中の提出・再検査には毎回 `--override 理由` が必要。上限は H1 と共通。

- [非公開デモ](../../evidence/private-demo/README.md) は合成資料で両形式の切り替えを確認済み。公開用 target/pages と分離。実資料、個別の環境設定、認証情報は持ち込まない。
- [Word の判定票](../../evidence/word-candidate/README.md) と [PPTX 性能](../../evidence/word-candidate/pptx-performance.md) を参照。Word は実資料12件、実機・読み上げ、メモリ予算、配信・復旧と承認が未完了。`python tools/cases.py --check-release word` は公開阻害8件で終了コード1が想定される。
- [ハーネスの運用](../../docs/agent-workflow.md) と [8件の履歴](../../evidence/word-candidate/history.json) を参照。手動キューは空。新しい環境の target/work に過去の実行状態は残らない。未解決の反例は tracking/cases.yaml に保持している。

# Word 公開準備 P0・P1

[検証と課題](../../evidence/word-candidate/README.md)。CT-156〜163はローカル合成試験に合格。実資料、対象端末と実配信の検証・承認が残るため公開は保留。

# 新規プロダクト用の共通ハーネス

[移植の検証結果](../../evidence/foundation/README.md) と [導入手順](../../tools/starter/README.md)。コアは tools/harness に分離。新規プロダクト用 ZIP は tools/export_harness.py で生成する。Miruplex の運用は tools/work.py を継続使用。複数反例の指摘は --case で対象を指定し、確認済みの旧指摘は tracking/review-hints.yaml に保存。旧履歴と承認状態を維持した。

# Word 自動起票 CT-157〜161

[実地評価](../../evidence/word-cycle/README.md)。Word 試作の追加回帰調査は5件承認、ローカルの次候補は0件。合成変異5件を全件検出。試作の出力コードは変更していない。製品単体試験と公開判断を保留し CT-156〜161 の公開阻害を維持した。旧履歴の代替書式の指摘は CT-161 に自動で渡らず、担当へ個別に伝えた。別環境で自動起票する際は tests/word/boundaries.py と台帳履歴を照合する。

# ハーネス P0〜P2 と自動起票の実地検証

[検証記録](../../evidence/harness/README.md) と [運用手順](../../docs/agent-workflow.md#自律運用の手順)。Word の追加回帰試験 CT-156 を自動起票から独立レビューまで完了。ローカルの次候補は CT-157。新しい環境では target/work の状態を引き継がないため、既存の試験・記録と照合して重複を避ける。製品の公開阻害6件は維持。Word は verify.py all にも加えた。手動キューは空、進行中の割り当てなし。

# Word 反例のハーネス実地検証

[試作の検証・差し戻し履歴](../../evidence/word-harness/README.md)。CT-156〜160 は合成資料の両幅で改善。レビューで追加した CT-161 は代替書式を含む対象入力の拒否を確認。6件とも製品への採否・単体試験・公開判断は保留。Word の提出には checks に word を指定。次は Word 保存資料で誤拒否と非表示の網羅性を確認する。以下は過去の記録。

# 反例台帳の分類と作業キュー

[移行時点の集計](../../evidence/ledger/dashboard.md)・[使い方](../../tracking/README.md)。最新の集計は `python tools/case_dashboard.py` で生成する。既存160件の全フィールドを保持し、12カテゴリに分類。初期優先度は公開阻害のWord CT-156〜160をP0、残るidentified・specifiedをP1、proved・testedをP2とした。必要な検証が残る58件には公開阻害5件を含む。公開判断は別途必要。

P0の分類検証、P1の検索と公開阻害抽出、P2のキュー連携と集計をレビュー済み。ローカルで関連テスト22件、既存データとの照合、隔離キューでの競合検証を通過。CIのサマリー出力は設定済みでリモート未確認。

# Word 試作の公開前点検

[公開判定とロードマップ](../../tests/word/roadmap.md)、[事前検証](../../evidence/word-review/README.md)、[反例台帳](../../tracking/cases.yaml)。限定・一般とも保留。CT-156〜160 は identified でいずれも未解決、仕様採否・単体試験・製品検証は未完了。合成DOCXの両幅で非表示文字と意味の変化を再現した。次はP0で非表示の直接指定と継承を優先。Word保存資料、実機、候補版のCI・配信・復旧は未確認。試作への修正や公開は行っていない。

# 画像と文字幅の診断、Word の隔離試作

uhd-tail、dense-layout、word-html-spike の3件をレビュー。計測と試作は [再現手順と結果](../../evidence/next/README.md) を参照。PowerPoint の配布物は同一。Word の通常配布への統合は保留。

# 文書形式・表示領域と描画処理の分離

office-target、resize-demand、pptx-renderer、line-rules、image-stages をレビュー済み。[性能比較、79枚の回帰チェックとP2判断](../../evidence/office-boundary/README.md)。入力対応はPPTXのみ。新しい表示対象は形式判定と対象検証を追加し、画像需要とは独立して表示領域を監視する。スライドの計測挿入先は新ビルドでは presentation.js。P2のWASM移植は対象3関数が高密度試験で呼ばれず見送り。4K p95 の揺れと高密度での実際の配置処理が残課題。

# 周回別の性能診断と SVG 取り込み　phase-p1

cycle-timing、stage-timing、wasm-overlap、svg-cost をレビュー済み。[比較結果と再現手順](../../evidence/phase-p1/README.md)。CT-154 は tested、CT-155 は specified。既存判定は維持。SVG の取り込みは検証後にノードを移動する。待機実験は初回と文字ページが遅くなり製品への導入を見送った。共有資料79枚一致。高密度の p95 は比較ごとに増減し、XML 解析は短縮していない。次は2周目の遅延を追跡する。

# 画像なしページの寸法取得と性能測定　viewport-p0

skip-viewport、time-viewport はレビュー済み。CT-152、CT-153 は tested。[検証条件と測定結果](../../evidence/viewport-p0/README.md)。画像なしでは画像計画用の寸法を読まない。Word の改ページや Excel の可視セル範囲の計算には別途、必要な表示枠情報を渡す。T15 の計測は一時配信コピーで行い、同期取得だけを記録する。配布コードの関数名や呼出形を変えるときは tests/perf.py の挿入位置も確認する。

共有資料79枚の表示結果は e1de377 と一致。性能判定は2回通過し、高密度ページの DOM 反映中央値は短縮した。p95 は2回とも増加した。[追加調査](../../evidence/viewport-p0/tail.md) では新旧両版で2周目の SVG 解析と V8 の WASM 最適化コンパイルが重なった。今回の変更による増加とは確定していない。既存判定を維持して周回別の内訳を追加することを推奨する。

# Office形式の追加に向けた責務分離　office-p1

[共有資料79枚の回帰、合成資料と検証記録](../../evidence/office-p1/README.md)。比較元は下記 office-p0。CT-150、CT-151 は tested。変更はローカルで検証し、Word と Excel の表示は未実装。

- office-drawing では DrawingML の線指定と参照を src/drawing.rs に分けた。テーマ全体の読み出し、色の処理や SVG 生成の共通化は残る。グラデーションの比率も共通関数を参照する。
- office-text では web/measurement.ts が文字の計測と一時 DOM を管理する。呼び出し側が SVG の安全性を検証し、書式と段落規則を渡す。新しい配信モジュールをデモのファイル一覧と公開確認にも追加した。
- office-viewport では UI が幅、高さ制約、DPR を提供する。画像の必要解像度の段階が変わった場合に現在のページを再要求する。連続ページやセル範囲の部分描画には別の表示単位が必要。
- office-formal では近傍候補と保持優先度を一般化した。連番を前提とするキャッシュキーと単一の表示位置は引き続き制約となる。次の設計課題は再改ページによる世代更新とワークシートの分割読み込み。

# Office形式の追加に向けた責務分離　office-p0

[検証記録と非表示図形の比較](../../evidence/office-p0/README.md)。比較元は c2795ec。CT-148 はグループへ降りる前に表示可否を判定する。CT-149 は通常の性能比較と同一版対照の両方で T15 の測定項目を検証する。閾値は維持した。試験は有限例で、制御モデルの証明を新形式へ適用していない。

- パッケージの読み込みとXML検証は src/package.rs に置く。src/opc.rs が主パーツ・コンテンツ型・パーツごとの参照を解決する。リレーションIDは所有パーツ単位で扱い、外部の参照先は取得しない。
- src/session.rs で主パーツの型から読み手を選ぶ。入力と累積展開量を引き継ぐ Package を一度だけ開き、各読み手でルート要素と名前空間を確認する。スライド番号やマスターの可視性はPPTX側に閉じる。
- web/protocol.ts が起動・文書情報・表示・停止の応答を区別する。移行中の公開WASM関数と画面はPPTX専用。新形式にはRustとWorkerの双方に表示対象と結果の組を追加し、返信の照合方法も定義する。Wordの本文位置やExcelのセル範囲をスライド番号に変換しない。
- 次の検討項目はDrawingMLの線・テーマ解決、組版と文字計測、表示範囲の分離。巨大なワークシートは現状のXML全体読み込みに適さない。安全上限を保持した部分読み込みと索引の予算を設計する。DOCX・XLSX本文の閲覧には未対応。

# キュー3件の統合検証　queue-1

japanese-wrap、reflected-links、chart-layout は独立レビューを経て完了。CT-145〜147 は tested。[再現条件と合成試験](../../evidence/queue/README.md)。単段の日本語ラベルでフォントの実測幅を確認し、段末処理は等幅の句点を従来どおり改行するように再修正。左右の長い凡例の幅を見直した。反射リンクは従来の保護処理を回帰試験で確認し、製品側の変更は不要だった。

今回の19枚では2・3・5・6枚目で原本との画素差が減少。長い URL の途中の改行、最小文字サイズでも収まらない凡例、複数子要素を持つ WordArt の反射は完全な一致を未確認。キューは空の YAML 配列で管理する。以下は過去の作業記録。

# エージェント作業管理と撮影環境の記録

[管理手順](../../docs/agent-workflow.md) と [未着手一覧](../../tracking/work.yaml) を参照。capture-env は開発・独立レビュー・差し戻し・再提出・承認まで実行した。撮影後だけのフォント確認を修正し、撮影の前後で一覧を照合する。共有資料9・18枚目の画像誤差は変更前と一致。次は日本語の折り返し。既存の基準画像28件の差は未解決。

# Miruplex ｜ 表示品質と診断　quality-1

CT-137〜144 は tested。[合成資料と検証条件](../../evidence/quality/README.md)。共有資料19枚は通常8枚、近似11枚、部分表示・失敗なし。10枚目の自由曲線は線幅を保持。14枚目の反転タイルと18枚目の字幅などに差が残る。基準画像との完全一致試験は未通過。以下は前回時点の記録。

# Miruplex ｜ 図形とグラフの再現、部分表示　challenge-1

CT-129〜136 は tested。[合成資料と検証条件](../../evidence/challenge/README.md)。共有資料は19枚すべて表示でき、10・12枚目の要素省略は0件。残り17枚は同一条件でスライド画像が変更前と一致。3D円の投影と凡例位置などには差が残る。図形が増えても、調整点を含む全パターンでの一致は未確認。

部分表示は未知のプリセット、データ検査済みの ofPieChart を対象とし、必須ファイル欠落や破損、処理上限のエラーを引き続き伝播する。失敗時に前のスライドを残す場合、前の省略情報を保持する。

---

# Miruplex ｜ 縦書きの配置と折り返し vertical-1

CT-127・128 は tested。共有4枚目の積み重ね文字と6枚目の1〜3段の列ごとの文字列がPDFと一致。字形・字間の差と5枚目の横書きの1行差は残る。[比較方法と制限](../../evidence/vertical/README.md)。承認・解決判定は未実施。

---

# Miruplex ｜ 段組みと図形の輪郭 details-1

CT-122〜126 は tested。7枚の比較資料の2〜7枚目で画素差が減少。横書きの1行差、縦書きの段の境界、フォントの差が残る。[検証と残る差](../../evidence/details/README.md)。承認・解決判定は未実施。

---

# Miruplex ｜ テンプレートの背景・配色・タイトル template-1

CT-119〜121 は tested。添付資料7枚の背景と文字の視認性を復旧。次はCT-122の高さ不足時の段組みを確認する。[比較条件と残る差](../../evidence/template/README.md)。承認・解決判定は未実施。

---

# Miruplex ｜ 和欧混在文と画像の継承 text-flow-2

CT-117・118 は tested。共有11枚目の上段5枠の改行を照合し、別部品の同名画像IDを合成資料で検査した。CT-115・116 の実機照合には tools/office_bullets.py で生成した2枚の PowerPoint PDF が必要。[レビュー、試験条件と残る差](../../evidence/flow2/README.md)。承認・解決判定は未実施。

---

# Miruplex ｜ 英数字の折り返し・縦書き・画像行頭記号 text-flow-1

CT-114〜116 は tested。レビュー時に空白だけの行が生じる条件を追加し修正。次は縦書きと画像行頭記号の PowerPoint 出力との比較、表セルや別部品からの画像の継承を確認する。[検証条件と制限](../../evidence/flow/README.md)。承認・解決判定は未実施。

---

# Miruplex ｜ 段落・透過・リンク layout-1

CT-111〜113 は tested。CT-74 は透明端の再検証で再開し、同じ判定条件で tested に戻した。内部移動は今回のリンク再現依頼に伴う試験対応。外部通信は禁止を維持。[再現条件・レビュー結果・残る制限](../../evidence/layout/README.md)。次は英数字の折り返しと縦書きの行頭記号を確認する。承認・解決判定は未実施。

---

# Miruplex ｜ 図形の3D投影 shape-depth-1

CT-108〜110 の3件は tested。既存のグラフ処理は変更せず、図形のカメラと材質を分離し、側面の色・輪郭・正面直交カメラの回転を試験実装した。[比較画像、再現コマンド、対象外](../../evidence/depth/README.md)。次は同じ合成資料を PowerPoint で描画し、透視投影、光源とベベルの差を確認する。承認・解決判定は未実施。

---

# Miruplex ｜ リポジトリ整理

起動・検証手順は [README](../../README.md)、初期配布の手順・Phase 3〜5.1 の報告・旧モデルは [過去資料](../../docs/history/README.md)、反例の証跡は [検証記録](../../evidence/README.md) を参照。CT-25・28 の検証資料と CT-33・34 の旧提案の参照先を更新した。反例の判定、製品コード、VRT の基準画像は変更していない。

`python tools/verify.py spec`、`python tests/tracking_negative.py`、`python tests/tracking_positive.py` に合格。Markdown 内の相対リンクも点検した。Phase 5 の予算拒否画面は当時の PNG を確認できなかったため、現行の基準画像を参考として案内している。

---

# Miruplex ｜ 画像差分テスト CT-102・103

[CIでの確認方法と基準画像の更新手順](../../visual/README.md)。描画を変えないリファクタリングでは基準画像を維持し、変更前後の差分ゼロを確認する。実際のPowerPoint資料との精度比較は別途行う。

---

# Miruplex ｜ CT-94〜101 実装試験

[再現手順と結果](../../evidence/compat/point-styles.md)。8件を実装し試験済み。原本は10枚表示。タイトル位置やページ番号などの差が残る。

## 旧版9de7994の調査記録

CT-99〜101 同じ本番WASMで inspect_slide(2) の warning=true。添付3枚目SVGと比較し、棒12本の数値は一致。先頭と末尾の個別配色、4桁の桁区切り、数値軸目盛りと凡例の表示に差。

### CT-94〜98 原因調査

2026-12-17 本番 9de7994。配信WASM SHA256 17d1960c5eaecb77030c888805c75be89bcbc078f3e4a63481deacc456eaa7e6。poc.zip 内のPPTX（同梱しない）を Node 24 の input_buffer に転送し open_deck 後、inspect_slide(0..9) で1・4・5・6枚目が UnsupportedDrawing。他6枚は成功。spTree の先頭2要素と各オブジェクト1個ずつを残して分離。4枚目は項目軸逆順の解除と数値軸minの削除を両方行うと通過。さらに角丸吹き出しと下矢印を矩形に置換し、折れ線の個別ラベルを外すと全10枚が通過。診断用の変更は修正に採用しない。

---

# Miruplex ｜ 3Dグラフ projection-1

CT-91〜93 の [投影・色境界・分割円の比較記録](../../evidence/compat/projection.md)。次はサーフェスの陰影、複数の面が交差する場合の前後関係、軸ラベルの衝突を検証する。

---

# Miruplex ｜ グラフと段組み charts-1

CT-87〜90 の [実装試験と比較記録](../../evidence/compat/chart-columns.md)。グラフの明示設定を維持しつつ自動目盛り、凡例、階層区画、横書きの段送りを変更。次はラベルの重なり、散布図のマーカー、フォント差を確認する。

---

# Miruplex ｜ プリセット図形 presets-1

CT-83〜86 の再現条件と実測値は [比較記録](../../evidence/compat/presets.md) に記載。次は面取りの色、文字の影、ラベルの改行を確認する。

---

# Miruplex ｜ 描画改善 fidelity-1

基点 6345975。近似線と誤差棒・接続線、色の継承と画像処理、塗り、表、装飾を変更。CT-73〜82 は tested。
[確認方法・数値・残る制約](../../evidence/compat/fidelity.md)。次は27枚目のSmartArtと35枚目の文字変形、40枚目の階層グラフを確認する。

---

# Miruplex ｜ 図形と背景のグラデーション

基点 dad9c58。CT-70〜72 は tested。[試験手順・画像・制約](../../evidence/compat/gradients.md)。
Rust の塗り解析と SVG 出力、ブラウザの内部参照検査、合成資料による回帰試験、台帳を更新。
次は PowerPoint の参照画像で放射状・矩形の中心と色の変化を比較する。

---

# Miruplex ｜ Phase 4 合成資料検証完了 ｜ run09

基点 955a3e692cdacbd9c73932fbeea1986aa67f18ef。グラフのタイトル・凡例・値、SmartArtの参照検証・展開図と矢印、画像復号の待機処理を更新。CT-40・41はtested。T04の個別要素版とT12を実行。[範囲と残課題](../../docs/history/PHASE4.md)と[検査ログ](../../evidence/phase4-final.txt)。合意により合成資料を使用。PowerPointとの画像比較は未実施。次の開発段階はPhase 4.5の3D棒と円。今回は未着手。

---

# Miruplex ｜ Phase 4 途中 ｜ run08

基点 fc7af787cba9a8235f323d5e9e8b9306fa18a33d。OPEN-008に段階順を記録。charts/axes.rs に数値軸を分離。共通カテゴリの第2軸を試験実装。[範囲・再現・制限](../../docs/history/PHASE4.md)。[Rust 11件、Node.js 2件、Chromium 4本](../../evidence/phase4-axes.txt)。CT-39はtested、Lean未実施。次はPowerPoint参照画像の入手と比較、軸とラベルの再現性を検証。Phase 4.5の3D棒と円は未着手。

---

# Miruplex ｜ Phase 4 描画回帰 ｜ run07

基点 fbe14c7544cd4b7518ec29cdbc9997468455579e。src/pptx/render.rs と render/charts.rs に文字継承、複合グラフ配置、散布図の系列別検査、系列色と目盛りを実装。[再現手順・画面・残課題](../../docs/history/PHASE4.md)と[検査ログ](../../evidence/phase4-charts.txt)。CT-36〜38はtested。Lean検査の追加は未実施。T11は試験資料の追加のみ。未決の仕様に変更なし。次はPowerPointの参照出力と照合し、軸範囲、凡例とラベル、展開図の欠落を検証する。

---

# Miruplex ｜ Phase 4 途中 ｜ run06

基点 19ec052c2c3e626b29aa972c54f981f64c91f1fe。Rust描画・画像転送・SVG検査・画面切替・撮影試験を追加。[差分の範囲、未完了項目と次の作業](../../docs/history/PHASE4.md)。[検査ログ](../../evidence/phase4.txt)。Rust 5件、Node 2件、ブラウザ3スクリプト通過。CT-29の実装試験を追記。仕様変更なし。以降は履歴。

---

# Miruplex ｜ Phase 3

基点 1c4d228039da8cd3bb38fe3431c26c5452799011。[解析範囲・制限・試験手順](../../docs/history/PHASE3.md)。RustでZIPとXMLの制限、スライド索引と遅延解析を実装。TypeScript Workerと解析画面を接続した。検査ログは evidence/phase3.txt。CT-06 の解析画面の回帰確認を追記。製品の統合取消試験とは区別し状態は変更しない。

次はPhase 4の描画IR、スタイル継承、SVG生成、内容検証。解析結果の確認だけでは表示成功にしない。後続記録は各時点の内容。

---

# v0.8 ｜ Phase 2.1〜2.3

基点 18722c43956c9b509ace8a2b32ccd35f438a8f63。[検証範囲と次の作業](../../formal/Phase23.md)。Allocations、Protocol、ProtocolTests、統合台帳、比較器と台帳を更新。CT-33〜35を登録。実装コードは未変更。

python tools/check_formal.py で75定理・99実行検査、python tests/compare_protocol.py で比較器の正負例を確認。python tools/check_tracking.py の集計は35件中 identified 10、specified 2、proved 23、resolved 0。旧版の証跡は各時点の記録。

次はPhase 3のZIPとOOXML解析。実装側の差分テスト、任意の需要列の進行性、実体ID付与と実メモリの対応は未完了。過去の検証と混同しない。

---

# Miruplex v0.8 ｜ Phase 2 部分完了

基点 ef6e873139313b9cf5c900ed75ffd620676a970e。formal/ に Safety、Admission、Integrated、Contracts、Ownership、Scheduling、Regression を追加。既存のモデルの順位比較と遷移を整理し、CT-32 の準備枠上書きを修正。製品コードと合意仕様は変更していない。

- python tools/check_formal.py は Lean 4.19.0 の公開定理55本と実行検査79個に成功。全操作列の帰納証明、各IDとの対応と仮定は [formal/Phase2.md](../../formal/Phase2.md)、公理監査は [evidence/phase2.txt](../../evidence/phase2.txt)。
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
CT-104、PERF-01、T15。比較元と候補の通常ビルドで性能回帰を検査し、処理別計測は別のWASMで実行する。判定は試行値。仕様上の性能保証や実機全体の検証を意味しない。方式・再現条件・検証記録は [PERFORMANCE.md](../../PERFORMANCE.md) を参照。

CT-103 は [初回CI](https://github.com/monaka-do/miruplex/actions/runs/50057471144) でグラフ画面の操作欄にも再発。出力比較は厳密なまま維持。性能計測を独立したジョブに分け、VRT失敗時にも測定結果を残す。公開には両方の成功が必要。

## perf-2
CT-105。Worker 往復は画面側の単一時計で計測する。別時計間の符号付き推定値は参考用。CIの WASM and Chromium performance で全区間の集計を確認する。端末固有の時間精度についての保証はない。

perf-2 の性能ジョブは264件のブラウザ計測を確認（CT-105 tested）。CT-103の再発に対してラスタライズ条件の固定を試したが差分が増えたため撤回した。再現性の継続確認が必要。

## xml-1

PERF-01。レイアウト・マスター・テーマは文書ごとに各1件、レイアウトとマスターの関連情報も各1件まで保持。解決済みパスで照合し、参照が消えたときは破棄する。self_cell 1.3.0 でXML文字列と借用する解析木の寿命をまとめた。32 KiBまたは区切り文字（`<` と `=`）合計2048個を超えるXML、16 KiBまたは128件を超える関連情報はスライドをまたいで保持しない。外部入力の検証とZIPの累積展開制限は維持。組み込みプリセットはスライド内で4種類まで保持し、サイズ・調整値は毎回評価する。

測定範囲と結果は [PERFORMANCE.md](../../PERFORMANCE.md) の xml-1 に記録。Rustで参照切替・大きな部品・不正XML・図形調整値を、T15で解析回数を検証する。ブラウザの描画時間とWASM単体の処理時間は区別する。

## demo-memory-1

デモに管理メモリの内訳と手動のアプリ全体計測を追加。[計測範囲と再現手順](../../demo/README.md)。CT-106 は tested（CI 50208724496）。計測中のページ移動・資料交替で旧応答の反映を防ぐ。製品側のメモリ予算・VRT 基準画像には変更なし。公開後は独自ドメインの分離用ヘッダーと実機の対応状況を確認する。

## demo-cache-1

CT-107。分離を要求する HTML に旧キャッシュの Worker を組み合わせると起動できない。[デモの検証記録](../../demo/README.md) に HTTP 応答と再現手順を記載。配信時に JS・CSS・WASM へ共通の版を付ける。公開後の CI では Pages ホスト上の実際のリクエスト先と COOP・COEP を照合する。独自ドメインは従来どおり別途実機能を確認する。

## OOXML 共通解析の設計レビュー v0.2

資料ブランチ docs/ooxml-handoff で再開する場合は [設計案](../../docs/OOXML-ENGINE-DESIGN.md) と [段階別判定](../../evidence/ooxml-design/README.md) を参照。G1～G3 は設計レビューのみ完了。次は H01 の試験選定の準備。Excel 試験未登録のためエンジン本体の試作・切替は保留。手動キューから完了分を除外済み。設計の検査は python3 tools/verify.py design で行う。

### H01 更新　設計時の保留を解除

[H01 の判定記録](../../evidence/h01/README.md) が設計 v0.2 時点の H01 未達の記述に優先する。Excel 合成試験と Rust OPC、3形式の自動選定と欠落検出、手動割当を独立レビュー済み。次は C01～C04 の限定試作。製品版 Excel の動作・配信は未承認。

### 共通 OOXML 試作の更新

[試作記録と再現手順](../../evidence/ooxml-prototype/README.md) を参照。H01 後の C01～C04、ハーネス改善、試験内の3形式統合は個別に独立レビュー済み。完了キューは同じ場所の tasks.yaml に退避。次は W01・X01・P01 の形式別試作。試験用の二重 DOM 走査、XML 中断、参照先内部の構造検査と実機の性能評価が残る。製品経路への接続・公開は保留。

### 形式別試作の更新

[W01・X01・P01 の結果と再現手順](../../evidence/ooxml-formats/README.md) を参照。ハーネス改善を含む4件の独立レビューを完了し、作業定義は同ディレクトリの tasks.yaml に退避した。次は W02・X02・P02 の限定試作。Word の既定スタイルによる非表示は未解決。画面・ログ・読み上げに試作結果を接続しない。製品切替・配信は未実施。

### 次の割り当て前の改善提案確認

[運用手順](../../docs/agent-workflow.md#作業中の改善提案) と [提案台帳](../../tracking/proposals.json) を参照。親は python3 tools/work.py proposals を確認し、開発者とレビュー担当に proposal_prompt を渡す。報告は「改善提案｜カテゴリ｜案｜効果の根拠｜確認方法」で1行ずつ。カテゴリ別の確認には python3 tools/work.py proposals --category 性能 などを使う。途中の提案は親が即時登録、提出時は根拠と提案行をまとめて渡す。W02・X02・P02 はまだ割り当てていない。

### W02・X02・P02 と改善提案の試験運用

上の未割当の記述は作業前時点。現在は [第2段階の検証と提案評価](../../evidence/ooxml-second/README.md) を参照。4作業の独立レビュー完了、試作40試験合格。完了定義は同ディレクトリの tasks.yaml に保存した。提案9件は実質7案で6案を実装・検証。1案は保留中。次回は python3 tools/work.py proposals で検証ツール単独変更時の自動選定の提案を確認する。次は各形式の第1・第2段階を結合する限定試作。Wordの表・入力欄を含む非表示の検査は残る。製品経路への接続・公開なし。

### 改善提案の期待値と実績

[採点手順](../../docs/agent-workflow.md#改善提案の採点) と [前回の再評価](../../evidence/proposal-scores/README.md) を参照。python3 tools/work.py scores で一覧を表示する。前回の期待値は全件が事後再構成。9件を重複集約した7案のうち6案は実績評価済み。ツール単独変更時の検証選定は引き続き保留。今後は初回判断前に期待値を記録する。

### ハーネス軽量化調査

機能追加は停止中。[管理負荷と所要時間の調査](../../evidence/harness-efficiency/README.md) と [重複の検算](../../docs/HARNESS-EFFICIENCY.md) を参照。承認20件のうち7回は重複候補で、環境同一性は未証明。既存試験と個別の独立レビューを維持する。一括検証案は保留で、機能追加・試験省略・キャッシュ導入は未実施。作業定義と判断は evidence/harness-efficiency/review.json に保存した。

### タスク単位の独立レビューと統合検証

[品質保証の3工程](../../docs/agent-workflow.md#品質保証の3工程) を運用手順に明記。[4件を使った比較](../../evidence/quality-trial/README.md) で統合済みの固定例は合格。通常の提出単位は変更していない。重要な試験名単独の欠落は現行の群判定だけでは検出できない。機能追加の停止と通常の submit・再確認・独立承認は維持する。

### 3形式の統合試作

[W01＋W02、X01＋X02、P01＋P02 の試験運用](../../evidence/ooxml-joint/README.md) は限定合格。3形式とブラウザの4件を個別審査し、統合後1回の必須検証でOOXML 48件が合格。PPTXの未選択分岐の誤拒否を修正し、Wordの累積上限試験を追加した。試作は製品に未接続。次回も個別試験名、実行環境、対象版、成果物を照合する。ハーネスの機能追加と通常運用の変更は保留。

### トークン削減余地の調査

[22作業の比較](../../docs/TOKEN-STUDY.md) と [集計記録](../../evidence/token-study/measure.json) を参照。割当とレビュー依頼の全文を各1回読む仮定で JSON の空白削減は計4,349、中央値177トークン。再読と進捗履歴の効果は未観測の条件別試算。全文を既に読まない場面に加算しない。実消費量は未測定。独立レビューと必須検証を維持し、ハーネスの機能追加は保留。

### ハーネス軽量化と実績の引き継ぎ

[比較結果と制限](../../evidence/lean-harness/README.md) を参照。進捗は `python3 tools/work.py status --brief`、対象詳細は `status --task KEY`、整形全文は `--pretty status`。過去の実装済み・実績採点済み提案は関連時のみ開発・レビューに1件表示する。参考情報のため原典と提案IDを確認する。同一台帳で22作業44通を再生し、通知込みで13.4%減。全検証1回・3分担の独立レビューを維持。総消費は未測定。

### 共通エンジンの任意部品・共有文字列・MCE

[継続試作の評価](../../evidence/next-engine/README.md) を参照。共通・Word・Excel・PPTXの4担当を個別に審査し、統合後1回の全検証に合格。OOXML 61件と共通OPC追加試験。孤児スタイルの誤表示を修正し、共有文字列の選択保持とMCEの二重解析解消を確認。製品は未切替。過去実績は分担別に照合する。親作業の広い対象が提案に引き継がれ、次回模擬で他形式の助言が混ざった。分担別の対象記録は次の改善候補。

### 共通版のブラウザ検証と公開判定

[公開前の判定と証跡](../../evidence/release-next/README.md) と [互換性試験](../../evidence/interop/README.md)、[操作と制限](../../docs/OOXML-PREVIEW.md) を参照。基点は docs/ooxml-handoff の e599fc9。独立検証版の作業に限り承認。製品切替・外部公開・Cloudflare変更は行っていない。検証版を作る場合は python3 tools/verify.py preview を使う。検証版ZIPにはアクセス制御が付かない。

- 50区分、47本とブラウザ関連38本、OOXML78件合格。最初の反例連番エラーとその後の実行中断は再試験で回復した。前回の個別試験名を保ち26出力が一致。3形式の実Workerで2幅74件、共通Wordは2幅22件、他のライブラリ生成資料で3幅21件を確認。Wordの計測は各経路240試行。共通版の通常入力は代替資料。
- CT-164と165は19489ebから修正・試験・旧証跡を引き継いだ。CT-166と167は非表示データの露出10例を再現し、共通版で拒否。CT-168は矩形の文字欠落を限定修正。いずれも製品の解決承認とは別。通常段落のDOCX拒否は [追加候補](../../evidence/interop/compatibility.md) として記録した。
- python3 tools/ooxml/release.py --check-release はWord8件と試作P0が2件で終了1。共通版は過去の添付テンプレートを拒否する。従来Word経路なら部分表示が可能。次は曖昧な継承や非表示を保護したまま複雑な書式に対応し、欠落箇所と理由を通知する。実資料4群12件の評価は本人の指示で保留。実機・支援技術・候補SHAのCI・配信と復旧・限定利用の確認が残る。
- 改善提案は親ID、分担ID、実ファイルで絞る。旧台帳25件を固定した再生で実績通知の一致は2/4から4/4。新規13案は12件実施、1件保留。5件の期待値は事後評価。[照合と採点](../../evidence/release-next/scores.json) を参照。分担名の連結は避ける。

[通常PPTX版の性能比較](../../evidence/release-next/performance/summary.md) は e599fc9 対比で既存の停止基準に該当せず。共通版のPPTXの実運用性能は別の評価が必要。

## Word 移植前の差分調査

[総合判定](../../docs/WORD-ENGINE-AUDIT.md) と [再現・レビュー](../../evidence/word-audit/README.md)。既存の非表示判定は移植せず、共通版の拒否時に自動切替しない方針を推奨。CT-157 の追加反例は合成243通りで既存版が非表示文字を返す19件、可視文字を落とす6件。共通版は同条件で243件一致。別の合成2例で既存版の表示・選択・アクセシビリティにも露出を確認。過去の試験の合格範囲と区別する。

添付1件は既存版で画像とページ番号を省略。共通版は未参照の大文字表示書式から拒否し、表・本文・番号にも後続障壁あり。次は非表示と表示すべき文字の両方を守りながら、実際に参照するスタイルと安全に省略できる書式の境界を定義する。セル内入力欄、番号区切り、未定義スタイルも追加検査の候補。製品・反例の採否と公開判定は据え置き。実資料4群12件は本人の指示で保留。

## 共通 Word の仕様基準による改善

[実装の範囲と仕様](../../docs/WORD-READINESS.md)、[試験結果と公開条件](../../evidence/readiness/README.md)、[分担](../../evidence/readiness/reviews.json) を参照。既存版への自動切替なし。対象は docs/ooxml-handoff の e599fc9 から引き継いだ作業コピー。対象ビルドのZIPは 2b457f41501d58d067030bc846124305b6edacbdb34e8535a876e2466962161d。本人限定デモと認証は変更なし。静的ZIP単体に認証はない。

- 以前の添付は共通版で部分表示に成功。25段落、4行3列、箇条書き2件を原本から検証し、正規化した本文もPDFと一致。画像本体とフッターを省略し位置を通知する。非表示は両区分計486通り一致。段落階層、太字・斜体、改行とタブを追加。実際の多段付番や表スタイルの強調、画像や紙面の完全再現には対応しない。
- 独立レビューで番号の省略時既定値と互換分岐の扱いを差し戻した。後者の追加反例は story_reject_inconsistent_mce_capabilities と tests/ooxml/readiness.py の cross_part。本文だけで画像用名前空間を対応と判断すると両部品の可視性が矛盾し得るため、追加URIを使った条件は拒否する。既存版との一致を正解にしない。
- W5の規定試料を使った共通版の各30回・計240回でp95最大は通常217.5 ms、4,800段落602.3 ms。別の環境や本番の保証ではない。実資料4群各3件は依頼により保留。台帳上の阻害10件、支援技術・実機、候補コミットのCI、配信世代・認証、停止・復旧と限定検証が残る。ローカルの試験結果だけで公開や旧版の置換に進まない。

## 公開阻害10件の独立審査と対策（上の判定を更新）

対象は ten-28f354a1aaf28e558c57。現行の [反例台帳](../../tracking/cases.yaml) と [結果・再現手順](../../evidence/ten/README.md)、[仕様上の根拠](../../docs/OOXML-BLOCKERS.md) を参照。旧Wordの隠し文字継承、旧Wordと共通の番号、共通Excelの列定義を修正した。CT-156〜163、166、167に限定して独立審査・必須検証に合格し resolved に更新。全168件の内訳は identified 16、specified 9、proved 21、tested 112、resolved 10。以前の台帳の該当部分は evidence/ten/previous.yaml に保存。

共通と形式別の公開阻害指定は0件。配信・公開の許可は別で、本人限定の配信内容も変更していない。実資料4群各3件は保留を継続。W1〜W8の残件、正式候補でのCI、実機・支援技術・本番認証・配布と復旧の確認を続ける。対象版変更時は影響する検証を再判定する。前回の実資料の結果はその当時の版のみ。切り出し範囲の記録漏れを検出するため blockers.py の直後に必ず evidence/ten/verify.py で同一版・要求数を照合する。

## 公開条件の追加検証　ten-5ca5deacadb1587dede0

実資料4群12件は保留。本人限定Cloudflareデモ、本番認証、公開経路、リモートブランチに変更なし。[今回の判定](../../evidence/gates/README.md)、[担当別審査と運用](../../evidence/gates/review.md)、[再実行](../../evidence/gates/reproduce.md)、[停止手順](../../docs/OOXML-GATES.md) を参照。

- 先頭の連続する反復行を列見出しとして出力。ページ離脱時にWorker・タイマー・文書を解放。通常版とWord停止版の2セットを分離し、世代不一致を拒否。共用WASMはWord停止中も配布される。通常版ZIP de294cfb6582、停止版ZIP c17ed9b17b7d。全ハッシュは evidence/gates/identity.json。
- 前回の10件は同一候補で260要求を再確認。旧版の判定と履歴は保持。ハーネスでは6件の分担審査と統合審査を実施。既存の撮影が一度タイムアウトしたが、同条件の再実行と統合再検査に合格。W5は2回とも試行値内。W6自動検査は合成データの自己検査のみ。
- W1〜W8全体は未承認。実資料を再開するまでW6を保留し、対象端末の資源予算、スマートフォン実機・支援技術、配布候補の正式CI、実際の認証・更新・停止・復旧、限定運用の指摘を別途判断する。正式配布候補の変更時には対象試験とハッシュを再確認する。

## 共通Word ヘッダー・フッターと画像　ten-cdfc505c5fa8e1f25d2b

[仕様・再現手順・独立審査](../../evidence/word-hf/README.md)、[上下画像の実行画面](../../evidence/word-hf/both.png)、[ハーネス記録](../../evidence/word-hf/status.json) を参照。word-hf の対象は共通版。旧WordとCloudflareの本人限定デモには変更なし。実資料4群12件は保留。配布候補の正式CIと公開判定も未実施。

- ISO/IEC 29500-1:2026 §17.10 に従い、節ごとの先頭・偶数・既定の選択、部品の継承、部品別の画像解決を追加。PNG・一部のJPEGを描画。明示改ページと次ページの節区切りを使用。浮動画像は文中に置く。用紙上の自動割付、回り込み、画像の切り取り再現、本文画像、VML等は残る。
- 旧候補で失敗した同じ合成DOCXを含む6件、両区分・2画面幅の追加76操作、3形式の必須試験を通過。独立レビューで不正属性による部品選択と非表示の縦結合継続セルの画像を修正。提案5件の期待・実績評価を保存。配布ZIPのSHA-256は c3c6aaa324dd1ff7bcac6338cd9694075f9e39746514dc317854d8e0a57e4053。

## 3形式の公開前課題の提出と追試

共通候補 ten-cdfc505c5fa8e1f25d2b に対する[形式別の課題と完了条件](../../docs/OOXML-PUBLICATION-ISSUES.md)と[追試記録](../../evidence/publication-issues/README.md)。Excelの行・列・条件付き書式の非表示指定とPowerPointのスライド枠外情報は、合成入力で画面と選択テキスト等への表示を確認。現行のCT-166・167の合格条件とは別に、対象と処理方針を決めてから対照試験を追加することを推奨。Office本体の表示との比較は未実施。Wordの実資料12件は保留継続。担当別提出と独立レビューは調査に限定。実装・反例台帳・デモ配信の変更なし。改善3案は候補、実績未採点。

## 共通プレビューの公開前対策 prepub

ローカル候補 ten-be7d4efa5ab82dd80555。配布ZIP SHA-256 は ef9994d8ea219b919df6601da709507338b93b9c1d8546868e3e04a5f9a3ce0b。[15項目の進捗](../../evidence/prepub/issues.md)、[ISOの条項と製品判断](../../docs/OOXML-PREPUB.md)、[証跡](../../evidence/prepub/README.md)、[独立承認](../../evidence/prepub/status.json) を参照。

- CT-168〜171 は tested。矩形文字、Excelの書式・ゼロ・日付、PowerPointの枠外と部分交差を確認。Wordは本文の識別と旧画像の解放を強化。未対応や判定困難な書式、境界をまたぐ図形を含む入力の拒否は製品制約。Office原本との一致や公開方針の承認は未確認。
- 案内の検査語衝突と、再提出後の撮影タイムアウトを記録。後者は原因未特定。同一版の再検査で43チェックとブラウザ2工程、既存阻害10件の260要求、追加38入力×2幅、既存版の性能試験を通過。Wordは通常・長文240回、画像240回。改善8案を期待と実績に分けて記録。
- Word実資料4群12件は保留を継続。実機・実音声、ExcelとPowerPointの代表資料と予算、正式候補のCI・認証配信・停止復旧等は残る。3形式とも公開保留。本人限定デモ、既存製品の配信は変更なし。

## 非公開デモのサンプル切り替え（sample-tabs）

- パスワード付き /ooxml/ に Word・Excel・PowerPoint のページ内タブを反映。起動時は Word。合成資料を既存の入力処理で開く。リリース ZIP は変更していない。次回の配信時も demo/private/tabs/README.md の手順で重ねてビルドする。
- 独立審査、必須 build・demo、ローカルと配信先のブラウザ検証、認証・配信資産の照合は完了。記録は evidence/sample-tabs/README.md。一般公開は保留、実資料12件の検証も保留継続。

## 非公開デモの実務サンプルと比較表示

- /ooxml/ の3形式を港町ロースタリーの四半期資料に更新。Word 2ページ、Excel 2シート、PowerPoint 3枚。配信版のエンジンと既存の認証は不変。比較画像は合成資料を LibreOffice で PDF 化した参考用。原本の保存も可能。
- 再生成は demo/private/tabs/README.md に従い reference.py、build.py、check.py の順。配信先で2幅を検査済み。読み込み拒否を再現した3条件と試験記録は evidence/business-samples/README.md。Word実資料12件と一般公開は保留を継続。

## 共通版の実務サンプル修正と配信確認（office-fix、office-ledger）

- 前項で拒否された3件を修正。Wordの直接指定色、Excelの文字列を返す数式の保存値、PowerPointの太字属性を同じファイルで検証。本文画像、表書式、矩形文字、集合縦棒等も改善。条件、XML部品の検査、制限、再現手順は [検証記録](../../evidence/office-fix/README.md) に集約。CT-172〜175 は B01 で tested。原本と変更例は tests/fixtures/office-fix/fixtures.zip に固定。
- 独立審査を経て、既存のパスワード付き /ooxml/ だけを更新。検証候補の ZIP は 82240ab40aa4b524 で始まる SHA-256 の版。配信先で変更例3件、原本の2幅、参考画像、認証拒否を確認した。PowerPointの生成元が出力した負の軸IDは規格外で、正のIDに変更した対照でも内容一致。元資料は変更なし。
- 台帳の追加に伴い tools/word_contract.py は旧版の10例×2幅と共通版の直接指定色の試験を別々に確認する。Wordの実資料12件とMicrosoft Officeでの比較、一般公開は保留。旧版の公開経路は変更なし。

## 共通版の仕様再調査と限定改善（iso-refresh）

- [作業記録](../../evidence/iso-refresh/README.md)・[改善条件](../../docs/OOXML-REFRESH.md)・[独立審査](../../evidence/iso-refresh/review.md)・[実資料の判定手順](../../evidence/iso-refresh/acceptance.md)。従来の確認50件に、W03〜07、X09・26・30、P15・18・21を追加。選定した98件で61件の限定条件に実装と試験があり、残りは部分対応14件と未対応23件。規格全体や実資料の成功率ではない。次回は各形式の *-gaps.md と changes.tsv を併読し、元調査の行番号を現行版に合わせて再確認する。
- ハーネス統合承認済み。内部候補 preview.zip の SHA-256 は fb767b8b63ecb59b31d4f604573d8d885d179b545c96ea2c5a76a760efb080e0。2幅・両区分の専用試験124件と従来業務例52件を tests/ooxml/candidate.py に接続。画面と状態は evidence/iso-refresh/ に保存。作例の計画書、管理表、会議資料は合成資料。既存の非公開デモは前回の版のまま。
- 実資料は4群各3件以上、引き続き保留。既存の corpus.py は旧版用。共通版の正解照合、実機・実際の音声出力、正式候補CIと配信審査、一般公開は未確認。W6-intake.xlsx は空の記録票。記入した票をプロジェクト内に戻さない。

## iso-refresh の非公開デモ反映

上記の内部候補をパスワード付き /ooxml/ に反映済み。[配信記録](../../evidence/iso-private/README.md) と認証・操作・画面の検査結果を保存。既存のサンプルと参考表示を維持し、新しい合成業務例3件も手動選択で確認した。実資料と一般公開の保留は継続。

### CT-176　非公開デモの PPTX 手動切り替え

パスワード付き /ooxml/ で手動選択した PPTX の表示失敗時に、同じサイトの専用ビューアを別タブで開ける。共通版でのタイトル・副題の継承は未解決。[合成した再現資料と試験記録](../../evidence/ppt-compat/README.md) を参照。共通版の表示成功や公開判定には加算しない。

### 共通版の5軸再監査と再発防止

[監査報告](../../evidence/semantics/README.md)・[審査](../../evidence/semantics/review.md)・[台帳と判定基準](../../docs/semantics/protocol.md)・[継続手順](../../docs/agent-workflow.md#共通-ooxml-の意味規則の判定)。semantic-audit は統合42チェックとブラウザ2件を実行し、各段階の独立レビューを完了。旧98条件を残して183件を点検した。Part 1 本文を直接根拠とする意味規則121件の実装は67件、検証は49件。これを全規格に外挿しない。次は CT-176（PPTX）・CT-178（Excel）・CT-177（Word）の修正と、未検証条件の対照追加。ハーネスは現行の不一致を検出するので、修正時は該当する診断を正解照合へ置換する。監査基準だけを更新して通さないこと。実資料12件・一般公開は保留。配信の変更なし。

### 共通版の継承・番地・結合幅の修正

[変更結果と画面](../../evidence/semantic-fix/README.md)・[差し戻しと独立審査](../../evidence/semantic-fix/review.md)・[新しい4条件](../../evidence/semantic-fix/textbox/README.md)。semantic-fix の対象 WASM は be1deff4c58cc033…。CT-176〜178 は両語彙・両幅で試験済み。統合44チェック、ブラウザ5件。採点は登録済み183件のまま Part 1 本文の意味規則121件中、実装71件、検証59件。旧版の拒否検出を独立した値・表示の照合に置き換えた。証跡を再確認するには `python3 tools/harness/semantics.py --claim evidence/semantic-fix/semantics.json P39 W42 X34 X35` を使用する。

利用者提供のPPTXで共通版が表示できたのは表紙のみ。次は CT-179〜182 の透明背景、折り返し、図形の自動調整、既定文字サイズを個別に試験し、組み合わせて再評価する。非表示・タイミング・代替コンテンツの保護は維持する。新規条件を次の監査に追加する場合、同一分母の推移も残す。[集計外の補足対照](../../evidence/semantic-fix/supplement/README.md)を必須試験へ移す際にも再審査が必要。合意・公開判断は別。実資料12件は保留、デモ反映なし。

### 共通エンジンの設計見直し（reset-1〜7）

個別機能を凍結し、[要求から採否までの記録](../../evidence/architecture-review/README.md)と[判定](../../docs/architecture-review/07-decision.md)を追加。実装を読まない設計担当を置き、段階ごとに独立審査した。B のうち値の出所と表示確定の検査境界、形式別の保持方針を設計として限定採用。製品コードは未変更。Rust/WASM の [隔離試作](../../docs/architecture-review/06-experiment.md)は38条件と延べ84,480位置を確認。ZIP・画面・全体予算や実製品の速度は未判定。旧183条件の加点なし。

次は合成表紙の同色指定と継承・非表示・欠落の対照で局所改善 A と分離 B の費用と安全性を検査し、他形式へ展開できるか再審査する。Aで同じ契約をより小さい費用で満たせるならBの展開を止める。CT-179〜182の個別対応は引き続き停止。Word実資料12件・製品移植・配信・一般公開は保留。

### 5層の新規設計案（製品変更前）

利用者の希望を受け、XML・XSD・意味規則と継承・レイアウト・描画を独立実装する[設計と合成試験資料](../../docs/rebuild/README.md)を作成。前回の比較は当時の判断として維持。方式変更・移行は未決。次の候補はこの資料の出典と対照例の独立審査、その後に PPTX の親子を最初の縦断試作にする。現行の個別機能は凍結中。参照検査器で34件の XML・補正付き XSD の期待結果を確認。新実装の実績・独立審査結果はまだない。Word 実資料12件は保留、デモ未変更。

### 再設計前の反例棚卸し（CT-01〜182）

[削除理由・再開条件・確認先](../../tracking/inventory.md)。不採用試作の CT-45、48、155 を現役から削除。179件を維持し、5層に関わる127件と周辺52件に仮分類した。次の新規IDは CT-183。CT-47 の旧実験資料は現作業ツリーで未確認、CT-49 と179〜182 の失敗は維持。旧対象版の状態を新エンジンに転用しない。製品変更なし。

### 新エンジン設計の承認と L1a 着手（rebuild-contracts / rebuild-xml）

[5層の責務と合否条件](../../docs/rebuild/layers.md) は1.2で独立審査を通過。その後 [新規のXML解析クレート](../../src/rebuild/src/xml.rs) を隔離実装し、[独立審査・証跡・再現手順](../../evidence/rebuild/README.md) を記録。ホスト11件、合成34組48部品と追加43件、WASM向けライブラリビルド、既存3形式の必須回帰25チェックが合格。新クレートの検証は sh evidence/rebuild/test.sh も実行する。UTF-8 合成部品限定で、全体予算・取消・ZIP接続・ブラウザ実行は未検証。次は L2 の部品役割・型・構造と MCE を実装審査する。実資料12件・旧版の個別機能・デモ反映は引き続き保留。

## 新エンジン版1.2の続き　rebuild-vertical

[合成の縦断試作](../../docs/rebuild/vertical.md) と [再現手順・判定記録](../../evidence/rebuild-next/README.md) を参照。src/rebuild は独立 Cargo、tools/rebuild と web/rebuild は合成専用。XML から XSD 部分文法・意味・配置・WASM・Viewer へ接続。固定34組で18表示・16停止を確認。一般文書対応、旧版の置換、公開は未承認。実資料12件は引き続き保留。次はテーマ・マスターの継承規則と反証例から審査する。合成判定を製品の反例台帳の解決に転記しない。

## PowerPoint 表題の継承拡張　rebuild-inheritance

独立クレートでマスターとテーマを接続した。[判定条件](../../docs/rebuild/inheritance.md)、[検証記録と再現手順](../../evidence/heritage/README.md)、[独立レビュー](../../evidence/heritage/final-review.md) を参照。再現の入口は `python3 -B tools/rebuild/fixture_layout.py heritage/verify.sh /workspace/scratch/ecma/ECMA-376`。旧版の部品別ゲートは当時の記録。変更分を明記した新しいゲートで照合する。

静的な表題1個、単一ページ、限定した Theme に限る。S・L の type 一致と M までの実効 idx 一致、S の指定省略時に L の色表を使う点は合成試作の仮説。追加ブラウザ70組は44表示・26旧画面維持、前回34組は観測 JSON 不変。次に一般化する際は、多数のプレースホルダーが混在する場合の親候補の特定、競合、色変換とスタイル参照を独立に審査する。実資料12件は保留継続、製品への移行・配信は未実施。

## 新エンジン版の公開計画（計画のみ承認）

[公開までの22作業](../../docs/rebuild/release/README.md)・[形式別の再検査](../../docs/rebuild/release/formats.md)・[技術審査](../../evidence/release-plan/technical.md)・[運用審査](../../evidence/release-plan/release.md)。旧95条件は割当のみ。合成10件は7件が package/limit、3件が package/unsupported。対照3件はSVG候補。Word実資料4群各3件以上の保留を維持し、3形式の限定・一般公開は停止。配信・実装は未変更。

次は依頼後に [R0 作業票](../../docs/rebuild/release/first.yaml) から。未登録。旧95条件の新候補での照合と遅着時の表示・破棄の区別は計画に反映したが、改善案の実績採点は実装・検証後に行う。

## 要素表示率と描画忠実度の独立評価

[公開計画](../../docs/rebuild/release/README.md)・[測定手順と検算](../../docs/rebuild/release/rendering.md)・[独立審査](../../evidence/render-plan/review.md)。情報の完全性、構造、外観の順に改善し、意味と安全は常に必須。正常表示を期待する N、内容が読める D、構造と外観の両方が合格した Q から E=D/N と F=Q/D を別集計。旧95条件・W6保留を維持。今回の11対照は計算例であり新候補の描画品質は未測定。実施依頼後は更新した R0 票で基準を事前固定し、R3から実画面で測る。観察用へ既存の必須条件を移さない。実装・配信は未変更。

## 読み込み成功と厳密・互換解析の計画

[3指標の公開計画](../../docs/rebuild/release/README.md)・[読み込み成功の定義](../../docs/rebuild/release/loading.md)・[独立審査](../../evidence/load-plan/review.md)。読み込み成功率 → 要素表示率 → 描画忠実度の順。文書の構造・参照・保持を全体で照合。全件厳密から開始し、個別審査済みの規則だけで互換再検査。Strict / Transitional は別軸。事前固定した正常期待 T に対し厳密 A と互換のみ B を重複させず (A+B)/T で算出。文書ID別の経路退行も検査。手順の14対照は計算例で、個別の互換規則は未承認。製品実装・実測・配信は未実施。

次は依頼後に [R0 作業票](../../docs/rebuild/release/first.yaml) で両経路と保持・拒否の基準を事前固定。R2で読込、R3から3指標を確認。従来の95条件・Word実資料の保留・限定と一般公開の停止を維持。

## 公開ロードマップの共通工程 R0〜R3 と形式別の事前対照

この節が以前の「R0未着手」を更新する。主作業は docs/ooxml-handoff のローカル変更。試作は合成入力専用。既存の製品経路、非公開デモ、Cloudflare、認証、公開先は変更なし。Word実資料12件のW6はユーザーの再開指示まで保留。W6の自己試験は合成のみ（real=0）。正式なGitHub Actions、実端末・原本、限定・一般公開は未判定。

- **R0**　[基準](../../docs/rebuild/release/baseline.md) と [独立審査](../../evidence/rc0/review.md)。入力と旧試作、原本XSD47件、旧95条件、読込・保持・拒否と表示を固定。初版の正常期待8件・577要素と負の軸IDを持つ拒否期待2件を後続から削らない。早期の縮小3件、Strict と Transitional の6件は別集計。Transitional も厳密経路。個別互換規則の採用0。
- **R1**　[選択規則](../../docs/rebuild/release/checks.md) と [独立審査](../../evidence/rc1/review.md)。新エンジン変更で rebuild と既存3形式の検査を自動選択。空の出力先とWASM生成順の差戻しを修正。43検査、ブラウザ2区分、PNG13件。ローカルでCIの選択を確認。旧183規則のうち95規則の証拠は旧経路の実績。
- **R2**　[読込と停止理由](../../docs/rebuild/release/package.md) と [独立審査](../../evidence/rc2/review.md)。初回は文書内の未生成の結果リンクで停止。修正後45検査合格。早期3件・語彙対照6件の部品全バイト、出所、所有者別の参照が一致。拒否83件と復帰83件、WASM境界22件。初版成功0/8、厳密0、互換0、負の軸IDによる拒否確認0/2。最初の停止はZIP4、OPC3、MCE1、文書構造2。表示0/577、比較外577、忠実度は算出不可。
- **R3**　[試作の範囲](../../docs/rebuild/release/screen.md) と [独立審査](../../evidence/rc3/review.md)。旧経路との二重所有と文書の待ち順を修正。読込確定と表示確定を区別。統合45検査・ブラウザ4区分。ホスト31対照、画面9件、初回・再表示の計時180回、復帰14要求。早期群 N=D=S=V=Q=5、語彙対照は各10。画像と詳細は [画面の記録](../../evidence/rc3/screen.json) と [復帰の記録](../../evidence/rc3/recovery.json)。Linux Chromium 156 の実測は実機や実Officeでの結果を保証しない。
- [反例台帳](../../tracking/cases.yaml) は CT-183〜187 を追加。座標矛盾、図形ID重複、サムネイル識別、異なる表示経路の同時所有、更新時の待ち順。5件とも specified。製品実装や形式証明の合格には転用しない。総数182件、identified 18、specified 13、proved 21、tested 122、resolved 10。退役3件とは区別する。
- **次の作業**　[形式別の開始条件](../../docs/rebuild/release/entry.md) と [独立審査](../../evidence/rc4/review.md)。P1、X1、D1を順に優先し、Uは配布用に分離する。P1とX1は複数の参照を文書全体で照合してから表示位置を選ぶ。D1は本文の構造と可視性、改行を拡張。正常期待の入力を削除しない。P1のマスターだけidxが異なる2ケースの一般化は保留。各形式の実装合格はまだない。

試作の再検査は `python3 -B tools/verify.py rebuild`。R0の旧指紋を要求する歴史検査を新候補に使わない。各工程の実行票は evidence/rc0〜rc4/record.json、担当票は tasks.yaml、独立判定は review.md。作業キューは空に戻し、次の実装は上記の入力・期待表の指紋をテストの変更検知対象に編入してから進める。合成対照と承認済みの条件を混同しない。

### 所要時間の目安

この環境の割当から承認までの経過はR0約8分、R1約24分、R2約20分、R3約12分。R1の正式差戻し1回、R2の生成前リンクでの検査停止1回。R2・R3の先行準備はそれ以前から一部並行しており、経過を人時や総費用には換算できない。共通変更の必須統合1回は直近で約10〜12分。形式別・Uを一括する場合も各担当の個別対照と独立審査を先に行い、統合後の検査と再提出に別枠を確保する。原本や公開経路の利用許可、未決の対応規則、低速端末の照合にかかる時間は未確定。公開日の見積りには使えない。

## 新エンジン　P1・X1・D1 の初回工程

[今回の範囲](../../docs/rebuild/release/pxd.md) ／ [再現記録と画像](../../evidence/pxd/README.md) ／ [独立判定](../../evidence/pxd/review.md) ／ [実行票](../../evidence/pxd/record.json)。ハーネス rebuild-pxd-one。3形式の担当と審査を分離し、指摘を反映後に個別再審・統合前再審。統合必須試験は1回で45検査、ブラウザ4区分を通過。変更対象23ファイルは [指紋一覧](../../evidence/pxd/version.sha256) に固定。キューは元の空状態に戻した。デプロイ、コミット、プッシュはこの工程に含めない。

- 共通 ZIP・OPC・XML・MCE、全体の関係・参照・出所と形式別の構造検査を組み合わせ、読込確定後の配置停止を区別した。試験用 `reader.openSection` は R3 の `open` と別に選ぶ。自動フォールバックや公開ページへの接続はない。
- 事前対照140件は成功期待84件を読込、拒否40、未対応14、保留2。P1は表題と副題の64図形、X1は単一ビューの数値70セル、D1は段落・セル46要素で D=S=V=Q=N。空段落2件は構造のみ。追加17件13要素は合算せず、合計276要求の画面と応答を確認。既存版の意味監査95/183は別の母数。一般の互換性や公開判定に転用しない。
- **公開保留**　[初版10件の新経路での測定](../../evidence/pxd/initial.json) は正常期待0/8。PNG を含む2件で ZIP、管理用部品等を含む6件で OPC の許容範囲を超えた。軸 ID 不正の2件は期待理由に未到達。CT-176の元入力、マスターだけ idx が異なる対照2件、静的継承順の一般化、実資料12件は保留。画面幅と書体に基づく保守的停止があり、正常文書でも表示できない場合がある。
- CT-188〜197 は試作で対策し specified。配信用候補の解決数には未加算。改善提案は期待→実績で表を含む3段トグル87→94、重複ビュー等85→88、色表3×3が87→88。費用は推定。画面測定の失敗要約64は候補のまま。実績未採点。
- 再現は `python3 -B tools/verify.py rebuild`、続いて `python3 -B evidence/pxd/initial.py`。次は管理用部品の保持と隔離、画像を含む ZIP の試験を共通で先行し、初版を再測定する。次の形式別工程は [P2 の本文・表・画像、X2 の保存値と書式、D2 の番号・書式と表](../../docs/rebuild/release/formats.md)。改ページとヘッダー・フッターは D3。引き続き申告のない実資料は使わない。

## P1・X1・D1 の非公開デモ反映

ユーザー指定により、同じパスワードを維持して [新エンジンの確認画面](https://miruplex-private.kikd.dev/ooxml/next/) を追加した。従来の /ooxml/ からも遷移できる。前節の配信保留のうち本人用デモのみ更新。[配信記録](../../evidence/pxd-private/README.md) に資産指紋と認証・操作の試験、前版の記録を保存。一般公開、実資料12件の検証は引き続き保留。

## 新エンジンで合成初版を再試験 ｜ rebuild-rich

- 現作業ツリーは docs/ooxml-handoff、基点 e599fc9。未コミット。新しい処理と試験は [対象と結果](../../docs/rebuild/release/rich.md)、[再現・実測画面](../../evidence/rich/README.md)、[最終審査](../../evidence/rich/review.md)、[作業記録](../../evidence/rich/record.json) を参照。前記 P1・X1・D1 の本人限定デモはそのまま。新しい WASM 649447684dfa9193 は検査用で配信していない。
- 原本は [R0](../../evidence/rc0/truth.md) 固定の10件。成功期待6/8、期待拒否2/2を正しく停止、要素439/577。別IDのWord2件138/138は分離し、原本の不足を埋めない。初版の読込と表示の未達、実機ベースの忠実度、実資料12件の保留を維持する。必須検査45件が通り、既存の画面285枚は前回と同じ。CT-198〜209は試作対処と公開候補への反映を区別する。
- 次は [Wordの描画ID衝突規則案](../../evidence/rich/word-id-policy.md) の [独立審査上の保留条件](../../evidence/rich/policy-review.md) を解消する。ID参照の不在、重複に特化した診断、同一予算での再検査を証明するまでは適用しない。PowerPoint は会議資料の a:bodyPr の余白、Excel は未保存値のセル別表示と折返しが残る。各段階を別担当が審査し、必須検査は統合後1回。

## 自前エンジンの重点4課題 ｜ rebuild-advance

- docs/ooxml-handoff、基点 e599fc9。未コミット。[4段階の範囲](../../docs/rebuild/release/advance.md)、[記録と提案](../../evidence/advance/README.md)、[独立審査](../../evidence/advance/review.md)、[完了票](../../evidence/advance/record.json)。基準環境で修正後の統合検証15区分・45チェック合格。CT-214は異環境の差分を出さず候補の検証を維持。実CIは未実施。
- 事前固定した13対照は6→13、34出現の構造・外観一致数は2→19。初版10件の厳密表示439/577を維持し、描画番号重複のWord2件は試験専用の明示互換で別に138/138。既存の台帳183件とは別集計。Word試験互換は製品に接続していない。配信環境は未変更、実資料12件は保留。
- 次の重点はCT-213。本文とセルの左右余白を区別し、左右15段落の4px位置差と3段落の横圧縮を原文の字下げ・改行に照らして再審査する。保留提案3件は次期対象と照合。検証範囲を変える場合は先に比較基準を固定する。

## レポートのOffice原本を使用した追加試験

- [検査内容・再現条件](../../evidence/advance-office/README.md)。前回の結果からWord 2ページ、Excel 3シート、PowerPoint 4枚を作成した。原本3件は evidence/advance-office/files に保存。前回の承認済みCLIとWASMで9画面・607要素の表示を確認。新規の原本は既存の13対照・初版10件とは別の追加試験として扱う。
- CT-213がWordの左揃え本文34段落全てで再現。期待83.13 px、実測87.13 px。修正時はこの原本も使用し、[記録](../../evidence/advance-office/summary.json) と別に新ビルドを測定する。実資料12件は引き続き保留。配信変更なし。

## Word 本文の位置と折り返し ｜ rebuild-wordflow

- docs/ooxml-handoff、基点 e599fc9。作業ツリーで修正、未コミット・未配信。[実装範囲](../../docs/rebuild/release/wordflow.md)、[実測](../../evidence/wordflow/README.md)、[最終審査](../../evidence/wordflow/review.md)。実資料12件は保留を継続する。
- CT-213、CT-215、CT-216。試験用Readerで、計画書とレポートの本文位置差49件と、計画書・四半期の別採番資料での横圧縮11件を解消。計画書のQは1→16/16。3形式の限定34項目は19→34、従来の厳密表示は439/577。全体の適合や製品の解消判定は別扱い。
- 前回の3形式レポートは同一バイト列で必須試験に追加。[追加報告書](../../tests/fixtures/wordflow/report/Miruplex-Wordflow.docx)も生成し新Readerで表示した。今後は自動改ページ、長い語、縦方向の収容、表の自動行高を別途設計。次回基準採取では和文実字形のフォント記録も検討する。

## Word 折り返し修正版の非公開デモ更新

本人用の[計画書](https://miruplex-private.kikd.dev/ooxml/next/#word)と[検証レポート](https://miruplex-private.kikd.dev/ooxml/next/#report)に上記の検証済みビルドを反映。[配信と認証・操作の記録](../../evidence/wordflow-private/README.md)。既存URL・パスワードを維持。一般公開・実資料12件は保留、Gitは未コミット。

## Word 本文の自動改ページ ｜ rebuild-paginate

- docs/ooxml-handoff の未コミット作業。[設計と範囲](../../docs/rebuild/release/paginate.md)、[検証記録](../../evidence/paginate/README.md)、[独立審査](../../evidence/paginate/review.md)。ハーネス統合承認。前回のCloudflare非公開版は未更新。新しい版はローカルでのみ検証した。
- 1節のリッチ Word で自動改ページ。今回の原本と7変異、計24ページを照合。先頭の連鎖を修正してCT-217・218を記録。紙面高を超す表の分割、複数節、空段落の境界が残る。実資料12件と公開は引き続き保留。
- [37行の段落を含む3ページの入力](../../tests/fixtures/paginate/Miruplex-Pagination.docx)、[明示改ページを含まない今回の報告書](../../tests/fixtures/paginate/report/Miruplex-Pagination-Report.docx)も次の検証に利用できる。プレビューでは論理番号と区間内の断片番号を合わせて1枚ずつ表示する。ページ総数は全区間の長さを確認してから示す。

## 新エンジンの非公開デモの容量拡張

`feature/ooxml-engine` で [本人用デモ](https://miruplex-private.kikd.dev/ooxml/next/) の DOCX・XLSX・PPTX を 16 MiB までに変更。前節の Word 自動改ページも同時に反映。[試験・制限と配信記録](../../evidence/file-limit/README.md)を参照。実資料12件は保留。従来版・パスワード・一般公開範囲は変更なし。

## ハーネスの変更（2026-12-21 指示書）

H2・CT-222 は[変更範囲の検査](../../docs/agent-workflow.md#提出時の変更範囲h2ct-222)を追加。固定コピーは方式案まで。変更されたPython自体の実行を隔離する保証はない。

H5・CT-223 の[返信手順](../../docs/agent-workflow.md#返信の受け渡しh5ct-223)では、親が UTF-8 のファイルまたは標準入力を指定する。位置引数は互換用。返信をシェルに貼り付けない。

H6・CT-274〜276 は[待機理由と反例登録の中断対応](../../docs/agent-workflow.md)を追加。`cycle` の `reasons` で担当・ファイル・反例の競合と候補なしを確認する。`changes --finding` 中断時は `python tools/work.py doctor` で診断し、登録を取り消すときだけ `--fix` を付ける。競合時は自動修復しない。合成環境で強制終了と再登録を確認。予定が記録される前の旧版の不整合や電源断は検証対象外。

A0（対象 `7211301`）の[読み手の契約](../../docs/rebuild/layers.md#a0-読み手が判断する順序)と[合成対照](../../docs/rebuild/release/loading.md#合成入力による対照と引き継ぎ)を参照。CT-224〜233 は identified。受け付け緩和、上限変更、互換規則、D6 の採否は未決。A1 は未使用 Default と実際の部品拒否を分け、A2 は MCE と破損救済を分ける。

V1・CT-277 は[撮影記録の書式](../../evidence/README.md)と[書き込み元一覧](../../evidence/writers.md)を参照。再生成可能な撮影結果は target/ と CI Artifacts に置く。既存記録の一括削除・画像基準の変更は行わない。

V2・CT-278 は[提出時の検査](../../docs/agent-workflow.md)を参照。割当後の新規・変更ファイルの全量に暫定上限 5,000,000 バイトを適用し、重複 PNG を拒否する。例外は保護された [設定](../../tools/evidence_policy.json) にパス・blob・理由を指定。許可リストは空で開始する。

V3・CT-279 の[固定入力と読取元](../../tests/fixtures/README.md)を参照。D1 の試験用パス1か所は本人許可と独立レビューを経て変更し、再凍結した。
