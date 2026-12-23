# A15　合成資料の表示対照

基点 1b8a30393228d7715e4bfe1fe9674b9ac1af21a7 に本変更を適用。生成物は WASM 136d77b4cf65b98c0ffd65f8a748a9dbc3b9ef361442f0d96e3714273f19142f。
両版で `sh tools/rebuild/build.sh` 後、リポジトリ直下で `python -B evidence/a15/browser.py 15` を実行する。基点では同スクリプトを持ち込み、末尾に `--reference` を付ける。
Chromium 156.0.8078.79、1200×800、DPR 1、fc-list の SHA-256 は ad908fca7d2617fb993e33a8c4fd6288393f34f49b51320847bd7b1bdd9f1efe。

タイトルと副題を照合。位置は914400 EMU、寸法等は明示済みの標準文書を参照とし、単位指定・寸法省略・適合クラス・開始番号指定を別々に開いた。Reader.openSection で先頭を開き、内容と文字矩形が一致し、画面PNGの差は0。表示 E=8/8、構造 S・外観 V・忠実度 F は各8/8。対象は同一環境の合成対照に限る。Office実機との比較は未実施。
[代表画面](unit.png)

|操作|入力SHA-256|画面SHA-256|
|---|---|---|
|unit|e7ca77c6c4e774632b9589e22c8d957b4772179a8cfee0912ca724b23ae667f3|e5f9de3e2dbc9cd6ad737cc14dba8fe5415a37b10deabf8d5d0b8be1e2198c85|
|defaultSize|c78be66737d08067c9592f463c918ce06557e2acde957c64b44249f3227fad39|5beb98ac2ccd6302358944665856b303e226fb4c719d7412c073d3d78915acc6|
|conformance|2430d1ad026f6eb2f332fc6fb16b6b53269ec68d0830a7f92497f7f7ad705e89|5beb98ac2ccd6302358944665856b303e226fb4c719d7412c073d3d78915acc6|
|firstSlide|5d7f9705c5061fa529b6e5ba8166258ae9a659562d8fd8923b5bfe568ce2f6ce|5beb98ac2ccd6302358944665856b303e226fb4c719d7412c073d3d78915acc6|

report.json の SHA-256 は e08bdb0d835a24d11dae76130227b44f598d291f522d29a6b0d2114d4dd3352b。
