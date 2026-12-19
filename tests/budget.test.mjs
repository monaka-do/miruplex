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

import {imageScale,imageViewport,planImages,resolutionChanged} from "../dist/images.js";

test("CT-152 image planning reads the viewport once only for nonempty batches",()=>{
  const box={width:800,height:600,dpr:2};
  let reads=0;
  const read=()=>{reads++;return box};
  assert.equal(imageViewport(0,read),undefined);
  assert.equal(reads,0);
  assert.equal(imageViewport(12,read),box);
  assert.equal(reads,1);
});

test("CT-151 viewport fit uses both dimensions, DPR and source-capped demand",()=>{
  const bounds={width:1600,height:900};
  const normal={width:720,height:576,dpr:1};
  const expanded={width:1440,height:795,dpr:1};
  const scale=imageScale(normal,bounds);
  assert.equal(scale,720/1600);
  assert.equal(imageScale(expanded,bounds),795/900);
  const previous={bounds,scale,images:[{source:2048,edge:1600}]};
  assert.equal(resolutionChanged(previous,{...normal,width:1024}),false);
  assert.equal(resolutionChanged(previous,{...normal,dpr:2}),true);
  assert.equal(resolutionChanged(previous,expanded),true);
  assert.equal(resolutionChanged({...previous,scale:imageScale(expanded,bounds)},normal),true);
  assert.equal(resolutionChanged({...previous,images:[{source:800,edge:1600}]},expanded),false);
  assert.equal(resolutionChanged({...previous,images:[]},expanded),false);
  assert.throws(()=>planImages([{width:32,height:32,bytes:32,need:Infinity}],65536),/InvalidSVG/);
});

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

import {matchesRequest} from "../dist/engine.js";

test("応答照合は同じ要求番号でも対象の全座標が一致する場合に限る",()=>{
  // Synthetic addressing fixture only. No spreadsheet reader is registered.
  const target={kind:"range",sheet:3,rowStart:5,rowEnd:17,colStart:1,colEnd:8};
  const reply={...target,requestId:7,expanded:512};
  assert.ok(matchesRequest(target,7,reply));
  assert.ok(!matchesRequest(target,8,reply));
  for (const key of Object.keys(target)) {
    const { [key]:value, ...missing }=reply;
    assert.ok(!matchesRequest(target,7,missing),key);
    assert.ok(!matchesRequest(target,7,{...reply,[key]:value+1}),key);
  }
});

test("形式の確定後に対象を選択し、不正な対象と別スライドの応答を拒否",async t=>{
  const {engine}=await import("../dist/engine.js");
  const {ledger,MiB}=await import("../dist/budget.js");
  const before=ledger.snapshot().owners;
  const source={file:{}};
  const old=globalThis.Worker;
  const events=[];
  t.after(async()=>{
    await engine.close(source);
    if(old===undefined)delete globalThis.Worker;
    else globalThis.Worker=old;
  });
  globalThis.Worker=class {
    constructor(){queueMicrotask(()=>this.onmessage({data:{kind:"ready",result:42,capacity:MiB}}))}
    postMessage(data){
      events.push(data.kind);
      if(data.kind==="open"){
        this.onmessage({data:{kind:"open",capacity:MiB,
          info:{kind:"presentation",expanded:12,count:2,width:40,height:30}}});
      }else if(data.kind==="slide"){
        this.onmessage({data:{kind:"slide",requestId:data.requestId,
          index:1,expanded:0,capacity:MiB}});
      }else this.onmessage({data:{kind:"stopped"}});
    }
    terminate(){events.push("terminated")}
  };
  const run=target=>engine.run(source,()=>true,()=>{},info=>{
    events.push("select");
    assert.equal(info.count,2);
    return target;
  },3,()=>assert.fail("wrong slide published"));
  await assert.rejects(run({kind:"range",sheet:0}),/UnsupportedDocument/);
  await assert.rejects(run({kind:"slide",index:2}),/InvalidSlideIndex/);
  assert.equal(source.expanded,12);
  await assert.rejects(run({kind:"slide",index:0}),/EngineStopped/);
  assert.equal(source.expanded,512*MiB);
  assert.deepEqual(events,["open","select","select","select","slide","terminated"]);
  assert.equal(ledger.snapshot().owners,before);
});

import {wrapWords,tabFields,verticalPosition} from "../dist/linebreak.js";

const fixedMetrics={
  text:run=>run,
  width:(_,start,length)=>length,
  em:()=>8,
  spacing:()=>0
};
const graphemes=new Intl.Segmenter("ja",{granularity:"grapheme"});

test("CT-114 書式境界をまたぐ単語を再計測せず次行に送る",()=>{
  const rows=[];
  let queries=0;
  wrapWords(["go ","W","ord"],5,5,graphemes,{
    ...fixedMetrics,width:(_,start,length)=>{queries++;return length}
  },(parts,wrapped)=>rows.push([parts.map(p=>p.value),wrapped]));
  assert.deepEqual(rows,[[["go "],true],[["W","ord"],false]]);
  assert.equal(queries,7+3); // One per grapheme and one per emitted fragment.
});

test("CT-117 和欧混植で行頭禁則を保ち、連続する空白は詰めない",()=>{
  const rows=[];
  wrapWords(["日 "," A。B"],3,3,graphemes,fixedMetrics,parts=>{
    assert.ok(parts.every(p=>p.tighten===0));
    rows.push(parts.map(p=>p.value).join(""));
  });
  assert.deepEqual(rows,["日  ","A。B"]);
  rows.length=0;
  wrapWords(["日AB。C"],3,3,graphemes,fixedMetrics,parts=>rows.push(parts[0].value));
  assert.deepEqual(rows,["日AB。","C"]);
});

test("タブの右揃えに後続の書式を含め、縦書きの方向を反映する",()=>{
  const fields=tabFields(["a\tbc","d"],[[10,1]],10,fixedMetrics);
  assert.equal(fields[1].before,6);
  assert.equal(tabFields(["a\tbc","d"],[[10,1]],9,fixedMetrics),undefined);
  assert.deepEqual(verticalPosition({vertical:3,width:100,flowY:50},10,3,8,5),{x:21,y:45});
});
