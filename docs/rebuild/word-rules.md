# Word 処理規則の照合

[規則台帳](word-rules.json) の対象は A10 で扱った Transitional Word の7規則。ISO/IEC 29500-1:2026(en) と MS-OI29500 v20260818 の11節ずつを、版の異なる ECMA-376 第5版の Transitional XSD と照合した。各規則には実装関数、正常・異常の最小対照を1組ずつ登録した。14試験の合格はこの範囲での確認であり、仕様全体の準拠率や描画の一致を示すものではない。

|規則|ISO Part 1|MS-OI29500|検査する境界|
|---|---|---|---|
|indent|17.3.1.12|2.1.44|属性単位の継承、ぶら下げの優先、不正値と未対応の文字単位|
|table|17.4.63|2.1.166|直接指定する優先幅と列幅合計|
|edges|17.4.38、17.4.66|2.1.150、2.1.169|表とセルの罫線の型、線種と幅|
|height|17.4.80|2.1.180|固定高・下限と値域|
|cell|17.4.32、17.4.72、17.4.83|2.1.144、2.1.172、2.1.181|塗り・方向・配置|
|paragraphs|17.4.65|2.1.168|同じ書式の段落の順序、途中での書式変更と非表示要素|
|merge|17.4.17、17.4.84|2.1.130、2.1.182|継続セルの列範囲・内容・罫線|

## 原典からの再抽出

版を確認した原典をローカルで使用する。XSD は [固定ハッシュ](xsd-sha256.json) の OfficeOpenXML-XMLSchema-Transitional/wml.xsd を使う。ISO は pdftotext -layout 相当の UTF-8 テキスト、MS は Drive の PDF 抽出テキストで照合した。節見出し・本文・次の節の境界を残す。MS の抜粋を使う場合は版の行と §2.1.44、§§2.1.130〜182 の全文が必要。PDF 抽出器による改行・ページ境界の差などで不一致が起きた場合は、原典と照合してから再判定する。

リポジトリ直下で、それぞれのファイルパスを WML、ISO、OI に設定して実行する。

```sh
python -B tools/rebuild/word_rules.py --xsd "$WML" --iso "$ISO" --office "$OI" --extract
python -B tools/rebuild/word_rules.py --xsd "$WML" --iso "$ISO" --office "$OI"
```

1. [検査器](../../tools/rebuild/word_rules.py) は sources の要素と所有型から、対応する型、局所的な出現範囲、属性型・必須性、子要素列を抽出する。tc はモデルグループを辿り p への選択経路も検査する。XSD の列挙値・継承・制約すべての評価は行わない。
2. ISO の節番号と要素名、MS の注記番号・対象節・要素名を突き合わせる。節ごとに抽出した本文を正規化して SHA-256 を計算する。上の1行目はこの段階までの抽出結果のみを出力する。原典本文は保存しない。
3. 担当者が原文に照らし standard に規格の意味、word に Office の実装差、scope に採用範囲を記す。例えば行高の exact は規格の指定高を使い、Word が加える下余白は再現しない。異常系には規格上有効でも製品では未対応の対照を含む。
4. file は src/rebuild/src/package/office/story/ からの相対パス、fn は実装関数名、positive と negative は Rust の別々の完全試験名とする。段落の試験は [story/tests.rs](../../src/rebuild/src/package/office/story/tests.rs)、表は [table/tests.rs](../../src/rebuild/src/package/office/story/table/tests.rs) にある。変更時は正負の期待、原典の根拠、採用範囲を独立レビューし、検査器の fingerprint(load()) が返す値を REVIEWED に登録する。節・意味・極性の取り違えを検出するため自動更新は行わない。

## 必須検査

```sh
python -B tests/rebuild/test_word_rules.py
python -B tools/rebuild/word_rules.py --xsd "$WML"
```

CI は XSD を再抽出し、ISO と MS はレビューした台帳の要約・節ハッシュを固定して検査する。原文再照合は上の3資料を指定したときだけ行う。実装の検査は Rust の整形済み関数定義を名前で探す。テストは同一チェックアウトで cargo test を実行し、登録した各完全名が1回ずつ成功したことを確認する。試験の欠落・無視・重複は合格に含めない。関数への到達や期待値の妥当性は独立レビューと最小対照で確認する。

[A12 の全節台帳と ISO・Office 別の評価手順](../office-variations/README.md)
