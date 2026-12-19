# Miruplex 引き継ぎ資料｜ISO/IEC 29500 と XSD の読み方

**用途**　Word・PowerPoint の閲覧エンジンを再設計する際に、構造を決める規則と表示を決める規則を調べるための要約。Excel と共通部品も概観する。会話履歴がなくても、このファイルから調査を再開できる。

**最初に押さえること**　OOXML 文書は、参照関係で結ばれた複数の部品から成る。XSD は各 XML 部品の文法を定める。画面に現れる内容を得るには、互換性分岐を選び、部品間の参照を解決し、書式・配置の意味を本文の規則に沿って決める。たとえば「入力欄の中に段落がある」と「段落の中に入力欄がある」では、同じ要素名でも許される子が異なる。

## 資料の範囲と版

| 資料 | 確認したもの | 扱い |
|---|---|---|
| ISO/IEC 29500-1:2026 | 第5版、英語、全3,154 PDFページ。以下の節番号は原則この版 | 主要箇所の要約。全条項の翻訳・適合性評価は含まない |
| ISO/IEC 29500-2、-3、-4 | Part 1 から見た役割と関連事項 | 各分冊の原本は今回未精査 |
| ISO 第5版の規定 XSD | 附属書A、表A.1の対応表と配布先 | 配布先で HTTP 403。ファイル本体と版差は未確認 |
| ECMA-376 第5版 XSD | 保存済みの Strict 21ファイル、Transitional 26ファイル | 以下の型・属性の具体例に使用。ISO 2026年版との一致は未保証 |

第6章は電子付属資料にも規定があると明示している。とくに属性の既定値や許される子要素には、スキーマを見なければ決められないものがある。**同じ「第5版」という表示だけで ISO と ECMA を同一視しない。**

## 規格の全体像

| 分冊 | 主題 | 読み手が判断すること |
|---|---|---|
| Part 1 | 基本事項とマークアップ言語。Strict の基準 | どの部品に何を格納し、要素・属性をどう解釈するか |
| Part 2 | Open Packaging Conventions（OPC） | 部品の名前、内容型、関連付け、パッケージへの格納 |
| Part 3 | Markup Compatibility and Extensibility（MCE） | 未知の拡張、無視可能な名前空間、代替表現の選択 |
| Part 4 | Transitional Migration Features | 旧形式からの移行に必要な追加・変更。VML などの扱い |

Part 1 第2章が参照する版は Part 2:2021 と Part 3:2015。Strict と Transitional は文書の適合区分で、ファイル拡張子からは区別できない。名前空間の違いに加え、構造や値の規則にも注意する。

### Part 1 を引く順序

- **第1～7章**　用語、外部データ、適合性。第7.1節は文書、第7.2節はアプリの適合性を扱う。Strict 文書には OPC 適合、本文の制約、MCE 処理後の対象部品の Strict XSD 妥当性が必要。読み手は少なくとも一つの適合区分の適合文書を拒否せず、処理する情報を規定の意味どおり扱う。機能別の対応率だけでは適合を判定できない。
- **第8～10章**　全体構造、パッケージ、拡張の解釈。**第11～16章**で各形式の部品、内容型、参照先、必須・任意の関係を調べる。
- **第17～23章**　個々の要素と型。Word、Excel、PowerPoint、描画の枠組み、描画部品、共有言語、カスタム XML スキーマ参照の順。
- **附属書**　A は規定の XSD、B は参考の RELAX NG。C の Word ページ罫線と D の表計算用定義済みスタイルは規定。E の図形・文字形状例と F の双方向文字は参考資料。

## ファイルを開いてからの構造解釈

### 部品と参照をたどる（第8.2節・第9章）

1. 典型的な ZIP 内の `[Content_Types].xml` から拡張子単位の既定型と部品単位の指定を読む。部品ごとの指定が優先される。
2. パッケージの `_rels/.rels` にある主文書への関連付けを探す。よくあるパスを固定せず、関連の種類と対象部品の内容型を照合する。
3. 例として `ppt/presentation.xml` の参照は `ppt/_rels/presentation.xml.rels` を引く。そこでの `slides/slide2.xml` は所有部品を基準に解決する。別スライドの同じ `rId1` は別の参照になり得る。
4. XML 部品と画像などのバイナリを区別する。外部参照と内部参照も区別する。外部資源を自動取得しないのは Miruplex の安全方針。

