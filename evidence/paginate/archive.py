"""Preserve the approved candidate artifacts after the integrated run."""
from pathlib import Path
import hashlib,json,shutil
from subprocess import run
import sys
e=Path('evidence/paginate')
t=Path('target')
p=t/'paginate'
def read(f):return json.loads(f.read_bytes())
def sha(f):return hashlib.sha256(Path(f).read_bytes()).hexdigest()
def transfer(s,d):
    if s.is_file():shutil.copyfile(s,d)
    else:shutil.copytree(s,d,dirs_exist_ok=True)
d=read(e/'submit.json')
assert d['stage']=='review'
print(d['checks'],len(d['changed']),d['executed'])
tmp=Path(d['checks'].split(' | ')[1]).parent
for fname in ['checks.log','semantics.json','rebuild.json']:transfer(tmp/fname,e/fname)
with (e/'version.sha256').open('w') as fp:
    for f in sorted(set(d['task']['files'])|set(d['changed'])):print(sha(f),f,file=fp,sep='  ')
b=read(e/'rebuild.json')
for file in ['screen','Miruplex-Pagination.docx','result.json','ui/shots']:
    transfer(p/file,e/file)
for origin,dest in [('pxd/screen.json','formats.json'),('wordflow/result.json','wordflow.json'),
                    ('wordflow/screen','boundary'),('advance/fidelity.json','fidelity.json'),
                    ('rich/screen.json','rich.json')]:
    transfer(t/origin,e/dest)
for f,proof in [('formats.json',b['formats']['screen']),('wordflow.json',b['wordflow']),
                ('fidelity.json',b['advance']['fidelity']),('rich.json',b['rich']['screen']),
                ('result.json',b['paginate']),('ui/shots/candidate.json',b['paginationUI'])]:
    assert sha(e/f)==proof,f
r=read(e/'result.json')
old=read(e/'before.json')
new=read(e/'report/checked.json')
assert new['binary']==r['binary']==sha(t/'rebuild-vertical/debug/examples/office')
assert new['wasm']==r['wasm']==b['wasm']
assert r['comparable'] and r['browser']==new['browser']==old['browser']
for key,doc in r['checks'].items():
    assert doc['sha256']==old['checks'][key]['sha256']
    for pg in doc['pages']:
        assert sha(e/'screen'/pg['png'])==pg['pngSha256']==sha(p/'draft'/pg['png'])
assert sha(e/'ui/shots/candidate.json')==sha(p/'ui-first/shots/candidate.json')
with (e/'positions.log').open('w') as f:
    run([sys.executable,'-B',e/'independent/positions.py',e],stdout=f,check=True)
print((e/'positions.log').read_text().splitlines()[0])
print('Method',r['network'],read(e/'fidelity.json')['after']['total'])
