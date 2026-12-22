# H1 部品と構造の独立審査

**合成入力の試作範囲で修正後に承認**。審査担当 foundationreview。対象は [H1 と H4 の構造対照](../../docs/rebuild/inheritance.md) および [5層契約 1.2](../../docs/rebuild/layers.md) の OPC・L2。Strict と Transitional の計434件で期待との差は0件だった。各語彙の内訳を示す。

|検査|Strict|Transitional|確認内容|
|---|---:|---:|---|
|L2 受理|40|40|XSD と部品役割の両方に一致|
|L2 不正|124|124|別役割の根12通り、語彙混在、順序、必須、排他、型境界など|
|L2 未対応|8|8|XSD では有効な色変換、図形の線・効果、Theme の追加属性・塗り・色種別|
|L2 型付き属性|2|2|r:id 先頭・単独。無修飾 id の有無、宣言型、関係属性の URI・型・値|
|OPC 受理|14|14|4部品の原文バイト一致、Theme 省略、名称交換、異常直後の復帰など|
|OPC 不正|25|25|参照切れ、競合、関係型・部品型、数値 ID、重複、パス逸脱など|
|OPC 未対応|2|2|孤立 Theme、Presentation だけからの Theme|
|OPC 禁則|2|2|外部指定、絶対 URL|

## 初回不一致と再検証

両語彙で [合成入力](../../tools/rebuild/inheritance.py) の `document(profile)` の Master だけを変更した。`p:sldLayoutId` の `id="2147483649"` を `id=" +02147483649 "` に置き換えたとき、実 XSD と L2 は受理し、OPC は Invalid で停止した。初回各215件のうち不一致はこの各1件。[独立試験](../../tests/fixtures/heritage/foundation.py) の `normalized-id` で再現できる。

[package.rs](../../src/rebuild/src/package.rs) の `reference` が数字だけを許す処理を使っていた。修正後は参照の数値 ID に限り前後の XML 空白を除き、符号付きの正の表記と先頭のゼロを許す u32 の字句解析を経て範囲を検査する。修正後に両語彙で同じ例を受理し、追加した内部空白・先頭の NBSP はともに拒否した。

## 判定根拠

- ISO/IEC 29500-1:2026 §§13.3.8–10、14.2.8、19.2.1.36、19.3.1.40–41 を本文で照合した。Presentation → Slide・Master と Master → Layout の明示参照、Slide → Layout → Master と Master → Theme の暗黙関係を分ける。Master と Layout の往復を固定回数で照合し、関係 ID は所有部品ごとに解決する。Master の Theme は0または1。Presentation の Theme も規格上はあり得るが試作では対象外とする。
- 両語彙の pml.xsd で CT_SlideMasterIdListEntry と CT_SlideLayoutIdListEntry の数値 id は任意、CT_SlideIdListEntry では必須。いずれも r:id は必須。試作では Master・Layout の番号が明示されたときだけ範囲を検査する。shared-relationshipReference.xsd の型を参照し、[structure.rs](../../src/rebuild/src/structure.rs) の属性検索と必須検査で展開名を保持する。数値 id 単独で r:id を補えないことも照合した。
- [生成器](../../tools/rebuild/schema.py) は親型ごとに候補を制限し、dml-main.xsd の4種類のスタイルリストの最小3件を先頭2件と残りの反復に分ける。2件で拒否、3件・4件で受理。色表は各部品の12属性を1件ずつ削除し、Theme の必須12色は隣接11組の順序を1組ずつ交換した。bg1、tx1、phClr を含む ST_SchemeColorVal と ST_ColorSchemeIndex の差を対照した。
- 割当時と [生成表](../../src/rebuild/src/schema.rs) の規則を比較し、50分岐から72分岐に増え、削除は0。既存の変更は CT_Slide、CT_SlideLayout、CT_SolidColorFillProperties の3分岐だけ。実 XSD から再生成した表は保存版と全バイト一致した。
- OPC の `master` は制御参照を読み、cSld・clrMap の内部は L2 に渡す。色表の属性欠落を OPC 単独で通し、同じ欠落を L2 で拒否する。Slide と Layout、Master と Theme のパスをディレクトリごと交換し、関係ファイル・宛先・部品型を更新したうえで ZIP 順序も反転した。成功時には profile、role、4部品の有無・長さ・全バイトを照合した。異常時には失敗分類だけを出す審査用プロセスに連続投入し、最後の正常要求も確認した。

## 再現条件と留保

リポジトリ直下で Python 3.12.14、lxml 5.4.0、libxml2 2.13.8、rustc 1.85.1 を使用。補助 XSD は ECMA-376 第5版。[固定値](../../docs/rebuild/xsd-sha256.json) と全ファイルの SHA-256 を照合し、[参照検査器](../../docs/rebuild/contracts.py) のローカル補完を使って pml.xsd とその import をコンパイルした。補完は xml:space と Strict の WML 既定値3件に限り、今回の構造や列挙値には加えていない。XSD 単体で通る別役割の根は、役割から期待する展開名を独立に照合した。

```sh
source /workspace/.miruplex-tools/activate
python3 -B tools/rebuild/schema.py /workspace/scratch/ecma/ECMA-376 | cmp - src/rebuild/src/schema.rs
python3 -B tools/rebuild/fixture_layout.py heritage/foundation.py /workspace/scratch/ecma/ECMA-376
```

この審査は合成の1スライド・1レイアウト・1マスターに限定した。OPC の件数12、総展開768 KiB、Master 制御 XML の64 KiB・深さ12・要素128の試作上限はコードで確認し、境界値の再測定は行っていない。全 XSD 語彙、Part 2〜4 本文への適合、実資料、ブリッジ経由の停止段階、意味・画面・従来34組の回帰は本集計に含めない。
