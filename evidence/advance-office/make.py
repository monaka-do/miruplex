"""Create editable reports from the approved comparison. No engine output as input to rendering."""
import json
from datetime import datetime
from pathlib import Path
from io import BytesIO
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH as Align
from docx.shared import Pt,Mm,RGBColor
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import PP_ALIGN
from pptx.util import Pt as Point
from pptx.dml.color import RGBColor as Color
from pptx.oxml.ns import qn as tag
import xlsxwriter

HERE=Path(__file__).resolve().parent
E=HERE.parent/'advance'
D=HERE/'files'
d=json.loads((E/'controls/fidelity.json').read_bytes())
checks=d['checks']
a,b=d['before'],d['after']
assert d['comparable'] and len(checks)==13 and sum(t['before'] for t in checks)==6 and all(t['after'] for t in checks)
assert [t['total']['Q'] for t in (a,b)]==[2,19] and a['total']['D']==b['total']['D']==34
assert b['rc0']['D']==439 and b['rc0']['N']==577
kinds={'word':'Word','pptx':'PowerPoint','excel':'Excel'}
navy,sea,white,paper,rust,slate='132E47','006A60','FFFFFF','EAF4F2','A24022','415B70'
stamp=datetime.fromisoformat(json.loads((E/'idqa-proposal.json').read_bytes())['created']).replace(tzinfo=None)
name='Miruplex-Advance'
def save(obj,ext):
    buf=BytesIO()
    if ext=='xlsx':
        buf=obj
    else:
        c=obj.core_properties
        c.title='Miruplex　OOXML重点検証報告'
        c.author=c.last_modified_by='Miruplex'
        c.created=c.modified=stamp
        obj.save(buf)
    with ZipFile(buf) as z,ZipFile(D/(name+'.'+ext),'w') as out:
        for path in sorted(z.namelist()):
            out.writestr(ZipInfo(path),z.read(path),compress_type=ZIP_DEFLATED)

