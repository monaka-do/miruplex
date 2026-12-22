# R1　自動選択と新エンジン検査の独立審査

審査担当は rc1review。[再割当](assign.json) と [旧意味監査の基準更新](snapshot-review.md) を照合。製品の合格、GitHub Actions における実行、配信の承認は今回の対象外。

## 最初の差分での再現

初回の実装をクリーン環境の条件で事前確認し、次の2件を要修正とした。[入力一覧](../../tests/rebuild/inputs.json) にある資料・試験と tools/rebuild のPython入力を空の一時ディレクトリへ複製し、XSD原本を指定して [対照生成器](../../tests/fixtures/rc0/controls.py) を実行した。

1. `target/rc0` がない状態では、最初の合成出力 `target/rc0/plan.docx` の書き込みが FileNotFoundError で停止。
2. このディレクトリだけを作成しても、改変WASMの拒否試験で `target/rebuild-next/site/wasm.wasm` がないため FileNotFoundError で停止。旧サイトを残して通すと前回の実行へ依存する。

候補の検査入口で必要な出力先を作り、以前のサイトを退避してビルドした後で対照生成器を実行すること、空の出力先からこの順序を検証することを依頼した。
