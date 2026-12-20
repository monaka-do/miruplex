# 検証手順と実測範囲

検査対象は合成資料を読み込む2組の静的サイトと、既存の通常版PPTX。実資料の読込と公開の実行は含まない。識別情報は identity.json、開発対象ファイルのハッシュは inputs.json。対応するWASM・JSを変更した場合は再検証する。

## 通常の一括検証

依存環境を準備し、リポジトリ直下で実行する。CHROME_BIN は検証対象のChromiumに設定する。ブラウザを使う工程は同じローカルポートで同時実行しない。

```sh
python3 tools/verify.py all
python3 tools/ooxml/release.py --check-release
python3 evidence/gates/resources.py
python3 evidence/gates/repeat.py
```

今回のローカル試験では全体を次の単位に分割した。単一のGitHub Actions runを意味しない。証跡収集時には同一の通常版dist、共通プレビュー、旧Word試験サイトの各ファイルをハッシュで突き合わせた。

- checks.txt は統合検査の抜粋。対象の反例、合成、単体、ビルド、Worker、Word、Excel、PPTXを検査。通常の「all」および preview・word・build を含む組合せでは、tests/ooxml/candidate.py が同一版での追加検査とW5の再計算を行う。単体の小さな変更時には追加検査を強制しない。
- additional.txt は統合試験外のブラウザ36本。legacy.txt と legacy-timing.json は旧Wordの性能単体と8条件の計測。初回統合時は共通版W5の計測終了後、他のブラウザ検査と並行して旧版を計測した。共通と旧版に対する対比較は行っていない。
- paired.txt と pptx-*.json は基準コミットe599fc9のソースを別フォルダに展開・ビルドして、同一環境で通常版と対比較した結果。実行コマンドは python3 tools/verify.py build demo investigation perf --perf-base target/gates/base/dist --perf-browser。通常版20資産のうち差があるのはmiruplex.wasm。既存デモの分離ヘッダーは tests/demo_browser.py でも確認。
- clippy.txt はホスト、wasm32-unknown-unknown、profile-stages、ooxml-prototype のClippy。lean.txt、tla.txt は tools/check_formal.py と tools/check_tla.py の結果。visual.txt は差分比較ツールのテストであり画像ベースラインとの比較は含まない。
- リリースの自動判定は台帳に明示された阻害指定だけを対象とする。W1〜W8の未確認条件、閲覧担当、認証と配布、実機、実資料、運用状況は別に判断する。

## 実行結果を読む

- candidate.json、word-gate.json、preview.json と ten-proof.json が同じ対象版への検証を示す。W6の自動試験は試験器の自己検査であり、実文書の件数は0。
- meaning.json は表示・拒否の内訳、isolation.json は処理中止と資源、interaction.json とPNGは操作と読み上げ用情報、delivery.json はローカル配信を記録する。Wordだけを停止した確認は candidate.json の word_pause にある。
- 初回の統合は追加検査後の既存撮影工程で停止した。candidate-first.json と word-gate-first.json はその時点の参考記録。単独再試験ではサーバーがない状態で接続拒否となり、既定の試験サーバーを用いた再試験で成功した。再試験結果は standalone-retry.txt。
- resources.py はLinuxで専用Chromiumのプロセス群をサンプリングし、共有ページを按分したPSSをバイトで採取する。読み込み前、入力開始から表示後450msまで、クリア操作から400ms後までを区別した。max_sampled_pss は読込から表示後まで、all_samples_max_pss は全区間の観測最大。プロセス列挙と採取には時間がかかり、短時間の変動は捕捉できない。共有メモリの按分は他のプロセスにも左右される。単独参考値から端末上限を決めない。
- resource-initial.json は区間別の測定を追加する前の記録。repeat.json は同一タブで5,000段落の文書の選択とクリアを12回繰り返し、最後に強制GCを行った診断記録。製品の処理は強制GCに依存しない。
