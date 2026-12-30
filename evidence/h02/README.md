# H02 本人用試験版の配信と端末確認

[当初の承認](../../docs/rebuild/wasm-delivery-approval.md) 後、基点 0605e96736337de173dfea9de0286ab7e748cae2 に未コミットのZIP・A28試験版を組み合わせた環境で検証した。今回の保全対象は [H02の試験専用ファイルと検証スクリプト](../../tests/rebuild/h02/)、本記録と指紋。製品への採用、ZIP・A28の実装の取り込み、PPTXの拒否条件変更は含まない。

## 判定の推移

1. [当初の検証](result.md) と [独立レビュー](review.md) は不合格。Chromium が gzip 末尾の CRC32 と ISIZE が壊れた応答を正常に展開し、固定本文の検証を通過した。旧基準は満たさない。
2. 利用者選択の [追補A](policy-a/contract.md) で HTTP gzip の処理をブラウザに委ね、正常終端・展開後の固定長・SHA-256 一致を要求。同一実装の [追試10件](policy-a/release.md) が合格し、本人用3000番の /trial-h02/ に追加配信。再レビューなし。符号化層の完全性、転送総量、ブラウザ内部の資源上界は保証しない。
3. ローカルの配信経路で A23-original.pptx の1〜6枚目をそれぞれ指定。全6件でWASM起動後に structure:limit · D11 · 部品ID 29、表示SVGは各0。文書全体の検査を含むため、各スライドに個別の問題があるとはいえない。
4. 追試記録の「利用者確認待ち」以降、利用者の端末報告と画面で6枚目の指定を確認。H02事前診断は HTTP 200、gzip、Content-Length 指定なし。表示要求時は本文長・SHA-256一致、WASM起動後に同じD11。事前診断と表示時取得は別要求。端末での他5枚、実取得ヘッダーの詳細、他環境は未確認。配信時のD42を越えた範囲での確認であり、A23の表示成功は記録していない。

## 検証条件と保全範囲

Chromium 156.0.8078.79、390×844 CSS px、DPR 1。フォント一覧と生出力の指紋は [record.json](record.json) を参照。[代表画像](H02-gzip0.png) は合成入力で長さ指定なしのgzipから起動し2枚目を表示した H02-gzip0.png。利用者端末の画像・原本は収録しない。

[site.sha](site.sha) は当時の8点、[base.sha](base.sha) はH01と配信サーバーの指紋。HTML・JSは配信版と同一。固定の mixzip.wasm はH01から再利用した生成物で、Gitには指紋のみ保全。基点単独からの再ビルドで同じバイト列を得られる保証はない。H01や生ログ、途中版スクリプト等の指紋も当時のローカル資料との照合用。

再現には試験スナップショットを空の target/ 配下へ複製し、site/mixzip.wasm と、旧版対照用に相対位置 ../preview-f060098/trial/ のH01を別途用意して指紋照合する。既存の出力先やGit管理下で直接実行しない。PYTHONPATH にリポジトリの tests/rebuild と tools/rebuild の絶対パスを設定。Chromium、Playwright、psutil、Node.js と次の別作業の合成入力定義が必要。指紋は保全時の作業ツリーで確認したもの。

- zip_u01.py — f80f29f96b01fc60eb25cc5be9a3ca355adf9936935c61f3fa8fc5781d3018c1
- a28_png_mixed.py — 122a8e2e488765be3f1b9c774ff1b6cb16e1a31f92ca1dc4d7edaee3250eca1b

検証コマンドは各行を個別に扱う。旧基準の broken は失敗を保存しており、追補Aの判定は最終行で行う。

```sh
python3 verify.py normal negative
python3 confirm.py
python3 summary.py
python3 policy-a/check.py
```

今回の保全では指紋の照合のみ行い、試験を再実行していない。
