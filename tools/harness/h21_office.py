"""H21-2. Evidence registration is narrower than an MS-OI section."""
import csv
import hashlib
import json
from pathlib import Path
import subprocess
import sys

from .core import digest

SOURCES = {
    'register.tsv': '50d134b0860f55461552244a642857a08f3d3451448212a721ad99119a8f2131',
    'roadmap-baseline.tsv': '50f22c1b5acf443f44005fe29c69979c57b0ae9cd90f21c86e25682e7a611ffe',
    'a13-inputs.tsv': '38492e3c4bcacd002e76d2a5399821095648c67d4ec7238109de76b758ffdd86',
}
MS = {'conformance':'2.1.1108','defaultSize':'2.1.1110','firstSlide':'2.1.1108',
      'rotate':'2.1.1283','unit':'2.1.1319'}
ORDER = 'P-NOTES-ORDER-01/1.0'
STRICT = 'bd72aa3d19795c292cb15e4e364682b8b3941ed2b3ebb5adcc3036c794f45e94'


def require(ok, why):
    if not ok:
        raise ValueError('H21 office: '+why)


def registry(root):
    def read(name):
        path = root/'docs/office-variations'/name
        require(hashlib.sha256(path.read_bytes()).hexdigest()==SOURCES[name], 'evidence hash')
        with path.open(encoding='utf8',newline='') as stream:
            return list(csv.DictReader(stream,delimiter='\t'))
    notes = {r['note']:r for r in read('register.tsv')}
    inputs = {r['id']:r['inputs'].split(',') for r in read('a13-inputs.tsv')}
    result = {}
    for r in read('roadmap-baseline.tsv'):
        if r['axis']!='office' or r['path']!='pptx' or r['rule'] not in MS:
            continue
        clause = MS[r['rule']]
        identity = 'pptx/office/'+r['rule']
        require(r['clause']==clause and notes[clause]['state']=='ok', 'unregistered clause')
        result[identity] = dict(r, inputs=inputs[identity])
    require(len(result)==len(MS), 'missing evidence')
    return result


def match(reg, identity, clause, row):
    require(identity in reg, 'unregistered rule')
    ref = reg[identity]
    require(ref['clause']==clause and all(row[k]==ref[k] for k in
            ('path','axis','rule','clause','inputs','subject','expected')), 'scope drift')
    require(row['result']=='pass' and row['observed']==ref['expected'], 'not Office behavior')


def build(root):
    subprocess.run(['cargo','build','--offline','--locked','--manifest-path','src/rebuild/Cargo.toml',
                    '--target-dir','target/rebuild-vertical','--example','office'], cwd=root, check=True)


def office(root,data,changed):
    require(set(data)=={'kind','case','authority','reason'} and
            isinstance(data['reason'],str) and data['reason'].strip(), 'fields')
    case = data['case']
    require(isinstance(case,str), 'case')
    reg = registry(root)
    if case == ORDER:
        require(not any(p.endswith('/rotation.rs') for p in changed), 'unrelated rotation')
        require(data['authority']=='A21/Order' and
                hashlib.sha256((root/'tests/rebuild/a21.py').read_bytes()).hexdigest() in {
                    '584d7e4993b44a699c5cf6453cd1146a0ec09f33cc4db54c8752f8c4f5bc5760',
                    # A28-8. Only EmbeddedWorkbook's stop changed, never Order.
                    'a57bbab90a65b74c81cc91a476177dce725e88b1725fcb726ae0316c7a06aa82',
                    # A28-9. Same Order; next stop is the second run.
                    '05d3617cf52e820703edce8cee463a40e28650c7125c3a2e1854ad81210db2dc',
                    # A28-10. Same Order, current slide-number stop.
                    '8ccce05baf2ba6a3b4441f14fb87fd7d2cd8fa6643e2b3319a21f12e56a8a1ef',
                    # A28-11. Same Order, current table stop.
                    '0e464a96737eea40284901b690d550a95a044673c19df537c16ca067112435f6',
                    # A28-14. Same Order, compatible read with a placement stop.
                    '71b66cbb56738b98d1bf706246afffa58dc5a6704f9642fdf73b55edc396ae78',
                    # A28-16. Same Order, all six pages placed.
                    'f2716140907c699e0ba396cec210abfa5531e08b7de2723e1eb5df3f010b729c',
                },'approval scope')
    else:
        require(case in reg and data['authority']=='MS-OI29500/'+reg[case]['clause'], 'authority')
    build(root)
    if case == ORDER:
        subprocess.run([sys.executable,'tests/rebuild/a21.py','Order'],cwd=root,check=True)
    out = subprocess.check_output([sys.executable,'-B','-c', '''import json,sys
sys.path.insert(0,'tools/rebuild')
import measure_pptx as m
from pathlib import Path
b = Path('target/rebuild-vertical/debug/examples/office').resolve()
print(json.dumps([m.measure(b), [m.invoke(b,'iso',m.package(c.parts))
      for c in m.cases() if c.axis=='office']]))'''],cwd=root)
    rows, strict = json.loads(out)
    require(digest(strict)==STRICT, 'changed strict results')
    for key, ref in reg.items():
        row, = [r for r in rows if r['axis']=='office' and r['rule']==ref['rule']]
        match(reg,key,ref['clause'],row)


def replay(root):
    reg = registry(root)
    def read(role):
        rows = json.loads((root/'target/measure-office'/f'{role}.json').read_bytes())['observations']
        result = {r['id']:r for r in rows}
        require(len(result)==len(rows)==70,'incomplete measurements')
        return result
    old, now = read('reference'), read('current')
    require(old.keys()==now.keys(), 'different observation set')
    changed = [k for k,v in old.items() if v['axis']=='office' and v['result']!=now[k]['result']]
    accepted = []
    for key in changed:
        if old[key]['result']=='gap' and key in reg:
            match(reg,key,old[key]['clause'],now[key])
            accepted.append(key)
    return dict(changed=changed, registered=accepted)


if __name__=='__main__':
    print(json.dumps(replay(Path.cwd())))
