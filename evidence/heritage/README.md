# PowerPoint の表題継承　合成試作の記録

以下は当時の版の再現記録。現行版は [固定入力の手順](../../tests/fixtures/README.md) を使う。

[判定条件 H1〜H4](../../docs/rebuild/inheritance.md) と [5層の共通設計](../../docs/rebuild/layers.md) に基づく試作。契約案のうち単一表題と固定ページの条件に限り、[独立審査](../../tests/fixtures/heritage/rules-review.md) を経て実装した。ISO/IEC 29500-1:2026 の本文を意味の根拠とし、ECMA-376 第5版の XSD を構造照合に使用した。規格で決まることと試作で置いた仮定は判定条件に明記した。

## 追跡方法

[ハーネスの割当](assign.json) は統合単位で1件。親が接続・再現手順・画面試験を担当し、各段階で実装と独立審査を分けた。合成試験の件数は対象が重なり、規格網羅率へ換算できない。

|段階|担当 → 審査|主な成果|
|---|---|---|
|[規則](../../tests/fixtures/heritage/rules-gate.json)|rules → rulereview|§19.7.10 の部品別制約を確認。マスターの type 省略を obj として扱い、明示の ctrTitle と同じく意味上の不正と判定|
|[H1](../../tests/fixtures/heritage/foundation-gate.json)|schemax・opcx・root → foundationreview|[434件の構造・OPC対照](foundation-review.md)。名前空間付きの r:id と数値 id を分離。XML 空白、正号、先頭の0を含む数値 ID の誤拒否を修正した|
|[H2・H3](../../tests/fixtures/heritage/resolution-gate.json)|resolve・root → inheritreview|[意味と依存関係](semantics-review.md)。合成188組で採用126、停止・抑止62。別途、依存先の位置を変えた6観測を拒否|
|[H4](../../tests/fixtures/heritage/display-gate.json)|root → finalcheck|[実画面と統合回帰](final-review.md)。単一の表題矩形、塗りの RGB、選択文字とアクセシビリティツリー、停止時の履歴と直前 DOM を照合|

## 変更した境界

- [OPC](../../src/rebuild/src/package.rs) は Presentation・Slide・Layout・Master の関係と、Master から Theme への暗黙関係を検査。空のマスター以外も原文のまま渡す。以前 OPC で拒否していた空の sp は構造層で拒否し、標準と異なる有効な bg1 は保持する。同じ入力の対照を [パッケージ試験](../../src/rebuild/tests/package.rs) に残した。
- [生成器](../../tools/rebuild/schema.py) と [構造検査](../../src/rebuild/src/structure.rs) は入力の役割を6種類に増やした。親の型を限定し、テーマで使える線や効果がスライドの図形で黙って無視されることを防ぐ。従来の schemeClr 未解決2件は、XSD 受理後にテーマの必要性を判断する段階で止める。[旧150件の再検査](../../tests/fixtures/heritage/previous.py) ではこの2件だけ停止層の期待を変更した。
- [実効値の決定](../../src/rebuild/src/meaning.rs) と [接続](../../src/rebuild/src/bridge.rs) を変更した。試験専用の inspect lineage に合成 ZIP を標準入力で渡すと、属性別の規則・原文バイト位置・依存先を確認できる。部品番号1〜4はスライド、レイアウト、マスター、テーマ。画面へは選択された命令だけを渡す。配置計算、SVG 生成と Viewer は変更していない。

## 表示の対照

[固定環境](../../tests/fixtures/heritage/environment.md) で同じ [入力生成器](../../tools/rebuild/inheritance.py) から両語彙各35組を作成。旧試作 ZIP のソースを別に再ビルドして [変更前](before.json) の44組がすべて未対応だったことを確認した。表題の塗りはマスターで accent1。1行目はスライド側が色マップを省略、2行目は明示的にマスターを選択、3行目はスライド側で上書き。右列ではレイアウトの指定だけを変えている。

![マスターの赤、レイアウトの青、スライドの緑の比較](../../tests/fixtures/heritage/screens/mapping.png)

- [実画面70組](../../tests/fixtures/heritage/display.json) のうち44組が表示。表題の矩形と文字、RGB、順序、選択とアクセシビリティツリーを検査し、親の案内文は画面に送らなかった。スクリーンリーダーの音声確認は対象外。
- 26組で表示・履歴が不変。[ホストでの別照合](outputs.log) では外部参照2、関係切れ2、XML不正2、構造不正6、意味上の未対応6、意味上の不正6、表示抑止2。後段の命令・値の混入は0。両語彙計266部品を補助 XSD に照合した。
- [従来の検証](vertical.log) と [ブラウザ回帰](display.log) では合成34組の観測 JSON と継承比較 PNG が旧版と完全一致。前回の改善提案 c1bfa1cb8f9e4a9baceab09c8bb400e2 を引き継ぎ、時間を制御する Viewer 試験で15候補を拒否し、25要求の後に残るタイマーと Worker が0であることを確認した。
- [両方省略でマスター採用](screens/map-0-0.png)、[レイアウト選択](screens/map-0-2.png)、[スライド選択](screens/map-2-2.png)、[位置と寸法の別指定](screens/partial.png)、[塗りなし](screens/no-theme-clear.png) が個別の画面。比較図はこれらの試験で作成した表題領域を等倍で並べた。

