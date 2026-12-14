# Miruplex

現在の進捗は [HANDOFF.md](HANDOFF.md) と [Phase 2.1〜2.3 検証結果](formal/Phase23.md) を参照してください。

## PPTXの構造を確認する

Node.js 22 以降（npm 同梱）と rustup を用意し、リポジトリ直下で実行します。初回は Rust 1.85.1 と wasm32-unknown-unknown が自動取得されます。起動用のローカルサーバーには Python 3.9 以降（コマンド名 python）を使用します。

```sh
npm ci
npm run build
npm test
npm run preview
```

[起動確認画面](http://127.0.0.1:4173/) に「接続成功　41 → 42」が出れば、TypeScript から Worker 経由で Rust/WASM の関数を呼び出せています。停止は Ctrl+C です。生成された dist/ は単独で静的 HTTP 配信できます。ファイルの直接起動には対応していません。

「PPTXを選択」からファイルを開き、枚数・寸法・スライド順・図形数と参照先を確認できます。SVG描画は未実装です。[Phase 3 の対象範囲と検証方法](PHASE3.md) を参照してください。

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
