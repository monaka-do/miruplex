"""Render trusted, generated samples in an isolated LibreOffice profile for comparison."""
from base64 import b64encode
from pathlib import Path
import subprocess
import tempfile

import fitz

COUNTS={'docx':2,'xlsx':2,'pptx':3}


def references(root, data):
    root.mkdir(parents=True,exist_ok=True)
    sources=[]
    for ext,content in data.items():
        source=root/f'{ext}.{ext}'
        source.write_bytes(content)
        sources.append(source)
    with tempfile.TemporaryDirectory(dir=root) as temp:
        subprocess.run(['soffice','-env:UserInstallation='+Path(temp).as_uri(),
                        '--headless','--convert-to','pdf','--outdir',str(root),
                        *map(str,sources)],check=True,timeout=120)
    result={}
    for ext,count in COUNTS.items():
        with fitz.open(root/f'{ext}.pdf') as pdf:
            if len(pdf)!=count:
                raise ValueError(f'{ext} expected {count} pages, got {len(pdf)}')
            pages=[]
            for i,page in enumerate(pdf):
                text=page.get_text()
                if not text.strip() or '###' in text or '#REF!' in text:
                    raise ValueError(f'check {ext} page {i+1}')
                scale=1440/page.rect.width
                pix=page.get_pixmap(matrix=fitz.Matrix(scale,scale),alpha=False)
                png=pix.tobytes('png')
                (root/f'{ext}-{i+1}.png').write_bytes(png)
                pages.append(b64encode(png).decode())
            result[ext]=pages
    return result


if __name__ == '__main__':
    from samples import samples
    import json
    from hashlib import sha256
    root=Path(__file__).resolve().parents[3]/'target/sample-tabs/reference'
    data=samples()
    pages=references(root,data)
    rendered=json.dumps(pages,separators=(',',':')).encode()
    (root/'reference.json').write_bytes(rendered)
    (root/'sources.json').write_text(json.dumps(
        {k:sha256(v).hexdigest() for k,v in {**data,'reference':rendered}.items()},indent=2))
