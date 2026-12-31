# 画像の検査専用走査 v0.1

[承認範囲](../../docs/rebuild/worker-image-scan-approval.md) 。比較元 96e44fd の web/rebuild、比較先は [SHA-256一覧](sha256.txt) の未コミット版。合成限定。Rustは既存のZIP・A28未コミット変更を含む同じ作業ツリーから両者共通でビルド。HEAD単独の製品試験ではない。既存の安全条件・応答・転送・Reader側の再検査は維持。既知の不具合修正を目的とした変更ではなく、反例の新規登録なし。

## 再現

リポジトリ直下で target/worker-scan/{old,new} に既存 target/rebuild-next/site/index.html を複写。変更前後にそれぞれ次の tsc の V を old と new に置換して実行。WASMは同一ファイルを両方に複写。Chromium 156.0.8078.79、ローカルHTTP、既存Playwright。サンドボックス内のChromium起動はsetsockopt拒否、許可されたローカル実行で確認。

```sh
node_modules/.bin/tsc --target es2022 --module es2022 --strict --outDir target/worker-scan/V web/rebuild/{view,worker}.ts
RUSTFLAGS='-C link-arg=--max-memory=67108864' cargo build --offline --locked --manifest-path src/rebuild/Cargo.toml --target-dir target/worker-scan/build --release --example wasm --target wasm32-unknown-unknown
# target/worker-scan/build/wasm32-unknown-unknown/release/examples/wasm.wasm を使用
python3 -B tests/rebuild/worker_image_scan.py old
python3 -B tests/rebuild/worker_image_scan.py new
python3 -B tests/rebuild/worker_image_scan.py regression
python3 -B tests/rebuild/worker_image_scan.py bench
```

## 判定

- I-01〜11。独立した隣接画素比較・配置別集合で数えた10対照（単色、行境界、α違い、透明RGB違い、再配置、区間・色それぞれ直前／一致／超過）。不正7件、画像なし、復帰も照合。検査専用関数の文字列生成回数は全件0。旧版の2色256×128では32,768回。検査用Mapは2キーのままで値は共通の空文字。新旧とも走査は行う。実メモリは未計測。
- 一時的な配信応答だけでパス連結箇所を計数し、実Workerでは到達時に例外を発生させた。合成PPTXの旧版は drawing:invalid、新版は ok。無加工の実Workerで区間・色の各超過は drawing:limit、直後の正常対照は ok。検査境界の直前・一致は関数対照。実Workerの正常対照は上限未満。
- I-12。[旧](old.json)と[新](new.json)の関数対照のパス・例外の集計指紋、Word・Excel・PPTX各1件の #page 内部HTMLと撮影全RGBAの指紋が一致。A5.mixed(kind,0)、位置2、1100×1300、DPR 1。[代表画像](new-pptx.png)。Office実機一致や原本成績には算入しない。
- 新版の既存A3合成Word RGB8＋6形式、42点、診断2、破損7。A5の合成部分表示5・完全5、CMYK、停止11、復号失敗・取消・再試行・最新要求・文書切替も通過。A5末尾のA1資料測定だけ呼出し対象外。旧新の直接対照は実Workerの到達確認を追加後にも照合。統合後の全検証は範囲外。
- [計測値](timing.json) は各行が Worker検査関数・画面側パス関数・Reader.openDisplay応答の順でms。前二者は2色交互256×128の上限一致、独立したChromiumモジュールWorkerとメインで各10回平均。後者は別の合成PPTX通常配置1回、描画完了通知までで物理表示時刻ではない。版の順番を交互に変えて2組予熱・10組本測定。計数フックなし。中央値は5.660→0.395、2.945→3.160、179.60→172.05。Worker関数では短縮。画面側は中央値増加、Readerはばらつきが大きく、全体高速化も無退行も断定しない。

## 別枠のNode 24起動

P0で既存node実体 /opt/codex/runtimes/codex-primary-runtime/dependencies/node/bin/node の版文字列 v24.22.3 とSHA-256 acbe4b8d9153b841ed0697cbfc4f93e767386620edb745ab9358306c0a6f31aa を照合し、当該コマンドだけPATH先頭を固定。既存 tests/rebuild/common_image.py probe で --jitless、old space 64 MiB、AS 512 MiB、CPU 10秒・経過15秒、seccomp・回収処理を維持。子exit -5（Linux SIGTRAP）、監督終了1。標準エラーは既存仕様で破棄。P1・P2の結果は未取得。原因未確定、以降は未実施。制限・ランタイム設定の変更なし。

## 独立レビューと追補

実装に不参加の scan_review が1回静的確認。sha256.txt の16件と新旧3画面を照合。阻害・重要なし。空文字を登録済みとする判定、画面での再検査、転送前の拒否と限定した性能評価を確認。対象はその時点の実装・試験2ファイル・記録。実装は査読後も不変。
軽微な証跡不足を [record.json](record.json) に補った。撮影時と同じ環境で事後取得したフォント指紋と、target/worker-scan に残る比較用ファイル・最終生出力の一覧（Cargo中間生成物を除く）。A3のみ800×220、他1100×1300、DPR 1。追加の到達確認以前の同名出力は別保存していない。代表画像は比較先の合成PPTXのみ。旧版との画素差なし。
改善提案の拒否直後確認を親が別途 python3 -B tests/rebuild/worker_scan_rejection.py で実施。旧新各2種で正常→上限超過→正常。drawing:limit、DOM変更0、直前のHTML・表示・履歴・確定世代・予約不変、実行中・待機なし、正常復帰を確認。追補試験と記録は査読対象外。再査読なし。
