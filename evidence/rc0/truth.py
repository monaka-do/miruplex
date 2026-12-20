"""Independent oracle for exactly ten pinned synthetic inputs; no viewer or measured outputs."""
import hashlib
import io
import json
import posixpath
import re
from collections import Counter
from datetime import datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile

ev = Path(__file__).resolve().parents[1]
inputs = {}
with ZipFile(ev/'office-fix/fixtures.zip') as z:
    for ext in ['docx','xlsx','pptx']:
        for name in ['sample','variant']:
            path=f'{name}.{ext}'
            inputs['quarter/'+path]=z.read(path)
for name in ('plan.docx','tracker.xlsx','meeting.pptx'):
    inputs['examples/'+name]=(ev/'iso-refresh/examples'/name).read_bytes()
inputs['CT-176/title.pptx']=(ev/'ppt-compat/title.pptx').read_bytes()
# Pin before XML inspection. This inventory is private to these trusted synthetic fixtures.
pins = {
    "quarter/sample.docx": "204e4d2578395a86829176409975f27fbcb727ccbdbaac01ff53fb888e0c631c",
    "quarter/variant.docx": "9d2afe60fb453f3db5ec1abeee29683af01d1e305b6076b26de76df538e94a2c",
    "quarter/sample.xlsx": "595038d12ca5f8a50e5019910eedb9a199c33d91c5c8b24b084140a2028b9252",
    "quarter/variant.xlsx": "affa8e790f5e9350f987f01d438023b4b179623bd3ccf1c120a5345d291396f6",
    "quarter/sample.pptx": "33455845953440256c84d3224cd5a9e61d5875a39834bd0a08bddfbdf7969f5b",
    "quarter/variant.pptx": "fc79017837f38b3d47bbc8df699452957d3f81a388a6f2fd702487bf07d23b28",
    "examples/plan.docx": "b271bd8f62ff7f3e9506c9208bd0b9e6aaacbdf9c9b720e6e1734a5706793fbc",
    "examples/tracker.xlsx": "9460c0c5ea1dfc6f3896137d41a8ec42707d8f1802c24ca56e5c762dcbbd2b24",
    "examples/meeting.pptx": "cdb9188e2920673e41d877c95d3223610e0964b6677cbe2d8cb880b9e53045f6",
    "CT-176/title.pptx": "f79ce78d8af0596d467d0778c0069575b29b80787632d3cf833be236e72c5ef6"
}
r='{http://schemas.openxmlformats.org/officeDocument/2006/relationships}'
w='{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
a='{http://schemas.openxmlformats.org/drawingml/2006/main}'
p='{http://schemas.openxmlformats.org/presentationml/2006/main}'
x='{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'
sha=lambda b:hashlib.sha256(b).hexdigest()

def check(ok,*detail):
    if not ok: raise ValueError(detail)

def closure(files):
    # Inspect the whole OPC relationship graph, including unused layouts.
    types=ET.fromstring(files['[Content_Types].xml'])
    defaults={e.get('Extension'):e.get('ContentType') for e in types if 'Extension' in e.attrib}
    overrides={e.get('PartName')[1:]:e.get('ContentType') for e in types if 'PartName' in e.attrib}
    parts={}
    refs={}
    main=[]
    for name,raw in sorted(files.items()):
        if name=='[Content_Types].xml':continue
        mime=overrides.get(name,defaults.get(name.split('.')[-1]))
        check(mime,name)
        parts[name]=dict(sha256=sha(raw),mime=mime)
        if not name.endswith('.rels'):continue
        source=name.replace('_rels/','')[:-5]
        check(not source or source in files,name)
        refs[source]={}
        for rel in ET.fromstring(raw):
            rid=rel.get('Id')
            target=posixpath.normpath(posixpath.join(posixpath.dirname(source),rel.get('Target'))).lstrip('/')
            check(rel.get('TargetMode','Internal')=='Internal' and target in files and rid not in refs[source],name,rid)
            refs[source][rid]=dict(type=rel.get('Type'),target=target)
            if not source and rel.get('Type')==r[1:-1]+'/officeDocument':main.append(target)
    check(len(main)==1)
    reachable=set()
    stack=['']
    while stack:
        owner=stack.pop()
        for d in refs.get(owner,{}).values():
            if d['target'] not in reachable:
                reachable.add(d['target'])
                stack.append(d['target'])
    check(reachable=={k for k in parts if not k.endswith('.rels')},'unreachable parts')
    for name,raw in files.items():
        if name.endswith('.xml'):
            for node in ET.fromstring(raw).iter():
                for attr,rid in node.attrib.items():
                    if attr.startswith(r): check(rid in refs.get(name,{}),name,rid)
    return dict(main=main[0],parts=parts,relationships=refs,reachable=sorted(reachable))

