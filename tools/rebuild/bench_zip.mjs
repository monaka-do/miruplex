// One-shot strict reads. High-water mark of linear memory, not host RSS.
import fs from 'node:fs';
import assert from 'node:assert/strict';
import readline from 'node:readline';

const engine = await WebAssembly.compile(fs.readFileSync(process.argv[2]));
const decode = new TextDecoder('utf-8',{fatal:true});
const inputs = readline.createInterface({input:process.stdin});
for await (const line of inputs) {
    const {file, expected, repeats} = JSON.parse(line);
    const bytes=fs.readFileSync(file);
    const times=[],pages=[];
    let traps=0;
    for(let i=0; i<=repeats; i++) {
        const {exports:w}=new WebAssembly.Instance(engine);
        const start=performance.now();
        try {
            const p=w.mp_section_input(bytes.length);
            assert(p>0);
            new Uint8Array(w.memory.buffer,p,bytes.length).set(bytes);
            const n=w.mp_section(1);
            const elapsed=performance.now()-start;
            const value=JSON.parse(decode.decode(new Uint8Array(w.memory.buffer,w.mp_output(),n)));
            if(expected==='strict') {
                assert.equal(w.mp_loaded(),1);
                assert(!value.drawing);
            } else {
                assert.equal(w.mp_loaded(),0);
                assert.equal(value.package,expected);
            }
            if(i) times.push(+elapsed.toFixed(4));
        } catch(e) {
            if(!(e instanceof WebAssembly.RuntimeError)) throw e;
            traps++;
        }
        pages.push(w.memory.buffer.byteLength/65536);
    }
    console.log(JSON.stringify({times,pages,traps}));
}
