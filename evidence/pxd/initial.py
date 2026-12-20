"""Separate, out-of-scope R0 holdout check with the new host. Never score a generic stop as a chart rejection."""
from pathlib import Path
import json,runpy,sys
root=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(root/'tests/rebuild'))
from formats import BIN,digest,run,require
inputs=runpy.run_path(str(root/'evidence/rc0/truth.py'))['inputs']
truth=json.loads((root/'evidence/rc0/truth.json').read_bytes())
require(len(inputs)==len(truth)==10 and set(inputs)=={row['id'] for row in truth},'inventory')
rows=[]
for row in truth:
    data=inputs[row['id']]
    require(digest(data)==row['sha256'],'identity')
    result=run(data)
    rows.append(dict(id=row['id'],sha256=row['sha256'],expected=row['load'],
                     load=result.get('load','rejected'),status=result['status'],
                     stage=result.get('stage'),part=result.get('part'),byte=result.get('byte')))
print(json.dumps(dict(binary=digest(BIN.read_bytes()),measurements=rows),indent=2))
