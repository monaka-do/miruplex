# A28-6　レイアウトの静的な文字

674bdbb に A28-6 の差分を適用。[LayoutStatic.fixture](../../tests/rebuild/a28.py)で合成原本 6875b104 のレイアウト3から静的図形を選び、ID と文字を置換して2枚で共有。原本の文字は撮影しない。

```bash
cargo build --manifest-path src/rebuild/Cargo.toml --target-dir target/rebuild-vertical --locked --offline --example office
sh tools/rebuild/build.sh
python tests/rebuild/a28_browser.py
```

Chromium 156.0.8078.79、1280×800、DPR 1。[撮影条件・出力](record.json)。修正前は部品15の4345バイト目で Structure.unsupported。修正後は通常で1枚目、明示互換で2枚目を開き、タイトルより前に描画される静的文字が左下の所定範囲に1件だけ現れることを確認。1枚目を代表として保存。図形を隠した場合と未使用レイアウトに移した場合は DOM と画素の両方で非表示。長い英字の幅が枠を超える場合は拒否。原本全体と実機の比較は未実施。

![左下の静的文字とタイトル](static.png)
