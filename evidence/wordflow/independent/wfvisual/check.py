import json,zipfile,hashlib,xml.etree.ElementTree as E
from pathlib import Path
from PIL import Image,ImageChops
T,R,W,A,L,O=[json.load(open(f+'.json')) for f in ['target/wordflow/result','target/rich/screen','target/advance/word','target/advance/current/observations','evidence/advance-office/result','evidence/wordflow/before/observations']]
def digest(path): return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def near(a,b,tol=.03): assert abs(a-b)<tol,(a,b)
def image(d,p):
 f=Path('target')/d/p['png']
 assert digest(f)==p['pngSha256'], f
 return Image.open(f).convert('RGB')
def lines(e):return ''.join(l['text'] for l in e)
def pngset(items):
 for k,v in items.items():
  for p in v['pages']:
   im=image('wordflow/screen',p)
   if k in ('overflow','longword'):
    assert p['result']=='viewer:invalid' and not p['elements']
    print(k,im.getcolors(8))
   else:
    assert p['selectionAndAX'] and not p['compressed'] and all(e['D'] for e in p['elements'])
   yield p
for name,h in A['assets'].items():assert digest('target/rebuild-next/site/'+name)==h
assert R['wasm']==W['wasm']==T['wasm']==A['assets']['wasm.wasm']
assert len(list(pngset(T['checks'])))+len(list(pngset(T['documents'])))==26
assert digest('evidence/advance-office/source.json')==T['source']
assert digest('evidence/rc0/truth.json')==T['truth']
docs=T['documents']; checks=T['checks']
for k,v in docs.items():
 assert digest('evidence/advance-office/files/'+k)==v['sha256']==L['documents'][k]['sha256']
 assert v['load']=='strict'
 print(k,sum(len(p['elements']) for p in v['pages']))
 if not k.endswith('docx'):
  for p,old in zip(v['pages'],L['documents'][k]['pages'],strict=True): assert p['pngSha256']==old['pngSha256']
N='{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
def getxml(f):
 a=zipfile.ZipFile(f)
 for fn in ['word/document.xml','word/styles.xml']:
  if fn in a.namelist():
   root=E.fromstring(a.read(fn))
   for tag in ['w','fitText']:assert root.find('.//'+N+'rPr/'+N+tag) is None
 b=E.fromstring(a.read('word/document.xml')).find(N+'body')
 m=b.find(N+'sectPr/'+N+'pgMar')
 return iter(b.findall(N+'p')), float(m.get(N+'left'))/15,(float(b.find(N+'sectPr/'+N+'pgSz').get(N+'w'))-float(m.get(N+'right')))/15,float(m.get(N+'top'))/15
a,left,right,_=getxml('evidence/advance-office/files/Miruplex-Advance.docx')
errors=[]
for i,p in enumerate(docs['Miruplex-Advance.docx']['pages'],1):
 old=O['pages']['docx-'+str(i)]['elements']
 for e in p['elements']:
  w=e['word'];role=w['role'];l=w['lines'][0];o=old[e['id']]
  if role==1:
   para=next(a)
   assert ''.join(t.text for t in para.iter(N+'t'))==l['text']
   near(o['lines'][0]['xy'][0],left+4);errors.append(abs(l['x']-left));near(l['x'],left)
  elif role==0: near(l['x'],left)
  elif role==3: near(l['x'],right)
  elif role==2: near(l['x'],o['lines'][0]['xy'][0])
  for x,y in zip(e['box'],o['rect']):near(x,y)
assert next(a,None)==None and len(errors)==34
print('report',len(errors),max(errors))
a,left,right,top=getxml('evidence/iso-refresh/examples/plan.docx')
for i,p in enumerate(checks['plan']['pages'],1):
 cur=A['pages']['examples-plan.docx-'+str(i)]
 assert p['pngSha256']==cur['screenshot']==R['documents']['examples/plan.docx']['pages'][i-1]['pngSha256']
 y=top;after=0
 for e in p['elements']:
  num=int(e['id'].split('/p')[1]);para=next(a)
  wp=para.find(N+'pPr')
  s=wp.find(N+'spacing')
  y+=max(after,float(s.get(N+'before','0'))/15)
  after=float(s.get(N+'after','0'))/15
  pitch=float(para.find('.//'+N+'sz').get(N+'val'))*2/3*1.25*float(s.get(N+'line'))/240
  indent=float(wp.find(N+'ind').get(N+'firstLine'))/15 if wp.find(N+'ind') is not None else 0
  jc=wp.find(N+'jc').get(N+'val')
  ls=cur['elements'][e['id']]['lines']; assert len(ls)==(2 if num in [5,7,9] else 1)
  assert lines(ls)==''.join(t.text for t in para.iter(N+'t'))
  near(e['box'][1],y);near(e['box'][3],len(ls)*pitch)
  for j,l in enumerate(ls):
   x=left+(0 if j else indent)
   near(l['xy'][0],dict(left=x,right=right,center=(x+right)/2)[jc])
   assert not l['compressed'] and l['scale'][0]==1
   near(e['word']['lines'][j]['centerY'],y+pitch*.5,1)
   y+=pitch
 print('plan',i,y)
assert next(a,None)==None
for name,d in R['distinct'].items():
 for i,p in enumerate(d['pages'],1):
  trial=W['documents'][name]['pages'][i-1]
  im=image('rich/screen',p); it=image('advance/word',trial)
  print(name,i,im.size,it.size,ImageChops.difference(im.crop((0,0,im.width,im.height)),it.crop((0,32,im.width,im.height+32))).getbbox())
  old=O['pages'][name.replace('/','-')+'-'+str(i)]['elements']
  adv=0
  for e in p['elements']:
   o=old[e['id']];w=e['word'];x,y,b,h=o['rect']
   assert lines(w['lines'])==lines(o['lines'])
   near(e['box'][1],y+(adv if w['role'] in [1,2] else 0))
   extra=any(l['compressed'] for l in o['lines'])
   near(e['box'][3],h*(1+extra))
   if extra: adv+=h;print(e['id'],adv)
   if w['role']==2 and e['id'].endswith(('r1c1','image1')):print(e['id'],w['advance'])
for name,pair in [('zero',[120,120]),('plan',[120+320/15,120]),('center',[408+320/30,408]),('right',[696,696])]:
 for x,y in zip(checks[name]['pages'][0]['p5']['anchors'],pair,strict=True):near(x,y)
for name,token in [('apostrophe',"can't"),('decimal','3.25'),('thousands','10,000'),('closing','行、'),('opening','「')]:
 assert checks[name]['pages'][0]['p5']['lines'][1].startswith(token)
near(checks['exact']['pages'][0]['bottom'],519)
near(checks['three-lines']['pages'][0]['bottom'],519+275/12)
assert checks['plan']['pages'][0]['pngSha256']==checks['recovery']['pages'][0]['pngSha256']
print('ok')
