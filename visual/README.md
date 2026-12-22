# 描画の画像差分テスト

リファクタリングでは `visual/baseline/` の画像を固定する。現在の描画を維持するための基準で、PowerPointとの一致率を測るものではない。

## 変更を確認する

- CT-103 のため、PR、main への push、手動実行で基準画像との比較を一時停止中。CI は `python tools/test_visual_diff.py` と `python tools/verify.py all` を実行し、撮影した PNG を保存する。停止中は差分レポートを生成せず、画像の変化は公開を止めない。
- 再開時は `.github/workflows/ci.yml` の停止案内と単独の比較ツール試験を削除し、`python tools/verify.py all visual` に戻す。再開前に停止中の変更と基準画像との差を確認する。
- ローカルではCIと同じ依存関係で `python tools/verify.py build visual` を実行する。既にビルド済みなら `python tools/verify.py visual`。通常の `all` 単独や個別試験では環境依存の画像比較を行わない。
- ファイル名の集合、画像サイズ、RGBAの全画素が一致した場合のみ合格。圧縮形式や付帯情報は比較しない。欠落・追加・破損・空集合も失敗になる。画素の許容差は0。OS、Chromium、フォントが異なる場合はまずCIで再現を確認する。
- 比較の再開後はActionsのSummaryで対象名、差分画素数、範囲を確認する。座標は左上原点で右端と下端は含めない。Artifactsの `miruplex-tests-<SHA>` を展開し、共通ルート `target/` からの相対パスで `verify/<実行ID>/visual/index.html` を開く。基準・今回・差分を並べて表示し、赤が差分、紫枠がその範囲。サイズ変更時は2枚を並べる。機械処理用に results.json も保存する。保持期間は14日。撮影自体が途中で失敗した場合は checks.log を先に確認する。

## 意図した変更を反映する

ローカルの `target/` はテスト用 Artifact の共通ルート。ダウンロード時はその直下の `verify/` からたどる。

1. リファクタリングと描画仕様の変更は別のコミットに分ける。表示の変更を意図した場合のみ、差分の理由をPRに書く。
2. 信頼できる該当コミットのCI成果物から `target/verify/<実行ID>/target/evidence/screenshots/` の対象PNGだけを選ぶ。新しいテストでは合成資料を使い、入力資料や端末情報が映っていないことを確認する。
3. 目視で確認した画像だけを同名で `visual/baseline/` にコピーする。撮影対象の廃止はテストと基準を同時に削除し、理由を残す。CIは自動更新しない。
4. ダウンロードした撮影結果と更新した基準は `python tools/visual_diff.py <screenshotsのパス> <新規出力先>` で再比較できる。基準の変更だけをレビューできるようにコミットし、CIの合格を確認する。

## 初期基準と検証記録（CT-102）

main 475f35f の [run 38](https://github.com/monaka-do/miruplex/actions/runs/50036393124) から、合成資料のブラウザ試験28枚を採用。グラデーション、プリセット図形、2D・3Dグラフ、段組み、文字、画像、表示失敗時の保持などを含む。デモのdesktop・mobileは表示時間の数字が変わるため別の機能試験で確認する。

比較実装 visual-1 で [run 37](https://github.com/monaka-do/miruplex/actions/runs/50035839319) の同じ28枚と比較し全件一致。run 38の撮影結果のコピーで point-styles.png の (42,42) だけをRGB (0,1,2) にすると27件合格、1画素の差、範囲 [42,42,43,43]、終了値1。再現用の最小ケースは `python tools/test_visual_diff.py`。RGBのみ、アルファのみ、符号化だけの変更、サイズ違い、欠落、未登録、破損、空集合を検証する。

### CT-103　操作欄の描画の揺れ

[run 39](https://github.com/monaka-do/miruplex/actions/runs/50043627379) の 15-budget.png で、操作部の縁にRGB各成分で最大1、計8画素の変化が出た。比較範囲は1280×880の画面上端から760pxまでとし、エラー表示と保持されたスライド全体を含める。スライドが下端を越える場合は撮影前に失敗する。基準はrun 38の画像を同じ範囲で切り出した。run 37・38・39のこの範囲は全画素一致。画素の許容差は変更していない。

[run 50059244718](https://github.com/monaka-do/miruplex/actions/runs/50059244718) の01・03・05〜08・16・17で操作欄の縁だけに最大1階調の差を確認した。8枚とも y=70〜759 は全画素一致。[run 50060170006](https://github.com/monaka-do/miruplex/actions/runs/50060170006) で2本のテストの部分ラスタライズを無効化して描画スレッドを1本に固定し、2フレーム待機した結果、ロゴ等にも差が出た。条件変更を撤回し、基準PNG、比較範囲、許容差を維持した。再発時は実際の差分範囲を確認する。
