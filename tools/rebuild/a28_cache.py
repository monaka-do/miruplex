"""Offline A28 A/B. No production imports of the cache worker."""
from base64 import b64encode
from functools import partial
from http.server import ThreadingHTTPServer
from io import BytesIO
import json
import math
import os
from pathlib import Path
import platform
from statistics import median
import subprocess
from tempfile import TemporaryDirectory, mkdtemp
from threading import Thread
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

import numpy as np
from playwright.sync_api import sync_playwright
import a28_compare as bench
from a28_compare import ROOT, check, fg, trial
import a28_fixed as fixed
import a28_stream as stream

HERE = Path(__file__).parent
PINS = dict(fixed.PINS,
    standalone='d5f158f55c165405f350a69f18d879a679b99137622f341ba67a570e7fa7b118',
    rgba2='88f7971361f87f66a720b303d9a04d723f6d76f36a097fc9d22e1f9caad053aa',
    native2='cd262bedcc709999e32dd04216eb150efa51b10529feca4e82a9307fa47b1396',
    screen2='35cee74fe697d2c7732cc06aede881251e466d1c0f4cd3f4ac46e96bdc1536ff')

# Diagnostic ABI. No raw image embedded. Full PNG validation and accounting
# on hits too. Only skip the 2x2 colour synthesis in the isolated build.
ABI = """
        thread_local! {
            static INPUT: std::cell::RefCell<Vec<u8>> = std::cell::RefCell::new(vec![0;93536+518400]);
            static OUTPUT: std::cell::RefCell<Vec<u8>> = const { std::cell::RefCell::new(Vec::new()) };
        }
        #[no_mangle]
        pub extern "C" fn input() -> *mut u8 { INPUT.with_borrow_mut(|v|v.as_mut_ptr()) }
        #[no_mangle]
        pub extern "C" fn clear() {
            INPUT.with_borrow_mut(|v|v.fill(0));
            OUTPUT.with_borrow_mut(|v|{v.fill(0);v.clear()});
        }
        #[no_mangle]
        pub extern "C" fn run(emit:u32) -> usize {
            let mut left = [1920*1080, 5761*1080, 518400];
            let result=INPUT.with_borrow(|v| media::stream_bg::decode(
                emit==1,&v[..93536],&v[93536..],|a,b,c| {
                    for (n,used) in left.iter_mut().zip([a,b,c]) {
                        *n=usize::checked_sub(*n,used).ok_or(2u8)?;
                    }
                    Ok(())
                }));
            let Ok(data)=result else {return 0};
            if left!=[0;3] || data.len()!=emit as usize*2073600 { return 0; }
            if emit==0 {return 1;}
            OUTPUT.with_borrow_mut(|v|{*v=data;v.as_ptr() as usize})
        }
    }
}
"""


def wasm(folder,profile=False,fast=False,early=False):
    media = ROOT/'src/rebuild/src/package/office/media.rs'
    text = media.read_text()
    header = text[text.index('const SIGNATURE:'):text.index('pub(super) fn rgb_stream')]
    src = trial.WRAPPER.split('        pub fn run()')[0].replace('/* header */',header)+ABI
    (folder/'cache.rs').write_text(src)
    stream_src = (media.parent/'media/stream_bg.rs').read_text().split('/// Only for a caller')[0]
    for old,new in [('fn decode(', 'fn decode(emit: bool,'),
                    ('if y % 2 == 1 {','if emit && y % 2 == 1 {'),
                    ('Vec::with_capacity(PIXELS * 4)', 'Vec::with_capacity(if emit {PIXELS*4} else {0})')]:
        check(stream_src.count(old)==1)
        stream_src = stream_src.replace(old,new)
    if early:
        # Hit only after pinned input verification and committed full decode.
        # Keep mask, PNG payload/CRC and all row reservations on both paths.
        marker='    let mut decoder = Decompress::new(true);'
        check(stream_src.count(marker)==1)
        stream_src=stream_src.replace(marker, """    if !emit {
        for y in 0..H {
            charge(W, ROW, if y % 2 == 0 { 0 } else { W / 2 })?;
        }
        return Ok(Vec::new());
    }
"""+marker)
    if fast:
        from a28_profile import candidate
        stream_src=candidate(stream_src)
    if profile:
        from a28_profile import instrument
        stream_src=instrument(stream_src)
    (folder/'package/office/media/stream_bg.rs').write_text(stream_src)
    target = 'wasm32-unknown-unknown'
    deps = ROOT/'target/rebuild-vertical'/target/'release/deps'
    cmd = ['rustc','--target',target,'--edition=2021','--crate-type=cdylib',
           '-O','-C','panic=abort','-C','link-arg=--max-memory=67108864',
           '-L',f'dependency={deps}',folder/'cache.rs','-o',folder/'cache.wasm']
    for name,version in [('flate2','1.1.11'),('crc32fast','1.5.6')]:
        lib = next(p for p in sorted(deps.glob(f'lib{name}-*.rlib'))
                   if f'/{name}-{version}/src/' in (deps/(p.stem[3:]+'.d')).read_text())
        cmd.extend(['--extern',f'{name}={lib}'])
    subprocess.run(cmd,check=True,timeout=60)
    return (folder/'cache.wasm').read_bytes()


