# 合成初版の拡張経路　共通部の独立審査

担当 richreview、課題 rebuild-rich。[読込](../../docs/rebuild/release/loading.md)、[初版の期待表](../rc0/truth.md)、[以前の対照](../../docs/rebuild/release/pxd.md) に沿い、共通の ZIP・OPC・XML と MCE、補助部品・テーマ・PNG、画面の転送・破棄を審査した。形式固有の継承・配置は各形式の担当が別途審査する。ISO/IEC 29500-1 §§9・15・20・21、Part 2 の関係、Part 3 の互換性処理、ISO/IEC 15948 を参照範囲とする。全規格・全語彙を網羅した判定ではない。

## 初回と修正後を分けた確認

初回の結果は修正待ち。初回の保存ホスト SHA-256 は `cdadf8ca202d0e811abd4de47a17a3e2b22c0668c6fa9bffd3d56c348b552fa6`。補助部品の必須拡張、描画しない書式内の不正な子要素、選んだ経路が検査しない関連部品を受理した。下記は合成 ZIP を取り出して当該部品だけを変え、すべてを Deflate で再圧縮し、ホスト office に標準入力で渡す最小再現。部品追加時は正しい MIME と所有者の関係も加える。

|対象と操作|再審中間版の結果|
|---|---|
|plan.docx の stylesWithEffects.xml の根に `mc:MustUnderstand="w14"` または `mc:ProcessContent="w14:foo"` を追加。quarter/sample.docx の同部品に未宣言の `mc:MustUnderstand="badprefix"`。plan の settings の根に未知名前空間の属性を追加|4件とも unsupported、出力0面|
|plan の fontTable、numbering、settings、webSettings の最初の閉じタグ直前に `<evil:req xmlns:evil="urn:must-read"/>` を追加|4件とも当該部品で unsupported、0面|
|meeting.pptx と tracker.xlsx の theme1.xml の最初の solidFill の先頭に a:notAllowed。tracker の同じ位置に追加の a:sysClr、空の objectDefaults に a:foo|3件が invalid、1件が unsupported、いずれも0面|
|D1 Transitional/levels に、未解決の `w:hyperlink r:id="missing"` を持つ w:hdr を追加。plan と quarter/sample.docx には同参照の w:comments を追加。meeting のスライドから使用しない PNG に関係を追加|D1 と P2 は当初 strict から停止へ。D2 の2件も含め4件とも unsupported、0面|
|tracker、meeting、plan のテーマで、任意の objectDefaults のみを除去、続けて空の extraClrSchemeLst も除去|6件とも strict。補助要素の有無で配色検査を誤って切り替えない|

再審中間版はレビュー用ディレクトリに同一ソースを複製して `cargo build --offline --locked --example office`、SHA-256 は `78bf2d5af17b423aace7c24bdbc861487c47d1d3e1642f1a0a818ffdf5efdc65`。改修途中、一律の名前空間制限が numbering.xml にある未使用の wp14 を拒否したため報告し、限定した不使用の検査後に正常受理へ戻ったことを確認した。

### 入力の独立対照

- quarter/sample.docx、quarter/sample.xlsx、CT-176/title.pptx の ZIP 順を反転しても3件とも strict で各2面。Word の stylesWithEffects、Excel の第2シート、PowerPoint の第2スライドで末尾に `!` を加えると XML 不正、部品自体を欠かせると OPC 不正。各形式のルート関係に External 指定、別途不正な属性付き URI 指定を作り、計12件とも0面停止。
- Word の画像部品2・3で PNG の末尾 CRC を1ビット変えた2件を構造不正で、各部品を 524,289 バイトにした2件を ZIP 展開上限で停止。CRC、IDAT 連結と展開長、走査行の先頭、非インターレース RGB8 への限定、重複表示する画像の合算を確認。
- quarter/sample.pptx の chart1.xml の6箇所の負号を除くと未対応で停止。その後、最初の crossAx だけを負に戻すと同要素先頭で不正。両方とも0面で、正しい軸 ID だけではグラフ描画対応と扱わない。

### 予備画面との照合

WASM `86678d3f971de815949020b974c8b5c253a7298178083c02df200c6f227cea67`。初版の期待表、PNG 20枚、WASM の SHA-256 と実行・解放の対応を独立照合。Word 154、Excel 407、PowerPoint 16で計577要素。正常14面、軸の拒否2件と復帰2件、別枠の不正フィルタ PNG 拒否1件と復帰1件。拒否時の履歴・確定世代・予約残は0。これは予備計測であり、最終ビルドの成績は統合後に別途確認する。

Worker は同期呼出前に経路を決め、画像を外部 URL として参照せずに、RGB の画素列だけを転送する。Reader は画像個数、寸法、画素数と配列長、色数、横区間、座標等を再検査し、固定属性と textContent から構築した表示を一括で置き換える。同じ資料 ID の再要求失敗時は前回の確定表示を保持する。ID 発行元の同一性保証、実端末の総メモリ、Office 実機との忠実度、実資料12件、配信版の判定は対象外。

## 再審結果

**共通部は統合検証に進める。** 再審対象のホスト SHA-256 は `df0e7164621b7e78f42ec01966c60b7fc7f306eed5e3d395b2d7c68e188787ea`。レビュー用に複製した Rust ソース全体と作業ツリーとの差分は確認時点で0。審査時の view.ts、worker.ts、requests.mjs の SHA-256 先頭12文字は順に `931d644a3049`、`9fc13a8ba6d2`、`fa294bf90533`。変更が入った場合はその差分も統合審査で確認する。

上記の正常変異9件と停止34件をこの版で再確認。追加の12件も0面で停止し、計55件の変異で期待どおり。追加した範囲は次のとおり。

- tracker のテーマの最初の schemeClr の phClr を未知値に、gs の位置を -3 と abc に、lin の角度に接頭辞 XX を追加。中間版は strict、修正後は順に unsupported と invalid 3件。
- meeting の docProps/app、docProps/core、ppt/tableStyles、ppt/presProps、ppt/viewProps の根直下に上記と同じ未知名前空間の要素を挿入。中間版は strict、修正後は5件とも該当部品で unsupported。
- 上記の ZIP 順反転に使った3文書について、ルート関係の最初の Target 自体だけを `https://example.invalid` に変更。3件とも OPC で forbidden。URI の接続は試行しない。

補助部品は原本・型・名前空間・関連付けの検査と、必要な設定の解釈に限定する。描画に使わないメタデータ本文の XSD 全件適合、正しい軸をもつ一般グラフ、任意フォントや装飾の再現は確認範囲に含まない。正式判定は対象の固定と必須検証後に行う。
