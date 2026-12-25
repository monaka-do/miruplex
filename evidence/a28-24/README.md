# CT-362　Webリンクの無効化

e33baeb に[A28-24](../../docs/rebuild/a2824.md)を適用。Chromium 156.0.8078.79、1280×800、DPR 1。sh tools/rebuild/build.sh の後 python -B tests/rebuild/a2824_browser.py で合成資料を厳密・明示互換の順に開き、クリック後も画面を維持。原本での描画は未達。

![警告付き表示](web-off.png)
