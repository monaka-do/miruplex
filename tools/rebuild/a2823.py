"""Fixed, offline A28-23 transport experiment. No product input or deployment."""
from base64 import b64encode
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
from random import Random
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from PIL import Image
from playwright.sync_api import sync_playwright

import a2819
import a2822
import a28_raster_probe as host
from a28_raster_probe import check

ROOT = host.ROOT
HERE = Path(__file__)
SCRIPT = HERE.with_suffix('.js').read_text()
CAP = 512 << 10


def formal(tmp):
    sys.path.insert(0,str(ROOT/"tools"))
    import check_tla
    jar = Path(os.environ.get('A2823_TLC',check_tla.JAR)).resolve()
    check(sha256(jar.read_bytes()).hexdigest()==check_tla.SHA)
    for suffix in ('tla','cfg'):
        shutil.copy(ROOT/'formal/tla'/f'ImageTransfer.{suffix}', tmp)
    log = subprocess.check_output(['java','-XX:+UseParallelGC','-Xmx512m','-cp',jar,
                                   'tlc2.TLC','-workers','1','ImageTransfer'],
                                  cwd=tmp,timeout=60,text=True)
    check('No error has been found' in log)
    rows = [[int(i) for i in row.split(',')] for row in re.findall(r'<<"transfer", ([0-9, ]+)>>',log)]
    rows = sorted(set(map(tuple,rows)))
    events = [list(row[:4]) for row in rows]
    check(set(map(tuple,events))=={(4,h,z,n) for h in range(5) for z in [0,1]
                                   if not z or not h for n in range(6)})
    rng = Random(2823)
    for h in (0,1,CAP-1,CAP):
        for n in (0,CAP-h-1,CAP-h,CAP-h+1):
            if n>=0:
                events.append([CAP,h,0,n])
    for _ in range(4096):
        h = rng.randrange(CAP+1)
        events.append([CAP,h,0,rng.choice([0,1,CAP-h,CAP-h+1,rng.randrange(1<<32)])])
    lean = os.environ.get('A2823_LEAN','lean')
    check('version 4.19.0,' in subprocess.check_output([lean,'--version'],text=True))
    text = subprocess.check_output([lean,'--run',ROOT/'formal/ImageTransfer.lean'],
                                   input=''.join(' '.join(map(str,e))+'\n' for e in events),
                                   text=True,timeout=90)
    axioms = [line for line in text.splitlines() if 'depends on axioms:' in line]
    check(len(axioms)==4 and 'sorry' not in text)
    expected = [list(map(int,l.split()[1:])) for l in text.splitlines() if l.startswith('S ')]
    check(len(events)==len(expected) and [list(r[4:]) for r in rows]==expected[:len(rows)])
    return events,expected,dict(lean=axioms,tlc=len(rows),cases=len(events))


def plane(image):
    return [b64encode(image.tobytes()).decode('ascii'),*image.size,sha256(image.tobytes()).hexdigest()]


def build(folder,source):
    deps = a2822.TARGET/'debug/deps'
    binary = folder/'probe'
    cmd = ['rustc','--edition=2021','-O',source,'-L',f'dependency={deps}','-o',binary]
    for name in ('jpeg_decoder','png'):
        lib, = deps.glob('lib'+name+'-*.rlib')
        cmd.extend(['--extern',f'{name}={lib}'])
    subprocess.run(cmd,env=dict(os.environ,A28_PINNED_PART=str(folder/'part')), check=True)
    return binary


