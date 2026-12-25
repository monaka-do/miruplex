# A28　PNG背景と前景の分離試験（CT-367）

[成果①](a28.md)の途中。3116ca7 の `python -B tests/rebuild/a28_background.py` は背景の正例が invalid、拒否3群は成功。画像の関係を図の中だけで探していた。

ISO/IEC 29500-1 の CT_CommonSlideData、CT_Background、CT_BackgroundProperties、CT_BlipFillProperties と画像部品 §15.2.14 に従う。
Transitionalの詳細経路でスライド直下の p:cSld/p:bg/p:bgPr/a:blipFill をたどり、a:blip の r:embed を同じ所有者の内部画像関係に結ぶ。deck/grammar.rs と slide_picture.rs で全面伸長、無補正に限定。表示中のスライド・レイアウト・マスターに重なる図形がない場合だけ全画面の画像項目にする。
deck.rs と media.rs で部品ごとにRGB8のチャンク・CRCを確認。初回レビューで判明した所有者ごとの予算確認前の復号を撤回し、office.rs の prepare_pictures で配置課金後に復号。原寸・画面・転送の上限、外部参照、透過・付加情報、被覆の拒否を維持。

- `python -B tests/rebuild/a28_background.py` は7試験成功。厳密読み込み、同一部品の2枚での再利用、互換時の警告、参照元、画像破損・透過・付加情報・外部・隠しスライド・前景等を検査。[Chromiumでの全画素検査](../../evidence/a28-background/README.md)も成功。いずれも合成対照。
- `python -B tools/rebuild/load_summary.py --compatible tests/fixtures/office-testset` とオプションなしの結果は変更前とバイト一致。互換5/12、厳密3/12。未編集8042790fは部品33でStructure.limit。33だけ小型化すると34、34だけなら33。両方を小型化した診断コピーでは参照を解決し、部品13 +480で前景のある背景を拒否。旧版の[参照未解決の診断](a2828-adoption.md)は3116ca7の作業ツリーで同版のofficeをビルドし `python -B tools/rebuild/a2828_admission.py` で再生。現行の4条件は test_original_and_small_copy で検査する。
- `python -B tools/rebuild/a28_foreground.py` は固定ハッシュの診断コピーだけから背景と関係を外す。位置はコピー内のバイト。原本を書き換えず、本文やURLを記録しない。

|枚|部品と停止|後続の調査・必要な処理|
|---|---|---|
|1|13 +797 p:txBody|複数段落と半透明矩形の重なり|
|2|17 +2294、+13491 a:buNone|段落後間隔、同一pPrの重複18個、8段落、箇条書きの倍率・フォント・記号と幅、角丸矩形の枠と塗り|
|3|21 +2231 p:txBody|複数段落と半透明の破線楕円|
|4|25 +1148 a:outerShdw|塗りなしの文字枠の影と半透明矩形|

前景の構造を縮退した後も各ページに配置停止。さらに図形を除いた対照だけ配置4枚、描画未実施。原本の達成数には加算しない。重複設定は既存P-DUP-PPR-01の範囲外。
原寸2,073,600画素の行処理の課金判断、[CT-365](a2828-png.md)の部分被覆で隠れた色を漏らさず可視色を保つ検証と実経路の資源精算、前景の実装、既存10枚との再照合が残る。互換規則の拡張や上限変更は行っていない。
