// node tests/phase52-cancel.mjs OLD_DIST dist
import {resolve} from "node:path";
import {pathToFileURL} from "node:url";
import assert from "node:assert/strict";
for(const dir of process.argv.slice(2)){
  const {prepare}=await import(pathToFileURL(resolve(dir,"images.js")));
  let finish,active=true,closed=0,encoded=0;
  globalThis.createImageBitmap=()=>new Promise(r=>{finish=r});
  globalThis.document={createElement:()=>({
    getContext:()=>({drawImage(){}}),
    toDataURL(){encoded++;return "data:image/png;base64,YQ=="}
  })};
  const job=prepare(new ArrayBuffer(1),"image/jpeg",{resize:true,w:128,h:72,sync:true,encoded:65536},()=>active);
  active=false;
  finish({close(){closed++}});
  const result=await job;
  console.log(dir,{encoded,closed,discarded:result===null});
  assert.equal(closed,1);
  if(dir===process.argv.at(-1)){
    assert.equal(encoded,0);
    assert.equal(result,null);
  }
}
