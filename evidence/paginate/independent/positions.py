from pathlib import Path
import json,io,hashlib,zipfile,sys,xml.etree.ElementTree as ET
from PIL import Image
root=Path.cwd()
sys.path.insert(0,'tests/rebuild')
from paginate import make_inputs
dst=Path(sys.argv[1])
sha=lambda b:hashlib.sha256(b).hexdigest()
read=lambda p:json.loads(p.read_bytes())
f=read(dst/'result.json')
q=read(root/'target/wordflow/result.json')
assert f['wasm']==q['wasm'] and f['binary']==q['binary']
w='{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
name=lambda e:e.tag.split('}')[1]
item=lambda e,n:e.find(w+n)
def tw(e,k):return int(e.attrib[w+k])
def t(e):return ''.join(v.text for v in e.iter(w+'t'))
def props(e):
    p=item(e,'pPr')
    s=item(p,'spacing')
    sz=int(next(e.iter(w+'sz')).attrib[w+'val'])*10
    assert tw(s,'line')==288 and s.attrib[w+'lineRule']=='auto'
    before,after=tw(s,'before'),tw(s,'after')
    indent=tw(item(p,'ind'),'firstLine') if item(p,'ind') is not None else 0
    return before,after,sz*3//2,indent
maxerr,center,anchor=0,0,0
total=0
initial=read(root/'evidence/wordflow/report/checked.json')
ledger={}
for k,raw,_ in make_inputs():
    record=f['checks'][k]
    assert sha(raw)==record['sha256']
    if k=='widow':assert raw==(dst/'Miruplex-Pagination.docx').read_bytes()
    doc=zipfile.ZipFile(io.BytesIO(raw))
    body=item(ET.fromstring(doc.read('word/document.xml')),'body')
    sect=item(body,'sectPr')
    sz=item(sect,'pgSz');m=item(sect,'pgMar')
    top=tw(m,'top');bottom=tw(sz,'h')-tw(m,'bottom')
    l=tw(m,'left');width=tw(sz,'w')-l-tw(m,'right')
    assert (top,bottom,l,width)==(1474,15364,1247,9412)
    hdr=item(ET.fromstring(doc.read('word/header1.xml')),'p')
    ftr=item(ET.fromstring(doc.read('word/footer1.xml')),'p')
    hd=[l,tw(m,'header'),width,props(hdr)[2]]
    ft=[l,tw(sz,'h')-tw(m,'footer')-props(ftr)[2],width,props(ftr)[2]]
    bodyText=t(body);out=''
    y=top;prev=0;logical=1
    pages=[[]]
    def page():
        global y,prev
        pages.append([]); y=top;prev=0
    for idx,node in enumerate(body):
        if name(node)=='sectPr':break
        if name(node)=='tbl':
            cols=[tw(c,'w') for c in node.iter(w+'gridCol')]
            rows=[r.findall(w+'tc') for r in node.iter(w+'tr')]
            assert len(cols)==len(rows)==5
            heights=[max(sum(props(item(tc,'p'))[:3])+8*15 for tc in row) for row in rows]
            if y+prev+sum(heights)>bottom:page()
            y+=prev
            for h,row in zip(heights,rows):
                x=l
                for c,(tc,cw) in enumerate(zip(row,cols,strict=True)):
                    pages[-1].append(([x,y,cw,h],t(tc),1,0,'leftcell' if c==0 else 'cell'))
                    x+=cw
                y+=h
            prev=0
            continue
        assert name(node)=='p'
        prop=item(node,'pPr')
        if item(prop,'pageBreakBefore') is not None:
            logical+=1;page()
        before,after,pitch,indent=props(node)
        text=t(node)
        n=1
        if idx==3 and k!='many':
            if k=='original':n=2
            else:
                n=(len(text)+1)//(width//220)
                assert n*42-1==len(text)
        advance=max(prev,before)
        needed=pitch*n
        if item(prop,'keepNext') is not None:
            a,b,c,d=props(body[idx+1]);needed+=max(after,a)+c
        if (y+advance+needed>bottom and (item(prop,'keepNext') is not None or item(prop,'keepLines') is not None or n==1)):
            page()
        else:y+=advance
        if y+pitch*n>bottom:
            lines=(bottom-y)//pitch
            if item(prop,'widowControl') is None and n-lines==1: lines-=1
            assert 2<=lines<n
            pages[-1].append(([l,y,width,pitch*lines],text[:lines*42-1],lines,indent,'paragraph'))
            page();n-=lines;text=text[lines*42-1:];indent=0
        pages[-1].append(([l,y,width,pitch*n],text,n,indent,'paragraph'))
        y+=pitch*n;prev=after
    assert logical==2
    counts=[]
    for i,(p,screen) in enumerate(zip(pages,record['pages'],strict=True)):
        assert screen['selectionAndAX'] and sha((dst/'screen'/screen['png']).read_bytes())==screen['pngSha256']
        if k=='original':assert screen['pngSha256']==initial['pages'][i]['pngSha256']
        pagespec=[(hd,t(hdr),1,0,'header'),*p,(ft,t(ftr),1,0,'footer')]
        if i>0 and i!=len(pages)-1: assert p[0][0][1]==top
        assert all(top<=r[1] and r[1]+r[3]<=bottom for r,_,_,_,_ in p)
        for (r,text,n,indent,kind),obs in zip(pagespec,screen['elements'],strict=True):
            total+=1
            assert obs['D'] and obs['minContrast']>12
            err=max(abs(a/15-b) for a,b in zip(r,obs['box']))
            assert err<.05,(k,i,kind,r,obs['box'])
            maxerr=max(maxerr,err)
            lines=obs['lines']
            assert len(lines)==n and ''.join(s['text'] for s in lines)==text,(k,i,kind,n,obs['id'])
            for j,line in enumerate(lines):
                x=r[0]+(r[2] if kind=='footer' else r[2]/2 if kind=='cell' else 60 if kind=='leftcell' else 0 if j else indent)
                anchor=max(anchor,abs(line['x']-x/15))
                center=max(center,abs(line['centerY']-(r[1]+(j+.5)*r[3]/n)/15))
            if kind not in ('header','footer'):out+=''.join(s['text'] for s in lines)
        counts.append([len(p),sum(v[2] for v in p)])
    assert out==bodyText
    ledger[k]=counts
assert maxerr<.05 and center<1 and anchor<.05,(maxerr,center,anchor)
print(total,maxerr,center,anchor)
print(ledger)
for k in ('exact','overflow'):
    c=q['checks'][k]['pages']
    assert len(c)==(1 if k=='exact' else 2)
    ids=[e['id'] for p in c for e in p['elements']]
    assert ids==['1/body/p'+str(i) for i in range(1,10)]
    assert all(sha((root/'target/wordflow/screen'/p['png']).read_bytes())==p['pngSha256'] for p in c)
    print(k,c[0]['bottom'],c[-1]['elements'][-1]['box'])
