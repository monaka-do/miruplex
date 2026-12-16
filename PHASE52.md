# Phase 5.2　縮小画像の一時コピー削減と取消

run16の実装候補。MEM-POLICY-002 / 003、CANCEL-01、CT-45 / 46に対応。
web/images.ts はCanvas由来のPNGを、対応環境で Uint8Array.fromBase64 に直接渡す。従来のバイナリ文字列と1バイトずつの転写を省く。末尾のパディングから正確なバイト数を先に検査する。非対応時は従来経路。元のdata URLとBlobは残る。画像64 MiB、ジョブ96 MiB、エンジン256 MiBの試験上限、同期変換の面積・予約倍率、画質、直列実行は維持。直接JPEG表示は再導入していない。

web/view.ts から渡す要求の有効性を復号後にも確認する。失効ならCanvas生成前に戻り、finallyでBitmapを解放する。実行中の復号や同期PNG生成そのものを割り込んで止める機能はない。

## 測定範囲

`python tests/phase52.py --urls | node --js-base-64 tests/phase52.mjs` を使用。合成PPTXから640×360 JPEG 12枚をPillowで256×144に縮小し、PNGに事前変換。両経路で全バイト一致。Node 24の実験フラグを使用し、同じビルドで従来経路とネイティブ経路をABBABAAB順、各ブロック10回ウォームアップ後に25回測定。12枚分のデータURLからBlobまでの中央値 / p95は従来1.552 / 2.476 ms、変更後0.226 / 2.010 ms。JSから明示的に作る中間バイナリ文字列を累計475,760文字、最大1枚41,561文字分省く。実メモリ削減量や表示時間の測定値ではない。

[測定値](evidence/phase52/results.txt) と [回帰結果](evidence/phase52/checks.txt)。CT-46は `node tests/phase52-cancel.mjs OLD_DIST dist` で再現可能。CT-45はrun15での試験のみ。run16でのRSS評価は未実施。

## 残る検証

Miruplex CI の手動実行で phase52 を選択する。通常の回帰試験に加え、ランナーのGoogle Chromeで `python tests/phase52.py` を実行。Aは同じビルドの一時コピーでネイティブ復号だけ無効化、Bは対応必須。ABBA順で各10回開き4ページを20周。初周の画面ハッシュ、12枚の保持バイト数、縮小枚数を検査し、PNG時間・表示機会のp50/p95とRSSを比較する。target/phase52 に標本と画像を保存。RSSは開始時のプロセス集合を25ms間隔で標本化し、共有領域の重複と取りこぼしがある。結果を確認するまで120ms目標の達成やRSSの改善は判定しない。
