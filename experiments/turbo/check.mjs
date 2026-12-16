import {test} from "node:test";
import assert from "node:assert/strict";
import {createRequire} from "node:module";
import {readFileSync} from "node:fs";
import {installTurboTrial,prepare,planImages} from "../../dist/images.js";
import {ledger,MiB} from "../../dist/budget.js";
const decode=createRequire(import.meta.url)("../../target/turbo/decoder.node");
function fixture(name){
  const b=readFileSync("target/turbo/"+name+".jpg");
  return b.buffer.slice(b.byteOffset,b.byteOffset+b.length);
}
test("reject missing data, truncated scan, wrong target, unsupported scale and progressive",()=>{
  const data=fixture("solid");
  for(const b of [data.slice(0,0),data.slice(0,-24),fixture("progressive")])
    assert.throws(()=>decode(b,256,144,1),/InvalidImage/);
  assert.throws(()=>decode(data,1024,576,1),/InvalidImage/);
  assert.throws(()=>decode(data,256,144,4),/InvalidImage/);
});
test("constant RGB is preserved including borders and alpha",()=>{
  const data=fixture("solid");
  for(const denom of [1,2]){
    const p=decode(data,256,144,denom);
    assert.equal(p.length,256*144*4);
    assert.ok(p.every((v,i)=>v===(i%4===3?255:127)));
  }
});
test("reserve before loading, no duplicate, cancellation before publication",async()=>{
  let calls=0;
  await installTurboTrial(async()=>{
    assert.equal(ledger.snapshot().image,8*MiB);
    return (data,w,h)=>{calls++;return decode(data,w,h,1)};
  });
  await assert.rejects(installTurboTrial(async()=>decode),/InvalidOwner/);
  globalThis.ImageData=class {};
  const data=fixture("solid");
  const {plans}=planImages([{width:640,height:360,need:228,bytes:data.byteLength}],56*MiB);
  assert.equal(await prepare(data,"image/jpeg",plans[0],()=>false),null);
  assert.equal(calls,1);
  assert.equal((await prepare(data,"image/png",{resize:false},()=>true)).type,"image/png");
  assert.equal(calls,1);
});
