"""Check recorded artifacts or an independent run with the same inputs. No product coverage awarded."""
import json,hashlib,sys,subprocess
from pathlib import Path
E=Path(__file__).resolve().parent
D=E.parents[1]/'docs/architecture-review'
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
assert __debug__
data=json.loads((Path(sys.argv[1]) if len(sys.argv)>1 else D/'measurements.json').read_text())
assert data['rustInputSha']==sha(D/'lab.rs') and data['runnerSha']==sha(D/'lab.py')
assert data['mutantRejected'] and data['witness']==[0x04ff0000,0x01ff0000] and data['controls']==38
rows={(r['form'],r['n'],r['requests'],r['mode']):r for r in data['rows']}
assert len(rows)==len(data['rows'])==40
checks=0
for form in (1,2,3):
    for n in (128,4096):
        for count in (1,48):
            positions=[(n-1+j*97)%n for j in range(count)]
            ref=1
            for k in positions:
                if form==1: out=(k+(k+6)//7,1+int(k%7==0),1 if k%7==0 else 2)
                if form==2: out=(k+k//17,1,3 if k%17 else 1)
                if form==3: out=(0,(255,0xff0000,0x1000000)[k%3],1 if k%3 else 4)
                for v in out:ref=((ref*16777619)^v)&0xffffffff
            for m in range(1,5 if form==3 else 4):
                r=rows[form,n,count,m]
                samples=sorted(r['samplesNs'])
                assert len(samples)==30 and min(samples)>0 and (samples[14],samples[28])==(r['p50ns'],r['p95ns'])
                assert (r['resultHash']&0xffffffff)==(ref|1)
                assert r['logicalSteps']==(sum(positions)+count,n+sum(x%64+1 for x in positions),n,count)[m-1]
                assert r['extraBytes']==(0,n//64*4,n*12,0)[m-1]
                assert r['at16KiB']==('budget' if r['extraBytes']>16384 else 'ok')
                checks+=n
assert checks==data['verified']==84480
for form in (1,2):
    a,b,c=[rows[form,4096,48,m] for m in (1,2,3)]
    print(form,'trial checkpoint candidate',2*b['logicalSteps']<=a['logicalSteps'] and 4*b['extraBytes']<=c['extraBytes'] and b['p95ns']<=a['p95ns'])
assert json.loads(subprocess.check_output([sys.executable,'-B',str(E/'6-sensitivity.py')]))==json.loads((E/'6-sensitivity.json').read_text())
if (E/'7-record.json').exists():
    for i in range(1,8):
        s=json.loads((E/f'{i}-record.json').read_text())
        assert s['dev']!=s['reviewer'] and s['history'][-1]['action']=='approve'
        assert s['submitted']==s['files']=={f:sha(E.parents[1]/f) for f in s['task']['files']}
    print('PASS 7 accepted revisions')
print('PASS',len(rows),'cells,',checks,'position checks, witness and sensitivity')
