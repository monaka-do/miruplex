# 形式別作業の開始条件　独立最終審査

**判定　承認可。** 対象は rebuild-rc-entry の入力固定・変更前の停止点・限定試作の開始条件。[R3の承認記録](../rc3/record.json) は done。[作業票](tasks.yaml) と [提出](submit.json) の対象を突き合わせ、spec・work・designの19検査が当該実行のログと一致した。今回は仕様と事前対照の審査であり、新しい表示試験や製品の合格は含めない。

## 版と再現

- [version.sha256](version.sha256) は SHA-256 `6889296136c505d6b4854f849288a0ff15d8ef4d299f3116d3d51e7580e83ab4`。記載6件と [対照指紋](../../tests/fixtures/entry/pins.sha256) の12件すべてが現物と一致。[開始条件](../../docs/rebuild/release/entry.md) 内の指紋と同じ版で確認した。
- [試験記録](proof.log) と別に次の手順で再生成し全件がバイト一致。実行時の inspect と load の指紋を [開始時記録](../entry/start.json) と比較した。load は [R3読込](../rc3/load.json) と [R3出所](../rc3/origins.json) の双方と同一。

```sh
set -eu
sha256sum -c evidence/rc4/version.sha256
sed 's|  evidence/|  tests/fixtures/|' tests/fixtures/entry/pins.sha256 | sha256sum -c -
for a in p x d geometry
do
  python3 -B tools/rebuild/fixture_layout.py "entry/$a.py" /workspace/scratch/ecma/ECMA-376 | cmp - "tests/fixtures/entry/$a.json"
done
for a in start contrast
do
  python3 -B "evidence/entry/$a.py" | cmp - "evidence/entry/$a.json"
done
sha256sum target/rebuild-vertical/debug/examples/{inspect,load}
```

## 何を開始できるか

[先行審査](../entry/pre-review.md) と [変更後の出現ID・配置の審査](../entry/geometry-review.md) を適用する。改訂後のD1の指紋は後者を参照。主リポジトリでも各入力から出現キー・矩形を再計算し、期待表182項目と一致した。初版10件および早期3件と合算しない。

|対象|R3での変更前の状態|限定試作の開始範囲|
|---|---|---|
|P1|32文書すべてOPC未対応。正常期待18文書も未対応。2枚から1枚に絞ると、文書内のレイアウト検査で未使用の l1.xml が XSD 部分検査の範囲外。残した s2.xml、l2.xml、m.xml の単体検査も未対応|一覧と後続参照、親の一意性、表題・副題、抑止の限定試作。master-duplicate はマスターの表題数の制約で停止。master-one の2件は保留。可視期待64図形|
|X1|60文書すべてOPC未対応。正常期待28文書も未対応。1シートに絞ると workbook.xml で停止。シート単体もビュー付きでは未対応。双方のビューを除いた対照だけが厳密成功|所有者別の関係と一覧順、単一ビュー、疎な番地、非表示、数値ゼロ。可視期待70セル|
|D1|両語彙48組で本文単体の構造が未対応。単純な文字だけなら成功するが、改行・非表示書式を個別に加えると未対応|本文の型と文書順、入力欄、スタイル、変更履歴、フィールド、非表示を扱う。可視段落40・セル6。空段落2件は構造だけを照合|

D1の48組は本文だけなら40種類。同じ本文でスタイルだけを変更するため、すべての部品を含めた指紋の組は48種類で一致する。出現IDは語彙・ケース・部品・位置の組で48個とも一意。セル内本文の二重計上はない。今後の文書検査でも本文の指紋だけでケースを統合しない。

[切り分け](../entry/contrast.json) は両語彙で上記の停止理由を再現する。元の文書の成功件数には繰り入れない。拒否理由の未到達を合格とせず、各形式の実装後は、後続参照と保持、表示・非表示の応答、選択・読み上げ、位置・外観、停止直後の復帰を同一版で改めて審査する。Word実資料12件の保留を維持する。
