from pathlib import Path
import runpy
ns=runpy.run_path(str(Path(__file__).resolve().parents[1]/'tools/check_tracking.py'))
for change in ('duplicate','resolve','test','risk','invalid_id','no_evidence'):
    data=ns['load']('tracking/cases.yaml')
    r=data['cases'][0]
    if change=='duplicate':data['cases'].append(r)
    if change=='resolve':r['status']='resolved';r['resolution']['policy']='agreed'
    if change=='test':r['status']='tested'
    if change=='risk':r['status']='accepted_risk'
    if change=='invalid_id':r['fixtures']=['T99']
    if change=='no_evidence':r['verification']['unit_test'].update(status='passed',version='0.8',command='example')
    try:ns['check'](data)
    except ValueError:continue
    raise RuntimeError(change)
print('OK: 6 invalid tracking records rejected')
