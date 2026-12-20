# 非公開デモの表示サンプル

パスワード付き Worker の /ooxml/ 専用。架空の港町ロースタリーの2026年4〜6月を題材にした3資料を収録。予算4,000万円、実績4,120万円、達成率103.0%。原本はプログラムで合成した OOXML。実資料検証には数えない。

- Word は営業報告と運用変更案の2ページ。見出し、太字、表の縦横結合、ヘッダーとフッターの PNG、本文の業務フロー図を比較する。
- Excel は店舗別実績と集計の2シート。日付・時刻・率、結合セル、他シート参照を含む71個の数式と保存値を収録。エンジンは保存値を表示する。
- PowerPoint は経営会議の3スライド。1枚目は長方形の棒、2枚目は2系列の集合縦棒グラフ、3枚目は PNG と工程図。対応する文字は図形内に表示し、色を確定できない場合は図形番号を添えて別に表示する。

## 操作と配信

形式タブはクリック、左右キー、Home、End で切り替える。シート、スライドは選択欄から変更する。「エンジン表示」は選んだ原本を File と DataTransfer で配布版の入力処理に渡す。サンプル専用の表の配色や文字の装飾は行わない。「原本を保存」は同じバイト列を保存する。手動選択やクリアで比較機能と選択状態を解除する。

「参考表示」は信頼済みの合成原本だけをビルド時に LibreOffice で PDF に変換し、PNG にしたもの。Microsoft Office と完全一致する保証はない。初回に同一サイトの reference.json を整合性検証付きで取得する。手動選択ファイルの変換・送信は行わない。古い要求の結果は世代番号で捨てる。

## 再現

リポジトリ直下で検証済み target/ooxml-release/preview.zip と manifest.json を使用する。生成には Python 3.12、python-docx 1.2.0、XlsxWriter 3.2.9、python-pptx 1.0.2、Pillow、PyMuPDF、soffice と Noto Sans CJK JP を使用。検査には Python Playwright と CHROME_BIN に設定した Chromium が必要。

```sh
python3 -B demo/private/tabs/reference.py
python3 -B demo/private/tabs/build.py
python3 -B demo/private/tabs/check.py
python3 tools/verify.py build demo
```

reference.py は target/sample-tabs/reference に原本、PDF、PNG、参照用 JSON とハッシュを出力する。原本と比較素材が変わらない UI 修正では再生成不要。build.py は元の ZIP、各資産、再生成した原本と参照用 JSON のハッシュを照合し、target/sample-tabs/site/ooxml に8ファイルを出力する。配信は全パスに認証と CSP、キャッシュ禁止を適用する既存 Worker を前提とし、_headers は Worker が代替する。app.js、worker.js、engine.wasm、view.css とリリース原本は不変。

check.py はループバック上の2幅で表示内容、キーボード、連打、対応範囲の説明、原本一致、手動選択・クリアと復帰を検査する。画面と結果は target/sample-tabs/local 以下。

## 手動で選択した PPTX の表示失敗

非公開サイトのルートに既存の PowerPoint 専用ビューアがある構成で使う。入力上限内の PPTX で表示に失敗した場合に限り、利用者のクリックで同一オリジンの新しいタブを開く。専用ビューアは先頭から開き、元のタブをクリアしても開いたタブは独立している。選び直し・クリア・ページ離脱で引き渡し待ちを取り消す。自動再試行、ファイルの保存、サーバーへの送信は行わない。新しいタブを使えない場合はリンクから直接選べる。

check.py は新しいタブの拒否とクリア・選び直しも検査する。実際の引き渡しには両方のサイト資産が必要。[合成資料と手順](../../../evidence/ppt-compat/README.md) を参照。
