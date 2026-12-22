"""Reproduce the six frozen files and compare the real preview with OOXML properties."""
import argparse
from functools import partial
from hashlib import sha256
from http.server import ThreadingHTTPServer
from io import BytesIO
import json
import os
from pathlib import Path
from threading import Thread
from zipfile import ZipFile, ZIP_DEFLATED
from PIL import Image
from playwright.sync_api import sync_playwright, expect

from preview import Handler, COOKIE, SITE, ASSETS
from headers import fixture, picture, COLORS
from word_gate import AUDIT
from prepub import merged

ROOT=Path(__file__).resolve().parents[2]
FIXTURES=ROOT/'tests/fixtures/office-fix'
PROOF=ROOT/'target/office-fix'
EXTS=('docx','xlsx','pptx')


def documents():
    known=json.loads((ROOT/'tests/fixtures/business-samples/hashes.json').read_text())
    result={}
    with ZipFile(FIXTURES/'fixtures.zip') as z:
        for ext in EXTS:
            for i,kind in enumerate(('sample','variant')):
                name=kind+'.'+ext
                data=z.read(name)
                assert sha256(data).hexdigest()==known[ext][i]
                result[name]=data
    return result


def mutate(blob, updates, extra=None):
    buf=BytesIO()
    with ZipFile(BytesIO(blob)) as src, ZipFile(buf,'w',ZIP_DEFLATED) as dst:
        assert set(updates) <= set(src.namelist())
        for path in src.namelist():
            data=src.read(path)
            if path in updates:
                for old,new in updates[path]:
                    assert old.encode() in data, (path,old)
                    data=data.replace(old.encode(),new.encode())
            dst.writestr(path,data)
        for path,data in (extra or {}).items():
            dst.writestr(path,data)
    return buf.getvalue()


def body_image(strict,mode):
    # Use r:embed="logo" in three distinct .rels scopes. Do not change the
    # other two images. The standalone form has no sections or stories.
    rel=('http://purl.oclc.org/ooxml/officeDocument/relationships' if strict else
         'http://schemas.openxmlformats.org/officeDocument/2006/relationships')
    art=('http://purl.oclc.org/ooxml/drawingml' if strict else
         'http://schemas.openxmlformats.org/drawingml/2006')
    original=fixture(strict,'media')
    body=picture(3).replace('PIC_URI',art+'/picture')
    if mode=='hidden':
        body=body.replace('<w:r>','<w:r><w:rPr><w:vanish/></w:rPr>')
    if mode=='alone':
        with ZipFile(BytesIO(original)) as z:
            content=z.read('word/document.xml').decode()
        changes=[(content.split('<w:body>')[1].split('</w:body>')[0],'<w:p>'+body+'</w:p>')]
    else:
        changes=[('</w:p><w:sectPr>',body+'</w:p><w:sectPr>')]
    png=BytesIO()
    Image.new('RGB',(128,32),(16,181,112)).save(png,format='PNG')
    return mutate(original,{
        'word/document.xml':changes,
        'word/_rels/document.xml.rels':[('</Relationships>',
            f'<Relationship Id="logo" Type="{rel}/image" Target="media/body.png"/></Relationships>')]
        },{'word/media/body.png':png.getvalue()})


def chart(blob,strict,mode):
    updates={'ppt/charts/chart1.xml':[
        ('<c:v>予算</c:v>','<c:v>KEY_MARK</c:v>'),
        ('<c:v>4月</c:v>','<c:v>AXIS_MARK</c:v>')]}
    if mode=='no-key':
        updates['ppt/charts/chart1.xml'].append(('<c:legendPos val="b"/>',
            '<c:legendPos val="b"/><c:legendEntry><c:idx val="0"/><c:delete val="1"/></c:legendEntry>'))
    if mode=='no-ticks':
        updates['ppt/charts/chart1.xml'].append(('<c:tickLblPos val="nextTo"/>','<c:tickLblPos val="none"/>'))
    # Probe the namespace variants of the selected parts. Not a claim that a
    # converted Transitional template is a conforming Strict Office file.
    if strict:
        with ZipFile(BytesIO(blob)) as z:
            for name in z.namelist():
                if not name.endswith(('.xml','.rels')):
                    continue
                data=z.read(name)
                for family in ('presentationml','drawingml','officeDocument'):
                    old=f'http://schemas.openxmlformats.org/{family}/2006/'
                    if old.encode() in data:
                        updates.setdefault(name,[]).append((old,f'http://purl.oclc.org/ooxml/{family}/'))
    return mutate(blob,updates)


