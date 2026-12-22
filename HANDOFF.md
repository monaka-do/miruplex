# Miruplex の作業を再開する

## 作業ブランチと HEAD

K1 着手時の `feature/ooxml-engine` の HEAD は `c0796506a1f1f7f4d128811bc807c43fb117b52d`。再開時は `git status --short --branch` と `git rev-parse HEAD` で手元の状態を確認する。タスクの完了は [AGENTS.md の判定手順](AGENTS.md#完了判定) に従って Git の `Task-Done` から確認する。

## 再開手順

`c079650` の [CI 設定](.github/workflows/ci.yml)、[検証器](tools/verify.py)、[新エンジンの検査](tools/rebuild/check_candidate.py) を確認。Linux でリポジトリのルートから実行する。

1. Node.js 22、npm、Python 3.12 の仮想環境、rustup と [Rust 1.85.1・WASM ターゲット](rust-toolchain.toml) を用意する。初回は [README の検証手順](README.md#検証する) に従って rustfmt、Clippy、Python 依存、Playwright と日本語フォントを準備し、`npm ci` で依存を揃える。
2. まず `python tools/verify.py spec` で仕様・反例台帳を検査する。ハーネスを変更する場合は `python tools/verify.py work` も実行する。
3. 共通エンジンは `python tools/verify.py rebuild` でビルド・検証する。事前に `src/rebuild/Cargo.lock` の依存をキャッシュし、[固定 XSD](docs/rebuild/xsd-sha256.json) の親ディレクトリを `MIRUPLEX_XSD_ROOT` に指定する。ローカルの [Chromium 試験](tests/rebuild/candidate_browser.py) は 156.0.8078.79 を要求する。標準のプレビューをビルドする場合は `npm run build` を使う。

## 進行中・保留中の作業

`8537e89` の [作業一覧](tracking/work.yaml) は空。V1〜V3 と K1 は完了。F1 の[改善提案](docs/agent-workflow.md#改善提案の採点)は、初回判断前に予測を登録し、検証後に実測値・的中判定・記録のパスを残す。[CT-281](counterexamples.md) は合成試験で確認し、実運用の的中率は未測定。[指示書](docs/codex-tasks-2026-12-21.md) の F2 で[承認後の結果](docs/agent-workflow.md#承認後の作業結果f2ct-282)を記録する。CT-282 は合成試験済み。旧履歴と未登録の CI は不明。F3 で[参考情報の利用記録](docs/agent-workflow.md#前回の結果を次の作業に生かす)を追加。CT-283 は合成試験済み。[A8](docs/rebuild/a8.md) で合成11件の停止を診断。[A9](docs/rebuild/a9.md) で Word 3件の共通停止を修正（CT-292〜295、合成試験済み）。[A10](docs/rebuild/a10.md) で段落と表を修正。3資料の7規則を照合し、厳密成功は2/12（CT-296〜300、合成試験済み）。Word は背景、フィールド更新等が残る。実資料は保留。[A11](docs/rebuild/a11.md) で ZIP と関係の累積予算を検証（CT-231、CT-301）。51項目を持つ合成 PPTX の停止期待変更は承認済み。製品は U03 に進み、A8 の診断専用展開は48件まで。合成原本は2/12。[A12](docs/office-variations/README.md) の全節分類・2軸評価も完了。次は F4（レビューの検出率）へ。D2 は F1〜F5 の評価結果を待つ。

- [Word の実資料試験](tests/word/corpus.md) は利用許諾のある4群12件と正解の照合が必要で、利用者の指示により保留中。D7（実資料の手元測定）は判断待ちのため着手しない。[新エンジンの公開判定](docs/rebuild/release/README.md) には配布版や実機などの検証も残る。
- [反例台帳](tracking/cases.yaml) の CT-103 は操作欄の描画差による誤検出。CI は基準画像との比較を一時停止し、撮影を継続している。

## 守るべき制約

`c079650` の [開発規則](AGENTS.md) と [D1](docs/rebuild/engine-freeze.md) を適用する。

- 共通 OOXML エンジンの変更先は `src/rebuild/`。凍結した `src/ooxml/` の編集、凍結基準の自己更新、旧版への自動切替は禁止。
- 合成資料だけで検証する。実資料や認証情報を持ち込まない。文書由来の外部通信、任意スクリプト実行、未検証 SVG の公開は禁止。
- 新エンジンの公開は保留。試験用サイトは配布しない。作業ブランチの CI は検証のみ。push と CI 結果の確認はそれぞれ依頼があるときに行う。
- [固定入力](tests/fixtures/README.md) は `tests/fixtures/`、再生成できる生出力は `target/` と CI Artifacts に置く。[検証記録](evidence/README.md) の追加は [暫定上限](tools/evidence_policy.json) と PNG 重複検査の対象。

## 詳しい記録

`c079650`（2026-12-22）時点の [引き継ぎ全文](docs/history/handoff-2026.md)、[反例一覧](counterexamples.md)、[反例台帳](tracking/cases.yaml)、[検証記録の総合案内](evidence/README.md)。以下の記録は各検証時点のもので、現在の運用は上記を参照。

**共通解析と仕様**　[ooxml-design](evidence/ooxml-design/README.md)、[ooxml-formats](evidence/ooxml-formats/README.md)、[ooxml-joint](evidence/ooxml-joint/README.md)、[ooxml-prototype](evidence/ooxml-prototype/README.md)、[ooxml-second](evidence/ooxml-second/README.md)、[iso-refresh](evidence/iso-refresh/README.md)、[foundation](evidence/foundation/README.md)、[heritage](evidence/heritage/README.md)、[rebuild](evidence/rebuild/README.md)、[rebuild-next](evidence/rebuild-next/README.md)、[semantic-fix](evidence/semantic-fix/README.md)、[semantic-fix/supplement](evidence/semantic-fix/supplement/README.md)、[semantic-fix/textbox](evidence/semantic-fix/textbox/README.md)、[semantics](evidence/semantics/README.md)、[vertical](evidence/vertical/README.md)

**読み込みと表示**　[advance](evidence/advance/README.md)、[advance-office](evidence/advance-office/README.md)、[business-samples](evidence/business-samples/README.md)、[compat](evidence/compat/README.md)、[depth](evidence/depth/README.md)、[details](evidence/details/README.md)、[e4](evidence/e4/README.md)、[e6](evidence/e6/README.md)、[layout](evidence/layout/README.md)、[office-boundary](evidence/office-boundary/README.md)、[office-fix](evidence/office-fix/README.md)、[office-p0](evidence/office-p0/README.md)、[office-p1](evidence/office-p1/README.md)、[paginate](evidence/paginate/README.md)、[phase-p1](evidence/phase-p1/README.md)、[ppt-compat](evidence/ppt-compat/README.md)、[pxd](evidence/pxd/README.md)、[rich](evidence/rich/README.md)、[template](evidence/template/README.md)、[viewport-p0](evidence/viewport-p0/README.md)

**Word**　[word-audit](evidence/word-audit/README.md)、[word-candidate](evidence/word-candidate/README.md)、[word-controls](evidence/word-controls/README.md)、[word-cycle](evidence/word-cycle/README.md)、[word-harness](evidence/word-harness/README.md)、[word-hf](evidence/word-hf/README.md)、[word-review](evidence/word-review/README.md)、[wordflow](evidence/wordflow/README.md)

**開発と検証**　[architecture-review](evidence/architecture-review/README.md)、[challenge](evidence/challenge/README.md)、[flow](evidence/flow/README.md)、[flow2](evidence/flow2/README.md)、[gates](evidence/gates/README.md)、[h01](evidence/h01/README.md)、[harness](evidence/harness/README.md)、[harness-efficiency](evidence/harness-efficiency/README.md)、[interop](evidence/interop/README.md)、[lean-harness](evidence/lean-harness/README.md)、[next](evidence/next/README.md)、[next-engine](evidence/next-engine/README.md)、[proposal-scores](evidence/proposal-scores/README.md)、[quality](evidence/quality/README.md)、[quality-trial](evidence/quality-trial/README.md)、[queue](evidence/queue/README.md)、[restore](evidence/restore/README.md)、[ten](evidence/ten/README.md)

**公開判定とデモ**　[file-limit](evidence/file-limit/README.md)、[iso-private](evidence/iso-private/README.md)、[prepub](evidence/prepub/README.md)、[private-demo](evidence/private-demo/README.md)、[publication-issues](evidence/publication-issues/README.md)、[pxd-private](evidence/pxd-private/README.md)、[readiness](evidence/readiness/README.md)、[release-next](evidence/release-next/README.md)、[sample-tabs](evidence/sample-tabs/README.md)、[wordflow-private](evidence/wordflow-private/README.md)