### 拡張と代替表現（第10.2～10.3節）

妥当性検証では規定の拡張処理を経た部品が対象になる。表示では対応する名前空間に応じて `mc:AlternateContent` 内の `mc:Choice` を順に調べ、`Requires` の条件を全て満たす最初の枝を選ぶ。該当しない場合は存在すれば `mc:Fallback` を使う。両方の図を描くと二重表示になる。未知の要素を一律に読み飛ばすと、無視できない拡張や、子だけを処理すべき場合を取り違える。

## XSD を読む手順

**要素の所属を確定する。** 接頭辞の綴りは任意なので、名前空間 URI とローカル名で識別する。既定名前空間は接頭辞のない属性には適用されない。要素の宣言を親の型から探し、同名のローカル宣言を混ぜない。

| XSD の構文 | 読み取る内容 | 実装時の注意 |
|---|---|---|
| `element`、`type`、`ref` | 要素の宣言、型、他の宣言への参照 | インポート先や匿名型も追う |
| `complexType`、`simpleType` | 子・属性のモデル、値の集合 | 列挙、範囲、パターン、リスト、共用型を確認 |
| `sequence`、`choice`、`all` | 指定順、選択肢、順不同 | 子の許可リストだけでは順序違反や排他性を判定できない |
| `minOccurs`、`maxOccurs` | 出現回数。省略時は双方1 | グループにも回数がある。`unbounded` は実行時の資源上限と別に扱う |
| `attribute`、`use`、`default`、`fixed` | 属性の必須・任意・禁止、既定値、固定値 | 明示値と省略を区別。書式の継承規則も本文で確認 |
| `group`、`attributeGroup`、`extension`、`restriction` | 共通定義、型の派生と制限 | 展開時は再帰参照を考慮。XML 型の派生と文書スタイルの継承は別の処理 |
| `any`、`anyAttribute` | 拡張を許す範囲 | 名前空間と `processContents` を確認。描画可能という意味はない |

### 一つの宣言からどこまで分かるか

ECMA Strict の `pml.xsd` では `CT_SlideIdListEntry` に `id` と `r:id` が両方必要。`ST_SlideId` の値域は 256 以上 2,147,483,648 未満。たとえば `<p:sldId id="256" r:id="rId7"/>` の前者はスライド識別子、後者は参照キー。型検査を通っても、参照先が存在し、スライドとして読めるかは別に検査する。以下の例では名前空間宣言を省略している。

## Word

### 規格上の構成と読み方

節番号は ISO/IEC 29500-1:2026 に従う。型名は ECMA-376 第5版の Strict 用 `wml.xsd` で照合した。両資料は版が異なる。以下の `w:` は WordprocessingML の名前空間を表す。

**文書を構成する部品（§11.2、§11.3、§17.2）**

パッケージの `officeDocument` 関係から主文書部品（§11.3.10）を特定する。主文書の `w:document`（`CT_Document`）内の `w:body`（`CT_Body`）に本文を置く。スタイル定義（§11.3.12、`CT_Styles`）と番号定義（§11.3.11、`CT_Numbering`）は別部品で、主文書からの関係をたどる。ヘッダー・フッター、脚注・文末脚注、コメントにも独立した部品がある。本文だけを走査すると、それらの文字や配置を復元できない。

**段落と文字（§17.3、§17.6）**

段落 `w:p`（`CT_P`）の中で、共通の文字書式を持つまとまりが `w:r`（`CT_R`）、文字列が `w:t`（`CT_Text`）。`w:pPr` は段落の配置や間隔、`w:rPr` は文字書式などを指定する。段落のプロパティ内にある `w:rPr` は段落記号に作用する。空白保持には `xml:space`、改行・改ページ・段区切りの区別には `w:br/@w:type` が関わる。節の設定は途中の節では末尾段落のプロパティ、最終節では本文末の `w:sectPr` に置く（§17.6.17–18）。

