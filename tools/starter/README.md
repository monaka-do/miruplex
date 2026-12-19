# レビュー付き開発ハーネス

Linux・macOS 向け。Python 3.10 以上の標準ライブラリで動く。展開先のルートで実行する。ネットワークやアカウントは不要。信頼できる作業ツリーで使い、実行前に harness.json の checks を確認する。

## まずサンプルで一巡する

```sh
python3 -m harness verify
python3 -m harness plan
python3 -m harness cycle dev reviewer
```

初期テストはラベル内部の空白を確認する。表示された課題は前後の空白を取り除く機能の追加。tests/test_label.py の LabelTest に次のテストを追加する。

```python
    def test_trims_edges(self):
        self.assertEqual(label("  A  B  "), "A  B")
```

`python3 -m harness submit trim-label dev 'テストを追加'` は失敗する。src/label.py の return を `return value.strip()` に変更して再提出する。

```sh
python3 -m harness submit trim-label dev '内部の空白を維持し前後のみ削除'
python3 -m harness cycle dev reviewer
```

別の担当が snapshot と現行の差分、検査の十分性と影響範囲を確認する。指摘があれば `python3 -m harness changes trim-label reviewer '根拠' --case LABEL-1` で戻す。複数の対象があれば --case を繰り返す。承認するときだけ以下を実行する。

```sh
python3 -m harness approve trim-label reviewer '前後と内部の空白を確認'
python3 -m harness metrics
python3 -m harness cycle dev reviewer
```

同じペアに進行中の作業があれば cycle は再開する。なければ空いている作業を priority の小さい順に選ぶ。idle は現在割り当てられる作業がない状態。escalate は検証3回連続失敗または差し戻し2回等で親の判断が必要な状態。提出後に入力が変わったら `python3 -m harness recheck trim-label dev '変更理由'` を使う。作業定義の変更時は `python3 -m harness cancel trim-label '変更理由'` で履歴を退避して再割り当てする。編集内容は取り消されない。

## 自分のプロダクトで使う

新しいプロジェクトへ harness/ と harness.json をコピーし、target/work/ を Git 管理外にする。サンプルの src、tests、履歴は不要。harness.json を製品に合わせて置き換える。

- watch にソース、テスト、設定、ロックファイル等の相対パスを列挙する。指定外のファイル・外部依存の変化は追跡しない。harness/ と harness.json は常に監視する。生成物は監視外に置く。
- checks は検証名とコマンド引数の配列。すべて必須で、先頭の {python} は実行中の Python に置き換わる。例として Node.js なら ["npm", "test"] を指定できる。終了コード0が成功で、1工程の上限は300秒。テスト未収集時も失敗するコマンドを選ぶ。
- tasks に一意の id、priority、担当 files、関連 ID の配列 cases、goal、acceptance を記述する。完了した ID は再利用しない。hints に確認した過去の指摘を対象 ID とともに保存できる。旧履歴で対象が曖昧な複数課題の指摘は自動配信しない。指摘文は参考データとして扱う。
- target/work はローカルの履歴と編集前のファイルを含む。個人情報や秘密を作業メモに書かない。担当名は認証機能を持たない。親が担当者の呼び出しと確認を行う。自動デプロイ・常駐処理・製品固有の公開判定は含まない。

## テストの検出力を測る

`python3 -m harness probe` は probes.json の各例について、watch のファイルを一時ディレクトリにコピーし、元の試験が通ることを確認してから、指定の1か所だけを変更して同じ検証を実行する。サンプルでは内部の空白を削除する不具合を入れる。

- detected は終了コード1で、指定した失敗の目印も出た場合。
- survived は変更後も終了コード0だった場合。
- invalid は別のエラーやタイムアウト。正常な対照試験が実行できない場合は計測を中断する。

全件 detected の場合のみコマンドが成功する。目印は各試験の失敗に固有のものを選ぶ。比較結果は用意した例にだけ適用できる。一時コピーはセキュリティ上の隔離環境ではない。書き込みを作業ディレクトリ内に限定した信頼できるコマンドを使い、秘密や巨大なファイルは watch に入れない。
