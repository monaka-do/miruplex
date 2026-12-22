# 合成文書の縦断と L5 の独立審査

担当は integrationreview。判定範囲は [5層契約1.2](../../docs/rebuild/layers.md) の固定合成34組と以下の追加対照。L5 で合格とするのは、固定1ページで外部資源を含まない18組の表示と、残る16組の停止時の表示・履歴の維持。公開判定と製品回帰は別に扱う。

## 接続と版

- パッケージの Strict / Transitional と部品役割を L2 に渡す。PPTX は主部品とレイアウトの両方をまず L1 に通し、次に両者を L2 で構造検査し、その後にだけ L3 を実行する。スライド非表示時もレイアウト破損を見逃さない。MCE の対応拡張はこの経路で空集合。
- L3 の出力だけを L4 の既定要求へ渡し、L5 は L4 の命令だけを参照する。L4 の部分要求再審査後の版は 4b5d4563。WASM にはホストの部品試験用投影を含めない。期待値は比較側だけが参照する。
- ABI の外部公開名は mp_input、mp_render、mp_output。Rust が確保した領域を WASM 内で保持し、Worker は入出力ごとに取り直した線形メモリ上の範囲を検査する。Rust 側に外部アドレスを受け取る API はない。unsafe 属性は専用モジュール内の一意なエクスポート名の指定。文書由来の外部通信、URL、未検証の SVG 公開を認める経路は見つからなかった。
- Rust の描画はエスケープ後の長さを検査してから生成。Viewer は制限された文法を先頭から末尾まで照合し、名前空間を指定した要素作成と textContent で組み立てる。1要求ごとの専用 Worker と要求オブジェクトで旧応答を区別し、生存と要求の再確認後にホストの子と履歴を更新する。

## 観測と判定

|対象|独立照合と結果|
|---|---|
|[WASM 直接入力](../../tests/fixtures/rebuild-next/wasm_review.py)|実ビルド 5c492826… の import 0、線形メモリ上限64 MiB、入力上限前後、一回専用の状態遷移を確認。固定34組で XML 6、構造6、意味4の停止診断と18組の生 SVG が一致。成功側では全要素・属性、順序、空セル、文字、色、クリップ、基準線を照合。追加15件は役割逆転、後続部品の破損、表示抑止と構造違反の優先順、文字復元、Fallback、タブ、部品上限、不正 ZIP。|
|[Viewer 単体](../../tests/fixtures/rebuild-next/viewer_review.mjs)|コンパイル済み view.js に代用 DOM・Worker を与え、異常入力15件を拒否。25要求ではフォント待機中の取消、期限切れ後の遅い応答、重複応答、破棄、予約枠の復帰などを確認。終了時にテスト内で稼働中の Worker とタイマーは0。|
|[Chromium](../../tests/fixtures/rebuild-next/browser.py)|初版は表題文字の x を100から900へ変えた入力を受理した。修正後は固定余白と基準線を検査し、この入力を含め13件を拒否。実ブラウザ34組で18表示、16件は表示・履歴・DOM・選択・アクセシビリティツリーと PNG を維持。保存した赤と青の矩形はともに白以外の画素範囲が左96、上48、右480、下144（右・下は範囲外）。|

リポジトリ直下で tools/rebuild/build.sh による試作ビルドの後、以下を実行する。統合検査の [verify.sh](verify.sh) に含まれる場合は重複実行しない。

```sh
python3 -B tools/rebuild/fixture_layout.py rebuild-next/wasm_review.py
python3 -B tools/rebuild/fixture_layout.py rebuild-next/viewer_review.mjs
python3 -B tools/rebuild/fixture_layout.py rebuild-next/browser.py
```

## 未判定の範囲

画像・グラフの復号と必要資源の過不足を扱う正常経路、複数ページのナビゲーション、テンプレート再利用、可変フォント世代、長文や部分的に画面外に出た文字の可視範囲、実ブラウザの物理ピークと連続取消時の解放完了は未検証。アクセシビリティツリーの StaticText の検査は音声出力実測を含まない。固定の管理枠と代用 Worker の停止確認だけで RB・MS・LC の一般条件を満たすとは判断できない。製品接続、実資料、CI、配信の可否は本審査の対象外。

## 統合後の最終判定

**approve**　[提出記録](submit.json) の rebuild-vertical を、上記の合成試作に限定して承認可と判断する。実装者と独立審査者が異なる6件の審査記録から、対象33ファイルの SHA-256 を再照合した。提出差分のうち初回割当外の WASM アダプターとビルド手順は描画審査に含めた。ゲートの対象外だった docs/rebuild/README.md（ae0d4bc2…）と docs/rebuild/vertical.md（9d9716c7…）も現行仕様、対象範囲、観測と照合した。

[試作検証](vertical.log) で各層の正常・拒否対照と最終 WASM の検査結果を確認し、[Viewer](viewer.log) と [Chromium](browser.log) の結果を別に確認した。structural、meaning、layout、browser の4つの観測ファイルは保管版と実行出力が一致した。

[提出記録](submit.json) の指定11項目と実行項目が一致。現行製品の Word、Excel、PowerPoint を含む統合回帰の結果は PASS（checks=40、browser=4、png=13）。ローカルの target/verify/tmpu8magpo8/checks.log（SHA-256 2e8a192152ca7259b2d566798546a95d5ca83731cbb0aaa2ce93c7fbd3ff88bc）を照合した。製品の回帰成功と新試作の表示成功は別集計。未審査の製品機能や公開に関する判定は保留する。
