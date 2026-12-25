"""Opt-in A28 comparison. Only pinned slides 1 and 4, no product entry point."""
import argparse
from functools import partial
from http.server import ThreadingHTTPServer
import json
import os
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory, mkdtemp
from threading import Thread, Event

import numpy as np
from playwright.sync_api import sync_playwright

import a28_compare as bench
from a28_compare import ROOT, check, fg, trial

MODES = ['image', 'bitmap', 'rgba']
RUN = """async args=>{
    let last=performance.now(), gap=0;
    const beat=()=>{const t=performance.now();gap=Math.max(gap,t-last);last=t};
    const timer=setInterval(beat,1);
    try {
        const result=await runBitmap(args);
        beat();
        return {...result,gap};
    } finally {clearInterval(timer)}
}"""


def task_ms(cdp):
    metrics = cdp.send('Performance.getMetrics')['metrics']
    return next(m['value'] for m in metrics if m['name']=='TaskDuration')*1000


def memory_trial(session, page, args):
    # Separate probe to avoid perturbing timed runs. Shared pages count per PID.
    procs = session.send('SystemInfo.getProcessInfo')['processInfo']
    files = [Path(f"/proc/{p['id']}/statm") for p in procs]
    stop = Event()
    samples = []

    def poll():
        while not stop.is_set():
            rss = 0
            for path in files:
                try:
                    rss += int(path.read_text().split()[1])
                except FileNotFoundError:
                    pass
            samples.append(rss*os.sysconf('SC_PAGE_SIZE')/2**20)
            stop.wait(.002)

    thread = Thread(target=poll)
    thread.start()
    try:
        check(page.evaluate('runBitmap',args)['status']=='ok')
    finally:
        stop.set()
        thread.join()
    check(len(samples)>1 and min(samples)>0)
    return dict(peakMiB=max(samples), n=len(samples), baseline=samples[0])