def encode(b):
    return b64encode(b).decode()


def prepare(browser,server,binary,wasm_bytes,errors,alternate=None):
    origin=f'http://127.0.0.1:{server.server_port}'
    page,high=[trial.reader(browser,origin,n,errors) for n in (1,2)]
    parts,raw=fixed.inputs()
    png=trial.probe.fixed()
    inputs={}

    def masks(native,hidden):
        fixed.masks(native,hidden)
        for p in native:
            inputs[p]=dict(png=encode(png),native=encode(native[p].tobytes()),
                           screen=encode(hidden[p].astype(np.uint8).tobytes()))

    base,planes,privacy=bench.surfaces(page,high,binary,foreground=raw,verify_masks=masks)
    high.close()
    check(fg.digest(base.tobytes())==PINS['rgba2'])
    planes[2]=base
    inputs[2]=dict(png=encode(png),native=encode(bytes([15])*518400),screen=encode(bytes(518400)))
    page.evaluate(bench.JS.read_text(),'a28-worker')
    # Confirm the existing standalone fixture via Reader, including its blank slide.
    buf=BytesIO()
    with ZipFile(buf,'w') as z:
        for key,value in stream.large().items():
            z.writestr(ZipInfo(key),value,ZIP_DEFLATED)
    single=buf.getvalue()
    check(fg.digest(single)==PINS['standalone'])
    for p in [2,1]:
        check(page.evaluate('([b,p])=>reader.openCompatible(new Uint8Array(b),1,p)',
                            [list(single),p])=='ok')
        svg=page.locator('#page > svg')
        with bench.Image.open(BytesIO(svg.screenshot())) as img:
            check(img.size==(960,540))
            if p==2:
                check(fg.digest(img.convert('RGBA').tobytes())==PINS['rgba2'])
            else:
                check(img.convert('RGB').getcolors(1)==[(518400,(255,255,255))])
    page.evaluate(bench.SETUP)
    bench.layer(page,0,None,None)
    page.evaluate('()=>{layers[2]=layers[0]}')
    refs={}
    for p in (1,4,2):
        check(fg.digest(planes[p].tobytes())==PINS['rgba'+str(p)])
        if p!=2:
            bench.layer(page,p,raw,parts)
        refs[p]=[bench.reference(page,p,data) for data in (planes[p],base)]
    page.evaluate('()=>{reader.clear();host.replaceChildren()}')
    check(not errors and set(server.served)=={PINS['wasm']})
    script='const pins='+json.dumps(PINS)+';\n'+(HERE/'a31_pool.js').read_text()+'\n'+(HERE/'a28_cache_worker.js').read_text()
    page.context.route(origin+'/a28_cache_worker.js',lambda route: route.fulfill(
        content_type='application/javascript',body=script))
    def start(module):
        return page.evaluate((HERE/'a28_cache.js').read_text(),
                             [encode(module),{str(k):v for k,v in inputs.items()}])
    boot=start(wasm_bytes)
    if alternate:
        page.evaluate('()=>{window.original={trip,cacheShot,cacheTests}}')
        boot=[boot,start(alternate)]
    return page,refs,boot,privacy


def pair(values):
    data=sorted(values)
    check(len(data)==100)
    return [round(median(data),3),round(data[94],3)]


