"""Follow-up probes for Excel. Not scored by the current semantic audit.
Uses only synthetic OPCs. Run python3 -B contrast.py with lxml, node and the local candidate.
"""
import hashlib
import json
from pathlib import Path
import sys
import subprocess
from lxml import etree as ET

sys.dont_write_bytecode = True
ROOT = Path('/workspace/ooxml-docs')
OUT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'tests/ooxml'))
from fixtures import links, package

WASM = ROOT / 'target/ooxml-release/site/engine.wasm'
SHA256 = 'be1deff4c58cc033591e5cc21d7959ca376945ab0b4b6653d17cd6dd561d4032'
SCHEMA = Path('/workspace/scratch/ecma/ECMA-376')
EDITIONS = {
    'Strict': ('http://purl.oclc.org/ooxml/spreadsheetml/main',
               'http://purl.oclc.org/ooxml/officeDocument/relationships'),
    'Transitional': ('http://schemas.openxmlformats.org/spreadsheetml/2006/main',
                     'http://schemas.openxmlformats.org/officeDocument/2006/relationships'),
}
JS = """
const fs = require("node:fs");
const moduleBytes = fs.readFileSync(process.argv[1]);
const digest = require("node:crypto").createHash("sha256").update(moduleBytes).digest("hex");
if (digest !== process.argv[2]) throw Error("WASM changed");
const w = new WebAssembly.Instance(new WebAssembly.Module(moduleBytes)).exports;
const range = Buffer.from("A1");
const data = Buffer.concat([range, fs.readFileSync(0)]);
const offset = w.oo_input(data.length);
if (!offset) throw Error("input");
new Uint8Array(w.memory.buffer, offset, data.length).set(data);
const n = w.oo_read(2, 0, range.length);
process.stdout.write(Buffer.from(w.memory.buffer, w.oo_result(), n));
"""

def sha(data):
    return hashlib.sha256(data).hexdigest()

def schema(edition):
    path = SCHEMA / ('OfficeOpenXML-XMLSchema-' + edition) / 'sml.xsd'
    parser = ET.XMLParser(resolve_entities=False, no_network=True)
    return ET.XMLSchema(ET.parse(str(path), parser)), sha(path.read_bytes())

def synthetic(edition, validator, *, view='', prop='<workbookPr/>', raw='<v>1</v>',
              cell_type='', fmt='0', parent='', child=''):
    namespace, rel = EDITIONS[edition]
    book = (f'<workbook xmlns="{namespace}" xmlns:r="{rel}">{prop}'
            '<bookViews><workbookView/></bookViews>'
            '<sheets><sheet sheetId="1" name="Audit" r:id="s"/></sheets></workbook>')
    # defaultRowHeight forces the layout result even if grid lines are enabled.
    views = '' if view is None else f'<sheetViews><sheetView workbookViewId="0" {view}/></sheetViews>'
    sheet = (f'<worksheet xmlns="{namespace}">{views}<sheetFormatPr defaultRowHeight="15"/>'
             f'<sheetData><row r="1"><c r="A1" s="1" {cell_type}>{raw}</c></row></sheetData></worksheet>')
    styles = (f'<styleSheet xmlns="{namespace}">'
              '<numFmts count="2"><numFmt numFmtId="164" formatCode="0.0%"/>'
              '<numFmt numFmtId="165" formatCode="yyyy-mm-dd"/></numFmts>'
              '<fonts count="1"><font><sz val="11"/></font></fonts>'
              '<fills count="4"><fill><patternFill patternType="none"/></fill>'
              '<fill><patternFill patternType="gray125"/></fill>'
              '<fill><patternFill patternType="solid"><fgColor rgb="FF123456"/></patternFill></fill>'
              '<fill><patternFill patternType="solid"><fgColor rgb="FF654321"/></patternFill></fill></fills>'
              '<borders count="3"><border/>'
              '<border><top style="thin"><color rgb="FF112233"/></top></border>'
              '<border><top style="thin"><color rgb="FFAABBCC"/></top></border></borders>'
              '<cellStyleXfs count="2"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/>'
              f'<xf numFmtId="0" fontId="0" {parent}/></cellStyleXfs>'
              '<cellXfs count="2"><xf xfId="0" numFmtId="0" fontId="0" fillId="0" borderId="0"/>'
              f'<xf xfId="1" numFmtId="{fmt}" applyNumberFormat="1" fontId="0" {child}/></cellXfs>'
              '<cellStyles count="2"><cellStyle name="Normal" xfId="0" builtinId="0"/>'
              '<cellStyle name="AuditRule" xfId="1"/></cellStyles></styleSheet>')
    parts = {'xl/book.xml': ('spreadsheetml.sheet.main', book),
             'xl/page.xml': ('spreadsheetml.worksheet', sheet),
             'xl/format.xml': ('spreadsheetml.styles', styles)}
    for _, xml in parts.values():
        validator.assertValid(ET.fromstring(xml.encode()))
    return package('xl/book.xml', parts,
                   {'xl/book.xml': links(('s','worksheet','page.xml'), ('f','styles','format.xml'),namespace=rel)},
                   namespace=rel)

