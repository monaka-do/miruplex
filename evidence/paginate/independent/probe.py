from pathlib import Path
import json,subprocess,zipfile,io,hashlib
p=Path('evidence/wordflow/report/Miruplex-Wordflow.docx');cli=Path('target/rebuild-vertical/debug/examples/office')
raw=p.read_bytes(); f=zipfile.ZipFile(p)
def enc(direct='',normal='',default='',mut=None):
    out=io.BytesIO()
    with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as z:
        for key in f.namelist():
            data=f.read(key)
            if key=='word/document.xml':
                data=data.replace(b'<w:pPr>',b'<w:pPr>'+direct.encode(),1)
            if key=='word/styles.xml':
                if normal:
                    tok=b'<w:rsid w:val="00FC693F"/><w:rPr>'
                    data=data.replace(tok,tok[:-7]+b'<w:pPr>'+normal.encode()+b'</w:pPr><w:rPr>',1)
                if default:
                    data=data.replace(b'<w:pPrDefault><w:pPr>',b'<w:pPrDefault><w:pPr>'+default.encode(),1)
            if mut:data=mut(key,data)
            z.writestr(key,data)
    return out.getvalue()
def run(data):
    r=subprocess.run([cli],input=data,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=7)
    if not r.stdout:
        print('empty!',r.stderr[:60]);return {}
    return json.loads(r.stdout)
if __name__=='__main__':
 for case,args in {
 'original':(), 'widow off':('<w:widowControl w:val="off"/>',),
 'on all':('<w:keepNext/><w:keepLines/><w:widowControl/>',),
 'inherits':('','<w:keepLines/>','<w:widowControl w:val="false"/>'),
 'override':('<w:keepNext w:val="0"/><w:widowControl/>','<w:keepNext/>','<w:widowControl w:val="false"/>')}.items():
    d=run(enc(*args) if args else raw)
    print(case,d.get('status'),[i.get('paging') for i in d['pages'][0]['items'][:3]] if d.get('pages') else str(d)[:128])
