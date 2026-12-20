"""PYTHONPATH=tests/ooxml python3 evidence/release-next/hidden.py path/to/engine.wasm"""
from fixtures import excel, slides
import sys,subprocess,json,hashlib
from pathlib import Path
wasm=Path(sys.argv[1])
result={'wasm':hashlib.sha256(wasm.read_bytes()).hexdigest(),'observations':{}}
for strict in [False, True]:
 for key in ['hidden','veryHidden','row','column','slide']:
    is_slide=key=='slide'
    data=slides(strict=strict,hidden=True) if is_slide else excel(strict=strict,hidden=key)
    out=subprocess.check_output(['node','-e',"""
 const fs=require('fs'), b=fs.readFileSync(0);
 const w=new WebAssembly.Instance(new WebAssembly.Module(fs.readFileSync(process.argv[1]))).exports;
 const p=w.oo_input(b.length); new Uint8Array(w.memory.buffer,p,b.length).set(b);
 const n=w.oo_read(+process.argv[2],0,process.argv[2]==='3'?0:6);
 const text=new TextDecoder().decode(new Uint8Array(w.memory.buffer,w.oo_result(),n));
 const x=JSON.parse(text);
 console.log(JSON.stringify(x.error || (x.items?.length || text.includes('PRIVATE_SENTINEL')?'exposed':'other')))
 """,str(wasm),'3' if is_slide else '2'],input=data if is_slide else b'A1:H20'+data)
    result['observations'][('strict' if strict else 'transitional')+'-'+key]=json.loads(out)
print(json.dumps(result,indent=2))
