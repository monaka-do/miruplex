# resave-1

Linux Chromium、release WASM。npm run build、python tools/demo.py の後に手元の資料で次を実行する。

    python tests/resave_local.py ORIGINAL.pptx RESAVED.pptx

cargo test --locked --offline ct5 は5件成功。合成資料 tests/typography_browser.py も成功。輪郭1ptを保ち塗りの後に輪郭を描画。合成画像は resave.png。

- 旧版 25/34 成功、失敗 16 17 24 25 27 29 30 33 34。旧公開版と同じ。
- 再保存版 35→38/53 成功（通常23、簡易15）。失敗 16 17 27 33 34 37 39 40 41 42 43 44 49 50 52。非表示48を含む。画像のグレー化、トリミング、楕円マスクなど18枚目は差が残る。
- CT-56/58 は25・26でパスの有効線幅、CT-59は単一ラベルを検査。非等方拡大時の線幅は幾何平均による近似。txXfrm がある単一の横書きランだけ計測幅が枠の130%以下なら圧縮を試す。しきい値は trial。
- CT-57 は18で SVG の文字と円を検査。PNG参照がある場合は既存の代替動作を維持。ない場合のみ最大64KiB、ルート以下512ノードまで、原点0の整数viewBox、長方形・円・単純文字の限定実装。汎用SVGや完全な字形一致、CT-53の代替同等性は未検証。
