# RC2 の個別実験

- python tests/text_trace.py は同じ重みの仮想キー列でLRUとSLRUのミス数を比較。出力 cache.txt は操作数、LRUミス、SLRUミス。保護24/全32枠は試験条件。文字描画時間や実資料を測定していない。
- python tests/viewer_proposal.py は提案の有限例。出力 viewer.txt。予約の算術、返却、旧通知の例で、DOMや実エンジンの試験ではない。
- python tests/probes_rc2.py はPython PlaywrightとChromiumが必要。CHROME_BIN に実行ファイルパスを設定可能。Chromium 138.0.7204.0での結果は chromium.json。ローカル生成PNGと不正バイト列のSVG画像デコード、共有URLの新規取得可否、非共有WASMメモリの1ページ拡張・上限超過を確認した。OSへの返却、アロケータ挙動、実機の画面品質、全ブラウザ互換性は未評価。

個別実験で製品のテスト合格やLean証明を代用しない。
