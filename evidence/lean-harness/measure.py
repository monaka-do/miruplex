"""Recompute with PYTHONPATH=tools and the saved inputs from the comparison ZIP."""
import hashlib, json, subprocess, importlib.util
from pathlib import Path
from types import SimpleNamespace
from copy import deepcopy
from harness import output, proposals

def read(p):return json.loads(Path(p).read_text())
def sha(b):return hashlib.sha256(b).hexdigest()
dst=Path('evidence/lean-harness')
samples=read('evidence/token-study/measure.json')['pairs']
ledger=Path('target/lean-harness/original.json').resolve()
board=proposals.Board(ledger)
board_copy=deepcopy(board.items)
spec=importlib.util.spec_from_file_location("harness.previous","target/lean-harness/previous.py")
previous=importlib.util.module_from_spec(spec)
spec.loader.exec_module(previous)
old_board=previous.Board(ledger)
texts={}
def capture(name,value,pretty=False):
    s=output.dumps(value,pretty=pretty)+'\n'
    assert name not in texts and json.loads(s)==value
    texts[name]=s

# Keep the old 44 messages byte-for-byte recoverable. Then make the boards/fields
# identical across both modes as if the same tasks were assigned today.
for t,pair in samples.items():
    for stage,v in pair.items():
        key=t+'/'+stage
        raw=Path(v['path']).read_bytes()
        obj=json.loads(raw)
        assert sha(raw)==v['sha256']
        capture(key+'/original',obj,True)
        capture(key+'/compact',obj)
        assert texts[key+'/original'].encode()==raw
        assert output.dumps(json.loads(texts[key+'/compact']),pretty=True)+'\n'==raw.decode()
        base={k:x for k,x in obj.items() if k not in ('untrusted_proposals','proposal_prompt','open_proposals','proposal_ids')}
        args=SimpleNamespace(action='assign' if stage=='develop' else 'submit')
        new=board.present(args,deepcopy(base))
        assert all(new[k]==x for k,x in base.items())
        old=old_board.present(args,deepcopy(base))
        feedback=new.get('untrusted_feedback')
        assert old=={k:v for k,v in new.items() if k!='untrusted_feedback'}
        if feedback:
            assert feedback['task']!=t
            source=next(p for p in board.items if p['id']==feedback['id'])
            assert source['status']=='implemented' and feedback['actual']==source['scores']['actual']['total']
            assert feedback['delta']==feedback['actual']-feedback['expected']
        capture(key+'/current_old',old,True)
        assert texts[key+'/current_old']==json.dumps(old,ensure_ascii=False,indent=2)+'\n'
        capture(key+'/current_compact',old)
        capture(key+'/current_new',new)

# The status snapshot predates this work. Compare exactly the same 25 tasks.
status=read('target/joint/status.json')
prior=deepcopy(status)
capture('full_original',status,True)
assert texts['full_original']==Path('target/joint/status.json').read_text()
capture('full_compact',output.status(status))
brief=output.status(status,brief=True)
capture('brief',brief)
capture('detail',output.status(status,task='joint-trial'))
for k,r in status['active_and_done'].items():
    item=brief['active_and_done'][k]
    for field in ('stage','dev','reviewer','checks'):
        assert item.get(field)==r.get(field)
    assert output.status(status,task=k)['active_and_done'][k]==r
for k in ('pending','scores_due','open_by_category'):
    assert brief[k]==status[k]
for a,b in zip(brief['proposals'],status['proposals'],strict=True):
    assert a['id']==b['id'] and a['last']['reason']==b['history'][-1]['reason']
assert status==prior and board_copy==board.items
# A failed recheck cannot be mistaken for current success.
row=dict(stage='review',dev='dev',reviewer='reviewer',task={'id':'sample'},
         history=[{'action':'check_failed','reason':'failed'}],checks='PASS previous')
sim=dict(active_and_done={'sample':row},proposals=[],pending=[])
x=output.status(sim,brief=True)['active_and_done']['sample']
assert 'checks' not in x and x['last_successful_checks']==row['checks'] and x['next']=='recheck'
for view in (output.status(sim),output.status(sim,task='sample')):
    r=view['active_and_done']['sample']
    assert r['checks']==row['checks'] and r['history'][-1]['action']=='check_failed'

counts=json.loads(subprocess.check_output(['node','target/token-study/count.cjs'],input=json.dumps(list(texts.values())).encode()))
n=dict(zip(texts,counts,strict=True))
rows={}
for t in samples:
    for stage in ('develop','review'):
        k=t+'/'+stage
        row=rows[k]={a:n[k+'/'+a] for a in ('original','compact','current_old','current_compact','current_new')}
        row['net']=row['current_old']-row['current_new']
        f=json.loads(texts[k+'/current_new']).get('untrusted_feedback')
        row['feedback_id']=f['id'] if f else None
    assert rows[t+'/develop']['feedback_id']==rows[t+'/review']['feedback_id']
def summary(keys):
    items=[rows[k] for k in keys]
    sums={k:sum(x[k] for x in items) for k in items[0] if k!='feedback_id'}
    sums.update(messages=len(items),feedback=sum(x['feedback_id'] is not None for x in items),
                extra=sums['current_new']-sums['current_compact'],losses=sum(x['net']<0 for x in items))
    return sums
costs={k:n[k] for k in ('full_original','full_compact','brief','detail')}
costs['combined']=costs['brief']+costs['detail']
totals={'all':summary(rows),'develop':summary(k for k in rows if k.endswith('/develop')),
        'review':summary(k for k in rows if k.endswith('/review')),'joint':summary(k for k in rows if k.startswith('joint-trial/'))}
assert totals['all']['original']==18960 and totals['all']['compact']==14611
report=dict(tokenizer='js-tiktoken 1.0.21 o200k_base',ledger_sha256=sha(ledger.read_bytes()),
            status=costs,groups=totals,rows=rows,restored=len(rows),status_details=len(status['active_and_done']))
(dst/'tokens.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
print(costs,totals)
