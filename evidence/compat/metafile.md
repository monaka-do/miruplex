# metafile-1

Linux Chromium、Rust 1.85.1。CT-64〜66。個人資料は配布しない。

- cargo test --locked --offline metafile は3件成功。切り詰め、壊れた長さ・ハンドル数・終端・宣言数、不明命令、状態スタック、累積点数を検査。
- python tools/verify.py metafile_browser は成功。合成画像 metafile.png の左右は拡張子が共にwmf。EMFの円とWMFの多角形を確認。不正な長さで失敗し直前のSVGを保持。
- npm run build と python tools/demo.py の後、python tests/resave_local.py ORIGINAL.pptx RESAVED.pptx。旧版27/34、保存版50/53。43の両画像の3色と曲線、44の表画像・アイコン・文字を検査。PDF目視照合で形状と文字の位置に小差あり。33・34・42は未対応。

静止画の試行実装。対象拡張子で抽出後、EMFまたはPlaceable WMFのヘッダーを検査。多角形、塗り、単純な線、EMFパスと横書き文字、一部の32bitアイコンを再構築。OLEはプレビューのみ。一般のWMF、EMF+専用描画、複雑なクリッピング・座標変換・フォント再現は対象外。境界は頂点クランプの近似。未知の描画命令は失敗。メタデータは実行しない。

暫定制限はスライド内でメタファイルの展開量累計2MiB、処理点数32768。画像ごとに8192レコード（ヘッダーを除く）、512ハンドル、保存状態32段。アイコンごとに128×128、1024色まで。一般資料での最適値は未確定。

ローカルrelease WASM、各ページ別インスタンスでopen_deck後にinspect_slideを反復。memory.buffer.byteLengthのMiB換算。ブラウザ・描画用DOM・画像復号・JSヒープ・ピークRSSは含まない。

|ページ|開いた直後|1回後|10回後|100回後|SVGバイト数|
|---|---:|---:|---:|---:|---:|
|43|2.6875|2.75|2.75|2.75|10608|
|44|2.6875|2.9375|3.125|3.125|70038|
