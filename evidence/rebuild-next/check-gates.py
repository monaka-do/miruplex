"""Verify unchanged contents of approved, individually reviewed modules."""
import json
from pathlib import Path
from hashlib import sha256

ROOT = Path(__file__).resolve().parents[2]
EV = ROOT/'evidence/rebuild-next'
if sha256((ROOT/'docs/rebuild/layers.md').read_bytes()).hexdigest() != 'f41aef709a4895964b754aef0241b61200df28b5abe32e40de9a43176c582da4':
    raise SystemExit("design changed")
for stage in ('mce', 'structure', 'package', 'meaning', 'layout', 'drawing'):
    record=json.loads((EV/f"{stage}-gate.json").read_text())
    if not record['sha256'] or record['stage'] != stage or record['developer'] == record['reviewer']:
        raise SystemExit(f"invalid record {stage}")
    for name,digest in record['sha256'].items():
        if sha256((ROOT/name).read_bytes()).hexdigest()!=digest:
            raise SystemExit(f"review required: {name}")
    print(stage,record['reviewer'],len(record['sha256']))
