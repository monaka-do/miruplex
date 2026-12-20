"""Synthetic presentation text-box controls. Run from the repository root.

python3 -B evidence/semantic-fix/textbox/reproduce.py --xsd /workspace/scratch/ecma/ECMA-376
Only the selected slide part is schema-checked. The package scaffolding from
tests/ooxml/fixtures.py is minimal and not a whole-document conformance test.
"""
import argparse
import hashlib
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path.cwd()
sys.path.insert(0, str(ROOT/'tests/ooxml'))
from fixtures import slides

SOLID = '<a:solidFill><a:srgbClr val="447799"/></a:solidFill>'
BOX = (
    '<spTree><nvGrpSpPr><cNvPr id="1" name="Tree"/><cNvGrpSpPr/><nvPr/></nvGrpSpPr>'
    '<grpSpPr/><sp><nvSpPr><cNvPr id="2" name="Box"/><cNvSpPr txBox="1"/><nvPr/></nvSpPr>'
    '<spPr><a:xfrm><a:off x="95250" y="95250"/><a:ext cx="1714500" cy="952500"/></a:xfrm>'
    '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom>' + SOLID + '</spPr>'
    '<style><a:lnRef idx="0"><a:srgbClr val="000000"/></a:lnRef>'
    '<a:fillRef idx="0"><a:srgbClr val="000000"/></a:fillRef>'
    '<a:effectRef idx="0"><a:srgbClr val="000000"/></a:effectRef>'
    '<a:fontRef idx="minor"><a:srgbClr val="112233"/></a:fontRef></style>'
    '<txBody><a:bodyPr></a:bodyPr><a:lstStyle/><a:p><a:pPr></a:pPr>'
    '<a:r><a:t>ABC</a:t></a:r></a:p></txBody></sp></spTree>'
)
# Each mutation edits the baseline once, never a previous mutation.
CASES = {
    'solid': (None, None, '20.1.8.54', 'ok'),
    'noFill': (SOLID, '<a:noFill/>', '20.1.8.44', 'broken'),
    'wrapNone': ('<a:bodyPr>', '<a:bodyPr wrap="none">', '21.1.2.1.1', 'unsupported'),
    'wrapSquare': ('<a:bodyPr>', '<a:bodyPr wrap="square">', '21.1.2.1.1', 'unsupported'),
    'spAutoFit': ('</a:bodyPr>', '<a:spAutoFit/></a:bodyPr>', '21.1.2.1.4', 'unsupported'),
    'defRPr': ('</a:pPr>', '<a:defRPr sz="1200"/></a:pPr>', '21.1.2.3.3', 'unsupported'),
}
NODE = """
const fs = require("node:fs");
const wasm = fs.readFileSync(process.argv[1]);
const mod = new WebAssembly.Module(wasm);
const results = JSON.parse(fs.readFileSync(0,"utf8")).map(b64=>{
    const w = new WebAssembly.Instance(mod).exports;
    const data = Buffer.from(b64,"base64"), p = w.oo_input(data.length);
    if (!p) throw Error("input");
    new Uint8Array(w.memory.buffer,p,data.length).set(data);
    const n = w.oo_read(3,0,0);
    const out = JSON.parse(Buffer.from(w.memory.buffer,w.oo_result(),n));
    if (out.error) return {status:out.error};
    const item = out.items[0];
    return {status:"ok", oneLabel:out.items.length===1 && item.type==="rect" && item.text==="ABC",
            color:item.color, ink:item.ink?.color, size:item.ink?.size};
});
process.stdout.write(JSON.stringify(results));
"""

def package(strict, case):
    old, new, _, _ = CASES[case]
    box = BOX
    if old:
        if box.count(old) != 1:
            raise ValueError(case)
        box = box.replace(old, new, 1)
    result = BytesIO()
    with ZipFile(BytesIO(slides(strict=strict))) as src, ZipFile(result,'w') as dst:
        for name in src.namelist():
            content = src.read(name)
            if name == 'ppt/slide.xml':
                prefix = content.decode().split('<cSld>')[0]
                slide = (prefix+'<cSld>'+box+'</cSld></sld>').encode()
                content = slide
            dst.writestr(ZipInfo(name),content,compress_type=ZIP_DEFLATED)
    return result.getvalue(),slide


def digest(b):
    return hashlib.sha256(b).hexdigest()


def main():
    from base64 import b64encode
    parser=argparse.ArgumentParser()
    parser.add_argument('--wasm',type=Path,default=ROOT/'target/ooxml-release/site/engine.wasm')
    parser.add_argument('--xsd',type=Path)
    parser.add_argument('--out',type=Path,default=Path(__file__).with_name('result.json'))
    args=parser.parse_args()
    wasm=digest(args.wasm.read_bytes())
    inputs, rows = [], []
    for profile in ['Strict','Transitional']:
        if args.xsd:
            from lxml import etree as E
            schema=E.XMLSchema(E.parse(str(args.xsd/('OfficeOpenXML-XMLSchema-'+profile)/'pml.xsd'),
                                       E.XMLParser(no_network=True,resolve_entities=False)))
        for case,(_,_,section,prior) in CASES.items():
            data,slide=package(profile=='Strict',case)
            if args.xsd:
                schema.assertValid(E.fromstring(slide))
            inputs.append(b64encode(data).decode())
            rows.append(dict(profile=profile,case=case,part1=section,previousFailurePattern=prior,
                             sha256=digest(data),slideXsd='valid' if args.xsd else 'unchecked'))
    outcomes=json.loads(subprocess.check_output(['node','-e',NODE,str(args.wasm)], input=json.dumps(inputs).encode()))
    if wasm!=digest(args.wasm.read_bytes()):
        raise ValueError('WASM changed during execution')
    for row,actual in zip(rows,outcomes,strict=True):
        row['actual']=actual
        row['matchesObservedPattern']=actual['status']==row['previousFailurePattern']
        if row['case']=='solid' and (not actual.get('oneLabel') or actual.get('color')!='447799' or actual.get('ink')!='112233'):
            raise ValueError('positive control failed')
    result=dict(wasm_sha256=wasm,fixtures_sha256=digest((ROOT/'tests/ooxml/fixtures.py').read_bytes()),
                standard='ISO/IEC 29500-1:2026',
                supportingClauses=['19.3.1.13','19.3.1.44','20.1.10.85','21.1.2.2.7','20.1.10.68'],
                schemaScope='ECMA-376 Ed.5 selected slide only',
                scope='oo_read(3,0,0), acceptance only. No claim of wrapping, auto-fit or rendered layout correctness.',
                rows=rows)
    args.out.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
    print('Observed pattern',sum(r['matchesObservedPattern'] for r in rows),'of',len(rows))
    print([(r['case'],r['actual']['status']) for r in rows[:len(CASES)]])


if __name__ == '__main__':
    main()

