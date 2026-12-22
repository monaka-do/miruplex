# 生出力の書き込み元と後続処理

## 現行の試験とツール

出力先は直接実行したときのリポジトリ直下からの相対パス。検証用にツールや試験を複製した場合は複製先を起点に読む。後続処理が「目視」の行には自動判定の入力としての再読はない。

| 書き込み元 | 種類と出力先 | 後続処理 |
|---|---|---|
| `tests/screenshots.py`、`tests/gradient_browser.py` | PNG、合成 PPTX を `target/evidence/screenshots/` | PPTX は試験中の入力。PNG は下記の画像比較 |
| `tests/image_batches.py` および `tests/` 内の `budget_browser.py`、`chart_columns_browser.py`、`charts_browser.py`、`fidelity_browser.py`、`metafile_browser.py`、`phase4_browser.py`、`point_styles_browser.py`、`presets_browser.py`、`projection_browser.py`、`resources_browser.py`、`solid_browser.py`、`typography_browser.py` | PNG を `target/evidence/screenshots/` | 同じ画像比較 |
| `tools/verify.py` から実行する上記の試験 | `target/verify/<run>/target/evidence/screenshots/`、検査ログは実行ディレクトリの `checks.log` | 枚数を集計。`tools/visual_diff.py` が直下の PNG と `visual/baseline/` を照合し、差分と結果を実行ディレクトリの `visual/` に出力。ログは失敗調査用 |
| `tools/second_browser.py` | 複製先の `target/evidence/screenshots/second/` に PNG | 別ブラウザ確認用。上記の直下比較から除外 |
| `tests/demo_browser.py` | PNG を `target/evidence/demo/`、ハーネス経由では `target/evidence/demo-*/` | 目視 |
| `tests/private_demo_browser.py` | PNG を `target/evidence/private-demo/` | 目視 |
| `demo/private/next/check.py` | ローカル・稼働版の PNG、JSON を `target/evidence/file-limit/`。候補版は従来通りサイトと並ぶ `shots/` | 稼働版比較にローカル JSON を使う。`tools/rebuild/check_candidate.py` が候補版 JSON、PNG のハッシュを検査 |
| `tests/rebuild/advance_observe.py --before` | PNG、観測 JSON を `target/evidence/advance/before/`。通常の観測は `target/advance/current/` | 新たな before は目視用。`advance_score.py`、`advance_fidelity.py` の承認済み比較元は変更しない |
| `tools/evidence_record.py` | 指定した生出力の指紋とハッシュを小さな JSON に集約 | [記録の書式](README.md)に沿って確認し、代表画像とともに選別して保存 |

[CI の検査成果物](../.github/workflows/ci.yml) `miruplex-tests-<SHA>` は `target/evidence/`、`target/verify/*/target/evidence/`、同じ実行の検査ログ・画像差分、`target/paginate/ui/shots/` を対象とする。CI で実行した分だけが収録される。非公開の実資料や認証情報は送らない。

## 過去の調査と基準入力

以下は `evidence/` を起点にした当時の生成元。保存済みの調査コードには検証対象や指紋の固定されたものがあるため現行の再生成手順から外す。現在のツリーでは実行して上書きしない。当時の版を再現する場合は隔離したコピーを使い、新たな観測は上記の出力先に分離する。表の「当時のみ」は現行の自動検査に後続処理がないことを示す。

| 生成元 | 保存した種類 | 読み手 |
|---|---|---|
| `{gates,interop,next-engine,readiness,release-next,ten,word-audit}/route.py` | 段階ごとの JSON | 当時のみ、各段階の調査 |
| `lean-harness/{compare,live,measure,trace}.py` | 計測 JSON、圧縮ログ | 当時のみ、計測比較 |
| `next-engine/{compare,feedback,freeze,probe}.py`、`{ooxml-joint,quality-trial}/{compare,probe}.py`、`release-next/compare.py` | 比較 JSON、PNG、圧縮ログ | 当時のみ、比較処理。旧検査ディレクトリ内の撮影結果を参照する版を含む |
| `word-audit/{attachment,browser,common,compare,legacy}.py`、`readiness/attachment.py`、`prepub/{enter,excel_limits,word_cleanup}.py` | 調査 JSON | 当時のみ、比較・確認 |
| `iso-refresh/{impact,intake}.py`、`office-fix/schema_check.py` | 集計 JSON、XLSX、スキーマ検査 JSON | 当時のみ、調査資料 |
| `semantics/{discovery,summary}.py`、`semantic-fix/summary.py`、`semantic-fix/supplement/{excel,pptx,word}/contrast.py` | JSON、集計 Markdown | 当時の集計処理と報告。指定先に書く `semantic-fix/textbox/reproduce.py` も当時の調査用 |
| `advance-office/{make,reference,replay,publish}.py` | 合成 Office 文書、式・出典・結果・集計 JSON、PNG | 再生と報告生成。保存した合成資料は Word 試験・候補版検査の入力 |
| `wordflow/{before,archive,new_report}.py`、`wordflow/independent/wfguard/displace.py`、`wordflow/independent/wfimplreview/{check.mjs,native.py}` | DOCX、PNG、観測・判定 JSON | `tests/rebuild/{paginate,section_limits}.py` と `demo/private/next/{build,check}.py` が保存された資料や対照を使用 |
| `paginate/{archive,before,report}.py`、`paginate/independent/check.py` | DOCX、PNG、判定 JSON | `demo/private/next/{build,check}.py` が保存された資料を使用 |

基準入力や過去の台帳が参照するファイルはこの変更で移動・削除しない。既に一時領域に出す処理、標準出力だけの処理、読み取り専用の検査は書き込み元から除いた。
