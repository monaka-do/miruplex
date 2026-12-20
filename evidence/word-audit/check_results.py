"""Check saved observations without running either reader or the expectation function."""
from collections import Counter
from itertools import product
from pathlib import Path
import json

def load(name):
    return json.loads(Path(__file__).with_name(name+'.json').read_text())

data=load('comparison')
rows=data['matrix']
lookup={tuple(r['flags']):r for r in rows}
assert len(rows)==len(lookup)==243 and set(lookup)==set(product((None,0,1),repeat=5))
# Independently fixed expectations, ISO/IEC 29500-1:2026 §17.7.3
anchors={
    (None,None,1,1,None):True,  # first explicit value in one style chain
    (None,None,1,0,None):False, # explicit off overrides the parent
    (None,1,None,1,None):False, # two different levels
    (1,1,None,None,0):False,    # direct off overrides document defaults
    (1,1,None,None,None):True,  # document default takes precedence
}
for flags,want in anchors.items():
    assert lookup[flags]['hidden'] is want
for engine,expected in [('legacy',dict(match=218,exposed=19,missing=6)),('common',dict(match=243))]:
    actual=Counter()
    for r in rows:
        result=r['responses'][engine]
        assert len(result['blocks'])==1
        block=result['blocks'][0]
        value=block['text'] if engine=='common' else ''.join(run['text'] for run in block['runs'])
        assert value in ('OK','OKMASK')
        marker='MASK' in json.dumps(result)
        assert marker==(value=='OKMASK')
        actual['match' if marker!=r['hidden'] else 'exposed' if marker else 'missing']+=1
    assert dict(actual)==expected==data['visibility'][engine]
    screen={r['case']:r for r in load('browser')[engine]}
    assert len(screen)==7
    for case in ('both_true','default_true','child_false'):
        assert set(screen[case]['marker'].values())=={(engine=='legacy')!=(case=='child_false')}
common=load('common')
paths=[r for k in ['styles','story'] for r in common[k].values()]
assert len(paths)==20 and all(0<r['retained']<=r['count'] and r['restored']=='unsupported' for r in paths)
print('PASS fixed=5 matrix=243x2 browser=3x2 paths=20')
