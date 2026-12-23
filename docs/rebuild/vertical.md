# 新エンジンの縦断試作

[A11 の上限棚卸し・形式検証と負荷試験](a11.md)

[A10 の規則照合と Word の表示検証](a10.md)

基準は [5層契約1.2](layers.md)。 [実装の割当](../../evidence/rebuild-next/tasks.yaml) を統合単位とし、各段階の担当・判定者・検査範囲・ファイルの指紋を別途保存する。既存の製品コードは参照実装として使用せず、L1a から独立クレートを拡張する。配信、実資料、汎用ファイルの入力は範囲外。

[A5](a5.md) の openDisplay は通常の openSection と区別する。新エンジン用デモは前者を選び、本文・表・グラフの欠落や復号時のエラーでは部分表示を許さない。

[A9](a9.md) は Transitional Word の空の関係集合、非表示の空プロパティと区切り定義、補助部品・テーマ、用紙と継承の限定対応。本文の注・番号参照やフィールド更新の実行、背景描画は対象外。

## L2　構造解析

**製品への適用範囲**　製品の経路は現在、手書きの文法で検査している。以下の生成表の説明は中核の縦断試作に対するもの。Viewer の package::office は Word の自動改ページを含め、形式別の sequence、order、deck/grammar 等を使う。例外は extended::parse で structure::selected を呼ぶテーマの一部。[製品の分岐](../../src/rebuild/src/package/office.rs)・[部品の検査](../../src/rebuild/src/package/office/extended.rs)。

[生成器](../../tools/rebuild/schema.py) で ECMA-376 第5版の Strict / Transitional の原本を照合し、スキーマの要素・型・属性と、子の並びを判定する遷移表を生成した。実行時の Rust は XML の宣言順や接頭辞の文字列に依存しない。属性の明示値・宣言された既定値を別に保持し、採用値は L3 で決める。親が想定する部品役割も検査し、sld と sldLayout が逆なら単体 XSD の判定が正しくても停止する。

対象は文書・ワークシート・スライド・レイアウトの4つの根と関連する型の一部。未生成の子は未対応。合成入力の確認には補助 XSD 検査器を使うが、その xml:space や既定値の補正は実行時の検査に移していない。[独立審査](../../evidence/rebuild-next/structure-review.md) のとおり、単位付き数値と空要素の空白判定を修正し、指数部を欠く数値は参照器が受理しても不正とした。試験数を規格網羅率と解釈しない。

[互換性前処理](../../src/rebuild/src/mce.rs) は到達した AlternateContent の直下で全 Choice の Requires を解決し、最初の適合枝または Fallback を採用する。未選択枝の入れ子は L1 整形式のみ検査する。選択不能・根の AlternateContent・その他の未対応 MCE 指示は停止。独立検査では3連続の Choice と機能集合など3,456組を照合。Part 3 本文と未選択枝内の入れ子の厳密な適合判断は保留。実際の合成 ZIP 経路では拡張機能の宣言を空にし、フォールバックを検査する。

## パッケージ境界

[読み取り](../../src/rebuild/src/package.rs) は合成 ZIP32 の stored と deflate に限定。名前の上限は共通で192バイト。パス、重複、中央と局所ヘッダーの整合、サイズ、CRC、Content Types、参照元ごとの関係と部品の種類を検査する。参照先はメモリ上だけで照合する。一般の ZIP 機能や Part 2 全体への適合は未確認。

| 経路 | ZIP 入力 | 項目数 | 1項目の展開 | 総展開 |
|---|---:|---:|---:|---:|
| unpack | 1 MiB | 12 | 256 KiB | 768 KiB |
| load | 1 MiB | 48 | 512 KiB | 2 MiB |
| office | 16 MiB | 48 | 2 MiB | 24 MiB |

[load](../../src/rebuild/src/package/archive.rs) は EXPANDED、[office](../../src/rebuild/src/package/office.rs) はその項目数を継承し、サイズの上限を上書きする。office の ZIP 検査では末尾が `.jpeg`、`.bin`、`.xlsx` の部品に限り1項目16 MiB まで。部品ごとの後続検査も必要。

一部の Word 補助部品（スタイル、効果用スタイル、番号、フォント表、Web 設定）で、根の mc:Ignorable が未使用の w14・wp14 の名前空間だけを指定する場合に限り、[MCE 層](../../src/rebuild/src/mce.rs) がその属性を除く。許可する URI は [office 側](../../src/rebuild/src/package/office/extended.rs) が渡す。L1 は形式に依存しない。

