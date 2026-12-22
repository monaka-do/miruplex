"""ISO 29500-1 omission and inheritance controls, common Worker and DOM only."""
from functools import partial
from hashlib import sha256
from http.server import ThreadingHTTPServer
from io import BytesIO
import json
from math import isclose
import os
from pathlib import Path
import re
import sys
from threading import Thread
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

from playwright.sync_api import sync_playwright
from fixtures import excel, word
from office import assets
from preview import ASSETS, COOKIE, Handler, SITE
from word_gate import AUDIT

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT/'target/semantic-fix'
TITLE = ROOT/'tests/fixtures/ppt-compat/title.pptx'
SLIDE = 'ppt/slides/slide1.xml'
LAYOUT = 'ppt/slideLayouts/slideLayout1.xml'
MASTER = 'ppt/slideMasters/slideMaster1.xml'
# The expectations come from the two layout xfrm elements, not from the reader.
BOXES = [(685800,2130425,7772400,1470025),(1371600,3886200,6400800,1752600)]
TEXT = [('月次報告','営業チーム'), ('今後の計画','第 2 四半期')]


def variant(blob, strict, edits):
    """Convert the namespaces of the selected vocabulary. No whole-file Strict claim."""
    out = BytesIO()
    with ZipFile(BytesIO(blob)) as src, ZipFile(out,'w') as dst:
        assert edits.keys() <= set(src.namelist())
        for name in src.namelist():
            b = src.read(name)
            if name.endswith(('.xml','.rels')):
                xml = b.decode()
                for old,new in edits.get(name,()):
                    assert old in xml, (name,old)
                    xml = xml.replace(old,new,1)
                if strict:
                    xml = re.sub(r'http://schemas.openxmlformats.org/(officeDocument|wordprocessingml|presentationml|drawingml)/2006/',
                                 r'http://purl.oclc.org/ooxml/\1/',xml)
                b = xml.encode()
            dst.writestr(ZipInfo(name),b,compress_type=ZIP_DEFLATED)
    return out.getvalue()


def table(strict, case):
    # §17.4.17, §17.4.84. A partial merged row may expand the declared grid.
    def cell(t, span=None, merge=''):
        grid = f'<gridSpan w:val="{span}"/>' if span is not None else ''
        return f'<tc><tcPr>{grid}{merge}</tcPr><p><r><t>{t}</t></r></p></tc>'
    def row(cells):
        return '<tr>'+cells+'</tr>'
    n = 2 if case=='explicit' else 1
    body = row(cell('AB',2))
    if case=='later':
        body = row(cell('A'))+body+row(cell('C')+cell('D'))
    if case in ('unit','default'):
        body = row(cell('A',1 if case=='unit' else None))
    if case in ('continue','vertical'):
        body = row(cell('AB',2,'<vMerge w:val="restart"/>'))
        body += row(cell('',2,'<vMerge/>' if case=='vertical' else '<vMerge w:val="continue"/>'))
    if case=='over':
        body=row(cell('AB',101))
    grid = '<gridCol/>'*n
    data = word()
    with ZipFile(BytesIO(data)) as z:
        old = re.search('<body>.*?</body>',z.read('word/document.xml').decode(),re.S)[0]
    new = f'<body><tbl><tblPr/><tblGrid>{grid}</tblGrid>{body}</tbl></body>'
    return variant(data,strict,{'word/document.xml':[(old,new)]})


def sheet(strict, case):
    # §18.3.1.4 and §18.3.1.73. The cell after D is E even when B is empty.
    xml = ('<row r="1" ht="27" customHeight="1"><c r="A1"><v>1</v></c><c r="B1"/>'
           '<c r="D1"><v>4</v></c><c r="E1"><v>5</v></c></row><row r="3"/>'
           '<row r="4" ht="36" customHeight="1"><c r="A4"><v>7</v></c></row>')
    if case!='explicit':
        for ref in ('A1','B1','E1','A4'):
            xml=xml.replace(' r="'+ref+'"','')
    if case in ('omitted','hidden'):
        xml=xml.replace(' r="1"','').replace(' r="4"','')
    if case=='over':
        xml='<row r="1"><c r="XFD1"/><c><v>2</v></c></row>'
    if case=='hidden':
        xml=xml.replace('ht="36"', 'hidden="1" ht="36"').replace('>7<','>987654321<')
    data=excel(strict=strict)
    with ZipFile(BytesIO(data)) as z:
        old = re.search('<sheetData>.*</worksheet>',z.read('xl/data.xml').decode(),re.S)[0]
    return variant(data,False,{'xl/data.xml':[(old,'<sheetData>'+xml+'</sheetData></worksheet>')]})


