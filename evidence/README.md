# 検証記録

このディレクトリには、反例の再現結果、計測値、合成資料で撮影した画面を保存しています。検証済みの範囲は各記録に記載した版と条件に限ります。

| 確認したい内容 | 記録 |
|---|---|
| グラフ・図形・テキスト | [互換性の検証](compat/README.md)、[グラデーション](compat/gradients.md)、[プリセット図形](compat/presets.md)、[グラフと段組み](compat/chart-columns.md)、[データ点の書式](compat/point-styles.md) |
| 再保存や表示の復元 | [復元試験](restore/README.md)、[再保存後の比較](restore/resave.md) |
| ブラウザでの表示 | [Phase 4 の画面と条件](../docs/history/PHASE4.md)、[デモの撮影結果](demo/) |
| 性能・管理予算 | [Phase 4.1 の測定値](phase41/samples.json)、[Phase 5 の検証](../docs/history/PHASE5-FINAL.md)、[現在の性能試験](../PERFORMANCE.md) |
| 制御モデル | [Lean 検証](../formal/README.md)、[TLA+ 実行ログ](tla/run13.txt) |

[反例台帳](../tracking/cases.yaml) が参照する証跡は [check_tracking.py](../tools/check_tracking.py) が、Phase 4.1 の計測データは [check_phase41.py](../tools/check_phase41.py) が検査します。移動時は参照先も更新し、リポジトリ直下で `python tools/verify.py spec` を実行してください。

画像差分テストの[基準画像](../visual/baseline/)と、ここにある過去の撮影結果は用途が異なります。初期の [RC2 個別実験](../docs/history/rc2/README.md) は過去資料にまとめています。

## 同じ画面を保存した複数の試験

同一バイト列のPNGを整理し、[画像の対応表](image-aliases.tsv)に元のパス、残した画像のパス、SHA-256を記録した。各パスはリポジトリのルートからの相対パス。試験別のJSONと測定値はそのまま残している。JSONに記録されたPNGが元の場所にない場合は、対応表でファイル名またはSHA-256を検索できる。

非公開デモのローカルと配信先の画像が一致した場合は配信先の画像を残した。比較に必要な基準画像、レポート生成に使う画像、文書から直接参照される画像は元の場所に残している。
