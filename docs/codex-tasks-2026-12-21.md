# 作業指示：エンジンとハーネスのレビュー指摘への対応

2026-12-21 のレビュー（対象 `feature/ooxml-engine`、コミット `1f781a2`）で見つかった問題を直す。指摘には「確認済み」と「推測」が混ざっている。どのタスクも、まず失敗する試験で問題を再現してから直す。

## 守ること

- [AGENTS.md](../AGENTS.md) の開発規則に従う。Safe Rust、合成資料だけを使う、外部通信の禁止、日本語での報告。
- 1タスクを1コミットにする。複数のタスクを1つのコミットに混ぜない。
- 直す前に、失敗する試験を追加する。修正前の失敗と修正後の成功を、どちらも報告に記録する。
- 再現できなかった指摘は直さない。再現の手順と結果を報告して、そのタスクを止める。
- 既存の試験の期待値を変えるのは、規格の条文で誤りを確かめた場合だけにする。変える場合は、条文の節番号を試験のコメントと報告に書く。期待値を緩めて試験を通すことはしない。
- 再現した問題は、[tracking/README.md](../tracking/README.md) の手順で反例として登録する（ID の採番、[tracking/cases.yaml](../tracking/cases.yaml)、[counterexamples.md](../counterexamples.md)）。
- 動作を変えたら、その動作を説明している文書（[docs/rebuild/layers.md](../docs/rebuild/layers.md)、[docs/rebuild/vertical.md](../docs/rebuild/vertical.md)、[docs/agent-workflow.md](../docs/agent-workflow.md) など）も同じコミットで直す。
- 「判断待ち」の節の項目には着手しない。

## 優先順

| 順 | ID | 対象 | 内容 | 確かさ |
|---|---|---|---|---|
| 1 | T1 | ハーネス・形式検証 | ハーネスの状態遷移を TLA+ でモデル化する | 方針決定済み |
| 2 | H1 | ハーネス | 取り消した作業が同じペアに再発行される | 確認済み |
| 3 | H2 | ハーネス | 検査そのものを書き換えても承認まで進める | コード上で確認、実演はしていない |
| 4 | H3 | ハーネス | 並行作業による入力変更を検査失敗として数える | 確認済み |
| 5 | A1 | src/rebuild・評価 | 社内資料に近い入力で、読み込みに失敗する理由を集計する | 方針決定済み |
| 6 | A2 | src/rebuild | Office が保存する形の入力を受け入れる（MCE の Ignorable と互換規則） | 方針決定済み |
| 7 | A3 | src/rebuild | JPEG と PNG の主な形式を受け入れる | 方針決定済み |
| 8 | E1 | src/rebuild | レイアウト側の hidden でスライドが表示抑止になる | コードで確認、規格の解釈は要確認 |
| 9 | E2 | src/rebuild | XSD では正しい入力を Invalid に分類する | 確認済み |
| 10 | H4 | ハーネス | needs_attention でも submit できる | 確認済み |
| 11 | H5 | ハーネス・文書 | 子エージェントの返信をシェル引数で渡している | 確認済み |
| 12 | E3 | src/rebuild | 製品経路が XSD 遷移表を通らない（まず調査だけ） | 確認済み |
| 13 | E4 | web/rebuild | keepNext の連鎖の高さが大きすぎる | 推測 |
| 14 | E5 | src/rebuild | Office 保存形の入力をどれだけ受理できるかを測る | 未検証 |
| 15 | E6 | src/rebuild・文書 | 細かい不揃いと文書の食い違い | 確認済み |
| 16 | H6 | ハーネス | idle の理由の内訳、台帳書き込みの整合 | 確認済み |
| 17 | V1 | evidence/・AGENTS.md | 撮り直せる生の出力を evidence/ に入れない | 方針決定済み |
| 18 | V2 | ハーネス | evidence/ の追加量と重複画像を提出時に止める | 方針決定済み |
| 19 | V3 | evidence/・試験 | 試験が読む基準データを evidence/ から移す | 方針決定済み |
| 20 | K1 | HANDOFF.md・文書 | HANDOFF.md を現在の状態だけにし、過去の記録を docs/history へ移す | 方針決定済み |
| 21 | F1 | ハーネス | 提案の実績を「予測と実測」で記録する | 方針決定済み |
| 22 | F2 | ハーネス | 採点者に頼らない結果の指標を作業ごとに記録する | 方針決定済み |
| 23 | F3 | ハーネス | 参考情報を使える形で渡し、使ったかどうかを記録する | 方針決定済み |
| 24 | F4 | ハーネス | 不具合を仕込んだ提出でレビューの検出率を測る | 方針決定済み |
| 25 | F5 | ハーネス | 提案の受付を絞り、見送りに理由を必須にする | 方針決定済み |

## ハーネス

### T1　ハーネスの状態遷移を TLA+ でモデル化する

**問題**　[formal/](../formal/README.md) の Lean と TLA+ は、PPTX v0.8 の制御（キャッシュ、予算、作業の寿命、表示の切り替え）だけを扱っている。`tools/work.py` と `tools/harness/core.py` の状態遷移には形式モデルがない。H1（取り消した作業の再発行の無限ループ）と H4（escalate が submit を止めない）は、「どの作業も最後には完了か blocked になる」という性質が成り立たない例で、モデル検査で見つかる種類の誤りである。

**対応**

1. `formal/tla/Harness.tla` を作る。H1〜H4 を直す**前**の動作を、次の範囲で抽象化する。
   - 作業2〜3件、担当ペア2組
   - ステージ（未割り当て、review、revise、done、cancelled。H1 の後は blocked も）
   - 取り消し時の archive への移動、作業ごとの試行回数
   - 検査の結果（成功、失敗、inputs_changed）とレビューの判定（approve、changes）。どちらも非決定的に選ぶ
   - needs_attention の判定（[tools/harness/memory.py](../tools/harness/memory.py) の `needs_attention`）
