# 実務に近い合成10件の再検証

[対象と範囲](../../docs/rebuild/release/rich.md)　[初版の期待](../rc0/truth.md)　[前回の原本測定](../pxd/initial.json)

前回は読込を期待する8件がすべて入口で停止し、拒否を期待する2件は意図した検査点まで到達していなかった。今回の試作は8件のうち6件を表示した。グラフを含む2件は負の軸IDを拒否した。評価を変えた最大の発見は **Wordの四半期報告2件の描画ID重複** だった。読込期待と判定の違いが残るため、公開条件は未達。適合仕様の網羅率や実機との一致率への換算はしない。

## 画面を確認する

ブラウザのテストページで新しい Reader に資料と表示位置を渡した。Chromiumの1280×880、DPR 1、ズーム100%、ローカルHTTP。最終画面の文字と色面、画像、選択・読み上げ、解放を検査。キャプチャは画面下の文書部分も含む。正常時は要求順で各画面を1回ずつ確認し、拒否時は表示と履歴を破棄してから同一の正常資料に戻した。画面比較の参考には既存の LibreOfficeDev 26.8 出力を使い、採点根拠と混同しない。

|読込対象|結果と画面|
|---|---|
|Word 原本|[試行計画の1ページ](../../tests/fixtures/rich/initial/screen/examples-plan.docx-1.png)・[2ページ](../../tests/fixtures/rich/initial/screen/examples-plan.docx-2.png) に9+7段落。四半期報告2件はヘッダーで停止し、138要素を未表示として計上|
|Excel 原本|[実績](initial/screen/quarter-sample.xlsx-1.png) と [集計](initial/screen/quarter-sample.xlsx-2.png) で98+85セル、比較用資料も同数。[準備状況](../../tests/fixtures/rich/initial/screen/examples-tracker.xlsx-1.png) の41セルを含め407セル|
|PowerPoint 原本|[会議資料](../../tests/fixtures/rich/initial/screen/examples-meeting.pptx-1.png) に色面を含む12図形。[月次報告の1枚目](initial/screen/CT-176-title.pptx-1.png) と [2枚目](initial/screen/CT-176-title.pptx-2.png) に2図形ずつ。四半期報告は先頭スライドも出さず拒否|
|別対照|[番号を変更した合成資料](../../tests/fixtures/rich/distinct/sample.docx) と [色を変更した版の別対照](../../tests/fixtures/rich/distinct/variant.docx) で138/138。[上下の画像](initial/screen/distinct-quarter-sample.docx-1.png) と [本文の画像](initial/screen/distinct-quarter-sample.docx-2.png) を含む。原本10件から除外して集計|
|破損画像の対照|再採番した合成資料で後続PNGの行フィルタだけを不正にし、全CRCを再計算。[拒否](initial/screen/bad-filter.docx-1.png) と [復帰](initial/screen/bad-filter.docx-recovery.pptx-1.png) を確認|

[統合測定](../../tests/fixtures/rich/initial/screen.json) と [位置・値・出所・変異試験](initial/native.json) を対応付ける。10件の原本で要素439/577。別対照を合わせた14画面を [レポート生成器](report.py) に収録。報告用HTMLの操作は [PCとスマホ幅で検査](interaction.log)。3形式の追加例で参考画像と実測を切り替えられる。

## 判定を引き継ぐ

- [Word](d-review.md)、[Excel](x-review.md)、[PowerPoint](p-review.md)、[共通検査・表示](pre-review.md) の独立再審。試作向けの反例 CT-198〜209 を [台帳](../../tracking/cases.yaml) と [再現記録](../../counterexamples.md) に残した。配信統合版の検証は別途必要。
- [重複に対する互換規則案](word-id-policy.md) と [別担当の審査](policy-review.md)。互換は未実装・未承認。別対照の採番と規則案の決定順も異なる。別対照は衝突がなくなった場合に読めるかの試験であり、提案アルゴリズムを実行した証拠には使えない。
- [会議資料の参考画像](../iso-refresh/examples/meeting.pdf0.png) と比較すると見出しの左余白とパネルの影が異なる。元の ppt/slides/slide1.xml の図形3で a:bodyPr/@lIns は533400 EMU、96dpi換算56px。現状の文字余白は4px。図形矩形の一致だけで内部の配置まで合格にしない。次の対照は左・右・上下の余白、縦位置、親の省略と明示0、残り幅が足りないときの停止を分ける。
- 以前の P1/X1/D1 と R2/R3 についても同じ実行で再測定する。[形式別の検査](formats/screen.json)、[統合記録](checks.log)、[試験と実行ファイルの対応](rebuild.json)、[変更版の指紋](version.sha256) を参照。実資料と配信設定は証跡に含めない。

## ハーネスの運用結果

作業の割当は rebuild-rich。形式別3件と共通部を別担当が審査し、修正を追試してからまとめて14スイートを選択した。提出時の必須検査45件に合格。新経路だけで追加の入力検査112件（共通19、Word29、Excel32、PowerPoint32）、ブラウザ24要求、画像予算6種の内外12件を確認した。従来の形式別157件でも対象を維持し、固定群の180要素の判定に後退はなかった。

|提案と検証範囲|期待|実績|
|---|---:|---:|
|[別経路からの未消費部品を拒否](richreview-actual.json)|85|97|
|[復号できないがCRCは正しい後続画像](media-actual.json)|85|85|
|[画像数・画素数・区間数等の境界](rview-actual.json)|83|88|
|[ゼロの非表示と塗り・枠の分離](workbook-actual.json)|85|88|
|[圧縮した文字の画面座標による検査](richqa-actual.json)|85|82|
|[書式が異なるランの出所の記録](storypack-actual.json)|85|79|

期待は統合試験前、実績は統合後に記録した。作業中の提案には単体調査に着手済みのものも含む。費用対効果は推定。点数は採用優先度の目安で、テストの合否やトークン削減率とは別に扱う。

[最終独立審査](review.md) でソース等39件の指紋・画面309枚を確認。うち既存285枚は前回と同一。今回の限定試作を [完了](record.json) とした。公開・デプロイは実施していない。
