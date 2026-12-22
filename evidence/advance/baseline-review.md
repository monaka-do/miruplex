# 3形式の参照と評価計画の事前審査

審査担当 benchreview。判定は **限定した比較の実施可**。実装と測定結果は別途審査する。対象は [計画](../../tests/fixtures/advance/protocol.md)、[参照の作成方法](reference.md)、[抽出器](../../tests/fixtures/advance/reference.py)、[参照値](../../tests/fixtures/advance/reference.json)、[変更前の観測](../../tests/fixtures/advance/before/observations.json)。原本の指定・実装で選ぶ描画条件・測定結果を分ける。[描画方針](../../docs/rebuild/release/rendering.md) の全環境や全要件を満たす公開判定ではない。

## 照合結果

- リポジトリ直下で `sed 's|  evidence/|  tests/fixtures/|' tests/fixtures/advance/pre.sha256 | sha256sum -c -` と `python3 -B tests/fixtures/advance/reference.py | cmp - tests/fixtures/advance/reference.json` が合格。参照表の SHA-256 は `d108295f752ae469e9eee6519a1657f8f6a25209303dbe8327379dc6d58e4615`。抽出器は候補の表示結果を参照していない。各合成 ZIP の指紋を、参照表と [以前の画面検査](../../tests/fixtures/rich/initial/screen.json) に対して照合した。対象の34出現はすべて以前の D を確認し、同じ出現の変更前の文字・ページ、文書領域の寸法と整合した。
- PowerPoint は [作成元](../iso-refresh/examples.py) の pt 指定と各部品を突合。ISO/IEC 29500-1:2026 §§21.1.2.1.1、20.1.4.1.12、20.1.4.2.8、20.1.8.45、20.1.2.3.1 を参照。12図形の余白指定有無・数値と中央アンカーが一致する。図形3は42ptで56 CSS px。既定は左右9.6、上下4.8。高さ8pxの図形4は色面だけなので文字の収まりは適用外。文字あり10件を色面だけの2件と区別する。全件がテーマの第2効果を指定し、黒35%、下へ23000/9525px、ぼかし半径40000/9525px。スライド外に切れる影まで可視画素を要求しない。露出する影の実画素と各図形の効果解決を分ける。
- Excel は §§18.3.1.4・13・73・96、18.4.12、18.8.1・45 を参照。5セルの明示 wrapText はすべて有効。最大数字幅7pxを仮定した換算で B 列は173px。各行43ptで57⅓px。11pt全角と表示用の左右各4pxを仮定すると1行11文字に対し12〜16文字なので2行。E8は折返し指定なし、保存結果18。省略と空文字と欠落は別対照とする。§18.3.1.13 の列幅換算の余白は左右各2pxと罫線1px。描画用の左右各4pxは別の製品仮定。
- Word は §§17.3.1.12・13・23・33、17.3.2.1、17.6.11・13 を参照。16段落の強調と明示改ページ、字下げを原文で確認。9＋7段落。5、7、9、12、14、16段落目の字下げは 320/15px。変更前の横幅圧縮は Word の3段落、Excel の B3〜B7 で確認。文字サイズ指定と行高調整による縦方向の変換は別に扱う。

## 補助XSDと解釈の制約

- 補助 ECMA-376 第5版 Transitional の pml.xsd に presentation.xml・slide1.xml、dml-main.xsd に theme1.xml、sml.xsd に sheet1.xml・styles.xml が合格。Word は [既存の補完](../../docs/rebuild/contracts.py) と未使用接頭辞の mc:Ignorable を処理した主部品で合格。前処理前の主部品には mc:Ignorable がある。
- tracker.xlsx の sharedStrings.xml は補助XSDでは t の xml:space が8件不合格。インデックスは0〜6と26で、B3〜B7の参照先に該当しない。検証用のメモリ内だけで8属性を除くとこの部品が合格することを確認。ISO/IEC 29500-1:2026 §18.4.12 は xml:space を明記しており、原本や参照値を変更する理由にはしない。
- P5 の idx=0 について §§20.1.4.2.8・20.1.10.57 からは unsignedInt の参照型だけで無効化の保証は得られない。直接の空 effectLst と分けて扱い、根拠が確定しない条件を規格の要求に含めない。影の標準偏差、表示環境による字幅と改行位置、未計算表示の文言も製品条件。
- 成績は単一環境の34出現の S、V、Q と D を別々に残し、未確認・欠落・余剰・禁止表示、形式別の差を併記する。横幅圧縮は textLength 等の不一致を確認し、行高に合わせる縦方向の変換と区別する。上記13対照で確認できた進捗と、規格全体の実装率や実機との一致率を混同しない。
