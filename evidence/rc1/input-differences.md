# R1補助調査　R2の入口で停止する13件

対象は [初版の合成10件](../../tests/fixtures/rc0/truth.json) と [早期3件](../../tests/fixtures/rc0/early.json) の指定SHA-256に一致したZIPだけ。実資料・試験入力・製品コードは変更していない。調査時の [package.rs](../../src/rebuild/src/package.rs) のSHA-256は `6a9d23f39f86bdd45bcfd4b6767f3307ee178088e1f774a720a454860bed50fd`。行番号はこの版に対応する。

## 現時点の実測と次の制約

既存のホスト検査器 `target/rebuild-vertical/debug/examples/inspect`（SHA-256先頭16桁 `2cc4c06601db57dd`）へ入力を標準入力で渡し、`package` モードで最初の結果を読んだ。ZIP中央・局所ヘッダー順、末尾位置、ファイル名の一致、フラグ、通常ファイル種別、圧縮方式、余分な領域の有無、CRCを Python の構造読取と ZipFile で別に照合した。13件とも名前の区切り・各区間のASCII字種、文字数、圧縮形式に問題は見当たらない。下表の「次」は現行ソースで処理順を追った予測。上限を書き換えて再実行した結果ではない。

|資料|項目数|合計展開バイト|最初の実測|件数だけ緩和した場合の次の制約|
|---|---:|---:|---|---|
|四半期 DOCX 原本・変種|24|863325・863350|limit|8番目の docProps/thumbnail.jpeg|
|四半期 XLSX 原本・変種|11|32086・32129|unsupported|現状で既に型宣言の core.xml に到達|
|四半期 PPTX 原本・変種|46|148094・148108|limit|5番目の docProps/thumbnail.jpeg|
|examples/plan.docx|17|830835|limit|8番目の docProps/thumbnail.jpeg|
|examples/tracker.xlsx|10|20089|unsupported|現状で既に型宣言の core.xml に到達|
|examples/meeting.pptx|38|103761|limit|5番目の docProps/thumbnail.jpeg|
|CT-176/title.pptx|40|96886|limit|35番目の ppt/printerSettings/printerSettings1.bin|
|early/plan.docx|17|37545|limit|8番目の docProps/thumbnail.jpeg|
|early/tracker.xlsx|10|11556|unsupported|現状で既に型宣言の core.xml に到達|
|early/meeting.pptx|38|38708|limit|5番目の docProps/thumbnail.jpeg|

- `unpack`（509–512、562–565、593–598、607–611）は入力1 MiB、12項目、各部品256 KiB、合計768 KiB。XML・rels以外の末尾を拒否する。早期3件の最大部品は順に10,939、6,994、9,395バイト。現状の展開量上限内である。一方、初版DOCX3件の styles.xml は349,458または350,228、stylesWithEffects.xml は438,131バイトで個別・総量の双方に抵触する。早期群だけの結果から全資料の上限を決めない。
- `manifest`（224–255）は Default に xml・rels しか認めず、Override から `application/vnd.openxmlformats-officedocument.` を取り除く。全XLSXの型宣言は Default 2件、app.xml、続いて core.xml の順。この4件目の型は `application/vnd.openxmlformats-package.core-properties+xml` で、現行の接頭辞条件で unsupported。XLSXに非XMLバイナリ部品は存在しない。DOCX・PPTXも同じcore型を持ち、先にjpegまたはbinのDefaultで止まる。さらにDOCXには `application/vnd.ms-word.stylesWithEffects+xml`、四半期にはPNG、四半期PPTXには埋め込みXLSXのDefaultがある。
- `target`（71–93）は関係先にも .xml を要求する。ZIP名だけ拡張しても non-XML へのリンクが通らない。`only_link("")`（310–313、482）はルート関係の総数を1に制限する。実際は officeDocument が1件、core・appが各1件、DOCX・PPTXは更にthumbnailが1件。主部品の一意性と全関係の総数を分けて扱う必要がある。

## 形式ごとに残る構文差

1. **Excel**　`workbook`（352–374）は根の直下に sheets が1つ、その中に可視sheetが1つ、他の子なしと仮定する。初版の3件は fileVersion、workbookPr、bookViews の後に sheets、続いて definedNames と calcPr がある。四半期は2シート。早期版の内容は1シートだけだが、worksheetを解決後に theme・styles・sharedStrings の3本が残るため372行で失敗する。初版trackerの共有文字列の xml:space と補助XSDの版差は [初版期待表](../rc0/truth.md) に従う。今回の package/unsupported の原因とは別。
2. **Word**　490–494行は主文書だけ取得し、501–503行で他部品と型の残りを拒否する。早期にも document.xml.rels の8本（styles、stylesWithEffects、settings、webSettings、fontTable、theme、customXml、numbering）と customXml/item1.xml から itemProps1.xml への関係がある。item1.xml はDefault型の対象。初版の四半期にはさらに上下部品と内部画像の参照があり、所有者別にIDを解決する必要がある。
3. **PowerPoint**　早期版の主部品はすでに単一スライド、所定寸法。presentation.xml.rels の7本のうちマスターとスライドの2本を消費した後も printerSettings、presProps、viewProps、theme、tableStyles が残る（452–458行）。slide1 の関係先は **slideLayout7**。マスターの一覧は11件、関係はレイアウト11本とthemeの1本で、単一要素しか読まない `reference`（382–401、417行）と残本数制限（423行）に抵触する。使用している7番目と全11件の戻り先を確認する。主部品とマスターから同じthemeへ到達するため、1回の取得で索引から消す方式では再参照を扱えない。
4. **初版PPTX**　presentation には saveSubsetFonts、autoCompressPictures と defaultTextStyle がある。sldSz はtype付き。CT-176は2枚、四半期は3枚。meetingと四半期のcxは12,192,000で固定値9,144,000と相違。マスターは各350要素で `metadata` の128要素上限も超える。四半期のchartでは最後に軸IDの不正を検出する必要がある。上流で上限や未対応の理由で拒否しても期待拒否の合格にはならない。

## 後段の単体検査と進め方

`inspect Transitional ROLE` に同じZIPから対象XMLを未変更で渡した。早期版は Document 1、Worksheet 1、Slide 1、Layout 11、Master 1、Theme 1 の計16件が全て ok。初版10件の同じ役割は Document 3、Worksheet 5、Slide 9、Layout 44、Master 4、Theme 4 の計69件が全て unsupported。これは [検査器](../../src/rebuild/examples/inspect.rs) が単一部品の L1/L2 だけを判定した結果。文書の読込成功・継承・描画・安全性は未判定。

R2では件数、拡張子、型・所有関係、多重度、全体閉包を別に検査する。必要な型と関係を限定し、補助部品の整形式、資源予算、曖昧参照、重複、外部取得の禁止を維持する。未消費の部品や関係を一律に捨てない。拡張子だけで許可せず内容型と関係先の整合を確認する。画像・印刷設定・埋め込みブックを実行せず、文書内の不活性な資源として保つ。3件の早期成功が10件の初版合格に置き換わることはない。
