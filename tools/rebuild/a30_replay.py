"""Replay fixed browser observations against the isolated reservation ledger."""
import json
from collections import Counter
from pathlib import Path

from a30 import Budget, Image, MIB, step


def require(test):
    if not test:
        raise ValueError("A30 observation mismatch")


def replay(size, row, run):
    w,h,n = row['dims']
    png = row['wire']=='png'
    image = w*h*4
    unit,rem = divmod(row['required'],n)
    require(not rem and unit>0 and (png or unit==image))
    # Logical storage in this trial only. Never use the observed PNG length
    # as an authorization to allocate a Blob. Account for the source separately.
    caps = (run['cap'],run['live'],4*MIB)
    state = (0,0,0,0)
    peak = size
    def charge(tx, live, pixels=0):
        nonlocal state,peak
        state = step(caps, state, (1,0,0,0))
        state = step(caps, state, (0,tx,live,pixels))
        peak = max(peak,state[1])
        return not state[3]

    for i in range(n):
        held = size + i*unit
        if not charge(0,held + 1920*1080*4 + image,w*h):
            return 'memory',0,peak
        if not charge(unit,held + image + (2 if png else 1)*unit):
            return ('limit' if (i+1)*unit > caps[0] else 'memory'),0,peak
    for i in range(n):
        if not charge(0,size + n*unit + (i+2)*image + (unit if png else 0)):
            return 'memory',n*unit,peak
    require(step(caps,state,(2,0,0,0))==(0,0,w*h*n,0))
    return 'ok',state[0],peak


def check(data):
    caps = [1<<n for n in range(19,24)]
    require(data['caps']==caps and set(data['data'])=={'solidJPEG','solidPNG','noiseJPEG','noisePNG'})
    totals = {codec: Counter() for codec in ('png','rgba')}
    comparisons = 0
    for sample in data['data'].values():
        size = sample['bytes']
        gate = Budget(8*MIB,32*MIB)
        require(not gate.reserve(Image(size,1920,1080),'rgba'))
        seen = set()
        for row in sample['results']:
            codec = row['wire']
            dims = tuple(row['dims'])
            key = (codec,dims)
            require(key not in seen and dims in [(960,540,1),(480,270,4),(1280,720,1)])
            seen.add(key)
            require(Counter(r['cap'] for r in row['runs'])==Counter(caps*3))
            controls = [r for r in row['controls'] if not r['fault']]
            require(len(controls)==3)
            for run in row['runs']+controls:
                status,sent,peak = replay(size,row,run)
                require((status,sent)==(run['status'],run['sent']))
                if status=='ok':
                    require(peak==run['peak'])
                comparisons+=1
            for run in row['runs']:
                totals[codec][run['cap']] += int(run['status']=='ok')
        require(len(seen)==6)
    return dict(replayed=comparisons, caps=caps,
                passed={k:[v[x] for x in caps] for k,v in totals.items()})


if __name__=='__main__':
    path=Path(__file__).resolve().parents[2]/'target/a30-load.json'
    print(json.dumps(check(json.loads(path.read_text()))))
