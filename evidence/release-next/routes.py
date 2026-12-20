"""Run with PYTHONPATH=tools. Replay the actual handoffs without altering the board."""
import json
from pathlib import Path
from types import SimpleNamespace
import yaml
from harness.proposals import Board

root = Path(__file__).parent
board = Board(Path('tracking/proposals.json').resolve())
cohort = json.loads((root / 'routing-cohort.json').read_text())
board.items = [p for p in board.items if p['id'] in cohort]
assert [p['id'] for p in board.items] == cohort
previous = json.loads(Path('evidence/next-engine/feedback.json').read_text())
sources = [yaml.safe_load(Path('evidence', d, 'tasks.yaml').read_text())[0] for d in ('ooxml-joint','next-engine')]
parts = {job['id']: {t['id']: t['files'] for t in job['subtasks']} for job in sources}
labels = {'eeebb42a':'W01+W02', 'bd44933b':'P01+P02', 'ff23bfad':'X01+X02', '289f08f8':'W01+W02',
          '138dd2e0':'pptx', '3515b4f5':'pptx', '23b0c452':'excel', 'cd6fc334':'word'}
domains = previous['issue_classes']
domains['922a7301'] = ['optional']  # tools/second_browser.py belongs to this shared task.
relevant = {k:files for k,files in parts['engine-next'].items()}
relevant['other'] = ['src/independent.rs']
seen = set()
for p in board.items:
    k = p['id'][:8]
    if k in labels:
        assert k not in seen
        seen.add(k)
        assert p['subtask'] == labels[k] and p['files'] == parts[p['task']][labels[k]]
        assert set(p['files']) < set(p['original_files'])
assert seen == labels.keys()
out = {}
for key,files in relevant.items():
    task = dict(id='follow-'+key, files=files, checks=['rust','pptx_browser','excel','word'])
    for action,stage in [('assign','develop'), ('submit','review')]:
        result = board.present(SimpleNamespace(action=action),dict(task=task,stage=stage,agent='delegate'))
        f = result.get('untrusted_feedback')
        row = {'feedback': f['id'][:8] if f else None, 'open':[p['id'][:8] for p in result['untrusted_proposals']]}
        assert row == out.setdefault(key,row)
        if key=='other':
            assert not f and not row['open']
        else:
            assert f and key in domains[row['feedback']]
            assert all(key in domains[v] for v in row['open'])
print(json.dumps(out,indent=2))
