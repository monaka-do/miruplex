from io import BytesIO
from zipfile import ZipFile,ZIP_DEFLATED
import subprocess,hashlib,math,re,json,itertools
from pathlib import Path
from xml.etree import ElementTree as ET
h=lambda f:hashlib.sha256(Path(f).read_bytes()).hexdigest()
cwd=Path(__file__).resolve().parent
office=Path('target/rebuild-vertical/debug/examples/office')
old=Path('target/wordflow/old/office')
docs=Path('evidence/advance-office/files')
plan=Path('evidence/iso-refresh/examples/plan.docx')
def run(raw,binary=office):
    return json.loads(subprocess.check_output([binary],input=raw,timeout=10))
def edit(f,changes):
    out=BytesIO()
    with ZipFile(f) as src,ZipFile(out,'w',compression=ZIP_DEFLATED) as dest:
        for entry in src.infolist():
            raw=src.read(entry)
            if entry.filename=='word/document.xml':
                data=raw.decode()
                for x,y in changes:
                    assert x in data,x
                    data=data.replace(x,y,1)
                raw=data.encode()
            dest.writestr(entry,raw)
    return out.getvalue()
totals={'strict':0,'reject':0}; details=[]
for f in [plan,*sorted(docs.glob('*x'))]:
    de=run(f.read_bytes())
    assert de['load']=='strict'
    prior=run(f.read_bytes(),old)
    groups={}
    for page in de['pages']:
        for item in page['items']:
            if f.suffix=='.docx':
                role,indent,limit=item.pop('flow')
                if f==plan:
                    assert role==1 and limit==960
                    assert math.isclose(item['rect'][0]-indent,120)
                else:
                    assert math.isclose(limit,(16838-1474)/15,abs_tol=.08)
                    assert role==(2 if item['row'] else (0 if item['text'].startswith('MIRUPLEX') else 3 if 'rebuild-advance' in item['text'] else 1))
                    assert indent==0
                groups[role]=groups.get(role,0)+1
            else:
                assert 'flow' not in item
    assert de==prior
    print(f.name,groups)
for align,indent,spacing in itertools.product(('left','right','center'),(0,1,319,320,321,8500),(240,276,300,375)):
    p5='<w:ind w:firstLine="320"/><w:jc w:val="left"/>'
    oldspacing='<w:spacing w:line="300" w:lineRule="auto" w:before="120" w:after="80"/>'
    new=oldspacing.replace('"300"',f'"{spacing}"')+p5.replace('"320"',f'"{indent}"').replace('"left"',f'"{align}"')
    de=run(edit(plan,[(oldspacing+p5,new)]))
    row=de['pages'][0]['items'][4]
    x,y,w,height=row['rect']
    assert row['flow'][0]==1 and math.isclose(row['flow'][1],indent/15,abs_tol=1e-7)
    assert math.isclose(x,120+indent/15) and math.isclose(x+w,696)
    assert math.isclose(height,11*96/72*1.25*spacing/240)
    assert row['align']==('left','center','right').index(align)
    totals['strict']+=1
for a,b in [('w:firstLine="320"',f'w:firstLine="{v}"') for v in ['-1','9000','0px','4294967296','8640','8520']]+[('w:bottom="1440"',f'w:bottom="{v}"') for v in ('15840','15841','14400','9999999')]:
    de=run(edit(plan,[(a,b)]))
    assert de.get('status')!='strict' and not de.get('pages'),de['status']
    totals['reject']+=1
    details.append((a,b,de['status']))
print(h(office),totals)
(cwd/'native.json').write_text(json.dumps({'binary':h(office),'totals':totals,'denied':details},indent=2))
