from pathlib import Path
import json,shutil,hashlib,subprocess,sys
root=Path(__file__).resolve().parents[2]
e=Path("evidence/wordflow")
def read(p):return json.loads(p.read_bytes())
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def transfer(s,d):
    if s.is_file():shutil.copyfile(s,d)
    else:shutil.copytree(s,d,dirs_exist_ok=True)

d=read(e/'submit.json')
assert d['stage']=='review'
print(d['checks'],len(d['changed']),d['executed'])
t=Path(d['checks'].split(' | ')[1]).parent
for fname in ['checks.log','semantics.json','rebuild.json']:
    transfer(t/fname,e/fname)
with (e/'version.sha256').open('w') as fp:
    for f in sorted(set(d['task']['files'])|set(d['changed'])):print(sha(f),f,file=fp,sep='  ')
b=read(e/'rebuild.json')
T=Path('target')
for src,folder,items in [('wordflow','',['result.json','screen']),('rich','initial',['screen.json','native.json','screen']),('advance','controls',['word.json','word','slides.json','excel.json','current','fidelity.json'])]:
    dest=e/folder
    dest.mkdir(exist_ok=True)
    for item in items:transfer(T/src/item,dest/item)
for path,expected in [('result.json',b['wordflow']),('initial/screen.json',b['rich']['screen']),('initial/native.json',b['rich']['native']),('controls/current/observations.json',b['advance']['current'])]+[('controls/'+key+'.json',b['advance'][key]) for key in ('fidelity','word','slides','excel')]:
    assert sha(e/path)==expected,path
for auth in ['wfimplreview','wfguard','wfvisual','wfspec']:
    dest=e/'independent'/auth
    dest.mkdir(exist_ok=True,parents=True)
    for fname in (T/'wordflow'/auth).iterdir():
        if fname.suffix in ['.json','.py','.mjs']:
            transfer(fname,dest/fname.name)
transfer(T/'wordflow/wfguard/result.json',e/'displacement.json')
f=read(e/'controls/fidelity.json')
x=read(e/'result.json')
assert x['wasm']==f['after']['wasm']==read(e/'displacement.json')['wasm']==read(e/'report/checked.json')['wasm']
assert x['binary']==read(e/'report/checked.json')['binary']
assert all(sha(e/'screen'/p.name)==sha(p) for p in (T/'wordflow/draft/screen').glob('*.png'))
print('Word',f['beforeWordflow']['groups']['word'],f['after']['groups']['word'])
print(f['beforeWordflow']['total'],f['after']['total'])
print(x['network'],f['after']['rc0'])
