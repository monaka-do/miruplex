# A18-2　明示値と継承値の表示比較

基点 4117f9e276ff99491c79e11083692e0b3836270e 上で [A18-2 の差分](../../docs/rebuild/a18-2.md) を適用。実装前の明示値対照の WASM は `eeec1dbde492457b05a5e1cb43ebde487ab169ccc9ce766116f08c6ee7ab8578`、候補は `cc389a97463e5f3324d06fb90afb57c23a852f6c3a8d1826a6ab76a120ad6280`。Debian 13、Chromium 156.0.8078.79、1200×800 CSS px、倍率 100%、DPR 1。フォント一覧の SHA-256 と生出力の指紋は [record.json](record.json) にある。

```sh
sh tools/rebuild/build.sh
CHROME_BIN=/usr/bin/chromium python -B tests/rebuild/a18_2_browser.py
```

実装前は試験の末尾に `--reference` を指定。合成6件について、スライド1は「月次報告」「営業チーム」、2は「今後の計画」「第 2 四半期」。各ページを reader.openSection で指定し、ok の後に順序・本文・表示範囲を確認。対照側では目的の色をマスターに直接指定し、余白は各スライドに指定した。12画面の対照は実装前後で一致。候補12画面とも文字・矩形・色・画面全体のPNGが各対照と完全一致し、E は24/24、F は24/24。ブラウザ内での対照試験であり Office 実機の再現性や他環境は未確認。

[map-layout-1.png](map-layout-1.png) は以前は構造段階で止まっていたレイアウト上書きの代表。タイトルは RGB(185, 50, 67)、副題はその変換色 RGB(206, 143, 147)。同じ画素の明示値対照は重複登録しない。
