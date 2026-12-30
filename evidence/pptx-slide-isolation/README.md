# スライド分離　試験専用 v0.1

基点 c17ce925f244a144a9982743efa6bc4103988014 ＋既存作業差分。[依頼書](../../docs/rebuild/pptx-slide-isolation-approval-request.md) Aを会話で承認。製品ソースは変更せず、target/slide-iso/copy のみで通常読取の観測入口と試験版を作った。事前確認の office.rs、deck.rs、view.ts、worker.ts の指紋は末尾一覧と同じ。合成資料のみ。元のPowerPoint、3000番、製品の拒否条件・成績は対象外。

## 再現手順

リポジトリ直下、既存ツール環境、未使用の target/slide-iso を前提とする。通常版にも6枚のsectionを返す観測入口だけ追加。ビルドはCargo locked/offline、試験WASM最大64 MiB、TypeScript strict。コピーに限定した試験で、通常配布物は更新しない。

```sh
python -B tests/rebuild/pptx_slide_build.py baseline
python -B tests/rebuild/pptx_slide_isolation.py baseline target/slide-iso/normal
python -B tests/rebuild/pptx_slide_build.py trial
python -B tests/rebuild/pptx_slide_build.py web
python -B tests/rebuild/pptx_slide_isolation.py native target/slide-iso/normal target/slide-iso/trial
python -B tests/rebuild/pptx_slide_isolation.py browser target/slide-iso/site
```

## 自己検証

- 通常版は対応画像で6枚、5枚目の画像だけをCMYK JPEG／16bit PNGに変更すると文書拒否。試験版でもstrictは同じ。Displayの詳細スライドに限り、全検査後、直接配置・単独所有・単一欠落の条件で通知に変更。非表示ページを含む文書は分離しない。既存の画像枠経路は変更しない。
- 初版では複数欠落時に先頭の拒否理由が変化。最初のエラーを残し、全画像検査後に単一候補の場合だけ分離するよう修正。未参照の寸法超過対照はOPCで先に拒否されたので、6枚目から参照してStructure.limitに到達させた。通常・試験版とも重複、共有、複数、非表示、参照異常、破損、過大、累計等15件で拒否応答一致。未参照破損はOpc.invalid、後続の参照あり破損はStructure.invalid。境界内の1024²画像、文書累計上限の対照も通過。
- Chromium 156.0.8078.79、1200×1000、DPR 1、ローカル一時ポート。通常画像6表示、部分表示2種類×10操作。正常4枚と空白6枚目は対応画像版とSVG撮影一致。5枚目は定型理由のみ、非表示で空のSVG。欠落文字・代替文の標識はDOMに未検出。取消・文書切替、clear後の予約と実行／解放数、拒否15件の非公開を確認。A5のWord 3・Excel 1・PowerPoint 1種類で完全5＋部分5を確認。試験対象外のブラウザ、遅着の全タイミング、実メモリ解放、Office一致は未確認。
- 代表画像 [4枚目](cmyk-4.png)・[5枚目](png16-5.png)。SHA-256は [一覧](sha256.txt)。フォント一覧は fc-list を LC_ALL=C sort で整列して採取。生の撮影は target/slide-iso。ブラウザ起動前のローカルソケット制限は実行環境の許可を得て再開。

## 独立静的レビュー（1回、一覧の3ソースと生成コピー）

阻害0・重要0・軽微1。合成6枚での限定分離は妥当。通常版との直接比較はネイティブ応答まで。ブラウザ撮影比較は試験版内の正常対照であり、通常版ブラウザとの一致・独立した忠実度証明には使えない。取消・切替時の旧要求の終了は確認したが、遅着時刻を強制した証拠はない。
