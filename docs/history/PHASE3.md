# Phase 3 ｜ PPTX構造解析

基点 1c4d228039da8cd3bb38fe3431c26c5452799011。解析結果を確認するためのローカル画面。ファイルの表示成功や描画履歴には計上しない。

## 動作

1. web/main.ts がファイルサイズを検査する。選び直すと旧Workerを終了し世代を分離する。解析試験用に開ける文書は同時に1件。
2. web/probe.worker.ts で FileReaderSync を使い、1 MiBずつWASMに書く。出力はWASMから毎回新しいビューで読み、JSONをコピーする。src/lib.rs の no_mangle はシンボル公開のみに限定。Rust内にunsafeブロックはない。入力先への書き込みは返却長以内、次のWASM呼び出し前に限る。
3. src/package.rs でZIPの名前・重複・宣言量を検査し、各XMLの展開時にも実際の長さを制限する。解放後も累積展開量を保持する。XMLツリー構築前に深さとトークン数を検査し、DTDを拒否する。
4. src/pptx.rs はルートの officeDocument、Content Types、プレゼンテーションの sldIdLst と Relationship ID から順序と寸法を決める。選択時に該当スライドと関係ファイルを開き、図形数・参照数・レイアウト→マスター→テーマの内部パスを返す。画像やグラフの参照先の存在を検査する。外部リンクを取得しない。
5. 解析要求は実行中1件と最新の待機位置に集約する。CT-06のA→B→Aで位置だけを比較すると古い応答も一致するため、Workerと要求番号で照合する。解析失敗時も別のページへ移動できる。

## 試験値と境界

- spec/memory-policy.yaml のStandard試験値を使用。RB-01 入力64 MiB。RB-02 個別64 MiB、宣言合計と実展開累積はそれぞれ512 MiB。再解析も累積するため繰り返し操作で到達すればファイルを開き直す。RB-03 深さ128、属性・テキスト等を含むトークン数200,000。RB-04は対象要素5万件の事前検査のみ。描画後の上限は後続工程。
- 追加の実装試験値はZIPエントリと関係各32,768、内部パスと関係ID各1,024バイト、関係先4,096バイト。WASM線形メモリ上限256 MiB。制限値の正式採用や物理メモリ上限を意味しない。ZIP索引構築後に件数を検査するため、過大な索引や複雑なXMLではメモリ確保失敗でWorkerが停止する可能性がある。
- 通常のPPTX、UTF-8 XML、Stored/Deflateを対象とする。全OPC URIの正規化、暗号化、UTF-16、マクロ、寸法省略文書、全スキーマへの適合は未対応。対象外の参照表現で解析失敗する場合がある。XMLと参照先の存在確認は画像復号・グラフ内容検証を含まない。継承値の適用とSVG描画はPhase 4。
- Workerの協調キャンセル、複数文書の統合予算、差分テストの製品側イベント出力は後続工程。Phase 2のモデル証明は本実装のメモリ安全性を保証しない。

## 再現

READMEのビルド後、cargo test --locked と npm test を実行する。npm run preview を起動し、別端末で以下を実行する。Python 3.12、python-pptx 1.0.2、Pillow、Playwrightを使用。外部Chromiumの場合は CHROME_BIN を指定する。

```sh
python tests/build_browser.py
python tests/pptx_browser.py
```

[検査ログ](../../evidence/phase3.txt)。python-pptxで生成したテスト資料を使用。Microsoft PowerPointで保存した実資料の互換性は未確認。
