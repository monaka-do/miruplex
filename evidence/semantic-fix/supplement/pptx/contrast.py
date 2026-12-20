"""P05, P10, P41 supplemental synthetic tests. No original documents or repository writes.
Run python3 -B contrast.py [repository-root]. A local result.json is always unscored.
Both profiles switch the selected namespaces only, not full XSD conformance.
"""
import hashlib
from io import BytesIO
from zipfile import ZipFile,ZIP_DEFLATED,ZipInfo
import json
from pathlib import Path
import subprocess
import sys
import traceback

sys.dont_write_bytecode = True
ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else '/workspace/ooxml-docs').resolve()
HERE = Path(__file__).resolve().parent
WASM = ROOT/'target/ooxml-release/site/engine.wasm'
SHA = 'be1deff4c58cc033591e5cc21d7959ca376945ab0b4b6653d17cd6dd561d4032'
sys.path.insert(0, str(ROOT/'tests/ooxml'))
from fixtures import package, links

# Exact expected vertices in EMUs, independent of the transform implementation.
LAYOUT = [[200000,300000],[1000000,300000],[1000000,800000],[200000,800000]]
DIRECT = [[700000,620000],[1600000,620000],[1600000,1380000],[700000,1380000]]
XFRM = '<a:xfrm><a:off x="700000" y="620000"/><a:ext cx="900000" cy="760000"/></a:xfrm>'

def cmap(slot):
    return ('bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="'+slot+'" '
            'accent2="accent2" accent3="accent3" accent4="accent4" accent5="accent5" '
            'accent6="accent6" hlink="hlink" folHlink="folHlink"')

def override(slot):
    return '<clrMapOvr><a:overrideClrMapping '+cmap(slot)+'/></clrMapOvr>'

# P05 geometry is resolved from idx 7; the first layout shape (idx 9) is unrelated.
# P10 master maps accent1 to accent1 (identity) or accent4. Slide overrides it with accent3.
# P41 layout maps accent1 to accent2. Explicit masterClrMapping cancels that map.
CASES = {
    ('P05','accent1'): ('', XFRM, (LAYOUT,'993399'), (DIRECT,'993399')),
    ('P10','accent1'): ('', override('accent3'), (LAYOUT,'993399'), (LAYOUT,'44AA66')),
    ('P41','accent1'): (override('accent2'), '<clrMapOvr><a:masterClrMapping/></clrMapOvr>',
            (LAYOUT,'3366CC'), (LAYOUT,'993399')),
    ('P10','accent4'): ('', override('accent3'), (LAYOUT,'CB452D'), (LAYOUT,'44AA66')),
    ('P41','accent4'): (override('accent2'), '<clrMapOvr><a:masterClrMapping/></clrMapOvr>',
            (LAYOUT,'3366CC'), (LAYOUT,'CB452D')),
}

def shape(ident, idx, pos=''):
    return (f'<sp><nvSpPr><cNvPr id="{ident}" name="Box"/><cNvSpPr/><nvPr><ph idx="{idx}"/>'
            f'</nvPr></nvSpPr><spPr>{pos}<a:prstGeom prst="rect"><a:avLst/></a:prstGeom>'
            '<a:solidFill><a:schemeClr val="accent1"/></a:solidFill></spPr></sp>')

def deck(profile, layout_map, direct, master_slot):
    strict = profile == 'Strict'
    def ns(domain):
        return ('http://purl.oclc.org/ooxml/'+domain+'/' if strict else
                'http://schemas.openxmlformats.org/'+domain+'/2006/')
    r = ns('officeDocument') + 'relationships'
    a = ns('drawingml') + 'main'
    decl = f'xmlns="{ns("presentationml")}main" xmlns:a="{a}" xmlns:r="{r}"'
    def rel(k, kind, leaf):
        return links((k,kind,leaf),namespace=r)
    def tree(content):
        return ('<cSld><spTree><nvGrpSpPr><cNvPr id="1" name=""/><cNvGrpSpPr/><nvPr/>'
                '</nvGrpSpPr><grpSpPr/>'+content+'</spTree></cSld>')
    wrong = shape(2,9,'<a:xfrm><a:off x="100000" y="0"/><a:ext cx="420000" cy="440000"/></a:xfrm>')
    right = shape(3,7,'<a:xfrm><a:off x="200000" y="300000"/><a:ext cx="800000" cy="500000"/></a:xfrm>')
    slide = tree(shape(2,7,direct if direct==XFRM else '')) + ('' if direct==XFRM else direct)
    main = 'ppt/presentation.xml'
    return package(main, {
        main: ('presentationml.presentation.main', f'<presentation {decl}><sldIdLst>'
               '<sldId id="256" r:id="pick"/></sldIdLst><sldSz cx="3810000" cy="2857500"/>'
               '<notesSz cx="2857500" cy="3810000"/></presentation>'),
        'ppt/s.xml': ('presentationml.slide',f'<sld {decl}>{slide}</sld>'),
        'ppt/l.xml': ('presentationml.slideLayout',
                      f'<sldLayout {decl}>{tree(wrong+right)}{layout_map}</sldLayout>'),
        'ppt/m.xml': ('presentationml.slideMaster',
                      f'<sldMaster {decl}>{tree("")}<clrMap {cmap(master_slot)}/></sldMaster>'),
        'ppt/t.xml': ('theme',f'<theme xmlns="{a}" name="synthetic"><themeElements><clrScheme name="sample">'
                      '<accent1><srgbClr val="993399"/></accent1><accent2><srgbClr val="3366CC"/></accent2>'
                      '<accent3><srgbClr val="44AA66"/></accent3><accent4><srgbClr val="CB452D"/></accent4></clrScheme></themeElements></theme>')
    },{main:rel('pick','slide','s.xml'),'ppt/s.xml':rel('l','slideLayout','l.xml'),
       'ppt/l.xml':rel('m','slideMaster','m.xml'),'ppt/m.xml':rel('t','theme','t.xml')},namespace=r)

