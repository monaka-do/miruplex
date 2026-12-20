"""Check immutable gates and the explicit set of re-reviewed inputs for this version."""
from hashlib import sha256
from pathlib import Path
import json
import sys
ROOT=Path(__file__).resolve().parents[2]
OLD=ROOT/'evidence/rebuild-next'
NEW=ROOT/'evidence/heritage'


def load(folder,stages):
    hashes={}
    for name in stages:
        data=json.loads((folder/(name+'-gate.json')).read_text())
        if (data['stage']!=name or not data['accepted'] or not data['sha256'] or
            data['reviewer'] in data['developer'].split('+')):
            sys.exit('gate identity '+name)
        for file,digest in data['sha256'].items():
            if file in hashes and hashes[file]!=digest:
                sys.exit('conflicting stages '+file)
            hashes[file]=digest
    return hashes


old=load(OLD,['mce','structure','package','meaning','layout','drawing'])
new=load(NEW,['rules','foundation','resolution','display'])
updated={'src/rebuild/src/'+name+'.rs' for name in
         ('structure','schema','lib','package','meaning','bridge')}
updated.update(['tools/rebuild/schema.py','src/rebuild/examples/inspect.rs',
                'src/rebuild/tests/package.rs','src/rebuild/tests/layout.rs'])
if {f for f in old if f in new and old[f]!=new[f]} != updated:
    sys.exit('unexpected scope of re-review')
for file,digest in {**old,**new}.items():
    if sha256((ROOT/file).read_bytes()).hexdigest()!=digest:
        sys.exit('needs review '+file)
print('verified',len(old)-len(updated),'unchanged and',len(new),'reviewed inputs')