2. 次の性質を書く。
   - **安全性：** 1つのペアが同時に2つの作業を持たない。同じ作業が同時に2回割り当てられない。approve されるのは、現在の版で検査に成功した提出だけである。needs_attention の作業では override なしに submit できない（H4 の後）。
   - **活性：** 検査とレビューが継続するという弱い公平性の下で、どの作業も最後には done か blocked になる。
3. 設定を2つ用意する。
   - **修正前の設定：** 活性の違反を TLC が検出することを確かめる。H1 の再発行のループが反例の経路として出ることを期待する。
   - **修正後の設定：** H1・H4 の修正を反映し、違反なしに完走することを確かめる。
4. 比較用に規則を外した設定も作る。試行回数の上限を外した場合と、needs_attention での拒否を外した場合のそれぞれで、想定した違反を検出することを確かめる。既存の [formal/tla/README.md](../formal/tla/README.md) の「比較用に規則を外した場合」と同じやり方にする。
5. [tools/check_tla.py](../tools/check_tla.py) は今 Preview だけを前提にしているので、複数のモデルを扱えるように直す。違反の種類と TLC の終了コードを照合する。活性の違反の終了コードは、使っている TLC v1.8.0 で実際に確かめてから照合に使う。CI の TLA+ ジョブはこのスクリプトを呼んでいるので、ジョブの定義は必要な場合だけ直す。
6. formal/tla/README.md に、モデルの範囲、各アクションと core.py・work.py の関数の対応表、対象外の範囲を書く。対象外には少なくとも、コードとモデルの対応の証明、提案台帳、ファイル内容の差分の判定を含める。

**進め方**　H1 と H4 の修正より先に、1〜4 の「修正前の設定」までを作る。H1・H4 の完了条件には、修正後の設定が通ることを加える。

**完了条件**

- `python3 tools/check_tla.py` が、Preview の既存の検査とハーネスのモデルの両方を実行する。
- 修正前の設定で活性の違反が検出され、その経路が報告に要約されている。
- 規則を外した設定がそれぞれ想定どおりの違反を検出する。
- H1・H4 の完了後に、修正後の設定が違反なしで完走する。

### H1　取り消した作業が同じペアに再発行される

