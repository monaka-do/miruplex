"""Verify illustrative arithmetic and roadmap invariants only. No viewer inputs."""
import json, re, sys, hashlib
from pathlib import Path
from fractions import Fraction
base=Path(__file__).resolve().parent
root=base.parents[1]
src=root/'docs/rebuild/release'
def check(condition, reason):
    if not condition:
        raise ValueError(reason)
def ratio(n,d):
    return None if not d else float(Fraction(n,d))
def score(name,items,extra=0,unresolved=0):
    # Each expected ID records readable content, maximum edge error in CSS px, visual match.
    visible={key for key,(readable,dx,v) in items.items() if readable}
    structural={key for key in visible if items[key][1] is not None and items[key][1]<=1}
    visual={key for key in visible if items[key][2] is True}
    n,d,s,v,q=len(items),len(visible),len(structural),len(visual),len(visual&structural)
    check(max(s,v)<=d<=n and max(0,s+v-d)<=q<=min(s,v),'impossible counts')
    stop=int(d<n or s<d)+extra
    review='停止' if stop or unresolved else '差を審査' if q<d else '対照内一致' if n else '算出不可'
    return dict(name=name,N=n,D=d,S=s,V=v,Q=q,block=stop,unknown=unresolved,E=ratio(d,n),F=ratio(q,d),outside=n-d,status=review)
good=(True,0,True)
lost=(False,None,None)
offset=(True,2,True)
style=(True,0,False)
def pair(name,x=good,y=good,**kwargs):
    return score(name,{'a':x,'b':y},**kwargs)
tests=[
 pair('正しい2要素'),pair('1要素欠落',lost),pair('位置だけ2pxずれ',offset),
 pair('観察用の装飾差',style),pair('前画面の維持',lost,lost),pair('禁止表示あり',extra=1),
 pair('別の要素で構造差と外観差',offset,style),pair('差がちょうど1px',(True,1,True)),
 pair('外観未確認',(True,0,None),unresolved=1),pair('余剰複製あり',extra=1),
 score('正常期待なし',{})]
expected=[(1,1,'対照内一致'),(.5,1,'停止'),(1,.5,'停止'),(1,.5,'差を審査'),(0,None,'停止'),(1,1,'停止'),(1,0,'停止'),(1,1,'対照内一致'),(1,.5,'停止'),(1,1,'停止'),(None,None,'算出不可')]
for t,answer in zip(tests,expected,strict=True):
    check((t['E'],t['F'],t['status'])==answer,t['name'])
text=(src/'rendering.md').read_text()
examples=[s.split('|')[2:6] for s in text.splitlines() if re.match(r'^\|[^|]+\|\d / \d\|',s)]
fmt=lambda x: '算出不可' if x is None else f'{x:.0%}'
for t,row in zip(tests[:6],examples,strict=True):
    check(row==[f"{t['D']} / {t['N']}",f"{t['Q']} / {t['D']}",fmt(t['E']),fmt(t['F'])],row)
for file in src.glob('*.md'):
    for path in re.findall(r'\]\(([^)]+)\)',file.read_text()):
        check((src/path).is_file(),path)
cur=json.loads((src/'backlog.json').read_text())
old=json.loads((base/'original-backlog.json').read_text())
for a,b in zip(old,cur,strict=True):
    for k in a:
        if k in ('acceptance','evidence'):
            check(b[k].startswith(a[k]) and b[k]!=a[k],a['id'])
        else: check(a[k]==b[k],k)
scope=json.loads((base/'validation.json').read_text())
check(len(cur)==scope['tasks']==22 and sum(scope['allocated'].values())==95,'scope')
print(json.dumps(dict(examples=tests,rows=len(cur),sha256={f.name:hashlib.sha256(f.read_bytes()).hexdigest() for f in sorted(src.glob('*')) if f.is_file()}),ensure_ascii=False,indent=2))
