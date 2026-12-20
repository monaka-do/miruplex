"""Generate the review workbook from an accepted local run (XlsxWriter)."""
from pathlib import Path
import json
import sys
from collections import Counter, defaultdict
import xlsxwriter

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
sys.path.insert(0,str(ROOT/'tools'))
from harness.semantics import AXES, DOC, evidence

names={'word':'Word','excel':'Excel','pptx':'PowerPoint','shared':'共通層','all':'合計'}
forms=dict(zip('WXPC',names.values()))
axes={**AXES,'iso':'意味規則 ／ 本文根拠','part1_scope':'意味規則 ／ 補完を含む','all':'5軸すべて','meaning':'意味規則 ／ 未照合を含む'}
states={'full':'実装','partial':'部分','unknown':'未確認','none':'未実装'}
categories={'S':'構造','D':'省略','R':'参照','I':'継承','V':'表示'}
def classified(row):
    return next(prefix for prefix in ('ISO','XSD','製品') if row['note'].startswith(prefix))


def write(out):
    rows,run=evidence(HERE/'semantics.json')
    verified=set(run['verified'])
    index=json.loads((DOC/'index.json').read_text())
    discovery=json.loads((HERE/'discovery.json').read_text())
    link=defaultdict(list)
    for key,r in rows.items():
        for ref in r['clause'].split(','):
            link[ref].append(key)
    book=xlsxwriter.Workbook(str(out),{'strings_to_urls':False,'strings_to_formulas':False})
    def fmt(**props):
        return book.add_format({'font_name':'Yu Gothic','font_size':10,'font_color':'#173247','valign':'vcenter',**props})
    navy='#173247'
    accent='#086F6D'
    hero=fmt(bg_color=navy,font_color='white',bold=True,font_size=15,indent=1)
    caption=fmt(bg_color='#E7F1F5',font_color=navy,text_wrap=True,indent=1)
    label=fmt(bg_color=accent,font_color='white',bold=True,align='center')
    warn=fmt(font_color='#9C401B',bg_color='#FEEDDE',bold=True)
    good=fmt(font_color='#075950',bg_color='#D9F3EA',bold=True)
    cell={}
    for kind in ('text','num','pct','title'):
        for even in (0,1):
            cell[kind,even]=fmt(bg_color=('#F1F6F9' if even else '#FFFFFF'),text_wrap=True,
              align=('center' if kind in ('pct','num') else 'left'),indent=(0 if kind in ('pct','num') else 1),
              num_format=('0.0%' if kind=='pct' else 'General'),bold=(kind=='title'))
    def sheet(title,head,sub,columns,widths,freeze=1):
        sh=book.add_worksheet(title)
        sh.hide_gridlines(2)
        sh.set_tab_color(accent if title in ('集計','条件台帳') else '#67869D')
        sh.set_zoom(90)
        for j,w in enumerate(widths): sh.set_column(j,j,w)
        last=len(widths)-1
        sh.merge_range(0,0,0,last,head,hero)
        sh.merge_range(1,0,1,last,sub,caption)
        sh.set_row(0,37);sh.set_row(1,46);sh.set_row(2,27)
        sh.write_row(2,0,columns,label)
        sh.freeze_panes(3,freeze)
        sh.set_landscape();sh.fit_to_pages(1,0);sh.repeat_rows(0,2)
        return sh
    def line(sh,i,values,height=25,pct=()):
        sh.set_row(i,height)
        for j,x in enumerate(values):
            typ='pct' if j in pct and x is not None else 'num' if isinstance(x,(int,float)) else 'title' if j==0 else 'text'
            sh.write(i,j,x if x is not None else '—',cell[typ,i%2])
    sh=sheet('集計','Miruplex   /   OOXML 共通版  ·  実装と検証',
             'ISO/IEC 29500-1:2026 を基準に登録した条件の割合。XSD・製品期待・未照合を別掲。全規格の適合率ではありません。意味規則は構造を除く4軸です。検証率の分母にも未実装を含めます。',
             ['対象','集計範囲','条件数','実装数','実装率','検証数','検証率','実装済・未検証','未実装等'],[19,35,11,11,13,11,13,20,14],2)
    i=3
    for axis in ('iso','part1_scope','meaning','all',*AXES):
        for form in ('all','word','excel','pptx','shared'):
            item=run['summary'][form][axis]
            n,a,v=item['total'],item['implemented'],item['verified']
            line(sh,i,[names[form],axes[axis],n,a,a/n if n else None,v,v/n if n else None,a-v,n-a],27,(4,6))
            i+=1
    sh.autofilter(2,0,i-1,8)
    for col,color in [(4,'#C2DDD8'),(6,'#BFD6F2')]:
        sh.conditional_format(3,col,i-1,col,{'type':'data_bar','bar_color':color,'min_type':'num','min_value':0,'max_type':'num','max_value':1})
    sh=sheet('条件台帳','01    /    条件ごとの判定',
             '「検証」は共通版で条件に対応する照合まで到達したもの。部分対応・未確認・対照不足は加点しません。根拠と行番号は監査時の版に固定しています。',
             ['ID','対象','軸','実装','検証','根拠','区分','節番号','対象XML','期待する動作','制約・対照','実装箇所','試験'],[10,17,13,12,12,11,17,23,34,51,60,47,49],2)
    for i,(k,r) in enumerate(rows.items(),3):
        line(sh,i,[k,forms[k[0]],categories[r['axis']],states[r['impl']],'確認済' if k in verified else '未加点',
            classified(r),r['profile'],r['clause'],r['xml'],r['rule'],r['note'],r['code'].replace(',', '\n'),r['test'].replace(',', '\n')],99)
    sh.autofilter(2,0,i,12)
    for text,style in [('未加点',warn),('確認済',good)]:
        sh.conditional_format(3,4,i,4,{'type':'text','criteria':'containing','value':text,'format':style})
    sh=sheet('再現試験','02    /    現行版で再現する不一致',
             '正常な対照と問題例を共通版のWASMで実行。既知の拒否を検出する試験が成功しても、対応済みの件数には含めません。',
             ['形式','管理番号','監査ID','最小条件','正しい結果・判定','観測','優先して確認する差'],[18,14,19,38,40,20,43])
    for i,values in enumerate([
      ['PowerPoint','CT-176','P05・P34〜39','タイトルと副題の p:spPr が空','レイアウトを参照し、2つの文字を正しい位置に表示','broken','形状・塗り、文字スタイル、直接指定の優先。専用版は判定外'],
      ['Word','CT-177','W42','1列の表に gridSpan=2','列を補って2列結合のABを表示','broken','2列宣言なら成功。途中の列や上限の扱いも検査'],
      ['Excel','CT-178','X34','行内の連続する2セルで番地を省略','A1に1、B1に2を表示','unsupported','明示なら成功。明示番地直後の省略も検査']],3):line(sh,i,values,77)
    sh=sheet('XSD構造','03    /    XSD の宣言と構造パス',
             'ECMA-376 第5版の補助資料。指定された組み合わせを重複排除。既定値宣言は属性宣言の数で別集計です。いずれも実装や実行の証明にはなりません。',
             ['区分','モジュール','要素','属性の組','親子','親子孫','パス計','既定値宣言'],[19,48,14,14,14,14,15,17])
    i=3
    for ed,entry in index['xsd'].items():
        for module,counts in [('全モジュール',sum(map(Counter,entry['counts'].values()),Counter())),*sorted(entry['counts'].items())]:
            nums=[counts.get(k,0) for k in ('elements','attrs','edges','triples')]
            line(sh,i,[ed,module,*nums,sum(nums),counts['declared_defaults']]);i+=1
    sh.autofilter(2,0,i-1,7)
    sh=sheet('節索引','04    /    調査範囲と未照合の節',
             'Part 1 の節番号候補。右端は省略 D、継承 I、参照 R、表示 V の関連語があった調査候補です。候補が空の節にも該当する規則があり得ます。',
             ['章','節番号','IDの有無','対応する条件','参照数','調査候補'],[11,21,18,65,12,18])
    for i,ref in enumerate(index['sections'],3):
        ids=link.get(ref,[])
        line(sh,i,[int(ref.split('.')[0]),ref,('参照あり' if ids else '未紐付け'),'  '.join(ids),len(ids),'  '.join(discovery[ref])],29 if len(ids)<9 else 65)
    sh.autofilter(2,0,i,5)
    sh=sheet('読み方','05    /    分母・限界・再検証',
             '規格の項目と、表示や安全のため製品側で判断した条件は分けて扱います。今回の結果はこの共通エンジンの監査対象版に限ります。',
             ['項目','説明'],[29,113])
    for i,vals in enumerate([
      ['本文根拠','各行の期待値を Part 1 に直接紐付けた意味規則のみ。ISO の網羅率や適合性認証を示すものではありません。'],
      ['補完を含む','本文のほかXSD・製品側の期待を含め、Other を除くもの。未照合を含む行では Other も分母に残しています。'],
      ['5軸','Sは構造。意味規則はD（省略と既定）、I（継承と優先）、R（参照）、V（表示）。各条件に主軸を1つ付け、共通層は一度だけ加算。'],
      ['実装率','対象範囲で共通版に実装を確認した条件数 ÷ 登録条件数。部分対応・一律拒否・根拠不足は未加点。'],
      ['検証率','実装済みかつ今回の対応試験で確認できた条件数 ÷ 登録条件数。検証は有限個の例で、全入力や全画素での一致は保証しません。'],
      ['区分','Both は Strict と Transitional の対象語彙。ファイル全体の構文適合とは別。Other は Part 2 または3の本文未照合。Part 4 の網羅判定も対象外です。'],
      ['調査範囲',f'本文索引の{len(index["sections"]):,}節候補のうち {len(link)} 節に条件IDあり。残りを未実装とみなしません。実資料12件は引き続き保留。'],
      ['再現','tools/verify.py と tools/harness/semantics.py を使用。試験や実装の変更時は今回の根拠が失効します。'],
      ['WASM SHA-256',run['wasm']],['監査基準 SHA-256',run['baseline']]],3):line(sh,i,vals,52)
    book.close()
    print('sheets 6, conditions',len(rows),'linked section numbers',len(link))
if __name__=='__main__':
    write(sys.argv[1])