def directional(strict):
    start,end=('start','end') if strict else ('left','right')
    rules=f'<{start} style="thin"><color rgb="FFFF0000"/></{start}><{end} style="thin"><color rgb="FF0000FF"/></{end}>'
    return mutate(merged(strict,'plain'),{
        'xl/styles.xml':[('<cellXfs count="1"><xf numFmtId="0"/></cellXfs>',
            f'<borders count="1"><border>{rules}</border></borders><cellXfs count="1">'
            '<xf numFmtId="0" borderId="0" applyBorder="1" applyAlignment="1">'
            '<alignment readingOrder="2"/></xf></cellXfs>')],
        'xl/s.xml':[('<c r="A1"><v>72523</v>', '<c r="A1" t="str"><f>IF(1,"ok","CODE_SENTINEL")</f><v>ok</v>')]
    })


def pixel(canvas):
    return canvas.evaluate('c=>Array.from(c.getContext("2d").getImageData(2,2,1,1).data.slice(0,3))')


def exercise(browser,url,width,out,before):
    docs=documents()
    ctx=browser.new_context(viewport=dict(width=width,height=900),service_workers='block')
    ctx.add_cookies([dict(name=COOKIE[0],value=COOKIE[1],url=url,httpOnly=True,sameSite='Strict')])
    errors=[]
    allowed={url+name for name in ASSETS}
    def guard(r):
        if r.request.method=='GET' and r.request.url in allowed:
            return r.continue_()
        errors.append('unexpected network')
        r.abort()
    ctx.route('**/*',guard)
    page=ctx.new_page()
    page.set_default_timeout(15000)
    page.add_init_script(AUDIT)
    page.on('pageerror',lambda exc:errors.append(str(exc)[:200]))
    assert page.goto(url).status==200
    results=[]
    root=page.locator('#preview')
    status=page.locator('#status')
    def load(key,blob,ext,n=1,reject=False):
        page.evaluate('replies.length=0')
        page.locator('#file').set_input_files(dict(name='report.'+ext,buffer=blob,mimeType='application/octet-stream'))
        page.locator('#status:is([data-state="ready"],[data-state="error"])').wait_for()
        if n>1:
            page.evaluate('replies.length=0')
            page.locator('#index').fill(str(n))
            page.locator('#apply').click()
            page.locator('#status:is([data-state="ready"],[data-state="error"])').wait_for()
        state=status.get_attribute('data-state')
        response=page.evaluate('JSON.parse(JSON.stringify(replies[0]))')
        assert state==('error' if reject else 'ready'),(key,state,response.get('error'),status.inner_text(),errors)
        if reject:
            assert response=={'error':'unsupported'} and not root.text_content(),key
        else:
            assert response['kind']==EXTS.index(ext)+1
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
        assert '_SENTINEL' not in json.dumps(response)+page.content()+page.locator('body').aria_snapshot()
        row=dict(key=key,state=state,sha256=sha256(blob).hexdigest())
        results.append(row)
        return row,response

    for name,blob in docs.items():
        kind,ext=name.split('.')
        variant=kind=='variant'
        for n in range(1,EXTS.index(ext)+2):
            key=f'{kind}-{ext}-{n}'
            reject=before and variant and n==1
            row,response=load(key,blob,ext,n,reject)
            if not reject:
                row.update(canvases=root.locator('canvas').count(),svgText=root.locator('svg text').count())
                if ext=='docx':
                    expect(root.locator('.word-page')).to_have_count(2)
                    expect(root.locator('table')).to_have_count(2)
                    expect(root.locator('.word-header canvas,.word-footer canvas')).to_have_count(4)
                    expect(root.locator('.word-body canvas')).to_have_count(0 if before else 1)
                    row['color']=root.locator('[role=heading]').first.evaluate("""e=>{
                        const t=document.createTreeWalker(e,NodeFilter.SHOW_TEXT).nextNode();
                        return getComputedStyle(t.parentElement).color}""")
                    row['band']=root.locator('table tbody tr').first.evaluate('e=>getComputedStyle(e).backgroundColor')
                    if not before:
                        assert row['color']==('rgb(19, 105, 92)' if variant else 'rgb(21, 52, 75)'),row
                        assert row['band']!='rgba(0, 0, 0, 0)',row
                        assert not any(note['kind']=='image' for note in response.get('omissions',[]))
                if ext=='xlsx':
                    first=root.locator('.sheet tbody tr').first.locator('td').first
                    row['fill']=first.evaluate('e=>getComputedStyle(e).backgroundColor')
                    assert 'IF(' not in json.dumps(response) and '4120' in root.inner_text()
                    if n==1:
                        expect(root.locator('tbody tr').nth(4).locator('td').last).to_have_text('未達')
                    if not before:
                        assert row['fill']=='rgb(21, 52, 75)',row
                        row['align']=root.locator('tbody tr').nth(4).locator('td').nth(3).evaluate('e=>getComputedStyle(e).textAlign')
                        assert row['align'] in ('end','right'),row
                if ext=='pptx' and not before:
                    assert row['svgText']>0,row
                    if n==1:
                        title=root.locator('svg text').filter(has_text='第2四半期').first
                        row['weight']=title.evaluate('e=>getComputedStyle(e).fontWeight')
                        assert (int(row['weight'])>=600)==variant,row
                    if n==2:
                        plot=response['items'][next(i for i,v in enumerate(response['items']) if v.get('type')=='chart')]
                        assert plot['series']==[[1200,1320,1480],[1160,1370,1590]]
                        assert plot['plot']['names']==['予算','実績']
                        bars=root.locator('rect.slide-bar').evaluate_all('''nodes=>nodes.map(el=>{
                            const {x,width,height,bottom}=el.getBoundingClientRect();
                            return [x,width,height,bottom];
                        }).sort((a,b)=>a[0]-b[0])''')
                        assert len(bars)==6 and bars[0][1]>0 and bars[0][2]>0
                        for j,amount in enumerate([1200,1160,1320,1370,1480,1590]):
                            x,w,h,bottom=bars[j]
                            assert abs(w-bars[0][1])<0.05 and abs(bottom-bars[0][3])<0.05
                            assert abs(h-bars[0][2]*amount/1200)<0.05
                            assert j==0 or x>=bars[j-1][0]+bars[j-1][1]-0.05
                        row['bars']=bars
                        assert all(token in root.locator('svg').text_content() for token in ['1590','予算','実績','4月','6月'])
                    if n==3:
                        assert row['canvases']==1 and pixel(root.locator('canvas'))==[21,52,75],row
            if not variant or n==1:
                page.screenshot(path=out/f'{key}-{width}.png',full_page=True)
    if not before:
        for strict in (False,True):
            row,response=load(f'rtl-{strict}',directional(strict),'xlsx')
            c=root.locator('td').first
            expect(c).to_have_text('ok')
            sides=c.evaluate('e=>[getComputedStyle(e).borderLeftColor,getComputedStyle(e).borderRightColor]')
            physical=['rgb(255, 0, 0)','rgb(0, 0, 255)']
            assert sides==(physical[::-1] if strict else physical),(strict,sides)
            row['sides']=sides
            for mode in ('alone','same-id','hidden'):
                key=f'body-{strict}-{mode}'
                row,response=load(key,body_image(strict,mode),'docx')
                expect(root.locator('canvas')).to_have_count({'alone':1,'same-id':3,'hidden':2}[mode])
                assert len(response['media'])==root.locator('canvas').count()
                if mode!='hidden':
                    assert pixel(root.locator('.word-body canvas'))==[16,181,112]
                if mode!='alone':
                    assert pixel(root.locator('.word-header canvas'))==list(COLORS['png'])
                row['media']=len(response['media'])
            for mode in ('visible','no-key','no-ticks'):
                key=f'chart-{strict}-{mode}'
                row,response=load(key,chart(docs['sample.pptx'],strict,mode),'pptx',2)
                channels=[json.dumps(response),root.inner_html(),root.evaluate('''e=>{
                  const s=getSelection(); s.selectAllChildren(e); const t=s.toString();
                  s.removeAllRanges(); return t;}'''),root.aria_snapshot()]
                marker={'no-key':'KEY_MARK','no-ticks':'AXIS_MARK'}.get(mode)
                if marker:
                    assert all(marker not in s for s in channels),key
                else:
                    assert all('KEY_MARK' in s and 'AXIS_MARK' in s for s in channels),key
                row['channels']=[[mark in s for s in channels] for mark in ('KEY_MARK','AXIS_MARK')]
    page.locator('#clear').click()
    assert not root.inner_html() and not errors,errors
    ctx.close()
    return dict(width=width,results=results)


