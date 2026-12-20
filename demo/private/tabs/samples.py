"""Fictional Q2 management pack. Generate native Office documents, not renderings."""
from datetime import datetime
from io import BytesIO
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED
from xml.etree import ElementTree as ET

import docx
from docx.shared import Pt, Mm, RGBColor
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from PIL import Image, ImageDraw
import pptx
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION
from pptx.enum.shapes import MSO_SHAPE
from pptx.util import Pt as Point
from pptx.dml.color import RGBColor as Color
import xlsxwriter

NAVY, TEAL, GOLD, PAPER, WHITE = '15344B','08796D','EF994B','E6F3EF','FFFFFF'
FONT = 'Noto Sans CJK JP'
STORES = ('港中央','駅前','青葉台')
MONTHS = ('4月','5月','6月')
DATA = (((520,490),(380,390),(300,280)),
        ((560,600),(430,420),(330,350)),
        ((630,700),(480,500),(370,390)))
PLAN, ACTUAL = zip(*[tuple(map(sum, zip(*month))) for month in DATA])
assert PLAN == (1200,1320,1480) and ACTUAL == (1160,1370,1590)
DATE = datetime(2026,7,7)
NAMES = {'docx':'営業報告書', 'xlsx':'店舗別予実管理', 'pptx':'経営会議資料'}


def normalize(data):
    """Remove volatile timestamps, including the chart workbook in the deck."""
    out = BytesIO()
    with ZipFile(BytesIO(data)) as src, ZipFile(out, 'w') as dst:
        for name in sorted(src.namelist()):
            content = src.read(name)
            if name.endswith('.rels'):
                assert all(link.get('TargetMode') != 'External' for link in ET.fromstring(content))
            if name.endswith('.xlsx'):
                content = normalize(content)
            if name == 'docProps/core.xml':
                import re
                content = re.sub(rb'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ', b'2026-07-07T00:00:00Z', content)
            dst.writestr(ZipInfo(name),content,compress_type=ZIP_DEFLATED)
    return out.getvalue()


def brand(seal=False):
    image = Image.new('RGB',(360,120), '#'+(PAPER if seal else NAVY))
    pen = ImageDraw.Draw(image)
    for x,h,c in [(24,46,TEAL),(54,66,'40B9A6'),(84,82,GOLD)]:
        pen.rounded_rectangle((x,100-h,x+20,100),4,fill='#'+c)
    pen.text((134,53), 'Q2  /  2026' if seal else 'MINATO', fill='#'+(TEAL if seal else WHITE),
             anchor='lm',font_size=34 if seal else 46)
    pen.text((136,87), 'SALES REVIEW' if seal else 'R O A S T E R S',fill='#'+(NAVY if seal else PAPER),
             anchor='lm',font_size=22)
    out = BytesIO()
    image.save(out,format='PNG')
    return BytesIO(out.getvalue())


