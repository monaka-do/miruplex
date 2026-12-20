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
    lines=['# 共通OOXML解析エンジンの再監査','',
        f'ISO/IEC 29500-1:2026 の本文を直接根拠とした意味規則は、実装 {ratio(a["implemented"],a["total"])}、検証 {ratio(a["verified"],a["total"])}。対応箇所を限定した登録条件の割合であり、全規格の適合率・文書の表示成功率・一般公開の承認には使えない。','',
        '対象は共通版だけ。本文節・XSDの宣言・製品側の期待を区別した。実装は対象条件を満たす経路を確認したもの。検証はそのうち、対応する試験の内容を独立に確認して今回の実行で合格したもの。どちらも同じ分母で、部分対応、一律拒否、根拠不足、未実装は加点しない。','',
        '## 先に対処する箇所','',
        '1. PowerPoint の継承は9条件中3実装、検証0。P36〜39では空の図形プロパティ、形状・塗り、マスターの文字、最終表示を個別に直す。P05・P10・P41は継承元のみ、競合、直接指定を外す対照を加える。',
        '2. Excel X34 はセル番地の省略、Word W42 は結合幅による列の暗黙追加を復元する。正常入力の境界と上限超過の拒否を対にする。',
        '3. 実装済み・未検証の条件について、Wordは節間の上下部品、Excelは省略時の表示・行列書式、PowerPointはレイアウト・マスター・テーマの参照を優先して対照を追加する。','',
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
        '本文からの候補探索は discovery.py。キーワードに反応した節を discovery.json に保存した。候補がない節に該当規則がある場合や、用語説明や例を拾う場合があるため、人手で規定性を判断するまでは実装率の分母にしない。','',
        '|区分|XSD数|要素|属性の組|親子|親子孫|既定値宣言|','|---|---:|---:|---:|---:|---:|---:|']
    for name,item in index['xsd'].items():
        c=sum(map(Counter,item['counts'].values()),Counter())
        lines.append(f"|{name}|{len(item['files'])}|{c['elements']:,}|{c['attrs']:,}|{c['edges']:,}|{c['triples']:,}|{c['declared_defaults']:,}|")
    lines+=['','規定XSDの公式配布先はこの環境から接続時に403。補助資料として ECMA-376 第5版の両XSD群を使用。明示パスの重複を除いた構造索引は対象版の不一致、ワイルドカードや順序・出現回数などの制約を含めた全面的なXSD適合検査にはならない。入力での出現率や既定値宣言数を実装率に換算しない。','',
        '## 再検証','',
        '[規約](../../docs/semantics/protocol.md)・[独立審査と反例](review.md)・[運用](../../docs/agent-workflow.md)・[統合記録](semantics.json)。',
        'この版の原本と証跡で python3 tools/harness/semantics.py --claim evidence/semantics/semantics.json C01 を実行する。別の版では候補を再作成し、独立審査後に試験を再実行する。成否確認に使うWASMは target/ooxml-release/site/engine.wasm。','',
        '対象 WASM の SHA-256 は `'+run['wasm']+'`。']
    return '\n'.join(lines)+'\n'


if __name__=='__main__':
    (HERE/'README.md').write_text(results(),encoding='utf-8')
