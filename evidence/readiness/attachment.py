"""Aggregate-only verification of the previously supplied pair against WORD-ORACLE."""
from collections import Counter
from glob import glob
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import subprocess
import unicodedata
from zipfile import ZipFile
from xml.etree import ElementTree as E


def load(ext):
    path,=glob('/tmp/codex-remote-attachments/*/*/*/*.'+ext)
    return Path(path).read_bytes()


def norm(value):
    return ''.join(unicodedata.normalize('NFC',value).split())


def main():
    blob,pdf=load('docx'),load('pdf')
    wasm=Path('target/ooxml-release/site/engine.wasm')
    script="""
    const fs=require('fs'),bytes=fs.readFileSync(0);
    const w=new WebAssembly.Instance(new WebAssembly.Module(fs.readFileSync(process.argv[1]))).exports;
    const ptr=w.oo_input(bytes.length); new Uint8Array(w.memory.buffer,ptr,bytes.length).set(bytes);
    const n=w.oo_read(1,0,0); process.stdout.write(Buffer.from(w.memory.buffer,w.oo_result(),n));
    """
    data=json.loads(subprocess.check_output(['node','-e',script,wasm],input=blob,stderr=subprocess.DEVNULL))
    assert set(data)=={'kind','blocks','omissions'} and data['kind']==1
    with ZipFile(BytesIO(blob)) as z:
        xml=E.fromstring(z.read('word/document.xml'))
    w='{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
    def source(p):
        return norm(''.join(t.text or '' for t in p.iter(w+'t')))
    paragraphs=[source(p) for p in xml.iter(w+'p')]
    assert len(paragraphs)==25 and len(list(xml.iter(w+'sdt')))==18
    expected=[('•' if i in (7,8) else '')+t for i,t in enumerate(paragraphs,1)]
    blocks=data['blocks']
    assert len(blocks)==14 and all(blocks[i]['text'].startswith('•\t') for i in (6,7))
    rows=blocks[12]['rows']
    cells=[[source(c) for c in row.iter(w+'tc')] for row in xml.iter(w+'tr')]
    shown=[[norm(c['text']) for c in row] for row in rows]
    assert [len(r) for r in cells]==[3]*4 and cells==shown
    assert all(c['colspan']==c['rowspan']==1 for row in rows for c in row)
    actual=[norm(p['text']) for b in blocks for p in ([b] if 'text' in b else [p for row in b['rows'] for p in row])]
    assert expected==actual
    raw_source=[''.join(t.text or '' for t in p.iter(w+'t')) for p in xml.iter(w+'p')]
    raw_expected=[('•\t' if i in (7,8) else '')+t for i,t in enumerate(raw_source,1)]
    raw_actual=[p['text'] for b in blocks for p in ([b] if 'text' in b else [p for row in b['rows'] for p in row])]
    assert raw_expected==raw_actual
    assert len(list(xml.iter(w+'sdt')))==18
    assert all(n.get('{http://www.w3.org/XML/1998/namespace}space') in (None,'preserve') for n in xml.iter(w+'t'))
    pdf_text=subprocess.check_output(['pdftotext','-layout','-','-'],input=pdf,stderr=subprocess.DEVNULL).decode()
    pages=pdf_text.rstrip('\f').split('\f')
    assert len(pages)==2 and norm(pages[1]).endswith('2')
    assert norm(pages[0])+norm(pages[1])[:-1]==''.join(actual)
    notes=data['omissions']
    assert all(set(n)=={'kind','block'} and n['kind'] in ('image','footer','format') and
               type(n['block']) is int and 0<=n['block']<=14 for n in notes)
    assert [n['block'] for n in notes if n['kind']=='image']==[4]
    assert [n['block'] for n in notes if n['kind']=='footer']==[0]
    result=dict(wasm=sha256(wasm.read_bytes()).hexdigest(),paragraphs=25,blocks=14,controls=18,rows=4,
        matched_cells=12,empty_cells=sum(not t for row in shown for t in row),bullets_and_tabs=[7,8],
        exact_xml_with_bullets_and_tabs=True,normalized_pdf_match=True,length=len(''.join(actual)),omissions=notes)
    Path(__file__).with_suffix('.json').write_text(json.dumps(result,indent=2)+'\n')
    print('PASS',len(actual),'paragraphs',Counter(n['kind'] for n in notes))


if __name__=='__main__':
    if not __debug__:
        raise SystemExit('Assertions must be enabled')
    try:
        main()
    except Exception:
        raise SystemExit('Private input check failed. Details suppressed.') from None
