# 検証記録

試験の入力は[固定データと読取元の一覧](../tests/fixtures/README.md)を参照。
このディレクトリには、反例の再現結果、計測値、合成資料で撮影した画面を保存しています。検証済みの範囲は各記録に記載した版と条件に限ります。

| 確認したい内容 | 記録 |
|---|---|
| グラフ・図形・テキスト | [互換性の検証](compat/README.md)、[グラデーション](compat/gradients.md)、[プリセット図形](compat/presets.md)、[グラフと段組み](compat/chart-columns.md)、[データ点の書式](compat/point-styles.md) |
| 再保存や表示の復元 | [復元試験](restore/README.md)、[再保存後の比較](restore/resave.md) |
| ブラウザでの表示 | [Phase 4 の画面と条件](../docs/history/PHASE4.md)、[デモの撮影結果](demo/) |
| 性能・管理予算 | [Phase 4.1 の測定値](../tests/fixtures/phase41/samples.json)、[Phase 5 の検証](../docs/history/PHASE5-FINAL.md)、[現在の性能試験](../PERFORMANCE.md) |
| 制御モデル | [Lean 検証](../formal/README.md)、[TLA+ 実行ログ](tla/run13.txt) |

[反例台帳](../tracking/cases.yaml) が参照する証跡は [check_tracking.py](../tools/check_tracking.py) が、Phase 4.1 の計測データは [check_phase41.py](../tools/check_phase41.py) が検査します。移動時は参照先も更新し、リポジトリ直下で `python tools/verify.py spec` を実行してください。

画像差分テストの[基準画像](../visual/baseline/)と、ここにある過去の撮影結果は用途が異なります。初期の [RC2 個別実験](../docs/history/rc2/README.md) は過去資料にまとめています。

## 新しい記録の書式（V1）

[出力元と後続処理](writers.md)に従い、1回の実行ごとに空の `target/` 配下のディレクトリを使う。検証用の基準入力は自動更新しない。撮り直せる PNG、ログ、大きな JSON・TSV はローカルと CI Artifacts に保存する。Git には次の判断材料を残す。過去の記録は当時の版のまま保持し、測っていない値を補わない。

1. `README.md` に生成時のコミットと再現コマンド、合成入力、操作、期待と実測、判断、未確認範囲を書く。未コミットの差分がある場合は基点と対象差分も特定する。
2. 同じ環境で Chromium の版、フォント一覧の SHA-256、画面ごとの CSS 幅×高さと DPR を記録する。画面試験がない場合は該当しない項目と理由を明記する。
3. 実行ごとの相対パスと生出力の SHA-256 を `record.json` に記録する。次の例では撮影時と同じ CHROME_BIN とフォント環境を使い、実際の条件ごとに `--viewport` を指定する。フォントは `fc-list : family style` の全行をバイト順に並べ、各行末を LF にした一覧で照合する。コマンドと寸法は実行者が指定する。秘密情報を含めない。
4. 変更した箇所と差分のある代表画像だけを選び、理由と元のファイル名を添えて記録し、報告に画像を添える。差分がない場合はその旨を記録し、同じ画像を再登録しない。

```sh
python tools/evidence_record.py target/verify/実行ID/target/evidence/screenshots \
  --command 'python tools/verify.py all visual' --viewport 1280x880@1 >target/record.json
```

出力先は集計対象の外に置く。実行 ID、撮影条件、ファイル一覧を確認してから、記録用のディレクトリに `record.json` を保存する。Artifact の保存期間後は同じコミットと条件で再生成してハッシュを比較する。

## 同じ画面を保存した複数の試験

同一バイト列のPNGを整理し、[画像の対応表](image-aliases.tsv)に元のパス、残した画像のパス、SHA-256を記録した。各パスはリポジトリのルートからの相対パス。試験別のJSONと測定値はそのまま残している。JSONに記録されたPNGが元の場所にない場合は、対応表でファイル名またはSHA-256を検索できる。

非公開デモのローカルと配信先の画像が一致した場合は配信先の画像を残した。比較に必要な基準画像、レポート生成に使う画像、文書から直接参照される画像は元の場所に残している。
