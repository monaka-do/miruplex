# 表示品質の検証　quality-1

Linux の Chromium でビルド済みアプリを開き、各試験がメモリ上で生成する合成 PPTX をファイル選択から読み込んだ。解析情報の展開、ページ移動、SVG の座標・属性または画素の検査を行い、画面またはスライドを PNG で保存した。撮影寸法は各試験の viewport を参照。共有資料は収録していない。

|反例|判定条件|試験|撮影結果|
|---|---|---|---|
|CT-137|近似と代替を分け、理由別16件の上限とページ移動時の初期化を確認する。|[quality](../../tests/quality_browser.py)|[PNG](quality.png)|
|CT-138|段の高さ、タブ、右から左の段落、縦書きの配置を確認する。|[paragraph_layout](../../tests/paragraph_layout_browser.py)|[PNG](paragraph-layout.png)|
|CT-139|光彩と影、反射、面取り、金属のハイライト、3種類の文字変形を確認する。|[effects](../../tests/effects_browser.py)|[PNG](effects.png)|
|CT-140|星形と六角形の画像、タイル反転、6種の模様、グラデーション線を検査する。|[paint](../../tests/paint_browser.py)|[PNG](paint.png)|
|CT-141|直線の帯の位置、線端、独自の破線、曲線の接線を検査する。|[strokes](../../tests/strokes_browser.py)|[PNG](strokes.png)|
|CT-142|立体円、レーダー、バブル、積み上げ面の位置と量を検査する。|[plots](../../tests/plots_browser.py)|[PNG](plots.png)|
|CT-143|反転時の文字の向き、本文回転、正立、楕円の縦横比を確認する。|[transform](../../tests/transform_browser.py)|[PNG](transform.png)|
|CT-144|表スタイルと個別の文字色の優先順位、セル余白とグラデーションを検査する。|[quality](../../tests/quality_browser.py)|[PNG](table.png)|

[金属面の追加試験](metal.png)も実施した。再実行はリポジトリ直下で `python tools/verify.py rust build quality_browser paragraph_layout_browser effects_browser paint_browser strokes_browser plots_browser transform_browser`。

診断は文書由来の名前や URL を直接表示せず、固定の理由とパーツ別の数値 ID を使う。効果と塗りの参照は検査済みの内部参照に限定し、反射したリンクは操作対象から外す。テストは有限例であり、安全性の証明や全ての未対応要素の検出を意味しない。

厳密な透視投影、文字の輪郭変形、フォント置換、複雑な表スタイル、グラフの自動配置には差が残る。直線以外の複合線と4組を超える独自破線は代替表示。既存の画素一致試験は変更前から同一環境で28件とも基準との差があり、基準画像は更新していない。

## 回帰確認

Chromium 156.0.8078.79。変更前後のビルドを同じ環境で操作して撮影した28件のうち11件は一致、14件はステータス行のみの差。残りの `14-pie.png`、`18-exploded.png`、`projection.png` は円グラフの描画差を目視確認した。保存済みの基準画像に対する完全一致の結果と区別する。

自由曲線は座標と円弧を非等倍変換してから線を描く。Rust で円弧の半径と終点を検査した。表の試験には tableStyles.xml を欠損させたケースも含め、表のあるページでエラーを報告した後、次のページを表示できることを確認した。
