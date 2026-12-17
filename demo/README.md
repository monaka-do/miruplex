# Miruplex デモの運用

GitHub Actions の Miruplex CI で `python tools/verify.py all visual` を実行する。ビルド済みの配信候補と合成資料を tools/demo.py が target/pages に生成し、tests/demo_browser.py が同じファイルを開く。開発用の dist/index.html やローカル検証資料は配信しない。通常の開発時は `python tools/verify.py build demo`、続いて `python -m http.server 4173 --directory target/pages --bind 127.0.0.1` で確認できる。

## 公開条件

- PR ではビルド、試験と成果物の保存まで。Cloudflare の資格情報を使用しない。
- main への push または main の手動実行で preview・performance・lean・tla の全ジョブ成功後に同じ実行の公開用成果物を配信する。GitHub Actions の cf 環境に置く secrets は CLOUDFLARE_ACCOUNT_ID と CLOUDFLARE_API_TOKEN（対象アカウントの Cloudflare Pages 編集権限）。
- 配信先は既存の Direct Upload プロジェクト miruplex-demo。自動割り当てのホスト名は miruplex-demo-monaka-do.pages.dev。プロジェクト名とホスト名は異なる。
- main と miruplex.kikd.dev の紐付けが確認できない場合は公開を中止。プロジェクトの自動作成とDNS変更は行わない。公開後に本番 Pages ホストでWASM・view.js・typography.jsのバイト一致を確認する。
- 公開後は HTTPS、WASMのContent-Type、CSP、サンプルの切替、手元ファイルの再表示を確認する。問題時は Pages の Deployments で以前の成功版へ戻し、変更を取り消すPRを作る。

## 実機能のローカル検証

Linux Chromium 133、1440×960 と 390×844 のCSSビューポートで確認。evidence/demo の desktop.png と mobile.png は自作PPTXの1枚目。表紙、行程、架空データの3ページを移動し全画面表示後にファイルを選び直した。選び直し時の通信は同一オリジンのWorker・予算モジュール・WASMのGETのみ。Cloudflare上の挙動、実スマートフォン、Safariは別途確認が必要。表示時間はDOM反映まで、管理メモリは描画時の台帳推計で、ピークRSSではない。GitHubのmainを基にしたAlpha版であり、文字装飾と数式の検証結果は evidence/restore を参照。

CT-55 で GitHub runner の WASM 取得に Bot Fight モードが発動した（[診断ログ](https://github.com/monaka-do/miruplex/actions/runs/50028521016)）。保護は維持する。CI は公開前にプロジェクトの本番ホストとドメインの紐付け、公開後に Pages API のドメイン名と active 状態を確認する。本番ホストでの不一致や403が続けば失敗する。独自ドメインへの直接アクセスは別環境で https://miruplex.kikd.dev/ の HTTPS 応答と上記3ファイルの本番ホストとの一致を確認する。API の active は実際のHTTP応答を保証しない。