def assets():
    actual={x.name:sha256(x.read_bytes()).hexdigest() for x in SITE.iterdir()}
    manifest=json.loads((SITE.parent/'manifest.json').read_text())
    assert manifest.pop('preview.zip')==sha256((SITE.parent/'preview.zip').read_bytes()).hexdigest()
    assert actual==manifest and len(actual)==6
    return actual


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--before',action='store_true')
    opt=parser.parse_args()
    if not __debug__:
        raise RuntimeError('assertions required')
    out=PROOF/('before' if opt.before else 'after')
    out.mkdir(exist_ok=True,parents=True)
    snapshot=assets()
    digest=snapshot['engine.wasm']
    if opt.before:
        assert digest==json.loads((ROOT/'tests/fixtures/business-samples/live/results.json').read_text())['assets']['engine.wasm']
    with ThreadingHTTPServer(('127.0.0.1',0),partial(Handler,directory=str(SITE))) as srv,sync_playwright() as pw:
        Thread(target=srv.serve_forever,daemon=True).start()
        url=f'http://127.0.0.1:{srv.server_port}/'
        b=pw.chromium.launch(executable_path=os.environ['CHROME_BIN'])
        runs=[exercise(b,url,w,out,opt.before) for w in (390,1100)]
        b.close()
        srv.shutdown()
        assert assets()==snapshot
        (out/'result.json').write_text(json.dumps(dict(browser=b.version,wasm=digest,assets=snapshot,runs=runs),indent=2))
        print('PASS office',digest[:12],[(run['width'],len(run['results'])) for run in runs])


if __name__=='__main__':
    main()
