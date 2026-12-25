# A28 固定遮蔽マスク比較

基点4ed26c7＋本コミットの実験差分。Chromium 156.0.8078.79、1440×900、DPR 1（マスク準備のみDPR 2も使用）。`python -B tools/rebuild/a28_bitmap.py --worker --fixed-mask` で新規と継続を交互に測定し、2回のRAF後に撮影。1枚目の継続Bitmapを代表掲載。加工後の参照とは481画素、最大1階調差。原本の表示には含めない。

[測定条件・結果・限界](../../docs/rebuild/a28-compare.md) ／ [出力とフォントの指紋](record.json)

![1枚目の継続Bitmap比較](bitmap-1-1.png)
