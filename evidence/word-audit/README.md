# 移植前のWord差分調査

[総合判定](../../docs/WORD-ENGINE-AUDIT.md) ／ [原本の期待値](../../docs/WORD-ORACLE.md) ／ [既存版](../../docs/WORD-LEGACY-AUDIT.md) ／ [共通版](../../docs/WORD-COMMON-AUDIT.md)

基点は docs/ooxml-handoff の e599fc9 と前回の作業コピー。今回の作業は調査と検証だけ。実行時のビルドを comparison.json の wasm で識別する。新旧はローカルの対象ビルドの呼称。配信先へのアクセスは行わない。

## 再現

同じ作業コピーのリポジトリ直下で実行する。添付、規格原本、スキーマ、ビルド成果物、依存ツールは配布用の調査ZIPには含めない。Node、Python の lxml と Playwright、Chromium、Poppler が必要。XSD の場所は compare.py の XSD を参照。合成試験は tests/word の生成関数を利用する。

```sh
. /workspace/.miruplex-tools/activate
python3 evidence/word-audit/legacy.py
python3 evidence/word-audit/compare.py
python3 evidence/word-audit/browser.py
python3 evidence/word-audit/check_results.py
```

- legacy.json は既存の12例。comparison.json の additional はこの12例を含む25例。別の matrix は5軸各3値の243通りで、null は未指定、0はオフ、1はオン。各例を独立したWASMインスタンスで処理し、実際の応答と判定を両方残した。出力の違いを数える際に重複分を加算しない。
- browser.json は12例から選んだ7例を各版で調べた結果。ローカルの実Workerを使った。初回は環境制限でChromiumが起動できず、次はCSPで待機処理が失敗した。CSPを維持し、Worker応答受信時のDOM属性を待つ方式で再試験した。失敗分は件数に含めない。既存画面の動作確認で、画面の変更はない。
- 添付1組をローカルで再検査できる場合のみ、common.py と attachment.py を同じ環境で実行する。各拡張子につき対象は1件に限定する。common.json は縮約による受理・拒否の比較で、count は元の件数、retained は残存件数。attachment.json は原本の本文・表・箇条書きと PDF の照合結果。個別の文字列は出力しない。

## 管理記録

tasks.yaml に担当・判定者を分けた。提案は登録時に期待値、採用して検証した場合に実績を別記する。今回は文書パスで一致する過去の提案通知はなく、全体の保留状況と前回の引き継ぎを確認して開始した。各担当への案内は develop、review の各JSON。採点と判定は scores.json と reviews.json を参照。製品への採用は判定対象外。

| 分担 | レビューで確認した点 |
|---|---|
| 既存版 | 非表示の継承、番号区切り、セルの内容。階層とUIの対応案2件を別扱いにした。 |
| 共通版 | 当初の復元件数を差し戻し。親要素を除いた際のフォント指定44件から43件への減少を再計測し、残存ゼロを除く対照を追加した。 |
| 原本 | 規格条項と本文・入力欄・表の独立集計を照合した。 |
| 総合 | 同一入力での比較、原本とPDFの照合範囲、ハーネスの変更対象と試験結果。 |
