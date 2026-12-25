"""Linux / offline Chromium trial of synthetic images only. No viewer entry point."""
from base64 import b64encode
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
from random import Random
import sys

from PIL import Image, __version__ as PIL_VERSION
from playwright.sync_api import sync_playwright

from a2822 import processes
from a28_raster_probe import ROOT, check

SCRIPT = Path(__file__).with_suffix('.js').read_text()
MIB = 1 << 20
CAPS = [1 << n for n in range(19, 24)]
LIVE = 32 * MIB
LAYOUTS = [(960, 540, 1), (480, 270, 4), (1280, 720, 1)]


def fixtures():
    size = (1920, 1080)
    for easy in (True, False):
        pixels = (Image.new("RGB", size, (20, 45, 80)) if easy else
                  Image.frombytes("RGB", size, Random(30).randbytes(3 * size[0] * size[1])))
        for fmt in ('PNG', 'JPEG'):
            output = BytesIO()
            pixels.save(output, fmt, quality=90)
            yield ('solid' if easy else 'noise') + fmt, output.getvalue()


def run(page, cdp, dims, png, cap, live=LIVE, fault=None):
    w, h, count = dims
    check(w*h*count <= 1048576 and count <= 32)
    cpu, rss = processes(cdp)
    row = page.evaluate(SCRIPT, dict(w=w, h=h, count=count, png=png, cap=cap, live=live, fault=fault))
    after, held = processes(cdp)
    canvas = page.evaluate('''() => {
        const frames = Array.from(document.querySelectorAll('canvas'));
        window.transaction?.release();
        return [frames.length, document.body.childElementCount,
                frames.every(c=>!c.width && !c.height), !!window.transaction];
    }''')
    check(canvas == [count if row['status']=='ok' else 0, 0, True, False])
    check(0 < row['peak'] <= live and 0 <= row['sent'] <= cap)
    check(row['status']=='ok' or not row['sent'] or row['status'] in ('memory','draw'))
    row.update(beforeKiB=rss, heldKiB=held, cap=cap, live=live, fault=fault,
               cpuMs=round(1000*sum(after[k]-cpu[k] for k in after.keys() & cpu.keys()), 2))
    return row


def profile(browser, source):
    context = browser.new_context(offline=True, service_workers='block')
    cdp = browser.new_browser_cdp_session()
    try:
        page = context.new_page()
        requests = []
        def intercept(route):
            requests.append(route.request.url == 'https://a30.invalid/')
            if requests == [True]:
                route.fulfill(content_type='text/html', body='<!doctype html><body></body>')
            else:
                route.abort()
        context.route('**/*',intercept)
        page.goto('https://a30.invalid/')
        page.evaluate('''s=>{ window.sample=new Blob([Uint8Array.from(atob(s),x=>x.charCodeAt(0))]); }''',
                      b64encode(source).decode('ascii'))
        results = []
        for dims in LAYOUTS:
            w,h,count = dims
            # Same browser, independent scaling of the source on the main thread.
            ref = page.evaluate('''async ([w,h])=>{
                const bmp=await createImageBitmap(window.sample);
                const c=document.createElement("canvas");
                c.width=w; c.height=h;
                try {
                    const ctx=c.getContext("2d",{willReadFrequently:true});
                    ctx.drawImage(bmp,0,0,w,h);
                    const hash=new Uint8Array(await crypto.subtle.digest("SHA-256",ctx.getImageData(0,0,w,h).data));
                    window.expected=String(hash);
                    return Array.from(hash,b=>b.toString(16).padStart(2,"0")).join("");
                } finally {bmp.close(); c.width=c.height=0;}
            }''',[w,h])
            for png in (True, False):
                rows = []
                for repeat in range(3):
                    for cap in (CAPS if repeat%2 else reversed(CAPS)):
                        row = run(page,cdp,dims,png,cap)
                        rows.append(row)
                first = rows[0]
                required = first['sent']
                check(first['status']=='ok' and required>0)
                if not png:
                    check(required==4*w*h*count)
                for row in rows:
                    fits = required<=row['cap']
                    check((row['status'],row['sent']) == (('ok',required) if fits else ('limit',0)))
                    if fits:
                        check(row['decoded']==count and row['peak']==first['peak'])
                controls = []
                # Replay with a smaller simulated memory budget. No OS cap is changed.
                for live, expected in [(8*MIB,'memory'),(first['peak']-1,'memory'),(first['peak'],'ok')]:
                    control = run(page,cdp,dims,png,CAPS[-1],live=live)
                    check(control['status']==expected)
                    controls.append(control)
                if count==4:
                    for fault, expected in [('corrupt','invalid'),('cancel','cancel'),('draw','draw')]:
                        control = run(page,cdp,dims,png,CAPS[-1],fault=fault)
                        check(control['status']==expected)
                        check(control['decoded']==dict(corrupt=0,cancel=1,draw=4)[fault])
                        controls.append(control)
                results.append(dict(dims=dims, sha256=ref, wire='png' if png else 'rgba',
                                    required=required, runs=rows, controls=controls))
        check(requests==[True])
        return dict(bytes=len(source), sha256=sha256(source).hexdigest(), results=results)
    finally:
        cdp.detach()
        context.close()


def main():
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.environ.get('CHROME_BIN','/usr/bin/chromium'))
        try:
            report = dict(browser=browser.version, pillow=PIL_VERSION, build=sys.version.split()[0],
                          caps=CAPS, data={})
            for key, data in fixtures():
                print(key,flush=True)
                report['data'][key] = profile(browser,data)
        finally:
            browser.close()
    result = ROOT/'target/a30-load.json'
    result.parent.mkdir(parents=True,exist_ok=True)
    result.write_text(json.dumps(report,indent=2)+'\n')
    print(result.relative_to(ROOT))


if __name__=='__main__':
    main()
