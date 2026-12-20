"""Measure the R3 native entry points on independent next-step inputs."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import p
import x

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
BIN = ROOT/'target/rebuild-vertical/debug/examples'

def digest(data):
    return sha256(data).hexdigest()


def probe(command, data):
    result=subprocess.run([str(BIN/command[0]),*command[1:]], input=data,
                          capture_output=True, check=True, timeout=10)
    if result.stderr or len(result.stdout.splitlines())!=1:
        raise ValueError('unexpected CLI output')
    return result.stdout.decode().strip()


def package(data, expected):
    result = json.loads(probe(['load'],data))
    status = result['status']
    if status not in ('strict','invalid','unsupported','limit','forbidden'):
        raise ValueError('unexpected load status')
    return dict(sha256=digest(data),expected=expected,status=status,
                stage=result.get('stage'),part=result.get('part'),offset=result.get('byte'))


def main():
    out = {name:{} for name in ('P1','X1','D1')}
    for key,row in json.loads((HERE/'p.json').read_bytes()).items():
        data=p.pack(p.package(*key.split('/')))
        if digest(data)!=row['sha256']:
            raise ValueError('P1 input changed')
        out['P1'][key]=package(data,row['load'])
    workbook=json.loads((HERE/'x.json').read_bytes())
    for profile in ('Strict','Transitional'):
        for name,files,_ in x.trials(profile):
            key=profile+'/'+name
            row=workbook[key]
            if digest(json.dumps(files,sort_keys=True).encode())!=row['partsHash']:
                raise ValueError('X1 input changed')
            data=p.pack({k:s.encode() for k,s in files.items()})
            out['X1'][key]=package(data,row['load'])
    for profile,group in json.loads((HERE/'d.json').read_bytes()).items():
        for name,row in group.items():
            key=profile+'/'+name
            main=row['parts']['word/document.xml']
            data=main['xml'].encode()
            if digest(data)!=main['sha256']:
                raise ValueError('D1 input changed')
            status=probe(['inspect',profile,'Document'],data)
            if status not in ('ok','invalid','unsupported','limit','forbidden'):
                raise ValueError('unexpected structure verdict')
            out['D1'][key]=dict(sha256=digest(data),status=status,
                expected=row['expected']['stop'] or 'visible',stage='document.xml only')
    if [len(rows) for rows in out.values()]!=[32,60,48]:
        raise ValueError('incomplete input set')
    counts={k:Counter((row['expected'], row['status']) for row in rows.values())
            for k,rows in out.items()}
    counts={k:[dict(expected=pair[0],status=pair[1],count=n)
               for pair,n in sorted(items.items())] for k,items in counts.items()}
    print(json.dumps(dict(binaries={name:digest((BIN/name).read_bytes()) for name in ['inspect','load']},
                          counts=counts, measurements=out), indent=2))


if __name__=='__main__':
    main()
