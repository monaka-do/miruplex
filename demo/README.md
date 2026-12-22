# Miruplex デモの運用

GitHub Actions の Miruplex CI で `python tools/verify.py all visual` を実行する。ビルド済みの配信候補と合成資料を tools/demo.py が target/pages に生成し、tests/demo_browser.py が同じファイルを開く。開発用の dist/index.html やローカル検証資料は配信しない。通常の開発時は `python tools/verify.py build demo`、続いて `python -m http.server 4173 --directory target/pages --bind 127.0.0.1` で確認できる。

## 公開条件

- PR ではビルド、試験と成果物の保存まで。Cloudflare の資格情報を使用しない。
- main への push または main の手動実行で preview・performance・lean・tla の全ジョブ成功後に同じ実行の公開用成果物を配信する。GitHub Actions の cf 環境に置く secrets は CLOUDFLARE_ACCOUNT_ID と CLOUDFLARE_API_TOKEN（対象アカウントの Cloudflare Pages 編集権限）。
- 配信先は既存の Direct Upload プロジェクト miruplex-demo。自動割り当てのホスト名は miruplex-demo-monaka-do.pages.dev。プロジェクト名とホスト名は異なる。
- main と miruplex.kikd.dev の紐付けが確認できない場合は公開を中止。プロジェクトの自動作成とDNS変更は行わない。公開後に本番 Pages ホストで HTML・起動用 JS・Worker・WASM のバイト一致と COOP・COEP を確認する。
- 公開後は HTTPS、WASMのContent-Type、CSP、サンプルの切替、手元ファイルの再表示を確認する。問題時は Pages の Deployments で以前の成功版へ戻し、変更を取り消すPRを作る。

## 実機能のローカル検証

初期版を Linux Chromium 133、1440×960 と 390×844 のCSSビューポートで確認。表紙、行程、架空データの3ページを移動し全画面表示後にファイルを選び直した。選び直し時の通信は同一オリジンのWorker・予算モジュール・WASMのGETのみ。Cloudflare上の挙動、実スマートフォン、Safariは別途確認が必要。表示時間はDOM反映まで、管理メモリは描画時の台帳推計で、ピークRSSではない。GitHubのmainを基にしたAlpha版であり、文字装飾と数式の検証結果は evidence/restore を参照。

