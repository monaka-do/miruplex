"""Prepare a blank, offline Word W6 intake sheet. Never reads source files."""
from pathlib import Path
import xlsxwriter

OUT = Path(__file__).resolve().with_name('W6-intake.xlsx')
wb = xlsxwriter.Workbook(OUT)
navy, teal = '#15344B', '#006C61'

def fmt(bg, fg, size=11, bold=False, align='left'):
    return wb.add_format(dict(bg_color=bg,font_color=fg,font_name='Yu Gothic',font_size=size,
                              bold=bold,valign='vcenter',align=align,text_wrap=True,indent=1))


title = fmt(navy, 'white', 16, True)
bar = fmt(teal, 'white', 11, True)
note = fmt('#DEF0ED', navy)
pause = fmt('#FFF1D9', '#80461B', 11, True)
pale = [fmt('#F3F8FA', navy), fmt('white', navy)]
edit = [fmt('#E7F0FB', '#184F86'),fmt('#F0F6FD','#184F86')]
groups = ['本文・見出し・和欧混植・空段落', '表・長文・長い英数字', '非表示・変更履歴・フィールド', '段落番号・画像・結合セル']
ids = [(f'{a}{i}', groups[n]) for n,a in enumerate('ABCD') for i in range(1,4)]

def sheet(name, label, desc, widths, columns):
    s = wb.add_worksheet(name)
    s.hide_gridlines(2)
    s.freeze_panes(4,2)
    s.set_landscape()
    s.set_paper(9)
    s.fit_to_pages(1,1)
    s.set_zoom(82)
    s.set_tab_color(teal)
    for i,w in enumerate(widths):
        s.set_column(i,i,w)
    last = len(columns)-1
    for y,h in enumerate([36,36,40,32]):
        s.set_row(y,h)
    s.merge_range(0,0,0,last,label,title)
    s.merge_range(1,0,1,last,desc,note)
    s.merge_range(2,0,2,last,'実資料試験は保留中です。記入済みの票は非公開で保管し、資料名・本文・画像・保存場所をこの表に記入しないでください。',pause)
    s.write_row(3,0,columns,bar)
    return s


def choose(s, row, col, *options):
    s.write(row,col,'未確認',edit[row%2])
    s.data_validation(row,col,row,col,dict(validate='list',source=['未確認',*options]))


s = sheet('受入条件','01　Word 実資料の受入条件　／　4群・最低12件',
          '業務文書ごとに別の ID を使います。A・B 群には、少なくとも各1件の通常表示の正例を含めます。合成試験は集計に含めません。',
          [9,36,15,16,14,19,16,16,21],
          ['ID','主な確認対象','利用許諾','Word 保存','重複なし','期待する表示','本文と構造','画像と省略','正解の独立照合'])
for k,(key,group) in enumerate(ids,4):
    s.set_row(k,35)
    s.write_row(k,0,[key,group],pale[k%2])
    for c in [2,3,4,6,7,8]:
        choose(s,k,c,'確認済み','要対応')
    choose(s,k,5,'通常','部分表示','拒否')
s.merge_range('A18:I19','正解は Word の最終状態で設定します。非表示文字、変更履歴、コメントを隠し、本文の順序、表、番号、画像、許容する省略を非公開の別資料に記録します。',note)
s=sheet('共通版の実測','02　共通版の照合　／　文書 × 表示幅',
        '版ごとに別の票を用意します。390 と 1100 は Chromium の CSS px 幅。実際のスマートフォンでの確認は別途行います。拒否は通常表示の成功に含めません。',
        [9,10,19,16,16,16,18,17,17,20],
        ['ID','幅','実際の表示','本文・順序','表・番号','画像・省略','非表示の保護','通信・保存','期待と一致','独立審査'])
for k,(key,width) in enumerate([(key,w) for key,_ in ids for w in (390,1100)],4):
    s.set_row(k,23)
    s.write_row(k,0,[key,width],pale[k%2])
    choose(s,k,2,'通常','部分表示','拒否','異常終了')
    for c in range(3,10):
        options=['一致','要対応'] if c in (8,9) else ['合格','不合格','対象外']
        choose(s,k,c,*options)
s.merge_range('A30:B30','候補の識別子',bar)
s.merge_range('C30:F30','未記入',edit[0])
s.merge_range('G30:H30','ブラウザの版',bar)
s.merge_range('I30:J30','未記入',edit[0])
s.set_row(29,30)
s.merge_range('A32:J33','一致は正解との照合結果です。資料が不足している場合、検査漏れや期待との差がある場合は保留します。実機・配信・公開承認をこの票だけで代替できません。',note)
wb.close()
