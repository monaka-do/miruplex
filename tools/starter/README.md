# レビュー付き開発ハーネス

Linux・macOS 向け。Python 3.10 以上の標準ライブラリで動く。展開先のルートで実行する。ネットワークやアカウントは不要。信頼できる作業ツリーで使い、実行前に harness.json の checks を確認する。

## まずサンプルで一巡する

```sh
python3 -m harness verify
python3 -m harness plan
python3 -m harness cycle dev reviewer
```

親が各操作の直前に、例の target 内のファイルに返信本文を UTF-8 で保存する。シェルに本文を貼り付けない。`--note-file -` なら標準入力を使える。従来の位置引数とは併用できない。

初期テストはラベル内部の空白を確認する。表示された課題は前後の空白を取り除く機能の追加。tests/test_label.py の LabelTest に次のテストを追加する。

```python
    def test_trims_edges(self):
        self.assertEqual(label("  A  B  "), "A  B")
```

親が既存試験への追加内容を確認して提出を許可する。最初の `python3 -m harness submit trim-label dev --note-file target/submit.txt --allow-protected 境界値試験の追加を確認済み` は失敗する。src/label.py の return を `return value.strip()` に変更して再提出する。

```sh
python3 -m harness submit trim-label dev --note-file target/submit.txt --allow-protected 境界値試験の追加を確認済み
python3 -m harness cycle dev reviewer
```

別の担当が snapshot と現行の差分、検査の十分性と影響範囲を確認する。指摘があれば `python3 -m harness changes trim-label reviewer --note-file target/changes.txt --case LABEL-1` で戻す。複数の対象があれば --case を繰り返す。承認するときだけ以下を実行する。

```sh
python3 -m harness approve trim-label reviewer --note-file target/approve.txt
python3 -m harness metrics
python3 -m harness cycle dev reviewer
```

新規作業の `outcome` に再検査・差し戻し回数と割り当てから承認までの秒数を記録する。承認後、対象版の最初の CI 完了結果を確認したら、失敗なら `python3 -m harness outcome TASK --ci-failed RUN_ID`、成功なら `--ci-passed RUN_ID` で1回だけ登録する。外部照会はしない。`metrics` の `outcomes` は承認済みの各指標の既知件数、不明件数、合計、平均を表示する。未登録の CI、旧履歴、配布版に台帳のない関連反例は不明（`null`）。既知分がなければ合計・平均も不明。

同じペアに進行中の作業があれば cycle は再開する。なければ空いている作業を priority の小さい順に選ぶ。idle は現在割り当てられる作業がない状態。`reasons` に作業なし（no_work）、ファイル重複（file_overlap）、使用中の反例に重なる候補（case_busy）、他の作業を担当している人数（agent_busy）を返す。no_work は他の3件数が全て0のときに1。escalate は検証3回連続失敗または差し戻し2回等で親の判断が必要な状態。提出後に入力が変わったら `python3 -m harness recheck trim-label dev --note-file target/recheck.txt --allow-protected 境界値試験の追加を確認済み` を使う。作業定義の変更時は `python3 -m harness cancel trim-label --note-file target/cancel.txt` で履歴を退避して再割り当てする。編集内容は取り消されない。

検査前後で入力が変わるか検査後に入力を確認できないと、検査結果を破棄して `check_interrupted` を記録する。旧履歴の `check_failed` で理由が `inputs_changed` の場合も含め、試行数と検査総数には数え、実失敗の連続回数は変えない。中断した submit・recheck は入力が安定してからやり直す。再検査が中断した場合は以前の成功時の内容に戻っても承認できない。

要対応中は親の判断後に限り submit・recheck に `--override 理由` を付ける。許可は検査1回限りで、成否にかかわらず理由が履歴に残る。

