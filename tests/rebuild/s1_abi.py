"""S1 / T02, T04. Offline raw ABI checks only. Run from repo root with
PYTHONPATH=tests/rebuild:tools/rebuild:tools python3 tests/rebuild/s1_abi.py BUILD OUT pin
then use run with the same paths. No inputs or page contents in the evidence.
"""
import argparse
import base64
import hashlib
from io import BytesIO
import json
from pathlib import Path
import signal

from PIL import Image
from playwright.sync_api import sync_playwright

from a28_stream import large, MEDIA, n, q


def overflow():
    # RGB PNG passes through unchanged. Base64 plus JSON-escaped quotes
    # alone exceed 1 MiB. Each input remains under its independent limit.
    doc = n.deck(2, False)
    slide = n.slide(1)
    doc = n.add(doc, n.CT, '</Types>', '<Default Extension="png" ContentType="image/png"/>')
    doc = n.add(doc, n.rels(slide), '</Relationships>', n.edge('rPic', 'image', '../media/probe.png'))
    pic = ('<p:pic><p:nvPicPr><p:cNvPr id="41" name="Probe"/>'
           '<p:cNvPicPr><a:picLocks noChangeAspect="1"/></p:cNvPicPr><p:nvPr/>'
           '</p:nvPicPr><p:blipFill><a:blip r:embed="rPic"/><a:stretch><a:fillRect/>'
           '</a:stretch></p:blipFill><p:spPr><a:xfrm><a:off x="0" y="0"/>'
           '<a:ext cx="952500" cy="190500"/></a:xfrm>'
           '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr></p:pic>')
    doc = n.add(doc, slide, '</p:spTree>', pic)
    quotes = '"' * 220000
    doc = q.edit(doc, slide, n.TEXTS[0][0], quotes)
    buf = BytesIO()
    Image.new('RGB', (500, 330)).save(buf, 'PNG', compress_level=0)
    png = buf.getvalue()
    minimum = len(base64.b64encode(png)) + len(json.dumps(quotes))
    assert len(png) <= 512 << 10 and minimum > 1 << 20
    doc['ppt/media/probe.png'] = png
    return q.package(doc), minimum


def sha(data):
    return hashlib.sha256(data).hexdigest()


def inputs():
    doc = large()
    bg = q.package(doc)
    bad = q.package({**doc, MEDIA: doc[MEDIA][:-1] + bytes([doc[MEDIA][-1] ^ 1])})
    assert sha(bg) == 'd5f158f55c165405f350a69f18d879a679b99137622f341ba67a570e7fa7b118'
    assert sha(bad) == '5b6a14d8dc92a1ec8d2c35bf7f1e4aa916c8dc15fd95d8416d785ce7cbd85f5d'
    hidden = q.package(q.edit(n.deck(2, False), n.slide(1), '<p:sld ', '<p:sld show="0" '))
    over, minimum = overflow()
    return dict(damaged=bad, hidden=hidden, range=bg, overflow=over), minimum


# Per position, exact terminal diagnostic (no partial page) or valid PPTX.
CASES = {
    'damaged': [[2, 'structure:invalid', 0]],
    'hidden': [[1, 'meaning:suppressed', 0]],
    'range': [[3, 'meaning:invalid-reference', 0], [2, 'pptx', 3]],
    'overflow': [[1, 'drawing:limit', 1]],
}
MAX = 2**53 - 1
BOUNDARY = {
    'grow': [1],
    'old': [1, 2, 1],
    'exhaust': [MAX-1, MAX, MAX+1],
}

PROBE = """async ({module,source,s1,positions,ids,grow})=>{
    const bytes=s=>Uint8Array.from(atob(s), c=>c.charCodeAt(0));
    const m=await WebAssembly.compile(bytes(module)), doc=bytes(source);
    const results=[];
    let w, opened;
    const check=b=>{if(!b)throw Error('ABI contract')};
    const absent=()=>check(w.s1_output()===0 && w.s1_loaded()===-1);
    try {
        for(let i=0;i<positions.length;i++){
            const pos=positions[i];
            if(!s1||i===0){
                w=(await WebAssembly.instantiate(m)).exports;
                const ptr=(s1?w.s1_input:w.mp_section_input)(doc.length);
                check(ptr>0);
                new Uint8Array(w.memory.buffer,ptr,doc.length).set(doc);
                opened=s1?w.s1_open(1):0;
                check(opened>=0);
            }
            const id=opened?0n:BigInt(ids[i]);
            const len=s1?(opened||w.s1_render(id,pos,1)):w.mp_compatible(pos);
            const row={pos, len};
            results.push(row);
            if(s1) Object.assign(row,{opened,reads:w.s1_reads(),builds:w.s1_builds(),id:String(id)});
            if(!len && s1){
                absent();
                row.release=w.s1_release(id);
                row.status='rejected';
                continue;
            }
            check(len>0 && len<=1048576);
            const output=s1?w.s1_output:w.mp_output;
            const view=()=>{
                const p=output();
                check(p>0 && p+len<=w.memory.buffer.byteLength);
                return new Uint8Array(w.memory.buffer,p,len);
            };
            if(grow){
                const old=view(), copy=old.slice();
                row.before=w.memory.buffer.byteLength;
                row.previousPages=w.memory.grow(1);
                row.after=w.memory.buffer.byteLength;
                row.oldLength=old.byteLength;
                row.equal=view().every((x,j)=>x===copy[j]);
            }
            row.loaded=s1?w.s1_loaded():w.mp_loaded();
            const text=new TextDecoder('utf-8',{fatal:true}).decode(view());
            if(s1){
                row.release=w.s1_release(id);
                absent();
            }
            const value=JSON.parse(text);
            row.status=value.kind==='pptx' && value.position===pos && Array.isArray(value.items)
              ?'pptx':Object.keys(value).length===1 && ['meaning','structure','drawing','layout','xml','package'].includes(Object.keys(value)[0])
              ?Object.entries(value)[0].join(':'):'unexpected';
        }
    } finally {
        if(s1&&w){w.s1_close();absent()}
    }
    return results;
}"""


