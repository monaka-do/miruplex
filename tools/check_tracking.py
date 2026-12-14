"""Structural validation of traceability, never a substitute for the linked evidence."""
from pathlib import Path
from collections import Counter
import re,yaml
ROOT=Path(__file__).resolve().parents[1]
def load(file):
    return yaml.safe_load((ROOT/file).read_text(encoding="utf8"))
def valid(cond,message):
    if not cond: raise ValueError(message)
def check(data):
    ids=re.findall(r'^- (CT-\d+)　', (ROOT/'counterexamples.md').read_text(encoding='utf8'),re.M)
    valid(len(ids)>=30 and len(ids)==len(set(ids)), 'duplicate or missing CT')
    targets=load('spec/invariants.yaml')['properties']
    fixtures=load('spec/benchmark-plan.yaml')['fixtures']
    rows=data['cases']
    valid(sorted(ids)==sorted(r['id'] for r in rows),'traceability')
    for row in rows:
        name=row['id']
        version=row.get('target_version')
        valid(isinstance(version,str) and version.strip(),name+' version')
        valid(row['targets'] and set(row['targets'])<=targets.keys(),name+' targets')
        valid(row['fixtures'] and set(row['fixtures'])<=fixtures.keys(),name+' fixtures')
        valid(bool(row['resolution']['criterion']),name+' criterion')
        status=row['status']
        valid(status in {'identified','specified','modeled','proved','tested','accepted_risk','resolved'},name+' status')
        checks=row['verification']
        valid(set(checks)=={'lean','unit_test','integration_test','benchmark'},name+' verification')
        passed=set()
        for kind,item in checks.items():
            valid(isinstance(item['required'],bool),name+' required')
            outcome=item['status']
            valid(outcome in ({'pending','blocked','passed','failed'} if item['required'] else {'not_required'}),name+' '+kind)
            if outcome=='not_required':valid(item.get('reason'),name+' exclusion')
            if outcome=='blocked':valid(item.get('blocker'),name+' blocker')
            if outcome=='passed':
                valid(item.get('version')==version and item.get('command'),name+' run identity')
                if kind=='lean':valid(item.get('proof_scope') and item.get('axiom_review'),name+' theorem review')
                passed.add(kind)
                valid(item.get('evidence'),name+' evidence')
            for path in item.get('evidence',[]):
                f=(ROOT/path).resolve()
                valid(ROOT in f.parents and f.is_file() and f.stat().st_size>0,name+' evidence location')
        if status=='modeled':valid(row.get('model') and row.get('assumptions'),name+' model')
        if status=='resolved':
            valid(row.get('review') and row['resolution'].get('decision'),name+' decision and review')
            valid(row['resolution']['policy']=='agreed' and passed and all(not v['required'] or k in passed for k,v in checks.items()),name+' unresolved')
        if status=='proved':valid('lean' in passed,name+' proof')
        if status=='tested':valid({'unit_test','integration_test'}<=passed,name+' test')
        if status=='accepted_risk':valid(all(row.get(k) for k in ('approval','residual_risk','scope','revisit')),name+' acceptance')
    return Counter(r['status'] for r in rows)
if __name__=='__main__':
    data=load('tracking/cases.yaml')
    print('Traceability OK',dict(check(data)))
