# MS-OI29500 の差異と A10 の評価

[節台帳](register.tsv) は v20260818 の §2.1.1〜2.1.1894 を1節1行で扱う。Part 1〜4 の参照は順に 1,748、4、1、141 節。以下の分類は Miruplex の調査判断であり、節数から規格違反の件数や製品の対応率は求められない。

|符号|判定の目安|主分類|副分類も含む節数|
|---|---|---:|---:|
|A 許容拡張|規格の許容範囲を超えて受理する|172|250|
|R 制限追加|値域や条件を狭める|737|906|
|M 意味変更|解釈、優先順位や処理結果が異なる|647|931|
|D 既定値補完|省略時の動作や既定値を定める|124|236|
|N 非対応|機能を扱わない、指定を無視する|214|391|

note は節番号、part と iso は参照先、key は見出しの先頭語。節内で中心となる挙動を primary に一つ選び、併存する分類を other に連記した。634節が複合。basis は判断の要旨で、個別の小項目にはさらに条件がある。state の ok は分類済み、review は暫定分類で再確認が必要な51節（§2.1.1750、1751 の見出しと本文のずれ等）。原文と要旨を分担して分類し、全件の機械照合と別担当の抜き取り確認を実施した。全小項目の独立した二重判定は未実施。

digest は章内でページ定型行を除去し、節見出しから次節直前までの空白を単一スペースに正規化した UTF-8 の SHA-256。台帳を改訂する場合は原典を再照合し、分類差分を独立レビューしてから tools/office_variations.py の固定値を更新する。

## 評価の単位

rule は [A10](../rebuild/word-rules.md) の規則 ID。11節を7規則の根拠、実装、正負試験に接続した。空欄の1,883節は未対応付け。参照済みの節にも未試験の条件がある。

[観測表](a10-observations.tsv) は Word Transitional の限定試験。各軸で合格数を測定済み数で割り、測定済み数も対象数と併記する。未測定を除外し、分母ゼロなら率は未算出。A10 の正負14試験を前提とし、別に ISO/IEC 29500-1:2026 と Office の記述から7例ずつ期待値を設定した。両軸の入力は異なり得る。実機の Office、Excel、PowerPoint や規格全体への外挿はできない。

- ISO 準拠率は6/7（85.71%、測定7/7）。cell で色を明示した空セルの網掛けが Unsupported。現在の処理は color=auto に限定される。
- Office 互換率は2/7（28.57%、測定7/7）。edges と cell が一致。indent の文字単位の解除、table の nil と auto、height の下余白、paragraphs の64セル、merge の gridSpan=0 が不一致。例えば行高900 twips、下余白60 twips で Office 期待64px に対し実測60px。

差異の記録は互換処理の承認を伴わない。測定では target 内に一時コピーした Rust クレートに試験を差し込み、製品の処理を呼び出す。製品には変更を加えない。

## 再検査

リポジトリ直下で実行する。spec は台帳と保存値の静的検査を行う。現在値は --measure で取り直し、保存値との差分を確認する。任意の --source は同じ抽出順のローカル原典テキストを使い、節の連番、参照、ハッシュと A10 の出典を照合する。原典は配布しない。

```sh
python -B tests/test_office_variations.py
python -B tools/office_variations.py --measure
diff -u docs/office-variations/a10-observations.tsv target/office-variations/current.tsv
python -B tools/office_variations.py --source target/a12/oi.txt
```
