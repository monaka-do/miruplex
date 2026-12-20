"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const {File} = require("node:buffer");
const source = fs.readFileSync("web/ooxml/worker.js","utf8").replace("__WORD_MODE__", "active");
async function run(mismatch) {
  const calls = [], closed = [], bitmaps = [];
  const data = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=";
  const media = Array.from({length:2},()=>({mime:"image/png",data,width:1,height:1}));
  const result = JSON.stringify({kind:1,pages:[],stories:[],blocks:[],media});
  const memory = new WebAssembly.Memory({initial:1});
  const wasm = {memory, oo_input:()=>1, oo_result:()=>128, oo_read:()=>{
    new TextEncoder().encodeInto(result,new Uint8Array(memory.buffer,128));
    return result.length;
  }};
  const self = {postMessage:(payload,transfer)=>calls.push({payload,transfer})};
  vm.runInNewContext(source,{
    self, Blob, File, atob, btoa, TextEncoder, TextDecoder, WebAssembly:{
      instantiate:async()=>({instance:{exports:wasm}})
    },
    fetch:async()=>({ok:true,arrayBuffer:()=>new ArrayBuffer(0)}),
    createImageBitmap:async blob=>{
      assert.equal(blob.type,"image/png");
      const id = bitmaps.length;
      const bmp = {width:mismatch && id===1 ? 2 : 1,height:1,close:()=>closed.push(id)};
      bitmaps.push(bmp);
      return bmp;
    }
  });
  await self.onmessage({data:{generation:"__GENERATION__",request:{
    kind:1,file:new File(["x"],"input.docx"),range:"",index:0
  }}});
  assert.equal(calls.length,1);
  assert.equal(bitmaps.length,2);
  const {payload,transfer}=calls[0];
  if(mismatch){
    assert.equal(JSON.stringify(payload),'{"error":"broken"}');
    assert.equal(transfer,undefined);
    assert.deepEqual(closed,[0,1]);
  } else {
    assert.equal(payload.kind,1);
    assert.equal(payload.media,transfer);
    assert.deepEqual([...transfer],bitmaps);
    assert.deepEqual(closed,[]);
    assert.ok(!JSON.stringify(payload).includes(data));
  }
}
(async()=>{await run(false);await run(true);console.log("PASS Worker bitmap transfer, dimension mismatch and cleanup");})();
