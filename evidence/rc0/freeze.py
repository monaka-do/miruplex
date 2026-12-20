from hashlib import sha256
from pathlib import Path
import json,subprocess
def run(*args):return subprocess.check_output(args)
def sha(p):return sha256(Path(p).read_bytes()).hexdigest()
def listing(*paths):
    return {str(p):sha(p) for d in paths for p in sorted(Path(d).rglob('*')) if p.is_file() and '__pycache__' not in str(p)}
changes=run('git','ls-files','-z','--modified','--others','--exclude-standard').decode().split('\0')
changed={name:sha(name) if Path(name).is_file() else None for name in changes if name and not name.startswith(('target/','evidence/rc0/'))}
proof=listing('evidence/rc0')
for key in list(proof):
    if Path(key).name in ['manifest.json','review.md','submit.json','record.json','approval.json']: del proof[key]
print(json.dumps(dict(head=run('git','rev-parse','HEAD').decode().strip(),
    diff=sha256(run('git','diff','--binary','HEAD')).hexdigest(),changes=changed,
    engine=listing('src/rebuild','web/rebuild','tools/rebuild','docs/rebuild'),
    controls=proof,site=listing('target/rebuild-next/site'),font=sha(run('fc-match','-f','%{file}','Liberation Sans').decode()),
    tools=[run(cmd,'--version').decode().strip() for cmd in ['chromium','node','rustc','python3']]),indent=2))
