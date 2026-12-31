# S1 第4回　合成PPTXの取消と読込診断

対象は 6fc34fd 上の未コミットS1。実装・専用試験・モデル18件の一覧の SHA-256 は
`9d3138e765984438bbd2e7e4339709e8b00e8345230a222f5541603e3472d864`。
製品の変更、採用、性能測定、利用者の終了判定を含まない。

- CT-372。互換2枚目の表示後、1枚目のフォント要求到達を待ち、取消してから待機解除。
  旧版は同じSVGと通知を残したまま compatible → rejected。修正版は待機中も取消後も
  compatible と履歴1を維持し、要求結果は cancelled / none。
- CT-373。厳密読込できる合成PPTXで、非交差のPNGと引用符を含む文字列により
  出力1 MiB超過を発生させた。両ABIは loaded=1 / drawing:limit。第1修正は
  Readerで拒否一律 rejected としたため単発版と異なった。最終版は要求の strict を維持し、
  未確定の互換応答を成功にしない。初回の表示面は空。破損・非表示・範囲外は rejected。
- 画面を示す load は確定面を優先し、画面がない開いた世代では直近の終端診断を参照する。
  close後は none。要求単位では last.load を参照。旧面と今回の要求の状態は一致を要求しない。
- TLA+ は SessionDisplay.cfg で2世代・各3要求まで2,293状態を探索。
  SessionDisplayBefore.cfg が取消で終了12、SessionDisplayStrictBefore.cfg が拒否時の
  動作違反で終了13。論理面と要求結果を検査し、ブラウザ・資源の物理回収は保証しない。
  詳細は formal/tla/SessionDisplay.tla と第4回追補の実行ログに記録した。
- 既存の単発・専用ビルドを隔離。Rust 1.85.1、WASM最大64 MiB、TS 5.8.3 strict ES2022、
  Chromium 156.0.8078.79、DPR 1。既存期待画素のSHA-256は s1_controls.py に固定。
  実行は専用資産だけのディレクトリを SITE、単発を S0_SITE、期待PNGを EXPECTED、
  空の出力先を OUT としてリポジトリ直下で行う。実際の回収不能時は続行しない。

```bash
export PYTHONPATH=tests/rebuild:tools/rebuild:tests:tools
python -B tests/rebuild/s1_controls.py pin > "$OUT/pins.json"
python -B tests/rebuild/s1_session.py
python -B tests/rebuild/s1_load.py s0 "$OUT/pins.json"
python -B tests/rebuild/s1_load.py s1 "$OUT/pins.json"
```

その他の対照は専用試験、実行記録、追補報告書を参照。画像IDは入力の部品順と固有色で対応付け、
生の内部IDを画面側で計測していない。前景はXMLに基づく構造と独立した画素領域だけで判定。

## 第4回終了記録

利用者が成果物確認後に第4回の終了を決定。生成基点は
`6fc34fd68696858ddcde6783d885b64801088c7e` と当時のS1差分。
最終査読対象18件はリポジトリ直下で `sha256sum -c evidence/s1-round4/review.sha256` により照合できる。
ブラウザのビューポートは1440×900、SVGは960×540。実行時フォント一覧のハッシュは今回の証跡で確認できず、環境の完全な再現性は未確認。

- T01〜T04　単発版との拒否比較、同一セッションの構築1回、出力の貸出・解放を確認。
- T05〜T10　切替、取消、上限と障害を確認。管理予約は正常終了でゼロ。回収不明時は残額を隔離して受付停止。
- T11〜T13　画像対応と再訪、既存の複合禁止と両側の上限を確認。固定背景と白紙は全画素、前景は構造と1枚目の背景16画素。Office一致は判定外。
- 独立査読3名（ABI・形式、状態・資源、描画・回帰）が共通指摘CT-373の修正を最終版で確認。T01〜T13は限定範囲で機能合格。T14は未測定。製品採用・S2・R1は含まない。

提供済みZIP内の生出力の照合一覧は outputs.sha256（ZIP展開先基準）。初回失敗・負対照も含む。
実行手順は上記とZIP内の prior/build.sh、専用試験、formal/README.txt を参照。
最終版の再確認は final/、ABIは abi2/、追加モデルは tlc/。封入時のREADMEとHANDOFFの状態は終了判断前。

| 外部成果物 | SHA-256 |
|---|---|
| s1-round4-final-evidence.zip | 5932174f69a5a179d962f3b01d6154e5ecbb827ff0b7885754fe8ea8545d7ad7 |
| s1-round4-final-report.pdf | e0345bd3ce143aa6256842a2f960d010c64e9e0b0c0aaaa91b989927e893cf4e |
