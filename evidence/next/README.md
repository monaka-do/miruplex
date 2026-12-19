# 画像の遅延、文字幅の取得、Word の試作

ローカル Chromium 156.0.8078.79 で検証。PowerPoint は [前段](../office-boundary/README.md) の統合後の dist を使用した。変更前に保存した全ファイルと今回の作業後の dist が同一。通常の性能回帰判定には計時も条件も追加していない。

## T15 の画像と高密度図形

```sh
mkdir -p target/next
python tests/phase51.py target/boundary/p0 dist target/next/images.json --cycles 10 --cold 2 --order abbabaab
python tests/image_tail.py target/next/images.json
python tests/layout_stages.py dist target/next/layout.json --cycles 7 --order abba
```

- [4K画像の工程別集計](images.txt) の a は保存済みの P0 ビルド、b は P1 統合版。1280×880、DPR 1。4起動×各10周で初周も含む。各版の DOM 時間の p95 以上の3件と未満の37件の平均差を比較した。b の差64.16msのうち61.28msが createImageBitmap の完了待ち。a も68.59msのうち62.49ms。デコード、縮小、ブラウザのスケジュールは分離できない。以前の単発測定と異なり、今回の p95 は a 171.90ms、b 168.80ms で順序が逆転した。標本や計時条件が異なるため、改善や悪化の断定は避ける。縮小品質やメモリ制限を変える根拠は得られなかった。
- [高密度ページの集計](layout.txt) は同一ビルド。A は工程単位、B は個々の幅取得も計時。4〜7周目の各8標本でレイアウト中央値は A 6.75ms、B 7.50ms。B で準備2.55ms、152件中最初の幅取得2.70ms、残りの幅取得合計0.30ms、配置等の残差1.80ms。各中央値は加算できない。最初の幅取得はブラウザの同期レイアウトを含む可能性がある。詳細計時には費用があり、初周は各2標本と少ない。4場面の撮影ハッシュは全起動で一致した。文字ごとのキャッシュや WASM への移植は採用しなかった。

## Word の HTML 表示実験

```sh
python tests/word/build.py
python tests/word/check.py
python -m http.server 4173 --bind 127.0.0.1 --directory target/word/site
```

通常ビルドと同じ依存・Cargo.lock・メモリ上限を使い、専用の Wasm を target/word に生成。ビルドには通常環境の Rust、wasm32 ターゲット、npm 依存、取得済み Cargo 依存が必要。試験は Playwright を使用する。入力例は試験で生成する target/word/sample.docx。専用 Worker がパッケージと本文を読み、段落と表を JSON に変換する。TS が固定の HTML 要素とテキストノードを作る。配布版には未統合。利用者の文書をサーバーへ送信する処理はない。

合成 DOCX を選択し、見出し、段落、太字・斜体、改行、表を確認。幅に応じた折り返しとページ全体に横溢れがないことを確認した。[1100×880](word-1100.png)・[390×880](word-390.png)。HTML に見えるテキスト、外部リンク、壊れた ZIP、異なる名前空間、異なる文書形式、要素・容量上限、再選択を試験。専用の Wasm は Clippy も通過。

試作は入力8 MiB、本文XML 4 MiB、抽出テキスト1 MiB、段落・ラン・表・行・セル計1万、1表256行、1行64セル、応答4 MiB、待機10秒を上限とした。本文を一括生成する。スタイル継承、画像、リンク操作、結合セル、改ページ、ヘッダー・フッター、Word 保存の実文書との一致は未検証または未対応。次の採用判断には Word 保存の実文書による比較と、大きい文書の部分読み込み・資源管理が必要。
