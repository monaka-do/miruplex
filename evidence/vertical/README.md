# 縦書きの配置と折り返し vertical-1

details-1 適用後からの変更。Linux、Chromium、倍率1。ファイル選択から開いた合成PPTXを掲載。提供資料は非公開。

- CT-127　[4方向の箇条書き](vertical.png)。1440×900。積み重ね文字は左端から列を増やし、文字送りには標準行高と基線位置の差を加える近似を用いた。20・24・32px、英数字に続く空白、行頭記号の位置を確認。共有4枚目で左から6文字と1文字に分かれた。左右90度の回転は変更していない。
- CT-128　[1〜3段](bands.png) と [句点の色だけを変更](punctuation.png)。東アジア縦書きで仮名があり字間が未指定ならフォントの縦組み用の字幅情報 vpal を利用。内部の句読点は改行判定に少なくとも0.75emを確保し、実際の送りには実測値を使う。書式の境界で句点の余白がリセットされる反例を確認し、行単位で保持するよう修正。合成資料は1280×720で句点の前後を分割しても同じ位置で折り返すことを確認。文字の収まりはフォントの対応に依存する。

## 比較結果

共有資料のPDFから文字の位置を抽出し、段、列、上から下の順にまとめた文字列をブラウザ上の各列と比較。4枚目の積み重ね文字は2列中0→2列一致。6枚目は1段が4列中1→4列、2段が8列中7→8列、3段が14列中8→14列。全26列の文字列が一致。1280×720での全ページRGB平均絶対差は4枚目が8.138→7.234、6枚目が12.904→11.726。字形と字間には差が残る。別資料は53枚を表示し、非表示を除く52枚のうち13枚目が10.904→10.656、14枚目が6.931→6.868、他50枚は変化なし。内部リンク3件も確認し、外部通信なし。

## 再現手順

`python tools/verify.py build vertical_browser vertical_columns_browser picture_bullet_browser` と `python tools/verify.py node typography_browser wrap_browser paragraph_browser overflow_browser chart_columns_browser outline_browser template_browser` に合格。合成PPTXの色変更試験を追加後に `python tools/verify.py vertical_columns_browser` で再確認。描画の有限例で、一般的な完全再現の証明は対象外。
