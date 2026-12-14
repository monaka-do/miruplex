# Phase 4 ｜ run07 グラフと文字継承

下記の環境で追加コマンド `python tests/charts_browser.py` を実行。T11の編集可能なグラフ入りPPTXをメモリ上で合成し、Chromium 138、1280×880で撮影。前版を配信して同じスクリプトを BASELINE=1 で実行すると旧挙動を記録できる。

| 試験 | fbe14c7 | run07 |
|---|---|---|
| CT-36 [棒と折れ線](evidence/screenshots/05-combo.png) | 中心の横ずれ最大29.376 SVG単位 | 6カテゴリすべて0。棒系列だけで幅を分割 |
| CT-37 [散布図](evidence/screenshots/06-scatter.png) | 系列長が違うとUnsupportedDrawing | 6点と4点を描画。Y値1件欠落は旧SVGを保持 |
| CT-38 1枚目の見出し | 24px・#142343 | 40px・#11264C。太字を維持 |
| [面グラフ](evidence/screenshots/07-area.png) | 未検査 | 7点と基線で閉じるパスを確認 |

文字属性ごとに直接指定、段落、リスト、対応レイアウトのリスト、マスターの文字スタイルを参照。レイアウトとマスターの優先関係はRust単体で確認。全プレースホルダーやフォントの完全な継承は未検証。グラフの数値目盛りは簡易計算。明示軸範囲・書式や凡例配置、積み上げ、第2軸、複数面の重なり、PowerPointとの一致度は保証しない。Leanによる描画の証明は未実施。

---

# Phase 4 ｜ SVGプレビューの初回検証

## 再現手順

READMEの手順でビルドし npm run preview を起動する。別端末で次を実行する。インストール済みのChromiumを使う場合は CHROME_BIN に実行ファイルを指定できる。

```sh
python -m pip install python-pptx playwright
python -m playwright install chromium
python tests/build_browser.py
python tests/pptx_browser.py
python tests/screenshots.py
```

Chromium 138、1280×880。最後のスクリプトが架空資料 `evidence/screenshots/energy-demo.pptx`と撮影結果を再生成する。日本語フォントが必要。データや画面は利用者の文書から取得しない。画像は操作記録であり、PowerPointとのピクセル一致を判定していない。

| 操作 | 結果 |
| --- | --- |
| ファイルを開く | [1枚目の文字・図形](evidence/screenshots/01-cover.png) |
| 次へ | [棒グラフと表](evidence/screenshots/02-chart.png) |
| 次へ | [埋め込みPNG](evidence/screenshots/03-image.png) |
| PNGを破損させた別コピーを開き、1枚目で前へ | [末尾の失敗を通知し、1枚目を保持](evidence/screenshots/04-failure.png) |

## 実装と境界

- src/pptx/render.rs と render/charts.rs が描画順を保って静的SVGを生成。Workerが画像を転送し、web/view.ts が許可要素と属性を検査する。表示前にローカルのBlob URLで復号し、現行要求だけを反映する。
- EC-05 / CT-29。撮影後の追加試験では本文とPNGとJPEGを含むページを正常表示し、PNGだけをヘッダーまでに切り詰めた場合と寸法超過の場合に直前のSVGノードが残ることを確認。CT-06は最新要求の反映を確認。協調取消、キャッシュ履歴との統合は未検証。
- 4千万画素の試験値をPNG・対応JPEGの復号前に検査。複数画像の総復号量、旧ページとの同時保持、ブラウザの内部メモリを含む上限は未保証。
- 描画は部分対応。文字の折返し・継承、画像トリミング、表スタイル、グラフ軸や凡例の再現は未完了。今回の画面試験は集合縦棒のみ。積み上げや第2軸など非対応構成は失敗扱い。SmartArtの展開図は未検証。未対応の装飾や要素が省略される可能性がある。
- 次はグラフ各種と複合グラフ、展開図を実ファイルと照合し、内容の欠落検出を拡充する。既存Leanモデルの証明範囲と反例の状態は変更していない。