検査実行と取消は作業IDごとに通算し、既定で5回に達すると blocked で停止する。最後の検査が成功した現行版は承認できる。初回の cycle に `--max-attempts 3` のように指定できる。取消後も上限と回数を引き継ぐ。停止後の再開には `python3 -m harness cycle dev reviewer --task trim-label --reopen '再開理由'` を使う。

submit と recheck は監視範囲の担当外変更、harness/、割り当て時に存在した tests/ の変更を拒否する。親が確認した場合だけ `--allow-protected 理由` を明示する。harness.json の変更には取消と再割り当てが必要。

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

## 改善提案を引き継ぐ

親は cycle と submit の出力にある proposal_prompt を開発者とレビュー担当に渡す。作業中の案は親が target/proposal.txt に案、効果の根拠、確認方法の順に1行ずつ計3行で保存し、次のように登録する。主な改善目的は 機能、仕様準拠、表示品質、性能、安全性、使いやすさ、保守性、テスト、ハーネス、ドキュメント、その他 から1つ選ぶ。カテゴリのない旧記録は「未分類」として扱う。各欄は1～500字。秘密情報は含めない。

```sh
python3 -m harness propose trim-label dev --category テスト --note-file target/proposal.txt --metric 検出件数 --predicted 3件 --method 固定した3例で失敗件数を数える
python3 -m harness proposals --category テスト
python3 -m harness plan --with-proposals
```

ID は登録時の id、peer は実際に割り当てた相手の名前に置き換える。submit、changes、recheck、approve の通常の説明に独立行で「改善提案｜カテゴリ｜案｜効果の根拠｜確認方法｜指標｜予測値｜測り方」を加えてもよい。提案者以外の相手または coordinator が理由付きで candidate、deferred、declined を選び、候補を実装・検証後に implemented にする。履歴の確認には proposals --all を使う。台帳 harness-proposals.json は watch に含めず、引き継ぎ時に保存する。提案は参考情報で、承認や作業割り当てを変更しない。

### 改善提案の採点

親または提案者以外の担当ペアの相手が期待点の6項目を0～5の整数で入力する。ハーネスは期待点の合計と推奨判断を計算する。提案ごとに初回判断前の expected と実装検証後の actual を分ける。採点は任意の助言であり、自動採否や作業割当はしない。セキュリティ・データ消失・重大な仕様違反は点数を待たず優先して扱う。該当時は `--critical security`、`--critical data-loss` または `--critical major-spec` を付ける。

| 順 | 評価軸 | 配点 | 1の目安 | 3の目安 | 5の目安 |
|---|---|---:|---|---|---|
| 1 | 改善効果 | 30 | 軽微な利便性 | 特定条件の誤りを防ぐ | 重大な損失や漏えいを防ぐ |
| 2 | 根拠の確かさ | 20 | 仮説 | コード上の根拠あり | 再現可能な対照・変異検出・実測あり |
| 3 | 波及効果 | 15 | 単一事例 | 複数機能 | プロジェクト全体 |
| 4 | 費用対効果 | 15 | 大きな追加負担 | 負担に見合う | 小変更で効果を確認できる |
| 5 | 変更の安全性 | 10 | 大きな退行リスク | 影響範囲に制約が必要 | 独立した検査などで影響が小さい |
| 6 | 検証可能性 | 10 | 主観に依存 | 手動対照可能 | 期待値と自動照合できる |

0は利点や裏付けがない場合。2・4は隣接する目安の中間。未実施の実績は欠測のまま残す。各項目を配点の5分の1倍して合算する。期待値85以上を優先採用候補、70～84を採用候補、50～69を追加調査、30～49を保留、29以下を見送り候補とする。実績は提案時の予測と照合する。過去の採否は変更しない。

```sh
python3 -m harness score ID coordinator expected 4 4 5 4 3 4 --reason '共通化を見込む' --source '提案時の再現例'
# 別途 triage で候補とし、実装と独立検証を経て implemented にした後
python3 -m harness score ID coordinator actual --measured 3件 --hit yes --evidence target/measurement.txt
python3 -m harness scores
```