def word():
    doc=Document()
    sec=doc.sections[0]
    sec.page_width,sec.page_height=Mm(210),Mm(297)
    sec.left_margin=sec.right_margin=Mm(22)
    sec.top_margin=sec.bottom_margin=Mm(26)
    sec.header_distance=sec.footer_distance=Mm(12)
    normal=doc.styles['Normal']
    normal.font.name='Noto Sans CJK JP'
    normal.element.rPr.rFonts.set(qn('w:eastAsia'),'Noto Sans CJK JP')
    normal.font.size=Pt(11)
    def line(t,size=11,fg=navy,bold=False,gap=3,after=4,new=False,p=None,align=Align.LEFT):
        if p is None:p=doc.add_paragraph()
        p.alignment=align
        pf=p.paragraph_format
        pf.space_before=Pt(gap)
        pf.space_after=Pt(after)
        pf.line_spacing=1.2
        if new:pf.page_break_before=True
        r=p.add_run(t)
        r.bold=bold
        r.font.size=Pt(size)
        r.font.color.rgb=RGBColor.from_string(fg)
    for part,t,align in [(sec.header,'MIRUPLEX     /     ENGINEERING REPORT                                    OOXML',Align.LEFT),
                         (sec.footer,'新エンジン評価　　合成資料による検証　　／　　rebuild-advance',Align.RIGHT)]:
        p=part.paragraphs[0]
        p.style='Normal'
        line(t,9,sea,True,0,0,p=p,align=align)
    def heading(t):
        line(t,14,sea,True,14,6)
    def table(rows,widths):
        tab=doc.add_table(rows=len(rows),cols=len(widths))
        tab.style='Light Shading Accent 1'
        for col,w in zip(tab.columns,widths):
            col.width=Mm(w)
            for c in col.cells:c.width=Mm(w)
        tab.rows[0]._tr.get_or_add_trPr().append(OxmlElement('w:tblHeader'))
        for i,row in enumerate(rows):
            for j,t in enumerate(row):
                line(t,10,sea if i==0 else navy,i==0 or j==0,2,2,p=tab.cell(i,j).paragraphs[0],
                     align=Align.LEFT if j==0 else Align.CENTER)
    line('01     /     検証結果',10,sea,True,0,8)
    line('図形の配置とセルの折り返しが改善',21,navy,True,0,10)
    line('仕様に基づく13項目のうち、新たに7項目に合格しました。',13,sea,True)
    line('同じ34要素で、構造と外観が両方一致したのは2件から19件に増えました。')
    line('残る15件はいずれもWordの段落です。次は本文の文字位置を優先します。')
    heading('仕様に基づく対照の結果')
    table([['形式','対象数','変更前','変更後','新規合格'],['Word','2','2','2','0'],
           ['PowerPoint','6','1','6','5'],['Excel','5','3','5','2'],['合計','13','6','13','7']],[47,26,31,31,30])
    line('ISO/IEC 29500-1:2026 と原文から定めた13項目に限った結果です。',10,slate,False,8)
    heading('同じ34要素で比べた表示と再現性')
    line('表示を確認した要素は両版とも34件です。構造が一致した要素は29件から')
    line('34件に、外観も一致した要素は2件から19件に増えました。',gap=0)
    line('両方の一致率　　5.88%   →   55.88%　　　50.00ポイント改善',13,sea,True,8)
    heading('読み込みの判定')
    line('初版10文書のうち厳密解析で表示したのは6件、表示要素は439 / 577です。')
    line('残りはWordの描画番号重複2件と未対応のグラフ2件でした。')
    line('Wordの試験互換で表示できた138要素は、厳密表示の集計から除きました。')
    line('02     /     形式別の検証',10,sea,True,0,8,True)
    line('次に直すのはWordの本文位置',21,navy,True,0,9)
    line('段落の文字位置、図形の余白、セルの折り返しを原文と照合しました。')
    heading('Word　　文字の起点が左右に4 pxずれる')
    line('本文16段落のうち、左揃え14件と右揃え1件で文字の起点が4 pxずれました。')
    line('先頭段落は期待値120 pxに対して124 pxでした。長い3段落には横圧縮も残ります。')
    line('描画番号の重複は厳密解析で拒否し、明示した試験モードでのみ調整しました。')
    line('2文書の画像10出現を含む138要素を確認し、原本は変更していません。')
    heading('PowerPoint　　文字の余白と外側の影を反映')
    line('全12図形で構造と外観が一致しました。影を図形ごとに無効にすると、')
    line('10図形で画素が変化しました。残りの2図形は描画指示まで確認しました。',gap=0)
    heading('Excel　　列幅に合わせて文字を分割')
    line('B3〜B7の5セルは全て2行になり、列幅を狭くすると2〜3行になりました。')
    line('保存値のない式は下線付きの「未計算」と表示し、再計算は行いません。')
    heading('今回の判定範囲')
    line('構造と外観は、合成3文書を同じChromium環境で測りました。')
    line('文字位置の許容差は1 pxです。Office実機との一致は未確認です。')
    line('既存の183規則は実装121件、検証95件で前回と同じです。')
    line('実資料12件の検証は保留中です。公開の可否は別に判断します。',11,rust,True,9)
    save(doc,'docx')

