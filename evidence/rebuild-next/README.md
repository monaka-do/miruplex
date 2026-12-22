# Miruplex 新エンジンの縦断試作　1.2

以下は当時の版の再現記録。現行版は [固定入力の手順](../../tests/fixtures/README.md) を使う。

[設計](../../docs/rebuild/layers.md)　[対象・規格対応・未承認範囲](../../docs/rebuild/vertical.md)　[ハーネスの割当](assign.json)　[入力34組](../../docs/rebuild/fixtures.json)

## 到達点

試作前は独立クレートの L1a まで。今回、合成 ZIP から Worker 内の Rust/WASM を経て Chromium の確定画面まで接続した。既存製品側の正誤や実資料での表示品質を認定する試験ではない。新機能は既存アプリに接続していない。

|段階|実装担当 → 独立審査|結果・制約|
|---|---|---|
|[MCE](../../tests/fixtures/rebuild-next/mce-gate.json)|mce → boundaryreview|3,456対照。未選択の枝内の入れ子と Part 3 本文は保留|
|[XSD](../../tests/fixtures/rebuild-next/structure-gate.json)|schema → structreview|[詳細](structure-review.md)。整形式28組中22受理、6停止。追加358部品は342一致、未対応10、規格に基づき参照器と異なる6|
|[ZIP・OPC](../../tests/fixtures/rebuild-next/package-gate.json)|opc → boundaryreview|111対照。CRC、部品役割、外部関係、局所ヘッダーの整合など。合成 ZIP32 専用|
|[意味](../../tests/fixtures/rebuild-next/meaning-gate.json)|meaning → meanreview|150組。A1参照の絶対指定・先頭0を修正。実効値と出所を分離|
|[配置](../../tests/fixtures/rebuild-next/layout-gate.json)|layout → layoutreview|104組と部分要求34件。追加反例で部分要求の暫定承認を取り下げ、修正後再審査|
|[描画](../../tests/fixtures/rebuild-next/drawing-gate.json)|draw・viewer・root → integrationreview|[独立審査](integration-review.md)。WASM 34＋15件、Viewer の異常候補15件・25要求、実画面34組＋異常候補13件。必須画像がある場合の表示は未承認|

各段階の試験には同じ入力の再利用がある。件数の合算、合格率から規格実装率への換算は行わない。担当者の変更を親が接続してから個別の指紋を記録した。ハーネス上の提出単位は rebuild-vertical 1件。WASM アダプターとビルド用スクリプトも変更一覧と描画ゲートに含めた。

## 画面での確認

[撮影条件](environment.md) を実装前に固定。ZIP を順に読み込んで、文字、順序、矩形、色、選択、アクセシビリティツリー、履歴、停止前後の DOM と PNG を検査した。[観測値](browser.json) の停止時の display は維持された直前の画面。確認用の1枚は4回の描画結果から表題枠の範囲を等倍で並べた。上段が親から継承、下段がスライドで赤を指定した場合。左列から右列で親の塗りだけを赤から青に変更した。

![継承した表題だけが青に変わる](screens/inheritance.png)

等倍の全画面は [Word](screens/word.png)・[Excel](screens/excel.png)・[PowerPoint 赤](screens/red.png)・[PowerPoint 青](screens/blue.png)。合成の最小例に限定。元資料・配布用 WASM・認証情報は含めない。

## 再現手順

リポジトリまたは試作 ZIP を展開したルートで実行する。Rust 1.85.1 と wasm32-unknown-unknown、rustfmt、clippy、Cargo.lock の依存キャッシュ、Node 22.24、TypeScript 5.8.3、Python 3.12、lxml 5.4.0、Playwright 1.53.0、Pillow 11.3.0、fontconfig および撮影条件の環境を使用した。Chromium は試験用の隔離環境でループバックのみ使用。通常のプロファイルや外部サイトを開かない。TSC は tsc 実行ファイルを指定できる。既定は node_modules/.bin/tsc。生成表の再現には所定の2語彙を含む ECMA-376 第5版の展開先を渡す。原本は同梱しない。

```sh
sh evidence/rebuild-next/verify.sh /path/to/ECMA-376
```

引数省略時は XSD 原本からの再生成比較と独立 XSD 対照を省く。出力先は target/rebuild-next と target/rebuild-vertical。再現コマンドは [実装照合](vertical.log)・[Viewer](viewer.log)・[ブラウザ](browser.log)・比較画面の個別実行をまとめたもの。ハーネスの既存製品回帰はフルリポジトリで別途実施する。過去版の l3-bridge.rs、layout-preliminary.json、structure-before-lint.json は経過資料で、現行ソースと再審査の指紋を優先する。

## 改善提案の扱い

各提案は期待値、判定、実装、実績を同名ファイルの末尾で区別した。実績は試験結果を踏まえたハーネス採点。時間やトークンの削減率を測定したものではない。

|改善項目|期待 → 実績|
|---|---|
|[未束縛接頭辞の検出](mce-actual.json)|87 → 91|
|[生成表の再現照合](schema-actual.json)|90 → 94|
|[展開前のヘッダー整合](opc-actual.json)|91 → 95|
|[真偽・整数・小数の識別](meanreview-actual.json)|94 → 94|
|[1 EMU 単位の境界対照](layoutreview-actual.json)|90 → 94|
|[Viewer の時間制御試験を統合手順に採用](integrationreview-actual.json)|93 → 97|

Viewer の提案は単独試験作成後に統合手順への採用を評価した。すべて今回の試作検査に限定。既存ハーネスのコマンドや製品の反例台帳は変更していない。

## 最終判定と再現結果

[提出](submit.json) → [独立判定](integration-review.md) → [承認](approval.json) を [ハーネス記録](record.json) に保存した。既存製品の [統合後の回帰](legacy-regression.log) は11区分、40チェック、ブラウザ4、PNG 13で通過。実装と試験を収めた試作 ZIP を別のディレクトリに展開し、依存キャッシュと同じ撮影環境で [再ビルド・再検証](reproduction.log) した。ブラウザの観測 JSON と表題比較画像がバイト単位で一致した。最終配布用 ZIP には、この結果と承認記録を追加した。
