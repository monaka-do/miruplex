# 合成試験の査読指摘対応と次の判断

基点 cc03f76eab00152d6e00dd442a5528dd26a0500b。利用者が指摘2件の修正と保全、WASM隔離条件の設計調査、JPEG関連一次仕様の確認を選択。[初回記録](README.md)と[査読記録](review.md)は当時のまま。sha256.txt は査読時点の旧版指紋で、修正後の照合は sha256-fixed.txt を使う。追加独立レビューなし。

## 終了状態と合成画像記述

- tests/rebuild/common_image_status.py で子だけを固定対照に置き換えて実監督の終了状態を検査。子が成功風の出力後に7で終了、シグナル終了、WASM利用不可、不正な空オブジェクトの4件で修正前はすべて0。正常対照を加えた5件は修正後に順に1、1、2、1、0。子の異常時は部分出力を捨て、元の終了値を exit 欄に残す。
- common_image.py の終了値は0が当該コマンド成功、1が失敗、2が保留。probe の成功は起動確認だけ。転送やJPEGの成功を意味しない。jpeg は局所対照の成功時も、XMP・ICCを実行していないため2を返す。
- common_image_jpeg.rs の固定出力配列を、検査したSOFの原寸、復号器の寸法と成分、変換したRGBAの形式・全α・実長と合成宣言から構成。ID、世代、配置、色域、伝達関数の5欄は試験上の指定。正常と復帰の全14回を独立した固定期待値と照合し、12欄を一つずつ変えた内部対照を全件検出。結合された画像転送・色管理の検証には含めない。

リポジトリ直下、既存の制限・オフライン依存で親が直列実行。Node 22.24.0、Python 3.12.14、Rust 1.85.1。新しいWASMやブラウザ・実原本の試行なし。

|python3 -B の引数|終了|観測|
|---|---:|---|
|tests/rebuild/common_image_status.py|0|5/5|
|tests/rebuild/common_image.py probe|2|worker=1、wasm=0、転送18件未実施|
|tests/rebuild/common_image.py budget|0|44件、拒否後復帰21件、残量0|
|tests/rebuild/common_image.py jpeg|2|正常7・指定拒否7・復帰7、残量0。初回の9指紋一致。算術側ID 2と出力12欄一致。再起動マーカー処理の未使用警告あり|

総合保留。終了状態の修正と画像記述の改善に限定し、利用者の実文書、製品受理、描画、H22への適用は行っていない。

## WASMの隔離条件（案）

現行Nodeでは --jitless のWorkerでAPIなし。別の既存Nodeの静的文字列に v24.22.3、13.6.233.17-node.63、wasm_jitless がある。インタープリター有効化の証拠にはならない。別途許可後の候補は、実体指紋と子のPATHを固定し、同じ制限でprobeだけを先行すること。現行の監督は実行名 node でAS上限を分岐するため絶対パスの単純置換は避ける。空モジュール、関数実行、線形メモリ確保、実転送は別判定。APIなし・予算超過ならその場で停止。JIT有効化、専用ランタイム構築、上限変更は別判断。JavaScriptだけの移譲対照でWASM経路の成立は判定できない。

## JPEG関連一次仕様の照合は保留

[Android Ultra HDR](https://developer.android.com/media/platform/hdr-image-format?hl=en)、[CIPA DC-007候補](https://www.cipa.jp/std/documents/e/DC-007_E.pdf)、[Adobe XMP](https://developer.adobe.com/xmp/docs/XMPSpecifications/) への接続はこの環境で403。後二者はヘッダー取得段階。いずれも参照候補で、本文・適用版・条項は確認できていない。

[依頼書§5](../../docs/rebuild/common-image-approval-request.md) に対し、MPF相対起点・領域、XMPの名前空間・順序・重複とゲインマップの用途、SDRベースの識別、ICC・丸めの独立期待値が未確定。局所的な索引対照の成功から規格適合を判定しない。一次資料の該当箇所を確認できるまで受理範囲を変更しない。
