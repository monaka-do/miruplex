# 性能計測と回帰テスト

perf-1 は [測定計画](spec/benchmark-plan.yaml) の一部を Linux CI で試す。計測対象は PERF-01、合成資料 T15。しきい値は見直し可能な試行値で、端末別の性能保証は行わない。

## 実行方法

Miruplex CI は PR ではマージ先の基点とマージ候補、main 更新では更新前と更新後を同じランナーでビルドする。手動実行は同じコミットを両側で測り、環境のばらつきを確認する。通常のテスト・VRT と独立したジョブで実行し、失敗時は公開を停止する。Actions の Summary に中央値・p95・変化率・判定を表示する。各試行と計測区間の記録は miruplex-performance の成果物内の perf/ に14日間保存する。

ローカルでは Rust ツールチェーンと WASM ターゲット、Node.js 22、Python 3.12 と CI 依存関係を用意する。以下は作業ブランチと origin/main を比較する例。Chromium がない環境では最後の --perf-browser を外すと WASM だけを実行できる。

```sh
python -m pip install -r .github/requirements-ci.txt
python -m playwright install chromium
git worktree add --detach ../miruplex-base origin/main
(cd ../miruplex-base && npm ci && npm run build)
npm ci
python tools/verify.py build perf --perf-base ../miruplex-base/dist --perf-browser
```

各実行で target/verify/<run>/perf/ を新規作成する。cases.json は資料構成、wasm.json は Node バージョン・入力とビルドの SHA-256・応答ハッシュ・計測値、browser.json は Chromium バージョン・シーン別時間・メモリ参考値・画面ハッシュを含む。失敗した測定を成功例の平均に混ぜない。試験には合成資料だけを使う。

## 対象と判定

- mixed は通常の文字、JPEG 12枚、文字150件、4K画像。charts は32系列×96点の折れ線と3D縦棒。各版に同じバイト列を渡す。
- Node はコンパイル済みの通常版を毎回新しいインスタンスで実行する。6対のウォームアップ後、AB と BA を交互に32対。copy は入力バッファ準備とコピー、open は文書オープン、各スライド名は inspect_slide、media は画像取り出し、json_decode はスライド応答のデコードと JSON 解析。total はこれらの合計で、インスタンス生成、ファイル取得、描画は含まない。
- Chromium は既存の Phase 4.1・5.1 の計測を一時コピーに適用する。1280×880、DPR 1、AB・BA・BA・AB の4対。各ブロックは文書再オープン5回とページ巡回7回。先頭のオープンと最初の巡回を除外。first はファイル選択イベントから、他は「次へ」の操作から SVG の DOM 反映まで。2 rAF は表示機会の目安。フォント・テキスト配置を含む SVG 準備、画像処理、Worker 往復などは区間が重なるため合算しない。
- WASM は中央値の増加が20%超かつ0.30ms超で32対中24対以上が遅いと失敗。Chromium は各ブロックの中央値で比較し、中央値の増加が35%超かつ4ms超で4対中3対以上が遅いと失敗。Chromium の一覧は全測定値、判定はブロック単位。p95 は参考値。個別の異常な遅延だけでは失敗にしない。
- WASM ファイルが10%超増加、または資料ごとの最大線形メモリ容量が20%超かつ256KiB超増加しても失敗。容量と実メモリ使用量は異なる。プロセス全体の RSS とブラウザのヒープは参考記録。結果画像の判定は VRT で行う。

## 計測専用 WASM

profile-stages を有効にしたバイナリは target/profile-stages/ に隔離する。配布用の通常版は追加インポートなし。計測版と通常版の JSON と画像を同じ順序でハッシュ化し、一致しない場合や必要な計測区間が欠ける場合は失敗する。

src/profile.rs の外部関数は区間名ごとの開始・終了を整数1個で知らせる。呼び出し先は tests/perf.mjs の同期コールバックのみ。ポインタや文書内容を渡さず、WASM に再入しない。Drop によって早期 return 時にも区間を閉じる。通常ビルドではマクロが空になる。

4回の予熱後、16回測定。ZIP 内の部品読み出し、XML 検証・解析、図形ツリー、文字、グラフ解析・レイアウト・描画、SVG 書き出し、JSON シリアライズの排他的な時間と回数を資料単位で記録する。子区間を親に二重計上しない。区間外処理と計測自体の負荷があるため、速度の合否は通常ビルドだけで判定する。

## CT-104 の確認記録

比較元 e6a56d7、候補 perf-1、Rust 1.85.1、Node 24.24.0、Linux。通常版の2組の計測結果に修正後の判定を適用し、どちらも合格。負荷試験は一時コピーの Deck::inspect 冒頭だけに次の行を追加し、候補の通常版と計測専用の両方を再ビルドして実行した。製品コードに遅延は入れない。

```rust
for n in 0..2_000_000 { std::hint::black_box(n); }
```

3D縦棒は中央値 0.960 → 1.302 ms。32対中29対で遅延し、各対に両方のしきい値を課すと18対しか該当せず旧判定が見逃した。修正後は同じ記録から3D縦棒・通常文字・画像12枚・4K画像の4件を検出した。負荷による実時間は機器に依存する。python tests/test_perf.py は CT-104 の分布を固定し、単発の遅延、絶対幅・相対幅、ブラウザの実行順、容量増加、欠測を含む5件に合格。長期の変動や各 OS の実機は未検証。

## CT-105 と Chromium の計測範囲

[初回の独立ジョブ](https://github.com/monaka-do/miruplex/actions/runs/50058411100) では Chromium 158.0.8127.88 の264件中22件で画面受信時刻と Worker 送信時刻の差が負になり、最小値は −0.1001 ms だった。別の時計の丸めが影響し得る。browser.json の transit は既存の符号付き参考値として保管し、時間の集計には使わない。perf-2 では、画面側でスライド要求を送る直前と受信直後に performance.now() を読み、差を roundtrip に記録する。Worker の計算・画像取り出し・通信を含む。負の所要時間は丸めず失敗とする。DOM反映の判定条件は変更しない。

[perf-2 の性能ジョブ](https://github.com/monaka-do/miruplex/actions/runs/50059244718/job/154325405668) で比較元 e6a56d7 と変更候補 12cd258 を測定し合格。全264件で往復時間を記録し、最小は0.9ms。従来の時計差が負の37件も含めて確認した。初回DOM反映の中央値は65.05 → 65.75ms、4K画像は100.55 → 99.40ms。同じ実行のVRTは操作欄の差分で失敗したため、性能ジョブの結果と区別する。
