# A10 合成 Word の表示

生成元は a7907631a904e3d21fb51d5e567340378a7fddd6 に本コミットの段落・表・表示修正を適用した作業ツリー。WASM SHA-256 は `de0cb095ce54767c4af7b823a1de167b73f53fd0e725a984d399f1445dc5457b`。Chromium 156.0.8078.79、1024×1260 CSS px、DPR 1。フォント一覧と出力のハッシュは[撮影記録](record.json)に記載。先頭テキストで使用されたフォントは Noto Sans CJK JP。

```sh
sh tools/rebuild/build.sh && python -B tests/rebuild/a10.py target/a10/fonts1
```

[測定対象と制限](../../docs/rebuild/a10.md)の b0b9c633 を選択。本文の順序と文字列、結合数、方向、罫線、塗り、文字領域からのはみ出しを検査した。通常表示とデモの出力画像は同一だったので openDisplay.png をそのまま1枚採用。外部への通信なし。実資料、印刷、Office との画素一致は対象外。

![合成 Word の段落と表](word.png)
