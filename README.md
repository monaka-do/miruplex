# Miruplex

## GitHub Actions でのビルドと検証

[Miruplex CI](https://github.com/kikd/miruplex/actions/workflows/ci.yml) は main 宛てのプルリクエストと main 更新時に実行します。main に設定が入った後は Actions の Run workflow からも開始できます。同じブランチやPRで新しい実行が始まると古い実行を取り消します。

- **Build and test preview** は固定したRustとWASMターゲット、Node.js 22、Python 3.12を使います。`python tools/verify.py all` で仕様と追跡、rustfmt、Rust単体試験、WASMとTypeScriptの再ビルド、Node.js、Chromiumを順に検証します。既存のdistは使いません。
- **Lean proofs and axiom audit** は formal/lean-toolchain に従い `python3 tools/check_formal.py` を独立して実行します。
- **TLA+ preview lifecycle** は [有限モデル](formal/tla/README.md) で共有URL、予算、取消後の公開と解放を検査します。比較用に3つの規則を1つずつ外し、想定した違反も検出します。ログは miruplex-tla に保存します。

3ジョブの成功を確認してください。ベンチマークの再測定は別途行います。

実行画面の Summary で結果を確認します。Artifacts は14日間保存し、末尾に対象コミットのSHAを付けます。プレビュー検証が通ると miruplex-dist が生成されます。展開したフォルダで `python -m http.server 4173 --bind 127.0.0.1` を実行すると閲覧できます。失敗時も生成済みのログと画面は miruplex-tests、証明ログは miruplex-lean で確認できます。

ローカルで同じ検証を行う場合は npm ci、rustup component add rustfmt、python -m pip install -r .github/requirements-ci.txt、python -m playwright install --with-deps chromium を実行してください。Linux環境では日本語表示用に fonts-noto-cjk も使用します。

現在の進捗は [HANDOFF.md](HANDOFF.md) と [Phase 2.1〜2.3 検証結果](formal/Phase23.md) を参照してください。

## PPTXをプレビューする

Node.js 22 以降（npm 同梱）と rustup を用意し、リポジトリ直下で実行します。初回は Rust 1.85.1 と wasm32-unknown-unknown が自動取得されます。起動用のローカルサーバーには Python 3.9 以降（コマンド名 python）を使用します。

```sh
npm ci
npm run build
npm test
npm run preview
```

[プレビュー画面](http://127.0.0.1:4173/) で「PPTXを開く」から手元のPPTX（または撮影スクリプトで生成した検証用PPTX）を選択します。前後ボタンまたは番号で移動できます。[撮影結果・対応範囲](PHASE4.md)。dist/ は単独で静的HTTP配信できます。ファイルの直接起動には対応していません。

---

# PPTX → SVG ｜ v0.8 初期配布時の記録

v0.7からの合意と5件の対策を各仕様へ反映。controls-08.md に判断理由と境界例を収録。spec/decisions-08.yaml は採否を個別に記載。承認された規則だけ対応する既存箇所に優先する。未承認の案は検討用モデルで評価し、実装の確定条件にはしない。各項目の明示的な status がファイル全体の状態に優先する。
追加確認は python tests/review08.py で行う。v0.7の検査は従来どおり実行する。

初回はこのZIPだけを添付し、次の一文を送る。

> 添付ZIPを展開し、README.md、AGENTS.md、START_HERE.md の順に読み、Phase 0〜2の作業を実行してください。成果を次回用ZIPにまとめてください。

## 運用

1. 新規作業では空の作業ディレクトリに展開する。既存リポジトリの場合は別ディレクトリで内容を確認し、既存の指示・未コミット変更を保護して取り込む。Python 3 と PyYAML があれば展開ルートで python tools/check.py を実行する。検査は初回配布物を対象とする。
2. 今回の依頼は START_HERE.md。仕様の入口は spec/requirements.yaml。日本語の設計判断は decisions.md、再現すべき事象は counterexamples.md にある。全ファイルはUTF-8。
3. 返却時に HANDOFF.md を新規作成し、完了範囲、未完了、確認事項、検証コマンドと結果、変更一覧、次の作業を記録する。承認待ちの仕様差分は proposals/ に分ける。
4. 次回用ZIPには本一式、変更済みソース、ロックファイル、テスト、検証ログ、HANDOFF.md を含める。秘密情報・依存物・ビルド出力・過去のZIP・.git は除く。外部リポジトリを利用している場合は対象コミットと差分も明記する。展開検査後、ファイル名を pptx-preview-v0.8-run01.zip とし、以後連番を増やす。
5. 続行時は最新の返却ZIPを添付し「HANDOFF.md を読み、承認済み範囲の未完了作業を再開してください」と伝える。Phase 3以降は開始するフェーズを指定する。新しい決定は該当仕様と decisions.md に反映してから次回版を作る。

reference/ は由来を確認するための資料。過去の会話、添付画像、前回ZIPを別途渡す必要はない。製品コードと性能試験用PPTXは本配布物には含まれない。

v0.7 の差分は decisions.md、合意12件は spec/requirements.yaml の priority_A を参照。python tools/check.py に続いて python tests/priority_a.py を実行する。後者は独立した小さな仕様例のみを検査する。

## v0.8 の追加内容

CT-04、24、25、28、30は合意済み。初期状態は specified 20件、identified 10件、resolved 0件。対象版と証跡の確認方法は tracking/README.md を参照。tracking/cases.yaml を引き継ぐ。共通の運用規則は tracking/counterexample-rules.md に収録。

python tools/check_tracking.py、python tests/tracking_negative.py、python tests/tracking_positive.py を実行。有限例と任意のブラウザ実験は evidence/README.md を参照。

[Phase 5.2 の実装候補と測定範囲](PHASE52.md)

[Phase 5.3 のJPEG・SIMD比較実験](PHASE53.md)

[Miruplexにlibjpeg-turboを組み込んだ比較試験](experiments/turbo/README.md)
