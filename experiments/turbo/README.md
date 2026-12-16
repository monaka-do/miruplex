# Miruplexでのlibjpeg-turbo比較試験

対象はPhase 5.3に続く比較用ブランチ。通常版の復号は従来のブラウザAPIのまま。web/images.ts の installTurboTrial をプレビュー開始前に呼ぶと、縮小JPEGだけが追加デコーダーを使う。Cの mp_decode はlibjpeg-turboのlibjpeg APIで原寸または縦横1/2のIDCTを選び、RGBを1行ずつ読み出して面積平均で最終RGBAに変換する。元画像全体のRGBA配列は作らない。PNG生成と表示のための復号は残る。

## 実測対象と限界

Linux x86_64、Node 24.24.0、システムlibjpeg-turbo 2.1.5、@napi-rs/canvas 0.1.100、sharp 0.35.6。Phase 5.1の既存Miruplex WASMと今回コンパイルしたTypeScriptを使用。入力は tests/phase41.py の合成PPTX 2,445,974 B限定。WASMの読み込みとファイルオープンは計測外。各プロセスで4ページを10周し最初の2周を除いた。方式ごとに4プロセス、各場面32標本。表示は1060×596。中央値とp95は昇順で分位点を切り上げた値。

- run.mjs は dist/probe.worker.js をNode内で動かし、ファイル読み込みとメッセージ受け渡しを同一スレッドで代替。実際のPPTXからMiruplexがSVGとJPEGを抽出し、dist/images.js の planImages と prepare を使用する。入力ハッシュを限定し、既知の元寸法と配置幅で計画する。
- Canvas比較ではSkia経由で復号・縮小する。追加経路では同じC実装をNode-APIで呼ぶ。両方ともPNGを生成して合成資料専用のSVGに埋め込み、sharpでRGBA描画完了までを測った。画像を除く対照との差を確認し、同一方式内の描画ハッシュ一致も確認した。
- 実ブラウザの createImageBitmap、Worker間転送、DOM検証・交換、Blob URL、画面描画の待機は含まない。従来のChromium実測との直接比較はできない。ネイティブのSIMD有無、縮小フィルター、コピー量も異なり、JPEGライブラリ単独の因果効果ではない。

| 方式 | JPEG 12枚 p50 / p95 ms | 4K p50 / p95 ms | ピークRSS中央値 MiB |
|---|---:|---:|---:|
| Canvas | 194.56 / 208.51 | 307.82 / 413.56 | 281.39 |
| turbo 原寸 | 203.09 / 248.84 | 325.44 / 382.70 | 218.16 |
| turbo 1/2 | 187.84 / 207.46 | 278.90 / 307.41 | 220.23 |

RSSは各プロセスの /proc/self/status のVmHWM。両画像を含む巡回全体の値で、ネイティブの出力バッファ等も含む。初回の親プロセス由来の高水位が疑われた計測は除外。画像予約は従来の保守的な見積もりを残し、turboでは別に8 MiBを予約して画像予算にも計上。ネイティブのmalloc自体に8 MiBの強制境界はない。ブラウザ試験では別モジュールの線形メモリを8 MiB固定にする。

[集計](../../evidence/turbo/results.txt) のparseは計画まで、decodeTimeは復号・縮小区間の合計、readyはPNG準備まで、frameはオフスクリーン描画完了まで。keptとplannedは画像分のみで別途予約した8 MiBを含まない。[生データ](../../evidence/turbo/samples.json.gz) と [試験記録](../../evidence/turbo/checks.txt) を参照。

## 再現方法

リポジトリ直下で通常ビルド後に実行する。Linux、libjpeg62-turbo-dev、Node-APIヘッダー、上記のNodeパッケージ、PythonのCI依存が必要。今回の環境ではシステム共有ライブラリと同版の公式ヘッダー、Node v22.14.0の公開Node-APIヘッダーを一時的にtarget/turbo/includeへ置いて使用した。

```sh
bash experiments/turbo/native.sh
python experiments/turbo/bench.py
```

手動のMiruplex CIでturboを選ぶと、固定したlibjpeg-turboのソースをEmscriptenでビルドする。browser.py が一時的なプレビューにのみcodecを配置し、同じ画面の標準・原寸・1/2を順逆で実行する。URL数、実際の復号呼び出し数、同一方式の初周画面一致、文字ページ一致を検査し、PNGとbrowser.jsonを保存する。ブラウザ試験は今回未実施。WASMビルドではネイティブ向けSIMDを無効化する。

## 採用判断

CT-47・48の細線や縞の問題は未解決。出力寸法を保っても原寸経由と画素差が出る。縮小経路は既定にしない。入力は合成資料の2組の寸法、ベースラインJPEG、最大2 MiBのみを想定し、未対応入力はエラーにする。試験用C処理は同期実行で途中中断不可。失敗時に旧経路へ黙って切り替えない。一般の文書への導入には安全性監査、色管理、回転、品質、取消遅延、実ブラウザのメモリと表示時間の確認が必要。

## Bitmap直接表示の組み合わせ試験

手動CIのturboまたは比較用ブランチのPRで、3復号方式 × PNG経由・Bitmap直接表示の6条件を順方向と逆方向に測定。各ブロックは10回開き、4ページを20周する。初周の各ページを撮影し、同一復号方式での表示経路間の差はRGB単位で判定する。差があれば全条件を集計した後に不合格とする。Bitmap側はテンプレート検証後に合成資料専用の表示面を追加する。通常の入力許可リストは変更しない。
