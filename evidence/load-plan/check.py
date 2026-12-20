"""Evaluate arithmetic examples only, without parsing or opening documents."""
from pathlib import Path
from collections import Counter
from hashlib import sha256
import re,json
ev=Path(__file__).resolve().parent
src=ev.parents[1]/'docs/rebuild/release'
def check(ok,message):
    if not ok: raise ValueError(message)
def assess(records,rejected=0,correct=0,issues=0):
    check(len(set(i for i,_ in records))==len(records),'duplicate ID')
    t=len(records)
    c=Counter(r for i,r in records)
    check(set(c)<=set('ABPXU') and 0<=correct<=rejected,'invalid outcome')
    a,b,p,x,u=(c[k] for k in 'ABPXU')
    check(t==a+b+p+x+u,'sum')
    state='停止' if issues or rejected!=correct or x+p else '未測定' if t==u and t else '保留' if u else '算出不可' if t==0 else '集計内一致'
    rates=[n/t for n in (a,b,a+b)] if t>u else ['未測定' if t else '算出不可']*3
    return [t,a,b,p,x,u,rejected,correct,issues,*rates,state]
rows=[]
def add(title,s,expected,**kwargs):
    result=assess(list(enumerate(s)),**kwargs)
    check(result[-1]==expected,title)
    rows.append([title,*result])
add('本文の6文書','AABPXX','停止',rejected=1,correct=1)
check(rows[0][-4:-1]==[2/6,1/6,.5],'ratio')
add('厳密＋正規MCE','AA','集計内一致')
add('互換だけで成功','B','集計内一致')
add('保持あり・後段で描画失敗','A','集計内一致')
add('部分読込','P','停止')
add('遅延検査で参照切れ','X','停止')
add('正常文書で上限超過','X','停止')
add('1件の確認が未完','AU','保留')
check(rows[-1][-2]==.5,'lower bound')
add('全て未実施','UU','未測定')
add('期待拒否のみ','','算出不可',rejected=2,correct=2)
add('誤受理あり','AA','停止',rejected=2,correct=1)
add('規則外の適用','X','停止',issues=1)
prev={'甲':'A','乙':'B'}
now={'甲':'B','乙':'A'}
lost=[i for i in prev if prev[i]=='A' and now[i]!='A']
check(Counter(now.values())==Counter(prev.values()) and lost==['甲'],'regression')
add('前版の経路','AB','集計内一致')
add('同率で経路が逆転','BA','停止',issues=len(lost))
try: assess([('甲','A'),('甲','B')])
except ValueError as e: check(str(e)=='duplicate ID','wrong error')
else: raise ValueError('duplicate counted')
old=json.loads((ev/'original-backlog.json').read_text())
new=json.loads((src/'backlog.json').read_text())
check(len(new)==len(old)==22,'tasks')
for a,b in zip(old,new,strict=True):
    for k in a:
        if k in ('acceptance','evidence'):
            check(a[k].replace('二指標','3指標').replace('両指標','3指標') in b[k].replace('二指標','3指標').replace('両指標','3指標'),a['id'])
        else: check(a[k]==b[k],a['id'])
md=(src/'loading.md').read_text()
check(re.findall(r'^\|[甲乙丙丁戊己]　[^|]+\|([ABPXU])\|',md,re.M)==list('AABPXX'),'example rows')
check('T=6、A=2、B=1、P=1、X=2、U=0' in md and '50.0%' in md,'example counts')
for f in src.glob('*.md'):
    for ref in re.findall(r'\]\(([^)]+)\)',f.read_text()):check((src/ref).is_file(),ref)
print(json.dumps(dict(rows=rows,regressed=lost,duplicate='rejected',sha256={f.name:sha256(f.read_bytes()).hexdigest() for f in sorted(src.glob('*'))}),ensure_ascii=False,indent=2))