**書式と番号（§17.7.2–3、§17.7.4.3、§17.9）**

書式は文書既定、表、番号、段落、文字、直接指定の順に適用する。太字や非表示などの反転属性では直接指定が優先する。直接指定がなければ、同じ種類のスタイル内では適用先から `w:basedOn` を親へたどり最初の明示値を採る。文書既定が真なら真、それ以外は表・段落・文字の各有効値のうち真が奇数個なら真になる。

番号付けは `w:numPr`（`CT_NumPr`）の `w:numId/@w:val` から番号インスタンス、さらに `w:abstractNumId` から抽象定義を参照する。直接指定の階層は `w:ilvl` で選ぶ。段落スタイル内の指定ではその `w:ilvl` を使わず、抽象定義の各階層と `w:pStyle` との対応で選ぶ（§17.3.1.19、§17.9.23）。

**表と構造化文書タグ（§17.4、§17.5.2.29–38）**

表 `w:tbl`（`CT_Tbl`）の行は `w:tr`（`CT_Row`）、セルは `w:tc`（`CT_Tc`）。`w:tblGrid` の列に対し `w:gridSpan/@w:val` が占有列数を指定する。縦結合 `w:vMerge` は開始と継続を区別し、同じ範囲の列を占める。

`w:sdt` は位置によって `CT_SdtBlock`、`CT_SdtRow`、`CT_SdtCell`、`CT_SdtRun` のいずれかになる。制御設定の `w:sdtPr` と保存内容の `w:sdtContent` を区別する。次の例は行内でセルを包む場合の抜粋。表の列数を求める際、このセルも2列分を占める。

```xml
<w:tr>
  <w:sdt><w:sdtContent>
    <w:tc>
      <w:tcPr><w:gridSpan w:val="2"/></w:tcPr>
      <w:p><w:r><w:t>会場</w:t></w:r></w:p>
    </w:tc>
  </w:sdtContent></w:sdt>
</w:tr>
```

### 実装上の提案

親の型と子の位置を組にして解釈する。書式の継承、変更履歴（§17.13）、フィールドの命令と保存結果（§17.16）を解決してから表示用の文字列を作る。XSD による構造検査と、非表示文字の除外・表の列位置などの意味を確かめる試験を分ける。

## PPTX

### 規格上の構造と表示の意味

節番号は ISO/IEC 29500-1:2026 に従う。型名は ECMA-376 第5版の XSD（pml、dml-main、dml-chart、dml-diagram）で照合した。以下の p は PresentationML、a は DrawingML 本体、c はグラフ、dgm はダイアグラム、r は文書内のパーツ間参照を表す。接頭辞の綴りは任意で、Strict と Transitional では名前空間 URI が異なる。

**スライド順と参照**（§13.3.6、§13.3.8–10、§19.2.1.26、33–34、39）

プレゼンテーション本体の p:presentation（CT_Presentation）は p:sldIdLst にスライドを順に列挙する。各 p:sldId（CT_SlideIdListEntry）の id はスライド識別子、r:id は本体を起点とする関係の識別子。例えば先頭の `<p:sldId id="300" r:id="rId7"/>` が関係定義を通して slides/slide3.xml を指せば、そのパーツが先頭になる。p:sldSz の cx、cy は共通の幅と高さを EMU で表す。1 インチは 914,400 EMU。

**図形ツリーと継承**（§19.3.1.7、36、38–39、42、45、52）

p:sld（CT_Slide）から関係をたどると、レイアウト（CT_SlideLayout）、さらにマスター（CT_SlideMaster）に至る。各層が p:cSld 内に p:spTree（CT_GroupShape）を持ち、同じツリーでは後の図形ほど前面に重なる。p:ph（CT_Placeholder）の type は用途、idx はレイアウト変更時などの照合に使う。文字書式にはマスターの p:txStyles にあるタイトル・本文・その他の区分や段落レベルが関わる。配色は p:clrMap と下位層の p:clrMapOvr でテーマ色への対応を決める。showMasterSp はマスター図形の表示を制御する。