DOCX は文書1件、XLSX は可視シート1件、PPTX はスライド・関連レイアウト・空のマスター各1件。マスターとレイアウトの往復を許容し、対応の競合・欠落は拒否。レイアウトの型検査は L2 で行う。マスターの標準色マップと空の図形木、用紙とスライドの寸法などは [固定の合成パッケージ](../../tools/rebuild/verify.py) に限定した。制御 XML での DTD と外部参照の禁止を未対応と分けた。失敗時、構文と禁止の診断以外では位置不明を0で表す場合がある。

## L3　値の決定と継承

[意味規則](../../src/rebuild/src/meaning.rs) は型付きの部品を入力とし、値・決定規則・部品とバイト位置・依存元を保持する。合成文書の制限を超えたものを表示可能とみなさない。

- Word は §17.4.17 に従い gridSpan 省略を1列にし、明示した1列と出所を区別する。この表モデルでは0・負数は Invalid、正で u32 を超える値は Unsupported。正の整数 twips の列幅、単一の表、セルごと1段落を対象とした。グリッド不足時の列補完や入れ子の表、削除・非表示の書式などは停止する。
- Excel は §§18.3.1.4、18.3.1.73、18.17.2.3.1 の A1 形式、先頭の既定位置と直前の行・セルから次の位置を決める規則に基づく。空セルも番地の計算に含める。大文字小文字、絶対・混合参照、行の先頭ゼロを正規化し、A0 や重複を拒否する。数値の保存値0は空欄と区別し、表示時だけ負のゼロも 0 とする。非表示行は本文を渡さない。式・文字列・スタイル・列設定への対応は保留。
- PowerPoint は §§13.3.9、19.3.1.36・38・44 を参照。明示の show が偽なら表示を抑止する。矩形の title または ctrTitle の組が同じ種類・idx で一意に対応する条件で、塗り、形状、位置、寸法を属性ごとに解決する。親の文字を案内文として除外。明示色と同色の継承、noFill と省略を区別する。試作仮説はこの対応に限る。一般の優先順位、テーマ色、マスター書式、複数図形を扱うものではない。

### A15

[詳細経路の寸法・座標](a15.md)は Transitional の PowerPoint に限定する。p:sldSz 省略時は 960 × 720px、明示時は cx と cy を検証して 96dpi で換算する。a:off の x、y は整数 EMU と単位付き長さの両方を扱う。firstSlideNum は整数型を検証した後、PowerPoint の 0〜9999 を外れれば U20 で停止し、ISO の型違反と区別する。conformance の省略と transitional の明示で表示寸法は変わらない。

### E1

CT-260、対象版 e1-visibility-v1。ISO/IEC 29500-1:2026 §19.3.1.12（pp.2031–2032）の cNvPr/@hidden はその要素が属する DrawingML オブジェクトの表示を定め、省略時は表示する。§19.3.1.36 の ph/@idx はテンプレート適用時などの枠の対応付けに使う。§19.3.1.38 の sld/@show はスライド全体、showMasterSp はマスター図形の表示を扱う。これらに親枠の hidden を子に転写する指示はない。別部品の枠を対応付けた場合も、子に指定がなければ子自身の表示既定値を採ると解釈した。

[単一表題の意味処理](../../src/rebuild/src/meaning.rs)ではスライド自身の図形とルートグループに限り hidden で Suppressed とする。レイアウト・マスターの値も検証し、親の文字は出力せず、子の表示可否には親の hidden を使わない。親からの位置・寸法・塗りなどの解決は維持する。別の複数図形用の office::read 系では親の非表示を Unsupported とする経路が残る。非公開デモの openDisplay へは今回の変更を適用していない。

- 修正前はレイアウトの表題だけに hidden="1" を付けても両語彙の [Rust 試験](../../src/rebuild/tests/inheritance.rs)が Suppressed で失敗。修正後は cd src/rebuild で cargo test --locked --test inheritance ct_260 の2件が通り、親の図形・グループ、スライド自身の抑止、親からの寸法と形状の出所を照合した。
- sh tools/rebuild/build.sh の後、[python -B tests/rebuild/e1.py](../../tests/rebuild/e1.py) で合成 p/inherit を Reader.open から開いた。Chromium 156.0.8078.79、960×720、等倍。Strict・Transitional ごとに無指定、レイアウトのみ、スライドのみ、両方の4通りが合格。前2例は同一の DOM に TITLE だけが現れ、後2例は meaning:suppressed で表示・履歴追加とも0。[親枠だけ非表示の画面](../../evidence/e1/title.png)は両語彙で同一のため1枚に集約。実資料と Office 実機は未検証。

