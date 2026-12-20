from pathlib import Path
from zipfile import ZipFile,ZIP_DEFLATED
from io import BytesIO
from lxml import etree as et
from hashlib import sha256
import json
root=Path('target/sample-tabs/reference')
out=Path('target/business')
cases=[('docx','word/document.xml'),('xlsx','xl/worksheets/sheet1.xml'),('pptx','ppt/slides/slide1.xml')]
result={}
for ext,path in cases:
 src=root/(ext+'.'+ext)
 alt=out/('variant.'+ext)
 with ZipFile(src) as z,ZipFile(alt,'w',ZIP_DEFLATED) as zd:
  for name in z.namelist():
   content=z.read(name)
   if name==path:
    tree=et.fromstring(content)
    if ext=='docx':
     ns=tree.nsmap['w']
     style=tree.find('.//{%s}rPr'%ns)
     et.SubElement(style,'{%s}color'%ns,{'{%s}val'%ns:'13695C'})
    if ext=='xlsx':
     ns=tree.nsmap[None]
     cell=tree.find('.//{%s}c[@r="H5"]'%ns)
     assert cell.attrib['t']=='s'
     cell.set('t','str')
     val=cell.find('{%s}v'%ns)
     val.text='未達'
     formula=et.Element('{%s}f'%ns)
     formula.text='IF(E5>=0,"達成","未達")'
     cell.insert(0,formula)
    if ext=='pptx':
     ns=tree.nsmap['a']
     run=tree.find('.//{%s}r'%ns)
     run.insert(0,et.Element('{%s}rPr'%ns,b='1'))
    content=et.tostring(tree,encoding='utf-8',xml_declaration=True,standalone=True)
   zd.writestr(name,content)
 result[ext]=[sha256(p.read_bytes()).hexdigest() for p in (src,alt)]
(out/'hashes.json').write_text(json.dumps(result,indent=2))
