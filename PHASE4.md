# Phase 4 ｜ run08 左右の数値軸

[4枚目のChromium画面](evidence/screenshots/08-dual.png) ｜ [試験ログ](evidence/phase4-axes.txt)

下記手順の tests/charts_browser.py を実行する。合成PPTXに4枚目を追加。軸IDと交差軸の参照から左右を判別し、数値の最小・最大・主目盛り・逆順・単純な百分率を扱う。左は発電量0〜120 MWh、右は自家消費率0〜100%。2月の60 MWhと50%の位置が共に高さの半分、1月の80%が高さの8割であることを検証。左右の表示を系列名に付加。PowerPoint出力画像との比較は未実施。

CT-39の再現はfc7af78のdistを配信し、run08のテストを BASELINE08=1 で実行する。3枚目の軸要素と参照の両方を除去。修正版では通常実行により破損時のSVG保持を検査。追加で4枚目の第2軸ID不正を検査する。

試験範囲は共通カテゴリの左右2軸。範囲外データのクリッピング、対数、複雑な数値書式、軸タイトル・凡例の正確な配置、積み上げは未対応。主目盛り間隔が12区間を超える場合は試験上の制限により失敗。3D棒と円はPhase 4.5で対応予定。現段階では未対応エラーを確認。以下は以前の検証記録。

---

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
