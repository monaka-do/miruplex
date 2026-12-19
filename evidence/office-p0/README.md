# Office形式の分離と回帰確認（office-p0）

比較元は c2795ec。変更後の配布用WASMのSHA-256は `aeed011a7039c574e3df4c9f8c6b117aa3c8b453014b84e2786649d77890dcc4`。

## CT-148　描画前の可視性判定

旧版はグループを再帰した後で通常図形だけの非表示属性を調べ、継承元の装飾を一律に追加していた。
`python tools/verify.py rust` と `python tools/verify.py build template_browser` に合格。
合成入力は tests/template_browser.py の visibility_fixture。Chromium 156.0.8078.79、1440×1100、DPR 1で選択後に「次へ」を2回操作。各ページのSVG内の文字を照合した。

| 条件 | c2795ec | office-p0 |
|---|---|---|
| スライドショー非表示のページ。入れ子グループだけ非表示 | [SECRET が残る](before-1.png) | [MASTER、LAYOUT、SIBLING](visibility-1.png) |
| スライドの showMasterSp が 0 | [MASTER と LAYOUT が残る](before-2.png) | [LOCAL](visibility-2.png) |
| レイアウトの showMasterSp が false | [MASTER が残る](before-3.png) | [CUSTOM、TITLE](visibility-3.png) |

## CT-149　性能測定の完全性

c2795ec の通常集計は charts 全体の欠落、mixed/copy の欠落、旧版の負の roundtrip を個別に見逃した。
`python tests/test_perf.py` で12件合格。欠損・異常値は通常・対照のどちらも集計前に拒否する。異なる時計を使う符号付き参考値 transit は所要時間の検証対象から外す。

## 形式別の境界

- OPCの主パーツと型、パーツ別の参照、外部参照の遮断をRustで検証。Word・Excelは合成メタデータのみ。各本文の描画と大規模XMLのストリーミングは未対応。
- 既存のWASM関数を維持し、文書セッションで展開予算を引き継ぐ。異なる要求の応答で予算を戻さず、失効した応答は公開しない。
- 共有された3資料（53・7・19枚）の全ページで、変更前後のChromiumのRGB画素・表示状態・診断、WASMの各スライド応答と画像89件が一致。表示失敗なし。入力、本文、画像は保存対象外。PowerPoint原本との一致率はこの比較の対象外。

## 統合試験

比較元の c2795ec を target/office0/orig に展開して同じ依存関係で npm run build を実行。比較対象のビルド後、以下がローカルで合格した。

- `python tools/verify.py rust build node` の各対象でRust 112件とNode試験を確認。ClippyはCIと同じホスト、WASM、計測用WASMの3構成。
- `python tools/verify.py browser demo work investigation` でChromium 37スイートとデモ、調査・委任ツールを確認。PPTX名で渡した他形式の型と、宣言型と一致しないルート要素を拒否した。
- `python tools/verify.py perf --perf-base target/office0/orig/dist --perf-browser` でCT-149の実測データ検査と性能比較に合格。WASM 1,065,588 → 1,076,330 バイト。過去の同一版測定の再集計でも5種類の遅延を検出。CIでの再測定は未実施。