**形状・文字・座標**（§19.3.1.22–23、51、§20.1.7.1–2、5–6、§20.1.9.8、18、§21.1）

p:sp の p:spPr に定義済み形状 a:prstGeom または自由形状 a:custGeom、塗りや線を指定できる。p:txBody（a:CT_TextBody）は段落 a:p の中にラン a:r と文字列 a:t を持てる。グループ p:grpSp は再帰的に図形を含む。a:CT_GroupTransform2D では子座標の原点 chOff と範囲 chExt を親座標の off と ext に写す。回転・反転がなく、横方向の chOff が 10、chExt が 100、off が 50、ext が 200 なら、子の x=30 は親の x=90 に移る。

**表・グラフ・ダイアグラム**（§19.3.1.21、§21.1.3.13–16、§21.2.2.26–29、120、145、§21.4.2.22）

p:graphicFrame 内の a:graphicData は uri で内容の種類を示す。表 a:tbl（CT_Table）は列定義と行からなり、セルの gridSpan・rowSpan が結合範囲、hMerge・vMerge が結合の継続を示す。フレーム内の c:chart（CT_RelId）は別パーツを参照する。参照先の c:chartSpace 内の c:chart（CT_Chart）は c:plotArea にグラフ種別ごとの系列を持ち、数値参照には保存時の値を c:numCache に保持できる。dgm:relIds（CT_RelIds）はデータ・配置・スタイル・配色の各パーツへの関係を束ねる。

### 実装への提案

パーツの参照解決、親要素と名前空間に応じた型判定、継承値の決定、座標変換、描画を分ける。同名の c:chart で参照と実体を区別できるか、入れ子のグループで変換が重複しないかを個別に試験する。

## Excel と共有部品

### 表計算（第12章、第18章）

ブックのシート一覧から関連付けをたどって各シートへ進む。ワークシートの `sheetData` → `row` → `c` がセルの中心になる（§18.3.1.80、73、4）。省略セルがあるため、番地があるときは並び順だけで列を割り当てない。

ECMA Strict の `sml.xsd` の `CT_Cell` は任意の子を `f`、`v`、`is`、`extLst` の順で定義する。`t` の既定値は数値の `n`、スタイル索引 `s` の既定値は0。たとえば `<c r="B2" t="s"><v>3</v></c>` は共有文字列テーブルの0始まりの索引3を指す（§18.4.9）。`f` は数式、`v` は値で、数式に付いた保存結果は再計算の結果と常に一致する保証がない（§18.3.1.40、96）。数値の日付表示には表示書式とブックの日付基準が必要になる。

### 部品横断の規則

第14章の DrawingML はスライド以外にも登場する。画像本体の参照、画像の切り取り、配置先の座標とアンカーは別々に調べる。第15章および第22章には数式、文書プロパティ、参照や単純型がある。数式の分数は分子・分母の構造を持つため、文字列の連結では配置を復元できない。第23章のカスタム XML スキーマ参照は OOXML 本体を規定する附属書Aのスキーマと区別する。

## 附属書Aとスキーマの早見表

ISO 第5版の表A.1（規格本文 p.3015）の区分で整理。手元の ECMA Strict に同名の21ファイルがある。ファイル名の一致は内容の一致を保証しない。

| 節 | XSD ファイル名 | 調べる対象 |
|---|---|---|
| 17、18、19 | `wml.xsd`、`sml.xsd`、`pml.xsd` | 文書、表計算、プレゼンテーション |
| 20.1、21.1 | `dml-main.xsd` | 図形、文字、表、色、座標変換 |
| 20.2、20.3 | `dml-picture.xsd`、`dml-lockedCanvas.xsd` | 画像、ロックされた描画領域 |
| 20.4、20.5 | `dml-wordprocessingDrawing.xsd`、`dml-spreadsheetDrawing.xsd` | 文書・シートへの配置 |
| 21.2、21.3、21.4 | `dml-chart.xsd`、`dml-chartDrawing.xsd`、`dml-diagram.xsd` | グラフ、グラフ内の描画、図解 |
| 22.1、22.2、22.3 | `shared-math.xsd`、`shared-documentPropertiesExtended.xsd`、`shared-documentPropertiesCustom.xsd` | 数式、拡張・カスタムプロパティ |
| 22.4、22.5 | `shared-documentPropertiesVariantTypes.xsd`、`shared-customXmlDataProperties.xsd` | 値の型、カスタム XML データ属性 |
| 22.6、22.7 | `shared-bibliography.xsd`、`shared-additionalCharacteristics.xsd` | 文献、追加特性 |
| 22.8、22.9、23 | `shared-relationshipReference.xsd`、`shared-commonSimpleTypes.xsd`、`shared-customXmlSchemaProperties.xsd` | 関連付け参照、共通単純型、スキーマ参照 |

