"""Fixed offline A31 trial. No product documents, no publication."""
from base64 import b64decode
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from PIL import Image, ImageDraw
from playwright.sync_api import sync_playwright

import a2823
from a28_raster_probe import check

HERE = Path(__file__).parent
MIB = 1048576


def rect(x,y,w,h,color):
    return dict(kind='rect', x=x,y=y,w=w,h=h,color=color)


def raster(plane, x=0, y=0):
    data,w,h,digest = plane
    return dict(kind='image', x=x,y=y,w=w,h=h,rgba=data,sha=digest)


def scene(w,h,layers):
    return dict(width=w,height=h,layers=layers)


def reference(s):
    out = Image.new('RGBA',(s['width'],s['height']))
    pen = ImageDraw.Draw(out)
    for layer in s['layers']:
        x,y,w,h = (layer[k] for k in ('x','y','w','h'))
        if layer['kind']=='rect':
            pen.rectangle((x,y,x+w-1,y+h-1),fill=layer['color'])
        else:
            img = Image.frombytes('RGBA',(w,h),b64decode(layer['rgba']))
            out.alpha_composite(img,(x,y))
    return sha256(out.tobytes()).hexdigest()


def samples(folder):
    # Use strict package geometry as the vector layer, add the same synthetic
    # RGBA control for each. This does not imply image support in each reader.
    sys.path.insert(0,str(a2823.ROOT/'tests/rebuild'))
    import formats
    tile = Image.new('RGBA',(48,24),'#078668')
    ImageDraw.Draw(tile).rectangle((4,4,12,12),fill=(0,0,0,0))
    for key,doc,expected,pages in formats.trials():
        if key not in ('P1/Strict/base','X1/Strict/sparse','D1/Strict/space'):
            continue
        out = formats.run(doc)
        check(out['status']==expected=='strict')
        item = out['pages'][0]['items'][0]
        check(all(item[k]==pages[0][0][k] for k in ('rect','ink','fill')))
        x,y,w,h = map(int,item['rect'])
        yield key,scene(960,240,[rect(x,y,w,h,'#'+(item['fill'] or item['ink'])),
                                  raster(a2823.plane(tile),x,y),rect(x+22,y,5,20,'#ef7140')])
    for key,planes in a2823.fixtures(folder):
        if key=='pair':
            break
        if key=='four':
            layers = [raster(p,327*(i%2),327*(i//2)) for i,p in enumerate(planes)]
            w,h = 654,654
        else:
            _,w,h,_ = planes[0]
            layers = [raster(planes[0])]
        yield key,scene(w,h,[rect(0,0,w,h,'#83bdd7'),*layers,rect(24,60,160,15,'#de6624')])
    yield 'full',scene(1024,1024,[raster(a2823.plane(Image.new('RGBA',(1024,1024),'#332211'))),
                                   rect(8,8,42,42,'#bcecf5')])


SCRIPT = """async ([s,tests])=>{
    const rows=[];
    for (const [fault,limit,waiting,reps] of tests) {
        const m=1048576;
        const pool=imageEpoch(16*m,Array(waiting).fill(16*m),true,limit);
        const old=pool.acquire(4*m);
        if (!old) throw Error('old reservation');
        const start=performance.now();
        let first;
        for(let i=0;i<reps;i++) {
            const result=await draw(pool,s,fault);
            if(pool.used!==4*m) throw Error('leak');
            if(i && JSON.stringify(first)!==JSON.stringify(result)) throw Error('repeat');
            first=result;
        }
        if(!pool.release(old)||pool.used!==0||pool.release(old)) throw Error('release');
        rows.push({...first,ms:performance.now()-start});
    }
    return rows;
}"""


def run(page,name,s):
    correct = reference(s)
    reversed_scene = dict(s,layers=list(reversed(s['layers'])))
    check(correct != reference(reversed_scene))
    amounts = [4*v['w']*v['h'] for v in s['layers'] if v['kind']=='image']
    cost = 12*s['width']*s['height']+sum(amounts)+max(amounts)
    boundary = cost+4*MIB
    cases = [
        ('',32*MIB,1,5,'ok'), ('',boundary,1,1,'ok'), ('',boundary-1,1,1,'budget'),
        ('throw',32*MIB,1,1,'exception'), ('late',32*MIB,1,1,'late'),
        ('corrupt',32*MIB,1,1,'invalid'), ('',32*MIB,5,1,'budget')]
    rows = page.evaluate(SCRIPT,[s,[row[:4] for row in cases]])
    for row,case in zip(rows,cases,strict=True):
        check(row['reason']==case[-1] and row['peak']==(0 if case[-1]=='budget' else cost))
        check(row['hash']==(correct if case[-1]=='ok' else None))
    other, = page.evaluate(SCRIPT,[reversed_scene,[['',32*MIB,1,1]]])
    check(other['reason']=='ok' and other['hash']==reference(reversed_scene))
    return dict(name=name,peak=cost,trials=sum(c[3] for c in cases)+1,ms5=rows[0]['ms'])


def controls(page):
    bad = raster(a2823.plane(Image.new('RGBA',(1,1),(1,0,0,0))))
    ok = raster(a2823.plane(Image.new('RGBA',(1,1),'red')))
    cases = [([bad],'hidden'),([ok]*33,'limit'),([dict(ok,rgba='!AAA/w==')],'invalid'),
             ([dict(ok,kind='url')],'invalid'),([dict(ok,x=-1)],'invalid')]
    for layers, reason in cases:
        result, = page.evaluate(SCRIPT,[scene(1,1,layers),[['',32*MIB,1,1]]])
        check(result['reason']==reason and result['hash'] is None)
    # Repeat the maximum placement count. One more is refused above.
    many = scene(1,1,[ok]*32)
    result, = page.evaluate(SCRIPT,[many,[['',32*MIB,1,100]]])
    check(result['reason']=='ok' and result['hash']==reference(many))
    check(result['peak']==32*4+4+12)
    return len(cases)+100


def navigation(page):
    tile = Image.new('RGBA',(20,20),'#298866')
    s = scene(20,20,[raster(a2823.plane(tile)),rect(6,6,8,8,'#223344')])
    page.evaluate("""async ([s,expected])=>{
        const check = good => { if(!good) throw Error('navigation'); };
        const m=1048576, cost=8000;
        const pool=imageEpoch(16*m,[16*m],true,4*m+cost);
        const old=pool.acquire(4*m);
        const view = new TrialView();
        const render = fault => view.move(()=>draw(pool,s,fault));
        check(await render(null)==='ok');
        const previous = () => {
            const [hash,n]=view.snapshot();
            check(hash===expected && n===1);
        };
        previous();
        for (const [fault,reason] of [['throw','exception'],['late','late'],['corrupt','invalid']]) {
            check(await render(fault)===reason && pool.used===4*m);
            previous();
        }
        // The first digest is asynchronous. Before yielding the caller can
        // invalidate publication, but cannot reuse the still-reserved bytes.
        const pending=render(null);
        check(pool.used===4*m+cost);
        const second=render(null);
        check(pool.used===4*m+cost);
        check(await second==='budget' && await pending==='stale');
        check(pool.used===4*m);
        previous();
        const pendingClear=render(null);
        view.clear();
        check(pool.used===4*m+cost && !pool.acquire(1));
        check(await pendingClear==='stale');
        check(view.snapshot()[0]===null && view.snapshot()[1]===0);
        check(pool.used===4*m && pool.release(old) && !pool.release(old) && pool.used===0);
        check(await render(null)==='ok' && pool.used===0);
        previous();
    }""",[s,reference(s)])


def main():
    with TemporaryDirectory() as folder, sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv('CHROME_BIN','/usr/bin/chromium'))
        context = browser.new_context(offline=True,service_workers='block')
        requests = []
        def intercept(route):
            requests.append(route.request.url=='https://a31.invalid/')
            if requests==[True]:
                route.fulfill(content_type='text/html',body='<!doctype html>')
            else:
                route.abort()
        context.route('**/*',intercept)
        page = context.new_page()
        page.goto('https://a31.invalid/')
        page.add_script_tag(content=(HERE/'a31_pool.js').read_text()+
                            '\nconst draw='+ (HERE/'a31_draw.js').read_text()+';')
        rows = [run(page,k,s) for k,s in samples(Path(folder))]
        extra = controls(page)
        navigation(page)
        check(len(rows)==7 and requests==[True])
        print(json.dumps(dict(browser=browser.version,rows=rows,extra=extra,navigation=True)))
        browser.close()


if __name__ == '__main__':
    main()
