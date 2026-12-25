# A28　5方式の隔離比較

生成基点 d978b08 に本コミットの tools/rebuild/a28_compare* と a28_mask_cost.py の差分を適用。Chromium 156.0.8078.79、1440×900、DPR 1、原寸被覆の仮説に限りDPR 2。[条件と実測値](../../docs/rebuild/a28-compare.md)。製品の表示成功には含めない。

- `python -B tools/rebuild/a28_compare.py`。前景1・4枚目を実Readerで作成し、背景と合成。画像単独は白黒下地で照合。加工後の基準に全画素一致したSVG imageの1枚目を代表保存。[全出力・フォントのハッシュ](render/record.json)。
- `python -B tools/rebuild/a28_compare_layers.py`。整数境界の切り抜き、90度回転、前景の除去、色差し替え。遮蔽で赤、半透明で明るくなる部分と背面図形を1面に表示する合成対照を保存。[全出力・フォントのハッシュ](layers/record.json)。

![加工済み背景と前景の診断](render/image-1.png)

![合成順対照](layers/image.png)