def excel():
    buf=BytesIO()
    book=xlsxwriter.Workbook(buf,{'in_memory':True})
    book.set_properties({'title':'Miruplex　検証明細','author':'Miruplex','created':stamp})
    styles={}
    def style(bg,fg=navy,sz=10,bold=False,align='left',wrap=False):
        key=(bg,fg,sz,bold,align,wrap)
        if key not in styles:
            styles[key]=book.add_format(dict(font_size=sz,font_color='#'+fg,bg_color='#'+bg,
                                            bold=bold,align=align,valign='vcenter',text_wrap=wrap))
        return styles[key]
    def banner(sheet,i,title,n,color=navy):
        sheet.set_row(i,32)
        sheet.merge_range(i,0,i,n-1,title,style(color,white,13,True))
    def setup(key,widths,title,fields,rows,landscape=True):
        s=book.add_worksheet(key)
        if landscape:s.set_landscape()
        s.fit_to_pages(1,1)
        s.set_paper(9)
        s.print_area(0,0,rows-1,len(fields)-1)
        s.set_margins(0.25,0.25,0.4,0.4)
        for n,w in enumerate(widths):s.set_column(n,n,w)
        banner(s,0,title,len(widths))
        s.set_row(1,25)
        s.write_row(1,0,fields,style(sea,white,10,True,'center'))
        return s
    def formula(s,i,c,first,total,fmt):
        col=chr(65+c)
        s.write_formula(i,c,f'=SUM({col}{first}:{col}{i})',fmt,total)
    def stripe(i):return paper if i%2==0 else white
    s=setup('概要',[24,15,15,15,15,15,49],'01     MIRUPLEX    /    OOXML 重点検証　　結果の概要',
            ['形式','対照数','合格・前','合格・後','新規合格','表示要素','改善した点と残る差'],17)
    for i,(k,n,old,new,note) in enumerate([('word',2,2,2,'番号の重複を拒否。試験互換は別に評価'),('pptx',6,1,6,'図形の内余白、配置、影を反映'),
                                          ('excel',5,3,5,'折り返しと列幅変更時の再分割を確認')],2):
        s.set_row(i,32)
        s.write(i,0,kinds[k],style(stripe(i),navy,11,True))
        for c,v in enumerate([n,old,new,new-old,b['groups'][k]['D']],1):
            s.write(i,c,v,style(stripe(i),sea if c in (3,4) else navy,11,c in (3,4),'center'))
        s.write(i,6,note,style(stripe(i),slate,10,False,'left',True))
    def total(i,label,first,values,note):
        s.set_row(i,28)
        s.write(i,0,label,style(navy,white,11,True))
        for c,num in enumerate(values,1):formula(s,i,c,first,num,style(navy,white,11,True,'center'))
        s.write(i,6,note,style(navy,white,10,True))
    total(5,'合計',3,[13,6,13,7,34],'対象は事前に固定した13項目')
    banner(s,6,'同じ34要素の比較　　構造と外観の両方が一致した数は 2 → 19',7,sea)
    s.set_row(7,24)
    s.write_row(7,0,['形式','表示数','構造・前','構造・後','一致・前','一致・後','観測した内容'],style(slate,white,10,True,'center'))
    for i,(k,note) in enumerate([('word','15段落で文字の起点が4 pxずれる'),('pptx','12図形中10図形で影の画素差を確認'),('excel','B3〜B7は全て2行に折り返し')],8):
        o,t=a['groups'][k],b['groups'][k]
        s.set_row(i,28)
        s.write(i,0,kinds[k],style(stripe(i),navy,11,True))
        for c,val in enumerate([t['D'],o['S'],t['S'],o['Q'],t['Q']],1):
            s.write(i,c,val,style(stripe(i),sea if c==5 else navy,11,c==5,'center'))
        s.write(i,6,note,style(stripe(i)))
    total(11,'合計',9,[34,29,34,2,19],'一致率　5.88% → 55.88%')
    for i,t in enumerate(['構造・外観の判定は合成資料3件に限定。ISO/IEC 29500全体の準拠率は未算出です。',
             '厳密表示は初版10文書のうち6件で、表示要素は439 / 577。Wordの試験互換は別集計です。',
             '既存の規則台帳は183件のうち実装121件、検証95件です。今回の13項目は加算していません。',
             '「仕様対照」と「要素明細」では 1 が合格、0 が未達を表します。集計行は保存値付きのSUM式です。',
             'Office実機の再現性と実資料12件は未検証です。'],12):
        s.set_row(i,25)
        s.merge_range(i,0,i,6,t,style(stripe(i),rust if i==16 else slate,10,i==16))
    s=setup('仕様対照',[10,20,33,10,10,78],'02     仕様に基づく13対照　　1 = 合格　／　0 = 未達',
            ['ID','形式','項目','前','後','確認内容'],16)
    for i,v in enumerate(checks,2):
        s.set_row(i,39)
        j=v['id']
        row=[j,{'P':'PowerPoint','W':'Word','X':'Excel'}[j[0]],v['name'],int(v['before']),int(v['after']),v['basis']]
        for c,x in enumerate(row):
            s.write(i,c,x,style(stripe(i),rust if c==3 and not x else sea if c==4 else navy,10,
                                 c in (0,3,4),'center' if c in (0,3,4) else 'left',c in (2,5)))
    s.set_row(15,28)
    s.merge_range(15,0,15,2,'合格数　／　全13項目',style(navy,white,11,True))
    for c,n in [(3,6),(4,13)]:formula(s,15,c,3,n,style(navy,white,11,True,'center'))
    s.write(15,5,'新たに合格した7項目はPowerPointが5件、Excelが2件。',style(navy,white,10,True))
    s=setup('要素明細',[17,23,8,8,8,8,8,8,27],'03     描画の検算　　34要素　／　1 = 一致　　0 = 不一致',
        ['形式','出現ID','構造前','構造後','外観前','外観後','一致前','一致後','変更後の差'],37,False)
    for i,(old,new) in enumerate(zip(a['rows'],b['rows'],strict=True),2):
        assert old['id']==new['id']
        s.set_row(i,18)
        row=[kinds[new['kind']],new['id']]+[int(v[t]) for t in 'SVQ' for v in (old,new)]+['・'.join(new['structure']+new['visual']) or 'なし']
        for c,v in enumerate(row):
            fg=rust if (c==7 and not v) or (c==8 and v!='なし') else sea if c==7 else navy
            s.write(i,c,v,style(stripe(i),fg,9,c==7,'center' if c in range(2,8) else 'left'))
    s.set_row(36,22)
    s.merge_range(36,0,36,1,'合計　／　34要素',style(navy,white,10,True))
    for c,n in enumerate([29,34,2,19,2,19],2):formula(s,36,c,3,n,style(navy,white,10,True,'center'))
    s.write(36,8,'未達 15件',style(navy,white,10,True))
    book.close()
    save(buf,'xlsx')

