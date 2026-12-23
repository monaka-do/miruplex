"""A17-2. Compare SVG positions to independent chart coordinates and real RGB samples."""
from functools import partial
from hashlib import sha256
from http.server import ThreadingHTTPServer
import json
import math
import os
import subprocess
import sys
from tempfile import mkdtemp
from threading import Thread

from PIL import Image, ImageDraw
from playwright.sync_api import sync_playwright

from a17_2 import CASES, ROOT, parts, zip_parts
from candidate_browser import CandidateHandler, WASM, font_identity, vertical

INK=(51,65,85)
BLUE=(37,112,171)
ORANGE=(222,98,33)
GREEN=(20,124,104)


def digest(data):
    return sha256(data).hexdigest()


def reference(case,changed):
    # CSS page coordinates. The 400x240 chart has 24 px inset on all sides.
    # Its plot spans x=108..460, y=74..266. Category centers divide 352 by 3.
    img=Image.new('RGB',(960,720),'white')
    pen=ImageDraw.Draw(img)
    pen.rectangle((84,50,483,289),outline=INK)
    labels=[500/3,284,1204/3]
    # Two axes 0..10 in the scatter control at x=1,4,9.
    xs=[143.2,248.8,424.8] if case=='scatter' else labels
    ys=[227.6,150.8 if changed else 112.4,208.4]
    if case=='doughnut':
        ends=[0,720/11,2880/11,360] if changed else [0,720/13,3600/13,360]
        for a,b,c in zip(ends,ends[1:],(BLUE,ORANGE,GREEN)):
            pen.pieslice((188,74,380,266),a-90,b-90,fill=c)
        pen.ellipse((236,122,332,218),fill='white')
        return img,ends
    pen.line([(108,74),(108,266),(460,266)],fill=INK)
    groups={}
    if case=='combo':
        groups['bar']=list(zip(labels,[189.2,246.8,131.6]))
        for x,y in groups['bar']:
            pen.rectangle((x-88/3,y,x+88/3,266),fill=BLUE)
    points=list(zip(xs,ys))
    if case!='scatter':
        pen.line(points,fill=ORANGE,width=2)
    for x,y in points:
        pen.ellipse((x-4,y-4,x+4,y+4),fill=ORANGE)
    groups['scatter' if case=='scatter' else 'line']=points
    return img,groups


def inspect_plot(pic,case,groups,expected):
    # Check the four outer edges in CSS pixel space, not just the SVG dimensions.
    for pt in [(84,170),(483,170),(284,50),(284,289)]:
        assert pic.getpixel(pt)==INK,(case,pt,pic.getpixel(pt))
    if case=='doughnut':
        assert groups=={'doughnut':3}
        assert pic.getpixel((284,170))==(255,255,255)
        # A sample one degree to each side of every boundary, including 0/360.
        palette=(BLUE,ORANGE,GREEN)
        for i,boundary in enumerate(expected[:-1]):
            for offset in (-1,1):
                rad=math.radians(boundary+offset)
                xy=(math.floor(284+90*math.sin(rad)),math.floor(170-90*math.cos(rad)))
                actual=pic.getpixel(xy)
                color=palette[i-1 if offset<0 else i]
                assert max(abs(a-b) for a,b in zip(actual,color))<=5,(case,boundary,xy,actual,color)
        return
    assert list(groups)==list(expected)
    for kind,points in expected.items():
        assert len(groups[kind])==len(points)
        for (x,y),(gx,gy) in zip(points,groups[kind]):
            assert math.hypot(gx-x,gy-y)<=1,(kind,gx,gy,x,y)
            if kind=='bar':
                assert pic.getpixel((int(x),math.ceil(y)))==BLUE
            else:
                assert pic.getpixel((int(x),int(y)))==ORANGE
        if kind=='line':
            for (x,y),(u,v) in zip(points,points[1:]):
                # At subpixel positions sample the exact stroke color within
                # the predeclared 1 CSS px radius around the midpoint.
                cx,cy=(x+u)/2,(y+v)/2
                assert any(pic.getpixel((i,j))==ORANGE
                           for i in range(int(cx)-1,int(cx)+2)
                           for j in range(int(cy)-1,int(cy)+2)
                           if math.hypot(i+.5-cx,j+.5-cy)<=1)