## 限界と次の判定

表題は一つだけ。複数の枠を照合する一般則、スタイル行列、色変換、Theme Override、Presentation 側のテーマの利用、フォントの継承、画像・グラフ、実資料での表示品質は未判定。テーマのフォント・スタイルは最小構造のみ検査し、描画は引き続き試験用の固定書体を使う。上限は合成 ZIP32 の12項目、総展開768 KiBなどで変更なし。製品への切替、配信、実資料12件の検証を含めない。

## 再現方法

リポジトリまたは試作 ZIP を展開したルートで実行する。ツールの版と依存キャッシュは [前回のセットアップ](../rebuild-next/README.md) に従う。XSD 原本と外部依存は別途用意。TypeScript の実行ファイルは TSC 環境変数で指定できる。ブラウザは隔離された試験環境でループバックのみを使用する。

```sh
python3 -B tools/rebuild/fixture_layout.py heritage/verify.sh /path/to/ECMA-376
```

引数なしでは XSD 原本を必要とする再生成比較、H1 独立対照と部品の XSD 再照合を省く。出力は target/heritage と target/rebuild-next。旧記録を維持したまま [指紋の検査](../../tests/fixtures/heritage/gates.py) で再審査したファイルを明示する。フルリポジトリのハーネスによる既存製品の回帰は別に実行した。

## 作業中の改善と再審査

比較用パネルの見出しの太さを表題まで引き継ぐ不一致を独立審査で検出した。[初回の比較画像](screens/comparison-before-fix.png) は不合格記録。枠の文字の太さを元に戻し、[再撮影](recapture.log) では6枠の全画素をそれぞれ元の表示と比較する。新エンジンの描画結果とは分けて扱う。

|今回の改善提案|期待点 → 実績点|
|---|---|
|[色表を二重に引く誤りを識別](rules-actual.json)|94 → 94|
|[Master の type 省略・ctrTitle を対照](rulereview-actual.json)|94 → 94|
|[部品名を交換し全バイトを比較](foundationreview-actual.json)|93 → 97|
|[図形の線・効果を誤って受理する拡張を検出](schemax-actual.json)|94 → 94|
|[BOM・日本語・改行を含む原文位置を照合](inheritreview-actual.json)|97 → 97|
|[停止26件を画面と配置の両方で確認](finalcheck-actual.json)|97 → 97|

採点はハーネスの提案評価。対応率や処理速度の指標には使用しない。

## 再現と承認

試作を収めた ZIP を別のディレクトリに展開し、コードと試験の指紋を確認してから新規ビルドした。[再現ログ](reproduction.log) の通り XSD 原本との照合を含む再現手順に合格。合成70組の表示記録、6枠の比較画像、既存34組の表示記録は元の結果とバイト単位で一致した。最終 ZIP には審査の記録と確認ログも追加した。

### 4部品に決定元が分かれる例

[原文と追跡結果](trace.json) は独立審査の件数に含めない説明用の追加観測。両語彙で S から位置、L から寸法、M から矩形と塗りを採用した。M が指定した accent1 を L の表で accent2 に写し、T の RGB #1859AE を取り出す。L の表には accent2 → accent3 の行もあるが、写像を繰り返さない。最終矩形は (0,100,300,80) px、表示文字は TITLE のみ。

### 統合検証時の撮影タイムアウト

初回は [追加の Word 投影試験](timeout.log)、再提出時は [基本の Word 投影試験](timeout-alone.log) で、Chromium の画面撮影がフォント準備後に30秒でタイムアウトした。いずれも失敗として記録した。並行実行のない再提出でも発生したため、負荷だけが原因とは判定できない。対象を切り出し、同じローカルサーバーと合成入力を使った [単体の再実行](diagnose.log) では13画面が従来の成功記録とバイト単位で一致した。原因の特定は保留。試験の除外、時間制限の延長、既存ハーネスや製品コードの書き換えは行っていない。

同じ変更を再提出し、[選択された8区分](submit.json) の [38チェック](regression.log) がすべて成功。ハーネスの提出は撮影失敗2回と成功1回。既存製品の試験に新エンジンの試験件数は含まない。今回は Viewer や描画生成コードを変更していない。前回の11区分から Node・リンク・効果の独立区分は自動選択されず、試作用 Viewer の Node 検査は新エンジン側で個別に実施した。担当と実行項目は [完了記録](record.json) を参照。
