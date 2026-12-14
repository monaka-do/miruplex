from pathlib import Path
import yaml
root=Path(__file__).resolve().parents[1]
d=yaml.safe_load((root/'spec/decisions-08.yaml').read_text(encoding='utf8'))
base=yaml.safe_load((root/'spec/requirements.yaml').read_text(encoding='utf8'))
assert set(d['rules']) == set(base['open'])-{'additional'}
assert d['version']=='0.8'
assert d['status']=='proposed'
def distance(n,i,j,loop):
    delta=abs(j-i)
    return min(delta,n-delta) if loop else delta
for n in range(1,15):
    for i in range(n):
        for loop in (True,False):
            candidates={j for j in range(n) if 0<distance(n,i,j,loop)<=2}
            expected={(i+k)%n for k in (-2,-1,1,2) if loop or 0<=i+k<n}-{i}
            assert candidates==expected
def total(capacity,inside,outside,extra):
    assert 0<=inside<=capacity
    return capacity+outside+extra
assert total(64,48,40,8)==total(64,32,40,8)==112
assert total(64,48,40,8)==total(72,56,40,0)
print('OK: OPEN-001..011, loop/linear for N=1..14, WASM accounting examples')
def outcome(required,ready,decoration_missing=False):
    if required-ready:
        return 'failed'
    return 'degraded' if decoration_missing else 'success'
assert outcome({'photo','chart'},{'photo'})=='failed'
assert outcome({'chart'},set())=='failed'
assert outcome({'photo'},{'photo'},True)=='degraded'
assert outcome({'photo','chart'},{'photo','chart'})=='success'
print('OK: 4 content availability examples')
for k in ('OPEN-007','OPEN-008'):
    assert d['rules'][k]['approved']['status']=='agreed'
assert {'散布図','面グラフ','複合グラフ'}<=set(d['rules']['OPEN-008']['approved']['initial'])
load=lambda name: yaml.safe_load((root/name).read_text(encoding='utf8'))
rows=load('tracking/cases.yaml')['cases']
plan=load('spec/verification-plan.yaml')['phase_1_2']
for key in ('CT-04','CT-24','CT-25','CT-28','CT-30'):
    case=next(c for c in rows if c['id']==key)
    assert case['resolution']['policy']=='agreed'
    assert any(key in m['cases'] and case['targets'][-1] in m['targets'] for m in plan)
    assert case['verification']['lean']['required']
print('OK: 5 adopted controls linked to verification targets')
