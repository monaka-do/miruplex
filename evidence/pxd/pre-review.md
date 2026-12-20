# P1・X1・D1 統合前の独立審査

担当 pxdreview。対象 rebuild-pxd-one、事前対照は docs/rebuild/release/entry.md・formats.md、判定は loading.md、layers.md 1.2。合成試作、正式検査前の判定は修正待ち。個別規則は形式別審査に委ねた。実資料、配信、互換解析、一般の適合宣言は対象外。

## 修正を要する点

1. OPC の一つの部品名に枝を加えた別の部品名を認めている。ホスト office の SHA-256 は 1ffca9017d437719f93814b0b2ec62497bd5bd9c54905593a86f34870134653f。X1 の通常例で、xl/workbook.xml と xl/workbook.xml/nested.xml が同時に存在し、通常順・逆順、大小文字差の有無、両語彙の8通りすべて strict。ISO/IEC 29500-2 の部品名の一意性、枝を加えた名前の取り扱いが関係する。対象版の Part 2 本文は手元で照合していないため、規格適合を断定せず本試作で拒否する安全条件としたい。ZIP 名をすべて収集した後で、ASCII 大小文字を無視して各パスの祖先に部品があれば拒否し、配置前に停止すること。

   リポジトリ直下からの最小再現

   ```sh
   PYTHONPATH=tests/rebuild python3 -B - <<'PY'
   from formats import PROFILES, archive, run, x
   for profile in PROFILES:
       for stem in ('workbook','WORKBOOK'):
           parts=x.package(profile)
           a=x.DATA
           b='xl/'+stem+'.xml/nested.xml'
           parts[b]=parts.pop(a)
           parts['[Content_Types].xml']=parts['[Content_Types].xml'].replace(a,b)
           parts[x.RELS]=parts[x.RELS].replace(a[3:],b[3:])
           for files in (parts,dict(reversed(list(parts.items())))):
               print(profile,stem,run(archive(files))['status'])
   PY
   ```

2. 当初の Book は元ファイルと最終ページしか保持しない。loading.md の保持条件には、元データの照合のほか、所有者別の検査済み関係・型と XML の出現順・位置も必要。Input を保持してホストで照合し、表示経路には原文や非表示情報を出さないこと。
3. office::read の当初の成功範囲は書式・位置の解決まで含む。構造・参照の成功と表示停止を混同しないこと。配置範囲外の追加対照が読込失敗に分類される間は、規格違反や R2 読込率の証拠に使えない。hold 2件は停止が確認できても公開条件の充足には数えない。

## 一致した範囲

- 同ホストに両語彙の P1/base、X1/sparse、D1/space を逆 ZIP 順で渡した6件の厳密受理と全バイト保持を独立に確認。各通常例の _rels/.rels で TargetMode を External にする、後続 s1.xml・xl/worksheets/a.xml・word/document.xml を除去、同 XML の末尾を壊す、主名前空間を反対語彙にする、根の局所名を未知に変える操作を個別に実行。計30件はページ出力なしで停止。外部は forbidden、反対語彙は unsupported、他は invalid。
- Worker は ABI を要求時に固定し失敗時に旧経路へ移らない。応答の種類・数・座標・識別と色を両側で検査、文字は textContent で渡す。Reader は別文書を開く前に前画面を取り除き、同文書の位置移動失敗時は直前の確定画面を保つ。文書 ID の発行元による同一性保証、全端末のフォント・物理メモリは未確認。
- 暫定画面 WASM c0fc83627a3b6bf900ff114f4876b915e82c0fe3757d6b563178d8ed9d43f7fc。target/pxd/screen.json と全254枚の画像指紋、WASM 指紋、要求数を照合。180要素のうち P1 64、X1 70、D1 46、空段落2件は構造のみ。P1 追加3件は可視7要素で別集計。画面側の検査は Worker・世代、DOM・選択・AX、実フォント、色、文字画素の対応を確認。合成対照の表示を実資料の忠実度に転用しない。
- これは初回計測。修正後は新しい候補・計測と統合検証結果を照合して判定し直す。

## 修正後の中間再審

**判定は統合必須検証へ進行可。** 上記3点について、この合成対照の初回工程に必要な修正を確認した。親担当の最終検査と承認はこの判定に含まない。

- 部品名の衝突は全件収集後、小文字化した各スラッシュ位置で照合する実装。前記再現8通りを修正後のホストで再実行し、すべて invalid、ページ・内部モデルの応答なし。恒常試験の mutations にも追加された。
- Book は検査済み Input と全原文を保持する。モデルの語彙、主部品、部品ID別の根・位置と内容型、所有者別の関係・宛先はホストの model で独立照合。可視出現の部品ID列、選択枝の位置、明示・省略や継承の判定元を compare が照合。実際の画面には表示属性と指定位置だけを渡す。全属性に完全な由来を証明したものではない。
- Checked の外側で全体参照等を検査し、内側の Projection で配置の停止を分離。初回要求157件の内訳は読込後の表示92、読込後の配置停止5、構造不正40、構造未対応20。配置停止5件は回転後の部分交差1と Excel 数値・Word セルの枠超過各2で、すべて Worker の load が strict かつ結果は layout:unsupported。固定140件は読込成功84・不正40・未対応14・保留2であり、追加17件と区別。対応不能な意味規則を含む安全なモデルが未確定の場合は引き続き停止。
- 更新した validate_formats、format_results を実測証跡に対して直接実行し、157組と画像276枚、可視出現ID 193件（事前180と追加13）、候補の実行ファイルとWASMを照合。さらにメモリ上で画面記録の文書欠落・要素重複・Q失敗・画像指紋変更・読込状態変更・要素ID置換を別々に加え、全6通りをゲートが検出。元の証跡は変更していない。format_controls は事前指紋と3形式の再生成、前回出力の隔離を含み、統合時に新しい検査を実行する。
- 対象 SHA-256 はホスト 34624d888b580a32f98633347ed4a1920b75860156fd7bafff198b9e0a9b6e08、WASM d9943d854ad11f0913cbb72aae67a637855f61aa77b237688d408ea7c214048e、native.json 5f46c0e49b97a73bbf7d988d0dd21b38f37d86ad43a3794fbf5777fb3ab59cb2、screen.json 4ec7a51c572ed7900e10eb60008fde8935f4046489f62459c9495ad162246363。統合時は最終成果物側の指紋を再確認する。
