# P1・X1・D1 の再現記録

**結論**　[機能と対象](../../docs/rebuild/release/pxd.md) に限り、合成試作の次工程へ進める。配信は保留。既存デモも実資料も変更していない。

## 検査したもの

|資料群|結果|証跡|
|---|---|---|
|固定140件の正常群|読込期待84件すべて成功、表示・構造・外観とも P1 64、X1 70、D1 46。空段落2件は別検査|[測定](formats/screen.json)、[保持と位置](formats/native.json)|
|同じ140件の残り|拒否40、範囲外14、解釈保留2。保留は停止の挙動のみ確認|[事前対照](../../tests/fixtures/entry/geometry.md)、[各IDの判定](formats/screen.json)|
|追加17件|表示8件、配置停止5件、読込未確定4件。表示対象13要素。固定群と合算しない|[画面検査器](../../tests/rebuild/format_screen.py)|
|当初の実務寄り合成群10件|正常期待0/8件。拒否期待2件は対象の検査位置まで到達せず未確認|[別枠の結果](initial.json)、[再測定](initial.py)|
|既存 R2・R3|別入口の検証。初版の失敗を今回の合成群で補填しない|[R2](load.json)、[R3](screen.json)、[統合記録](checks.log)|

## 操作と比較

`python3 -B tools/verify.py rebuild` が新しいサイトとホスト検査用のプログラムを作る。WASM は [統合検証の指紋](rebuild.json) で照合する。事前の生成器、期待表、規格判断を指紋で固定し、両語彙の入力を再生成する。出所や応答の検査を画面集計と分離する。D1では部品を文書として組み立て、元のXML指紋も照合した。初版10件の再確認は同じリポジトリで `python3 -B evidence/pxd/initial.py`。初版群はこの工程の合否を決める分母には加えていない。

Chromium 156、1280×880、DPR 1、CSS表示領域960×720。合成資料だけをローカルHTTPの試験ページで読み、1始まりで位置を指定する。前画面が残る場合は位置と画像を照合し、新しい表示の得点に加えない。前画面のない停止は白画面、DOMと選択と読み上げは空、履歴増分は0。復帰は同じ語彙の別の正常文書を要求する。276枚は formats/screen/ に保存し、各要求とSHA-256を対応させた。R3の記録は直下の screen/ に分離した。

|実測画像|読み方|
|---|---|
|[表題の継承](formats/screen/P1-Strict-base-2.png) と [直接指定](formats/screen/P1-Strict-run-24-2.png)|同じ矩形と色で44ptから24ptの太字に変わる|
|[回転と移動](formats/screen/P1-Strict-group-in-2.png)|親の変換で上端が616pxになり、180度回転した表題が枠内に戻る|
|[数値](formats/screen/X1-Strict-sparse-1.png) と [ゼロ抑止](formats/screen/X1-Strict-no-zero-1.png)|D7のゼロだけが消え、A8の9は動かない|
|[表指定なし](formats/screen/D1-Strict-toggle-False-1.png) と [表指定あり](formats/screen/D1-Strict-toggle-True-1.png)|段落と文字に表を加えると検体を抑止し、直接指定の前は表示|
|[変更履歴](formats/screen/D1-Strict-revision-1.png) と [複合フィールド](formats/screen/D1-Strict-field-1.png)|削除された昨日や命令を応答に載せず、明日や保存結果だけを表示|

## 次の判断

初版群のWordは2件がPNGを含むZIPの段階、1件はOPCの段階で停止。Excel 3件とPowerPoint 2件もOPCで止まった。この6件は文書プロパティなど受理範囲外の部品を含む。汎用診断から停止の唯一の原因や、以降の段階の成否は推定しない。軸IDの不正を含む2件は埋め込みXLSX等を含むZIPで停止した。

次に、管理用部品を表示経路と隔離したまま保持する検査と、PNG等の依存関係の検査を優先する。省略や読み飛ばしで読込成功にしない。分類を変えずに初版群を再測定し、P2・X2・D2 の対照を先に審査する。P1のマスターだけidx不一致、CT-176の一般解、D3のページ処理、W6 の12件は未判定。複数位置の再解析、メモリと処理時間の最適化、汎用互換解析も今回の判定範囲外。

[形式別審査 P1](p-review.md)・[X1](x-review.md)・[D1](d-review.md)・[統合前の審査](pre-review.md)。CT-188〜197は試作で修正した条件として specified で追跡し、配信用候補での検証まで解決済みとしない。全件の実資料適合、公開許可は含まない。