def title(strict, case):
    fill = '<a:solidFill><a:srgbClr val="BBDDEE"/></a:solidFill>'
    direct = '<a:solidFill><a:srgbClr val="FAD094"/></a:solidFill>'
    old = '<p:ph type="ctrTitle"/>'
    zero = '<p:ph type="ctrTitle" idx="0"/>'
    edits = {
        'normal': {}, 'second': {},
        'zero': {SLIDE:[(old,zero)],LAYOUT:[(old,zero)]},
        'theme': {MASTER:[('sz="4400"','sz="3600"')]},
        'fill': {LAYOUT:[('</a:xfrm></p:spPr>','</a:xfrm>'+fill+'</p:spPr>')]},
        'override': {
            LAYOUT:[('</a:xfrm></p:spPr>','</a:xfrm>'+fill+'</p:spPr>')],
            SLIDE:[('<p:spPr/>','<p:spPr>'+direct+'</p:spPr>'),
                   ('<a:r><a:t>', '<a:r><a:rPr sz="2400" b="1"/><a:t>')]},
        'duplicate': {LAYOUT:[('type="subTitle" idx="1"','type="subTitle" idx="0"')]},
        'unmatched': {SLIDE:[(old,'<p:ph type="ctrTitle" idx="91"/>')]},
        'invisible': {SLIDE:[('<a:r><a:t>月次報告','<a:r><a:rPr><a:noFill/></a:rPr><a:t>_SENTINEL')]},
        'opacity': {MASTER:[('<a:schemeClr val="tx1"/>','<a:schemeClr val="tx1"><a:alpha val="0"/></a:schemeClr>')]},
        'wrong-slide': {'ppt/_rels/presentation.xml.rels':[('Target="slides/slide1.xml"','Target="slideLayouts/slideLayout1.xml"')]},
        'wrong-layout': {'ppt/slides/_rels/slide1.xml.rels':[('Target="../slideLayouts/slideLayout1.xml"','Target="../slideMasters/slideMaster1.xml"')]},
        'wrong-master': {'ppt/slideLayouts/_rels/slideLayout1.xml.rels':[('Target="../slideMasters/slideMaster1.xml"','Target="../theme/theme1.xml"')]},
        'wrong-theme': {'ppt/slideMasters/_rels/slideMaster1.xml.rels':[('Target="../theme/theme1.xml"','Target="../slides/slide1.xml"')]},
    }
    return variant(TITLE.read_bytes(),strict,edits[case])


CASES = {
    'pptx':(title,'normal second zero theme fill override duplicate unmatched invisible opacity wrong-slide wrong-layout wrong-master wrong-theme'),
    'xlsx':(sheet,'explicit cells omitted hidden over'),
    'docx':(table,'explicit expand later unit default vertical continue over')
}
REJECT={'over','duplicate','unmatched','invisible','opacity','wrong-slide','wrong-layout','wrong-master','wrong-theme'}


def check_table(root, result, case):
    spans = root.locator('table tr').evaluate_all("""rs=>rs.map(r=>Array.from(
        r.cells,c=>[c.textContent,c.colSpan,c.rowSpan]))""")
    if case in ('vertical','continue'):
        assert spans == [[['AB',2,2]],[]]
    elif case in ('unit','default'):
        assert spans == [[['A',1,1]]]
    elif case=='later':
        assert spans == [[['A',1,1],['',1,1]],[['AB',2,1]],[['C',1,1],['D',1,1]]]
    else:
        assert spans == [[['AB',2,1]]]
    assert result['blocks']==[dict(rows=[[dict(text=t,colspan=w,rowspan=h) for t,w,h in r] for r in spans])]
    return spans


def check_sheet(root, result, case):
    rows=root.locator('table.sheet tbody tr')
    first=rows.nth(0).locator('td').all_text_contents()
    last=rows.nth(3).locator('td').all_text_contents()
    assert first[:5]==['1','','','4','5'] and last[:5]==['7','','','','']
    assert [rows.nth(i).evaluate("r=>r.style.height") for i in (0,3)]==['36px','48px']
    assert result['layout']['heights'][:4]==[36,20,20,48]
    assert [(v['text'],v['rect']) for v in result['cells'] if v['text']]==[
        ('1',[0,0,1,1]),('4',[3,0,4,1]),('5',[4,0,5,1]),('7',[0,3,1,4])]
    return [first[:5],last[:5]]


def check_slide(root, result, case):
    expected=TEXT[int(case=='second')]
    labels=root.locator('svg text.slide-label')
    assert labels.all_text_contents()==list(expected) and root.locator('p').all_text_contents()==['図形 2 個 ／ 画像 0 個 ／ 画像の代替枠 0 個 ／ グラフ 0 個']
    assert root.locator('svg').text_content()==''.join(expected)
    assert result['size']==[9144000,6858000] and len(result['items'])==2
    for i,(x,y,w,h) in enumerate(BOXES):
        item=result['items'][i]
        assert item['text']==expected[i]
        assert item['points']==[[x,y],[x+w,y],[x+w,y+h],[x,y+h]]
        fill = (dict(fill='BBDDEE',override='FAD094').get(case) if i==0 else None)
        assert item['color']==fill
        polygon = root.locator('polygon').nth(i)
        assert polygon.get_attribute('fill')==('#'+fill if fill else 'none')
        size = 3200 if i else dict(override=2400,theme=3600).get(case,4400)
        assert item['ink']['size']==size
        label=labels.nth(i)
        assert label.get_attribute('fill').upper()==('#898989' if i else '#000000')
        assert label.get_attribute('text-anchor')=='middle'
        assert label.get_attribute('font-weight')==('700' if case=='override' and not i else '400')
        assert isclose(float(label.get_attribute('font-size')),size/75,abs_tol=.001)
        assert isclose(float(label.get_attribute('x')),w/9525/2,abs_tol=.001)
        assert isclose(float(label.get_attribute('y')),4.8+size/75*.6 if i else h/9525/2,abs_tol=.001)
        # Text must really paint in the corresponding shape at viewport scale.
        box,ink=polygon.bounding_box(),label.bounding_box()
        assert box and ink and ink['width']>1 and ink['height']>1
        for a,b in [('x','width'),('y','height')]:
            assert box[a]-1<=ink[a] and ink[a]+ink[b]<=box[a]+box[b]+1
    return list(expected)