## L4　配置と可視範囲

[配置](../../src/rebuild/src/layout.rs) の入力は解決済みの値と表示要求。出力は位置、元の順序、矩形、クリップ、文字原点、基準線、色を持つ命令列。左端・右端を別に求めてから交差を判定する。試作値は Word で 15 twips/px、行高32 px、Excel は 80×24 px、PowerPoint は 9,525 EMU/px。文字は 16 px、左余白4 px、基準線は縦中央から5 px下。文書から一般に導かれるフォント計測値ではない。

[独立対照](../../tests/fixtures/rebuild-next/layout_checks.py) は104組で可視46、空18、前段停止36、配置未対応4。これとは別に部分要求34件を照合した。Word で 82、241、900 twips の3列を並べ、2番目の枠を次の表示要求に使うと再加算の誤差で3番目の文字まで返った。初回の部分表示判定を保留し、再加算で右端を越えるときだけ幅を表現可能な直前の値に変更。隣の文字の除外、実際の微小な重なりの維持を再審査した。回転・重なり・折り返し・自動調整・行の詰め直し・結合セル全般は未承認。

## L5　描画と確定

[生成](../../src/rebuild/src/drawing.rs) は固定ページの可視命令だけから UTF-8 の長さを先に測り、1 MiB を超える場合や未対応の必須資源がある場合は停止する。試作で許可する候補は svg、rect、text に限定。文字はエスケープする。[試験用 WASM 境界](../../src/rebuild/examples/wasm.rs) では固定名のエクスポート10個（`mp_input`、`mp_section_input`、`mp_load`、`mp_render`、`mp_document`、`mp_loaded`、`mp_output`、`mp_section`、`mp_trial`、`mp_display`）に限って unsafe 属性を使用する。外部ポインターを Rust で参照する処理はない。入力は1回だけ書き込み、描画後にメモリを再取得して結果を読む。ライブラリの unsafe 禁止は維持した。

[Worker](../../web/rebuild/worker.ts) は要求ごとに1回起動し、同一オリジンの固定 WASM だけを取得する。[Viewer](../../web/rebuild/view.ts) は許可した書式を検査した後、各要素を名前空間付きで作成。文字列を HTML として挿入しない。初回試験では文字だけを枠外に移した候補が通過した。座標・基準線・列幅の上限を追加検査し、[13件の異常入力](../../tests/fixtures/rebuild-next/browser.py) で再審査した。最新要求の同一性と生存を確認し、フォント準備後にまとめて確定する。

固定の1ホスト1 Viewer、単一ページ、履歴は件数まで。予約の試験値は共有256 MiB、要求122 MiB、確定後に表示と候補で34 MiB。WASM の上限64 MiB を含む。物理ピーク、連続取消時の Worker 解放完了、全割り当て前の予約、資源不足と上限超過の完全な区別、複数ページでの履歴、実画像・グラフの復号失敗と回復は未承認。画像等の未対応入力で表示の完全性を主張しない。

## 統合判定

Strict と Transitional 各17組の [固定条件](../../evidence/rebuild-next/environment.md) で、合成 ZIP の実際の処理を [画面と照合](../../evidence/rebuild-next/browser.json) した。XML 不正6、構造不正6、意味上の不正参照2、表示抑止2はいずれも表示と履歴を維持。残る18組は Word 6、Excel 4、PowerPoint 8。各組で画面の文字・順序・矩形・選択・アクセシビリティツリーを照合し、PowerPoint は塗りの画素も照合した。支援技術そのものの音声確認はしていない。

![PowerPoint の表題。上段は継承、下段はスライドの赤指定。左から右で親の色だけを赤から青に変更](../../evidence/rebuild-next/screens/inheritance.png)

各段階の判定は [審査記録と再現手順](../../evidence/rebuild-next/README.md) に記録する。新規の縦断試作で確認したのは限定した入力に対する動作。次段階は今回の停止例を起点に、規格の根拠・受理と拒否の対照・画面での観測を一組にして拡張する。特に PowerPoint はテーマとマスターを含む属性別継承を先に再設計・審査する。実資料12件、現行版との切替、公開判定は保留。
