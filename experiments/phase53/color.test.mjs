import {test} from "node:test";
import assert from "node:assert/strict";
import {capacity,createConverter,scalar} from "./color.mjs";
test("all 256^3 JPEG triples match the fixed point reference",()=>{
  const run=createConverter(65536);
  const src=new Uint8Array(capacity*3),a=new Uint8Array(capacity*4),b=a.slice();
  for(let base=0;base<2**24;base+=capacity){
    for(let i=0;i<capacity;i++){
      const x=base+i;
      src[3*i]=x;src[3*i+1]=x>>8;src[3*i+2]=x>>16;
    }
    scalar(src,a);run(src,b);assert.deepEqual(a,b);
  }
});
test("tails, cancellation, ownership, budget",()=>{
  assert.throws(()=>createConverter(65535),/BudgetExceeded/);
  const run=createConverter(65536);
  for(const n of [0,1,2,3,4,8191,8192,8193,16387]){
    const src=new Uint8Array(n*3).fill(127),out=new Uint8Array(n*4),ref=out.slice();
    scalar(src,ref);assert.ok(run(src,out));assert.deepEqual(ref,out);
  }
  const out=new Uint8Array(8193*4);
  let calls=0;
  assert.equal(run(new Uint8Array(8193*3),out,()=>++calls===1),false);
  assert.equal(out.at(-1),0);
  assert.throws(()=>run(out.subarray(0,8193*3),out),/InvalidImage/);
  assert.throws(()=>run(new Uint8Array(5),out),/InvalidImage/);
});
