"""One-off evidence comparison from repository root. No changes to execution policy."""
import json, re, hashlib, datetime, subprocess, collections, copy
from pathlib import Path
from prototype_checks import verify_tests
dst=Path("evidence/next-engine")
def sha(b):return hashlib.sha256(b).hexdigest()
def read(p):return json.loads(Path(p).read_text())
def elapsed(p):
 birth=subprocess.check_output(['stat','-c','%w',str(p)],text=True).strip()
 return round(p.stat().st_mtime-datetime.datetime.fromisoformat(birth).timestamp(),3)
def extract(p):
 txt=p.read_text()
 assert all(x not in txt for x in ['HIDDEN_SENTINEL','INSTR_SENTINEL'])
 commands=[]
 rust={}
 py={}
 groups=None
 for block in txt.split('\n+ ')[1:]:
  cmd,_,body=block.partition('\n')
  cmd=cmd.replace(str(p.parent.resolve()),'<RUN>')
  commands.append(cmd)
  names=sorted(re.findall(r'^test (\S+) \.\.\. ok$',body,re.M))
  if names:rust[cmd]=names
  if cmd.endswith('tools/prototype_checks.py'):
   groups=dict(verify_tests(body))
  runs=re.findall(r'^Ran (\d+) tests? in',body,re.M)
  if runs:py[cmd]=[int(n) for n in runs]
 markers=[x for x in txt.splitlines() if x.startswith(('PASS ','OK ','Projection PASS','Word contract PASS','Joint PASS','Optional styles PASS'))]
 files={str(f.relative_to(p.parent)):sha(f.read_bytes()) for d in ('projection','evidence/screenshots') for f in (p.parent/d).rglob('*') if f.is_file()}
 return dict(commands=commands,rust=rust,python=py,groups=groups,markers=markers,outputs=files)
import gzip,shutil
prev=read('evidence/lean-harness/comparison.json')['results']
row=read('target/work/state.json')['engine-next']
assert row['stage'] in ('review','done')
review=read(dst/'reviews.json')
assert row['submitted']==review['reviewed']
assert all(sha(Path(f).read_bytes())==h for f,h in row['submitted'].items())
assert set(row['executed'])>=set(review['task']['checks'])>=set(review['required'])
assert [e['action'] for e in row['history'] if e['action'] in ('submit','check_failed','recheck')]==['submit']
ident=read('target/quality/enginestart.json')
assert ident==read('target/quality/engineend.json') and ident['manifest']==row['inputs']
log=Path(row['checks'].split('| ')[1])
current=extract(log)
expected=copy.deepcopy(prev)
for file,h in review['samples'].items():
 path=('projection/' if file.endswith('.json') else 'evidence/screenshots/second/')+file
 expected['outputs'][path]=h
assert len(expected['outputs'])==26
for cmd,names in expected['rust'].items():
 for name in review['tests']:
  if cmd=='cargo test --locked' or (cmd.startswith('cargo test --manifest-path') and name.startswith('opc::')) or (cmd.endswith('tools/prototype_checks.py') and name.startswith('ooxml::')):
   names.append(name)
 names.sort()
 if cmd.endswith('tools/prototype_checks.py'):
  for name in review['tests']:
   if name.startswith('ooxml::'):
    prefix=name.split('::')[-1].split('_')[0]
    expected['groups'][prefix]=expected['groups'].get(prefix,0)+1
assert current['markers'].count('Optional styles PASS Word response DOM AX diagnostics console x2')==1
expected['markers'].insert(expected['markers'].index(next(m for m in prev['markers'] if m.startswith('Joint PASS')))+1,'Optional styles PASS Word response DOM AX diagnostics console x2')
for k in expected:
 if expected[k]!=current[k]:
  print('mismatch',k)
  if isinstance(expected[k],dict):
   print([x for x in expected[k] if expected[k][x]!=current[k].get(x)])
  assert False
png=len(list((log.parent/'evidence/screenshots').rglob('*.png')))
assert png==13 and f'checks=37 browser=2 png={png}' in row['checks']
for file in review['samples']:
 p=log.parent/('projection' if file.endswith('.json') else 'evidence/screenshots/second')/file
 shutil.copy(p,dst)
for ext in ('json','png'):
 assert (dst/f'next-word.{ext}').read_bytes()==(dst/f'next-word-strict.{ext}').read_bytes()
out=dict(results=current,pre_post=ident,elapsed_seconds=elapsed(log),log_sha256=sha(log.read_bytes()),
         png=png,new=review['tests'],previous_outputs=len(prev['outputs']),required_commands=len(current['commands']))
(dst/'comparison.json').write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n')
(dst/'checks.log.gz').write_bytes(gzip.compress(log.read_bytes(),mtime=0))
print('PASS',len(current['commands']),list(map(len,current['rust'].values())),len(current['outputs']),sum(sum(v) for v in current['python'].values()),out['elapsed_seconds'])
