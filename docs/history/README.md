# 過去の設計と検証記録

各文書の手順、制限、測定値は記録当時のものです。現在の開発手順は[リポジトリの README](../../README.md)、採用済みの要件は[要求仕様](../../spec/requirements.yaml)、現在の検証状況は[反例台帳](../../tracking/cases.yaml)で確認してください。

| 時期 | 資料 |
|---|---|
| 旧仕様 | [v0.5 の引き継ぎ仕様](reference/pptx_svg_preview_handoff_v0_5.yaml)、[旧 Lean モデル](reference/lean/)、[RC2 の個別実験](rc2/README.md) |
| 初期配布 | [v0.8 の配布・ZIP 返却手順](initial-handoff.md)、[初回依頼](START_HERE.md)、[ビルドログ](build.txt) |
| Phase 2 | [当時の提案](proposals/phase2-gaps.md)、[CT-33・34 の旧動作を再現する Lean コード](proposals/Phase2Gaps.lean)。採用後のモデルは [Protocol.lean](../../formal/Protocol.lean) |
| Phase 3 | [PPTX の構造解析](PHASE3.md) |
| Phase 4 | [合成資料での描画検証と画面](PHASE4.md) |
| Phase 5 | [管理予算と資源の寿命](PHASE5.md)、[適合性試験](PHASE5-FINAL.md)、[画像処理の性能測定](PHASE51.md) |

初期配布文書に登場するパスや依頼文は当時の配布物の記録です。現行の検証で参照するログや画像は [evidence/](../../evidence/README.md) にあります。
