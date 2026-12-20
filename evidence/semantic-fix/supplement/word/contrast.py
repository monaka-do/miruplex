"""Synthetic Word section inheritance probes for ISO/IEC 29500-1:2026 §§17.10.2, .5, .6, 17.17.4.
Reads the compiled common WASM once. Does not run viewer code or load non-synthetic files.
"""
import base64
from hashlib import sha256
from pathlib import Path
import json
import os
import subprocess
import sys
sys.dont_write_bytecode = True
ROOT = Path('/workspace/ooxml-docs')
OUT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'tests/ooxml'))
from fixtures import package, links
from readiness import MAIN, STRICT, STRICT_NS, REL, NS

# Per input section: default header, default footer, first header, first footer,
# w:titlePg (None = absent, '' = element present without val). No parity switch.
default = ('HA', 'FA', None, None, None)
inherit = (None, None, None, None, None)
override = ('HB', 'FB', None, None, None)
def dual(flag):
    return ('HA', 'FA', 'HX', 'FX', flag)
# The final column is a fixed oracle of the selected texts, not a second resolver.
CASES = [
 ('W28+W51:one', [default], [('HA','FA')]),
 ('W28+W51:inherit', [default,inherit], [('HA','FA'),('HA','FA')]),
 ('W28:header-only', [default,('HB',None,None,None,None)], [('HA','FA'),('HB','FA')]),
 ('W51:footer-only', [default,(None,'FB',None,None,None)], [('HA','FA'),('HA','FB')]),
 ('W28+W51:both', [default,override], [('HA','FA'),('HB','FB')]),
 ('W28+W51:nearest', [default,override,inherit], [('HA','FA'),('HB','FB'),('HB','FB')]),
 ('W28+W51:reset-one', [default,override,('HA',None,None,None,None)], [('HA','FA'),('HB','FB'),('HA','FB')]),
 ('W52:absent', [dual(None)], [('HA','FA')]),
 ('W52:false', [dual('false')], [('HA','FA')]),
 ('W52:zero', [dual('0')], [('HA','FA')]),
 ('W52:present', [dual('')], [('HX','FX')]),
 ('W52:true', [dual('true')], [('HX','FX')]),
 ('W52:one', [dual('1')], [('HX','FX')]),
 ('W52:prior-true-then-absent', [dual('true'),inherit], [('HX','FX'),('HA','FA')]),
 ('W52:prior-true-then-false', [dual('true'),(None,None,None,None,'false')], [('HX','FX'),('HA','FA')]),
 ('W52:first-inherited', [dual('false'),(None,None,None,None,'true')], [('HA','FA'),('HX','FX')]),
 ('W52:first-override', [dual('true'),(None,None,'HY',None,'true')], [('HX','FX'),('HY','FX')]),
 ('W52:missing-first', [('HA','FA',None,None,'true'),inherit], [(None,None),('HA','FA')]),
]
def synth(strict, rules):
    ns, rel = (STRICT_NS, STRICT) if strict else (NS, REL)
    attrs = f'xmlns:w="{ns}" xmlns:r="{rel}"'
    parts, refs = {}, {}
    body = ''
    for i,(h,f,first_h,first_f,title) in enumerate(rules):
        section = ''
        for key,kind,variant,tag in [(h,'header','default','hdr'),(first_h,'header','first','hdr'),
                                     (f,'footer','default','ftr'),(first_f,'footer','first','ftr')]:
            if key is None:
                continue
            section += f'<w:{kind}Reference w:type="{variant}" r:id="{key}"/>'
            refs[key] = (key,kind,key+'.xml')
            parts[f'word/{key}.xml'] = ('wordprocessingml.'+kind,
                f'<w:{tag} {attrs}><w:p><w:r><w:t>{key}</w:t></w:r></w:p></w:{tag}>')
        if title is not None:
            section += '<w:titlePg/>' if title=='' else f'<w:titlePg w:val="{title}"/>'
        section = f'<w:sectPr>{section}</w:sectPr>'
        last = i==len(rules)-1
        prop = '' if last else '<w:pPr>'+section+'</w:pPr>'
        body += f'<w:p>{prop}<w:r><w:t>B{i}</w:t></w:r></w:p>'
        if last:
            body += section
    parts[MAIN] = ('wordprocessingml.document.main',
                   f'<w:document {attrs}><w:body>{body}</w:body></w:document>')
    return package(MAIN, parts, {MAIN:links(*refs.values(),namespace=rel)},namespace=rel)

