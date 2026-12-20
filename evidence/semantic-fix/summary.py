"""Publish only counts from a verified run. Run report.py separately for Excel."""
from pathlib import Path
from collections import Counter
import json
import sys

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
sys.path.insert(0,str(ROOT/'tools'))
from harness.semantics import AXES,DOC,evidence


def ratio(a,total):
    return f'{a}/{total}（{100*a/total:.1f}%）' if total else '対象外'


def results():
    rows,run=evidence(HERE/'semantics.json')
    summary=run['summary']
    forms=['word','excel','pptx','shared','all']
    labels=['Word','Excel','PowerPoint','共通層','計']
    headings={'iso':'意味規則のうち本文が直接根拠の条件','part1_scope':'意味規則にXSDと製品条件も含めた場合','meaning':'未照合も分母に残した意味規則','all':'登録した5軸の全条件'}
    index=json.loads((DOC/'index.json').read_text())
    refs={v for r in rows.values() for v in r['clause'].split(',')}
    a=summary['all']['iso']
    lines=['# 共通OOXML解析エンジンの修正と再検証','',
        f'ISO/IEC 29500-1:2026 の本文を直接根拠とした意味規則は、実装 {ratio(a["implemented"],a["total"])}、検証 {ratio(a["verified"],a["total"])}。対応箇所を限定した登録条件の割合であり、全規格の適合率・文書の表示成功率・一般公開の承認には使えない。','',
        '対象は共通版だけ。本文節・XSDの宣言・製品側の期待を区別した。実装は対象条件を満たす経路を確認したもの。検証はそのうち、対応する試験の内容を独立に確認して今回の実行で合格したもの。どちらも同じ分母で、部分対応、一律拒否、根拠不足、未実装は加点しない。','',
        '## この版の変更','',
        '対象は CT-176〜178。前回の本文根拠の実装は67件、検証は49件。検証数は14件増加（5軸全体）、うち10件が本文根拠の意味規則。新しく実装したものと、以前から実装されていて対照が追加されたものを分けている。今回の対象版で一般公開やデモ更新は行っていない。','',
        '|対象|修正前|今回の正解照合|対象外・残る差|','|---|---|---|---|',
        '|PPTX CT-176|タイトル枠の空の spPr を拒否|タイトル・副題の位置と書式を継承。既定44pt、マスター変更36pt、直接24pt、ガイドなしを照合|一般の本文、複雑な段落書式や複数テーマの選択|',
        '|Excel CT-178|番地の省略で拒否|明示D列の次をE、行3の次を4とし、空セルと行高も含めて一致|再計算やフォントに応じた正確な列幅|',
        '|Word CT-177|結合幅が定義済み列数を超えると拒否|1列から2列に拡張しABを単一セルで描画。後で列が増える表、縦結合、削除行も確認|グリッド未宣言の結合や物理的な列幅の再現|','',
        '## ブラウザでの変更前後','',
        'Chromium 156.0.8078.79、390×850 と 1100×850。合成資料をファイル欄で選択し、第2スライドは番号を2に変えて再読込。Worker応答、DOMと表示枠、拒否時の消去を確認。PNGはページ全体を撮影。390pxのExcelは横スクロール領域を含み、E列はDOMと1100pxでも確認した。','',
        '|条件|変更前の読込|変更後の表示一致|変更後の予定した拒否|修正前 → 修正後の合成画面|',
        '|---|---:|---:|---:|---|',
        '|PPTX|0|24|32|[前](red/pptx-trans-normal-1100.png) → [後](green/pptx-trans-normal-1100.png)・[直接指定](green/pptx-trans-override-390.png)|',
        '|Excel|4|12|8|[前](red/xlsx-trans-omitted-1100.png) → [後](green/xlsx-trans-omitted-1100.png)|',
        '|Word|12|28|4|[前](red/docx-trans-later-390.png) → [後](green/docx-trans-later-390.png)|',
        '|計|16|64|44|[変更前](red/result.json)・[変更後](green/result.json)|','',
        '両語彙・両幅を含む108回。16は旧版が開けた数だけを表す。64は修正後に正解照合まで通った数。別の44は非表示や制限超過などで、拒否して内容が残らないことを確認した。2枚目の試験では読込後にページを移動する。個別の対照と固定ハッシュは同梱JSON、審査内容は [レビュー記録](review.md) を参照。','',
        '## 続きの作業','',
        '利用者提供の53枚では表紙1枚のタイトルと副題が元の文字列・レイアウト位置と一致した。残り52枚の最初の停止箇所は、透明な文字枠49枚、スライド非表示・図形非表示・代替コンテンツが各1枚。専用版の結果を含めていない。','',
        '次は [CT-179〜182](textbox/README.md) を独立に修正してから複合例を検査する。背景の透明と文字自体の非表示を区別し、折り返し・自動調整・既定文字サイズも実画面で照合する。新規の未解決条件は今回の固定分母に未算入。次期監査では追加範囲を明示し、前回と同じ分母の率も併記する。','',
        '[補足の122要求](supplement/README.md)は追加実験で、今回の採点には含めない。','',
        '## 5軸の内訳','',
        '各欄は **実装数 / 検証数 / 条件数**。S の構造は意味規則の分母から分離する。ここでは未照合も分母に残す。','',
        '|軸|'+'|'.join(labels)+'|','|---|'+'---:|'*5]
    for code,label in AXES.items():
        line=[]
        for form in forms:
            v=summary[form][code]
            line.append(f"{v['implemented']} / {v['verified']} / {v['total']}")
        lines.append('|'+code+' '+label+'|'+'|'.join(line)+'|')
    for key,title in headings.items():
        lines+=['','## '+title,'','|範囲|実装率|検証率|実装済み・未検証|','|---|---:|---:|---:|']
        for f,l in zip(forms,labels):
            v=summary[f][key]
            lines.append(f"|{l}|{ratio(v['implemented'],v['total'])}|{ratio(v['verified'],v['total'])}|{v['implemented']-v['verified']}|")
    lines+=['','## 分母の限界','',
        f'旧98件を含む{len(rows)}件を精査した。Part 1 第7〜23章の節番号候補{len(index["sections"]):,}件のうち、台帳から直接参照した節番号は{len(refs)}件。1節には複数の規則があり、同じ節番号を複数条件が参照する。節の残数を未実装とはみなさない。各形式の条件の重さも同一ではない。',
        '共通層は1回だけ計上。本文照合が不足するC03・04・09はOther。Part 2・3・4それぞれの原本による全面確認は行っていない。Strict / Transitional は対象語彙の区分で、完成パッケージ全体への適合判定ではない。表示は対応するDOM、幾何、画素など各台帳で明示した範囲に限る。実資料12件は保留。',
        '本文からの候補探索は evidence/semantics/discovery.py。キーワードに反応した節を discovery.json に保存した。候補がない節に該当規則がある場合や、用語説明や例を拾う場合があるため、人手で規定性を判断するまでは実装率の分母にしない。','',
        '|区分|XSD数|要素|属性の組|親子|親子孫|既定値宣言|','|---|---:|---:|---:|---:|---:|---:|']
    for name,item in index['xsd'].items():
        c=sum(map(Counter,item['counts'].values()),Counter())
        lines.append(f"|{name}|{len(item['files'])}|{c['elements']:,}|{c['attrs']:,}|{c['edges']:,}|{c['triples']:,}|{c['declared_defaults']:,}|")
    lines+=['','規定XSDの公式配布先はこの環境から接続時に403。補助資料として ECMA-376 第5版の両XSD群を使用。明示パスの重複を除いた構造索引は対象版の不一致、ワイルドカードや順序・出現回数などの制約を含めた全面的なXSD適合検査にはならない。入力での出現率や既定値宣言数を実装率に換算しない。','',
        '## 再検証','',
        '[規約](../../docs/semantics/protocol.md)・[独立審査と反例](review.md)・[運用](../../docs/agent-workflow.md)・[統合記録](semantics.json)。',
        'この版の原本と証跡で python3 tools/harness/semantics.py --claim evidence/semantic-fix/semantics.json W42 X34 X35 P36 P37 P38 P39 を実行する。別の版では候補を再作成し、独立審査後に試験を再実行する。成否確認に使うWASMは target/ooxml-release/site/engine.wasm。','',
        '対象 WASM の SHA-256 は `'+run['wasm']+'`。']
    return '\n'.join(lines)+'\n'


if __name__=='__main__':
    (HERE/'README.md').write_text(results(),encoding='utf-8')