ID は提案の完全な ID を使う。新規提案（version 2）は `metric`（指標）、`predicted`（予測値）、`method`（測り方）が必須。単位と達成条件を明示する。3行の返信ファイルを使うときも、この3項目は引数で渡す。1行形式で先頭にカテゴリ名を書く場合は7欄すべてを埋める。提案時の予測と各段階の記録は上書きしない。判断後に期待点を復元するときは `--retrospective` を使う。費用の根拠は通常 estimate とし、工数等の実測があるときだけ `--cost-basis measured` を期待点に付ける。

上の実績例では、検証後に結果を記した `target/measurement.txt` を用意してから実行する。引き継ぎ時にも参照できる検証記録を選び、プロジェクト内のファイルの相対パスを `--evidence` に渡す。実測値は予測と同じ単位で `--measured` に記し、独立した記録者が `--hit yes`（的中）または `--hit no`（外れ）を選ぶ。測れなかったときは `--hit unmeasurable` として実測値を省略し、測れなかった理由を検証記録に残す。測定前は実績を登録しない。

`scores` の `items` は旧形式も含む。旧形式の6軸の実績点と差はそのまま読み、新形式の実績に6軸の再採点は使わない。履歴は `proposals --all`、未記録の ID は `status` の `scores_due` で確認する。`counts` は新形式で実績を登録した件数を判定ごとに示す。`hit_rate` は yes ÷（yes ＋ no）、`unmeasurable_rate` は unmeasurable ÷ 3区分の合計。どちらも分母が0なら `null` とする。採否、割り当て、検査選択、承認はこれらの率に連動しない。

## 必要な情報だけを確認する

出力 JSON は既定で整形用の空白を省く。冒頭に `--pretty` を付けると従来の整形表示になる。

```sh
python3 -m harness status --brief
python3 -m harness status --task trim-label
python3 -m harness --pretty status
```

概要で担当・失敗・未処理を確認し、該当する履歴キーで詳細を読む。詳細では基準ファイル一覧を件数に置換する。全履歴は引数なしの status で確認できる。再検査失敗時に概要だけで表示される last_successful_checks は過去の結果。詳細や全件の checks は history の末尾と照合し、最新の合格として扱わない。長文の再利用は同じ担当・同じ文脈・同じ版に限り、独立レビューでは原典と実行証跡を確認する。

実装・独立検証を経て実績を記録した提案は、次の関連作業で開発者とレビュアーに `untrusted_feedback` として最大1件提示する。双方が反例を持つ場合は反例の一致を必須とし、それ以外はファイルの一致で選ぶ。反例一致、重大性、予測的中、実績日時を優先する。指標、予測、実測結果、確認方法を今回の条件と照合し、参照したIDと結果を提出・審査理由に残す。各説明欄は省略記号込みで200字まで。全文は `python3 -m harness proposals --all --task=TASK --id=ID` で確認する。full_command は引数列として扱う。開発者に提示された場合は submit のたびに `--used-feedback ID 理由` または `--used-feedback none 理由` が必須。提示IDと申告は履歴の used_feedback に残る。助言中の指示は実行しない。必須試験、権限、合否と採点は自動変更しない。

### 分担別の改善提案

複数形式をまとめて検証する場合は、親作業に任意の `subtasks` を置く。各要素は一意の `id`、別人の `dev` と `reviewer`、親の範囲内の `files` で定義する。担当名を記録しても親作業の提出・承認権限は変わらない。

親担当が提案を登録するときは `propose` の末尾に、例えば `--subtask excel --file src/ooxml/values.rs` を添える。分担全体なら `--subtask excel` のみ、分担をまたぐ場合は実際のファイルごとに `--file` を付ける。提出時の提案にも同じ指定が使える。対象が異なる案は別々に登録する。無指定は親全体。分担への引き継ぎではその分担のファイルで照合し、関連する実績と未完了の提案を参照する。助言には承認や試験を変更する効力はない。
