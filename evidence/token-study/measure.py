"""One-shot input comparison over archived work outputs. No change to harness."""
from pathlib import Path
import subprocess, hashlib, gzip, json, statistics
area=Path('target/token-study')
def counts(texts):
 return json.loads(subprocess.check_output(['node',area/'count.cjs'],input=json.dumps(texts,ensure_ascii=False).encode()))
def digest(s):return hashlib.sha256(s.encode()).hexdigest()
def compact(d):return json.dumps(d,ensure_ascii=False,separators=(',',':'))+'\n'
def pretty(d):return json.dumps(d,ensure_ascii=False,indent=2)+'\n'
items={}
for pat in ['*.json','proto/*.json','joint/*.json','efficiency/*.json','second/*.json','quality/*.json']:
 for path in sorted(Path('target').glob(pat)):
  raw=path.read_text()
  d=json.loads(raw)
  if not isinstance(d,dict) or d.get('stage') not in ['develop','review'] or 'agent' not in d:continue
  task=d['task']['id']
  s=d['stage']
  assert s not in items.setdefault(task,{})
  mini=compact(d)
  assert pretty(json.loads(mini))==raw, str(path)
  items[task][s]=dict(path=str(path),sha256=digest(raw),original=raw,minimal=mini)
unpaired=[t for t in items if len(items[t])!=2]
assert unpaired==['design-basis']
pairs={t:v for t,v in items.items() if len(v)==2}
texts=[v[k] for row in pairs.values() for v in row.values() for k in ['original','minimal']]
logs=[Path(q['log']).read_text() for q in json.load(open('evidence/harness-efficiency/runs.json')) if q['group']=='second']
logs.append(gzip.decompress(Path('evidence/ooxml-joint/checks.log.gz').read_bytes()).decode())
assert len(logs)==5
before=[json.loads(v['review']['original'])['checks']+'\n' for t,v in pairs.items() if t.startswith('second-') or t=='joint-trial']
n=iter(counts(texts+logs+before))
for row in pairs.values():
 for v in row.values():
  v['original']=next(n)
  v['minimal']=next(n)
  v['delta']=v['original']-v['minimal']
def summary(block):
 result={}
 for s in ['develop','review','both']:
  rows=[{k:sum(v[k] for stage,v in row.items() if s in [stage,'both']) for k in ['original','minimal','delta']} for row in block.values()]
  result[s]={k:sum(v[k] for v in rows) for k in rows[0]}
  seq=[v['delta'] for v in rows]
  result[s].update(count=len(rows),median=statistics.median(seq),minimum=min(seq),maximum=max(seq))
 return result
groups={'paired':pairs,'second':{t:v for t,v in pairs.items() if t.startswith('second-')},'joint':{'joint-trial':pairs['joint-trial']}}
groups['recent_sample']={**groups['second'],**groups['joint']}
sums={k:summary(v) for k,v in groups.items()}
log_counts=[next(n) for _ in logs]
pass_counts=[next(n) for _ in before]
r=dict(encoding='o200k_base',summary=sums,pairs=pairs,unpaired=unpaired,logs={'second':log_counts[:4],'joint':log_counts[4]},check_lines={'order':[t for t in pairs if t.startswith('second-') or t=='joint-trial'],'tokens':pass_counts})
print(sums['paired'],sums['joint'],sums['recent_sample']['both'],log_counts,pass_counts)
(area/'measure.json').write_text(pretty(r))
