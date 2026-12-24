# A28-3b・4　警告と別スライドの PNG

fb0a530 に軸参照の限定互換と画像配置の差分を適用。[対照生成](../../tests/rebuild/a28.py)で 6875b104 の未補正の棒グラフを戻した1枚と、さらに原本の PNG を別の1枚に加えた2枚を使用。変更前は両方とも停止。原本6枚の結果は[別記](../../docs/rebuild/a28.md)。

```bash
cargo build --manifest-path src/rebuild/Cargo.toml --target-dir target/rebuild-vertical --locked --offline --example office
sh tools/rebuild/build.sh
python tests/rebuild/a28_browser.py
```

Chromium 156.0.8078.79、1280×800、DPR 1。[撮影条件と生出力](record.json)。通常拒否を確認後に明示互換で開き、警告とグラフの両方が見える画面を選んだ。警告の高さ32pxに合わせて正当な2軸対照を同じ座標に置くと SVG と画素が一致。次に2枚の対照の2枚目で透明・不透明・半透明の3点を確認。白地の右上の図は600×600を144×144に配置。1枚目への切替後もグラフが一致。同一枚での混在は拒否。実機との比較は未実施。

![警告とグラフ](axis-notice.png)
![別スライドの画像](picture.png)