def flow():
    """Original floor plan legend for the counter pilot."""
    img=Image.new('RGB',(1200,210),'#'+PAPER)
    pen=ImageDraw.Draw(img)
    for x,w,c,label in [(25,290,NAVY,'01   ORDER'),(455,290,TEAL,'02   PREP'),(885,290,NAVY,'03   PICK UP')]:
        pen.rounded_rectangle((x,40,x+w,170),14,fill='#'+c)
        pen.text((x+w//2,105),label,anchor='mm',font_size=37,fill='white')
    for x in (330,760):
        pen.polygon([(x,95),(x+65,95),(x+65,75),(x+108,105),(x+65,135),(x+65,115),(x,115)],fill='#'+GOLD)
    out=BytesIO()
    img.save(out,format='PNG')
    return BytesIO(out.getvalue())


def word():
    d = docx.Document()
    # Keep only the settings needed by this report. Template defaults contain foreign XML.
    settings=d.settings.element
    for child in list(settings):
        if child.tag != qn("w:defaultTabStop"):
            settings.remove(child)
    sec = d.sections[0]
    sec.page_width,sec.page_height = Mm(210), Mm(297)
    sec.top_margin,sec.bottom_margin = Mm(32),Mm(31)
    sec.left_margin = sec.right_margin = Mm(21)
    style = d.styles['Normal']
    style.font.name,style.font.size = FONT,Pt(10)
    style.element.rPr.rFonts.set(qn('w:eastAsia'),FONT)
    for key,sz,c in [('ReportTitle',18,NAVY),('SectionTitle',13,TEAL),('Label',9,TEAL),('Key',12,TEAL)]:
        st=d.styles.add_style(key,docx.enum.style.WD_STYLE_TYPE.CHARACTER)
        st.font.color.rgb, st.font.size = RGBColor.from_string(c), Pt(sz)
    def line(text, bold=False, size=10, p=None):
        if p is None:
            p=d.add_paragraph()
        r=p.add_run(text)
        if bold:
            r.bold=True
        r.style={9:'Label',11:'Key',12:'Key',13:'SectionTitle',18:'ReportTitle'}.get(size)
        return p
    def heading(text,level):
        p=line(text,True,18 if level==0 else 13)

        lvl=OxmlElement('w:outlineLvl')
        lvl.set(qn('w:val'),str(level))
        p._p.get_or_add_pPr().append(lvl)
    def table(rows,widths,merges=()):
        t=d.add_table(rows=len(rows),cols=len(widths))
        t.style='Light Shading Accent 1'

        for col,w in zip(t.columns,widths):
            col.width=Mm(w)
            for cell in col.cells:
                cell.width=Mm(w)
        for x,y,u,v in merges:
            t.cell(x,y).merge(t.cell(u,v))
        t.rows[0]._tr.get_or_add_trPr().append(OxmlElement('w:tblHeader'))
        for i,row in enumerate(rows):
            for j,value in enumerate(row):
                if value is None:
                    continue
                cell=t.cell(i,j)
                line(value,i==0 or j==0,p=cell.paragraphs[0])
    for area,label,seal in [(sec.header,'港町ロースタリー　／　営業企画部',False),
                            (sec.footer,'社内用　・　営業会議　2026年7月7日',True)]:
        p=area.paragraphs[0]
        p.style="Normal"
        p.add_run().add_picture(brand(seal),width=Mm(30))
        line('　　'+label,True,9,p)
    heading('第2四半期　直営店の営業報告',0)
    p=line('売上は4,120万円、計画比103.0%。', True,12)
    line('　4月の未達を5月に取り戻し、6月は3店舗すべてが計画を上回りました。',p=p)
    heading('01　月別の予算と実績（万円）',1)
    table([('対象月','計画','実績','差額','達成率')]+[
        (m,f'{a:,}',f'{b:,}',f'{b-a:+,}',f'{b/a:.1%}') for m,a,b in zip(MONTHS,PLAN,ACTUAL)]+
        [('四半期計','4,000','4,120','+120','103.0%')],[38,32,32,32,34])
    heading('02　伸びた店舗と次の課題',1)
    p=line('港中央店は6月に700万円を売り上げ、計画を70万円上回りました。')
    line('　全店の6月の上振れの約64%を占めます。',True,p=p)
    line('一方、駅前店では昼休みの注文が集中し、受け渡しに平均9分かかっています。7月は受取口を分け、待ち時間を6分以内に短縮できるか検証します。')
    line('承認依頼　｜　試行費用の上限を18万円とし、2週間の実証を行う。',True,11)
    d.add_page_break()
    heading('付録　駅前店の運用変更案',0)
    line('対象期間　2026年7月13日〜26日　／　対象時間　平日 11:30〜13:30',True)
    heading('03　実施計画と担当',1)
    table([('段階','作業項目','担当','期限'),
           ('準備','受取口の仮設と案内板の設置','店舗開発','7月10日'),
           (None,'スタッフ向けの手順確認','駅前店長','7月12日'),
           ('試行','注文から受け渡しまでを計測','時間帯責任者','7月26日'),
           ('評価','他店舗への展開可否を報告','営業企画','7月31日'),
           ('判定基準', '平均6分以内、かつ受け渡しミスが増えないこと',None,None)],
           [27,75,36,30],[(1,0,2,0),(5,1,5,3)])
    heading('04　見積りと判断手順',1)
    line('仮設カウンター 10万円、案内板 3万円、応援スタッフ 5万円。費用は営業企画部の改善予算から支出します。')
    line('試行中の動線　｜　注文、調理、受け渡しの3か所に分けます。')
    d.add_picture(flow(),width=Mm(143))
    line('判定基準を満たさない場合は従来の動線に戻し、注文受付の方法を再検討します。',True)
    out=BytesIO()
    d.save(out)
    return out.getvalue()


def excel():
    out=BytesIO()
    book=xlsxwriter.Workbook(out,{'in_memory':True})
    book.set_properties({'created':DATE,'author':'営業企画部'})
    def fmt(bg=WHITE,fg=NAVY,bold=False,number=None,size=10):
        opts=dict(font_name=FONT,font_size=size,bg_color='#'+bg,font_color='#'+fg,bold=bold,
                  valign='vcenter',border=1,border_color='#C4DAD9')
        if number:
            opts['num_format']=number
        return book.add_format(opts)
    title,band,header=fmt(NAVY,WHITE,True,size=14),fmt(TEAL,WHITE,True),fmt(PAPER,TEAL,True)
    normal,rate,day,hour=fmt(),fmt(number='0.0%'),fmt(number='yyyy-mm-dd'),fmt(number='hh:mm')
    total,trate=fmt('FEEDD8',NAVY,True),fmt('FEEDD8',NAVY,True,'0.0%')
    for sheet,title_text in enumerate(('店舗別予実管理','月別集計と店舗別評価')):
        s=book.add_worksheet(('実績','集計')[sheet])
        s.set_paper(9)
        s.set_landscape()
        s.fit_to_pages(1,1)
        s.print_area('A1:H20')
        s.center_horizontally()
        s.hide_gridlines(2)
        s.set_column('A:H',14)
        s.set_column('A:A',17)
        s.set_column('H:H',19)
        for row in range(1,20):
            s.set_row(row,21)
        s.set_row(0,34)
        s.merge_range('A1:H1','港町ロースタリー　／　'+title_text+'　　2026 Q2',title)
        s.merge_range('A2:D2','営業企画部　｜　直営3店舗　　単位　万円',header)
        s.write('E2','更新日',normal)
        s.write_datetime('F2',DATE,day)
        s.write('G2','確定時刻',normal)
        s.write_datetime('H2',datetime(2026,7,7,9,30),hour)
        s.freeze_panes(4,2)
        def metrics(n,a,b,fa,fb,summary=False):
            num,percent=(total,trate) if summary else (normal,rate)
            for col,v,f in [('C',a,fa),('D',b,fb)]:
                if f:
                    s.write_formula(col+str(n),'='+f,num,v)
                else:
                    s.write(col+str(n),v,num)
            s.write_formula(f'E{n}',f'=D{n}-C{n}',num,b-a)
            s.write_formula(f'F{n}',f'=D{n}/C{n}',percent,b/a)
        if not sheet:
            s.merge_range('A3:H3','01　店舗別の月次実績',band)
            s.write_row('A4',['月末日','店舗','予算','実績','差額','達成率','客数','判定'],header)
            for m,month in enumerate(DATA):
                for j,(a,b) in enumerate(month):
                    n=5+m*3+j
                    s.write_datetime('A'+str(n),datetime(2026,m+4,(30,31,30)[m]),day)
                    s.write(f'B{n}',STORES[j],normal)
                    metrics(n,a,b,None,None)
                    s.write(f'G{n}',b*10,normal)
                    s.write(f'H{n}','達成' if b>=a else '未達',normal)
            s.merge_range('A14:B14','四半期合計',total)
            metrics(14,4000,4120,'SUM(C5:C13)','SUM(D5:D13)',True)
            s.write_formula('G14','=SUM(G5:G13)',total,41200)
            s.write('H14','3店舗',total)
            s.merge_range('A16:H16','02　確認事項',band)
            for n,t in enumerate(('4月は港中央と青葉台が予算未達。5月は駅前が10万円の未達。','6月は全店舗で予算を達成。差額は合計でプラス110万円。','店舗ごとの四半期合計は「集計」シートを参照。'),17):
                s.merge_range(f'A{n}:H{n}',t,normal)
        else:
            for start,label,items in [(3,'01　月別集計',MONTHS),(10,'02　店舗別集計',STORES)]:
                s.merge_range(f'A{start}:H{start}',label,band)
                s.write_row('A'+str(start+1),['区分','対象','予算','実績','差額','達成率','客数','売上構成比'],header)
                s.merge_range(f'A{start+2}:A{start+4}','月別' if start==3 else '店舗別',header)
                for j,name in enumerate(items):
                    n=start+2+j
                    ids=[3*j+i for i in range(3)] if start==3 else [3*i+j for i in range(3)]
                    a,b=map(sum,zip(*(DATA[i//3][i%3] for i in ids)))
                    def aggregate(col):
                        return 'SUM('+','.join(f"'実績'!{col}{5+i}" for i in ids)+')'
                    s.write(f'B{n}',name,normal)
                    metrics(n,a,b,aggregate('C'),aggregate('D'))
                    s.write_formula(f'G{n}','='+aggregate('G'),normal,b*10)
                    s.write_formula(f'H{n}',f"=D{n}/'実績'!D14",rate,b/4120)
                n=start+5
                s.merge_range(f'A{n}:B{n}','合計',total)
                metrics(n,4000,4120,f'SUM(C{n-3}:C{n-1})',f'SUM(D{n-3}:D{n-1})',True)
                s.write_formula(f'G{n}',f'=SUM(G{n-3}:G{n-1})',total,41200)
                s.write_formula(f'H{n}',f'=SUM(H{n-3}:H{n-1})',trate,1)
            s.merge_range('A17:H17','03　7月の重点施策',band)
            s.merge_range('A18:H18','駅前店の昼休みの待ち時間を平均9分から6分以内に短縮する。',normal)
            s.merge_range('A19:H19','試行予算は18万円。営業企画部が7月31日に結果を報告する。',normal)
    book.close()
    return out.getvalue()


def slides():
    deck=pptx.Presentation()
    deck.slide_width,deck.slide_height=Point(960),Point(540)
    def box(x,y,w,h,fill,text='',ink=WHITE):
        shape=page.shapes.add_shape(MSO_SHAPE.RECTANGLE,Point(x),Point(y),Point(w),Point(h))
        shape.fill.solid()
        shape.fill.fore_color.rgb=Color.from_string(fill)
        shape.line.fill.background()
        if text:
            shape.text=text
            ref=shape._element.xpath('./p:style/a:fontRef/a:schemeClr')[0]
            ref.tag=pptx.oxml.ns.qn('a:srgbClr')
            ref.set('val',ink)
    def frame(n,title):
        nonlocal page
        page=deck.slides.add_slide(deck.slide_layouts[6])
        box(0,0,960,540,'F4F7F8')
        box(0,0,960,78,NAVY,title)
        box(0,78,960,5,TEAL)
        box(0,498,960,42,NAVY,f'港町ロースタリー　／　経営会議　　2026.07.07　　　0{n}  /  03')
    page=None
    frame(1,'第2四半期　売上は計画を120万円上回る')
    for i,(label,value,c) in enumerate([('売上実績','4,120万円',TEAL),('対予算','103.0%',NAVY),('6月の予算差','＋110万円','A44D20')]):
        x=36+i*300
        box(x,110,284,39,c,label)
        box(x,149,284,65,WHITE,value,c)
    box(36,235,884,44,PAPER,'店舗別売上　／　港中央店が全体の43.4%を占める',TEAL)
    for j,(store,value) in enumerate(zip(STORES,(1790,1310,1020))):
        y=301+57*j
        box(36,y,133,38,NAVY,store)
        box(184,y,560,38,'DDE7EB')
        box(184,y,round(560*value/1800),38,[TEAL,'45978D',GOLD][j])
        box(757,y,163,38,WHITE,f'{value:,}万円',NAVY)
    frame(2,'月次推移　5月から予算を上回り、6月は全店達成')
    chart_data=CategoryChartData()
    chart_data.categories=MONTHS
    chart_data.add_series('予算',PLAN)
    chart_data.add_series('実績',ACTUAL)
    chart=page.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED,Point(36),Point(115),
                                Point(575),Point(335),chart_data).chart
    chart.has_legend=True
    chart.legend.position=XL_LEGEND_POSITION.BOTTOM
    chart.legend.include_in_layout=False
    chart.value_axis.minimum_scale=0
    chart.value_axis.maximum_scale=1800
    chart.plots[0].has_data_labels=True
    chart.plots[0].data_labels.font.size=Point(12)
    for series,c in zip(chart.series,('8CACC3',TEAL)):
        series.format.fill.solid()
        series.format.fill.fore_color.rgb=Color.from_string(c)
    box(638,115,285,45,TEAL,'予算との差額（万円）')
    for j,t in enumerate(['4月　−40','5月　＋50','6月　＋110']):
        box(638,169+63*j,285,55,WHITE,t,NAVY)
    box(638,377,285,73,NAVY,'6月の上振れのうち\n港中央店は70万円')
    box(36,455,575,29,PAPER,'直営3店舗の月別売上（万円）',TEAL)
    frame(3,'承認依頼　駅前店の昼休みの待ち時間を短縮')
    page.shapes.add_picture(brand(),Point(36),Point(113),width=Point(243))
    box(298,113,626,81,TEAL,'目標　平均9分から6分以内へ　／　試行費用18万円')
    for j,(title,date,desc) in enumerate([('01　準備','7月10日〜12日','受取口の仮設と研修'),
                                         ('02　実証','7月13日〜26日','平日昼の待ち時間を記録'),
                                         ('03　判断','7月31日','誤渡し件数と時間を評価')]):
        x=36+j*302
        box(x,235,284,53,NAVY,title)
        box(x,288,284,63,WHITE,date,TEAL)
        box(x,351,284,45,PAPER,desc,NAVY)
        box(x,396,284,6,[TEAL,GOLD,NAVY][j])
    box(36,427,888,43,'FCEBD7','予算内訳　　仮設 10万円　／　案内板 3万円　／　応援 5万円',NAVY)
    out=BytesIO()
    deck.save(out)
    return out.getvalue()


def samples():
    return {ext:normalize(f()) for ext,f in zip(NAMES,(word,excel,slides))}
