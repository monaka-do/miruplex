"""After submission, run PYTHONPATH=tools python3 evidence/release-next/compare.py."""
import hashlib,json,re
from pathlib import Path
from prototype_checks import verify_tests
from work import ROOT,inputs
base=Path('evidence/release-next')
def read(path): return json.loads(Path(path).read_text())
def sha(path): return hashlib.sha256(Path(path).read_bytes()).hexdigest()
initial=read('evidence/next-engine/comparison.json')['results']
row=read('target/work/state.json')['engine-release']
assert row['stage'] in ('review','done') and inputs(ROOT)==row['inputs']
assert all(sha(f)==h for f,h in read(base/'inputs.json').items())
log=Path(row['checks'].split('| ')[1])
txt=log.read_text()
commands=[]
rust={}
py={}
for block in txt.split('\n+ ')[1:]:
    cmd,_,body=block.partition('\n')
    cmd=cmd.replace(str(log.parent.resolve()),'<RUN>')
    commands.append(cmd)
    names=sorted(re.findall(r'^test (\S+) \.\.\. ok$',body,re.M))
    if names: rust[cmd]=names
    if cmd.endswith('tools/prototype_checks.py'):
        groups=dict(verify_tests(body))
    runs=re.findall(r'^Ran (\d+) tests? in',body,re.M)
    if runs:py[cmd]=[int(n) for n in runs]
lost={k:sorted(set(v)-set(rust.get(k,[]))) for k,v in initial['rust'].items()}
lost={k:v for k,v in lost.items() if v}
before=initial['outputs']
after={n:sha(log.parent/n) for n in before}
comparison=dict(input_digest=row['inputs'],executed=row['executed'],result=row['checks'],
    command_count=len(commands),commands=commands,groups=groups,total=sum(groups.values()),rust=rust,python=py,
    previous_command_count=len(initial['commands']),omitted_commands=sorted(set(initial['commands'])-set(commands)),
    lost_test_names=lost,unchanged=sum(before[k]==h for k,h in after.items()),
    changed_outputs=[n for n in after if before[n]!=after[n]],previous_outputs=len(before))
(base/'comparison.json').write_text(json.dumps(comparison,indent=2)+'\n')
print({k:v for k,v in comparison.items() if k not in ('commands','executed','rust','python')})