手元の Transitional には同名群に加え、`vml-main.xsd`、`vml-officeDrawing.xsd`、`vml-presentationDrawing.xsd`、`vml-spreadsheetDrawing.xsd`、`vml-wordprocessingDrawing.xsd` がある。例として Word の名前空間は Strict では `http://purl.oclc.org/ooxml/wordprocessingml/main`、Transitional では `http://schemas.openxmlformats.org/wordprocessingml/2006/main`。

## 次のチャットへの引き継ぎ

**前提**　Miruplex の閲覧機能を再設計するか検討中。全面刷新は未決定。比較対象は `fix/word-template-controls` の `19489ebce232850e54042b0da81888b4daabd703`。以下は開発上の記録・提案であり、規格の要求ではない。

- ZIP・XML の資源制限は `src/package.rs`、部品の参照解決は `src/opc.rs` にある。Word は `tests/word/reader.rs` の独立した試作。PPTX は `src/pptx.rs` と `src/pptx/render.rs` を確認する。
- Word の合成試験では本文直下で段落を二重の入力欄に包むと本文が欠落した。段落内のランを包む場合は16段で取得でき、17段で上限に達した。いずれも当該実装の挙動。PPTX は二重グループの既存試験に合格したが、未選択の互換分岐や異なる名前空間から誤って図形を拾わないかは別途確認が必要。
- 従来の構造網羅率は ECMA の要素名等に対する静的な参考値。親子孫は隣接する2組から推定した候補。2026年版本文の適合率は未算出。
- 再開時は、まず正式な XSD の入手と差分確認を行う。次に「版・部品・親の型・名前空間 URI・要素名・属性・節・期待結果・実装箇所・試験」を一つの規則として記録する。Word の入力欄4配置と PPTX の表・グラフを最初の比較対象にする案がある。コード変更・デプロイは今回の範囲外。

### 出典と再入手

1. 利用者提供の `ISO_IEC_29500-1_2026(en).pdf`。ISO/IEC 29500-1:2026, Fundamentals and markup language reference。元ファイルの MD5 は `7649811b85ab2643628e08f97ac97ab6`（同一ファイル確認用）。原本は利用者の Google Drive にあり、要約には同梱していない。
2. [Part 1 第5版附属書Aの公式配布先](https://standards.iso.org/iso-iec/29500/-1/ed-5/en/)。規定の XSD と参考ドキュメントを取り違えない。
3. [ECMA-376 第5版の参照ミラー](https://github.com/QtExcel/ecma-376-5th/tree/6c1a7f9cac8d3ca0a1713dcfbcb59de2a82bb3aa/ECMA-376)。コミット `6c1a7f9cac8d3ca0a1713dcfbcb59de2a82bb3aa` の `OfficeOpenXML-XMLSchema-Strict` と `OfficeOpenXML-XMLSchema-Transitional` を使用。現環境では `/workspace/scratch/ecma/ECMA-376/` 配下。
4. この文書の作業ツリー内の場所は `docs/OOXML-HANDOFF.md`。同じ作業環境では `/workspace/` 直下の `Miruplex-architecture-review.md`、`ISO29500-2026-index.xlsx`、`Miruplex-OOXML-structure.xlsx` も参照可能。新しい環境へ移るときは本資料を持ち出すこと。節索引は機械抽出であり、最終判断は原典で行う。
