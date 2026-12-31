# A28-28 合成背景と混在前景の限定検証

[許可範囲](../../docs/rebuild/a28-png-mixed-approval-request.md)｜基点 39b1700af1dcc377f8553de6a2e736e09e16bdbf ＋未コミット差分。office/background.rs、deck.rs、deck/{preset,projection,projection/tests}.rs の git diff SHA-256 は 76bf443d90af3e1ec2f00412b481db3811f6c1dee3ba331fbe948c087d5c3518。ZIPの並行差分は通常設定。試験コピーだけ MIXED_TRIAL=true、他の試験フラグは無効。開発者検証であり製品成績を変更しない。

## 手順

リポジトリ直下で既存オフライン環境と検証用 index.html を使用。初回に同一Cargo出力先で通常版と混在版の同一バイナリを検出し、その試行を破棄した。以後、空の normal-build / trial-build に分離し、指紋の相違を要求する。今回は専用スクリプトの build を target/mixed-v2 で実行し、同じ実体に対し native、extra_controls、browser_test を呼び出した。下記の一括起動では新規ディレクトリを使用する。

```sh
export PYTHONPATH=tests/rebuild:tools/rebuild CARGO_NET_OFFLINE=true CHROME_BIN=/usr/bin/chromium
export CARGO_INCREMENTAL=0 CARGO_PROFILE_DEV_DEBUG=0 CARGO_PROFILE_TEST_DEBUG=0
export CARGO_TARGET_DIR="$PWD/target/mixed-build"
cargo test --offline --locked --manifest-path src/rebuild/Cargo.toml --lib -q
python -B tests/rebuild/a28_png_mixed.py
```

- Chromium 156.0.8078.79、1440×900、DPR 1、描画960×540。fc-list を LC_ALL=C sort した SHA-256 は 88a92fd20872e304bc4ccfdd1549563c9a5e995ebbbd2e35bbe7aa352adcde1a。フォント・各撮影・入力・WASMの指紋と判定は [report.json](report.json)、実行ファイル・試験は [hashes.txt](hashes.txt)。
- 実装前の非交差・包含は既存通常版 Structure.limit、既存文字版 Structure.unsupported。開発者の観察であり変更前ログの独立指紋は未保存。修正後の通常版と専用厳密の拒否は各正常候補に対して再確認。
- Rust 149件合格（親子・記号逸脱・接辺等含む）。通常版の a18_2.OFFICE と load_summary.OFFICE を target/mixed-v2/normal に向け、unittest で a28_foreground_text、a28_stream、a28_background、a28、a289、a2810〜16、a2824〜27 の計97件合格。別々の一時コピーで LAYER_TRIAL または TEXT_TRIAL のみを有効にした office を使い a28_layers.native（拒否14件）と a28_png_text.native（正常12件・拒否15件）を確認。両旧版で混在2配置はそれぞれ Structure.invalid、Structure.unsupported。旧矩形版を unsupported と仮定した初回確認は不一致で、旧文字版と区別して再確認した。

## 合否と限界

- 合成資料のPNGと前景は試験入力から生成。XMLの出典・段落・記号・ラン・座標・塗り・順序を照合。10件に通常版と専用厳密の拒否対照。16件の構造拒否は negative を参照。marker-out は親枠も交差するため、記号だけの逸脱は別途Rust単体で確認。
- 画面21回は正常候補10、背景のみ・直接文字・矩形のみ6種、区間・色超過と復帰。単色背景を替えたときの矩形内部の寄与、矩形外の不変、文字なしとの行別差を照合。[triangle.png](triangle.png) は見出しと ▸ の代表例。文字なしからの変化は見出し313、記号83、本文422画素。same は差0で可読性を保証せず、ink-fill は塗りと文字が同色でも差560。画素差だけで字形や文字内容を判定しない。
- 合成色の正確なRGB、量子化、境界被覆、フォント忠実度、他ブラウザ、Office実機一致、原本や機密文書への適用、製品統合は判定対象外。全体統合試験なし。

## 独立レビュー

第1回 mixreview が上記Rust差分と試験 d583a6e9b742b8e488e7282f80e45afc73c9a6e43ce1c40a7624f45d14c72491 を静的に確認。実装逸脱は確認されず、継承前景・実際の影・一般白文字・画面の上限直接確認と拒否段階・証跡の不足で保留。試験と記録を補完し、Rust・WASMは同一。レイアウトへの塗り図形の挿入が先に invalid となった予備対照は採用せず、文字枠の継承を検査。

再確認対象は試験 122a8e2e488765be3f1b9c774ff1b6cb16e1a31f92ca1dc4d7edaee3250eca1b。専用ホスト・Chromiumを同一版で再実行し、上記10・16・21件を確認。追加で実際の outerShdw、レイアウト・マスター前景が Structure.unsupported、背面なし白文字が Layout.unsupported、矩形2個と文字が compatible。画面側の imagePaths 単独でも区間・色の各上限ちょうどを受理し1超過で拒否。通常版・厳密の各10件は Structure.limit でページなし。これらの追加確認は supplement、view_limits、normal_and_strict に記録。

第2回（最終）mixreview が同一Rust差分、補完後の試験、実行指紋、report.json（8ae62aa20d8f8af83b562d1a95a4921790fff9bfec23a1d672ac38df996f4716）、代表画像を静的に照合。初回必須指摘を解消、未解決の阻害・重要事項なし。試験専用の限定成立を支持。変更前結果は開発者記録に依存する。レビュー担当による再実行なし。