def powerpoint():
    deck=Presentation()
    deck.slide_width,deck.slide_height=Point(960),Point(540)
    def box(x,y,w,h,bg,text='',size=14,fg=white,bold=False,m=16):
        sp=slide.shapes.add_shape(MSO_SHAPE.RECTANGLE,*map(Point,(x,y,w,h)))
        sp.fill.solid()
        sp.fill.fore_color.rgb=Color.from_string(bg)
        sp.line.fill.background()
        if not text:return
        ref=sp._element.xpath('./p:style/a:fontRef/a:schemeClr')[0]
        ref.tag=tag('a:srgbClr')
        ref.set('val',fg)
        tf=sp.text_frame
        tf.margin_left=Point(m)
        p=tf.paragraphs[0]
        p.alignment=PP_ALIGN.LEFT
        for i,line in enumerate(text.splitlines()):
            if i:p.add_line_break()
            r=p.add_run()
            r.text=line
            r.font.size=Point(size)
            r.font.bold=bold
    def page(no,title,footer):
        nonlocal slide
        slide=deck.slides.add_slide(deck.slide_layouts[6])
        box(0,0,960,540,paper)
        box(0,0,960,41,navy,f'MIRUPLEX      /      OOXML     +     REBUILD ADVANCE                                         0{no}    /    04',12,'99E1D2',True,40)
        box(0,41,960,77,navy,title,27,white,True,40)
        box(0,493,960,47,navy,footer,13,white,False,40)
    slide=None
    page(1,'重点13項目のうち、新たに7項目に合格','ISO/IEC 29500-1:2026 と原文を基準に、合成資料の挙動を確認。規格全体の準拠率は未算出。')
    for i,(title,val,desc,color) in enumerate([
      ('仕様に基づく対照','13 / 13','変更前は6項目に合格',sea),
      ('構造と外観の一致','19 / 34','変更前は2要素が一致',sea),
      ('Wordの位置ずれ','15 段落','左右に4 pxの差が残る',rust)]):
        x=40+i*300
        box(x,151,280,45,color,title,16,white,True)
        box(x,196,280,96,white,val,32,color,True)
        box(x,292,280,55,white,desc,15,slate)
    box(40,374,880,86,navy,'PowerPointの図形とExcelのセルで改善を確認。\n次はWordの段落境界と文字の起点を修正する。',19,white,True,22)
    page(2,'改善したのはPowerPointの5項目とExcelの2項目','合格数は変更前と変更後を同じ基準で集計。Wordの試験互換や未計算の表示文言は加点していない。')
    for i,(title,val,note,col) in enumerate([
        ('PowerPoint','1 / 6   →   6 / 6','余白の省略と明示ゼロを区別し、文字を上下に配置。\nテーマから継承する影と直接指定を反映した。',sea),
        ('Excel','3 / 5   →   5 / 5','B3〜B7を各2行に折り返し、狭い列では再分割。\n保存値がない式には下線付きの「未計算」を表示。',sea),
        ('Word','2 / 2   →   2 / 2','重複番号は厳密解析で拒否。ヘッダーとフッターに\n同じ関係番号があっても画像を取り違えない。',slate)]):
        y=147+i*112
        box(40,y,161,96,col,title,17,white,True)
        box(201,y,195,96,white,val,18,col,True)
        box(396,y,524,96,white,note,16,navy,False,18)
    page(3,'構造と外観の一致率は5.88%から55.88%へ','3文書の同じ34要素を比較。文字位置の許容差は1 px。横圧縮は外観の不一致に含めた。')
    for i,(label,count,ratio,color) in enumerate([('変更前',2,'5.88%',slate),('変更後',19,'55.88%',sea)]):
        y=152+i*83
        box(40,y,115,61,white,label,17,color,True)
        w=530*count/34
        box(155,y,w,61,color)
        box(155+w,y,530-w,61,'D1E3E3')
        box(685,y,235,61,white,f'{count} / 34      {ratio}',19,color,True)
    for i,(title,values,col) in enumerate([('Word','1 / 16   →   1 / 16',rust),('PowerPoint','0 / 12   →   12 / 12',sea),('Excel','1 / 6   →   6 / 6',sea)]):
        x=40+300*i
        box(x,331,280,44,col,title,15,white,True)
        box(x,375,280,74,white,values,21,col,True)
    page(4,'Wordの文字位置と横圧縮が残る課題','基準環境で15区分・45チェックに合格。Office実機と実資料12件の検証、公開判定は保留。')
    box(40,150,424,51,rust,'次の修正対象　／　Word本文',18,white,True)
    box(40,201,424,168,white,'左揃え14段落、右揃え1段落に位置差。\n先頭段落の期待値は120 px、実測は124 px。\n長い3段落では文字の横圧縮も確認した。',16,navy)
    box(482,150,438,51,sea,'読み込みと試験互換の区別',18,white,True)
    box(482,201,438,168,white,'厳密表示は初版10文書のうち6文書。\n表示したのは全577要素のうち439要素。\nWordの試験互換で表示した138要素は別集計。',16,navy)
    box(40,398,880,63,navy,'既存の183規則は実装121件、検証95件。今回の13項目とは分けて評価する。',17,white,True,20)
    save(deck,'pptx')

if __name__=='__main__':
    word()
    excel()
    powerpoint()