def remove_override(blob,direct):
    # Remove exactly the conflicting slide node from the actual generated OPC package.
    out = BytesIO()
    with ZipFile(BytesIO(blob)) as src, ZipFile(out,'w') as dst:
        for name in src.namelist():
            data = src.read(name)
            if name=='ppt/s.xml':
                if data.count(direct.encode())!=1:
                    raise ValueError('not a unique override')
                data=data.replace(direct.encode(),b'',1)
            dst.writestr(ZipInfo(name),data,compress_type=ZIP_DEFLATED)
    return out.getvalue()

JS = """
const fs=require('node:fs'), crypto=require('node:crypto');
const engine=fs.readFileSync(process.argv[1]);
if (crypto.createHash('sha256').update(engine).digest('hex')!==process.argv[2]) throw Error('WASM changed');
const w=new WebAssembly.Instance(new WebAssembly.Module(engine)).exports;
const b=fs.readFileSync(0),ptr=w.oo_input(b.length);
if(!ptr) throw Error('input allocation');
new Uint8Array(w.memory.buffer,ptr,b.length).set(b);
const n=w.oo_read(3,0,0);
if(!n) throw Error('missing response');
process.stdout.write(Buffer.from(w.memory.buffer,w.oo_result(),n));
"""

def sha(data):
    return hashlib.sha256(data).hexdigest()

def main():
    report = dict(scope='supplemental only, not scored', wasm=sha(WASM.read_bytes()),
                  script=sha(Path(__file__).read_bytes()), cases=[], passed=False)
    try:
        if report['wasm'] != SHA:
            raise ValueError('wrong WASM version')
        for profile in ('Strict','Transitional'):
            for (rule,slot),(layout,direct,base,override_value) in CASES.items():
                inherited = deck(profile,layout,'',slot)
                conflicting = deck(profile,layout,direct,slot)
                restored = remove_override(conflicting,direct)
                for phase,blob,(points,color) in [
                    ('inherited',inherited,base),('conflict',conflicting,override_value),
                    ('restored',restored,base)]:
                    expected = dict(kind=3,size=[3810000,2857500],
                                    items=[dict(type='rect',color=color,points=points)])
                    row=dict(profile=profile,rule=rule,master_accent1=slot,phase=phase,source=sha(blob),expected=expected,ok=False)
                    report['cases'].append(row)
                    if phase=='restored':
                        previous, conflict = report['cases'][-3:-1]
                        if previous['source']!=row['source'] or conflict['source']==row['source']:
                            raise ValueError('override not isolated or not removed')
                    result = subprocess.run(['node','-e',JS,str(WASM),SHA],input=blob,
                                            stdout=subprocess.PIPE,check=True,timeout=20)
                    row['actual']=json.loads(result.stdout)
                    if row['actual']!=expected:
                        raise AssertionError(row)
                    row['ok']=True
        # Changing only the master's accent1 target must affect precisely the expected phases.
        for profile in ('Strict','Transitional'):
            for rule,affected in [('P10',{'inherited','restored'}), ('P41',{'conflict'})]:
                for phase in ('inherited','conflict','restored'):
                    pair=[r for r in report['cases'] if (r['profile'],r['rule'],r['phase'])==(profile,rule,phase)]
                    if len(pair)!=2 or (pair[0]['actual']!=pair[1]['actual'])!=(phase in affected):
                        raise AssertionError((profile,rule,phase,'master dependency'))
        if len(report['cases'])!=30 or sha(WASM.read_bytes())!=SHA:
            raise ValueError('incomplete matrix or WASM changed')
        report['passed']=True
        print('PASS P05 P10 P41 / Strict + Transitional, 30/30, supplemental only')
    except Exception:
        report['failure']=traceback.format_exc()
        raise
    finally:
        (HERE/'result.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')

if __name__=='__main__':
    main()
