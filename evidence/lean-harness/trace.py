"""Read-only simulation using the six assessed proposals, no assignment or board writes."""
from pathlib import Path
import json, tempfile, hashlib
from types import SimpleNamespace
from harness import proposals
dst=Path('evidence/lean-harness')
items=json.loads((dst/'approval.json').read_text())['scores']
with tempfile.TemporaryDirectory() as name:
    ledger=Path(name)/'ledger.json'
    ledger.write_text(json.dumps(items,ensure_ascii=False))
    saved=ledger.read_bytes()
    board=proposals.Board(ledger)
    results={}
    for filename in ['tools/harness/output.py','docs/TOKEN-STUDY.md','src/unrelated.rs']:
        job=dict(id='next',files=[filename],checks=['work','spec'])
        a,b=[board.present(SimpleNamespace(action=s),dict(task=job,agent=x,stage=y))
            for s,x,y in [('assign','dev','develop'),('submit','peer','review')]]
        feedback=a.get('untrusted_feedback')
        assert feedback==b.get('untrusted_feedback')
        assert (feedback is None)==(filename=='src/unrelated.rs')
        assert a['task']['checks']==b['task']['checks']==['work','spec']
        if feedback:
            item=next(r for r in items if r['id']==feedback['id'])
            assert feedback['actual']==item['scores']['actual']['total']
            assert feedback['delta']==feedback['actual']-feedback['expected']
        results[filename]=feedback
    assert saved==ledger.read_bytes()
(dst/'trace.json').write_text(json.dumps(results,ensure_ascii=False,indent=2)+'\n')
print([(k,None if v is None else (v['expected'],v['actual'])) for k,v in results.items()])
