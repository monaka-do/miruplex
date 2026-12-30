# A28-28　複数ランの出典照合（1回の改善）

基点 06a26f56f6d95b2cfcc9538c42b1e2ef3ab3fd14。独立担当 projection_check がコミット版を読み取り専用でレビュー。前回の残件である後続ランの出典交換を中優先と評価。入力から実際に破損が生じた事実は未確認。

- 合成した「甲甲甲」で先頭と全文を保ち、text1 と text2 の出典だけを交換。修正前は same_text_different_run_sources が失敗した。改善後は正常列を許容し、交換・欠落・区切りの異常・ラン数の不一致を検出した。単一ランの番号付き出典を要求しない既存経路を維持。
- [前回の手順](README.md) の cargo test --lib は145件、office の再ビルド後の Python 回帰は97件成功。比較コードの変更前バイナリを今回保存した target/projection-review-once/before に置換して全12出力一致。ログは target/projection-review-once/ の red.log、lib.log、compare.log、reg.log。描画処理変更なし。今回ブラウザ再実行、改善後の再レビューはなし。
- 改善後 SHA-256 は projection.rs が 5884b8c667b6340e6a8e85c3032b1c8631954826e9af2fcfe0be27110e282ca0、projection/tests.rs が bcfb9b3cf736d20c7ada7ed31485541dcf1bb537ed010ac54df292a947044283。前回の証跡は改善前に対応。