def cases():
    # All expectations are literals. The mask behavior of missing apply* with
    # conflicting child IDs is a product interpretation, not a normative default.
    for key, attr, enabled in [('no-view',None,True),('omitted','',True),('on','showGridLines="1"',True),
                               ('off','showGridLines="0"',False),('false','showGridLines="false"',False)]:
        yield 'X18', key, dict(view=attr), {'grid': enabled}
    for key, attr in [('omitted',''),('number','t="n"')]:
        yield 'X36', key, dict(cell_type=attr, raw='<v>0.125</v>', fmt='164'), {'text':'12.5%','align':'right'}
    yield 'X36','literal',dict(cell_type='t="inlineStr"',raw='<is><t>0.125</t></is>',fmt='164'), {'text':'0.125','align':'left'}
    for key, prop, text in [('no-element','','1904-01-01'),('omitted','<workbookPr/>','1904-01-01'),
             ('zero','<workbookPr date1904="0"/>','1904-01-01'),
             ('false','<workbookPr date1904="false"/>','1904-01-01'),
             ('one','<workbookPr date1904="1"/>','1908-01-02'),
             ('true','<workbookPr date1904="true"/>','1908-01-02')]:
        yield 'X37',key,dict(prop=prop,raw='<v>1462</v>',fmt='165'),{'text':text}
    # Two distinct parent records, plus childless, conflicting and applied overrides.
    for code, ident, flag, a, b, expected_a, expected_b in [
            ('X42','fillId','applyFill',2,3,{'bg':0x123456},{'bg':0x654321}),
            ('X43','borderId','applyBorder',1,2,{'edges':[0x112233,None,None,None]},
                                               {'edges':[0xAABBCC,None,None,None]})]:
        for key, parent_id, child_id, use, expected in [
                ('parent-only',a,None,None,expected_a),('different-parent',b,None,None,expected_b),
                ('conflict-off',a,b,'0',expected_a),('conflict-false',b,a,'false',expected_b),
                ('conflict-on',a,b,'1',expected_b),('conflict-true',b,a,'true',expected_a),
                ('product-omitted-flag-with-id',a,b,None,expected_b)]:
            parent = f'{ident}="{parent_id}" {flag}="1"'
            child = '' if child_id is None else f'{ident}="{child_id}"'
            if use is not None:
                child += f' {flag}="{use}"'
            yield code,key,dict(parent=parent,child=child),expected

def run():
    assert __debug__ and sha(WASM.read_bytes()) == SHA256
    output = {'wasm': SHA256, 'script': sha(Path(__file__).read_bytes()), 'schemas':{}, 'requests':[]}
    for edition in EDITIONS:
        validator, schema_sha = schema(edition)
        output['schemas'][edition] = schema_sha
        for identifier, key, args, expected in cases():
            row = dict(edition=edition, id=identifier, case=key, expected=expected, passed=False)
            output['requests'].append(row)
            try:
                data = synthetic(edition,validator,**args)
                row.update(input_sha256=sha(data), valid_parts=3)
                result = json.loads(subprocess.check_output(
                    ['node','-e',JS,str(WASM),SHA256],input=data,timeout=15))
                row['result'] = result
                assert result['kind'] == 2 and result['bounds'] == [0,0,1,1]
                cell, = result['cells']
                assert cell['rect'] == [0,0,1,1]
                layout = result['layout']
                idx, = layout['refs']
                assert type(idx) is int and 0 <= idx < len(layout['styles'])
                style = layout['styles'][idx]
                observed = {'text':cell['text'], 'grid':layout['grid'], 'align':style['align'],
                            'bg':style['bg'], 'edges':style['edges']}
                actual = row['observed'] = {field: observed[field] for field in expected}
                assert json.dumps(actual,sort_keys=True)==json.dumps(expected,sort_keys=True)
                row['passed'] = True
            except Exception as error:
                row['failure'] = repr(error)
                print('FAIL',edition,identifier,key,str(error)[:110])
    assert sha(WASM.read_bytes()) == SHA256
    records = output['requests']
    assert len(records)==56
    (OUT/'results.json').write_text(json.dumps(output,indent=2,ensure_ascii=False)+'\n')
    for rule in ('X18','X36','X37','X42','X43'):
        subset=[r for r in records if r['id']==rule]
        print(rule,sum(r['passed'] for r in subset),'/',len(subset))
    assert all(r['passed'] for r in records)

if __name__=='__main__':
    if not __debug__:
        raise RuntimeError('assertions required')
    run()
