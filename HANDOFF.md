# Miruplex 最小ビルド

基点は kikd/miruplex の 85aa0b309563b00c5d308e30837514c62a250fdc。Phase 0 のビルド経路を追加。仕様と反例の状態は変更していない。

- Rust と Cargo の設定、src/lib.rs で検査専用の関数を提供。
- npm と TypeScript の設定、web/、tools/package.mjs で静的ファイルを生成。ロックファイルは追跡し、生成物と依存ディレクトリは除外。
- README の手順と tests/build.test.mjs で起動確認。tests/build_browser.py は別途 Playwright Python と Chromium がある環境で npm run preview の起動中に実行する。必要に応じて CHROME_BIN で実行ファイルを指定する。
- evidence/build.txt に実測結果を記録。Lean は reference/lean に移動して Lean 4.19.0 で以下を実行した。

```sh
lean -DwarningAsError=true -o Preview.olean Preview.lean
```

旧モデルの再検査のみ。現行 v0.8 の証明、メモリ上限の保証、実文書処理は未着手。次は START_HERE.md に沿って formal/ で循環距離・採用不変性と CT-11 を扱う。検査専用関数は公開 API に含めない。
