# 形式別の公開判定に向けた調査

[提出一覧](../../docs/OOXML-PUBLICATION-ISSUES.md)。担当はWordがword_coverage、Excelがchart_coverage、PowerPointがpptx_coverage。rootが追試と取りまとめを担当。調査のみで製品、判定基準、反例の状態、公開経路を変更していない。

候補 ten-cdfc505c5fa8e1f25d2b の engine.wasm と6資産は evidence/word-hf の manifest.json と replay.json で識別。通常版PPTXと旧Wordは今回の追試の対象外。Python 3.12、XlsxWriter 3.2.5、python-pptx 1.0.2、Node、PlaywrightとCHROME_BINに設定したChromiumを使用。リポジトリ直下で該当の共通版を用意し、以下を実行する。過去の候補と異なるビルドはハッシュ照合で止まる。

```sh
python3 tools/ooxml/release.py --check-release
python3 -B evidence/publication-issues/probe.py
python3 -B evidence/publication-issues/browser.py
```

probe.py は A1:A1 のWASM応答とスライド1の応答を記録する。browser.py は通常のファイル選択でExcelの初期範囲A1:H20、PowerPointの1枚目を開く。browser.json の token が数値72523または文字LABEL72523の検出、chartは系列値−2.5の検出。各配列の順はWorker、画面、選択、アクセシビリティのスナップショット。実際の音声出力は検証していない。初回は動的評価をCSPが拒否したため、状態属性を待つよう観察スクリプトを修正し、CSPを維持したまま再試験した。

Excelは5条件で生成。行・列書式の例は生成ソフトが付けるセルの s 属性だけを除き、行の customFormat/s と列の style を個別に調べた。条件付き書式は正数に非表示書式を適用。PowerPointは単色塗りの矩形を持つpython-pptxの2条件に加え、既存の最小合成入力を両区分で各2条件検証した。予備観察で標準テーマのままの矩形は枠内・外とも拒否されたため、位置比較は既存互換性試験と同じ単色塗りで行った。合成例は表示処理の観察用で、規格全体への適合やOffice本体との表示差を証明しない。

今回登録した改善案は説明資料の更新、書式別の回帰試験追加、枠外情報の表示制御。採否の検討用に期待点だけを保存し、実装後の実績評価は行っていない。
