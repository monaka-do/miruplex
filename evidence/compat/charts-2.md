# charts-2 の実装試験

Chromium、Rust 1.85.1、release WASM。PowerPoint 2019 PDFとの目視比較。比較資料は含めない。

- cargo test --offline --locked pptx::render で28件成功。CT-67のID 0と9、CT-68の不正入力、CT-69の座標・不正文字・サイズ上限を含む。
- python tools/verify.py solid_browser charts_browser と python tools/verify.py map_browser に成功。18-exploded.png は分離円の合成試験。ゼロ総和・分離量999・異常回転の失敗と前画面保持を検査。架空の2地域で、元データと図形の順序を入れ替えて地理対応・色・欠落時の拒否を確認。
- npm run build、python tools/demo.py、python tests/resave_local.py ORIGINAL.pptx RESAVED.pptx。新資料は53枚すべて表示、33・34・42は簡易表示。旧版は29枚成功、24・25・27・29・30は従来どおり失敗。元資料のスライド番号で記録。
- 33は12個の円柱端と12個の円錐底、34は36面と分離円の値、42は10地域の値と58地域の図形、累積線と帰属表示を確認。スライド番号による実装分岐やPDFの転用はない。

奥行きは静止投影。角度・軸・前後の隠れ方・色は近似。サーフェスはセル4頂点の平均で4色に分類。分離円は系列一括の0〜100%のみ。パレート図は自動ビンを件数順に描画。地図は国別の埋め込みキャッシュを正距円筒図法で描画する。地域名と値を凡例に追加。日付変更線を跨ぐ範囲や複数候補は未対応。外部APIは呼ばない。点圧縮形式は Microsoft Bing Maps Point Compression Algorithm を参照。

試行上限はBase64入力768KiB、解凍XMLは1MiB未満、スライド内の国境点累計65536。依存は既存のflate2を直接利用。各ページ別にNodeでopen_deck直後からinspect_slideを100回繰り返し、WASM線形メモリの確保量を測定。直後は2.6875MiB。100回後は33が2.875MiB、34が2.8125MiB、42が7MiB。ブラウザやDOMの使用量、ピークRSS、実機性能は未計測。
