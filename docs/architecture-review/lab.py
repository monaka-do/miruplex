"""Rebuild and measure a standalone synthetic Rust/WASM experiment. Requires cached roxmltree 0.20.0."""
from pathlib import Path
import hashlib, json, platform, subprocess, sys, tempfile, time

HERE=Path(__file__).resolve().parent
RUN=r"""
const fs=require('node:fs'),os=require('node:os');
const moduleOf=path=>new WebAssembly.Module(fs.readFileSync(path));
const instance=module=>new WebAssembly.Instance(module,{}).exports;
const mod=moduleOf(process.argv[1]),mutant=moduleOf(process.argv[2]);
const real=instance(mod),bad=instance(mutant);
const controls=real.controls();
const witness=[real.witness(),bad.witness()];
if(witness[0]!==0x04ff0000 || witness[1]!==0x01ff0000)throw Error('mutation is not isolated to source');
if(controls!==38)throw Error('control count');
let trapped=false;
try{bad.controls()}catch(e){if(!(e instanceof WebAssembly.RuntimeError))throw e;trapped=true;}
if(!trapped)throw Error('mutant was accepted');
const rows=[], cap=1048576;
let verified=0;
for(const form of [1,2,3])for(const n of [128,4096])for(const reps of [1,48]){
  const modes=form===3?[1,2,3,4]:[1,2,3];
  const engine=instance(mod);
  engine.init(form,n);
  const hashes=[],times={},sizes={},small={};
  const positions=Array.from({length:reps},(_,i)=>(i*97+n-1)%n);
  for(const m of modes){
    const v=engine.verify(m);if(v!==n)throw Error('missed positions');verified+=v;
    sizes[m]=engine.held(m,n);
    const expected=m===2?4*Math.ceil(n/64):m===3?12*n:0;
    if(sizes[m]!==expected)throw Error('unexpected size');
    const value=engine.trial(m,reps,cap);
    if(!value)throw Error('budget');
    hashes.push(value);
    const trial=engine.trial(m,reps,16384);
    if(trial!==(expected>16384?0:value))throw Error('small budget mismatch');
    small[m]=trial?'ok':'budget';
    times[m]=[];
  }
  if(new Set(hashes).size!==1)throw Error('different answer');
  const before=engine.memory.buffer.byteLength;
  for(let j=0;j<90;j++){
    for(let k=0;k<modes.length;k++){
      const m=modes[(k+j)%modes.length];
      const start=process.hrtime.bigint();
      const value=engine.trial(m,reps,cap);
      const elapsed=Number(process.hrtime.bigint()-start);
      if(value!==hashes[0])throw Error('stale result');
      if(j>=60)times[m].push(elapsed);
    }
  }
  for(const m of modes){
    const sorted=times[m].slice().sort((a,b)=>a-b);
    const count=[null,positions.reduce((t,v)=>t+v+1,0),n+positions.reduce((t,v)=>t+v%64+1,0),n,reps][m];
    rows.push({form,n,requests:reps,mode:m,extraBytes:sizes[m],at16KiB:small[m],
      wasmCapacityBefore:before,wasmCapacityAfter:engine.memory.buffer.byteLength,
      logicalSteps:count,resultHash:hashes[0],p50ns:sorted[14],p95ns:sorted[28],samplesNs:times[m]});
  }
}
process.stdout.write(JSON.stringify({node:process.version,v8:process.versions.v8,cpu:os.cpus()[0].model,
  controls,verified,witness,mutantRejected:trapped,measurementCap:cap,rows}));
"""
def sha(b):
    return hashlib.sha256(b).hexdigest()

def main():
    path=Path(sys.argv[1]) if len(sys.argv)==2 else Path('lab-result.json')
    if not __debug__ or len(sys.argv)>2:
        raise SystemExit('python3 -B lab.py [output.json]')
    start=time.monotonic()
    src=(HERE/'lab.rs').read_bytes()
    marker=b'source: if fill.is_some() { DIRECT } else { PARENT }'
    assert src.count(marker)==1
    bad=src.replace(marker,b'source: if fill.is_some() { DIRECT } else { PARENT - 3 }')
    with tempfile.TemporaryDirectory() as td:
        p=Path(td)
        (p/'Cargo.toml').write_text('''[package]
name="isolated"
version="0.1.0"
edition="2021"
[lib]
path="lab.rs"
crate-type=["cdylib"]
[dependencies]
roxmltree="=0.20.0"
[profile.release]
panic="abort"
''')
        binary=p/'target/wasm32-unknown-unknown/release/isolated.wasm'
        for source,label in [(src,'ok'),(bad,'mutant')]:
            (p/'lab.rs').write_bytes(source)
            subprocess.run(['cargo','build','--offline','--release','--target','wasm32-unknown-unknown',
                            '--target-dir',str(p/'target')],cwd=p,check=True)
            (p/(label+'.wasm')).write_bytes(binary.read_bytes())
        good=(p/'ok.wasm').read_bytes()
        altered=(p/'mutant.wasm').read_bytes()
        assert good!=altered
        result=json.loads(subprocess.check_output(['node','-e',RUN,str(p/'ok.wasm'),str(p/'mutant.wasm')]))
        result.update(rust=subprocess.check_output(['rustc','--version'],text=True).strip(),platform=platform.system(),
            rustInputSha=sha(src),runnerSha=sha(Path(__file__).read_bytes()),lockSha=sha((p/'Cargo.lock').read_bytes()),
            wasmSha=sha(good),mutantSha=sha(altered),elapsedSeconds=round(time.monotonic()-start,3))
    assert len(result['rows'])==40 and result['verified']==84480
    path.write_text(json.dumps(result,indent=2,ensure_ascii=False)+'\n')
    print('PASS',result['controls'],'controls',result['verified'],'position checks, mutant rejected')
if __name__=='__main__':main()