CT-55 で GitHub runner の WASM 取得に Bot Fight モードが発動した（[診断ログ](https://github.com/monaka-do/miruplex/actions/runs/50028521016)）。保護は維持する。CI は公開前にプロジェクトの本番ホストとドメインの紐付け、公開後に Pages API のドメイン名と active 状態を確認する。本番ホストでの不一致や403が続けば失敗する。独自ドメインへの直接アクセスは別環境で https://miruplex.kikd.dev/ の HTTPS 応答と上記3ファイルの本番ホストとの一致を確認する。API の active は実際のHTTP応答を保証しない。

## メモリ計測（demo-memory-1）

- スライド表示時に管理台帳を1回読み、管理メモリ推計とその内訳のうち WASM の線形メモリ確保容量と画像の推計を MiB で表示する。差分には SVG・文字配置などが含まれる。
- 「計測する」でのみ `performance.measureUserAgentSpecificMemory()` を呼ぶ。ページと Worker を含むブラウザ側の推計で、管理値との加算や差し引きには使えない。OS の RSS、ピーク値、Rust の使用中ヒープ量は取得しない。数値は画面内だけで扱い、記録・送信しない。
- Pages の `_headers` で COOP を same-origin、COEP を require-corp に設定する。分離されないページや API 非対応ブラウザでは「計測非対応」と表示する。通常の `python -m http.server` では分離用ヘッダーが付かない。API のある Chromium での検証は `python tools/verify.py build demo` を使う。デモ試験用サーバーは配信予定の共通ヘッダーを使う。
- 結果を待つ間もスライドを操作できる。30秒で待機を打ち切り、失敗後は再計測できる。ページや資料が切り替わると前の結果は無効になる。ブラウザ内部の処理そのものは中断できない。


現在の `python tools/verify.py demo` では計測値入りの撮影結果を `target/evidence/demo/`、ハーネス経由では `target/evidence/demo-*/` に保存する。CI では `miruplex-tests-<SHA>` の `evidence/demo/` から取得する。下記の画像は検証当時の記録。

### demo-memory-1 の検証結果（CT-106）

[CI の実行記録](https://github.com/monaka-do/miruplex/actions/runs/50208724496) で `python tools/verify.py all visual` を実行。Playwright の Chromium で合成資料「北アルプスの朝」を表示し、デモ試験と VRT 28件に合格した。

- [デスクトップ幅](../evidence/demo/desktop.png) は1440×960。計測ボタンで実際の API を呼び、アプリ全体 1.43 MiB、管理メモリ 1.48 MiB、うち WASM 1.44 MiB と画像 0.00 MiB を表示した。集計範囲と時点が異なるため、値の大小を合否条件にしない。
- [モバイル幅](../evidence/demo/mobile.png) は390×844。API を無効にして非対応表示とページ移動を確認。実機のブラウザ対応状況は未確認。
- `tests/demo_browser.py` の `check_measurement_states` で応答順を制御した。旧ページの成功を新しい計測中に返してもボタンは無効のまま。資料交替前の失敗を新しい計測成功後に返しても表示値は変わらない。現在の計測の失敗後には再計測できた。通常の API での実測とは別に実施した。

## CT-107　Worker の配信ヘッダーとキャッシュ

2026-12-18 の main `8533ec1` で独自ドメインのサンプルが起動時に EngineStopped となった。両ホストの HTML には COEP（require-corp）と COOP（same-origin）があった。Worker の GET 応答は次の通り。

| ホストとパス | HTTP | CF-Cache-Status | max-age | COEP |
|---|---:|---|---:|---|
| miruplex.kikd.dev/probe.worker.js | 200 | REVALIDATED | 14400 | なし |
| miruplex.kikd.dev/probe.worker.js?v=8533ec1 | 200 | MISS | 14400 | require-corp |
| miruplex-demo-monaka-do.pages.dev/probe.worker.js | 200 | 記載なし | 0 | require-corp |

3応答とも4,410バイトで SHA-256 は `9c4465452fb2a29da554c8abd9278363f1890d86ea08073ca5ad42417529eea6`。ファイルの一致だけでは起動を保証できない。HTTP 403 の CT-55 とは別の事象。

Linux Chromium 158、公開用の合成資料「北アルプスの朝」で、Worker から COEP だけを除くと ERR_BLOCKED_BY_RESPONSE と EngineStopped が再現した。COOP だけを除く場合と両方を付けた場合は1枚目が表示された。

`tools/demo.py` は配信ヘッダー、JS、CSS、WASM から共通の版を作って各参照 URL に付ける。HTML から Worker までの途中のモジュールにも付け、旧 Worker URL と新しい HTML の混在を防ぐ。管理台帳を共有する budget.js の URL は同一に保つ。元の dist/ と保護設定は変えない。

`python tools/verify.py build demo` で再現できる。テストサーバーは版なしの Worker だけ COEP を省略する。旧 URL での失敗、新 URL での起動、アプリのメモリ計測と資料交替を検査する。独自ドメインでは公開後に HTML から参照をたどり、実際の Worker URL のヘッダーとブラウザでの表示を別途確認する。

[CI 50229834515](https://github.com/monaka-do/miruplex/actions/runs/50229834515) の `tests/demo_browser.py` は合格。旧 URL の失敗と版付き URL の表示、デスクトップのメモリ実測、モバイルでの非対応表示を確認した。別の画像差分試験では 01-cover と 03-image の操作欄に各8画素、最大1階調の差があり、初回の CI 全体は失敗した（CT-103 参照）。
