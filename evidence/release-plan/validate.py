"""Check this plan against source ledgers, the scheduler and package observations."""
import collections, json, re, sys, tempfile, shutil, yaml, csv
from pathlib import Path
base=Path(__file__).resolve().parent
root=base.parents[1]
src=root/'docs/rebuild/release'
sys.path.insert(0,str(root/'tools'))
import work
def check(ok,msg):
    if not ok: raise ValueError(msg)
rows=json.loads((src/'backlog.json').read_text())
deps={}
for row in rows:
    key=row['id']
    check(key not in deps and all(row.get(k) for k in ['owner','acceptance','title','evidence']),key)
    check(set(row['depends'])<=deps.keys(),key+' ordering or cycle')
    deps[key]=set(row['depends'])
def walk(start):
    parents=set()
    for d in deps[start]:
        parents.update({d}|walk(d))
    return parents
check(len(rows)==22 and walk('A')==set(deps)-{'A'},'disconnected')
check([k for k in deps if not deps[k]]==['R0'],'start')
check(deps['L']=={'S','XP','W6'} and deps['T']=={'L'} and deps['G']=={'T'} and deps['A']=={'G'},'gates')
check(deps['I']=={'U','P3','X3','D3'},'integration')
check('保留' in next(r for r in rows if r['id']=='W6')['hold'],'W6 hold')
blocked=[k for k in deps if 'W6' in walk(k)]
check(blocked==['L','T','G','A'],'bypass')
with tempfile.TemporaryDirectory() as tmp:
    p=Path(tmp).resolve()
    (p/'tracking').mkdir()
    shutil.copyfile(src/'first.yaml',p/'tracking/work.yaml')
    task=work.catalog(p)
    check(list(task)==['rebuild-rc-baseline'],'invalid first task')
md=(src/'formats.md').read_text()
ids={}
for line in md.splitlines():
    if line.startswith('- **追跡**'):
        ids['R2']=re.findall(r'\bC\d\d\b',line)
    if re.match(r'^\|[PXD][123]　',line):
        ids[line[1:3]]=re.findall(r'\b[WXP]\d\d\b',line.split('|')[-2])
mapped=[i for group in ids.values() for i in group]
ledger=json.loads((root/'evidence/semantic-fix/semantics.json').read_text())['verified']
check(sorted(mapped)==sorted(ledger) and len(set(mapped))==len(mapped)==95,'ledger mismatch')
allrules=[]
for table in ['word','excel','pptx','shared']:
    with (root/f'docs/semantics/{table}.tsv').open() as f: allrules.extend(csv.DictReader(f,delimiter='\t'))
check(len(set(r['id'] for r in allrules))==len(allrules)==183,'registry mismatch')
check({r['id'] for r in allrules if r['impl']=='full' and r['test']!='-'}==set(mapped),'TSV mismatch')
pptx=yaml.safe_load((root/'spec/decisions-08.yaml').read_text())['rules']['OPEN-008']['approved']['initial']
check(len(pptx)==12 and '全12項目' in md,'PPTX scope')
links=[]
for file in [src/'README.md',src/'formats.md',src.parent/'README.md',*base.glob('*.md')]:
    for ref in re.findall(r'\]\(([^)]+)\)',file.read_text()):
        if not ref.startswith(('http:','https:','#')):
            check((file.parent/ref.split('#')[0]).exists(),str(file)+' '+ref)
            links.append(ref)
results=collections.Counter(s['result'] for s in json.loads((base/'baseline.json').read_text())['observations'])
check(results=={'package/limit':7,'package/unsupported':3,'svg':3},'observations')
print(json.dumps(dict(tasks=len(rows),first=task['rebuild-rc-baseline']['checks'],blocked_by_W6=blocked,links=len(links),pptx=len(pptx),baseline=results,registered=len(allrules),allocated=collections.Counter(k[0] for k in mapped),assigned=ids),indent=2))
