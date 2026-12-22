# R0　試験の選択と再現条件

基準は作業ツリーの調査時点。親コミットは `e599fc933d1f2031513db81a7c43f471ab5452f6`。追跡済みの [選択規則](../../tools/check_policy.py) と [実行器](../../tools/verify.py) に未コミット差分がある。ここではキュー操作、試験実行、外部取得、CI変更を行っていない。

## 1　現状の検査差

`PYTHONPATH=tools python3 -B` で `check_policy.required_checks([対象パス], [])` を各行について呼んだ。先頭の4行は実ファイル、5行目は将来の試験パスの例。作業票による手動の追加や、提出時に別途付加する回帰検査は除く。

|対象|選ばれた区分|
|---|---|
|src/rebuild/src/meaning.rs|build, excel, pptx_browser, rust, word|
|web/rebuild/view.ts|build, effects_browser, links_browser, node, pptx_browser|
|tools/rebuild/schema.py|spec, work|
|docs/rebuild/xsd-sha256.json|design, work|
|tests/rebuild/cases.py|build, pptx_browser|
|tools/verify.py|build, excel, pptx_browser, preview, rust, spec, word, work|

- `rust` はルートの Cargo から開始し、[独立クレート](../../src/rebuild/Cargo.toml) は別ワークスペース。通常の `npm run build` は [試作用のビルド](../../tools/rebuild/build.sh) を起動しない。`preview` は旧共通版の配布・表示で、新版の実行証明にはならない。
- [CI](../../.github/workflows/ci.yml) の preview ジョブは `python tools/verify.py all` で登録された SUITES と BROWSER を選ぶ。作業票を読まない。現状は新専用区分がない。performance ジョブの `build perf` は別。既存の `preview, word, build` が一緒のときは候補検査を実行し、さらに `rust, excel, pptx_browser` が揃うと旧意味規則検査も動く。この組合せを維持する。
- [ハーネス](../../tools/work.py) は作業票と提出時差分の両方で選択する。src・web・tools・tests・docs の未追跡ファイルも入力指紋に入る。一方、evidence・.github・作業ツリー外の原本は対象外。調査時点で src/rebuild・web/rebuild・tools/rebuild・docs/rebuild・evidence/rebuild-next・evidence/heritage の6配下で `git ls-files` は合計0件。正式CIには必要な資産を候補コミットに含める必要がある。

## 2　再現時に不足しうるもの

|依存|調査結果と対策案|
|---|---|
|XSD 原本|[47件の固定指紋](../../docs/rebuild/xsd-sha256.json) を手元の原本と、QtExcel/ecma-376-5th の固定コミット `6c1a7f9cac8d3ca0a1713dcfbcb59de2a82bb3aa` の `ECMA-376/` 以下の Git オブジェクト各47件に照合し、全て一致。CIに原本準備の手順がない。CIでは固定版から対象の2ディレクトリだけを準備し、一覧と全指紋の一致を確認する。手元の絶対パスをCIへ固定しない。ECMA-376 第5版とISO 2026年版の区別を維持する。|
|Rust|独立クレートの外部依存は全てルートの Cargo.lock に同じ名前と版がある。独立キャッシュ準備は保証されない。新規環境では `cargo fetch --manifest-path src/rebuild/Cargo.toml --locked` 後にオフライン検査。wasm32-unknown-unknown、rustfmt、Clippy は現行CIにもある。|
|ブラウザ・フォント|既存の browser.py、compare.py、display.py は /usr/bin/chromium 固定。CIはPlaywrightのChromiumを準備する。新版では設定したブラウザまたはPlaywright標準を使い、実行版を記録する。手元の Liberation Sans は SHA-256 `bade59d822652f76e6941aa87b40a87c13d1cc70db98ededb5011127efafd1d3`。CIでは同じバイト列を確かめ、不一致なら比較を停止する。|
|検査と出力|[現行の試作用入口](../../tests/fixtures/heritage/verify.sh) はXSD引数省略時に独立照合を飛ばせる。[過去の符号照合](../../tests/fixtures/heritage/gates.py) は試作の指紋を固定する。履歴を保存し、候補ごとに独立審査した差分と指紋に基づく後継検査を置く。試験用WASMは target/rebuild-next/site、通常配布は dist、公開サイト用は target/pages。試作を配布物に混入させない。|

## 3　R1での最小変更案

1. `tools/verify.py` の SUITES に新専用区分を登録。専用入口を別プロセスで実行し、同名の `verify` モジュールの取り違えを防ぐ。初回に原本と必須入力を照合し、不足、別バージョン、試験欠測で必ず非ゼロにする。新たに生成したWASM、資産一覧・指紋、実行した対照ID、画面の観測値と合否を記録して照合する。古い site の残存物だけで成功しないよう隔離する。
2. 選択規則に src/rebuild、web/rebuild、tools/rebuild、tests/rebuild、docs/rebuild の機械入力、試験定義・選択規則自身と共有ビルド依存を加え、既存3形式の必須試験と新専用区分の和集合を取る。共通試験を置き換えない。R1票でも新専用区分を明示する場合は、割当時点で未登録名を指定すると catalog が拒否するため、実行器と選択規則の先行登録を考慮する。
3. 実行に必須の検査・期待値はハーネスが監視する tools、tests、docs に置く。evidenceの履歴を再利用する場合は外部に固定した許可一覧とSHAを実行前に検証し、更新を独立審査する。新専用入口で入力検査まで完結すれば、CIの全検証への区分追加に workflow 変更は不要。入力の取得・配備や成果物保存の追加は別途CIの差分審査が必要。
4. 検査で個別パス、順序・重複、追加の明示試験との和集合、無関係な形式単独時の影響を確認。実際の `all` 展開でも新入口が1回だけ含まれることを確かめる。新入口未実行、スキーマ欠落、旧版WASMへの差替え、出力不足を失敗させる。選択成功だけで実行済みとしない。正式な候補SHAでのCIは別判定。
