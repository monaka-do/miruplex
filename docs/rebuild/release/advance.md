# 重点4課題の限定試作

自前の Rust / Web 実装だけを使う。原本と[比較基準](../../../tests/fixtures/advance/protocol.md)を固定し、旧版の画面は差の計測だけに用いた。参照は [ISO/IEC 29500-1:2026 と原文から得た値](../../../evidence/advance/reference.md)。[事前審査](../../../evidence/advance/baseline-review.md) に補助XSDの制約も記録した。

|段階|達成数の変化|対象と審査結果|
|---|---|---|
|1 Word|2/2 → 2/2|[厳密な重複拒否、所有部品ごとの画像解決](../../../evidence/advance/word-review.md)。独自の試験互換は別枠|
|2 PPTX|1/6 → 6/6|[図形座標、文字余白、垂直位置、外影の参照・直接指定](../../../evidence/advance/slide-review.md)。単位付き指定は対象外と判別|
|3 Excel|3/5 → 5/5|[保存値、欠落、折り返し、列幅変更、折り返し無効](../../../evidence/advance/excel-review.md)。中央配置指定のある原本で確認|
|4 計測|6/13 → 13/13|[13対照と34出現を独立に再計算](../../../evidence/advance/measure-review.md)。既存の監査母集団には加算しない|

## 適用範囲

1. [W-DRAW-ID-01/0.2](../../../evidence/advance/identity.md) は合成資料用の明示試験。厳密解析での文書内ID重複は不適合を維持する。[許可表](../../../evidence/advance/guard.md) と通知が必要。原本を書き換えない。初版10件の厳密表示は引き続き6件で439/577出現。残る4件は描画ID重複2件、未対応グラフ2件。別集計の試験表示では重複2件の138/138出現と画像10出現を確認した。通常表示の成績に加算しない。
2. [PPTXの制約](../../../evidence/advance/slides.md) を適用。12図形中10図形で影を個別に解除したときの画素差を確認。残り2図形の影は指定と描画指示の検査のみ。効果参照0の解釈、ぼかし換算は製品の仮定。
3. [Excelの制約](../../../evidence/advance/excel.md) を適用。保存値のない式に下線と読み上げラベル付きの「未計算」を付ける。計算機能・自動行高は含まない。文字を欠落させる収容不能時は表示を確定しない。
4. Word本文16段落・Excel 6セル・PPTX 12図形に限定した画面測定で、表示Dは両版34、構造Sは29→34、外観Vと両方一致Qは各2→19。F=Q/Dは5.88%→55.88%。Word 1/16、Excel 6/6、PPTX 12/12。Wordの左右15段落に4pxの位置差が残り（CT-213）、うち3段落は横圧縮も残る。全要素の実機再現率や規格全体の網羅率は未確定。

## 再現

[統合検証](../../../tools/rebuild/check_candidate.py) で必須群に続けて [Word](../../../tests/rebuild/advance_word.py)、[PPTX](../../../tests/rebuild/advance_slides.py)、[Excel](../../../tests/rebuild/advance_excel.py) をCLIとChromiumで実行する。試験ページのReaderから合成原本と変異を渡す。ブラウザは1280×880、DPR 1。原本の各ページを選択し、選択文字列、読み上げ順、画素を検査する。[別撮影](../../../tests/rebuild/advance_observe.py) で表示要素の寸法とフォント指定を得て画面指紋を突合する。[仕様対照](../../../tests/rebuild/advance_score.py) と [描画指標](../../../tests/rebuild/advance_fidelity.py) を別々に出力する。証跡は evidence/advance 配下。旧環境の再取得は不要。

実資料12件は保留。今回の通過判定は次段階の試作に限る。配信用の統合、認証環境の更新、一般公開は行わない。

環境の比較条件は [R1](checks.md) に従う。CIのChromium 138と基準環境の156で候補の13対照と34出現を同様に検査する。異なる環境間の改善幅は出力せず旧版欄を未集計にする。前後差の記載は基準環境同士の実測だけに限る。