NODE = r"""
const fs=require("node:fs");
const [wasm,docs]=JSON.parse(fs.readFileSync(0));
const moduleBytes=new WebAssembly.Module(Buffer.from(wasm,"base64"));
function read(doc) {
 const w=new WebAssembly.Instance(moduleBytes).exports;
 const data=Buffer.from(doc,"base64"), p=w.oo_input(data.length);
 if(!p) throw Error('No input buffer');
 new Uint8Array(w.memory.buffer,p,data.length).set(data);
 const n=w.oo_read(1,0,0);
 return JSON.parse(Buffer.from(w.memory.buffer,w.oo_result(),n).toString("utf8"));
}
process.stdout.write(JSON.stringify(docs.map(read)));
"""
def digest(data):
    return sha256(data).hexdigest()
def encode(data):
    return base64.b64encode(data).decode()
def check(reply, expected):
    if set(reply)!={'kind','blocks','pages','stories','media'} or reply['kind']!=1 or reply['media']!=[]:
        raise ValueError(f"unexpected Word shape {reply!r}")
    if reply['blocks']!=[{'text':f'B{i}'} for i in range(len(expected))]:
        raise ValueError('section text/order mismatch')
    want = []
    selected = set()
    for i,page in enumerate(reply['pages']):
        if set(page)!={'start','header','footer'} or page['start']!=i:
            raise ValueError('section boundary mismatch')
        chosen=[]
        for kind in ('header','footer'):
            idx=page[kind]
            if idx is None:
                chosen.append(None)
                continue
            if type(idx) is not int or idx<0 or idx>=len(reply['stories']):
                raise ValueError('invalid index')
            story=reply['stories'][idx]
            if story['kind']!=kind or len(story['blocks'])!=1 or set(story['blocks'][0])!={'text'}:
                raise ValueError('story type or structure')
            chosen.append(story['blocks'][0]['text'])
            selected.add(idx)
        want.append(tuple(chosen))
    if selected!=set(range(len(reply['stories']))):
        raise ValueError('unreferenced story present')
    if want!=expected:
        raise ValueError(f'expected {expected!r}, got {want!r}')
    return want

def main():
    path = ROOT/'target/ooxml-release/site/engine.wasm'
    wasm=path.read_bytes()
    jobs=[(profile,name,synth(profile=='Strict',sections),expected)
          for profile in ('Strict','Transitional') for name,sections,expected in CASES]
    replies=json.loads(subprocess.check_output(['node','-e',NODE],cwd=OUT,env={'PATH':os.environ['PATH']},
        input=json.dumps([encode(wasm),[encode(x[2]) for x in jobs]]).encode(),timeout=60))
    rows=[]
    for (profile,name,doc,expected),reply in zip(jobs,replies,strict=True):
        row={'profile':profile,'case':name,'input_sha256':digest(doc),'expected':expected}
        try:
            row['actual']=check(reply,expected)
            row['pass']=True
        except (KeyError,IndexError,ValueError,TypeError) as e:
            row.update({'pass':False,'error':str(e),'response':reply})
        rows.append(row)
    same=path.read_bytes()==wasm
    passed=sum(row['pass'] for row in rows)
    out={'commonWasmSha256':digest(wasm),'unchanged':same,'passed':passed,'tested':len(rows),'cases':rows}
    (OUT/'result.json').write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n')
    print('synthetic Word section contrasts',passed,'/',len(rows),digest(wasm),'unchanged',same)
    if passed!=len(rows) or not same:
        print([(row['case'],row.get('error')) for row in rows if not row['pass']][:4])
        sys.exit(1)
if __name__=='__main__':
    main()
