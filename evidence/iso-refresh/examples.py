"""Illustrative synthetic work documents. Run from repository root."""
from io import BytesIO
from pathlib import Path
import sys
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Pt, RGBColor
import xlsxwriter
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import PP_ALIGN
from pptx.util import Pt as Points
from pptx.dml.color import RGBColor as Ink
from pptx.oxml.ns import qn
sys.path.insert(0, 'demo/private/tabs')
from samples import normalize

D = Path('target/iso-refresh/examples')
D.mkdir(exist_ok=True, parents=True)
NAVY, SEA, RED, WHITE = "15344B","006E63","9B4323","FFFFFF"
PAPER = "F0F6F6"
d=Document()


def paragraph(text, size=11, color=NAVY, bold=False, align=WD_ALIGN_PARAGRAPH.LEFT,
              indent=0, before=6, after=4, new=False):
    para=d.add_paragraph()
    para.alignment=align
    pf=para.paragraph_format
    if new:
        pf.page_break_before=True
    pf.line_spacing=1.25
    pf.first_line_indent=Pt(indent)
    pf.space_before=Pt(before)
    pf.space_after=Pt(after)
    run=para.add_run(text)
    run.bold=bold
    run.font.size=Pt(size)
    run.font.color.rgb=RGBColor.from_string(color)


paragraph("港町ロースタリー　／　業務改善室",10,SEA,True)
paragraph("昼休みの受け取り時間を短くする",20,NAVY,True,WD_ALIGN_PARAGRAPH.CENTER,after=14)
paragraph("2026年7月10日　試行計画　01",10,SEA,align=WD_ALIGN_PARAGRAPH.RIGHT)
paragraph("1　試行の目的",14,SEA,True,before=14)
paragraph("中央店では正午に注文が集中し、受け取りまで平均9分かかります。注文口と受取口を分け、平均6分以内を目指します。",indent=16)
paragraph("2　測定の手順",14,SEA,True,before=14)
paragraph("平日の11時30分から13時30分に、注文時刻と受け渡し時刻を記録します。個人名は記録しません。",indent=16)
paragraph("3　費用と判断基準",14,SEA,True,before=14)
paragraph("仮設と案内板、応援の合計は18万円です。待ち時間に加え、商品の誤渡しが増えていないかを確認します。",indent=16)
paragraph("付録　初日の担当表",18,NAVY,True,new=True,after=14)
paragraph("開店前　店長",13,SEA,True)
paragraph("受取口を設置し、注文番号の読合せを行います。",indent=16)
paragraph("昼休み　フロア担当",13,SEA,True)
paragraph("列の最後尾で案内し、混雑時は応援を依頼します。",indent=16)
paragraph("閉店後　記録担当",13,SEA,True)
paragraph("欠測の有無を確認し、注文数と平均待ち時間を集計します。",indent=16)
buf=BytesIO()
d.save(buf)
(D/'plan.docx').write_bytes(normalize(buf.getvalue()))

buf=BytesIO()
book=xlsxwriter.Workbook(buf,{'in_memory':True})
s=book.add_worksheet('準備状況')
s.set_landscape()
s.fit_to_pages(1,1)
s.set_paper(9)
s.print_area('A1:F8')
def style(bg,fg=NAVY,**kw):
    return book.add_format(dict(bg_color='#'+bg,font_color='#'+fg,font_size=11,valign='vcenter',**kw))
for n,w in enumerate((14,24,16,12,14,24,9,9)):
    s.set_column(n,n,w)
s.set_row(0,33)
s.merge_range(0,0,0,5," 中央店　／　受取口の試行準備　　2026年7月12日",style(NAVY,WHITE,bold=True))
s.set_row(1,22)
s.write_row(1,0,[" 作業区分"," 確認項目"," 担当"," 完了"," 費用（万円）"," 補足"],style(SEA,WHITE,bold=True))
for row,(area,item,owner,ready,cost,note) in enumerate([
 ("設備","受取口の仮設と足元の安全点検","店舗管理",True,10,"配線の養生を確認"),
 ("案内","最後尾と受取口に案内板を設置","フロア",True,3,"通路の幅を確保"),
 ("人員","昼休みの応援シフトを確定","店長",False,5,"初日は2名を予定"),
 ("研修","注文番号と商品の読合せ訓練","店長",False,0,"開店前に全員で実施"),
 ("記録","時間記録表の準備と記入方法の確認","記録担当",True,0,"氏名の入力は禁止")],2):
    bg=PAPER if row%2==0 else WHITE
    s.set_row(row,43)
    s.write(row,0,area,style(bg,bold=True))
    s.write(row,1,item,style(bg,text_wrap=True))
    s.write(row,2,owner,style(bg))
    s.write_boolean(row,3,ready,style(bg,SEA if ready else RED,bold=True))
    s.write(row,4,cost,style(bg))
    s.write(row,5,note,style(bg,SEA,italic=True))
s.set_row(7,26)
s.merge_range("A8:C8"," 試行費用合計（万円）",style(NAVY,WHITE,bold=True))
s.write_formula("E8","=SUM(E3:E7)",style(NAVY,WHITE,bold=True),18)
for col in (3,5):
    s.write_blank(7,col,None,style(NAVY))
book.close()
(D/'tracker.xlsx').write_bytes(normalize(buf.getvalue()))

deck=Presentation()
deck.slide_width,deck.slide_height=Points(960),Points(540)
page=deck.slides.add_slide(deck.slide_layouts[6])
def box(x,y,w,h,bg,text='',size=14,fg=WHITE,*,bold=False,margin=16,center=False):
    sp=page.shapes.add_shape(MSO_SHAPE.RECTANGLE,*map(Points,(x,y,w,h)))
    sp.fill.solid()
    sp.fill.fore_color.rgb=Ink.from_string(bg)
    sp.line.fill.background()
    if not text:
        return
    ref=sp._element.xpath('./p:style/a:fontRef/a:schemeClr')[0]
    ref.tag=qn('a:srgbClr')
    ref.set('val',fg)
    tf=sp.text_frame
    tf.margin_left=Points(margin)
    p=tf.paragraphs[0]
    p.alignment=PP_ALIGN.CENTER if center else PP_ALIGN.LEFT
    for i,line in enumerate(text.splitlines()):
        if i:
            p.add_line_break()
        r=p.add_run()
        r.text=line
        r.font.size=Points(size)
        r.font.bold=bold

box(0,0,960,540,PAPER)
box(0,0,960,105,NAVY,"中央店　昼休みの受け取り時間を短縮",28,bold=True,margin=42)
box(0,105,960,6,SEA)
for i,(title,val,col) in enumerate([("現状の平均","9分",NAVY),("試行目標","6分以内",SEA),("予算","18万円",RED)]):
    x=40+i*300
    box(x,142,280,42,col,title,16,bold=True)
    box(x,184,280,80,WHITE,val,30,col,bold=True)
box(40,293,580,144,WHITE,"7月13日から平日昼に試行\n注文口と受取口を分け、待ち時間を測定",18,NAVY,margin=22)
box(640,293,280,144,SEA,"7月31日\n継続可否を判断",21,bold=True,margin=22)
box(0,486,960,54,NAVY,"港町ロースタリー　／　店舗運営会議　　2026.07",13,margin=40)
buf=BytesIO()
deck.save(buf)
(D/'meeting.pptx').write_bytes(normalize(buf.getvalue()))
