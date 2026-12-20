"""Compare built Word readers on synthetic inputs. No user documents in this suite."""
from base64 import b64encode
from collections import Counter
from hashlib import sha256
from io import BytesIO
from itertools import product
import json
from pathlib import Path
import subprocess
from zipfile import ZipFile
from lxml import etree as E
from legacy import cases, styled, text, ROOT, SITE, NS, docx
from preflight import fixtures, alternate_docx

DST = Path(__file__).resolve().parent
WASM = {'legacy': SITE/'word.wasm', 'common': ROOT/'target/ooxml-release/site/engine.wasm'}
XSD = Path('/workspace/scratch/ecma/ECMA-376/OfficeOpenXML-XMLSchema-Transitional/wml.xsd')
JS = """
const fs = require('fs'), inputs=JSON.parse(fs.readFileSync(0,'utf8'));
const mods = process.argv.slice(1).map(path=>new WebAssembly.Module(fs.readFileSync(path)));
function read(bytes,i){
 const w=new WebAssembly.Instance(mods[i]).exports;
 const ptr=(i?w.oo_input:w.allocate)(bytes.length);
 if (!ptr) throw Error('allocation');
 new Uint8Array(w.memory.buffer,ptr,bytes.length).set(bytes);
 const n=i?w.oo_read(1,0,0):w.parse_docx();
 return JSON.parse(new TextDecoder().decode(new Uint8Array(w.memory.buffer,i?w.oo_result():w.output(),n)));
}
process.stdout.write(JSON.stringify(inputs.map(b=>[0,1].map(i=>read(Buffer.from(b,'base64'),i)))));
"""
def compare(docs):
    data = json.dumps([b64encode(b).decode() for b in docs]).encode()
    pairs = json.loads(subprocess.check_output(['node','-e',JS,*WASM.values()],input=data,timeout=90))
    return [dict(zip(WASM,p,strict=True)) for p in pairs]

def schema():
    # The distribution omits a location for the XML namespace. Supply only xml:space.
    class Resolver(E.Resolver):
        def resolve(self,url, pubid, context):
            if url=='urn:audit:xml':
                return self.resolve_string('''<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema"
                targetNamespace="http://www.w3.org/XML/1998/namespace">
                <xs:attribute name="space"><xs:simpleType><xs:restriction base="xs:NCName">
                <xs:enumeration value="default"/><xs:enumeration value="preserve"/>
                </xs:restriction></xs:simpleType></xs:attribute></xs:schema>''',context)
    parser=E.XMLParser(no_network=True)
    parser.resolvers.add(Resolver())
    root=E.fromstring(f'''<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema">
      <xs:import namespace="http://www.w3.org/XML/1998/namespace" schemaLocation="urn:audit:xml"/>
      <xs:import namespace="{NS}" schemaLocation="{XSD.as_uri()}"/>
      </xs:schema>'''.encode(),parser)
    return E.XMLSchema(root)

def visibility(flags):
    d,p,a,b,r=flags
    def flag(v):
        return '' if v is None else f'<w:vanish w:val="{v}"/>'
    styles=f'''<w:docDefaults><w:rPrDefault><w:rPr>{flag(d)}</w:rPr></w:rPrDefault></w:docDefaults>
      <w:style w:type="paragraph" w:styleId="P"><w:rPr>{flag(p)}</w:rPr></w:style>
      <w:style w:type="character" w:styleId="A"><w:rPr>{flag(a)}</w:rPr></w:style>
      <w:style w:type="character" w:styleId="B"><w:basedOn w:val="A"/><w:rPr>{flag(b)}</w:rPr></w:style>'''
    body=f'''<w:p><w:pPr><w:pStyle w:val="P"/></w:pPr>
      <w:r><w:rPr><w:vanish w:val="0"/></w:rPr><w:t>OK</w:t></w:r>
      <w:r><w:rPr><w:rStyle w:val="B"/>{flag(r)}</w:rPr><w:t>MASK</w:t></w:r></w:p>'''
    return styled(styles,body)

def hidden(flags):
    # ISO/IEC 29500-1:2026 §17.7.3, no table style in these examples.
    d,p,a,b,r=flags
    if r is not None:
        return bool(r)
    character = a if b is None else b
    return bool(d) or bool(p)!=bool(character)

def classify(h,res):
    if 'error' in res:
        return 'reject'
    val=text(res['blocks'])
    if h and 'MASK' in json.dumps(res):
        return 'exposed'
    if not h and 'MASK' not in val:
        return 'missing'
    return 'match' if val==('OK' if h else 'OKMASK') else 'other'

def main():
    xsd=schema()
    rows=list(product((None,0,1),repeat=5))
    blobs=[visibility(r) for r in rows]
    others={name:b for name,b,_ in cases()}
    others.update(fixtures())
    others.update(alternate=alternate_docx())
    for key in ('Heading1','Unknown'):
        others['undefined_'+key]=docx(f'<w:p><w:pPr><w:pStyle w:val="{key}"/></w:pPr><w:r><w:t>A</w:t></w:r></w:p>')
    def invalid(blob):
        with ZipFile(BytesIO(blob)) as z:
            return [n for n in z.namelist() if n.startswith('word/') and n.endswith('.xml')
                    and not xsd.validate(E.fromstring(z.read(n)))]
    assert not any(invalid(b) for b in blobs)
    results=compare(blobs+list(others.values()))
    obs=[]
    for flags,pair in zip(rows,results[:len(rows)],strict=True):
        h=hidden(flags)
        obs.append(dict(flags=flags,hidden=h,verdict={k:classify(h,r) for k,r in pair.items()},responses=pair))
    summary={k:Counter(row['verdict'][k] for row in obs) for k in WASM}
    extra={key:dict(invalid=invalid(others[key]),**pair) for key,pair in zip(others,results[len(rows):],strict=True)}
    report=dict(wasm={k:sha256(p.read_bytes()).hexdigest() for k,p in WASM.items()},
                schema=sha256(XSD.read_bytes()).hexdigest(),visibility=summary,
                axes=['docDefaults','paragraph','characterBase','characterChild','direct'],matrix=obs,additional=extra)
    (DST/'comparison.json').write_text(json.dumps(report,ensure_ascii=False,indent=1)+'\n')
    print(summary)
    for k,pair in extra.items():
        print(k, '*' if pair['invalid'] else '-',*[r.get('error',text(r)[:12]) for r in (pair['legacy'],pair['common'])])

if __name__=='__main__':
    main()
