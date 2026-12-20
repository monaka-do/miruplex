"""One optional unchanged reread per developer. Text sizes, not recorded model usage."""
from pathlib import Path
import json, hashlib, subprocess

out = Path('target/token-study')
review = json.loads(Path('evidence/ooxml-joint/reviews.json').read_text())
assert review['id']=='joint-trial'
design='docs/OOXML-ENGINE-DESIGN.md'
parts='src/ooxml/parts.rs'
# Inclusive lines. Common interface, format contracts and relevant integration points.
ranges={
 'W01+W02':{design:[(95,106),(108,116),(200,201)],parts:[(194,210)],'src/ooxml/word.rs':[(87,95)],'src/ooxml/visibility.rs':[(221,232),(312,345)]},
 'X01+X02':{design:[(95,106),(118,127),(202,203)],parts:[(194,242)],'src/ooxml/excel.rs':[(48,70)],'src/ooxml/values.rs':[(325,408)]},
 'P01+P02':{design:[(95,106),(129,137),(204,205)],parts:[(222,242)],'src/ooxml/slides.rs':[(142,157)],'src/ooxml/scene.rs':[(205,303)]},
 'browser':{design:[(200,205)],'tools/second_browser.py':[(88,198)]}
}
tasks=review['subtasks']
assert set(ranges)=={t['id'] for t in tasks} and len({t['dev'] for t in tasks})==4
digest={}
items={}
for task in tasks:
    key=task['id']
    assert task['dev']!=task['reviewer']
    assert set(ranges[key])-{design,parts}==set(task['sha256'])
    fields={}
    for path, spans in ranges[key].items():
        raw=Path(path).read_bytes()
        sha=hashlib.sha256(raw).hexdigest()
        assert digest.setdefault(path,sha)==sha
        if path in task['sha256']:
            assert sha==task['sha256'][path]
        lines=raw.decode().splitlines(keepends=True)
        assert all(1<=a<=b<=len(lines) for a,b in spans)
        assert all(b<c for (_,b),(c,_) in zip(spans,spans[1:]))
        rangestr=','.join(f'{a}-{b}' for a,b in spans)
        body=''.join(''.join(lines[a-1:b]) for a,b in spans)
        # Deliberately omit the original read command from the potential savings.
        check=f'sha256sum {path}\n'
        result=f'{sha}  {path}\n'
        fields[path]=dict(body=body,stamp_command=check,stamp_output=result,
                          reference=f'同じ担当の既読箇所 {path}:{rangestr}。全文ハッシュ一致時のみ利用。\n',
                          recheck_command=check,recheck_output=result)
    items[key]=fields
texts=[s for files in items.values() for f in files.values() for s in f.values()]
counts=json.loads(subprocess.check_output(['node',str(out/'count.cjs')],input=json.dumps(texts,ensure_ascii=False).encode()))
assert len(texts)==len(counts)
it=iter(counts)
rows=[]
for task in tasks:
    key=task['id']
    for path,fields in items[key].items():
        tokens={k:next(it) for k in fields}
        cost=sum(tokens.values())-tokens['body']
        rows.append(dict(task=key,dev=task['dev'],file=path,lines=ranges[key][path],tokens=tokens,
                         reread=tokens['body'],reference_cost=cost,saving=tokens['body']-cost))
def total(rs):
    return {k:sum(r[k] for r in rs) for k in ('reread','reference_cost','saving')}
report=dict(encoding='o200k_base',source='evidence/ooxml-joint/reviews.json',files_sha256=digest,
    assumptions=['同一開発担当のみ、同じ文脈内で変更なしの再読を0回または1回仮定。実際の読込頻度は不明。',
    '初読、独立審査、変更後の再確認、別人の初読を除外。担当7ファイルは承認時SHA-256一致。設計書とparts.rsは測定時の参考資料。',
    '再読本文は行番号や取得コマンドなし。代替はファイルごとに初回・再確認のsha256sumコマンドと結果各2回分、参照指示1回分。通信包装、推論、費用は対象外。'],
    no_reread=dict(reread=0,reference_cost=0,saving=0),
    no_reread_if_stamped=sum(r['tokens']['stamp_command']+r['tokens']['stamp_output'] for r in rows),
    one_reread=total(rows),by_task={k:total([r for r in rows if r['task']==k]) for k in ranges},
    by_type={k:total([r for r in rows if ('design' if r['file']==design else 'parts' if r['file']==parts else 'assigned')==k]) for k in ('design','parts','assigned')},rows=rows)
(out/'reread.json').write_text(json.dumps(report,indent=2,ensure_ascii=False)+'\n')
print({k:v for k,v in report.items() if k not in ['files_sha256','rows','assumptions']})
print([(r['file'],r['saving']) for r in rows])
