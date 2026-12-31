# Miruplex の作業を再開する

## 作業ブランチと HEAD

H8 の確認時点は `feature/ooxml-engine` の `5d8d1e0`。再開時は現在のチェックアウトで `git status --short --branch` と `git rev-parse HEAD` を実行する。新エンジンの開発先は3形式とも `src/rebuild/`。

### 現在の利用形態

利用者決定 LV-01。主開発対象は **LocalView**。取得権限のある元ファイルを、保存場所を問わずブラウザ内で解析し、表示まで完結する。[基本ポリシー案 v0.5（正式承認候補）](docs/rebuild/policy-v0.5.md) の個別条項・既存試験の移行・製品経路の採用は未承認。

## 再開手順

[A29 の診断](docs/rebuild/a29.md)はホスト版 office のビルド後に `python tools/rebuild/diagnose.py --fixtures --compatible` で再測定。通常の読み込み成功・完全表示は別に判定する。 A29監査後は findings と coverage も確認。[A28-16](docs/rebuild/a28.md)で6875b104は明示互換で35図形を解析し全6枚を表示。完全表示2/4。8042790fとaf4dfc3aはOPCと画像予算の課題が残る。A19は厳密3件、明示互換5件。公開保留。

[A23 の PowerPoint 再現改善](docs/rebuild/a23.md) は依頼者指定の未編集スマホ版 PDF で4枚64項目を照合。フォント差のみ参考。回転なしのプリセット図形のぼかし付き外影を修正。[A27](docs/rebuild/a23.md) は矢印の論理終点と描画軸端を分け、4方向の先端と短線を検査。現在は [A28](docs/rebuild/a28.md) の PowerPoint 完全表示を優先。CT-341 の棒・ドーナツは2軸対照で描画。CT-342 で末尾軸と別枚の PNG に対応。原本は1/4。A28-5 で表題を通過。A28-6 で静的図形を通過。A28-7 で表題を通過。A28-8 は部品21 +1467 の角丸長方形を通過し +2476 の重複した段落設定で停止。現行位置は H21-1 で照合。A28-9 は同一の重複設定を明示互換で補正し、部品21 +2533 の異書式ランで停止。A28-10 で異書式を表示。A28-11 で部品21 +8429 の明示スライド番号を通過し、部品29 +1217 の表で停止。表、箇条書き、画像予算も残る。Excel は [A26](docs/codex-tasks-2026-12-21.md#a26) で Excel の配色・文字・凡例を照合し、A20 を再判定する。

`5d8d1e0` で確認した手順。再開時の [CI 設定](.github/workflows/ci.yml)、[検証器](tools/verify.py)、[新エンジンの検査](tools/rebuild/check_candidate.py) を参照し、Linux でリポジトリのルートから実行する。

1. Node.js 22、npm、Python 3.12 の仮想環境、rustup と [Rust 1.85.1・WASM ターゲット](rust-toolchain.toml) を用意する。初回は [README の検証手順](README.md#検証する) に従って rustfmt、Clippy、Python 依存、Playwright と日本語フォントを準備し、`npm ci` で依存を揃える。
2. まず `python tools/verify.py spec` で仕様・反例台帳を検査する。ハーネスを変更する場合は `python tools/verify.py work` も実行する。
3. 共通エンジンは `python tools/verify.py rebuild` でビルド・検証する。事前に `src/rebuild/Cargo.lock` の依存をキャッシュし、[固定 XSD](docs/rebuild/xsd-sha256.json) の親ディレクトリを `MIRUPLEX_XSD_ROOT` に指定する。ローカルの [Chromium 試験](tests/rebuild/candidate_browser.py) は 156.0.8078.79 を要求する。CI では 138.0.7204.23 を使う。

## 進行中・保留中の作業

- 再開時に[指示書の優先順](docs/codex-tasks-2026-12-21.md#優先順)と [Git の Task-Done](AGENTS.md#完了判定) を照合し、前提未達・判断待ちを除く。[作業一覧](tracking/work.yaml) は一時的な割り当て用。完了の判定には使わない。
- `5d8d1e0` 時点では [Excel のグラフ](docs/rebuild/a17-2.md)、[ノート](docs/rebuild/a18-1.md)、[背景・文字装飾](docs/rebuild/a18-3.md) まで統合済み。[ロードマップ](docs/office-variations/roadmap.md)の [A18-4](docs/rebuild/a18-4.md) は CT-318 の単独長方形を対象とする。グループとプレースホルダーの回転は未検証。[A19](docs/rebuild/a19.md) は読込2/12で保留。CT-319 は未解決。A20 は提案段階で、実資料12件は保留を継続する。
- 新エンジンの合成12件の読み込みは `python tools/rebuild/load_summary.py tests/fixtures/office-testset` で再測定する。互換解析は `--compatible` を付ける。[ISO・Office の固定評価](docs/office-variations/a13.md)と読み込み件数は別に記録する。

- [Word の実資料試験](tests/word/corpus.md) は利用許諾のある4群12件と正解の照合が必要で、利用者の指示により保留中。D7（実資料の手元測定）は判断待ちのため着手しない。[新エンジンの公開判定](docs/rebuild/release/README.md) には配布版や実機などの検証も残る。
- [反例台帳](tracking/cases.yaml) の CT-103 は操作欄の描画差による誤検出。CI は基準画像との比較を一時停止し、撮影を継続している。

## 守るべき制約

`5d8d1e0` で確認。再開時の [開発規則](AGENTS.md)、[D1](docs/rebuild/engine-freeze.md)、[H7 の試験分類と承認手順](docs/agent-workflow.md#h7-試験の4分類と現状記録の自律更新) を適用する。個別の承認は対象の依頼に限る。

- 共通 OOXML エンジンの変更先は `src/rebuild/`。凍結した `src/ooxml/` の編集、凍結基準の自己更新、旧版への自動切替は禁止。
- 合成資料だけで検証する。実資料や認証情報を持ち込まない。文書由来の外部通信、任意スクリプト実行、未検証 SVG の公開は禁止。
- 新エンジンの公開は保留。試験用サイトは配布しない。作業ブランチの CI は検証のみ。push と CI 結果の確認はそれぞれ依頼があるときに行う。
- [固定入力](tests/fixtures/README.md) は `tests/fixtures/`、再生成できる生出力は `target/` と CI Artifacts に置く。[検証記録](evidence/README.md) の追加は [暫定上限](tools/evidence_policy.json) と PNG 重複検査の対象。

## 詳しい記録

`5d8d1e0` で参照先を確認。[2026-12-21 までの引き継ぎ全文](docs/history/handoff-2026.md)、[反例一覧](counterexamples.md)、[反例台帳](tracking/cases.yaml)、[検証記録の総合案内](evidence/README.md)。以下の記録は各検証時点のもので、現在の運用は上記を参照。

**共通解析と仕様**　[ooxml-design](evidence/ooxml-design/README.md)、[ooxml-formats](evidence/ooxml-formats/README.md)、[ooxml-joint](evidence/ooxml-joint/README.md)、[ooxml-prototype](evidence/ooxml-prototype/README.md)、[ooxml-second](evidence/ooxml-second/README.md)、[iso-refresh](evidence/iso-refresh/README.md)、[foundation](evidence/foundation/README.md)、[heritage](evidence/heritage/README.md)、[rebuild](evidence/rebuild/README.md)、[rebuild-next](evidence/rebuild-next/README.md)、[semantic-fix](evidence/semantic-fix/README.md)、[semantic-fix/supplement](evidence/semantic-fix/supplement/README.md)、[semantic-fix/textbox](evidence/semantic-fix/textbox/README.md)、[semantics](evidence/semantics/README.md)、[vertical](evidence/vertical/README.md)

**読み込みと表示**　[advance](evidence/advance/README.md)、[advance-office](evidence/advance-office/README.md)、[business-samples](evidence/business-samples/README.md)、[compat](evidence/compat/README.md)、[depth](evidence/depth/README.md)、[details](evidence/details/README.md)、[e4](evidence/e4/README.md)、[e6](evidence/e6/README.md)、[layout](evidence/layout/README.md)、[office-boundary](evidence/office-boundary/README.md)、[office-fix](evidence/office-fix/README.md)、[office-p0](evidence/office-p0/README.md)、[office-p1](evidence/office-p1/README.md)、[paginate](evidence/paginate/README.md)、[phase-p1](evidence/phase-p1/README.md)、[ppt-compat](evidence/ppt-compat/README.md)、[pxd](evidence/pxd/README.md)、[rich](evidence/rich/README.md)、[template](evidence/template/README.md)、[viewport-p0](evidence/viewport-p0/README.md)

**Word**　[word-audit](evidence/word-audit/README.md)、[word-candidate](evidence/word-candidate/README.md)、[word-controls](evidence/word-controls/README.md)、[word-cycle](evidence/word-cycle/README.md)、[word-harness](evidence/word-harness/README.md)、[word-hf](evidence/word-hf/README.md)、[word-review](evidence/word-review/README.md)、[wordflow](evidence/wordflow/README.md)

**開発と検証**　[architecture-review](evidence/architecture-review/README.md)、[challenge](evidence/challenge/README.md)、[flow](evidence/flow/README.md)、[flow2](evidence/flow2/README.md)、[gates](evidence/gates/README.md)、[h01](evidence/h01/README.md)、[harness](evidence/harness/README.md)、[harness-efficiency](evidence/harness-efficiency/README.md)、[interop](evidence/interop/README.md)、[lean-harness](evidence/lean-harness/README.md)、[next](evidence/next/README.md)、[next-engine](evidence/next-engine/README.md)、[proposal-scores](evidence/proposal-scores/README.md)、[quality](evidence/quality/README.md)、[quality-trial](evidence/quality-trial/README.md)、[queue](evidence/queue/README.md)、[restore](evidence/restore/README.md)、[ten](evidence/ten/README.md)

**公開判定とデモ**　[file-limit](evidence/file-limit/README.md)、[iso-private](evidence/iso-private/README.md)、[prepub](evidence/prepub/README.md)、[private-demo](evidence/private-demo/README.md)、[publication-issues](evidence/publication-issues/README.md)、[pxd-private](evidence/pxd-private/README.md)、[readiness](evidence/readiness/README.md)、[release-next](evidence/release-next/README.md)、[sample-tabs](evidence/sample-tabs/README.md)、[wordflow-private](evidence/wordflow-private/README.md)

### A16-1 の引き継ぎ

[CT-320 と次の停止](docs/rebuild/a16.md) を参照。明示互換のみで未参照のマスター宣言を除外。厳密・互換とも 2/12。次の共通停止はノートマスターの p:notesStyle が2件。A19 は保留。実機互換の証明や実資料の検証は未実施。

### A21 の引き継ぎ

[CT-321](docs/rebuild/a19.md) で合計件数による判定を廃止し、元から開けた原本の成功を両モードで個別に検査する。[PPTX の停止履歴](docs/rebuild/a21.md) を参照。実機忠実度と公開の画面確認は保留。
CT-322 は明示互換のホストで 6cb576b8 の4枚を確認。A19 は hold-new-screen。通常入口の厳密解析と公開保留を維持する。

CT-323 は [A23の製品ブラウザ検証](docs/rebuild/a23.md)。スマホ版PDFの参照と修復案内なしを確認。公開は別判定。
CT-324・325 は文字折り返しと吹き出しの安全域。実機の改行位置・輪郭は未確認。
CT-326・327 は表示時の改行と破線の上限検査。大量描画は行わず境界で検査する。
CT-328 は非公開デモの互換表示時の終端。A23 のスマホ版PDF照合とは別に終端の回帰を維持。
CT-329・330 は a0884c7 の CI 失敗に対応。TLC 7設定、A18-4 2ブラウザで合格。CI と同一版での確認は保留。

### A22 の引き継ぎ

[CT-331](docs/rebuild/a22.md) を参照。A20 と組み合わせた原本は図表付きシートの寸法で停止。

### A20 の引き継ぎ

[CT-319 と CT-332](docs/rebuild/a20.md) を参照。[A24](docs/rebuild/a24.md) 統合で原本の2シートを表示。[A25](docs/rebuild/a25.md) で重なり順を Excel 印刷と照合し第2軸を修正。配色など外観全体の判定は保留。

A28-28 再開時は[画像と動的予約の検証](docs/rebuild/a2828.md)を参照。CT-365 の縮小境界と CT-366 の色差・適応符号化の非干渉は一般には未証明。Reader の動的予約は試験版でのみ照合済み。製品は両原本の原寸拒否を維持し、完全表示2/4。製品採用判断と統合試験は未完了。

### A28　PNG背景の途中経過

[3成果の順序](docs/rebuild/a28.md)の先頭。CT-367の合成背景を確認。[前景の停止と原寸の未決条件](docs/rebuild/a28-background.md)が残り、原本は2/4・10/17枚を維持。

[成果①の再開](docs/rebuild/a28-stream.md)で単独PNG背景と派生前景4枚を個別確認。CT-368〜370。未編集8042790fは前景付きのため部品33で拒否を維持。被覆後は1・4枚目とも32,768区間を超える。A28は未完了。

[A28の5方式比較](docs/rebuild/a28-compare.md)でSVG imageを第一候補に選定。CT-371の加工前後の差とCT-370の製品拒否は残る。製品経路・上限・完全表示件数は未変更。

## S1 第4回の追加検証

[CT-372・373の再現記録](evidence/s1-round4/README.md)。合成PPTX専用の限定修正。T01〜T13の機能合格と独立レビュー3名の確認後、利用者判断で第4回終了。T14・S2・R1は別判断。製品未採用。実ブラウザの物理回収、性能、原本表示は判定していない。
