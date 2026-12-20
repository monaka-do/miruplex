"""Observe only the repository's named synthetic packages with the last reviewed WASM."""
from pathlib import Path
from zipfile import ZipFile
from hashlib import sha256
from base64 import b64encode
import json, subprocess, io, sys
root=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(root/'tools/rebuild'))
from verify import components, pack, fixtures, ensure
ev=root/'evidence'
wasm=root/'target/rebuild-next/site/wasm.wasm'
digest=sha256(wasm.read_bytes()).hexdigest()
ensure(digest=='089a9e11452302960b00f0999baaf670361cbb53060bf1c4ba7f529fd5e72846','Unexpected build')
inputs={}
with ZipFile(ev/'office-fix/fixtures.zip') as z:
    for ext in ['docx','xlsx','pptx']:
        for name in ['sample','variant']:
            path=f'{name}.{ext}'
            inputs['quarter/'+path]=z.read(path)
for name in ('plan.docx','tracker.xlsx','meeting.pptx'):
    inputs['examples/'+name]=(ev/'iso-refresh/examples'/name).read_bytes()
inputs['CT-176/title.pptx']=(ev/'ppt-compat/title.pptx').read_bytes()
for key in ['Strict/w/implicit','Strict/s/implicit','Strict/p/inherit']:
    inputs['control/'+key]=pack(components(key,fixtures()[key]['parts']))
js="""
const fs=require('node:fs'), mod=new WebAssembly.Module(fs.readFileSync(process.argv[1]))
const result=JSON.parse(fs.readFileSync(0,'utf8')).map(s=>{
 const e=new WebAssembly.Instance(mod,{}).exports,b=Buffer.from(s,'base64')
 const ptr=e.mp_input(b.length)
 if(!ptr) throw Error('rejected at ABI')
 new Uint8Array(e.memory.buffer,ptr,b.length).set(b)
 const n=e.mp_render(),p=e.mp_output()
 if(!n||!p) throw Error('empty result')
 const v=new TextDecoder('utf8',{fatal:true}).decode(new Uint8Array(e.memory.buffer,p,n))
 if(v.startsWith('<svg '))return 'svg'
 const record=JSON.parse(v)
 const failures=Object.entries(record).filter(([k,v])=>k!='diagnostic' && v!='ok')
 if(failures.length!==1)throw Error('ambiguous diagnostic')
 return failures[0].join('/')
})
process.stdout.write(JSON.stringify(result))
"""
data=json.dumps([b64encode(b).decode() for b in inputs.values()])
out=json.loads(subprocess.run(['node','-e',js,str(wasm)],input=data,capture_output=True,text=True,check=True,timeout=20).stdout)
report=[]
for (name,b),status in zip(inputs.items(),out,strict=True):
    with ZipFile(io.BytesIO(b)) as z:
        entries=len(z.infolist())
        size=sum(i.file_size for i in z.infolist())
    if name.startswith('control/'):
        ensure(status=='svg',name)
    report.append(dict(name=name,sha256=sha256(b).hexdigest(),entries=entries,expanded=size,bytes=len(b),result=status))
print(json.dumps(dict(wasm=digest,observations=report),indent=2))