def measure(page,refs,out,result):
    names=['fixed','standalone']
    cases=[(name,flag) for name in names for flag in (False,True)]
    rows={f'{name}-{int(flag)}':[] for name,flag in cases}
    for i in range(110):
        shift=i%4
        for name,flag in cases[shift:]+cases[:shift]:
            trip=page.evaluate('trip',[name,flag])
            if i>=10:
                rows[f'{name}-{int(flag)}'].append(trip)
        if i in (9,59,109):
            print('rounds',i+1,flush=True)
    result['loadEnd']=os.getloadavg()
    shots={}
    for name,flag in cases:
        k=f'{name}-{int(flag)}'
        trips=rows[k]
        images=[r for t in trips for r in t if not r.get('blank')]
        hits=sum(r['hit'] for r in images)
        row=dict(hits=hits,misses=len(images)-hits if flag else 0,
                 peakEntries=max(r['entries'] for r in images),skips=sum(r['skipped'] for r in images))
        for stage,i in [('first',0),('revisit',2)]:
            row[stage]={f:pair(t[i][f] for t in trips) for f in
                        ['total','ready','safety','lookup','store','generate','wire','transferDisplay']}
        for i,p in enumerate([1,4,1] if name=='fixed' else [2,0,2]):
            status=page.evaluate('cacheShot',[name,flag,i])
            check(bool(status.get('hit'))==(flag and i==2))
            png,pixels=bench.shot(page)
            check(bench.diff(shots.setdefault(p,pixels),pixels)[0]==0)
            if p:
                row[f'pixel{p}']=[bench.diff(pixels,ref) for ref in refs[p]]
            if i==2:
                (out/f'{k}.png').write_bytes(png)
        result[k]=row
    for name in names:
        a,b=[result[f'{name}-{i}'] for i in [0,1]]
        diff=a['revisit']['total'][1]-b['revisit']['total'][1]
        saving=diff/a['revisit']['total'][1]
        cost=b['first']['total'][1]/a['first']['total'][1]-1
        result[name]=dict(savedMs=diff,savedFraction=saving,firstCost=cost,
                          timePass=diff>=5 and saving>=.15 and cost<=.05)
    (out/'raw.json').write_text(json.dumps(rows))


def main():
    import argparse
    parser=argparse.ArgumentParser()
    mode=parser.add_mutually_exclusive_group()
    mode.add_argument('--profile',action='store_true')
    mode.add_argument('--compare-paeth',action='store_true')
    mode.add_argument('--compare-early',action='store_true')
    args=parser.parse_args()
    out=Path(mkdtemp(prefix='a28-cache-',dir=ROOT/'target'))
    print(out.relative_to(ROOT),flush=True)
    errors=[]
    with TemporaryDirectory(dir=ROOT/'target') as tmp:
        binary=trial.build(Path(tmp))
        module=wasm(Path(tmp),args.profile)
        fast=wasm(Path(tmp),fast=True) if args.compare_paeth else None
        if args.compare_early:
            fast=wasm(Path(tmp),early=True)
        handler=partial(fg.CandidateHandler,directory=str(fg.vertical.SITE))
        with ThreadingHTTPServer(('127.0.0.1',0),handler) as server,sync_playwright() as api:
            server.served=[]
            Thread(target=server.serve_forever,daemon=True).start()
            try:
                browser=api.chromium.launch(executable_path=os.getenv('CHROME_BIN','/usr/bin/chromium'),
                    args=['--no-sandbox','--disable-background-networking'])
                page,refs,boot,privacy=prepare(browser,server,binary,module,errors,fast)
                result=dict(pins=PINS,os=platform.platform(),browser=browser.version,
                    workerInitMs=boot,decoder=fg.digest(module),privacy=privacy,load=os.getloadavg())
                if fast:
                    from a28_profile import compare
                    result['candidate']=fg.digest(fast)
                    compare(page,refs,out,result,early=args.compare_early)
                else:
                    measure(page,refs,out,result)
                if args.profile:
                    from a28_profile import summarize
                    summarize(result,out)
                if fast:
                    result['controlResources']=page.evaluate('original.cacheTests')
                result['resources']=page.evaluate('cacheTests')
                check(not errors)
                result['external']=len(errors)
                browser.close()
            finally:
                server.shutdown()
    (out/'report.json').write_text(json.dumps(result,indent=2))
    print(result['resources'],result['fixed'],result['standalone'])


if __name__=='__main__':
    main()
