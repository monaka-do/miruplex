"""A28 diagnostics only. Inject clocks into the temporary Wasm build, never Reader."""
from a28_raster_probe import check

# The sole FFI call takes a stage number, has no pointer or return value and
# calls a synchronous performance.now() accumulator. No memory access/re-entry.
CLOCK = """
#[link(wasm_import_module="probe")]
extern "C" { fn stamp(stage: u32); }
#[inline(always)]
fn mark(stage:u32) {
    // SAFETY: benchmark supplies the non-reentrant numeric callback above.
    unsafe { stamp(stage) }
}
"""


def instrument(source):
    for before,after in [
        ('    let z = payload(data)?;', '    mark(0);\n    let z = payload(data)?;\n    mark(1);'),
        ('        let mut pos = 0;', '        mark(2);\n        let mut pos = 0;'),
        ('        unfilter(&mut row, &prev)?;', '''        mark(3);
        let tag = row[0];
        unfilter(&mut row, &prev)?;
        mark(if tag==4 {4} else {5});'''),
        ('        std::mem::swap(&mut row, &mut prev);','''        mark(6);
        std::mem::swap(&mut row, &mut prev);'''),
        ('    if !ended {','    mark(7);\n    if !ended {'),
        ('    Ok(out)\n}', '    mark(8);\n    Ok(out)\n}')]:
        check(source.count(before)==1)
        source=source.replace(before,after)
    return source+CLOCK


def summarize(result,out):
    import json
    from a28_cache import pair
    raw=json.loads((out/'raw.json').read_text())
    for name,rows in raw.items():
        for stage,i in [('first',0),('revisit',2)]:
            for row in rows:
                t=row[i]
                a=t['detail']
                a['filter']=a['paeth']+a['otherFilter']
                a['hash']=a['inputHash']+a['outputHash']
                a['raf']=t['total']-t['ready']
                a['residual']=t['safety']-sum(a[f] for f in [
                    'hash','copy','screen','filter','maskBits','pngCRC','inflate','reduce','account'])
                check(abs(a['residual'])<5 and a['filter']<=a['wasm']+.01)
            result[name][stage]['detail']={f:pair(t[i]['detail'][f] for t in rows)
                                           for f in rows[0][i]['detail']}


def candidate(source):
    from pathlib import Path
    check(source.count('fn unfilter(')==1)
    return source.replace('fn unfilter(', 'fn scalar(')+Path(__file__).with_name('a28_paeth.rs').read_text()


def test_rows():
    import subprocess
    from pathlib import Path
    from tempfile import TemporaryDirectory
    from a28_raster_probe import ROOT
    source=(ROOT/'src/rebuild/src/package/office/media/stream_bg.rs').read_text()
    scalar=source[source.index('fn unfilter('):source.index('// RGB of visible')]
    with TemporaryDirectory(dir=ROOT/'target') as tmp:
        test=Path(tmp)/'rows.rs'
        test.write_text('type Checked<T>=Result<T,u8>;const INVALID:u8=1;const ROW:usize=5761;\n'+candidate(scalar))
        subprocess.run(['rustc','--edition=2021','--test','-O',test,'-o',test.with_suffix('')],check=True)
        subprocess.run([test.with_suffix('')],check=True)


if __name__=='__main__':
    test_rows()


def compare(page,refs,out,result,early=False):
    import json
    import os
    import a28_compare as bench
    from a28_cache import pair
    cases=[(doc,on) for doc in ('fixed','standalone') for on in (0,1)]
    if early:
        cases=[(doc,1) for doc in ('fixed','standalone')]
        result['mode']='verified-before-inflate'
    rows={}
    # Same Chromium page, separately warmed continuous Workers, AB/BA pairs.
    for i in range(110):
        shift=i%len(cases)
        for doc,on in cases[shift:]+cases[:shift]:
            for fast in (i%2,1-i%2):
                key=f'{doc}-{on}-{fast}'
                trip=page.evaluate('trip' if fast else 'original.trip',[doc,bool(on)])
                if i>=10:
                    rows.setdefault(key,[]).append(trip)
        if i in (9,59,109):
            print('paired rounds',i+1,flush=True)
    result['loadEnd']=os.getloadavg()
    (out/'raw.json').write_text(json.dumps(rows))
    shots={}
    for doc,on in cases:
        for fast in (0,1):
            key=f'{doc}-{on}-{fast}'
            trips=rows[key]
            stats={}
            for stage,index in [('first',0),('revisit',2)]:
                stats[stage]={field:pair(t[index][field] for t in trips)
                              for field in ('total','ready','safety','generate','transferDisplay','verifiedLookup')}
            for i,p in enumerate([1,4,1] if doc=='fixed' else [2,0,2]):
                reply=page.evaluate('cacheShot' if fast else 'original.cacheShot',[doc,bool(on),i])
                check(bool(reply.get('hit'))==(on and i==2))
                png,screen=bench.shot(page)
                check(bench.diff(shots.setdefault(p,screen),screen)[0]==0)
                if p:
                    stats[f'pixel{p}']=[bench.diff(screen,x) for x in refs[p]]
                if i==2:
                    (out/f'{key}.png').write_bytes(png)
            result[key]=stats
        a,b=[result[f'{doc}-{on}-{k}'] for k in (0,1)]
        old,new=[x['revisit']['total'][1] for x in (a,b)]
        result[doc if on else doc+'-miss']=dict(before=old,after=new,
            passed=old-new>=max(5,.15*old),firstPass=b['first']['total'][1]<=1.05*a['first']['total'][1])