def validate(key, version, rows):
    expected = CASES.get(key, [[2, 'pptx', 3]] * len(rows))
    assert len(expected) == len(rows)
    for i, row in enumerate(rows):
        if version == 's1':
            failed = key == 'damaged'
            assert row['reads'] == 1 and row['builds'] == int(not failed)
            assert row['opened'] == (row['len'] if failed else 0)
            assert int(row['id']) == (0 if failed else BOUNDARY[key][i] if key in BOUNDARY else i+1)
            if key in ('old', 'exhaust') and i == 2:
                assert row['len'] == row['release'] == 0 and row['status'] == 'rejected'
                continue
            assert row['release'] == 1
        assert type(row['loaded']) is int
        assert [row['pos'], row['status'], row['loaded']] == expected[i]
        if key == 'grow':
            assert row['before'] == row['previousPages'] * 65536
            assert row['before'] + 65536 == row['after'] <= 64 << 20
            assert row['oldLength'] == 0 and row['equal']


def timeout(*_):
    raise TimeoutError('30s')


def run(modules, docs, out):
    signal.signal(signal.SIGALRM, timeout)
    failures = []
    with (out/'result.jsonl').open('x') as log, sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path='/usr/bin/chromium', headless=True)
        try:
            assert browser.version == '156.0.8078.79'
            for key in [*CASES, *BOUNDARY]:
                ids = BOUNDARY.get(key)
                positions = [2]*len(ids) if ids else [r[0] for r in CASES[key]]
                for version in (['s1'] if ids else ['s0', 's1']):
                    ctx = browser.new_context(offline=True, service_workers='block',
                                              viewport=dict(width=1440, height=900), device_scale_factor=1)
                    requests = []
                    ctx.on('request', lambda _: requests.append(True))
                    try:
                        page = ctx.new_page()
                        payload = dict(module=base64.b64encode(modules[version]).decode(),
                                       source=base64.b64encode(docs['range' if ids else key]).decode(),
                                       s1=version == 's1', positions=positions, grow=key=='grow',
                                       ids=[str(i) for i in (ids or range(1,len(positions)+1))])
                        signal.alarm(30)
                        rows = page.evaluate(PROBE, payload)
                    finally:
                        signal.alarm(0)
                        ctx.close()
                    print(json.dumps(dict(key=key, version=version, rows=rows, requests=len(requests),
                                          browser=browser.version)), file=log, flush=True)
                    assert not requests
                    try:
                        validate(key, version, rows)
                    except AssertionError:
                        failures.append((key, version))
        finally:
            browser.close()
    assert not failures, failures


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('build', type=Path)
    parser.add_argument('out', type=Path)
    parser.add_argument('action', choices=['pin','run'])
    args = parser.parse_args()
    if not __debug__:
        raise RuntimeError('Assertions required')
    docs, minimum = inputs()
    modules = {v:(args.build/v/'site'/name).read_bytes()
               for v,name in [('s0','wasm.wasm'), ('s1','s1.wasm')]}
    for v, blob in modules.items():
        assert sha(blob) in (args.build/v/'assets.sha256').read_text()
    preflight = dict(inputs={k:sha(b) for k,b in docs.items()}, minJSON=minimum, cases=CASES,
                     wasm={k:sha(b) for k,b in modules.items()}, test=sha(Path(__file__).read_bytes()),
                     boundary=BOUNDARY, lastRejected=['old','exhaust'], growPages=1, repeat=1,
                     timeoutSeconds=30, browser='156.0.8078.79', mode='compatible')
    manifest = args.out/'pins.json'
    if args.action == 'pin':
        args.out.mkdir(parents=True,exist_ok=True)
        with manifest.open('x') as f:
            json.dump(preflight, f, indent=2)
    else:
        assert json.loads(manifest.read_text()) == preflight
        run(modules, docs, args.out)


if __name__ == '__main__':
    main()
