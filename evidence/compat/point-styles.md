# プリセット図形とグラフの点別書式（CT-94〜101）

2026-12-17。対象 point-styles-1。Rust 1.85.1、WASM SHA256 58c7c8ae028c6bd6626e349b9d1269c5dd1ddf0dbc17637662ecdeb78395fb2a。

- python tools/verify.py rust で56件合格。ct94_97 は吹き出しの尾と4つの弧、下矢印の先端を検査。ct95_96 は正逆順の棒と項目、明示範囲、範囲外の拒否。ct98 は点の文字と重複・範囲外インデックス拒否。ct99_101 は点ごとの色、カンマ書式、目盛りと凡例を検査。
- python tools/verify.py build charts_browser projection_browser solid_browser presets_browser chart_columns_browser point_styles_browser の各対象が合格。新規合成資料は tests/point_styles_browser.py で生成。Chrome for Testing 133.0.6943.141、1440×1000、ファイル選択後に描画を検査し [合成資料の画像](point-styles.png) を保存した。
- 実資料は非同梱。poc.zip 内の PPTX（SHA256 7ec10896609021ee2ad2143b2e8ae885a51a118986c39da65562d872fad0c2fc）を同じデモUIで開き、ページ欄を1から10まで順次変更。Chromium 133、1600×1250、DPR 2、Noto Sans CJK JP。旧本番版9de7994では1、4、5、6がUnsupportedDrawing。修正後は全10枚で表示番号が一致。2、8、9、10の画像は同一。
- PDFと照合。1の角丸吹き出し3個、3の棒12本と両端の色・数値書式、4の上から408、276、192、144、84、96と中央の73%、5の下向き矢印、6の22%、41%、48%、目標40%を確認。7の負値側の4本にも個別色が反映された。
- 近似表示の通知は維持。表紙タイトルの高さ、グラフ内の字幅や余白、ページ番号フィールドに差が残る。任意のExcel書式、ラベルの全配置、実機端末や別ブラウザは未検証。
