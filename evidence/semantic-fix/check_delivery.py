from pathlib import Path
from zipfile import ZipFile
from openpyxl import load_workbook
from collections import Counter
from hashlib import sha256
import json
import sys
p=Path(sys.argv[1])
assert ZipFile(p).testzip() is None
book=load_workbook(p,read_only=True,data_only=True)
assert len(book.worksheets)==8
print([(s.title,s.max_row,s.max_column) for s in book.worksheets])
r=list(book['条件台帳'].values)[3:]
assert len(r)==183 and len({x[0] for x in r})==183
raw={x[0]:x for x in r}
assert all(raw[k][4]=='未加点' for k in ['P60','W44','X53'])
assert all(raw[k][4]=='確認済' for k in ['P39','W42','X34','X35','C01','W01','X01'])
assert len(list(book['節索引'].values))==3811
assert len(list(book['XSD構造'].values))==52
for i,item in enumerate(list(book['集計'].values)[3:]):
 form,group,n,impl,ir,verified,vr,missing,rest=item
 assert impl+rest==n and impl-verified==missing
 if n:assert abs(impl/n-ir)<1e-9 and abs(verified/n-vr)<1e-9
 selected=[x for x in r if form=='合計' or x[1]==form]
 if group.startswith('意味規則'):
  selected=[x for x in selected if x[2]!='構造']
  if '本文' in group:selected=[x for x in selected if x[5]=='ISO' and x[6]!='Other']
  if '補完' in group:selected=[x for x in selected if x[6]!='Other']
 elif '5軸' not in group:
  selected=[x for x in selected if x[2] in group]
 assert len(selected)==n and sum(x[3]=='実装' for x in selected)==impl and sum(x[4]=='確認済' for x in selected)==verified,item
assert i==44
print('45/45 summary rows recomputed, 183 ids, 3 negative controls, 7 positive controls, XLSX OK')

obs=list(book['ブラウザ対照'].values)[3:]
assert len(obs)==108 and Counter(x[5] for x in obs)=={'表示一致':64,'拒否一致':44}
assert len({(x[0],x[1],x[2],x[3]) for x in obs})==108
delta=list(book['増減'].values)[3:]
assert len(delta)==40 and all(r[4]-r[3]==r[5] and r[7]-r[6]==r[8] for r in delta)
assert delta[0][2:]==(121,67,71,4,49,59,10)
print('108 browser comparisons / 40 change rows OK')
