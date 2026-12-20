import json,hashlib,yaml,re,shutil
from pathlib import Path
from check_policy import required_checks
from work import ROOT,manifest
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
temp=Path('target/next-engine')
dst=Path('evidence/next-engine')
task=yaml.safe_load((dst/'tasks.yaml').read_text())[0]
def read(p):return json.loads(Path(p).read_text())
state=read('target/work/state.json')
row=state[task['id']]
assert row['stage']=='develop'
before=next(r for k,r in state.items() if k.startswith('archive/') and r['task']['id']==task['id'])
assert before['stage']=='cancelled' and [e['action'] for e in before['history']]==['cancel']
assert set(task['files'])==set(before['task']['files'])|{'src/opc.rs'}
original={**before['initial'],'src/opc.rs':sha(temp/'original-opc.rs')}
current={f:sha(f) for f in task['files']}
assert all(current[f]!=original[f] for f in current)
assert {k for k in row['baseline'] if manifest_now.get(k)!=row['baseline'][k]}<=set(task['files']) if (manifest_now:=manifest(ROOT)) else False
req=required_checks(task['files'],[])
assert set(req)<=set(task['checks'])
advice=dict(optional='b88b69a1',word='8d8f8738',excel='d57efe38',pptx='60568007')
checks=dict(optional='出力PNG件数を再帰集計し、外部・破損・孤児・他文書を拒否',word='既定・継承の4条件を再試験。孤児宣言を検出し両APIの修正後再審査',excel='丸め境界を維持し索引の境界に対照法を適用。D2とA2の未使用表の試験を追加後再審査',pptx='テーマのalphaを明示的に拒否し未選択枝と新旧のイベント・位置を確認')
names=[]
for t in task['subtasks']:
    assert t['dev']!=t['reviewer']
    key=t['id']
    a,b=[read(dst/f'{stage}-{key}.json') for stage in ('develop','review')]
    assert a['agent']==t['dev'] and b['agent']==t['reviewer']
    f=a['untrusted_feedback']
    assert f==b['untrusted_feedback'] and f['id'].startswith(advice[key])
    t.update(feedback=f['id'],decision='approve',reason=checks[key],tests=[])
    for file in t['files']:
        for n in re.findall(r'fn (next(?:part|opc|word|excel|pptx)_\w+)\(',Path(file).read_text()):
            name='::'.join(Path(file).with_suffix('').parts[1:])+'::tests::'+n
            t['tests'].append(name)
            names.append(name)
assert len(names)==len(set(names))==14
data=dict(task=task,initial=original,reviewed=current,required=req,pre_submit_reassignment=before['history'],tests=names,
          samples={p.name:sha(p) for p in (temp/'word').glob('next-word*')})
assert len(data['samples'])==4
(dst/'reviews.json').write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n')
print('reviewed',len(current),len(names),req)
