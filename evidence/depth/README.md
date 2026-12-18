# 図形の押し出しと回転（shape-depth-1）

基点 98cbc46。対象は DrawingML の図形（T03、IN-02・03・04、RB-04）。合成資料を [tests/depth_browser.py](../../tests/depth_browser.py) で生成し、WASM から出力した SVG を検証して Chromium 156 で表示した。画面は 1440 × 1000、倍率 1、ファイル選択後にスライド部分を撮影し、次へボタンで2枚目に進んだ。図形は幅 182.4、高さ 124.8、押し出し 72（96 dpi の px）、照明は threePt の上方向。

| 項目 | 修正前 | 修正後 | LibreOffice 参照 |
|---|---|---|---|
| CT-108・109 | [プリセット](before.png) | [プリセット](depth.png) | [プリセット](reference.png) |
| CT-110 | [回転](rotation-before.png) | [回転](rotation.png) | [回転](rotation-reference.png) |

- CT-108　1枚目上段の左2個は同じ斜投影で matte と metal。旧版は固定の青い側面が材質で逆方向になった。両方の上面・右面が赤系で上面が明るく、楕円は緑系、青い角丸矩形には明示色の橙系の側面が出た。
- CT-109　左下の矩形は旧版で輪郭に段差があり、右下の正面投影にも厚みが出た。修正後の下段左3個は投影した単位三軸の長さの二乗がすべて 2/3（誤差 0.00001 未満）。矩形は2面、楕円・角丸矩形は曲面1個、回転のない正面投影は側面0個。斜投影の変位は押し出し量の 0.3 倍で近似する。
- CT-110　旧版では2枚目の8条件が同じ向きになった。緯度・経度・回転を組み合わせ、各図形の左上頂点と対応する背面の頂点を独立に3次元回転した値と照合。各座標の誤差は 0.01 px 未満。SVG の範囲外オフセットと非数値も拒否した。

## 再現方法

リポジトリ直下で `python tools/verify.py rust build depth_browser` を実行。Rust の対象3件とブラウザ試験に合格した。生成した資料と PNG はログと同じ実行ディレクトリの `target/depth/` にある。旧版は 98cbc46 の配布物と同じ内容のビルドで同じ入力操作を行った。修正後の WASM SHA-256 は `60be9d9b07bbf6a1820a924fd3d9425677e80064b6711a088a0f7a5491ccc5b3`。

参照は LibreOfficeDev 26.8.0.0.alpha0 で `soffice --headless --convert-to pdf depth.pptx`、続けて `pdftoppm -png -r 96 depth.pdf ref` で撮影した。下記はこのディレクトリで行う比較。白背景から図形を切り出し、共通面積を和集合の面積で割る。1枚目は 72.75% → 97.40%、2枚目は 65.66% → 97.49%。2ページの輪郭の参考値であり、色差や PowerPoint との一致率を示すものではない。

```python
import numpy as np
from PIL import Image

def mask(name):
    image = Image.open(name + ".png").convert("RGB").resize((1152, 576), Image.Resampling.BILINEAR)
    return np.asarray(image).min(axis=2) < 170

for prefix, current in [("", "depth"), ("rotation-", "rotation")]:
    reference = mask(prefix + "reference")
    for name in [prefix + "before", current]:
        actual = mask(name)
        print(name, (reference & actual).sum() / (reference | actual).sum())
```

## 残る近似

正面直交カメラだけが明示回転に対応。真横付近では前面の縮尺の絶対値を 0.1 以上に制限する。押し出し上限は従来通り 128 px。自由曲線とワイヤーフレームは最大12層の近似を維持する。透視投影、背面からの見え方、ベベル、材質・照明の厳密な光学計算、PowerPoint 実機や実資料との比較は未検証。既存の画像差分基準は更新していない。
