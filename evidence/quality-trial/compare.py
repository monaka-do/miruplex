"""One-off evidence comparison from repository root. No changes to execution policy."""
import json, re, hashlib, datetime, subprocess, collections, copy
from pathlib import Path
from prototype_checks import verify_tests
dst=Path('evidence/quality-trial')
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
 markers=[x for x in txt.splitlines() if x.startswith(('PASS ','OK ','Projection PASS','Word contract PASS'))]
 files={str(f.relative_to(p.parent)):sha(f.read_bytes()) for d in ('projection','evidence/screenshots') for f in (p.parent/d).rglob('*') if f.is_file()}
 return dict(commands=commands,rust=rust,python=py,groups=groups,markers=markers,outputs=files)
runs=[r for r in read('evidence/harness-efficiency/runs.json') if r['group']=='second']
assert len(runs)==4
baseline=extract(Path(runs[0]['log']))
for r in runs:
 path=Path(r['log'])
 assert sha(path.read_bytes())==r['sha256']
 assert extract(path)==baseline and r['outputs']==baseline['outputs']
assert len(baseline['outputs'])==10
assert len(baseline['commands'])==37
assert sum(baseline['groups'].values())==40
def differences(x):
 unexpected=[c for c in x['commands'] if c not in baseline['commands']]
 common=[c for c in x['commands'] if c not in unexpected]
 dif=[]
 if common!=baseline['commands'] or [c.split()[-1] for c in unexpected]!=['tools/check_design.py','tools/test_design.py']:dif.append('order')
 for group in ['rust','markers','groups','outputs']:
  if x[group]!=baseline[group]:dif.append(group)
 for cmd,counts in baseline['python'].items():
  got=x['python'].get(cmd,[])
  if len(counts)!=len(got) or any(a>b for a,b in zip(counts,got)):dif.append(cmd)
 return dif
state=read('target/work/state.json')
row=state['quality-batch-trial']
assert row['stage'] in ('review','done')
pre=read('target/quality/start.json')
assert pre==read('target/quality/end.json') and row['inputs']==pre['manifest']
reviews={}
for r in runs:
 old=state[r['task']]
 assert old['dev']!=old['reviewer'] and old['stage']=='done' and old['inputs']==r['inputs']
 assert all(sha(Path(f).read_bytes())==h for f,h in old['submitted'].items())
 assert set(old['executed'])<=set(row['executed'])
 reviews[r['task']]=dict(dev=old['dev'],reviewer=old['reviewer'],files=old['submitted'])
log=Path(row['checks'].split('| ')[1])
fresh=extract(log)
print('differences',differences(fresh))
for k in ['rust','markers','groups','outputs','python']:
 if fresh[k]!=baseline[k] and k!='rust':print(k,str(set(map(str,fresh[k]))^set(map(str,baseline[k])))[:200])
assert not differences(fresh)
assert len(fresh['commands'])==39 and 'checks=37 browser=2 png=5' in row['checks']
def remove_test(x):
 key=next(k for k in x['rust'] if k.endswith('tools/prototype_checks.py'))
 name=next(n for n in x['rust'][key] if n.endswith('x02_ok_percent_rounds_ties_away_from_zero'))
 x['rust'][key].remove(name)
 x['groups']['x02']-=1
 output=''.join(f'test {n} ... ok\n' for n in x['rust'][key])+'test result: ok. 39 passed; 0 failed; 0 ignored;'
 assert verify_tests(output)['x02']==2
controls={}
for key,mut in [('missing_rounding',remove_test),('missing_browser',lambda x:x['commands'].pop()),('missing_image',lambda x:x['outputs'].pop('evidence/screenshots/second/word.png')),('wrong_scene',lambda x:x['outputs'].update({'projection/scene.json':'changed'}))]:
 x=copy.deepcopy(fresh)
 mut(x)
 controls[key]=differences(x)
 assert controls[key]
data=dict(previous=[r['log'] for r in runs],integrated=str(log),sha256=sha(log.read_bytes()),baseline_seconds=sum(r['seconds'] for r in runs),integrated_seconds=elapsed(log),reviewed=reviews,before_after=pre,negative_controls=controls,baseline=baseline,integrated_results=fresh)
(dst/'comparison.json').write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n')
print(data['baseline_seconds'], data['integrated_seconds'],controls)