def exercise(browser, url, width, out, before, formats):
    ctx=browser.new_context(viewport={'width':width,'height':850},service_workers='block')
    ctx.add_cookies([dict(name=COOKIE[0],value=COOKIE[1],url=url,httpOnly=True,sameSite='Strict')])
    errors=[]
    def guard(route):
        r=route.request
        if r.url in {url+n for n in ASSETS} and r.method=='GET' and not r.post_data_buffer:
            return route.continue_()
        errors.append('network')
        route.abort()
    ctx.route('**/*',guard)
    page=ctx.new_page()
    page.on('pageerror',lambda exc:errors.append('pageerror'))
    page.add_init_script(AUDIT)
    assert page.goto(url).status==200
    root=page.locator('#preview')
    ready=page.locator('#status:is([data-state="ready"],[data-state="error"])')
    observations={}
    for ext in formats:
        build,keys=CASES[ext]
        for strict in (False,True):
            for key in keys.split():
                name=ext+('-strict-' if strict else '-trans-')+key
                blob=build(strict,key)
                page.evaluate('replies.length=0')
                page.locator('#file').set_input_files(dict(name=key+'.'+ext,buffer=blob,mimeType='application/octet-stream'))
                ready.wait_for(timeout=15000)
                if key=='second' and ready.get_attribute('data-state')=='ready':
                    page.locator('#index').fill('2')
                    page.evaluate('replies.length=0')
                    page.locator('#apply').click()
                    ready.wait_for(timeout=15000)
                assert page.evaluate('replies.length')==1,name
                result=page.evaluate('replies[0]')
                ok=ready.get_attribute('data-state')=='ready'
                observations[name]=dict(ok=ok,error=result.get('error'),source=sha256(blob).hexdigest())
                if not strict and key in ('normal','expand','omitted','override','later','second'):
                    page.screenshot(path=out/f'{name}-{width}.png',full_page=True)
                channels=json.dumps(result)+root.inner_html()+root.aria_snapshot()
                assert '_SENTINEL' not in channels and '987654321' not in channels and 'Click to edit' not in channels,name
                if before:
                    continue
                if key in REJECT or key=='hidden':
                    assert not ok and result.get('error') in ('unsupported','broken','limit') and root.is_hidden(),name
                    assert not root.inner_html(),name
                else:
                    assert ok and root.is_visible(),(name,result.get('error'))
                    try:
                        observations[name]['observed']={'docx':check_table,'xlsx':check_sheet,'pptx':check_slide}[ext](root,result,key)
                    except AssertionError:
                        print('Unexpected result',name,str(result)[:640])
                        raise
    assert not errors,errors
    ctx.close()
    return observations


def main():
    args=sys.argv[1:]
    before=args==['--before']
    subset=args[1:] if args[:1]==['--subset'] else []
    assert not args or before or (subset and set(subset)<=CASES.keys())
    out=OUT/('red' if before else 'partial' if subset else 'green')
    out.mkdir(parents=True,exist_ok=True)
    snap=assets()
    runs={}
    with ThreadingHTTPServer(('127.0.0.1',0),partial(Handler,directory=str(SITE))) as srv, sync_playwright() as pw:
        Thread(target=srv.serve_forever,daemon=True).start()
        browser=pw.chromium.launch(executable_path=os.environ['CHROME_BIN'])
        for width in (390,1100):
            runs[str(width)]=exercise(browser,f'http://127.0.0.1:{srv.server_port}/',width,out,before,subset or CASES)
        browser.close()
    assert snap==assets() and runs['390']==runs['1100']
    if before:
        for ext,key in [('pptx','normal'),('docx','expand'),('xlsx','omitted')]:
            assert not runs['390'][ext+'-trans-'+key]['ok']
    if not before and not subset:
        red=json.loads((ROOT/'tests/fixtures/semantic-fix/red/result.json').read_text())['runs']
        for width,current in runs.items():
            assert {k:v['source'] for k,v in current.items()}=={k:v['source'] for k,v in red[width].items()}
    (out/'result.json').write_text(json.dumps(dict(assets=snap,runs=runs),ensure_ascii=False,indent=2)+'\n')
    print('PASS semantic comparisons',[(w,len(r),sum(v['ok'] for v in r.values())) for w,r in runs.items()])


if __name__=='__main__':
    if not __debug__:
        raise SystemExit('Assertions required')
    main()
