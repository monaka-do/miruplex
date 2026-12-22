# E4　見出しと本文の改ページ

[自動改ページ](../../docs/rebuild/release/paginate.md)の合成 DOCX を Chromium 156.0.8078.79、1280×880、倍率1、Noto Sans CJK JP で比較した。**Microsoft Word 実機の改ページ位置は未確認。** 実資料12件は保留中。

## 再現と結果

[試験の check_chain_tail](../../tests/rebuild/paginate.py) が合成レポートから作る `target/paginate/chain/body.docx` を使用した。修正前後の SHA-256 はともに `b47da3e0dc1715f0a2c40bb47ecf6ccc9f3087e1f8c78a0d77a35190dcd8f412`。ローカルの Reader で openSection を使い、最初の明示改ページ区間の物理ページ1と2を開いて撮影し、描画された行を段落別に数えた。

第4段落の上端は215.6 px、本文下端は約1024.27 px、行送りは22 px。段落間隔を除いた合成例では36行入る。先行24行を置くと残りは12行。1行の見出しに keepNext を指定した。直後の20行の本文は新しいページなら収まる。

| 版と1ページ目の画像 | 1ページ目の先行段落以降 | 2ページ目の冒頭 |
|---|---|---|
| [修正前 34a2921](before.png) | 先行24行で改ページ | 見出しと本文1〜20行 |
| [修正後](after.png) | 先行24行、見出しと本文1〜11行 | 本文12〜20行 |

[WordLines.paginate](../../web/rebuild/view.ts) が、見出しとの連結を判定する際に末尾の本文全体を数えていた。ISO/IEC 29500-1 §§17.3.1.14、.15、.44 に基づく今回の配置方針では、連鎖全体が空のページに収まり、末尾段落を分割できるときに限り、同じページに必要な先頭行だけを連結判定に使う。実際の配置では入るだけの行を置き、分割の両側で孤立行を防ぐ。

## 確認方法

```sh
cargo build --locked --offline --manifest-path src/rebuild/Cargo.toml --target-dir target/rebuild-vertical --example office
sh tools/rebuild/build.sh
python -B tests/rebuild/paginate.py
python -B -m unittest discover -s tests/regressions -p test_paginate.py
python -B -m unittest discover -s tests/regressions -p test_chain.py
```

修正前は基点に試験だけを追加し、body の行数が期待と異なって失敗した。修正後は既存8文書24画面・追加4操作と、下記6条件各2画面で合格。本文の行順・欠落・重複も照合した。境界の単体試験1件も合格した。

| 条件 | 見出しを置いた場合の本文の空き | 見出しのページ | 本文の行数（1ページ目＋2ページ目） |
|---|---:|---:|---:|
| body | 11行 | 1 | 11＋9 |
| keepLines 指定 | 11行 | 2 | 0＋20 |
| widowControl 既定 | 1行 | 2 | 0＋20 |
| widowControl 無効 | 1行 | 1 | 1＋19 |
| 2行ちょうど | 2行 | 1 | 2＋18 |
| 本文3行で両側2行を確保できない | 2行 | 2 | 0＋3 |


## 独立レビュー後の境界試験

ISO/IEC 29500-1:2026 §17.3.1.15（p.203）に従い、連鎖全体が空のページにも収まらないときは新しいページで開始して、必要に応じて分割する。短縮前の高さを使ってこの条件を先に判定する。

[連鎖の単体試験](../../tests/regressions/test_chain.py)の合成入力で、本文上端10 px、下端70 px、行送り10 px、先行段落「前」と見出し「題」を各1行とした。上記の test_chain.py 用コマンドで初案では1ページ目が「前題甲乙丙丁」となって失敗した。修正後は次の両条件で全ページの文字列とページ数が一致した。

| 見出しを含む連鎖 | 1ページ目 | 2ページ目 | 3ページ目 |
|---|---|---|---|
| 7行で用紙超過 | 前 | 題甲乙丙丁 | 戊己 |
| 6行で用紙と同じ | 前題甲乙丙 | 丁戊 | なし |
