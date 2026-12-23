# A14　合成資料の表示対照

基点 1b8a30393228d7715e4bfe1fe9674b9ac1af21a7 に本変更を適用。生成物は WASM 1c7158c162a6b78ac26e27e1e118293bf0ec36d72c0b1f07cf9a8de544ce625f。
両版で `sh tools/rebuild/build.sh` 後、リポジトリ直下で `python -B evidence/a14/browser.py 14` を実行する。基点では同スクリプトを持ち込み、末尾に `--reference` を付ける。
Chromium 156.0.8078.79、1200×800、DPR 1、fc-list の SHA-256 は ad908fca7d2617fb993e33a8c4fd6288393f34f49b51320847bd7b1bdd9f1efe。

列幅8.7109375のA1の数値7を照合。参照は詳細側の行高18pt、試験は簡易側。Reader.openSection で先頭を開き、内容と文字矩形が一致し、画面PNGの差は0。表示 E=1/1、構造 S・外観 V・忠実度 F は各1/1。対象は同一環境の合成対照に限る。Office実機との比較は未実施。
[代表画面](width.png)

|操作|入力SHA-256|画面SHA-256|
|---|---|---|
|width|ed21c71df9fff6d5c5a6e2af35c0bec9ab14e31d6827522cd4a940585fc3a42a|4a8f9e6e492d77eadb90b663d91ba02a1531a0a68584ca651671b058f4a00cef|

report.json の SHA-256 は 3c221706fb817b22127623188ca9eb75342ecfc620efe6399a663f00b6a69b97。
