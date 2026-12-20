"""R0 independent expectations for early packages, refusals and separate routing arithmetic."""
from pathlib import Path
import sys, json, hashlib, subprocess
from lxml import etree as et
from zipfile import ZipFile
from io import BytesIO
import posixpath
base=Path(__file__).resolve().parent
root=base.parents[1]
sys.path.insert(0,str(root/'tools/rebuild'))
from release_baseline import (CASES, SOURCES, early_controls, early, fixtures, ensure, pack,
                              components, check_xsd, reject, verified_log, module_identity, wasm_identity, WASM)
sys.path.insert(0,str(root/'docs/rebuild'))
import contracts
xsd=Path(sys.argv[1])
check_xsd(xsd)
expected={
'w':[['row1/cell1','L',[0,0,1000/15,32]],['row1/cell2','R',[1000/15,0,1000/15,32]]],
's':[['Sheet1/D7','0',[240,144,80,24]],['Sheet1/A8','9',[0,168,80,24]]],
'p':[['slide1/shape2','TITLE',[96,48,384,96]]]}
required={
'w':{'word/document.xml':'wml'},
's':{'xl/workbook.xml':'sml','xl/worksheets/sheet1.xml':'sml'},
'p':{'ppt/presentation.xml':'pml','ppt/slides/slide1.xml':'pml','ppt/slideMasters/slideMaster1.xml':'pml'}}
earlydata=early_controls()
ensure(earlydata==json.loads((base/'early.json').read_text()),'early pin')
verified_log((base/'proof.log').read_text())
reject(verified_log,(base/'proof.log').read_text().replace('H1 OK Strict',''))
reject(module_identity,root/'tools/verify.py')
reject(wasm_identity,WASM.read_bytes()+b'!')
def sha(data): return hashlib.sha256(data).hexdigest()
def graph(files):
    edges={}
    for path,data in files.items():
        if not path.endswith('.rels'):continue
        owner=path.replace('_rels/','')[:-5]
        pairs={}
        for elem in et.fromstring(data):
            key=elem.get('Id')
            target=posixpath.normpath(posixpath.join(posixpath.dirname(owner),elem.get('Target')))
            ensure(key not in pairs and target in files and not elem.get('TargetMode'),path)
            pairs[key]=[elem.get('Type'),target]
        ensure(owner=='' or owner in files,owner)
        edges[owner]=pairs
    seen={''}
    for _ in files:
        seen.update(dest for name in list(seen) for _,dest in edges.get(name,{}).values())
    ensure(seen-{''}=={k for k in files if not k.endswith('.rels') and k!='[Content_Types].xml'},'closure')
    return edges
controls={}
for profile in ('Strict','Transitional'):
    folder=xsd/('OfficeOpenXML-XMLSchema-'+profile)
    schemas={n+'ml':v for n,v in contracts.schemas(folder.resolve()).items()}
    schemas['dml-main']=et.XMLSchema(et.parse(str(folder/'dml-main.xsd')))
    for kind,case in CASES.items():
        key=profile+'/'+kind+'/'+case
        compact=components(key,fixtures()[key]['parts'])
        for name,files in [(key,compact)]+([('early/'+SOURCES[kind],early(kind))] if profile=='Transitional' else []):
            raw=pack(files)
            with ZipFile(BytesIO(raw)) as z:
                files={k:z.read(k) for k in z.namelist()}
            roots=dict(required[kind])
            if kind=='p':
                for k in files:
                    if k.startswith('ppt/slideLayouts/slideLayout'): roots[k]='pml'
                    if k=='ppt/theme/theme1.xml': roots[k]='dml-main'
            for part,role in roots.items():
                schemas[role].assertValid(et.fromstring(files[part]))
            controls[name]=dict(profile=profile,sha256=sha(raw),expected='strict',roots=roots,
                relationships=graph(files),display=expected[kind],retained={k:sha(v) for k,v in files.items()})
def model(strict,rule,enabled,post):
    if strict=='ok':return 'A'
    if strict=='pending':return 'U'
    if strict=='partial':return 'P'
    return 'B' if strict=='trial' and rule=='fixture-only' and enabled and post else 'X'
op=[]
for profile in ('Strict','Transitional'):
    for status,rule,on,post,answer in [('ok','',False,True,'A'),('trial','fixture-only',True,True,'B'),
          ('trial','fixture-only',False,True,'X'),('trial','unknown',True,True,'X'),
          ('trial','fixture-only',True,False,'X'),('partial','',False,True,'P'),('pending','',False,True,'U')]+[
          (bad,'fixture-only',True,True,'X') for bad in ('limit','forbidden','malformed','broken-late-reference','ambiguous','timeout')]:
        ensure(model(status,rule,on,post)==answer,status)
        op.append([profile,status,rule,on,post,answer])
def arithmetic():
    load=json.loads(subprocess.check_output([sys.executable,'-B',str(root/'evidence/load-plan/check.py')],cwd=root))
    vis=json.loads((root/'evidence/render-plan/examples.json').read_text())['examples']
    for v in vis:
        n,d,s,a,q=[v[key] for key in ['N','D','S','V','Q']]
        ensure(0<=max(s+a-d,0)<=q<=min(s,a)<=max(s,a)<=d<=n,'counts')
        ensure(v['E']==(d/n if n else None) and v['F']==(q/d if d else None),'rate')
        ensure(v['status']==('停止' if v['unknown'] or v['block'] else '算出不可' if not n else '差を審査' if q<d else '対照内一致'),'stop')
    ensure(len(vis)==11 and len(load['rows'])==14 and load['regressed']==['甲'],'examples')
    return dict(load=14,render=11,route_regression=load['regressed'])
if __name__=='__main__':
    print(json.dumps(dict(controls=controls,routes=op,arithmetic=arithmetic()),indent=2))