def fixtures(tmp):
    docs = host.pinned(host.inputs())
    for prefix,(index,length,pin) in host.PINS.items():
        raw, = [v for k,v in docs.items() if k.startswith(prefix)]
        png = index==33
        with ZipFile(BytesIO(raw)) as z:
            a2819.verify_xml(z,png)
            a,b = z.infolist()[index-1:index+1]
            check(a.file_size==b.file_size==length and z.read(a)==z.read(b))
            part = z.read(a)
        host.admit(part,png,pin)
        (tmp/'part').write_bytes(part)
        binary = build(tmp,HERE.with_name('a2819.rs'))
        planes = []
        for mode in (['background'] if png else a2819.MODES):
            _,(encoded,w,h,digest) = a2819.measure(binary,mode,part)
            from base64 import b64decode
            with Image.open(BytesIO(b64decode(encoded))) as im:
                item = plane(im)
            check(item[1:]==[w,h,digest])
            planes.append(item)
        yield ('background' if png else 'four'),planes
        if not png:
            binary = build(tmp,HERE.with_name('a28_raster_probe.rs'))
            rgb,_ = host.decode(binary,'photo')
            yield 'photo',[plane(Image.frombytes('RGB',(794,596),rgb).convert('RGBA'))]
    small = plane(Image.new('RGBA',(256,256),(42,72,65,255)))
    yield 'pair',[small,small]
    for h in [255,256,257]:
        image = Image.new('RGBA',(512,h),(45,109,24,255))
        yield str(h),[plane(image)]
    yield 'noise',[plane(Image.frombytes('RGB',(768,512),Random(2823).randbytes(768*512*3)).convert('RGBA'))]


def profile(browser, name, planes):
    context = browser.new_context(offline=True,service_workers='block')
    try:
        page = context.new_page()
        requests = []
        def intercept(route):
            requests.append(route.request.url=='https://a2823.invalid/')
            if requests==[True]:
                route.fulfill(content_type='text/html',body='<!doctype html><body></body>')
            else:
                route.abort()
        context.route('**/*',intercept)
        page.goto('https://a2823.invalid/')
        cdp = browser.new_browser_cdp_session()
        page.evaluate('items => {window.templates=items.map(([b,w,h,sha])=>[Uint8ClampedArray.from(atob(b),c=>c.charCodeAt(0)),w,h,sha]);}',planes)
        def run(png, fault=None):
            cpu, rss = a2822.processes(cdp)
            result = page.evaluate(SCRIPT,[None,png,None,fault])
            after, held = a2822.processes(cdp)
            live = page.evaluate('''() => {
                const n=document.body.childElementCount;
                window.retained?.release();
                return [n,document.body.childElementCount,!!window.retained,window.settled];
            }''')
            check(live==[0 if 'error' in result else len(planes),0,False,[0,1]])
            result.update(beforeKiB=rss,heldKiB=held,
                          cpuMs=round(1000*sum(after[k]-cpu[k] for k in after.keys() & cpu.keys()),2))
            error = fault or ('limit' if (name=='noise' or
                                           not png and name not in ('pair','255','256')) else None)
            check(result.get('error')==error)
            if error:
                check(result['held']==0)
                if error=='limit':
                    check(result['attempted']>CAP)
            else:
                check(0<result['held']<=CAP and result['canvas']==rgba)
            return result
        rgba = sum(w*h*4 for _,w,h,_ in planes)
        runs = {'png':[],'rgba':[]}
        for i in range(3):
            for png in [bool(i%2),not bool(i%2)]:
                runs['png' if png else 'rgba'].append(run(png))
        if name in ('pair','four'):
            for png in (False,True):
                run(png,'partial')
                run(png,'hidden')
                if name=='pair':
                    run(png,'draw')
        check(requests==[True])
        cdp.detach()
        return dict(rgbaBytes=rgba,**runs)
    finally:
        context.close()


def main():
    with TemporaryDirectory(dir=ROOT/'target') as temp, sync_playwright() as pw:
        folder = Path(temp)
        events,expected,report = formal(folder)
        browser = pw.chromium.launch(executable_path=os.environ.get('CHROME_BIN','/usr/bin/chromium'))
        try:
            report['browser'] = browser.version
            page = browser.new_page(offline=True)
            check(page.evaluate(SCRIPT,[events])==expected)
            page.close()
            for name,planes in fixtures(folder):
                print(name,file=sys.stderr,flush=True)
                report[name] = profile(browser,name,planes)
        finally:
            browser.close()
    print(json.dumps(report,indent=2))


if __name__=='__main__':
    main()
