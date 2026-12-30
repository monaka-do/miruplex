# Node 24 限定診断 v0.1　D1で停止

基点 c17ce925f244a144a9982743efa6bc4103988014。利用者判断⑤A。Linuxの既存Node v24.22.3（前回記録の実体をSHA-256で照合）。製品・試料・画面なし。リポジトリ直下で親が `python3 -B tests/rebuild/node24_stages.py` を1回実施。再実行は別判断。

- Node SHA-256 acbe4b8d9153b841ed0697cbfc4f93e767386620edb745ab9358306c0a6f31aa
- tests/rebuild/common_image.py 9d05749cce98de4125d1c1ee36acbc7ea594eca57f476ef1bca2399f83610529
- tests/rebuild/node24_stages.py 96c3bd39c6b3a1207c99f7ba601bfc45fd9c8393685e1c9befb64d0929d4a497

D0は制限適用後の独立した子でAS soft/hard各268435456 B、CPU 10秒、ファイル4096 B、core 0。D1は同じ設定手順で --jitless、old space 64 MiB、経過15秒以内、既存seccomp。メモリ内の同一ファイルで標準出力と標準エラーを合算し、4096 B到達時は失敗。生ログは保持しない。

```text
D0 268435456 268435456 10 4096 0
D1 -5 587 1 eefee9ac04bd4ae45d86a1d3a12b65f2b7f3c31e4c9c8a309e0d9b2c6222eb4b
```

監督終了1。D1最小起動でSIGTRAP、587 Bのマスク1は out of memory の存在を示す。失敗した割当、AS上限との因果関係、前回probeとの原因同一性は未確定。D2〜D6未実施。Worker生成、WASM実行、転送、原本、上限変更には進まない。

独立静的レビュー node24_independent 1回。D1停止判定と今回の回収に阻害なし。監視ループの予期しない例外に対するfinally回収と、監督例外の固定コード化は不足。異常系全般の安全性は未確認。再利用前に対応を要する。レビュー後の修正・再実行なし。
