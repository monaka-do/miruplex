"""Registered A28 diagnostic inputs only. Recreate and pin coverage before timing."""
from io import BytesIO
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

import numpy as np

from a28_compare import check, fg, trial

PINS = {
    'source':'8042790fd584d8ab29f4db2f6120d5da7998e3d77816ad2bca0090365c4b3916',
    'foreground':'e7495590bb1d7cad52512599f0a213d295607f89a1ad8757a5bd093b1f10f976',
    'png':'625940ba4319a8b6ab085b084a9a5f5ff40d03f9c2d4697a3cb93dacbd7d6107',
    'wasm':'ec76d50e87609ff81090a21c475572be553dcdc6a1d7fb9b20de6c4b52030c7a',
    'screen1':'dea7f9ae69660619fa8e17aa67616f992c032e05d3f4752528ef9424fca2a8cd',
    'screen4':'ac5efd1b535960620bd6deb5887047aa936cb9495146a386db1154cecf463f0a',
    'native1':'2c7bba5f7305852fc1de76bbf87a605a99bb85ff02f5aecd3277baf474710258',
    'native4':'c97f717432a0be8c1088b2d1cffc1092ff071c11282df64edf26de8d0ea424d3',
    'rgba1':'d2699603409c0cc599b2992004a7aca512bb92b3f53f794350a5132840967651',
    'rgba4':'962b28d1cf8188dbf9ad0fbe0161597af2798424faa18f3a21af867853f67e7b',
}


def pin(key, data):
    check(key in PINS and fg.digest(data)==PINS[key])


def background(data):
    check(len(data)==93536 and data[:8]==b'\x89PNG\r\n\x1a\n')
    check(data[16:26]==bytes.fromhex('00000780000004380802'))
    pin('png',data)


def reject(fn,*args):
    try:
        fn(*args)
    except ValueError:
        return
    raise AssertionError('accepted invalid control')


def inputs():
    original, = [v for k,v in fg.fg.pinned(fg.fg.inputs()).items() if k.startswith('8042790f')]
    pin('source',original)
    check(fg.fg.run(original,'--compatible')==dict(byte=0,part=33,stage='Structure',status='limit'))
    pin('wasm',fg.WASM.read_bytes())
    png = trial.probe.fixed()  # placement, both part hashes and header
    background(png)
    reject(pin,'unknown',png)
    reject(background,png[:-1]+bytes([png[-1]^1]))
    reject(background,png[:16]+bytes(8)+png[24:])
    reject(background,png[1:])
    parts = fg.derivative()
    buf = BytesIO()
    with ZipFile(buf,'w') as z:
        for key,value in parts.items():
            # The original pack() uses wall-clock ZIP timestamps.
            z.writestr(ZipInfo(key),value,ZIP_DEFLATED)
    raw = buf.getvalue()
    pin('foreground',raw)
    reject(pin,'foreground',raw[:-1])
    return parts,raw


def mask(key, plane, maximum):
    check(plane.shape==(540,960) and plane.dtype==np.uint8 and plane.max()<=maximum)
    pin(key,plane.tobytes())


def masks(native, hidden):
    check(set(native)==set(hidden)=={1,4})
    for p in (1,4):
        mask(f'native{p}',native[p],15)
        mask(f'screen{p}',hidden[p].astype(np.uint8),1)
    reject(mask,'native1',native[4],15)
    reject(mask,'native1',native[1].T,15)


def plane(page,p):
    check(p in (1,4))
    digest = page.evaluate("""async p=>{
        const a=samples[p];
        if (!(a instanceof Uint8Array) || a.length!==2073600 || a.buffer.byteLength!==a.length)
            throw Error("surface");
        return Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",a)))
            .map(x=>x.toString(16).padStart(2,"0")).join("");
    }""",p)
    check(digest==PINS[f'rgba{p}'])