def inspect(browser,server):
    origin=f'http://127.0.0.1:{server.server_port}'
    allowed={origin+p for p in ('/','/worker.js','/view.js','/wasm.wasm')}
    folder=ROOT/'target/a17-2'
    folder.mkdir(parents=True,exist_ok=True)
    out=ROOT/mkdtemp(prefix='screens-',dir=folder)
    print(out.relative_to(ROOT))
    report=dict(browser=browser.version,wasm=digest(WASM.read_bytes()),font=font_identity(),
                fonts=digest(b'\n'.join(sorted(subprocess.check_output(['fc-list',':','family','style']).splitlines()))+b'\n'),screens={})
    page=browser.new_page(viewport={'width':1200,'height':800},device_scale_factor=1,service_workers='block')
    errors=[]

    def route(r):
        if r.request.url not in allowed or r.request.method!='GET':
            errors.append('unexpected request')
            return r.abort()
        r.continue_()

    page.context.route('**/*',route)
    page.on('pageerror',lambda _:errors.append('page error'))
    page.goto(origin+'/#reader')
    page.wait_for_function('!!window.reader')
    # Keep a separate plain-cell reference for A1.
    from a17_2 import x
    assert page.evaluate('d=>reader.openSection(new Uint8Array(d),1,1)',list(x.book(False)))=='ok'
    plain=page.locator('#page').screenshot(path=out/'plain.png')
    a1=Image.open(out/'plain.png').crop((0,0,80,24)).tobytes()
    report['plain']=digest(plain)
    seq=1
    for case in CASES:
        first=None
        for changed in (False,True):
            name=case+('-changed' if changed else '')
            data=zip_parts(parts(case,changed))
            seq+=1
            status=page.evaluate('([d,i])=>reader.openSection(new Uint8Array(d),i,1)',[list(data),seq])
            assert status=='ok',(name,status)
            rows=page.locator('#page svg[data-order]').evaluate_all("""nodes=>nodes.map(n=>{
                const {x,y,right,bottom}=n.getBoundingClientRect();
                const groups={};
                for(const g of n.querySelectorAll('[data-chart]')){
                    const kind=g.dataset.chart;
                    groups[kind]=kind==='doughnut'?g.querySelectorAll('path').length:
                        Array.from(g.querySelectorAll('circle,rect'),m=>{
                            const r=m.getBoundingClientRect();
                            return [r.x+r.width/2,kind==='bar'?r.y:r.y+r.height/2];
                        });
                }
                return {text:n.textContent,bounds:[x,y,right,bottom],groups};
            })""")
            cell,chart=rows
            assert cell['text']=='7' and cell['bounds']==[0,0,80,24]
            assert all(abs(a-b)<=1 for a,b in zip(chart['bounds'],[84,50,484,290]))
            raw=page.locator('#page').screenshot(path=out/(name+'.png'))
            image=Image.open(out/(name+'.png')).convert('RGB')
            assert image.crop((0,0,80,24)).tobytes()==a1
            ref,expected=reference(case,changed)
            ref.save(out/(name+'-reference.png'))
            inspect_plot(image,case,chart['groups'],expected)
            if changed:
                assert raw!=first
            first=raw
            # A19. Emit one receipt per element only after the DOM and pixel checks above.
            report['screens'][name]=dict(
                elements=[dict(id=k,D=True,S=True,V=True,Q=True) for k in ('A1','chart')],
                input=digest(data),png=digest(raw),dom=rows,
                reference=digest((out/(name+'-reference.png')).read_bytes()))
    assert not errors and set(server.served)=={report['wasm']}
    (out/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    print('A17-2: 8 charts and 8 A1 cells, E 16/16, F 16/16')


if __name__=='__main__':
    if not __debug__:
        sys.exit('A17-2 requires assertions')
    handler=partial(CandidateHandler,directory=str(vertical.SITE))
    with ThreadingHTTPServer(('127.0.0.1',0),handler) as server,sync_playwright() as api:
        server.served=[]
        Thread(target=server.serve_forever,daemon=True).start()
        try:
            ci=os.environ.get('GITHUB_ACTIONS')=='true'
            browser=api.chromium.launch(args=['--no-sandbox'],executable_path=(
                None if ci else os.environ.get('CHROME_BIN','/usr/bin/chromium')))
            inspect(browser,server)
            browser.close()
        finally:
            server.shutdown()
