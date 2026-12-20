"""One-off evidence comparison from repository root. No changes to execution policy."""
import json, re, hashlib, datetime, subprocess, collections, copy
from pathlib import Path
from prototype_checks import verify_tests
dst=Path("evidence/lean-harness")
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
 markers=[x for x in txt.splitlines() if x.startswith(('PASS ','OK ','Projection PASS','Word contract PASS','Joint PASS'))]
 files={str(f.relative_to(p.parent)):sha(f.read_bytes()) for d in ('projection','evidence/screenshots') for f in (p.parent/d).rglob('*') if f.is_file()}
 return dict(commands=commands,rust=rust,python=py,groups=groups,markers=markers,outputs=files)
import ast,gzip
prev=read('evidence/ooxml-joint/comparison.json')['results']
row=read('target/work/state.json')['lean-feedback']
assert row['stage'] in ('review','done')
checks=read(dst/'reviews.json')
assert checks['sha256']==row['submitted'] and set(row['changed'])==set(row['submitted'])
assert all(sha(Path(f).read_bytes())==h for f,h in row['submitted'].items())
assert [e['action'] for e in row['history'] if e['action'] in ('submit','check_failed','recheck')]==['submit']
ident=read('target/quality/leanstart.json')
assert ident==read('target/quality/leanend.json') and ident['manifest']==row['inputs']
log=Path(row['checks'].split('| ')[1])
current=extract(log)
for k in ('rust','markers','commands','groups','outputs'):
 assert current[k]==prev[k],k
for cmd,counts in prev['python'].items():
 got=current['python'][cmd]
 assert len(counts)==len(got) and all(a<=b for a,b in zip(counts,got))
def names(path):
 return {c.name+'.'+t.name:ast.dump(t) for c in ast.parse(path.read_text()).body if isinstance(c,ast.ClassDef)
         for t in c.body if isinstance(t,ast.FunctionDef) and t.name.startswith('test_')}
adds={}
for f in ('tools/test_work.py','tools/test_foundation.py'):
 old=names(Path(row['snapshot'])/f)
 new=names(Path(f))
 assert all(new[k]==v for k,v in old.items())
 adds[f]=sorted(new.keys()-old.keys())
def count(x):return sum(sum(v) for v in x['python'].values())
assert count(current)-count(prev)==sum(map(len,adds.values()))
out=dict(results=current,pre_post=ident,elapsed_seconds=elapsed(log),log_sha256=sha(log.read_bytes()),new_tests=adds,
         old_python=count(prev),new_python=count(current),unchanged=['commands','markers','rust','groups','outputs'])
(dst/'comparison.json').write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n')
(dst/'checks.log.gz').write_bytes(gzip.compress(log.read_bytes(),mtime=0))
print(len(current['commands']),current['groups'],len(current['outputs']),count(prev),count(current),out['elapsed_seconds'])
