import {test} from "node:test";
import assert from "node:assert/strict";
import {readFile} from "node:fs/promises";
import {Ledger, limits, checkModule, sum} from "../dist/budget.js";
import {settle} from "../dist/view.js";

test("CT-25 rejected overlap preserves the old owner and balance",()=>{
  const l=new Ledger(100);
  const j=l.reserve("job",60);
  l.charge(j,60,10);
  const shown=l.commit(j,60), before=l.snapshot();
  assert.throws(()=>l.reserve("job",50),/BudgetExceeded/);
  assert.equal(l.release(j),false);
  assert.deepEqual(l.snapshot(),before);
  const next=l.reserve("job",40);
  l.charge(next,40);
  assert.equal(l.snapshot().free,0);
  assert.equal(l.release(shown),true);
  assert.equal(l.release(shown),false);
  assert.equal(l.snapshot().total,40);
});

test("CT-28 capacity is included once and hard bound enforced",async()=>{
  const l=new Ledger();
  const owner=l.reserve("worker",limits.wasm);
  const binary=await readFile(new URL("../dist/miruplex.wasm",import.meta.url));
  checkModule(binary.buffer.slice(binary.byteOffset,binary.byteOffset+binary.length));
  const {instance}=await WebAssembly.instantiate(binary);
  const {memory}=instance.exports;
  for (const pages of [0,1,5]) {
    memory.grow(pages);
    l.charge(owner,memory.buffer.byteLength);
    const s=l.snapshot();
    assert.equal(s.wasm+s.reserved,limits.wasm);
    assert.equal(s.free,limits.engine-limits.wasm);
  }
  const api=instance.exports;
  assert.ok(api.input_buffer(8*1024**2));
  l.charge(owner,memory.buffer.byteLength);
  const allocated=l.snapshot();
  api.open_deck(); // invalid package drops the input allocation
  l.charge(owner,memory.buffer.byteLength);
  assert.equal(l.snapshot().free,allocated.free);
  assert.ok(l.snapshot().wasm>=allocated.wasm);
  assert.throws(()=>memory.grow(limits.wasm/65536+1-memory.buffer.byteLength/65536),RangeError);
  for (const max of [[0x80,0x20],[]]) {
    const bad=Uint8Array.from([0,97,115,109,1,0,0,0,5,3+max.length,1,+!!max.length,1,...max]);
    assert.throws(()=>checkModule(bad.buffer),/BudgetExceeded/);
  }
});

test("Image overlap, arithmetic and stale release fail closed",()=>{
  const l=new Ledger(), a=l.reserve("job",limits.job);
  l.charge(a,limits.image,limits.image);
  const shown=l.commit(a,limits.image);
  const b=l.reserve("job",12);
  const before=l.snapshot();
  assert.throws(()=>l.charge(b,1,1),/BudgetExceeded/);
  assert.throws(()=>l.charge(b,13),/BudgetExceeded/);
  assert.throws(()=>l.charge(a,0),/InvalidOwner/);
  for (const n of [-1,1.5,Infinity,NaN,Number.MAX_SAFE_INTEGER]) assert.throws(()=>sum(1,n));
  assert.deepEqual(l.snapshot(),before);
  l.release(shown);
  l.release(b);
  assert.equal(l.snapshot().total,0);
});

test("CT-43 a rejected decode does not end the remaining leases",async()=>{
  let release, done=false;
  const gate=new Promise(resolve=>{release=resolve});
  const result=settle([Promise.reject(Error()),gate]).finally(()=>{done=true});
  await new Promise(resolve=>setImmediate(resolve));
  assert.equal(done,false);
  release();
  await assert.rejects(result,/InvalidImage/);
});

import {planImages} from "../dist/images.js";

test("Image stages preserve aspect ratio, cap at source, fall back and reject unsafe peaks",()=>{
  const image={width:3840,height:2160,need:800,bytes:1000};
  const room=64*1024**2;
  const normal=planImages([image],room);
  assert.equal(normal.plans[0].w,1024);
  assert.equal(normal.plans[0].h,576);
  const limited=planImages([image],normal.peak-1);
  assert.equal(limited.reduced,true);
  assert.equal(limited.plans[0].w,512);
  assert.equal(planImages([{...image,need:4500}],room).plans[0].w,3840);
  assert.throws(()=>planImages([image],30*1024**2),/BudgetExceeded/);
});

test("Fast encoding spends only spare workspace and keeps the original quality",()=>{
  const image={width:640,height:360,bytes:54000,need:228};
  const list=Array(12).fill(image);
  const fast=planImages(list,64*1024**2);
  assert.ok(fast.plans.every(p=>p.sync && p.w===256 && p.h===144));
  const slow=planImages(list,fast.peak-1);
  assert.equal(slow.reduced,false);
  assert.ok(slow.plans.every(p=>!p.sync && p.w===256 && p.h===144));
  assert.equal(fast.peak-slow.peak,12*fast.plans[0].encoded);
  assert.ok(!planImages([{...image,need:510}],64*1024**2).plans[0].sync);
  assert.ok(!planImages([{...image,need:640}],64*1024**2).plans[0].sync);
});

import {smallPng,prepare} from "../dist/images.js";

test("PNG bytes and exact budget for all padding lengths, native and fallback",async()=>{
  const canvas={toDataURL:()=>url};
  let url;
  const native=Uint8Array.fromBase64;
  const decode=s=>new Uint8Array(Buffer.from(s,"base64"));
  try {
    for (const decoder of [undefined,native??decode]) {
      let calls=0;
      Uint8Array.fromBase64=decoder && (s=>{calls++;return decoder(s)});
      for (const n of [65536,65537,65538]) {
        const bytes=Buffer.from(Array.from({length:n},(_,i)=>i%256));
        url="data:image/png;base64,"+bytes.toString("base64");
        const before=calls;
        assert.throws(()=>smallPng(canvas,n-1),/BudgetExceeded/);
        assert.equal(calls,before);
        const blob=smallPng(canvas,n);
        assert.equal(blob.type,"image/png");
        assert.deepEqual(Buffer.from(await blob.arrayBuffer()),bytes);
      }
      assert.equal(calls,decoder?3:0);
    }
    for (url of ["data:,","data:image/png;base64,","data:image/png;base64,AA"])
      assert.throws(()=>smallPng(canvas,10),/InvalidImage/);
  } finally {
    if (native) Uint8Array.fromBase64=native;
    else delete Uint8Array.fromBase64;
  }
});

test("Cancellation during bitmap decode skips canvas and releases the bitmap",async()=>{
  let finish,closed=0,active=true;
  globalThis.createImageBitmap=()=>new Promise(r=>{finish=r});
  try {
    const job=prepare(new ArrayBuffer(1),"image/jpeg",{resize:true,w:128,h:72,sync:true},()=>active);
    active=false;
    finish({close(){closed++}});
    assert.equal(await job,null);
    assert.equal(closed,1);
  } finally { delete globalThis.createImageBitmap; }
});
