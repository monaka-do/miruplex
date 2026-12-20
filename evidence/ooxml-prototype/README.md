# 共通 OOXML 読取試作の検証記録

資料ブランチ e599fc9 に設計 v0.2 と H01 の変更を重ねたローカル試作。製品表示の切替・配信は行わない。Rust の test または ooxml-prototype 機能を有効にしたときだけ src/ooxml を組み込む。

## 判定方法

段階別の作業定義と提出履歴は history.json に収録。tools/work.py の assign → submit → 別担当の確認 → approve または changes で進行する。ローカルのハーネス履歴は本人認証やリリース承認ではない。Word は独立した従来試作、Excel は合成入力と既存 Rust OPC、PPTX は従来のブラウザ経路を維持した回帰検査で、試作本体の意味検査と区別する。

- 基本の再現は依存関係を準備して python3 tools/verify.py rust build word excel pptx_browser work spec を実行する。ブラウザ試験にはループバックの HTTP 待ち受けが必要。初回の core-checks はこの権限がなく停止し、許可環境で再実行した。
- tools/prototype_checks.py は試作機能を有効にして対象のテスト群を実行し、ゼロ件、段階の欠落、無視、件数不一致を拒否する。WASM 向けは型検査。各段階の件数は累積であり、合計して網羅率とはしない。

## C01　部品解決

pptx_coverage が実装し、word_coverage が承認。Word・Excel・PPTX の主部品を MIME、ルート名と名前空間で照合。Strict と Transitional それぞれで主部品を試験した。PPTX 代表例では参照の局所性、別文書のハンドル拒否、外部参照の破棄、循環と別経路の共有を確認。C02 に進行。区分はルートの名前空間で判定する。既存 OPC が関係 URI を正規化するため、関係 URI の区分混在に対する規格適合性は未判定。セッションを超えて部品ハンドルを再利用しない。

## C02　互換処理

word_coverage の実装を drawing_coverage が承認。URI と局所名で照合し、Requires 全条件・最初の一致・代替を検査。未選択枝の文字列と画像関係 ID を通知しないことを確認。実画像を読み込まないこと自体は読み手の統合試験が必要。制限付き DOM 上で処理し、ProcessContent のワイルドカードと保存用の拡張指示は対象外。通知は最後まで成功するまで仮のデータ。C03 に進行。

## C03　型と出現条件

root が実装し chart_coverage が承認。ECMA-376 第5版 wml.xsd の CT_Document・CT_Body・CT_P・CT_R・ブロック/インラインの構造化文書タグ、sml.xsd の CT_Workbook・CT_Sheets・CT_Sheet、pml.xsd の CT_Presentation・CT_SlideIdList・CT_SlideIdListEntry と dml-main.xsd の CT_PositiveSize2D を参照。主部品の限定的な宣言を手で記述し、両区分で順序・必須項目・出現回数・値域・未収録の判別を対照した。C04 に進行。

- DOM 版は MCE の選択後に判定し、逐次版は UTF-8 平文をトークン単位で読む。共通範囲で宣言型・深さ・位置・エラー区分を比較する。逐次版はルートだけで名前空間を宣言する入力に限定し、実体参照や途中の再宣言などを未対応として扱う。
- 両経路とも XML 部品全体をメモリに保持する。構造を判定する段階で、全文書の妥当性や表示の一致を保証しない。特に規則の自動生成、拡張辞書の完全性、巨大シートの読取は今後の課題。

## C04　分割展開と取消

pptx_coverage が実装し、cloudflare_research が承認。Stored と Deflate の処理を入出力それぞれ最大 16 KiB に分割。CRC・長さ、512 MiB の累積境界、旧世代での公開拒否、予約の一回返却を試験した。8 MiB のうち 3 MiB で中断し、最初から再読した累積は 11 MiB。3形式の限定統合へ進行。

予約は読み出し中の候補領域に対するもの。公開後のメモリ、XML 処理中の中断、Worker の実機挙動は未検証。最大 32,768 件の ZIP 索引を同期走査する時間を含めて停止遅延を測る必要がある。

## 試験の有効性

試験用スクリプトを一時コピーで実行するには、依存を取得した状態で python3 evidence/ooxml-prototype/probe.py を実行する。関係種別の照合省略、Choice の後勝ち、スライド ID の下限を 255 に変更、旧世代の許可の4種類を一つずつ導入し、想定した試験の失敗を確認する。関係種別は単体と統合の両方で検出を要求。記録は probe.log に保存。

## 統合試験と次段階

root が試験専用の読み手を作成し、word_coverage が承認した。Strict と Transitional の各3形式で主部品の構造を確認。Word は選択された構造化文書タグ内の段落だけを集計した。Excel と PPTX は未選択枝の解決不能な ID を除外し、選択したシートとスライドの参照種別、分割展開後のルートを確認した。参照先はルート照合用の合成 XML であり、完全なシートやスライドではない。

試作20件（C01～C03 各4、C04 6、統合2）と手動キューの自動選定による35コマンド・ブラウザ1件の検証を通過。ハーネス改善は root が担当し cloudflare_research が独立確認した。統合試験も必須群に追加済み。作業定義は tasks.yaml に退避した。

判定は ECMA-376 第5版に基づく限定試作について形式別の検証に進行可。ISO 原本との差異の確定、全 XSD からの生成、表示・性能評価は残る。二重 DOM 走査を単一の構造通知にまとめ、Word の関連部品と参照先の内容を検証する。次は W01 の入れ子の入力欄、X01 の疎なセルと結合、P01 のグラフ参照と代替画像を個別に試す。現行の読取経路は維持する。

## 使い方と版

設計は docs/OOXML-ENGINE-DESIGN.md。基点 e599fc9 のクリーンな作業ツリーで ZIP 中の Miruplex-OOXML-prototype.patch に git apply --check を実行し、確認のうえ適用する。パッチは未コミットの設計 v0.2、H01 と本試作を含む。ZIP 内の src/ooxml は閲覧用の抜粋。単独の配布ライブラリではない。

```sh
python3 tools/prototype_checks.py
python3 tools/verify.py rust build word excel pptx_browser work spec
```

合成入力は Rust テスト内で生成する。個人資料、認証情報、ISO 原本を配布物に含めない。各段階の変更後に内容が変わったファイルは snapshots に承認時の SHA-256 に一致する控えを保存している。承認の根拠が揃った段階だけを完了とする。
