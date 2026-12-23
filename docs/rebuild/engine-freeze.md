# D1　共通 OOXML エンジンの開発先

[作業指示の D1](../codex-tasks-2026-12-21.md) は決定済み。Word・Excel・PowerPoint の新規実装と修正は [src/rebuild](../../src/rebuild/) に集約する。形式別の合成試験に登場する D1 は Word の検体群を指す。

## 実装と検証の入口

| 対象 | 開発先 | 主な試験 |
|---|---|---|
| ZIP、部品、関係 | [package](../../src/rebuild/src/package.rs) と [office](../../src/rebuild/src/package/office.rs) | [パッケージ試験](../../src/rebuild/tests/package.rs) |
| XML、MCE、XSD | [xml](../../src/rebuild/src/xml.rs)、[mce](../../src/rebuild/src/mce.rs)、[structure](../../src/rebuild/src/structure.rs) | [クレート内の構造・互換性試験](../../src/rebuild/tests/) |
| 意味規則、継承、各形式の表示内容 | [meaning](../../src/rebuild/src/meaning.rs)、[各形式の投影](../../src/rebuild/src/package/office/) | [3形式の表示と出典](../../tests/rebuild/formats.py) |
| 配置、描画、ブラウザ | [layout](../../src/rebuild/src/layout.rs)、[drawing](../../src/rebuild/src/drawing.rs)、[web/rebuild](../../web/rebuild/) | [実画面の照合](../../tests/rebuild/format_screen.py) |

層ごとの契約は [layers.md](layers.md) を参照。合成入力で新エンジンを検証する。旧版の実装をコピーしたり、新エンジンの失敗時に旧版へ自動で回したりしない。旧版を呼ぶ既存の試験と、明示的に選択する従来プレビューは維持する。既定の配信経路、公開判定、実資料12件の保留は変更していない。

## 凍結の確認

`bfbc840` の `src/ooxml/` 配下21ファイルを固定した。V3 で本人の明示許可と独立レビューを経て scene.rs の試験用 title.pptx の参照先だけを変更した。新ツリーIDは `fbcb1bda80448245714e11d3f2733a9ef50b446b`。旧ツリーIDは `264fcc68a2a9f758d0069a4febf7fe8006f5d401`。[work.py](../../tools/work.py) はパスと内容の SHA-256 を照合するため、浅いチェックアウトでも実行できる。新規ファイル、削除、改名、内容変更、シンボリックリンク、代替の `src/ooxml.rs` を検出する。凍結対象の割り当てと提出を拒否し、作業中のファイルには書き込まない。

`python -B tools/verify.py work` と CI の `all` で [凍結試験](../../tools/test_work.py) を実行する。凍結の解除には利用者の明示的な決定が必要。差分が出た場合は `git status --short --untracked-files=all -- src/ooxml src/ooxml.rs` で原因を調べる。旧版の意味規則監査や試験は開発時の自動実行を停止し、main と main 宛て PR および明示指定時に実行する（H13）。

## 試験の期待値を引き継ぐ手順

旧版にしかない試験は機能を扱う時点で、入力条件、規格の根拠、期待結果を確認する。規格に基づく期待値と表示方針を区別し、独立した合成入力で新エンジンを検証する。旧版の出力に合わせて合格条件を緩めない。

今回、[旧統合試験の2項目](../../src/ooxml/trial.rs#L137) に対応する期待値を [selected_content](../../tests/rebuild/formats.py) に移した。新エンジンの通常入口 `office::read` だけを使い、Strict と Transitional の各5件を確認する。

- ISO/IEC 29500-3 の AlternateContent について、未対応の名前空間を要求する Choice を処理せず、Fallback だけを採用する。Word のフィールド保存結果、Excel のシート順と値、PowerPoint のスライド順と文言を照合する。
- ISO/IEC 29500-1 の Workbook と Presentation の関係、および Part 2 の部品間の関係について、選択したシート・スライドの関係型を画像に変えると読み込みを拒否し、ページを返さないことを確認する。

旧版の151試験すべてが移植済みという意味ではない。旧版で指摘された `tree()` の MCE 未適用、`numId=0` の扱い、同じ `abstractNum` の番号継続、General 書式の丸めは未解決の論点として残す。新エンジンでの再現と規格確認を経て個別に判定する。

## D1 の検証記録

- 変更前の合成作業では、凍結対象の割り当て・担当外の変更を拒否する試験が `ValueError not raised` で失敗した。凍結照合の関数も未実装だった。今回追加したのは開発方針の制約であり、文書処理の新規反例はない。
- 変更後は `python -B tools/test_work.py` で32件が合格。凍結前の差分、担当外の修正、直接の割り当て、追加・削除・リンクへの差し替えを一時作業領域で検査した。
- Rust 1.85.1 で `python -B tools/verify.py build design excel pptx_browser preview rebuild rust word work` を実行。`PASS checks=37 browser=2 png=13`。旧版の151試験、新エンジンのRust試験135件、D1 の10件が合格。新エンジンの生成物は [16 MiB 版の記録](../../tests/fixtures/file-limit/rebuild.json) と同じハッシュだった。旧版の意味規則監査で検証根拠があるのは183条件中95条件。新エンジンの準拠率には算入しない。
