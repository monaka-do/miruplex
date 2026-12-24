"""H21-3. Fresh A23 Reader evidence only for approval; history is descriptive."""
from collections import Counter
from hashlib import sha256
import json
import math
from pathlib import Path
import re
import subprocess
import sys

from .observations import unique

PDF = 'c268c6d9e832894bedd750641d800a08f7a4bd78768d851e9bc6296105266b43'
INPUT = '6cb576b86c98b94f9c57b25c3fd0ba929de45f55feef3dcddfb4d7c73d0dbc72'
PINS = {'a23.py':'8e83762009abd887e076d0537f992b15979cb35ec92a754c678c90fbbf889a52',
        'a23_pdf.py':'d804810d9f85c65427b5ea0b9c93de424f27e1cb576ee5ad584d6c4753731b5e',
        'a23_mobile.json':'382d5d2a889fd60036aa951c9ad848ec617b18f54cda25412c42239af4477d3b'}


def require(ok, why):
    if not ok:
        raise ValueError('H21 fidelity: '+why)


def reference(root):
    base = root/'tests/rebuild'
    for name, pin in PINS.items():
        require(sha256((base/name).read_bytes()).hexdigest()==pin, 'reference or tolerance')
    return json.loads((base/'a23_mobile.json').read_bytes())['pages']


def finite(n):
    return type(n) in (int,float) and math.isfinite(n)


def item(row, ref, identity):
    require(type(row['id']) is int and row['id']==identity, 'order')
    if 'lines' in ref:
        widths = row['widthDelta']
        # a23_pdf checks each line before reporting the maximum. Width is informative.
        limit = max(line['em']/2+2 for line in ref['lines'])
        require(isinstance(widths,list) and len(widths)==len(ref['lines']) and all(map(finite,widths))
                and finite(row['centerDrift']) and 0<=row['centerDrift']<=round(limit,3), 'text')
    else:
        require(finite(row['edgeDrift']) and 0<=row['edgeDrift']<=3, 'shape')
        require(isinstance(row['shadow'],list) and len(row['shadow'])==len(ref.get('shadow',[])), 'shadow count')
        for sample in row['shadow']:
            require(len(sample)==3 and all(map(finite,sample)) and abs(sample[0])<=3
                    and abs(sample[1])<=10, 'shadow')


def check(folder, pages, wasm):
    report = json.loads((folder/'report.json').read_bytes(),object_pairs_hook=unique)
    require(report['input']==INPUT and report['mobilePDF']==PDF and report['strict']=='package:invalid'
            and report['viewport']==[1200,800] and report['dpr']==1 and report['wasm']==wasm
            and re.fullmatch('[0-9a-f]{64}',wasm), 'source or build')
    screens = report['screens']
    require(len(screens)==8, 'visits')
    for n,page in enumerate(pages,1):
        name = f'initial-{n}'
        first = screens[name]
        count = len(page['items'])
        require(len(first['pixelCounts'])==count and all(type(p) is int and p>0 for p in first['pixelCounts']),
                'invisible')
        for key in (name,f'repeat-{n}'):
            r = screens[key]
            require(r['items']==first['items'] and len(r['items'])==count and r['mobile']==first['mobile']
                    and r['png']==first['png']==sha256((folder/(key+'.png')).read_bytes()).hexdigest(),
                    'repeat or screenshot')
            for identity,(actual,ref) in enumerate(zip(r['mobile'],page['items'],strict=True),2):
                item(actual,ref,identity)
        require(sha256((folder/f'restored-{n}.png').read_bytes()).hexdigest()==first['png'], 'restore')
    return sum(len(p['items']) for p in pages)


def fidelity(root,data,changed):
    require(set(data)=={'kind','pdf','input','reason'} and data['pdf']==PDF and data['input']==INPUT
            and isinstance(data['reason'],str) and data['reason'].strip(), 'unregistered export')
    pages = reference(root)
    subprocess.run(['sh','tools/rebuild/build.sh'],cwd=root,check=True)
    wasm = sha256((root/'target/rebuild-next/site/wasm.wasm').read_bytes()).hexdigest()
    base = root/'target/a23'
    before = set(base.glob('screens-*'))
    out = subprocess.check_output([sys.executable,'-B','tests/rebuild/a23.py'],cwd=root,text=True)
    folder, = set(base.glob('screens-*'))-before
    require(not folder.is_symlink() and 'A23 synthetic screens '+str(folder.relative_to(root)) in out.splitlines(),
            'fresh run')
    require(check(folder,pages,wasm)==64, 'coverage')


def replay(root, archive):
    pages = reference(root)
    results = Counter()
    hashes = set()
    for path in archive.glob('screens-*/report.json'):
        try:
            report = json.loads(path.read_bytes(),object_pairs_hook=unique)
            if report.get('mobilePDF')!=PDF:
                results['no_matching_export'] += 1
                continue
            require(check(path.parent,pages,report['wasm'])==64, 'coverage')
            hashes.add(report['wasm'])
            results['matched'] += 1
        except (KeyError,ValueError,TypeError,OSError):
            results['incomplete_or_different'] += 1
    return dict(results, distinct_matched_wasm=len(hashes))


if __name__=='__main__':
    print(replay(Path.cwd(),Path(sys.argv[1])))
