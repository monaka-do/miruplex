"""Read back the three actual originals with Office libraries, independently of the viewer."""
from pathlib import Path
from docx import Document
from docx.table import Table
from openpyxl import load_workbook
from pptx import Presentation
from zipfile import ZipFile
import hashlib, json, re
from xml.etree import ElementTree as ET
import fitz

D=Path(__file__).resolve().parent
def paragraphs(f):
    doc=Document(f)
    s=doc.sections[0]
    pages=[[]]
    for node in doc.iter_inner_content():
        if isinstance(node,Table):
            for y,row in enumerate(node.rows,1):
                for x,c in enumerate(row.cells,1):
                    pages[-1].append([f'table/r{y}c{x}',dict(kind='cell',text=c.text,columns=1,rows=1)])
        else:
            if node.paragraph_format.page_break_before:pages.append([])
            pages[-1].append([f'p{len(pages[-1])+1}',dict(kind='paragraph',text=node.text)])
    for page in pages:
        page.insert(0,['header',dict(kind='paragraph',text=s.header.paragraphs[0].text)])
        page.append(['footer',dict(kind='paragraph',text=s.footer.paragraphs[0].text)])
    return pages

def slides(f):
    pages=[]
    for n,slide in enumerate(Presentation(f).slides,1):
        page=[]
        for shape in slide.shapes:
            page.append([f'{n}/shape{shape.shape_id}',dict(kind='shape',text=shape.text.replace('\v','\n'),
                emu=[shape.left,shape.top,shape.width,shape.height],fill=str(shape.fill.fore_color.rgb))])
        pages.append(page)
    return pages

def sheets(f):
    pages=[]
    cached=load_workbook(f,data_only=True)
    formulas=[]
    for s in load_workbook(f):
        val=cached[s.title]
        merges={r.start_cell.coordinate:str(r) for r in s.merged_cells.ranges}
        page=[]
        for row in s:
            for c in row:
                if c.value is None:continue
                result=val[c.coordinate].value
                if c.data_type=='f':
                    region=re.fullmatch(r'=SUM\(([A-Z]\d+:[A-Z]\d+)\)',c.value).group(1)
                    assert result==sum(entry.value for cells in val[region] for entry in cells)
                    formulas.append([s.title,c.coordinate,c.value,result])
                page.append([s.title+'/'+c.coordinate,dict(kind='cell',text=str(result),merge=merges.get(c.coordinate))])
        pages.append(page)
    assert len(formulas)==18
    (D/'formulas.json').write_text(json.dumps(formulas,ensure_ascii=False,indent=2)+'\n')
    return pages

def sha(f):return hashlib.sha256(f.read_bytes()).hexdigest()
all_docs={}
for ext,reader in [('docx',paragraphs),('xlsx',sheets),('pptx',slides)]:
    f=D/'files'/('Miruplex-Advance.'+ext)
    with ZipFile(f) as z:
        assert not z.testzip() and len(set(z.namelist()))==len(z.namelist())
        for path in z.namelist():
            if path.endswith(('.xml','.rels')):
                xml=ET.fromstring(z.read(path))
                if path.endswith('.rels'):assert all(r.get('TargetMode')!='External' for r in xml)
    expected=reader(f)
    assert len(expected)=={'docx':2,'xlsx':3,'pptx':4}[ext]
    pdf=D.parents[1]/'target/advance-office/pdf'/(ext+'.pdf')
    if pdf.exists():
        doc=fitz.open(pdf)
        assert doc.page_count==len(expected)
        norm=lambda s:re.sub(r'\s+','',s)
        for p,items in zip(doc,expected):
            t=norm(p.get_text())
            issues=[key for key,r in items if norm(r['text']) not in t]
            print(ext,p.number+1,len(items),'PDF text exceptions',issues[:10])
            assert '###' not in t
    all_docs[ext]=dict(file=f.name,sha256=sha(f),pages=expected)
(D/'source.json').write_text(json.dumps(all_docs,ensure_ascii=False,indent=2)+'\n')