def text(node,ns):
    return ''.join((e.text or '') if e.tag==ns+'t' else '\n' for e in node.iter() if e.tag in [ns+'t',ns+'br'])

def word(xml,rel,add,omit):
    main='word/document.xml'
    body=xml(main).find(w+'body')
    section=body.find(w+'sectPr')
    parts={k:section.find(w+k+'Reference') for k in ['header','footer']}
    def area(page,kind):
        if parts[kind] is None:return
        owner=rel[main][parts[kind].get(r+'id')]['target']
        for i,par in enumerate(xml(owner).findall(w+'p'),1):
            para(par,f'{page}/{kind}/p{i}',owner)
    def para(par,key,owner):
        value=text(par,w)
        if value.strip():add(key,'paragraph',text=value,source=owner,xml=sha(ET.tostring(par)))
        else:omit(key,'no text; inspect break or image separately')
        for i,blip in enumerate(par.iter(a+'blip'),1):
            add(key+f'/image{i}','image',part=rel[owner][blip.get(r+'embed')]['target'])
    page=1
    table=number=0
    area(page,'header')
    for child in body:
        if child.tag==w+'p':
            number+=1
            before=child.find('.//'+w+'pageBreakBefore') is not None
            after=any(t.get(w+'type')=='page' for t in child.iter(w+'br'))
            if before:
                area(page,'footer'); page+=1; area(page,'header')
            para(child,f'{page}/body/p{number}',main)
            if after:
                area(page,'footer'); page+=1; area(page,'header')
        elif child.tag==w+'tbl':
            table+=1
            for i,tr in enumerate(child.findall(w+'tr'),1):
                col=1
                for cell in tr.findall(w+'tc'):
                    key=f'{page}/table{table}/r{i}c{col}'
                    merge=cell.find('.//'+w+'vMerge')
                    span=cell.find('.//'+w+'gridSpan')
                    width=1 if span is None else int(span.get(w+'val'))
                    if merge is not None and merge.get(w+'val','continue')=='continue':
                        check(not text(cell,w))
                        omit(key,'vMerge continuation')
                    else:
                        add(key,'cell',text=text(cell,w),columns=width,rows=2 if merge is not None else 1)
                    col+=width
    area(page,'footer')
    check(page==2)

def excel(xml,rel,add,omit):
    owner='xl/workbook.xml'
    strings=[text(t,x) for t in xml('xl/sharedStrings.xml').findall(x+'si')]
    styles=xml('xl/styles.xml')
    xf=styles.find(x+'cellXfs')
    codes={t.get('numFmtId'):t.get('formatCode') for t in styles.iter(x+'numFmt')}
    for sheet in xml(owner).iter(x+'sheet'):
        name=sheet.get('name')
        part=rel[owner][sheet.get(r+'id')]['target']
        root=xml(part)
        merged={}
        covered=set()
        for m in root.iter(x+'mergeCell'):
            ref=m.get('ref')
            start,end=ref.split(':')
            merged[start]=ref
            covered.update(chr(c)+str(i) for c in range(ord(start[0]),ord(end[0])+1)
                           for i in range(int(start[1:]),int(end[1:])+1))
            covered.remove(start)
        for cell in root.iter(x+'c'):
            addr=cell.get('r')
            key=name+'/'+addr
            raw=cell.findtext(x+'v')
            if addr in covered:
                check(raw is None,key)
                omit(key,'merge continuation')
                continue
            index=int(cell.get('s',0))
            fmt=codes.get(xf[index].get('numFmtId'),'General')
            kind=cell.get('t','n')
            value=raw
            if not raw:
                check(addr in {'D8','F8'} and name=='準備状況')
                value=''
            elif kind=='s':value=strings[int(raw)]
            elif kind=='b':value={'1':'TRUE','0':'FALSE'}[raw]
            elif fmt=='0.0%':value=str((Decimal(raw)*100).quantize(Decimal('0.1'),rounding=ROUND_HALF_UP))+'%'
            elif fmt in ('yyyy-mm-dd','hh:mm'):
                value=(datetime(1899,12,30)+timedelta(days=float(raw))).strftime('%Y-%m-%d' if fmt=='yyyy-mm-dd' else '%H:%M')
            add(key,'cell',text=value,stored=raw,type=kind,style=index,format=fmt,merge=merged.get(addr),
                formula_present=cell.find(x+'f') is not None)

