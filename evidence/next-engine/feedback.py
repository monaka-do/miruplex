"""Read-only next-task preview using the real proposal ledger after scoring."""
from pathlib import Path
import json, hashlib, copy
from types import SimpleNamespace
from harness.proposals import Board
from harness.output import dumps
src=Path('tracking/proposals.json').resolve()
dst=Path('evidence/next-engine')
read=lambda p:json.loads(Path(p).read_text())
stamp=hashlib.sha256(src.read_bytes()).hexdigest()
b=Board(src)
review=read(dst/'reviews.json')
items={p['id']:p for p in b.items}
# Classify by issue covered, independently of the broad file list on parent tasks.
domains={'eeebb42a':['optional','word'],'bd44933b':['pptx'],'ff23bfad':['excel'],
 '289f08f8':['word'],'138dd2e0':['pptx'],'3515b4f5':['pptx'],'23b0c452':['excel'],'cd6fc334':['word','optional'],
 '8d8f8738':['word'],'d57efe38':['excel'],'60568007':['pptx'],'b88b69a1':['optional']}
def applies(idea,task):return task in domains[idea[:8]]
out={}
for t in review['task']['subtasks']:
 key=t['id']
 views={}
 for stage in ('develop','review'):
  msg=read(dst/f'{stage}-{key}.json')
  f=msg['untrusted_feedback']
  assert f['id']==t['feedback'] and f['actual']==items[f['id']]['scores']['actual']['total']
  p=msg['untrusted_proposals']
  views[stage]=dict(feedback=f['id'],expected=f['expected'],actual=f['actual'],matched=applies(f['id'],key),
                 open=[r['id'][:8] for r in p],relevant_open=[r['id'][:8] for r in p if applies(r['id'],key)])
 out[key]=views
def preview(key,files):
 task=dict(id='follow-'+key,files=files,checks=['work','rust','word','excel','build','pptx_browser'])
 results=[]
 for action,stage,agent in [('assign','develop','developer'),('submit','review','independent')]:
  result=b.present(SimpleNamespace(action=action),dict(task=task,stage=stage,agent=agent))
  assert result['agent']==agent and result['task']['checks']==['work','rust','word','excel','build','pptx_browser']
  results.append(result.get('untrusted_feedback'))
 assert results[0]==results[1]
 if key=='other':
  assert results[0] is None
  return None
 f=results[0]
 assert f and f['actual']==items[f['id']]['scores']['actual']['total']
 return dict(id=f['id'],origin=f['task'],actual=f['actual'],expected=f['expected'],delta=f['delta'],applicable=applies(f['id'],key),idea=items[f['id']]['idea'])
next_task={t['id']:preview(t['id'],t['files']) for t in review['task']['subtasks']}
next_task['other']=preview('other',['src/independent.rs'])
assert hashlib.sha256(src.read_bytes()).hexdigest()==stamp
# Offline diagnostic only. Scope just this round's proposals to their actual
# subject areas, retaining the real scores, ranking rules, and all other items.
production=b
b=copy.deepcopy(production)
by_domain={t['id']:t['files'] for t in review['task']['subtasks']}
for p in b.items:
 if p['task'] not in ('joint-trial','engine-next'):continue
 keep={f for area in domains[p['id'][:8]] for f in by_domain[area]}
 p['files']=[f for f in p['files'] if f in keep]
narrow={key:preview(key,files) for key,files in by_domain.items()}
narrow['other']=preview('other',['src/independent.rs'])
assert hashlib.sha256(src.read_bytes()).hexdigest()==stamp
print('scoped-only simulation',[(k,v['id'][:8],v['applicable']) for k,v in narrow.items() if v])
result=dict(scoped_experiment=narrow,ledger_sha256=stamp,operational=out,simulated_next=next_task,issue_classes=domains)
(dst/'feedback.json').write_text(json.dumps(result,indent=2,ensure_ascii=False)+'\n')
print('actual advice',sum(v['develop']['matched'] for v in out.values()),'open',sum(len(v['develop']['relevant_open']) for v in out.values()),sum(len(v['review']['relevant_open']) for v in out.values()))
print('replay',[(k,v['id'][:8],v['applicable']) for k,v in next_task.items() if v])
