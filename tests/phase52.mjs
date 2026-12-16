// Pipe a JSON list of 12 PNG data URLs from phase52.py --urls.
import {readFileSync} from "node:fs";
import assert from "node:assert/strict";
import {smallPng} from "../dist/images.js";
const native=Uint8Array.fromBase64;
assert.equal(typeof native,"function","Requires a native decoder (Node 24 --js-base-64)");
const urls=JSON.parse(readFileSync(0,"utf8"));
assert.equal(urls.length,12);
const canvases=urls.map(url=>({toDataURL:()=>url}));
const limit=65536+6*256*144;
const batch=()=>canvases.map(canvas=>smallPng(canvas,limit));
const arrays=()=>Promise.all(batch().map(async b=>Buffer.from(await b.arrayBuffer())));
const output=await arrays();
Uint8Array.fromBase64=undefined;
assert.deepEqual(await arrays(),output);
const bytes=output.reduce((n,b)=>n+b.length,0);
console.log(process.version,"12 PNG bytes",bytes,"max",Math.max(...output.map(b=>b.length)));
const rows={a:[],b:[]};
for (const tag of "abbabaab") {
  Uint8Array.fromBase64=tag==="a"?undefined:native;
  for(let i=0;i<10;i++) batch();
  for(let i=0;i<25;i++) {
    const start=performance.now();
    const blobs=batch();
    rows[tag].push(performance.now()-start);
    assert.equal(blobs.reduce((n,b)=>n+b.size,0),bytes);
  }
}
for (const [tag,times] of Object.entries(rows)) {
  times.sort((x,y)=>x-y);
  console.log(tag,times.length,"p50/p95 ms",times[49].toFixed(3),times[94].toFixed(3));
}