def inspect(browser, server, binary, out, fixed=False):
    errors = []
    origin = f'http://127.0.0.1:{server.server_port}'
    page, high = [trial.reader(browser,origin,n,errors) for n in (1,2)]
    if fixed:
        import a28_fixed
        parts,raw = a28_fixed.inputs()
        base, planes, privacy = bench.surfaces(page,high,binary,foreground=raw,verify_masks=a28_fixed.masks)
        for pos in (1,4):
            a28_fixed.pin(f'rgba{pos}',planes[pos].tobytes())
    else:
        base, planes, privacy = bench.surfaces(page,high,binary)
        parts = fg.derivative()
        raw = fg.fg.pack(parts)
    high.close()
    script = Path(__file__).with_name('a28_bitmap_worker.js')
    page.context.route(origin+'/'+script.name,lambda route: route.fulfill(
        content_type='application/javascript',body=script.read_text()))
    page.evaluate(bench.JS.read_text(),'a28-worker')
    page.evaluate(bench.SETUP)
    page.evaluate(Path(__file__).with_suffix('.js').read_text())
    refs = {}
    for pos in (1,4):
        bench.layer(page,pos,raw,parts)
        bench.upload(page,pos,planes[pos])
        refs[pos] = [bench.reference(page,pos,x) for x in (planes[pos],base)]
    page.evaluate("()=>document.querySelector('#page').replaceChildren()")
    check(not errors and server.served and set(server.served)=={fg.digest(fg.WASM.read_bytes())})
    report = dict(browser=browser.version, wasm=server.served[0], privacy=privacy,
                  results={}, faults={}, unsupported=[])
    if fixed:
        a28_fixed.measure(browser,page,planes,refs,report,out)
        check(not errors)
        report['externalAttempts'] = len(errors)
        (out/'report.json').write_text(json.dumps(report,indent=2))
        print('OK',len(report['results']),report['bitmaps'],report['unsupported'])
        return
    cdp = page.context.new_cdp_session(page)
    session = browser.new_browser_cdp_session()
    cdp.send('Performance.enable')
    rows = {}
    for i in range(11):
        for m in MODES[i%3:]+MODES[:i%3]:
            for p in ([4,1] if i%2 else [1,4]):
                key = f'{m}-{p}'
                if key in report['unsupported']:
                    continue
                page.evaluate('clearBitmap')
                cdp.send('HeapProfiler.collectGarbage')
                start = task_ms(cdp)
                r = page.evaluate(RUN,[m,p])
                r['main'] = task_ms(cdp)-start
                if r['status']=='unsupported' and i==0:
                    report['unsupported'].append(key)
                    continue
                if r['status']!='ok':
                    raise RuntimeError((key,r))
                rows.setdefault(key,[]).append(r)
    for key, runs in rows.items():
        m, pos = key.split('-')
        p = int(pos)
        check(len(runs)==11 and len({r['bytes'] for r in runs})==1)
        stats = dict(bytes=runs[0]['bytes'], inputEachWay=runs[0]['inputEachWay'])
        check(all(r['inputEachWay']==(0 if m=='rgba' else 2073600) for r in runs))
        for field in ('ready','elapsed','workerMs','roundTrip','main','gap'):
            values = [r[field] for r in runs[1:]]
            stats[field] = [round(median(values),3),round(max(values),3)]
        page.evaluate('clearBitmap')
        stats['rss'] = memory_trial(session,page,[m,p])
        png, composite = bench.shot(page)
        (out/f'{key}.png').write_bytes(png)
        stats['after'],stats['before'] = [bench.diff(composite,x) for x in refs[p]]
        page.evaluate("""()=>host.querySelectorAll('svg > :not([data-test-bg])').forEach(n=>n.remove())""")
        white = bench.shot(page)[1]
        page.evaluate("async()=>{host.style.background='black';await tick()}")
        dark = bench.shot(page)[1]
        page.evaluate("()=>{host.style.background='white'}")
        data = planes[p]
        check(np.array_equal(white,np.where(data[:,:,3,None]==0,255,data[:,:,:3])))
        check(np.array_equal(dark,data[:,:,:3]))
        report['results'][key] = stats
    for p in ('1','4'):
        if 'bitmap-'+p in rows:
            check((out/f'bitmap-{p}.png').read_bytes()==(out/f'rgba-{p}.png').read_bytes())
    page.evaluate('clearBitmap')
    for m in MODES[:2]:
        if m+'-1' in report['unsupported']:
            continue
        for fault in ['late','cancel','send','limit' if m=='image' else 'unsupported']:
            status = page.evaluate('runBitmap',[m,1,fault])['status']
            check(status==('failed' if fault=='send' else fault))
            check(page.evaluate('()=>!host.childElementCount && !urls.size'))
            report['faults'][m+'-'+fault] = status
    counts = report['bitmaps'] = page.evaluate('bitmapCounts')
    check(counts['created']==counts['closed']+counts['workerClosed']+counts['consumed'])
    if 'bitmap-1' not in report['unsupported']:
        check(counts['closed']==1 and counts['workerClosed']==2)
    for p in (1,4):
        digest = page.evaluate("""async p=>Array.from(new Uint8Array(
            await crypto.subtle.digest('SHA-256',samples[p]))).map(x=>x.toString(16).padStart(2,'0')).join('')""",p)
        check(digest==fg.digest(planes[p].tobytes()))
    check(not errors)
    (out/'raw.json').write_text(json.dumps(rows))
    (out/'report.json').write_text(json.dumps(report,indent=2))
    print('OK',len(rows),'conditions',counts,'unsupported',report['unsupported'])


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--worker',action='store_true',required=True)
    parser.add_argument('--fixed-mask',action='store_true')
    args = parser.parse_args()
    out = Path(mkdtemp(prefix='a28-bitmap-',dir=ROOT/'target'))
    print(out.relative_to(ROOT),flush=True)
    with TemporaryDirectory(dir=ROOT/'target') as tmp:
        binary = trial.build(Path(tmp))
        handler = partial(fg.CandidateHandler,directory=str(fg.vertical.SITE))
        with ThreadingHTTPServer(('127.0.0.1',0),handler) as server, sync_playwright() as api:
            server.served = []
            Thread(target=server.serve_forever,daemon=True).start()
            try:
                browser = api.chromium.launch(args=['--no-sandbox','--disable-background-networking'],
                    executable_path=os.environ.get('CHROME_BIN','/usr/bin/chromium'))
                inspect(browser,server,binary,out,args.fixed_mask)
                browser.close()
            finally:
                server.shutdown()
