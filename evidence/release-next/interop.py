"""Independent OOXML writers. Run on synthetic data only, from the project root."""
from io import BytesIO
from pathlib import Path
from importlib.metadata import version
from hashlib import sha256
import json
import subprocess
from docx import Document
from openpyxl import Workbook
import xlsxwriter
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE
from pptx.util import Inches
from pptx.dml.color import RGBColor

wasm = Path("target/ooxml-release/site/engine.wasm")
report = dict(sha256=sha256(wasm.read_bytes()).hexdigest(),
              writers={p:version(p) for p in ["python-docx","python-pptx","openpyxl","XlsxWriter"]},
              cases={})
def test(name, kind, buf, required):
    data = buf.getvalue()
    arg = b"A1:B2" if kind == 2 else b""
    js = """
    const fs = require("node:fs"), bytes=fs.readFileSync(0);
    const w = new WebAssembly.Instance(new WebAssembly.Module(fs.readFileSync(process.argv[1]))).exports;
    const p = w.oo_input(bytes.length);
    if(!p) throw Error("allocation");
    new Uint8Array(w.memory.buffer,p,bytes.length).set(bytes);
    const n=w.oo_read(Number(process.argv[2]),0,Number(process.argv[3]));
    process.stdout.write(Buffer.from(w.memory.buffer,w.oo_result(),n));
    """
    value=json.loads(subprocess.check_output(["node","-e",js,str(wasm),str(kind),str(len(arg))],
                                           input=arg+data,timeout=15))
    text=json.dumps(value,ensure_ascii=False)
    ok=all(token in text for token in required) and value.get("kind")==kind
    report["cases"][name] = value.get("error","ok" if ok else "mismatch")

def generate(test):
    for table in (False,True):
        d=Document()
        d.add_paragraph("みなと")
        if table:
            d.add_table(rows=1,cols=2).cell(0,1).text="72"
        buf=BytesIO()
        d.save(buf)
        test("docx-"+("table" if table else "paragraph"),1,buf,["みなと"]+(["72"] if table else []))
    for writer in ("xlsxwriter","openpyxl"):
        buf=BytesIO()
        if writer=="openpyxl":
            book=Workbook()
            book.active["A1"]="みなと"
            book.active["B2"]=72
            book.save(buf)
        else:
            book=xlsxwriter.Workbook(buf,{"in_memory":True})
            sheet=book.add_worksheet()
            sheet.write(0,0,"みなと")
            sheet.write(1,1,72)
            book.close()
        test(writer,2,buf,["みなと","72"])
    for text in (False,True):
        deck=Presentation()
        page=deck.slides.add_slide(deck.slide_layouts[6])
        shape=page.shapes.add_shape(MSO_SHAPE.RECTANGLE,Inches(1),Inches(1),Inches(2),Inches(1))
        shape.fill.solid()
        shape.fill.fore_color.rgb=RGBColor.from_string("335577")
        if text: shape.text="みなと"
        buf=BytesIO()
        deck.save(buf)
        test("pptx-"+("text" if text else "rect"),3,buf,["335577"]+(["みなと"] if text else []))

if __name__ == "__main__":
    generate(test)
    print(json.dumps(report,indent=2))
