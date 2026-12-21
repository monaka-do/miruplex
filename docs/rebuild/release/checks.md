# R1　新エンジンの必須試験

[変更箇所の選択](../../../tools/check_policy.py) と [統合入口](../../../tools/verify.py) に rebuild を追加。新クレート、Web、生成器、試験、構造定義等の機械入力、共有ツールの変更は既存の build・rust・preview・word・excel・pptx_browser と rebuild の和集合で検査する。明示の追加試験や旧意味規則監査は維持する。実行前に[監査入力2件の変更](../../../evidence/rc1/snapshot-review.md)を独立照合した。旧183条件は不変。

ローカルでの新専用試験は `python3 -B tools/verify.py rebuild`。統合時は選択された全区分をまとめて実行する。現行CIの `python tools/verify.py all` も同じ入口を1回選ぶ。正式候補をCIで実行した証拠は別途必要。現在の試作は通常配信と隔離し、候補への組込みと配布先の検証を U・I で行う。

## 前提

- Rustの固定ツールチェーン、wasm32-unknown-unknown と独立クレートの依存キャッシュ、npmとPythonの固定依存、ローカルHTTP・Chromiumが必要。原本の場所は `MIRUPLEX_XSD_ROOT` で指定する。手元の既定は `/workspace/scratch/ecma/ECMA-376`。未指定のGitHub Actionsでは固定した公開Gitオブジェクトから対象47ファイルを取り出し、全指紋を照合してから使う。取得失敗・欠測時は停止。
- 手元はR0のChromiumとフォントを固定する。CIではPlaywright 1.53.0同梱版を別環境として識別し、実フォントと版・画面結果を記録する。各環境で位置・色・文字・非表示・復帰の検査は維持し、環境横断で画像の一致を仮定しない。
- [再利用する入力](../../../tests/rebuild/inputs.json) は履歴を変更せず前後に照合する。更新が必要な場合は元の期待値との差分と理由を独立審査する。新ビルドの指紋は実行ごとに取得。過去と同じWASM指紋を要求するのはR0再現だけ。

## 完了の証拠

[候補検査](../../../tools/rebuild/check_candidate.py) は独立クレート、XSDからの再生成と原本対照、型・部品・継承・レイアウトの対照、R0の文書・要素台帳と経路検算を実行する。以前のサイトと判定票を退避し、ビルドしたWASM、配布前の試験サイト、実際にWorkerへ送ったバイトの一致を確認する。[ブラウザ試験](../../../tests/rebuild/candidate_browser.py) で34組と70組を別集計し、非同期の拒否・取消と選択・画面・読み上げツリーも照合する。

すべて成功して初めて今回の実行先に rebuild.json を生成する。統合入口は票の実行先、終了状態、件数、サイトのWASMを照合する。終了0だけ、過去の票、異なるWASM、件数不足を拒否する。旧監査の成功を新候補の得点に移さない。R2の読込率やR3の実務構成による画面評価は後続の別判定。

## CI のフォント識別（CT-221）

コミット `805a98c` の候補検査（GitHub Actions 実行 `50717866676`、ジョブ `156503081021`） では Chromium 138 が合成文字列 `LRTITLE09` に対して `Liberation Sans (Fontations)` を返した。PostScript名は `LiberationSans`、描画字形数は9、カスタムフォントの使用はなかった。従来のファミリー名の完全一致で停止した。

`rebuild-fontations` では通常名 `Liberation Sans` と上記の表記だけを許可し、どちらにも PostScript名 `LiberationSans` を要求する。実測値は変換せず記録する。`python -B tests/rebuild/test_candidate.py GateTest.test_browser_font_identity` で修正前の失敗を再現し、修正後は2表記を受理した。別のファミリーや太字、未知の接尾辞、PostScript名の欠落・不一致、カスタムフォント、字形なし、使用フォントが0件または複数の計9条件は拒否した。CI 応答を使った単体試験と、実際の CI での合否は別に記録する。

同じ修正で `python tools/verify.py rebuild` と `python tools/verify.py spec` が手元で合格した。Chromium 156.0.8078.79 では基本34件と継承70件の両方で、上記の文字列を通常名の Liberation Sans、PostScript名 `LiberationSans`、9字形と確認した。この段階では Chromium 138 の実行結果は未確認だった。

コミット `376bdc1` の CI #83（実行 `50725469978`、ジョブ `156527178657`）は最初の検査を通過したが、後続の描画検査で同じ表記差により停止した。`P1/Strict/base/s2.xml/shape2` の `HEAD2` は Liberation Sans (Fontations)、PostScript名 LiberationSans、5字形だった。実測値を `appearance` に渡すと修正前は偽、共通化後は真となった。

`rebuild-fontations-shared` では [フォントの共通判定](../../../tests/rebuild/platform_fonts.py) を起動時、3形式の行別検査、Wordの改ページ検査に使う。比較時だけ末尾の ` (Fontations)` を1回除き、期待したファミリー名と太さに対応するPostScript名を完全一致で検査する。対象は Liberation Sans と Noto Sans CJK JP の通常・太字、Noto Color Emoji の通常。重複や想定外のフォント、カスタムフォント、字形数ゼロは拒否する。行別検査ではファミリーごとの字形数も照合する。元の観測データと画面の合格条件は維持する。

`python -B tests/rebuild/test_candidate.py` で11件合格。新しい行別試験は修正前に2件とも失敗し、修正後に合格した。日本語・絵文字の接尾辞付きデータは合成対照で、CI #83の失敗箇所で観測したのは欧文の通常書体のみ。
