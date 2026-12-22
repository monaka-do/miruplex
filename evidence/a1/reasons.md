# A1 初回集計　合成32件の最初の停止

エンジン d68b199、通常の読み込み。原本は変更しない。[全件の SHA-256 と一次診断](../../tests/fixtures/a1/summary.json)・[再現手順](../../docs/rebuild/a1.md)。実資料は含めない。

|理由（段階と種別）|追加12件|初版10件|その他10件|計|
|---|---:|---:|---:|---:|
|Opc.unsupported|7|0|0|7|
|Structure.invalid|0|4|1|5|
|Zip.unsupported|3|0|0|3|
|Structure.unsupported|1|0|1|2|
|Zip.limit|1|0|0|1|
|停止計|12|4|2|18|
|厳密読み込み成功|0|6|8|14|

## 部品と原因の照合

識別子は上記 JSON の SHA-256 の先頭10桁（群内で一意）。部品番号は ZIP 中央ディレクトリの先頭を1とする。表の「推定」はエンジンが部品番号を返さず、実装の判定順と合成資料の構成から特定した候補。手動照合はこの版限りで、再集計に自動転記しない。[A0 の分類と仕様根拠](../../docs/rebuild/release/loading.md)に沿う。

|件数|理由と原因|対象の部品|識別子|
|---:|---|---|---|
|6|Opc.unsupported U03 未使用の jpg 既定宣言。次の表外宣言は Word で bmp、PowerPoint で svg|型宣言（推定、順に21、17、21、17、1、1）|ce752afd93、189e01f6f9、8242025173、b0b9c633eb、6cb576b86c、8042790fd5|
|2|Structure.invalid K07 同一種別の描画 ID 重複|ヘッダー 15|204e4d2578、9d2afe60fb|
|2|Structure.invalid K09 負の軸 ID。初版の期待拒否|グラフ 8|3345584595、fc79017837|
|2|Zip.unsupported U02 VML 実体の拡張子|VML（推定、順に10、11）|31dd0f6cb4、7cf89562cb|
|1|Opc.unsupported U05 シートから描画への関係|シートの関係表（推定13）|28e617cdca|
|1|Structure.invalid 背景を参照で指定する文法に直接指定の背景が現れる|スライド 36|a3ae9e37cc|
|1|Zip.unsupported U02 jpg 実体の拡張子|最初の JPEG（推定29）|af4dfc3a89|
|1|Structure.unsupported U16 印刷範囲以外の定義名（印刷タイトル）|ブック（推定5）|a214c5e35e|
|1|Structure.unsupported U18 配置の字下げ属性|スタイル 8|40cc3a87dc|
|1|Zip.limit S01 ZIP 項目51件で上限超過|パッケージ全体、個別部品なし|6875b1047d|

`invalid` は実装の診断であり、規格違反とは限らない。とくに背景の直接指定は [現行の部分文法](../../src/rebuild/src/package/office/deck/grammar.rs) が参照指定しか許容しない。手動照合した候補の後にも別の停止があり得る。上限を緩めたり、不正な軸 ID を成功に数えたりしない。