**問題**　[tools/harness/core.py:41-49](../tools/harness/core.py#L41-L49) の `cancel` は、作業を `archive/<uuid>` に移す。一方、[core.py:67](../tools/harness/core.py#L67) の `assign` と [tools/plan_work.py:48](../tools/plan_work.py#L48) は `task["id"] in state` だけで重複を判定する。そのため、取り消した自動作業が次の `cycle` で同じペアに渡る。escalate、cancel、再発行が繰り返される。[tools/test_work.py](../tools/test_work.py) の `test_cancel_and_reassign`（259行付近）は、この再割り当てを正しい動作として固定している。

**対応**

1. archive に移した分も含めて、作業ID（自動作業では反例ID）ごとに試行回数を数える。
2. 上限を超えた作業は `blocked` にして、plan と assign の対象から外す。上限は引数か設定で渡し、既定値はコードに定数として置く。
3. blocked を解除するのは、次のどちらかの場合だけにする。
   - 反例台帳の判定条件が変わった場合
   - 明示の `--reopen 理由` が付いた場合

**完了条件**

- 取り消し、cycle、取り消しを上限まで繰り返すと、作業が blocked になる試験がある。
- `--reopen` で再開できる試験がある。
- `test_cancel_and_reassign` を、上限未満の再割り当てだけを確かめる試験に分けている。
- `python tools/verify.py work` が通る。

### H2　検査そのものを書き換えても承認まで進める

**問題**　提出時の検査は、作業ツリー上の `tools/verify.py` をそのまま実行する（[tools/work.py:121-123](../tools/work.py#L121-L123)、[core.py:117-131](../tools/harness/core.py#L117-L131)）。担当外のファイルを変えても拒否されない。回帰試験はハッシュで固定してあるが、それ以外の試験や検証器を弱める変更は、レビュー担当が `changed` に気付くかどうかに頼っている。

**対応**

1. 次のパスを保護パスとして定義する。
   - `tools/verify.py`
   - `tools/check_policy.py`
   - `tools/harness/`
   - `tools/work.py`
   - 割り当て時点で存在した `tests/` 配下の試験
2. 保護パスか担当外のファイルに差分があれば、submit を拒否する。続行には `--allow-protected 理由` を必須にし、その理由を履歴に残す。
3. 検証器を、割り当て時点の固定コピーから実行する方式を検討する。実装が大きくなる場合は、方式案だけを報告して止める。

**完了条件**

- verify.py の SUITES を空にした提出が拒否される試験がある。
- 既存の試験の assert を消した提出が拒否される試験がある。
- `--allow-protected` を付けた場合だけ進み、その理由が履歴に残る試験がある。

### H3　並行作業による入力変更を検査失敗として数える

**問題**　入力の指紋は作業ツリー全体のハッシュになっている。検査中に別のペアがファイルを変えると、`reason="inputs_changed"` の `check_failed` が記録され（[core.py:126-129](../tools/harness/core.py#L126-L129)）、連続失敗3回の escalate に数えられる。[docs/HARNESS-EFFICIENCY.md](../docs/HARNESS-EFFICIENCY.md) が測った重複検証の一因と考えられる（推測）。

**対応**

1. `inputs_changed` を、失敗回数にも escalate の判定にも数えない。履歴には別の action（例：`check_interrupted`）として残す。
2. ペアごとに git worktree を分けて運用する手順を [docs/agent-workflow.md](../docs/agent-workflow.md) に案として書く。運用の変更そのものは「判断待ち」の D3 で決めるので、ここでは案を書くだけにする。

**完了条件**

- 検査中に入力が変わった場合を3回起こしても escalate しない試験がある。
- 本当の検査失敗3回では、従来どおり escalate する試験がある。

### H4　needs_attention でも submit できる

**問題**　escalate は助言にとどまる。差し戻し2回の判定は stage が revise のときしか働かない（[tools/harness/memory.py:59](../tools/harness/memory.py#L59)）。advance は needs_attention の状態でも submit を拒否しない（[core.py:98-131](../tools/harness/core.py#L98-L131)）。試行の総数にも上限がない。

**対応**

- needs_attention の状態では、`--override 理由` のない submit と recheck を拒否する。
- 反例ごとの総試行回数の上限は、H1 と同じ仕組みで扱う。

**完了条件**　override なしでは拒否され、override 付きでは進み、その理由が履歴に残る試験がある。

### H5　子エージェントの返信をシェル引数で渡している

**問題**　[docs/agent-workflow.md](../docs/agent-workflow.md) の手順3〜5は、`submit TASK dev1 '修正内容と根拠'` のように子の文章をシェルの引数に埋め込む。返信に `'` が入ると、親のシェルでコマンドとして実行される。同じ文書の「返信をシェルコードとして実行しない」という注意と矛盾する（[tools/work.py:174-178](../tools/work.py#L174-L178)）。

**対応**

- submit、changes、approve、recheck、cancel、propose に `--note-file PATH` を追加する。`-` を指定した場合は標準入力から読む。
- 文書の例を、すべて `--note-file` を使う形に書き換える。
- 既存の引数による指定は互換のために残す。

**完了条件**

- `'`、`$()`、改行を含む note を `--note-file` で渡すと、そのまま履歴に保存される試験がある。
- 文書のコマンド例に、引用符で囲んだ note が残っていない。

### H6　idle の理由の内訳、台帳書き込みの整合

**問題**

- 作業があってもファイルの重複や使用中の反例で割り当てられないとき、cycle は「no available」を返す（[core.py:64-67, 91](../tools/harness/core.py#L64-L91)）。片方の担当が別のペアで作業中だと、ValueError で終了する。
- `--finding` は cases.yaml、counterexamples.md、試験ファイルを書いてから、最後に state.json を保存する（[work.py:239-243](../tools/work.py#L239-L243)）。途中で強制終了すると、台帳と作業履歴が食い違う。

**対応**

1. 割り当てられない理由ごとの件数を返す。理由は「作業なし」「ファイルの重複」「反例が使用中」「担当が作業中」に分ける。
2. 書き込む前に、state に書き込みの予定を記録する。
3. 予定と台帳を照合する `work.py doctor` を追加する。修復は、`--fix` を付けたときだけ行う。

**完了条件**

- 理由の内訳を確かめる試験がある。
- 途中で中断した状態を作り、doctor が食い違いを報告する試験がある。

## 社内資料の受け入れ

2026-12-21 に、直近の目標を「社内の資料を手軽に見る」と決めた。成功の物差しは、社内の資料のうち何割を開けるか（読み込み成功率）とする。安全の原則（スクリプトを実行しない、外部と通信しない、端末内で処理する）は変えない。[docs/rebuild/release/README.md](rebuild/release/README.md) の「読み込み成功率 → 要素表示率 → 描画忠実度」の順番に沿い、最初の段を進める。

### A1　社内資料に近い入力で、読み込みに失敗する理由を集計する

**問題**　今の判断材料は、合成した初版10件（[docs/rebuild/release/rich.md](rebuild/release/rich.md)）だけである。Office が実際に保存するファイルで、どの理由で何件が拒否されるかが分からない。

**対応**

1. 入力は次の2つとする。実資料は使わない。実資料12件の検証は保留中で、解除するかどうかは D7 で決める。
   - `tests/fixtures/office-testset/` の12件（docx・xlsx・pptx 各4件。Office が保存する形の要素を含む合成資料）。このディレクトリはユーザーが追加する。無い場合は、既存の合成資料だけで集計し、その旨を報告する。
   - リポジトリにある既存の合成資料
2. 新エンジンの読み込み（`office::read` の経路）にかけ、文書ごとに次の3つを記録する。
   - 段階（package、XML、MCE、構造、意味など）
   - 安定した理由
   - 対象の部品
3. 理由ごとの件数を集計し、件数の多い順に並べる。
4. 集計を出すスクリプトを `tools/rebuild/` に置き、入力のディレクトリを引数で受け取れるようにする。実資料の検証が解除されたときに、同じスクリプトを手元で使えるようにするためである。
5. 集計結果には、ファイル名と文書の内容を含めない。文書は SHA-256 で識別する。

**完了条件**

- スクリプトと、その試験がある。
- 理由ごとの件数の表が `evidence/` にある。
- 表から、A2・A3 のどれを先に進めると何件が開くかの見込みが報告にある。

### A2　Office が保存する形の入力を受け入れる

**問題**　Office が保存する普通のファイルが拒否されている。原因は2種類で、扱い方が違う。

- **厳密解析の不足：** `mc:Ignorable` で宣言された名前空間（`x14ac`、`w14`、`w15` など）の要素と属性は、ISO/IEC 29500-3 では無視してよいものである。これを拒否するのは、互換の問題ではなく厳密解析の不足である。
- **規格違反を受け入れる互換規則が要るもの：** [rich.md](rebuild/release/rich.md) にある、Word の `wp:docPr` の id と `pic:cNvPr` の id が本文・ヘッダー・フッターで重複する例である。Word が保存するファイルでは普通に起きるが、エンジンは規格違反として拒否している。

**対応**

1. **Ignorable の処理：** mce.rs で、Ignorable の名前空間の要素と属性を取り除いてから構造検査に渡す。ProcessContent と MustUnderstand の扱いは Part 3 に従う。これは厳密解析の修正として扱う。
2. **互換規則：** docPr の id の重複を、[docs/rebuild/release/loading.md](rebuild/release/loading.md) の第2節の互換解析の手続きに従い、互換規則の第1号として作る。規則ごとに次の4つを書いた定義を置く。
   - 適用条件
   - 規格の根拠と、違反の内容
   - 安全性の分析（id の重複を許すことで、参照の曖昧さや隠し情報の露出が起きないか）
   - 利用者への通知の文言
3. 互換規則は、ハーネスのレビュー担当が独立して審査し、承認の記録を残してから有効にする。承認前の規則は無効のままにする。
4. A1 の集計で件数の多い拒否の理由のうち、2 と同じ手続きで救済できる候補があれば、一覧にして報告する。実装はしない。

**完了条件**

- `mc:Ignorable` と `x14ac:dyDescent` を含む worksheet、`w14:paraId` を含む document、`a:extLst` を含む slide が、厳密解析で受理される試験がある。Strict と Transitional の両方で確かめる。
- MustUnderstand で未対応の名前空間を指定された場合は、従来どおり停止する試験がある。
- docPr の id が重複した文書が、規則を無効にした状態では拒否される試験と、有効にした状態では互換解析で受理され、互換処理を使ったことが結果に記録される試験がある。
- loading.md の「互換で救済しないもの」に当たる入力は、規則を有効にしても拒否される試験がある。
- A1 の集計を取り直し、件数の変化を報告する。

### A3　JPEG と PNG の主な形式を受け入れる

**問題**　[src/rebuild/src/package/office/media.rs](../src/rebuild/src/package/office/media.rs) は、付加チャンクのない非インターレースの RGB8 PNG だけに対応している。社内資料に多い JPEG の写真、透過付きやパレット形式の PNG を含む文書は表示できない。

**対応**

1. まず方式を比べて報告する。比べるのは次の2つで、それぞれについて安全性、WASM のサイズ、性能、資源の上限の守りやすさを書く。
   - Rust のデコーダーを依存に加える。
   - ブラウザの画像デコードを使う。
2. 第一候補は、unsafe を使わない Rust のデコーダーを、既存の依存と同じく版を `=` で固定して加える方式とする。別の方式が明らかに優れている場合は、理由を添えて報告し、実装する前に止める。
3. 対応する形式は次のとおりとする。
   - **JPEG：** ベースラインとプログレッシブ
   - **PNG：** パレット、グレースケール、透過付き、インターレース
   - **CMYK の JPEG、16ビットの PNG：** 未対応として理由を区別する
4. 画面ごとの上限（枚数、バイト数、画素数）は、展開後の大きさで事前に検査する。

**完了条件**

- 各形式の合成画像を含む文書を表示する試験がある。
- 未対応の形式が理由付きで拒否される試験がある。
- 上限の直前・ちょうど・超過の試験がある。
- 壊れた画像（途中で切れたもの、寸法を偽ったもの）で停止する試験がある。
- A1 の集計を取り直し、件数の変化を報告する。

## エンジン（src/rebuild、web/rebuild）

試験は `cd src/rebuild && cargo test --locked` と `python tools/verify.py rebuild` で実行する。rust-toolchain.toml が固定する 1.85.1 と wasm32 を導入できない場合は、その旨を報告する。stable で代わりに実行した場合は、そのことを明記する。

### E1　レイアウト側の hidden でスライドが表示抑止になる

**問題**　[src/rebuild/src/meaning.rs:472-480](../src/rebuild/src/meaning.rs#L472-L480) の `drawing_id` は、どの部品でも cNvPr の `hidden` が真なら `Stop::Suppressed` を返す。レイアウトの表題プレースホルダーに `hidden="1"` があると、スライド自身の表題まで表示抑止になる。[src/rebuild/tests/meaning.rs](../src/rebuild/tests/meaning.rs)（249行付近）は、スライド側の hidden しか試験していない。

**対応**

1. 先に、ISO/IEC 29500-1 の §19.3.1.12（cNvPr）と §§19.3.1.36・38 を照合する。「レイアウト側の hidden は、継承先のスライドの図形の表示に影響しない」という解釈が合っているかを確かめ、照合結果を報告に書く。
2. 解釈が合っていれば、Suppressed を返すのは `role == Role::Slide` の場合だけにする。親側の hidden は無視するか、Unsupported にする。どちらにするかは、条文の根拠とあわせて報告する。

**完了条件**

- レイアウトだけが hidden の場合にスライドの表題が表示されることを、Strict と Transitional の両方で確かめる試験がある。
- スライドが hidden の場合は従来どおり Suppressed になる。

### E2　XSD では正しい入力を Invalid に分類する

**問題**　`order()`（[src/rebuild/src/package/office.rs:186-208](../src/rebuild/src/package/office.rs#L186-L208)）とパターン定義（[package/office/deck/grammar.rs:192](../src/rebuild/src/package/office/deck/grammar.rs#L192)）の判定が非対称になっている。必須要素の欠落は Invalid、末尾の余分な要素は Unsupported、途中の未知の要素は Invalid になる。例えば `a:fld` を "a:rPr? a:t" で検査しているが、dml-main.xsd の CT_TextField は `rPr?, pPr?, t?` なので、次の入力が Invalid になる。

- `<a:fld id="{…}" type="slidenum"><a:rPr/><a:pPr/><a:t>1</a:t></a:fld>`
- `a:t` を省略した `a:fld`

これは layers.md の「破損と未対応を区別する」に反する。

ただし [deck.rs:349](../src/rebuild/src/package/office/deck.rs#L349) には、`a:fld` を Unsupported として返す分岐もある。実際の経路でどちらの分類になるかは、試験で確かめる。

**対応**

1. パターンに合わない場合の既定を Unsupported にする。
2. Invalid にするのは、XSD 上の必須要素の欠落と型の違反だけにする。
3. Invalid と Unsupported を分ける規則を1つの関数にまとめ、order とパターンの全呼び出し元から使う。
4. `a:fld` のパターンを、XSD に合わせて直す。

**完了条件**

- 上の2つの入力が Invalid にならないことを確かめる試験がある。
- 必須要素が欠けた入力は、従来どおり Invalid になる。
- 分類の規則を、要素・順序・数値解析の失敗ごとに対照する試験がある。

### E3　製品経路が XSD 遷移表を通らない（まず調査だけ）

**問題**　XSD から生成した `structure::selected`（TypedPart）を通るのは、[package/document.rs:380](../src/rebuild/src/package/document.rs#L380) の中核経路と theme の一部（[package/office/extended.rs:318](../src/rebuild/src/package/office/extended.rs#L318)）だけ。Viewer が使う `package::office` の経路（`office::read`、Word の自動改ページを含む）は、`parse_limited` と `mce::select` の後、手書きの文法で検査している（`order()`、`deck/grammar.rs`、`word.rs:36` の `sequence()`）。layers.md の L2 と vertical.md の「XSD から生成した遷移表で判定する」は、利用者が見る部分には当てはまらない。

**対応（このタスクでは実装しない）**

1. 手書きの文法がある要素を一覧にする。各要素について、次の4点を表にまとめる。
   - 要素と部品の種類
   - 手書きの文法
   - 対応する XSD の型
   - 生成表（`ELEMENTS`、`CHILDREN`）に入っているか
2. 生成表を広げて置き換える順番の案を書く。最初の1要素を置き換えた場合の差分の大きさも見積もる。
3. layers.md と vertical.md に「製品の経路は現在、手書きの文法で検査している」と追記する。

**完了条件**　一覧と順番の案を `review/` に Markdown で置き、報告に要点を書く。コードは変更しない。

### E4　keepNext の連鎖の高さが大きすぎる（推測）

**問題**　[web/rebuild/view.ts:840-849](../web/rebuild/view.ts#L840-L849) は、keepNext の連鎖を判定するとき、`endY` に連鎖の末尾の段落全体を含めている。見出しの後に「1ページには収まるが、そのページの残りには入らない本文」が続くと、見出しと本文が両方とも次のページへ送られ、前のページに大きな空白が残る可能性がある。§17.3.1.15 の趣旨は次の段落と同じページに置くことであり、末尾の段落は分割できるはず（推測）。

**対応**

1. 上の条件を満たす合成 DOCX で、現在の改ページ位置を記録する。
2. Word の実機での改ページ位置は確認できないので、報告では「未確認」と書く。
3. 現状が上の推測どおりなら、末尾の段落が keepLines でない場合は、孤立行防止の最小行数だけを連鎖の高さに入れる。

**完了条件**

- 合成 DOCX で修正前後の改ページ位置を比べた記録が、evidence/ にある。
- 既存の改ページ試験（`tests/rebuild/paginate.py`、`tests/rebuild/paginate_ui.py`）が通る。

### E5　Office 保存形の入力をどれだけ受理できるかを測る（未検証）

**背景**　src/ooxml では、Excel 2010 以降が保存する `mc:Ignorable="x14ac"` と `x14ac:dyDescent`、PowerPoint が保存する `a:endParaRPr` と `rPr@lang` が Unsupported になることを確認した（[src/ooxml/values.rs:47-85](../src/ooxml/values.rs#L47-L85)、`src/ooxml/scene.rs`）。src/rebuild も許可した要素だけを通す方式なので、同じ拒否が起きる可能性がある。

**対応**

1. 合成部品に Office が保存する形の要素と属性を加えた対照入力を作る。
   - Excel：worksheet の `mc:Ignorable` と `x14ac:dyDescent`、`sheetFormatPr`、`pageMargins`
   - PowerPoint：`a:endParaRPr`、`rPr@lang`、`a:extLst`
   - Word：`w14:paraId`、`w:rsid*`、`sectPr`
2. 各入力が受理、Unsupported、Invalid のどれになるかを表にして報告する。

**完了条件**　対照試験と結果の表がある。拒否されたものは、このタスクでは直さない。E2 か E3 の範囲で直すか、新しいタスクにするかを報告で提案する。

### E6　細かい不揃いと文書の食い違い

それぞれ試験を足してから直す。

| 箇所 | 問題 | 対応 |
|---|---|---|
| [meaning.rs:281-286](../src/rebuild/src/meaning.rs#L281-L286) | gridSpan が "0" だと Invalid、"-1" だと u32 の解析失敗で Unsupported になる | 負の値も Invalid にそろえる |
| [layout.rs:362](../src/rebuild/src/layout.rs#L362) | Excel の `<v>-0</v>` が "-0" と表示される | 0 と表示する |
| [xml.rs:624-672](../src/rebuild/src/xml.rs#L624-L672) | L1 に Word 固有の `unused_word_ignorable` がある（layers.md の「L1 に形式固有の知識を持たせない」に反する）。666行目は rustfmt が適用されていない | Ignorable の一般処理として mce.rs に移す |
| vertical.md の L5 の節 | WASM の公開関数を「固定名のエクスポート3つ」と書いているが、[examples/wasm.rs](../src/rebuild/examples/wasm.rs) には8つある | 文書を実装に合わせる |
| vertical.md のパッケージ境界の節 | ZIP の上限「12項目・各256 KiB・総展開768 KiB」は `unpack()` だけの値。load と office 経路は EXPANDED（48項目・2 MiB）を使う | 2つの上限を書き分ける |

OPC の部品名は、重複検査では大文字小文字を無視するが、Target の照合では区別する。安全側に倒れているので、このタスクでは扱わない。

## evidence/ の運用

旧 D4 の方針が決まったので、V1〜V3 として実施する。Git LFS と外部ストレージは使わない。

evidence/ を次の3種類に分け、Git に残すのは「試験が読む基準データ」と「判断の記録」だけにする。入力はすべて合成資料で、生成もスクリプトになっている。そのため、生の出力は作り方と環境の指紋とハッシュがあれば作り直せる。

| 種類 | 例 | 置き場所 |
|---|---|---|
| 試験が読む基準データ | pins.sha256、controls.json、基準画像 | Git。専用の場所に置き、変更にはレビューを必須にする（V3） |
| 判断の記録 | README.md、review.md、要約の JSON、ハッシュの一覧 | Git の evidence/ |
| 撮り直せる生の出力 | 全画面のスクリーンショット、ログ、巨大な JSON・TSV | Git に入れない。`target/` と CI の Artifacts に出す |

コミット `e269063` の時点で、evidence/ には2,306ファイル（PNG 775枚・69MB、JSON 935件・30MB）がある。そのうち306件は、別のファイルとまったく同じ内容のコピーである。同じ内容の PNG はコミット `4f2608f` で整理済みで、元のパスと残した画像の対応は [evidence/image-aliases.tsv](../evidence/image-aliases.tsv) にある。

次の2点はすべてのタスクに共通する。

- Git の履歴は書き換えない（`git filter-repo` や force push はしない）。
- 既存の重複ファイルは、このタスクでは削除しない。画像を探すときは、上の対応表で元のパスか SHA-256 を検索する。

### V1　撮り直せる生の出力を evidence/ に入れない

**問題**　AGENTS.md の11行目と24行目は、撮影した PNG を evidence/ に移して残すよう求めている。11行目には「過去の撮影結果は Git 履歴で追跡する」ともある。このため、撮り直すたびに画像が履歴に追加され、差分も膨らむ。

**対応**

1. evidence/ にファイルを書き込むツールと試験を一覧にする。各項目について、書き込むファイルの種類と、そのファイルを後から読む処理があるかを書く。
2. 生の出力の書き込み先を `target/` の下に変える。CI の Artifacts にその出力が含まれるかを .github/workflows/ci.yml で確かめ、含まれていなければ追加する。
3. evidence/ の各記録には、次の4つを置く。書式は evidence/README.md に書く。
   - 生成したコミットとコマンド
   - 環境の指紋（Chromium の版、フォント一覧のハッシュ、画面の寸法、DPR）
   - 生の出力の SHA-256 一覧
   - 代表の画像。変更した箇所と差分のある画像に限る。
4. AGENTS.md の11行目と24行目を、この運用に合わせて書き換える。「報告に画像を添える」という決まりは残す。

**完了条件**

- 書き込み元の一覧が報告にある。
- `python tools/verify.py all visual` を実行した後、`git status` で evidence/ に新しい PNG が増えていない。意図して代表の画像を置く場合は除く。
- AGENTS.md と evidence/README.md が新しい運用を説明している。

### V2　evidence/ の追加量と重複画像を提出時に止める

**問題**　V1 の決まりは、文書に書くだけでは自律運用で守られない。提出時に検査で止める必要がある。

**対応**　`tools/check_policy.py` に次の2つの検査を加え、submit と recheck の必須試験に含める。

1. **追加量の上限**　1回の提出で evidence/ に加わるバイト数が上限を超えたら失敗にする。上限は引数か設定で変えられるようにし、初期値は 5 MB とする。この値は実績に基づくものではなく、運用しながら見直す前提の仮の値である。
2. **重複画像の拒否**　追加する PNG の blob ハッシュ（`git hash-object`）が、evidence/ にある既存のファイルと一致したら失敗にする。

例外は、許可リストのファイルに理由を書いた場合だけ認める。許可リストのファイルも H2 の保護パスに加える。

**完了条件**　`tools/test_check_policy.py` に次の試験がある。

- 上限を超えた追加が失敗する。
- 上限ちょうどの追加は通る。
- 既存と同じ PNG の追加が失敗する。
- 許可リストに理由がある場合は通る。
- 通常の提出は通る。

`python tools/verify.py work` が通る。H2 が完了してから着手する。

### V3　試験が読む基準データを evidence/ から移す

**問題**　20以上のツールと試験が evidence/ のファイルを読んでいる（`grep -rlE "evidence/" tools tests src web .github demo` で確認できる）。例えば `tools/rebuild/check_candidate.py` は、次のディレクトリにある pins と controls を読んでハッシュを照合している。

- `evidence/rebuild-next`
- `evidence/heritage`
- `evidence/rc0`
- `evidence/entry`
- `evidence/advance`
- `evidence/advance-office`

試験の入力と記録が同じ場所にあるため、V1・V2 の決まりを当てはめにくい。

**対応**

1. 上の grep の結果から、試験やツールが**読む**ファイルを一覧にする。書くだけのファイルは V1 の対象なので、ここでは除く。
2. 読まれるファイルを `tests/fixtures/` の下に `git mv` で移し、参照しているパスを書き換える。ファイルの中身とハッシュは変えない。
3. 1ディレクトリを1コミットにする（例：rc0、entry、advance をそれぞれ別のコミットにする）。
4. 移したファイルを参照している evidence/ の README などのリンクも直す。

**完了条件**

- 各コミットの前後で pins.sha256 などのハッシュの値が変わっていない。
- `python tools/verify.py rebuild` と、パスを書き換えた試験を含むスイートが通る。
- grep の結果に、evidence/ のファイルを読む処理が残っていない。V1 で書き込み先にしたものは除く。

## HANDOFF.md の整理

旧 D5 の方針が決まったので、K1 として実施する。

### K1　HANDOFF.md を現在の状態だけにし、過去の記録を docs/history へ移す

**問題**　[HANDOFF.md](../HANDOFF.md) は約79KB あり、43の節が新しい順に積み重なっている。冒頭の節にも「以下は各作業時点の記録。過去の再開ブランチや未コミットの記述は当時の状態を示す」とあり、今も有効な手順と、当時だけ有効だった手順の区別は読み手に任されている。再開のたびにエージェントが全体を読むので、読み込む量が多く、古い手順に従う危険もある。HANDOFF.md を読むコードはない。参照しているのは README.md と [docs/agent-workflow.md](agent-workflow.md) である。

**対応**

1. 今の HANDOFF.md 全体を、文面を変えずに `docs/history/handoff-2026.md` に移す。先頭に「2026-12-21 までの作業記録。現在の状態は HANDOFF.md を参照」と書く。移した文書の相対リンクは、新しい場所から正しく辿れるよう書き換える。リンク以外の文面は変えない。
2. 新しい HANDOFF.md には、次の5項目だけを書く。どの項目にも、確認したコミットか日付を添える。
   - 作業ブランチと、その時点の HEAD
   - 再開の手順（環境の準備、ビルド、最初に実行する検証）
   - 進行中と保留中の作業、その理由
   - 守るべき制約（公開の保留、実資料を使わないこと、認証情報を持ち込まないこと、など）
   - 詳しい記録へのリンク（docs/history/handoff-2026.md、evidence/ の各 README、tracking/cases.yaml）
3. 古い節から項目を新しい HANDOFF.md に移すときは、今も有効かを、コード、台帳（tracking/cases.yaml、tracking/work.yaml）、CI の設定で確かめる。確かめられなかった項目は、移さずに「要確認」の一覧に入れて報告する。推測で「有効」と書かない。
4. 書き方の決まりを README.md の「変更と引き継ぎ」の節に追記する。決まりは次の3つ。
   - HANDOFF.md には現在の状態だけを書く。
   - 引き継ぐときは古くなった節を書き換え、残す価値のある記録は docs/history/ に追記する。
   - HANDOFF.md の大きさの目安は 10KB 程度とする。この値は実績に基づかない仮の値で、運用しながら見直す。
5. docs/agent-workflow.md の「継続に必要な記録を HANDOFF.md に残す」という記述を、4 の決まりと矛盾しない表現に直す。

**完了条件**

- 新しい HANDOFF.md が 4 の目安に収まり、2 の5項目がそろっている。
- docs/history/handoff-2026.md の本文が、リンク以外は元の HANDOFF.md と一致している。`git diff --word-diff` でリンク以外の差分がないことを示す。
- HANDOFF.md、docs/history/handoff-2026.md、README.md、docs/agent-workflow.md の相対リンクに切れたものがない。既存のリンク検査がなければ、相対リンクを抜き出して存在を確かめた手順と結果を報告する。
- 「要確認」の一覧が報告にある。

## フィードバックとフィードフォワード

旧 D2 の方針のうち、仕組みの部分を F1〜F5 として実施する。参考情報を渡す作業と渡さない作業を比べる試験、およびレビュー担当のモデルの選択は、引き続き D2 で判断を待つ。

**現状**　[tracking/proposals.json](../tracking/proposals.json)（コミット `4c561a7` の時点）では、次のとおりである。

- 提案139件のうち、実装済みが126件、見送りが0件。期待点は133件が70点以上。
- 実績点と期待点の差は平均 +3.6 点（上がった88件、同じ25件、下がった13件）。
- 実績のうち、cost_basis が measured のものは0件。
- 提案者 root を coordinator が採点した組が103件。
- 同じ時刻に記録された採点が117件。
- 候補になってから実装されるまでは、中央値14分。
- 他の提案の ID を参照している提案は0件。[evidence/advance/approval.json](../evidence/advance/approval.json) にも、参考情報（untrusted_feedback）を参照した記録がない。

採点が提案の良し悪しを区別しておらず、参考情報が結果を変えたかどうかも測れていない。

**共通の注意**

- どれもハーネス自体の変更になる。H1〜H5 が完了してから着手し、H2 の保護パスの手続きに従う。
- 既存の台帳の記録は書き換えない。新しい形式は version を上げて追加し、古い記録も読めるようにする。
- 採点や指標で、承認・割り当て・試験の選び方を自動で変えない。今の分離は維持する。

### F1　提案の実績を「予測と実測」で記録する

**問題**　実績点（actual）は、6つの評価軸の付け直しになっている（[tools/harness/scoring.py](../tools/harness/scoring.py)）。予測が当たったかどうかを表していない。

**対応**

1. 提案に `metric`（測る指標）、`predicted`（予測値）、`method`（測り方）を加え、新しい提案では必須にする。`propose` の引数と、1行形式の書式の両方に加える。
2. 実績は `measured`（実測値）、`hit`（予測が当たったか：yes / no / unmeasurable）、`evidence`（検証記録のパス）で記録する。6つの評価軸での実績の付け直しは、新しい提案では受け付けない。
3. 期待点（expected）の6軸の採点は、判断前の材料として残す。
4. `scores` の出力に、予測が当たった割合と、測れなかった割合を加える。

**完了条件**

- 指標や予測値のない新しい提案が拒否される試験がある。
- hit の3つの値を記録できる試験がある。
- 古い形式の台帳を読み込める試験がある。
- `python tools/verify.py work` が通る。

### F2　採点者に頼らない結果の指標を作業ごとに記録する

**問題**　[tools/harness/metrics.py](../tools/harness/metrics.py) の `true_miss_rate` は None のままで、承認した後の結果が分からない。

**対応**　作業ごとに次の4つを記録し、`metrics` で集計する。

- 承認から次の CI 完了までの CI の失敗。CI の結果の取り込みは、手動のコマンド（例：`work.py outcome TASK --ci-failed RUN_ID`）でよい。
- 承認後に登録された反例のうち、その作業の担当ファイルに関係するもの。tracking/cases.yaml の登録日時とファイルで照合する。
- 承認までの再検査の回数と、差し戻しの回数。
- 割り当てから承認までの時間。

**完了条件**

- 4つの値が作業の記録と metrics の出力に出る試験がある。
- 該当するデータがない場合は 0 ではなく「不明」と出る試験がある。

### F3　参考情報を使える形で渡し、使ったかどうかを記録する

**問題**　untrusted_feedback は各欄を32字で打ち切っている（[tools/harness/proposals.py:278-279](../tools/harness/proposals.py#L278-L279)）。[evidence/advance/assign.json](../evidence/advance/assign.json) では、理由が「…セル消失…」で切れている。渡した参考情報を担当者が使ったかどうかの記録もない。

**対応**

1. 各欄の打ち切りを200字に広げ、全文を読むためのコマンド（`proposals --task TASK` の該当 ID）を添える。untrusted として扱い、文字を無害化することは維持する。
2. 参考情報を受け取った作業の submit では、`--used-feedback ID 理由` か `--used-feedback none 理由` を必須にし、履歴に残す。
3. 選び方の順位（[proposals.py:259-276](../tools/harness/proposals.py#L259-L276)）に、F1 の hit を加える。予測が当たった提案を、当たらなかった提案や測れなかった提案より優先する。

**完了条件**

- 参考情報を受け取った作業で、`--used-feedback` のない submit が拒否される試験がある。
- 200字の打ち切りと、全文を読むコマンドの表示を確かめる試験がある。
- hit による順位の試験がある。

### F4　不具合を仕込んだ提出でレビューの検出率を測る

**問題**　正式な差し戻しは20件中0件で（[evidence/harness-efficiency/README.md](../evidence/harness-efficiency/README.md)）、レビューが不具合を見つけられるかどうかが分からない。

**対応**

1. 既存の [tools/harness/probes.py](../tools/harness/probes.py) の変異の書式（path、before、after）を使い、不具合を仕込んだ提出を作るコマンドを追加する。仕込みは作業ツリーではなく、使い捨てのコピーで行う。
2. 仕込んだ提出であることは、レビュー担当には知らせない。親だけが照合できる記録に残す。
3. レビュー担当が差し戻したか、承認したかを記録し、検出率を `metrics` で出す。仕込んだ提出をレビュー担当が承認しても、作業の承認としては扱わず、変更も残さない。

**完了条件**

- 仕込んだ提出の作成から検出率の集計までを通す試験がある。
- 仕込んだ変更が作業ツリーに残らないことを確かめる試験がある。

### F5　提案の受付を絞り、見送りに理由を必須にする

**問題**　受け渡しのたびに proposal_prompt で提案を促している（[proposals.py:316-319](../tools/harness/proposals.py#L316-L319)）。提案139件のうち100件が「テスト」カテゴリに偏り、見送りは0件である。

**対応**

1. proposal_prompt を出すのは、submit と approve の時だけにする。
2. 同時に持てる candidate の数に上限を設ける。上限は引数か設定で変えられるようにし、初期値は5件とする。この値は実績に基づかない仮の値である。
3. declined と deferred の triage では、理由を必須にする。

**完了条件**

- assign の出力に proposal_prompt が出ないことを確かめる試験がある。
- 上限を超えた candidate が拒否される試験がある。
- 理由のない見送りが拒否される試験がある。

## 判断待ち（着手しない）

次の項目は方針を人が決める。決めるための材料が手元にあれば報告に添えてよいが、実装はしない。

- **D1　src/ooxml と src/rebuild の一本化**　MCE、XML 解析、XSD 構造検査、ZIP、形式別の解釈、表示する文字の抽出が二重に実装されている。src/rebuild に寄せ、src/ooxml は凍結し、試験の期待値だけを移す案がある。凍結が決まるまで、src/ooxml の既知の問題には触れない。既知の問題は、MCE を通さない `tree()`、`numId=0` を Broken にする判定、同じ abstractNum の番号が続かない動作、General 書式の丸めなし、の4つ。
- **D2　参考情報の効果の比較と、レビュー担当のモデル**　F1〜F5 の後、参考情報を渡す作業と渡さない作業を無作為に分けて比べるかどうか。比べるなら、いつ始めるか。今の作業数（約40件）では差が出ても偶然と区別しにくいので、F2 の指標がある程度たまってから判断する。レビュー担当に開発担当と別のモデルや設定を使うかどうかも、ここで決める。
- **D3　ペアごとの git worktree 運用**　H3 で書く案を採用するかどうか。
- **D6　装飾的な要素が欠けたときの扱い**　v0.8 の合意（[decisions.md](../decisions.md) の 0.8-rc1）は「内容を示す画像・グラフが1つでも欠ければ、そのスライドは表示失敗」としている。社内の資料を手軽に見る目標では、装飾的な要素や未対応の要素は「代替の枠を表示して印を付け、ほかは表示する」方が合う。安全に関わるもの（外部参照、スクリプト、隠し情報の露出、上限超過）は止めたままにする。合意済みの仕様の変更なので、ユーザーの再合意が要る。
- **D7　実資料の手元での測定**　実資料12件の検証は保留中。手元の `upload/` だけで A1 のスクリプトを実行し、理由ごとの件数だけを残す形なら解除するかどうか。

## 報告の形式

タスクごとに次を書く。

1. タスクID とコミット
2. 再現：追加した試験と、修正前の失敗の出力（要点の数行）
3. 変更内容と理由
4. 検証：実行したコマンドと結果の集計行
5. 未確認の範囲と残る問題
6. 登録した反例の ID（あれば）
