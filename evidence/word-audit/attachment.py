"""One consented pair only, aggregate-only comparison. No file identifiers or raw text."""
from collections import Counter
from glob import glob
from io import BytesIO
import json
from pathlib import Path
import subprocess
import unicodedata
from zipfile import ZipFile
from lxml import etree as E
from compare import DST, NS, compare

def load(ext):
    path,=glob('/tmp/codex-remote-attachments/*/*/*/*.'+ext)
    return Path(path).read_bytes()

def norm(value):
    return ''.join(unicodedata.normalize('NFC',value).split())

def main():
    blob,pdf=load('docx'),load('pdf')
    data,=compare([blob])
    legacy=data['legacy']
    def pdf_call(*args):
        return subprocess.check_output(args,input=pdf,stderr=subprocess.DEVNULL).decode()
    pages=pdf_call('pdftotext','-layout','-','-').rstrip('\f').split('\f')
    image_rows=pdf_call('pdfimages','-list','-').splitlines()[2:]
    with ZipFile(BytesIO(blob)) as z:
        xml=E.fromstring(z.read('word/document.xml'))
        footer=E.fromstring(z.read(next(n for n in z.namelist() if n.startswith('word/footer'))))
    w='{'+NS+'}'
    def tags(e,k):
        return list(e.iter(w+k))
    def source(p):
        return norm(''.join(t.text or '' for t in tags(p,'t')))
    def rendered(p):
        return norm(''.join(r['text'] for r in p['runs']))
    source_p=[source(p) for p in tags(xml,'p')]
    blocks=legacy['blocks']
    assert len(blocks)==14 and 'rows' in blocks[12]
    rows=blocks[12]['rows']
    actual=[rendered(p) for b in blocks for p in ([b] if 'runs' in b else [p for row in b['rows'] for cell in row for p in cell['paragraphs']])]
    cells=[[source(c) for c in tags(row,'tc')] for row in tags(xml,'tr')]
    shown=[[''.join(rendered(p) for p in c['paragraphs']) for c in row] for row in rows]
    assert [len(r) for r in cells]==[3]*4 and cells==shown
    assert all(c['span']==1 and len(c['paragraphs'])==1 for row in rows for c in row)
    # Independently derived from numbering/style references in WORD-ORACLE.
    expected=[('•' if i in (7,8) else '')+t for i,t in enumerate(source_p,1)]
    assert expected==actual
    assert len(pages)==2 and norm(pages[1]).endswith('2')
    body_pdf=norm(pages[0])+norm(pages[1])[:-1]
    assert body_pdf==''.join(expected)
    fields=[t.text.strip().split()[0] for t in tags(footer,'instrText')]
    assert fields==['PAGE']
    result=dict(source=dict(texts=len(tags(xml,'t')),nonempty=sum(bool(norm(t.text or '')) for t in tags(xml,'t')),
        paragraphs=len(source_p),drawings=len(tags(xml,'drawing')),footer_page_field=True),
        pdf=dict(pages=len(pages),images_by_page=[sum(r.split()[0]==str(i) and r.split()[2]=='image' for r in image_rows) for i in (1,2)],
            last_page_number_matches=True,body_with_bullets_matches_after_normalization=True,
            normalized_length_with_bullets=len(body_pdf)),
        legacy=dict(blocks=len(blocks),paragraphs_matched=len(actual),cells_matched=sum(map(len,shown)),empty_cells=sum(not t for row in shown for t in row),
            bullets_at=[7,8],partial=legacy['partial'],omissions=Counter(o['kind'] for o in legacy['omissions']),
            output_matches_body_only=True),common_unsupported=data['common']=={'error':'unsupported'})
    (DST/'attachment.json').write_text(json.dumps(result,indent=2)+'\n')
    print(result)

if __name__=='__main__':
    try:
        main()
    except Exception:
        raise SystemExit('Private input check failed. Details suppressed.') from None
