# A28-11　明示スライド番号（CT-353）

基準 8ea569a と今回の変更。Chromium 156.0.8078.79、1280×800、DPR 1。[撮影記録](record.json)で前回と同じ版・フォント・画面条件を確認。A28-10 と共通の9画像に差なし。

```sh
cargo build --offline --locked --manifest-path src/rebuild/Cargo.toml --target-dir target/rebuild-vertical --example office
sh tools/rebuild/build.sh
python tests/rebuild/a2811.py -v
python tests/rebuild/a28_browser.py
```

[合成入力](../../tests/rebuild/a2811.py)の古い番号キャッシュを無視し、既定1、明示0、42を[実画面](../../tests/rebuild/a2811_browser.py)で照合。右下の図形は x=1171.2、y=672、幅57.6、高さ28.8px。右余白9.6px、右揃えの端1219.2px、10pt。未知のフィールドでは前画面を消去。原本全体の表示と実機の番号位置は未確認。

![開始番号42の合成スライド](slide-number.png)

## 提案の実測

- 84abb005。test_mutations で解析結果に可視順の誤用、既定値0、親の非公開文字列を個別注入。対応する test_hidden、test_default、test_parent_and_cache が3件中3件を検出。製品コード自体の変異ではない。
- 2a70396a。test_order で同じ2枚を開始0で入替前後に照合し、test_parent_and_cache で保存値だけ変更した場合も照合。誤番号0件、キャッシュ露出0件。
