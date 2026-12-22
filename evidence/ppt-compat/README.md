# CT-176　タイトルをレイアウトから継承する PPTX

## 共通エンジンでの再現

対象の共通版は preview.zip の SHA-256 が fb767b8b63ecb59b31d4f604573d8d885d179b545c96ea2c5a76a760efb080e0。変更前後の engine.wasm は同一。合成資料 [title.pptx](../../tests/fixtures/ppt-compat/title.pptx) は python-pptx 1.0.2 の既定テンプレートで slide_layouts[0] を2回追加し、各ページの shapes.title.text と placeholders[1].text のみを変更した。画像なし。1枚目だけでも再現する。

1. 非公開デモの /ooxml/ で合成資料を手動選択する。共通エンジンは1枚目と2枚目の両方を broken として拒否する。共通版単体での表示試験は不合格。
2. ISO/IEC 29500-1 の PresentationML の ph、spPr と DrawingML の CT_ShapeProperties を確認する。スライドの ctrTitle（idx の既定値0）と subTitle（idx 1）には空の p:spPr があり、対応するレイアウトに a:xfrm がある。図形形状や塗りをスライド自身に明記する必要はない。
3. src/ooxml/scene.rs の Scene::draw はスライドの a:prstGeom を必須としてから座標を調べ、さらに a:solidFill を要求する。label も文字を持つ ph を拒否する。報告資料の先頭で両図形を除くと成功し、矩形と単色塗りを補うだけでは unsupported に変わる。後続スライドすべてが同一原因とは判定していない。
4. 次の修正案はスライド・レイアウト・マスターの有効な座標と文字属性を解決すること。背景を勝手に塗らず、非表示文字とガイド文字を出さず、正しい位置で各タイトルと副題を1回だけ読めることを共通版の単体・統合で検証する。専用ビューアで開けても合格扱いしない。

## 非公開デモでの回避操作

Chromium 156.0.8078.79、1100×760 CSS px。表示失敗後、自動的にタブが増えないことを確認。「専用ビューアで開く」を押し、同一オリジンの / で opener がなく、選び直さず全2枚を認識、1枚目から次へ移動して2枚目の表示と元タブのクリアを確認した。撮影対象は合成資料のみ。

|環境|表示失敗時|専用ビューアで次へ|
|---|---|---|
|ローカル|[選択画面](local.png)|[2枚目](local-slide.png)|
|非公開サイト|[選択画面](live.png)|[2枚目](live-slide.png)|

報告資料はローカルの同じ資産でのみ試験。共通版では50枚が broken、3枚が unsupported。手動切り替え後は53枚のページ番号の更新を確認し、通常16、近似34、部分3、表示失敗0。PowerPointとの画素一致、全要素の表示、他ブラウザは未確認。原本・画像・抽出テキストは証跡や配信に含めていない。

## 配信記録

パスワード付きサイトの Worker 版 377fb3f6-77e5-4c1b-b82f-e0dc1f6cbf08。旧版 d5c79789-a8d3-4211-b367-dbed0df1f0c0 から /ooxml/ 以下の index.html、tabs.css、tabs.js だけを変更。前後で認証後の37資産のハッシュ、匿名41件と誤パスワード3件の拒否、workers.dev と preview URL の無効を確認。認証設定は維持した。

python3 -B demo/private/tabs/check.py と同じ手順を [ローカル](local.json) と [配信先](live.json) で実施。幅390と1100でサンプル3形式の画面24枚が一致。新規タブの拒否、対象外ファイル、クリア、再選択を確認。python3 tools/verify.py build demo も通過。
