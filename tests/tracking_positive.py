"""Synthetic records only. Never update the project ledger."""
from pathlib import Path
import runpy,copy,tempfile
root=Path(__file__).resolve().parents[1]
ns=runpy.run_path(str(root/'tools/check_tracking.py'))
data=ns['load']('tracking/cases.yaml')
check=ns['check']
index=next(i for i,r in enumerate(data['cases']) if r['id']=='CT-25')
r=data['cases'][index]
with tempfile.TemporaryDirectory(dir=root) as tmp:
    f=Path(tmp)/'fake-test-log.txt'
    f.write_text('Synthetic test of schema validation only.')
    for kind,item in r['verification'].items():
        assert item['required']
        item.update(status='passed',command='synthetic',version=r['target_version'],evidence=[str(f.relative_to(root))])
        if kind=='lean':item.update(proof_scope='fixture',axiom_review='fixture')
    r.update(status='resolved',review='fixture')
    assert check(data)['resolved']>=1
    for k in ['version','command','evidence','axiom_review','proof_scope','review','benchmark','approval']:
        bad=copy.deepcopy(data)
        row=bad['cases'][index]
        if k=='review':row.pop(k)
        elif k=='benchmark':row['verification']['benchmark']['status']='pending'
        elif k=='approval':row['resolution']['policy']='proposed'
        elif k=='version':row['verification']['lean'][k]='other-version'
        else:row['verification']['lean'].pop(k)
        try:check(bad)
        except ValueError:continue
        raise RuntimeError(k)
print('OK: 1 complete synthetic record accepted, 8 invalid variants rejected')