def faults(page,report):
    check(page.evaluate("""async ()=>{
        try { await runBitmap(["unknown",1]); }
        catch (e) { return e.message==="unknown trial"; }
        return false;
    }"""))
    page.evaluate('stopBitmap')
    for reuse in (False,True):
        for m in ('image','bitmap'):
            if f'{m}-{int(reuse)}-1' in report['unsupported']:
                continue
            for fault in ['late','cancel','send','limit' if m=='image' else 'unsupported']:
                if reuse and fault!='unsupported':
                    first = page.evaluate('runBitmap',[m,1,'',True])
                    check(first['status']=='ok' and first['sequence']==1)
                    page.evaluate('clearBitmap')
                reply = page.evaluate('runBitmap',[m,1,fault,reuse])
                if fault!='unsupported':
                    check(reply['sequence']==(2 if reuse else 1))
                status = reply['status']
                check(status==('failed' if fault=='send' else fault))
                check(page.evaluate('()=>!host.childElementCount && !urls.size'))
                report['faults'][f'{m}-{int(reuse)}-{fault}'] = reply
                plane(page,1)
    page.evaluate('stopBitmap')
    counts = report['bitmaps'] = page.evaluate('bitmapCounts')
    check(counts['created']==counts['closed']+counts['workerClosed']+counts['consumed'])
    check(counts['transferred']==counts['closed']+counts['consumed'])
    n = sum(f'bitmap-{i}-1' not in report['unsupported'] for i in (0,1))
    check(counts['closed']==n and counts['workerClosed']==2*n)


def measure(browser,page,planes,refs,report,out):
    import json
    import os
    import platform
    from statistics import median
    import a28_compare as bench
    from a28_bitmap import RUN, memory_trial, task_ms

    cdp = page.context.new_cdp_session(page)
    session = browser.new_browser_cdp_session()
    cdp.send('Performance.enable')
    report.update(pins=PINS, os=platform.platform(), loadStart=os.getloadavg(), rounds=21)
    cases = [('image',False),('bitmap',True),('rgba',False),('bitmap',False),('image',True)]
    rows = {}
    conditions = {}
    for i in range(21):
        shift = i%len(cases)
        for m,reuse in cases[shift:]+cases[:shift]:
            for p in ((4,1) if i%2 else (1,4)):
                key = f'{m}-{int(reuse)}-{p}'
                if key in report['unsupported']:
                    continue
                page.evaluate('clearBitmap')
                plane(page,p)
                cdp.send('HeapProfiler.collectGarbage')
                start = task_ms(cdp)
                args = [m,p,'',reuse]
                r = page.evaluate(RUN,args)
                r['main'] = task_ms(cdp)-start
                if r['status']=='unsupported' and not i:
                    report['unsupported'].append(key)
                    continue
                check(r['status']=='ok')
                check(r['sequence']==(0 if m=='rgba' else i+1 if reuse else 1))
                check((r['startup'] is None)==(m=='rgba' or (reuse and i>0)))
                rows.setdefault(key,[]).append(r)
                conditions[key] = args
    report['loadEnd'] = os.getloadavg()
    for key,runs in rows.items():
        args = conditions[key]
        m,p,_,reuse = args
        check(len(runs)==21 and len({r['bytes'] for r in runs})==1)
        check(all(r['inputEachWay']==(0 if m=='rgba' else 2073600) for r in runs))
        stats = dict(bytes=runs[0]['bytes'], inputEachWay=runs[0]['inputEachWay'], first=runs[0])
        for field in ('startup','workerMs','roundTrip','ready','elapsed','main','gap'):
            values = sorted(r[field] for r in runs[1:] if r[field] is not None)
            if values:
                check(len(values)==20)
                stats[field] = [round(median(values),3),round(values[18],3)]
        page.evaluate('clearBitmap')
        plane(page,p)
        stats['rss'] = memory_trial(session,page,args)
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
    for m in ('image','bitmap'):
        for p in (1,4):
            copies = [fg.digest((out/f'{k}.png').read_bytes()) for k in rows
                      if k.startswith(m) and k.endswith(str(p))]
            check(len(set(copies))<=1)
    page.evaluate('clearBitmap')
    faults(page,report)
    check(report['bitmaps']['consumed']==22*sum(k.startswith('bitmap') for k in rows)
          + (3 if 'bitmap-1-1' in rows else 0))
    for p in (1,4):
        plane(page,p)
    (out/'raw.json').write_text(json.dumps(rows))
