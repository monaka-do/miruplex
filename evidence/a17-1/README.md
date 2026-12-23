# A17-1　非表示 Note とセルの比較

4117f9e276ff99491c79e11083692e0b3836270e と [A17-1 の変更](../../docs/rebuild/a17-1.md) を加えた版で、各々 `sh tools/rebuild/build.sh` の後、`python -B tests/rebuild/a17_1_browser.py` を実行。旧版は同じ試験2ファイルを持ち込み、末尾に `--baseline` を付ける。出力は順に target/a171/before、target/a171/candidate。WASM の SHA-256 は旧版 eeec1dbde492457b05a5e1cb43ebde487ab169ccc9ce766116f08c6ee7ab8578、変更後 313a2de7fdb70f6e69f91292285b82252a3d00a96676dda5800cb5d04fcb1f9c。

Chromium 156.0.8078.79、1280×880 CSS px、DPR 1。フォント一覧 SHA-256 は e68c3f37fb914ea298c842aea11946c56b8bb1a53605b1239eb0ef0e99e13049。[撮影記録](record.json) の PNG は表示領域 960×720。合成ブックの先頭シートを Reader.openSection で開く。参照は同じセルを持つコメントなしのブック。旧版のコメント付き2例は package:unsupported、変更後は両方 ok。

|セル|参照 SHA-256|Note 付き SHA-256|
|---|---|---|
|A1|bd5e031cc8c3bb562808af18570636c7776e6f7b028bb8c563e1c9123207b840|f82d4f54580f3715ebc95ba90d6f9e40c7f653a49d4f02c49716af7efaf2906d|
|A1、C3|1fe38970fff82d4ba809cde0b8887cc0010babb7a6808aa8541a07f73ef13f13|219c8841a3c387550e7e9091b0f6bd24fd0001afa10dcac01004e9992b16a877|

A1 は値7、左上 (0,0)、C3 は値9、左上 (160,48)。いずれも80×24、黒字、塗りなし、枠なし。参照と Note 付きの DOM が一致。旧版の参照と変更後の参照・Note 付きは各組で PNG バイト差0。表示対象はセル3個で、非表示 Note は除外。旧版は E=0/3、F は算出不可。変更後は E=3/3、構造 S、外観 V、忠実度 F は各3/3。[代表画面 notes2.png](notes2.png) は旧版で開けなかった離れた2セルを確認するため保存した。

拒否24例も加えた計28操作で外部リクエスト、試験スクリプトの実行、作者・本文マーカーの DOM、アクセシビリティ木、コンソールへの露出はいずれも0件。比較は同じ環境での合成対照に限り、Office 実機・実資料・別フォントは未検証。
