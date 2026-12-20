// Replay the release WASM without any script from either presentation.
import { readFileSync as read } from 'node:fs';
import { createHash } from 'node:crypto';
import assert from 'node:assert/strict';
const digest=b=>createHash('sha256').update(b).digest('hex');
const engine=read('target/ooxml-release/site/engine.wasm');
const facts={wasm:digest(engine),files:{}};
const scenes=[];
for(const f of ['target/sample-tabs/reference/pptx.pptx','target/office-fix/unsigned.pptx']){
  const w=(await WebAssembly.instantiate(engine,{})).instance.exports;
  const buf=read(f);
  const start=w.oo_input(buf.length);
  new Uint8Array(w.memory.buffer,start,buf.length).set(buf);
  const size=w.oo_read(3,1,0);
  const raw=Buffer.from(w.memory.buffer,w.oo_result(),size);
  facts.files[f]={input:digest(buf),output:digest(raw)};
  const result=JSON.parse(raw);
  assert.deepEqual(result.items.find(v=>v.plot).plot.names,['予算','実績']);
  scenes.push(result);
}
assert.deepEqual(...scenes);
console.log(JSON.stringify({...facts,identical:true},null,2));