def pptx(xml,rel,add,omit):
    owner='ppt/presentation.xml'
    for i,slide in enumerate(xml(owner).iter(p+'sldId'),1):
        part=rel[owner][slide.get(r+'id')]['target']
        layout,=[x['target'] for x in rel[part].values() if x['type'].endswith('/slideLayout')]
        for shape in xml(part).find('.//'+p+'spTree'):
            if shape.tag in [p+'nvGrpSpPr',p+'grpSpPr']:continue
            number=shape.find('.//'+p+'cNvPr').get('id')
            key=f'{i}/shape{number}'
            if shape.tag==p+'graphicFrame':
                axis=xml('ppt/charts/chart1.xml')
                ids=[int(e.get('val')) for e in axis.iter() if e.tag.split('}')[-1] in ('axId','crossAx')]
                check(len(ids)==6 and max(ids)<0 and len(set(ids))==2)
                for j,s in enumerate(axis.findall('.//{*}ser'),1):
                    add(key+f'/series{j}','series',values=[e.text for e in s.findall('.//{*}v')])
                for cat in ['catAx','valAx','legend']:
                    el=axis.find('.//{*}'+cat)
                    check(el is not None)
                    add(key+'/'+cat,cat,xml=sha(ET.tostring(el)))
                continue
            check(shape.tag in [p+'sp',p+'pic'])
            target=shape.find('.//'+a+'xfrm')
            from_part=part
            if target is None:
                ph=shape.find('.//'+p+'ph')
                index=ph.get('idx','0')
                matches=[s for s in xml(layout).iter(p+'sp') if any(n.get('idx','0')==index for n in s.iter(p+'ph'))]
                check(len(matches)==1)
                target=matches[0].find('.//'+a+'xfrm')
                from_part=layout
            off=target.find(a+'off')
            ext=target.find(a+'ext')
            image=shape.find('.//'+a+'blip')
            add(key,'image' if image is not None else 'shape',text=text(shape,a),
                image=rel[part][image.get(r+'embed')]['target'] if image is not None else None,
                emu=[int(off.get('x')),int(off.get('y')),int(ext.get('cx')),int(ext.get('cy'))],
                geometry_source=from_part,xml=sha(ET.tostring(shape)))

def record(key,data):
    check(sha(data)==pins[key],key)
    with ZipFile(io.BytesIO(data)) as z:
        files={n:z.read(n) for n in z.namelist()}
        check(len(files)==len(z.namelist()))
    graph=closure(files)
    ids={}
    omitted={}
    def add(name,kind,**props):
        check(name not in ids,name)
        ids[name]=dict(kind=kind,**props)
    def omit(name,reason):
        omitted[name]=reason
    fmt=key.rsplit('.',1)[1]
    {'docx':word,'xlsx':excel,'pptx':pptx}[fmt](lambda n:ET.fromstring(files[n]),graph['relationships'],add,omit)
    rejected=key.startswith('quarter/') and fmt=='pptx'
    return dict(id=key,sha256=sha(data),profile='Transitional',graph=graph,
                load='reject' if rejected else 'strict',display='reject' if rejected else 'visible',
                reason='chart1.xml axId outside unsignedInt; no approved rule' if rejected else 'initial scope',
                N=0 if rejected else len(ids),inventory_counts=Counter(x['kind'] for x in ids.values()),
                visible={} if rejected else ids,inventory_only=ids if rejected else {},excluded=omitted)

if __name__=='__main__':
    rows=[record(k,d) for k,d in inputs.items()]
    check(set(inputs)==set(pins))
    print(json.dumps(rows,ensure_ascii=False,indent=2))
