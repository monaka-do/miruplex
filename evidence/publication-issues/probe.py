"""Focused observations on synthetic documents. Not an Office conformance suite."""
from pathlib import Path
from io import BytesIO
from hashlib import sha256
from zipfile import ZipFile
import json,sys
import xlsxwriter
import pptx
from pptx.enum.shapes import MSO_SHAPE
from pptx.util import Inches
from pptx.dml.color import RGBColor

root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root/"tests/ooxml"))
from blockers import read, patch, SITE, slides


def book(case):
    buf=BytesIO()
    with xlsxwriter.Workbook(buf, {"in_memory": True}) as wb:
        sheet=wb.add_worksheet()
        mask=wb.add_format({"num_format": ";;;"})
        if case=='conditional':
            sheet.conditional_format('A1',{'type':'cell','criteria':'>','value':0,'format':mask})
        if case=='row':
            sheet.set_row(0, None, mask)
        if case=='column':
            sheet.set_column(0,0,12,mask)
        sheet.write_number(0,0,72523,mask if case=='direct' else None)
    raw=buf.getvalue()
    if case in ('row','column'):
        # Isolate row/column formatting by removing the writer's repeated local style.
        raw=patch(raw,'<c r="A1" s="1">','<c r="A1">')
    with ZipFile(BytesIO(raw)) as src:
        if case!='plain':
            assert b';;;' in src.read("xl/styles.xml")
    return raw


def presentation(outside):
    doc=pptx.Presentation()
    slide=doc.slides.add_slide(doc.slide_layouts[6])
    shape=slide.shapes.add_shape(MSO_SHAPE.RECTANGLE,doc.slide_width+Inches(1) if outside else Inches(1),Inches(1),Inches(2),Inches(1))
    shape.fill.solid()
    shape.fill.fore_color.rgb=RGBColor.from_string("335577")
    shape.text="LABEL72523"
    buf=BytesIO()
    doc.save(buf)
    return buf.getvalue()


def cases():
    for s in ['plain','direct','row','column','conditional']:
        yield 'xls-'+s,166,book(s),'72523'
    for outside in [False,True]:
        label="outside" if outside else "inside"
        yield 'ppt-lib-'+label,167,presentation(outside),'LABEL72523'
        for strict in [False,True]:
            blob=slides(strict=strict,caption="<a:r><a:t>LABEL72523</a:t></a:r>")
            if outside:
                # slide width 400px. Move the label and the chart to x=500, 600.
                for was,now in [(230,500),(60,600)]:
                    blob=patch(blob,f'x="{9525*was}"',f'x="{9525*now}"')
            yield 'ppt-'+('strict-' if strict else 'trans-')+label,167,blob,'LABEL72523'


if __name__=='__main__':
    sample=list(cases())
    sha=sha256((SITE/'engine.wasm').read_bytes()).hexdigest()
    assert sha==json.loads((root/'evidence/word-hf/manifest.json').read_text())['engine.wasm']
    answers=read(False,[(n,b,'A1:A1' if n==166 else '') for _,n,b,_ in sample])
    out=dict(wasm=sha,xlsxwriter=xlsxwriter.__version__,pptx=pptx.__version__,observations={})
    for (k,n,_,token),answer in zip(sample,answers,strict=True):
        out['observations'][k]=dict(status=answer.get('error','accepted'),value=token in json.dumps(answer),series=[v['series'] for v in answer.get('items',[]) if 'series' in v])
    print(json.dumps(out,indent=2))
