# Miruplex

Miruplex はブラウザ上で PowerPoint（.pptx）を開き、スライドを静的な SVG として表示するプレビューエンジンです。Rust と WebAssembly でファイルを解析し、TypeScript でページ移動や画像の表示を制御します。

**[デモを開く](https://miruplex.kikd.dev/)**　サンプル資料で操作を試せます。「PPTXを選択」で手元のファイルに切り替え、左右の矢印やページ番号で移動できます。

現在は Alpha 版です。フォントやグラフの種類によっては PowerPoint と表示が異なります。アニメーションの再生には対応していません。[描画の検証記録](evidence/compat/README.md)と[既知の反例](counterexamples.md)を参照してください。

**開発を再開する方へ**　Word・Excel・PowerPoint の共通エンジンは [D1](docs/rebuild/engine-freeze.md) に従い `src/rebuild/` で開発します。[引き継ぎ](HANDOFF.md)で環境を準備し、`python tools/verify.py rebuild` で検証してください。以下の標準プレビューの起動手順は既存の配信経路を確認するためのものです。

## ローカルで動かす

Node.js 22、npm、rustup、Python 3.12 を用意します。リポジトリ直下で実行すると、[固定した Rust と WASM ターゲット](rust-toolchain.toml) を rustup が取得します。

```sh
npm ci
npm run build
npm test
npm run preview
```

[ローカルのプレビュー画面](http://127.0.0.1:4173/) を開き、「PPTXを開く」でファイルを選択します。`dist/` は静的 HTTP サーバーで配信できます。サンプル資料付きの公開サイトを作る手順は[デモの運用](demo/README.md)にあります。

画面には「プレビュー」「近似表示」「部分表示」のいずれかを表示します。影や3Dなどを近似した場合や、要素を代替・省略した場合は「解析情報」で理由と対象を確認できます。近似と代替のIDは理由ごとに最大16件です。破損や処理上限超過などで表示に失敗すると直前のページが残ります。「プレビュー」でも原本と完全に一致するとは限りません。[検証例と対応範囲](evidence/quality/README.md)

## コードと資料

| 目的 | 参照先 |
|---|---|
| PPTX の読み込みと SVG 生成 | [Rust・WASM](src/)、[描画処理](src/pptx/render/) |
| 画面表示・Worker・メモリ管理 | [TypeScript](web/)、[デモ](demo/) |
| 仕様と採用判断 | [要求仕様](spec/requirements.yaml)、[設計判断](decisions.md)、[v0.8 の対策](controls-08.md) |
| 回帰試験と性能比較 | [テスト](tests/)、[画像差分](visual/README.md)、[性能計測](PERFORMANCE.md) |
| 形式検証 | [全開発共通の適用判断と設計完了条件](docs/agent-workflow.md#形式検証の適用判断と設計完了条件)、[Lean](formal/README.md)、[TLA+](formal/tla/README.md)、必要に応じてAlloy |
| 反例と検証結果 | [台帳の使い方](tracking/README.md)、[反例台帳](tracking/cases.yaml)、[証跡一覧](evidence/README.md) |
| 開発の経緯 | [現在の引き継ぎ](HANDOFF.md)、[2026年の作業記録](docs/history/handoff-2026.md)、[過去の設計・フェーズ別報告](docs/history/README.md) |

## 検証する

[描画の調査・開発手順](docs/agent-workflow.md) に課題別の実装箇所、対象試験、同じ Chromium で PPTX の変更前後を原本 PDF と比較する方法をまとめています。

Linux で上記のセットアップを済ませ、Python の仮想環境を有効にして実行します。CI では日本語表示用に `fonts-noto-cjk` も導入しています。

```sh
rustup component add rustfmt clippy
python -m pip install -r .github/requirements-ci.txt
python -m playwright install --with-deps chromium
python tools/verify.py all
```

変更中は `python tools/verify.py spec` や `python tools/verify.py rebuild` で対象を絞れます。旧版・PPTX v0.8 の試験を含める場合は `python tools/verify.py --legacy all`、画像比較にはさらに `visual` を指定します。画像差分の基準は [visual/baseline/](visual/baseline/) にあります。描画を変えない修正では基準画像を維持します。

[Miruplex CI](https://github.com/monaka-do/miruplex/actions/workflows/ci.yml) は `main` と `feature/ooxml-engine` の各ブランチへの push、各ブランチをマージ先とする PR、手動実行で動作します。

開発時は新エンジンと共通の検査を実行します。旧版と PPTX v0.8 の検査・証明・配信用ビルドは main と main 宛て PR で追加します。

| ジョブ | 検証内容 |
|---|---|
| Build and test preview | Clippy、仕様・反例台帳、Rust、WASM、Node.js、Chromium、スクリーンショット保存（画像差分は一時停止中、CT-103） |
| WASM and Chromium performance | main と main 宛て PR のみ。同じランナーでの変更前後の性能比較、メモリ容量、処理別の計測 |
| Lean proofs and axiom audit | 定理の検査と使用公理の監査 |
| TLA+ preview lifecycle | 有限モデルの不変条件、後処理、規則を外した場合の違反検出 |

結果は Actions の Summary と Artifacts で確認できます。PR と `feature/ooxml-engine` では検証のみを行います。`main` への push または `main` での手動実行で4ジョブが成功すると、検証済みのデモを Cloudflare Pages に配信します。

## 変更と引き継ぎ

[開発規則](AGENTS.md) に従い、変更内容、検証コマンドと結果、未確認の範囲を PR に記録します。新たな反例は ID を付け、[反例一覧](counterexamples.md) と[台帳](tracking/cases.yaml)を更新します。

[HANDOFF.md](HANDOFF.md) には現在の状態だけを書きます。引き継ぐときは古い節を書き換え、残す価値のある記録は [docs/history/](docs/history/) に追記します。移した記録の相対リンクも確認します。分量の目安は 10 KB 程度です。実績に基づかない仮の値なので、運用しながら見直します。

手元の入力資料や比較出力には `upload/`、`review/`、`result/`、`deliver/` を使えます。これらは Git の追跡対象外です。公開する試験には合成資料を使い、秘密情報、利用者の資料、依存物、ビルド出力を含めないでください。
