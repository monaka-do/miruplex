# Miruplex 非公開デモ

既存の公開向けビルドを変更せず、別の配布ファイルに形式切り替えを追加。Wordは独自の画面とサンプル選択処理を使用。解析・表示のJS、Worker、WASMは[検証候補](../word-candidate/README.md)のものを使用する。公開承認は未了。合成資料または検証許可のある資料のみ使用する。

## 再現

1. リポジトリ直下で `python tools/verify.py build demo word` を実行。公開デモとWord試作の検査を通し、両形式の合成サンプルを作る。
2. `python tools/private_demo.py` で許可リストの資産を固め、`python target/private-demo.pyz` で起動。Python 3.10以上を推奨。デフォルトはループバックの3000番。認証機能は内蔵していない。外部には公開せず、Cloudからは認証済みのSSHトンネルを使う。停止はサーバープロセスの終了。更新時は再生成し、起動し直す。
3. 別の端末で `python tests/private_demo_browser.py` を実行。ルートがPowerPoint、/word/ がWord。サーバーはファイルをメモリ上で固定して配信し、利用者の資料は受け取らない。

## 確認記録

Chromium 156.0.8078.79、390×900 と1280×900、DPR 1。両幅ともPowerPoint初回表示時のWord取得ゼロ。Wordへ移動してサンプル表示、破損入力の拒否、再選択、ドロップによる拒否、サンプル再表示、PowerPoint復帰を確認。観測したリクエストは同一オリジンのGETのみ。ビルド・既存デモ・Wordの16チェックに合格。直接URLの認証、利用者側のSSH接続、実機、実DOCXとPDFの比較、統合画面の性能は未確認。

[PowerPoint PC](slides-1280.png) ・ [Word PC](word-1280.png) ・ [PowerPoint 狭幅](slides-390.png) ・ [Word 狭幅](word-390.png)
