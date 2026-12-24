# A23　スマホ版 PowerPoint の PDF と外影の照合

基点 ead716c と A23 の差分。Chromium 156.0.8078.79、1200×800、DPR 1、フォント一覧 SHA-256 e68c3f37fb914ea298c842aea11946c56b8bb1a53605b1239eb0ef0e99e13049。
`sh tools/rebuild/build.sh && python tests/rebuild/a23.py` で製品の明示互換経路を初回・再訪し全4枚を照合。[変更のある2枚目](slide2.png) と [16ファイルのハッシュ](record.json)。前回の [合成対照](../a23-resume/record.json) との画素差は各0・17,102・0・0。
[基準・検証結果・再生成手順](../../docs/rebuild/a23.md)。スマホ版の参照資料は利用者提供の PDF。端末画面やデスクトップ版との一致は未測定。
