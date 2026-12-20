# sample-tabs 非公開デモ

以前の /ooxml/ は手動ファイル選択のみ。今回はページ内に3形式の合成資料を追加。変更対象・判定は task.yaml、status.json、approval.json、提案の採点は proposals.json。独立審査は harness_review、必須 build・demo が成功。エンジンと製品の公開判定は変更しない。

## 操作と結果

Chromium 156.0.8078.79、390×900 と 1100×900 で検証。local はループバック、live は認証済みの非公開配信先。各ディレクトリの results.json に7資産の SHA-256 と結果、形式・幅別の PNG に初回とタブ操作後の画面を保存。両環境の PNG 6組と結果 JSON はバイト一致した。

- 初期 Word の見出し・表、Excel の E7=67・F7=53、PowerPoint の46図形を検証。小画面の表は横スクロールで閲覧する。
- 対応範囲を閉じたままファイル選択のアクセシブルな説明に3形式の制約を確認。開閉しても選択を維持した。
- クリック、左右キー、Home、End、連打でもページ遷移なし。別の合成 XLSX を手動選択し、タブに戻り、クリアと復帰を確認。各幅で Worker の起動と停止は各15回、同時最大1件。
- 配信先で初回の通信検査が失敗。静的7資産以外に Cloudflare の Speculation-Rules が指定する同一ホスト /cdn-cgi/speculation の GET が1件あり、試験側が遮断した。実配信の試験ではこのパスとメソッド、リソース種別 other、本文なしに限って別に検査。2幅とも設定取得は各1件、応答は application/speculationrules+json。live-browser.log 参照。アプリに送信機能は追加していない。
- 認証後36資産のハッシュとプレビューのセキュリティヘッダー、未認証40経路と誤パスワード3件の401を確認。変更は /ooxml/ の index.html、tabs.js、tabs.css のみ。

実機・他ブラウザ・実際の読み上げ・実資料は未確認。Word 実資料12件は保留継続。
