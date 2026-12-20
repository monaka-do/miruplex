"""One-off evidence comparison from repository root. No changes to execution policy."""
import json, re, hashlib, datetime, subprocess, collections, copy
from pathlib import Path
from prototype_checks import verify_tests
dst=Path('evidence/ooxml-joint')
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
import shutil
prior=read('evidence/quality-trial/comparison.json')
old=prior['integrated_results']
review=read(dst/'reviews.json')
row=read('target/work/state.json')['joint-trial']
log=Path(row['checks'].split('| ')[1])
assert row['stage'] in ('review','done')
assert set(row['changed'])==set(review['files'])
assert set(row['executed'])>=set(review['checks'])
pre=read('target/quality/jointstart.json')
assert pre==read('target/quality/jointend.json') and row['inputs']==pre['manifest']
for t in review['subtasks']:
 assert all(row['submitted'][f]==sha(Path(f).read_bytes())==v for f,v in t['sha256'].items())
 assert set(t['required'])<=set(row['executed'])
expected=copy.deepcopy(old)
key=next(k for k in old['rust'] if k.endswith('tools/prototype_checks.py'))
for task in review['subtasks']:
 for n in task['tests']:
  expected['rust'][key].append(n)
  g=n.split('::')[-1].split('_')[0]
  expected['groups'][g]=expected['groups'].get(g,0)+1
expected['rust'][key].sort()
expected['rust']['cargo test --locked']=sorted(old['rust']['cargo test --locked']+[n for t in review['subtasks'] for n in t['tests']])
for f,h in review['samples'].items():
 expected['outputs'][('projection/' if f.endswith('.json') else 'evidence/screenshots/second/')+f]=h
assert len(expected['outputs'])==22 and len(expected['rust'][key])==48
def diff(x):
 errors=[k for k in ('commands','rust','groups','outputs','inputs') if x[k]!=expected[k]]
 if [s for s in x['markers'] if not s.startswith('Joint PASS')]!=old['markers']:errors.append('markers')
 if [s for s in x['markers'] if s.startswith('Joint PASS')]!=['Joint PASS Word DOM AX merges; Excel grid values; PPTX frame overlap and series x2']:errors.append('joint')
 for c,counts in old['python'].items():
  got=x['python'].get(c,[])
  if len(got)!=len(counts) or any(b<a for a,b in zip(counts,got)):errors.append(c)
 return errors
expected['inputs']=pre['manifest']
fresh=extract(log)
fresh['inputs']=row['inputs']
print('differences',diff(fresh))
for k in diff(fresh):
 if k=='outputs':print([p for p,v in expected[k].items() if fresh[k].get(p)!=v])
 if k=='rust':
  for cmd in expected[k]:
   print(cmd,set(expected[k][cmd])^set(fresh[k].get(cmd,[])))
assert not diff(fresh)
assert len(fresh['commands'])==39 and 'checks=37 browser=2 png=11' in row['checks']
controls={}
for name,mut in [
 ('missing_rounding',lambda x:x['rust'][key].remove(next(n for n in x['rust'][key] if n.endswith('x02_ok_percent_rounds_ties_away_from_zero')))),
 ('missing_new_test',lambda x:x['rust'][key].remove(next(n for n in x['rust'][key] if n.endswith('jointword_reject_visible_bytes_over_story_limit')))),
 ('missing_browser',lambda x:x['commands'].pop()),
 ('missing_screenshot',lambda x:x['outputs'].pop('evidence/screenshots/second/joint-word.png')),
 ('altered_scene',lambda x:x['outputs'].update({'projection/joint-slides.json':'changed'})),
 ('changed_input',lambda x:x.update(inputs='other'))]:
 y=copy.deepcopy(fresh)
 mut(y)
 if name.startswith('missing_') and name in ['missing_rounding','missing_new_test']:
  out=''.join(f'test {n} ... ok\n' for n in y['rust'][key])+'test result: ok. 47 passed; 0 failed; 0 ignored;'
  y['groups']=dict(verify_tests(out))
 controls[name]=diff(y)
 assert controls[name]
for path,v in fresh['outputs'].items():
 if '/joint-' in path:shutil.copy(log.parent/path,dst)
data=dict(integrated=str(log),sha256=sha(log.read_bytes()),prior_four_seconds=prior['baseline_seconds'],prior_single_seconds=prior['integrated_seconds'],seconds=elapsed(log),pre_post=pre,controls=controls,results=fresh)
(dst/'comparison.json').write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n')
print(data['seconds'],controls, list(map(len,fresh['rust'].values())),sum(sum(c) for c in fresh['python'].values()))
