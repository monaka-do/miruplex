# A18-1　ノートあり・なしの全ページ照合

基点 cc2009d0104056f0aadaa6be46bbd4944dc327f7 と [A18-1 単独の実装](../../docs/rebuild/a18-1.md) の各ツリーで `sh tools/rebuild/build.sh` の後、`python -B tests/rebuild/a18_1_browser.py`。基点では試験ファイル2点だけを持ち込み末尾に `--baseline` を加える。Chromium 156.0.8078.79、1200×800 CSS px、DPR 1。フォント一覧 SHA-256 は e68c3f37fb914ea298c842aea11946c56b8bb1a53605b1239eb0ef0e99e13049。生出力のハッシュは [基点](baseline.json)、[候補](record.json)。WASM は順に b61f9cf08edc148504b1d89c07a7de84858a01fa5259185259a9568620a46c3a、4ef2ef8c75277aea62a13c933611701f3818541d7e64455219d9746cedf04da5。

## 操作と結果

合成表題デッキのスライド1枚と2枚の全ページを Reader.openSection で指定する。出力は「月次報告」「営業チーム」、2ページ目は「今後の計画」「第 2 四半期」。比較元は同じスライドでノート部品と関連する宣言だけがないデッキ。基点はノートありで3画面すべて package:unsupported。ノートなしの参照画像は前後でバイト一致。候補では同じノートを付け直した3画面と参照側で文字、順序、矩形、色、画面全体の PNG が完全一致し、表示 E と忠実度 F はいずれも6/6。代表は [2枚目](notes-2-2.png)。同じ画像の重複は省いた。

13拒否例では描画なし。全19回の操作でノートとマスターの専用識別子は DOM、ページ内検索、アクセシビリティツリー、コンソールに未検出。許可されたローカル資産以外の通信要求なし。実機 Office、他の書体・端末、ノート印刷は未評価。

|合成条件（各入力は初回のみ）|入力 SHA-256|結果|
|---|---|---|
|ref-1-1|81aed554e07d3719bf9948d34c4ce3720506d8d237262465cc3ec2f329560f99|ok|
|notes-1-1|ed1ca6b26c9c9b2c0b001359ef0631d7e3284ddfe6ac0e0c1633b1a9c28ff93b|ok|
|ref-2-1|89616bf323c164648906c123fec097d35e14e20e8f128a2fcba4488324d4ec4a|ok|
|notes-2-1|72040717c09fa2da1021c3b855967a4b99cb05907300598d963e5922806c34b2|ok|
|missing|d634b2bdf24ec910c210e70b4192d7a392c45f13e8e4a314d2e1e9bfdc243ea9|package:invalid|
|mistyped|a0272de2d3a9eb44bdb13f2ab1793cff3ea701946d414bf397ef5d29fe6822f9|package:invalid|
|owner|cf7a0bb58e460e0b324ed7655c5e94ac1c097267a0825e72397951b459cfa2a8|package:invalid|
|external|67a205cce65c7b37e0e76df73319145d8eb3c452c3ab4bb9e3ea0868fe1e61c0|package:forbidden|
|cross-slide|405d9cc60a6465dad5211513a69fd0b98fc9cc097cc26895de5509c19bcc74b6|package:invalid|
|duplicate-id|207d63a53580bbdd2649bbdc01bb91e4fa47e711526a228590acd44a81732d32|structure:invalid|
|wrong-id|6ff67c1f0446f837bb5bf57fdff17d2cc39e1ce44c75ceac133a204fd971307e|structure:invalid|
|missing-list|bad3cbe38072480ffad63f00322b5d4d7647998f31b4c511cec83709d0f687fa|structure:invalid|
|wrong-root|82a4be5a2603b7ad20af8d80d373ca0cc776489c5ca2c5a91d055e9c9779cd7f|structure:invalid|
|shared-note|f007e6444ae36cec5c90f6610e236a1e9f0dc0eaa90921be3737789624200bd6|package:invalid|
|script|f9811db3029cfb614a67d42fb4073fa3cb10ecba5440821d54c040b635991a5a|structure:unsupported|
|other-master|9e684aa8273f80e209c44b93e77b6cae06902189eade37e64c96dc0f3ee7f7c8|package:invalid|
|no-master|b875e69f23020821c3dd3ea9cbc58f2de08d9f1a283b0298b2c865b0f6e484ae|package:invalid|
