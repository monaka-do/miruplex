"""Capture the active handoff and status once, comparing isomorphic JSON texts."""
from pathlib import Path
import json,sys,subprocess,hashlib
from harness import output
dst=Path('evidence/lean-harness')
def run(*args):
 return subprocess.check_output([sys.executable,'tools/work.py',*args],text=True)
full=run('--pretty','status')
short=run('status')
brief=run('status','--brief')
detail=run('status','--task','lean-feedback')
assert json.loads(full)==json.loads(short)
data=json.loads(full)
assert output.dumps(output.status(data,brief=True))+'\n'==brief
assert output.dumps(output.status(data,task='lean-feedback'))+'\n'==detail
d=json.loads(detail)['active_and_done']['lean-feedback']
b=json.loads(brief)['active_and_done']['lean-feedback']
assert d['stage']==b['stage']=='review' and b['agent']==d['reviewer'] and d['dev']!=d['reviewer']
assert d['checks']==b['checks'] and d['history'][-1]['action']=='submit'
assert d['baseline_files_omitted']==len(data['active_and_done']['lean-feedback']['baseline'])
review=Path('target/lean-harness/submitted.json').read_text()
texts=dict(full=full,compact=short,brief=brief,detail=detail,
  compact_review=review,pretty_review=json.dumps(json.loads(review),ensure_ascii=False,indent=2)+'\n')
counts=json.loads(subprocess.check_output(['node','target/token-study/count.cjs'],input=json.dumps(list(texts.values())).encode()))
report=dict(tokens=dict(zip(texts,counts,strict=True)),phase='review',task='lean-feedback',omitted=d['baseline_files_omitted'],
  sha256={k:hashlib.sha256(s.encode()).hexdigest() for k,s in texts.items()})
print(report['tokens'])
(dst/'live.json').write_text(json.dumps(report,indent=2)+'\n')
