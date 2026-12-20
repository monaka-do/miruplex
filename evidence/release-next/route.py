from pathlib import Path
from types import SimpleNamespace
import json, sys,yaml
from harness.proposals import Board
dst=Path('evidence/release-next')
board=Board(Path('tracking/proposals.json').resolve())
job=yaml.safe_load((dst/'tasks.yaml').read_text())[0]
stage=sys.argv[1]
for part in job['subtasks']:
 task=dict(part,id=job['id'],subtask=part['id'],goal=job['goal'],acceptance=job['acceptance'],checks=job['checks'])
 result=board.present(SimpleNamespace(action='assign' if stage=='develop' else 'submit'),dict(task=task,stage=stage,agent=part['dev' if stage=='develop' else 'reviewer']))
 f=result.get('untrusted_feedback',{})
 print(part['id'],f.get('id','')[:8],f.get('expected'),f.get('actual'),f.get('check'),[p['id'][:6] for p in result['untrusted_proposals']])
 (dst/(stage+'-'+part['id']+'.json')).write_text(json.dumps(result,ensure_ascii=False,separators=(',',':'))+'\n')
