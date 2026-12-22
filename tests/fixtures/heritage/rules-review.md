# 単一の表題枠の継承規則の独立審査

## 原典から先に確認した境界

基準は [5層契約 1.2](../../docs/rebuild/layers.md) と [既存の縦断試作](../../docs/rebuild/vertical.md)。ISO/IEC 29500-1:2026 第5版のローカル抽出本文 `part1.txt` を直接確認した。補助資料は ECMA-376 第5版の Strict / Transitional の `pml.xsd` と `dml-main.xsd`。4ファイルの SHA-256 は [固定値](../../docs/rebuild/xsd-sha256.json) と一致した。両語彙の型宣言を Python の ElementTree で独立に集計した。

|確認対象|本文と型の照合結果|試作の判断が必要な点|
|---|---|---|
|表題の対応|§§19.3.1.36・39・44、19.7.10。idx は対応付けに用いる。CT_Placeholder で idx は unsignedInt で既定 0、type の既定は obj。title は3部品で許され、ctrTitle は Slide と Layout に限る。|同じ列挙型を使うため、Master の ctrTitle は XSD の列挙検査を通る。部品役割を見て停止する必要がある。属性別の優先順位、idx の一致条件、中央表題と通常表題を親子として扱う範囲は本文だけでは決まらない。|
|色マップ|§§19.3.1.6–7、20.1.6.1・6・8。Master の clrMap は必須。Slide と Layout の clrMapOvr は省略可能で、指定時は masterClrMapping または overrideClrMapping の一方だけ。前者は Master の表を選び、後者は12属性がすべて必要な置換表を与える。|Slide で省略し Layout が上書きする場合の優先順は、これらの節では確定できない。明示的な Master 指定と区別して試作の選択を記録する。|
|配色|§§20.1.2.3.29、20.1.6.2、20.1.10.14・54。ST_SchemeColorVal の17値のうち、12値はマップの属性名、dk1・lt1・dk2・lt2 は直接の色名、phClr はスタイル用。ST_ColorSchemeIndex の12値は CT_ColorScheme の必須色名と一致。|マップの値はテーマの色名。例えば accent1→accent2、accent2→accent3 なら accent1 の行から得る色は accent2。継承した色をどの部品の表で評価するかは別に定める。|
|Theme と部品関係|§§13.3.9–10、14.2.8–9、20.1.6.9–10。Layout と Master の関係は往復し得る。Theme は Master と Presentation それぞれにつき暗黙の内部関係で0または1。§13.3.10 の Theme 参照番号は14.2.7だが、部品の定義は14.2.8にある。CT_BaseStyles の必須の子は clrScheme、fontScheme、fmtScheme の順。|Theme 自体の省略、存在する関係の参照切れ、表示に必要な色の未解決を分ける。Theme Override は色マップの上書きと別種の部品。|

## 判定

**修正後、合成入力の判定契約として限定承認**。[審査対象 H1〜H4](../../docs/rebuild/inheritance.md) の SHA-256 は `f98456090962bf84bcf3e72120c7d31b85f7dbbb66dd43d4b7937be4ab8dada0`。

- 初稿では type 省略で選ばれる obj について、Master での停止理由が不明確だった。最小の対照は表題1組の Master のみで `<p:ph type="title" idx="0"/>` を `<p:ph idx="0"/>` に変更すること。§19.7.10 により明示 obj と省略は共に Master で意味上不正。Slide・Layout では obj は合法で、表題の試作範囲外。H2 の区別と H4 の各部品での対照が追加されたことを再確認した。
- H1 の関係と部品構造は上表に合う。H2 の off・ext・矩形・塗りの個別判定は試作仮説と明記されている。§§20.1.7.3・4・6、20.1.8.44・54、20.1.9.18 の対象と一致し、両 XSD で空の solidFill は許される。色未決時の停止と noFill による確定は区別できる。
- H3 の9通りを確認した。Slide が省略、Master 指定、独自表の順で、Layout の同じ3通りを組み合わせた採用元は順に M/M/L、M/M/M、S/S/S。表示対象の表で継承色を解決する点と、省略時の L 採用は試作仮説。H4 の3色の対照は二重写像と誤った M 選択を識別できる。直接 RGB または noFill が採用された場合に未採用の親の schemeClr だけを理由として Theme を必須にしない。

実装・停止後の出力・ブラウザでの結果は本審査の対象外。複数図形、スタイル、変換付きの色、Theme Override、一般の継承規則、Part 2〜4 本文への適合は未判定。
