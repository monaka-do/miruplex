# 合成 PPTX の表題継承　判定契約案

[5層契約 1.2](layers.md) と [縦断試作](vertical.md) の拡張。ISO/IEC 29500-1:2026 本文と、補助資料 ECMA-376 第5版の Strict・Transitional 両 XSD を区別する。以下の仮説は合成入力の判定用で、一般の PowerPoint の表示や規格適合を保証しない。

## H1　部品と構造

- §§13.3.8–10、14.2.8。Slide（S）→ Layout（L）→ Master（M）は暗黙関係、M → L は明示関係。Presentation からの S・M への明示関係も照合する。試作は各1部品。参照元別の ID・関係型・内部宛先・部品型・根を確認し、正当な往復を許す。M の暗黙関係先 Theme（T）は0または1。§13.3.10 の Theme の参照番号 14.2.7 は Table Styles を指すため、Theme 本体の §14.2.8 に従う。Presentation の Theme で代用しない。
- 両語彙の `pml.xsd`（EG_TopLevelSlide、EG_ChildSlide）と `dml-main.xsd`（CT_ColorMapping、CT_ColorMappingOverride、CT_BaseStyles、CT_ColorScheme）を照合。M の `p:clrMap` は必須。S・L の `p:clrMapOvr` は各0または1で、存在すれば下表の2種類の子からちょうど1つ。色表は12属性すべて必須。T は `a:theme/a:themeElements` 配下に `clrScheme`（12色を規定順）、`fontScheme`、`fmtScheme` を要求する（§§20.1.6.2・9・10）。L2 は部品ごとの展開名・順序・排他・必須性・型を検査し、未対応と不正を分ける。

## H2　表題の対応と値

§§19.3.1.36・38・39・42–44、19.7.10。各 `p:sp` の `p:ph` の type は内容種別、idx はテンプレート適用・レイアウト変更時の対応に使う。両 XSD の CT_Placeholder の既定は type が obj、idx が0。title は S・L・M に置ける。ctrTitle と obj（type 省略を含む）は S・L に限り、M では列挙型を通っても意味上不正。S・L の obj は表題試作の対象外。本文から静的表示時の照合手順や全属性の優先順位までは確定できない。

**試作仮説**　S と L は表題各1個で同一 type（title 同士または ctrTitle 同士）、M は空または title 1個。ctrTitle の組も M の title と結ぶ。存在する全枠の実効 idx の数値が等しい場合だけ採用する。省略と明示0は照合上等しく出所は異なる。M だけの idx 違いも含め、不一致・多重・対応不能なら子の値が揃っていても停止する。S の本文だけを1回表示し、親の案内文は渡さない。`show="0"` は表示抑止。

**試作仮説**　`p:spPr` 内の位置 `a:xfrm/a:off`、寸法 `a:xfrm/a:ext`、形状 `a:prstGeom`（rect）、塗りの4項目を独立に S → L → M の順で探す。各項目は最初の明示指定で確定。位置と寸法は各2成分を一組とし、明示0を省略扱いしない。全段省略で決まらない項目は停止。§§20.1.7.3・4・6、20.1.9.18、20.1.8.44・54 に従い、`a:noFill` は塗りなしで確定し、`a:solidFill` は指定色の単色とする。空の solidFill は CT_SolidColorFillProperties では可能だが、本試作では色を決められず停止。未対応の明示指定を飛ばして親で補わない。

## H3　塗りの色

§§19.3.1.6–7、20.1.6.1・6・8 では、`a:masterClrMapping` が M の表を指定し、`a:overrideClrMapping` が独自の表に置換する。**試作仮説**として、塗りの出所が L・M でも表示対象 S の表を使い、S が指定を省いたときだけ L を参照する。S 省略時に L の表を引き継ぐ規定は当該条項にはない。

|S の clrMapOvr の子＼L の子|省略|masterClrMapping|overrideClrMapping|
|---|---|---|---|
|省略|M|M|L|
|masterClrMapping|M|M|M|
|overrideClrMapping|S|S|S|

§§20.1.2.3.29・32、20.1.10.14・54。直接の `a:srgbClr` は RGB 6桁を使い、noFill と同様に T を要しない。`a:schemeClr` の bg1/2、tx1/2、accent1–6、hlink、folHlink は選んだ表で**1回だけ** T のスロット名に写す。dk1/2、lt1/2 は直接そのスロットを引く。T の clrScheme 内の変換なしの srgbClr で確定する。選ばれた schemeClr に T がなければ停止。部品の欠落した関係は色の利用にかかわらず拒否。

L3 は実効値だけでなく各項目の採用規則・部品・原文バイト位置・依存先を保持する。色は塗り指定、表の選択根拠（明示の master 指定と省略を区別）、写像属性、T のスロットと RGB を該当する段だけ追跡する。L4・L5 では再解釈しない。複数図形、回転・反転、背景参照、スタイル参照、phClr、色変換、Theme Override は対象外。表示を確定できない入力は未対応で止める。

## H4　両語彙での反証試験案

- H1 の正当な往復に対し、切断・競合・外部参照・根の入替・語彙混在・色表の属性不足・上書きの子0個と2個・T の色順逆転を拒否する。
- H2 の S の位置、L の寸法、M の形状と塗りを組み合わせ、1項目ずつ上書きする。親だけ変え、同色の直接指定・継承・noFill の値と出所を比較する。idx の省略と0、非零一致と不一致、S・L・M それぞれの type 省略と明示 obj、ctrTitle の許可と禁止、多重枠、空の solidFill を対照にする。
- H3 の9通りを異なる3色で検査する。例として accent1 を M は accent1、L は accent2、S は accent3 に写し、L の accent2 は accent3 に写す。S 省略・L 上書きでは accent2 が正解。二重写像や M の誤選択を検出する。直参照、T のみ変更、T 省略時の直接色・noFill と必要色未解決も比較する。
- [固定条件](layers.md) で矩形、内部画素、表題1回、案内文0件を確認する。停止・抑止時は後段出力と新規表示・履歴更新が0で旧表示を維持する。従来34組の回帰と追加対照の実測は分けて記録する。
