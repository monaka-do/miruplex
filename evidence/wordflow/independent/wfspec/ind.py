from pathlib import Path
import json,hashlib,zipfile
import xml.etree.ElementTree as ET
from collections import Counter

def parse(path):
 root=ET.fromstring(z.read('word/'+path+'.xml'))
 for n in root.iter():
  n.tag=n.tag.split('}')[-1]
  n.attrib={k.split('}')[-1]:v for k,v in n.attrib.items()}
 return root
for ext in ['iso-refresh/examples/plan.docx','advance-office/files/Miruplex-Advance.docx']:
 plan='plan.docx' in ext
 path=Path('evidence')/ext
 z=zipfile.ZipFile(path)
 doc=parse('document'); sty=parse('styles')
 print(ext,hashlib.sha256(path.read_bytes()).hexdigest())
 sec=doc.find('body/sectPr')
 print(sec.find('pgSz').attrib,sec.find('pgMar').attrib,sec.find('docGrid').attrib)
 print('settings', [(v.tag,v.attrib) for v in parse('settings') if v.tag in ('noLineBreaksAfter','noLineBreaksBefore','characterSpacingControl','strictFirstAndLastChars','doNotUseEastAsianBreakRules')])
 for name in ('docDefaults','style[@styleId="Normal"]'):
  print(name,[(v.tag,v.attrib)for v in sty.find(name).iter()if v.tag in ('fitText','w','ind','jc','pStyle','rStyle','lang','wordWrap','kinsoku','overflowPunct','basedOn')])
 print('styles', Counter(v.tag for p in doc.findall('body/p')for v in p.iter() if v.tag in ('fitText','w','ind','jc','pStyle','rStyle','lang','wordWrap','kinsoku','overflowPunct')))
 left=int(sec.find('pgMar').get('left'))/15
 right=(int(sec.find('pgSz').get('w'))-int(sec.find('pgMar').get('right')))/15
 obs=json.loads(Path('evidence/advance/controls/current/observations.json' if plan else 'evidence/advance-office/result.json').read_bytes())
 pages=obs['pages'] if plan else obs['documents'][path.name]['pages']
 counts=Counter(); i=1;seen=0
 for k,p in enumerate(doc.findall('body/p'),1):
  if p.find('pPr/pageBreakBefore') is not None:i+=1;seen=0
  text=''.join(n.text or '' for n in p.iter('t'))
  if plan:
   row=pages[f'examples-plan.docx-{i}']['elements'][f'{i}/body/p{k}']
   x=row['lines'][0]['xy'][0];comp=row['lines'][0]['compressed']
  else:
   rows=[e for e in pages[i-1]['elements'] if e['kind']=='paragraph' and e['id'].startswith('p')]
   row=rows[seen];seen+=1;x=row['lines'][0]['x'];comp=bool(pages[i-1]['compressed'])
  assert row['lines'][0]['text']==text
  ind=p.find('pPr/ind'); first=int(ind.get('firstLine','0'))/15 if ind is not None else 0
  align=p.find('pPr/jc').get('val')
  anchor={'left':left+first,'right':right,'center':(left+first+right)/2}[align]
  counts[(i,align,round(x-anchor,2))]+=1
  if comp: print('compressed',k,len(text),p.find('r/rPr/sz').get('val'),p.find('pPr/spacing').attrib,first,anchor,right,text)
 print(counts)
