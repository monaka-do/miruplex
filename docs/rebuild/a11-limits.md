# A11　固定上限の棚卸し

基準は A10 の `a677c2c`。以下は **変更前** の値。3形式が通る詳細読み込みを中心に、`src/rebuild/src/` と `web/rebuild/` の入力・反復・保持・描画を止める条件を調べた。仕様の列挙値や色・角度等の表現範囲、テスト専用の定数は集計対象外。実装箇所は基準版のファイル名と関数名または識別子で示す。1 KiB は 1024 B、1 MiB は 1024 KiB。

## 値の由来

- **規格**　ISO/IEC 29500-2 §7.3.6 の 65535 B は中央ディレクトリの個々のファイルヘッダーの制約。ZIP の項目数、部品名の長さ、スライド枚数に適用する値ではない。ZIP32 の個数欄の幅から安全な件数を導くこともできない。[A0 の規格・Office の照合](release/loading.md)を参照。
- **製品の実装条件**　以下の値は、個別に記したものを除き設定理由となる実測分布や計算式が未確認。表の「目的」は何を抑制するかを示す。試験で境界を再現できても、その数値が必要十分とは限らない。
- **履歴**　`git log -S'entries: 48' -- src/rebuild/src/package/archive.rs` の初出は `1f781a2`。[R2 の試作](release/package.md)に同じ値がある。`26dd6ee` で詳細経路の入力・部品・展開バイト数を変更した際も、件数は Rust の構造体更新で継承した。CT-231 は48件で OPC に進み49件で ZIP 停止する対照。51件の合成 PPTX が止まるのは展開前の件数検査（S01）。入力サイズ・スライド数から件数の上限を拡大する根拠はない。

## 読み込みと構造

|対象・目的|基準版の境界と適用単位|実装箇所|
|---|---|---|
|詳細 ZIP の入力・展開先の確保|入力16 MiB、メタデータを含め48件、名前192 B、展開合計24 MiB。各部品2 MiB、例外は .jpeg / .bin / .xlsx の16 MiB。.jpg は例外外|[office.rs](../../src/rebuild/src/package/office.rs) read_with / read_record、[package.rs](../../src/rebuild/src/package.rs) unpack_record / decode|
|個別の比較用経路|[archive.rs](../../src/rebuild/src/package/archive.rs) EXPANDED は入力1 MiB、48件、各512 KiB、計2 MiB。package.rs の unpack は1 MiB、12件、各256 KiB、計768 KiB|詳細経路と異なる予算で比較試験を保つ|
|XML の字句・構造・文字列|順に入力、深さ、要素数、1要素の属性数、正規化値合計。Types と各 .rels は64 KiB / 12 / 128 / 24 / 64 KiB。本文等は2 MiB / 64 / 4096 / 64 / 512 KiB、Word の styles と stylesWithEffects は12000要素。すべて部品単位|package.rs metadata、[document.rs](../../src/rebuild/src/package/document.rs) parse_limited、office/extended.rs parse。[xml.rs](../../src/rebuild/src/xml.rs) の合成用既定値1 MiB / 128 / 16384 / 256 / 1 MiBと区別|
|互換処理と保持木|MCE のスコープ・フレーム128、指令トークン1024。Word 補助部品ルートの Ignorable も1024。選択木は文書合計32768単位（要素・属性等の計上分）。互換試行の定義は6件と超過検出用の1件|mce.rs、office/extended/word_aux.rs、office/extended.rs left、office.rs node、office/compat.rs MAX_DEFS|
|Word 段落・表・配置|段落直下512子、本文16384 B・出所1024、セル内段落の連結にも制限。スタイル連鎖24、表64列・256行。明示区切りの論理ページ16、論理ページ4096ブロック、高さ64枚分|office/story.rs、story/styles.rs、story/table.rs、story/table/direct.rs|
|Excel の集計と配置|ブック4096セル・文字列256 KiB、シート256結合域、シート名 UTF-16 で31単位。行1048576・列16384は座標対応範囲。配置の offsets は行側でも終点16384、累積4096 px|office/book.rs、book/grid.rs、book/value.rs、sheets.rs|
|PowerPoint の配置|ページ4096項目、文字サイズ512 px。スライドの列挙前にも共通の ZIP・XML 制限が効く|office/deck.rs。図形寸法などのスキーマ値は deck/grammar.rs で別に扱う|

## メディア・描画・実行環境

|対象・目的|基準版の境界と適用単位|実装箇所|
|---|---|---|
|画像の復号と再使用|画像検査は512 KiB、各辺4096 px、面積2²⁰ px。DocumentPixels は累積4×2²⁰ px。画面ごとの Screen は再使用を含め32件、計512 KiB、計2²⁰ px|[office/media.rs](../../src/rebuild/src/package/office/media.rs)、office.rs、office/placements.rs|
|デコーダー内部の割り当て|JPEG はスキャン64、復号バッファ CMYK 4 MiB・他3 MiB。PNG は展開見積4 MiB＋8192 B、ライブラリ予算8 MiB、出力バッファ4 MiB|office/media.rs。これらは各検査の上限で、全処理での実測ピークとは異なる|
|配置結果の検査|簡易 Word・Excel は960×720 px。詳細経路はページ各辺24〜4096 px、面積2²³ px。文書合計4096項目・文字列256 KiB・4096行。影はページ64件、変位各軸256 px、半径64 px、面積合計2²⁴ px|office/word.rs、office/sheets.rs、office.rs validate|
|WASM 境界と転送|線形メモリ64 MiB はリンク時の強制上限。モジュール8 MiB、入力1 MiB（詳細16 MiB）、出力1 MiB、エラー文字列1024文字|[build.sh](../../tools/rebuild/build.sh)、[wasm.rs](../../src/rebuild/examples/wasm.rs)、drawing.rs、[worker.ts](../../web/rebuild/worker.ts)|
|待機・実行・解放|Reader は256 MiB の論理予算で同時実行1件。コピー前に入力と1 MiB の大きい方を予約し、実行前に121 MiB を追加。内訳は WASM 64、モジュール8、転送等15、表示32、テンプレート2 MiB。実行タイマー30000 ms。別の簡易経路は reserved で122 MiB ずつ管理|[view.ts](../../web/rebuild/view.ts) reservation / managed / dispatch。予約額は推計で、ブラウザ全体の RSS や待機込みの最大応答時間は保証しない|
|ブラウザ側の再検査と描画|UTF-8 で1 MiB、4096項目、256 KiB の文字、4096行、画像・影の面積等を再検査。画像ベクトル化は32768ラン・4096色。Word の改ページは64断片|view.ts validateSection、itemLimit、runs、fragments|

## 件数を動的にした後も残る境界

ZIP で受理した後、Types または .rels が128要素を超えると OPC で停止し得る。したがって ZIP の件数試験と、文書の読み込み・表示を分けて判定する。展開量は割り当て前に引き、展開結果の長さ・消費した圧縮長・CRC を確認する。名前や管理構造の保持、XML の一時領域、画像復号、画面描画は展開バイト数だけで説明できない。規格の妥当性、論理予算の保存、実機での安全余裕はそれぞれ別の確認を要する。
